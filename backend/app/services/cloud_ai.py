"""Opt-in, invited-adult Gemini beta. Only bundled synthetic data and fixed questions.
No user repository text, free-form prompts, account details or credentials reach Gemini.
Quota reservations are durable and fail closed. No automatic model or paid fallback.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from contextlib import closing
import hashlib
import json
import logging
import os
import re
from time import perf_counter
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from app import store
from app.services import rag_assistant

QUESTIONS = {
    "cart": "How is the shopping cart total calculated, including discount and minimum total?",
    "checkout": "How does checkout use calculate_cart_total?",
    "test": "What does test_checkout verify?",
    "format": "How does formatTotal format the total?",
}
# Phase 12 Integration Demo, containing only synthetic code.
SAMPLE_DIGEST = "1396f5e035aae112593bc1e3c54d9c5dd6d07646adf87664557bc6e593ebdf7f"
PACIFIC = ZoneInfo("America/Los_Angeles")
LOG = logging.getLogger(__name__)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256, repr=False)
    eligible: StrictBool


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str = Field(min_length=1, max_length=20)
    consent: StrictBool
    eligible: StrictBool


@dataclass(frozen=True)
class Config:
    url: str
    anon: str = field(repr=False)
    service: str = field(repr=False)
    gemini: str = field(repr=False)
    model: str
    users: frozenset[str]
    global_day: int = 10
    user_day: int = 3

    @classmethod
    def from_env(cls):
        if os.getenv("REPOMIND_AI_ENABLED") != "1" or os.getenv("REPOMIND_AI_FREE_CONFIRMED") != "1":
            return None
        try:
            url = os.environ["SUPABASE_URL"].rstrip("/")
            # An explicit modern pair takes precedence. Never mix key families,
            # silently fall back to a legacy key, or put an opaque key in a JWT header.
            if "SUPABASE_PUBLISHABLE_KEY" in os.environ or "SUPABASE_SECRET_KEY" in os.environ:
                anon = os.environ["SUPABASE_PUBLISHABLE_KEY"].strip()
                service = os.environ["SUPABASE_SECRET_KEY"].strip()
                if not (re.fullmatch(r"sb_publishable_[A-Za-z0-9_-]+", anon)
                        and re.fullmatch(r"sb_secret_[A-Za-z0-9_-]+", service)):
                    return None
            else:
                anon = os.environ["SUPABASE_ANON_KEY"].strip()
                service = os.environ["SUPABASE_SERVICE_ROLE_KEY"].strip()
                jwt = r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
                if not (re.fullmatch(jwt, anon) and re.fullmatch(jwt, service)):
                    return None
            gemini = os.environ["GEMINI_API_KEY"]
            model = os.environ["GEMINI_MODEL"]
            users = frozenset(str(UUID(x.strip())) for x in os.environ["REPOMIND_AI_ALLOWED_USERS"].split(","))
            global_day = int(os.getenv("REPOMIND_AI_GLOBAL_DAY", "10"))
            user_day = int(os.getenv("REPOMIND_AI_USER_DAY", "3"))
            if not re.fullmatch(r"https://[a-z0-9]{20}\.supabase\.co", url):
                return None
            # Model is chosen by the operator after checking free-tier eligibility.
            if model != "gemini-3.1-flash-lite":
                return None
            if not all((anon, service, gemini, users)) or anon == service or not 1 <= user_day <= global_day <= 10:
                return None
            return cls(url, anon, service, gemini, model, users, global_day, user_day)
        except (KeyError, ValueError):
            return None


def next_reset():
    now = datetime.now(PACIFIC)
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc).isoformat()


def snapshot_digest(repo_id):
    with closing(store.connect()) as db:
        rows = db.execute("SELECT path,content FROM source_files WHERE repository_id=? ORDER BY path", (repo_id,)).fetchall()
    return hashlib.sha256(json.dumps([list(r) for r in rows], ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def approved_sample(repo_id):
    repo = store.get_repository(repo_id)
    return bool(repo and repo["source_type"] == "zip" and repo["name"] == "RepoMind-Integration-Demo"
                and snapshot_digest(repo_id) == SAMPLE_DIGEST)


def remote(url, headers, body=None, timeout=12, transport=None):
    """Bound responses, no redirects, no credential-bearing URLs or raw error logging."""
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=5), follow_redirects=False,
                      trust_env=False, transport=transport) as client:
        method = "GET" if body is None else "POST"
        with client.stream(method, url, headers=headers, json=body) as r:
            if r.status_code != 200:
                return r.status_code, None
            data = bytearray()
            for chunk in r.iter_bytes(8192):
                data.extend(chunk)
                if len(data) > 128 * 1024:
                    raise ValueError("Response too large")
            return r.status_code, json.loads(data)


def login(cfg, email, password):
    try:
        status, data = remote(cfg.url + "/auth/v1/token?grant_type=password",
                              {"apikey": cfg.anon}, {"email": email, "password": password})
        if status != 200 or not isinstance(data, dict):
            raise HTTPException(403, "Sign-in failed or is unavailable.")
        token = data.get("access_token")
        if not isinstance(token, str) or not 20 <= len(token) <= 8192:
            raise ValueError("invalid token")
        uid = identity(cfg, token)
        return token, uid
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, "Sign-in service unavailable.") from None


def identity(cfg, token):
    try:
        status, data = remote(cfg.url + "/auth/v1/user", {"apikey": cfg.anon, "Authorization": "Bearer " + token})
        if status == 429 or status >= 500:
            LOG.warning("Supabase account verification unavailable (HTTP %d)", status)
            raise HTTPException(503, "Account verification temporarily unavailable. Retry shortly; no AI call made.")
        if status in (401, 403):
            raise HTTPException(403, "Approved account required. Sign in again.")
        if status != 200 or not isinstance(data, dict):
            raise ValueError("Unexpected account verification response")
        uid = str(UUID(data["id"]))
        if uid not in cfg.users or not data.get("email_confirmed_at"):
            raise HTTPException(403, "Approved, confirmed account required.")
        return uid
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        # Log only the exception class, never URLs, tokens, headers or response bodies.
        LOG.warning("Supabase account verification unavailable (%s)", type(exc).__name__)
        raise HTTPException(503, "Account verification temporarily unavailable. Retry shortly; no AI call made.") from None


def quota(cfg, uid):
    try:
        headers = {"apikey": cfg.service}
        # Modern sb_secret keys are opaque API keys, not bearer JWTs.
        if not cfg.service.startswith("sb_secret_"):
            headers["Authorization"] = "Bearer " + cfg.service
        status, data = remote(cfg.url + "/rest/v1/rpc/repomind_reserve_ai_v1",
            headers, {"p_uid": uid, "p_global_day": cfg.global_day, "p_user_day": cfg.user_day})
        if status != 200 or not isinstance(data, dict) or type(data.get("allowed")) is not bool:
            raise ValueError("Quota reservation unavailable")
        if data["allowed"] is not True:
            if data.get("reason") == "minute":
                raise HTTPException(429, "RepoMind AI cooldown. Wait at least 60 seconds between accepted attempts.")
            if data.get("reason") == "daily":
                raise HTTPException(429, "RepoMind AI daily quota reached. Retry after the daily reset shown above.")
            raise HTTPException(429, "RepoMind AI quota reached. Wait one minute or until the daily reset shown above.")
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, "Quota verification unavailable. No AI call made.") from None


def generate(cfg, question, sources):
    evidence = [rag_assistant.source_payload(s) for s in sources]
    schema = rag_assistant.output_schema([s["id"] for s in sources])
    text_schema = schema["properties"]["claims"]["items"]["properties"]["text"]
    text_schema.pop("minLength", None)
    text_schema.pop("maxLength", None)
    payload = {
        "systemInstruction": {"parts": [{"text": rag_assistant.SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": json.dumps({"question": question, "evidence": evidence}, ensure_ascii=False)}]}],
        "generationConfig": {
            "temperature": 0.1, "maxOutputTokens": 768, "responseMimeType": "application/json",
            "responseJsonSchema": schema,
        },
    }
    try:
        status, data = remote("https://generativelanguage.googleapis.com/v1beta/models/" + cfg.model + ":generateContent",
                              {"x-goog-api-key": cfg.gemini}, payload, timeout=35)
        if status == 429:
            raise rag_assistant.ProviderError("Gemini rate limit reached. Evidence remains available; retry after its quota resets.")
        if status != 200 or not isinstance(data, dict):
            raise ValueError("Gemini unavailable")
        candidates = data["candidates"]
        candidate = candidates[0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete or blocked response")
        parts = candidate["content"]["parts"]
        if any("functionCall" in p or "executableCode" in p or "codeExecutionResult" in p for p in parts):
            raise ValueError("Unexpected tool output")
        raw = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return rag_assistant.validate_claims_output(raw, sources)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise rag_assistant.ProviderError("Gemini response unavailable or invalid. Inspect the retrieved evidence instead.") from None


def answer(cfg, uid, repo_id, body):
    if body.consent is not True or body.eligible is not True:
        raise HTTPException(403, "Consent and eligibility confirmation are required.")
    if body.question_id not in QUESTIONS:
        raise HTTPException(422, "Choose one of the approved sample questions.")
    if not approved_sample(repo_id):
        raise HTTPException(403, "AI beta is limited to the unchanged bundled synthetic sample.")
    result = rag_assistant.ask(repo_id, QUESTIONS[body.question_id], "lexical", None, 4, True)
    if not result["sources"]:
        return result
    # Check that every excerpt is actually from the approved snapshot (defense in depth).
    with closing(store.connect()) as db:
        for src in result["sources"]:
            row = db.execute("SELECT content FROM source_files WHERE repository_id=? AND id=? AND path=?",
                             (repo_id, src["file_id"], src["path"])).fetchone()
            if not row or src["truncated"]:
                raise HTTPException(403, "Sample evidence not approved.")
            if "\n".join(row["content"].splitlines()[src["start_line"]-1:src["end_line"]]) != src["excerpt"]:
                raise HTTPException(403, "Sample evidence changed.")
    quota(cfg, uid)  # Count even failed or interrupted provider requests; never retry automatically.
    start = perf_counter()
    result["model"] = cfg.model
    result["method"] = "gemini-sample-beta-v1"
    try:
        status, claims = generate(cfg, result["question"], result["sources"])
        result.update(status=status, claims=claims, message="Source IDs checked; factual support has not been verified." if claims else "Gemini abstained. Inspect source evidence.")
        result["citation_check"] = "source_ids_validated" if claims else "not_applicable"
        result["metrics"]["cited_sources"] = len({ref for claim in claims for ref in claim["sources"]})
    except rag_assistant.ProviderError as exc:
        result.update(status="generation_unavailable", message=str(exc))
    elapsed = round((perf_counter() - start) * 1000, 1)
    result["metrics"]["generation_ms"] = elapsed
    result["metrics"]["total_ms"] += elapsed
    return result
