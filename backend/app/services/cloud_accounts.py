"""Optional account-scoped public snapshots. No token, password or private code in logs.
Storage is disabled by default, and signup requires a separate operator opt-in.
"""
from dataclasses import dataclass, field
import base64
import json
import os
import re
from uuid import UUID

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

MAX_ARCHIVE = 3 * 1024 * 1024
MAX_RESPONSE = 4 * 1024 * 1024 + 65536


@dataclass(frozen=True)
class Config:
    url: str
    anon: str = field(repr=False)
    service: str = field(repr=False)
    signup: bool = False

    @classmethod
    def from_env(cls):
        if os.getenv('REPOMIND_ACCOUNTS_ENABLED') != '1':
            return None
        url = os.getenv('SUPABASE_URL', '').rstrip('/')
        anon = os.getenv('SUPABASE_PUBLISHABLE_KEY', '').strip()
        service = os.getenv('SUPABASE_SECRET_KEY', '').strip()
        if not (re.fullmatch(r'https://[a-z0-9]{20}\.supabase\.co', url)
                and re.fullmatch(r'sb_publishable_[A-Za-z0-9_-]+', anon)
                and re.fullmatch(r'sb_secret_[A-Za-z0-9_-]+', service)):
            return None  # No mixed or legacy key fallback for new accounts.
        return cls(url, anon, service, os.getenv('REPOMIND_SIGNUP_ENABLED') == '1')


class Credentials(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(min_length=3, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
    password: str = Field(min_length=1, max_length=256, repr=False)


class Save(BaseModel):
    model_config = ConfigDict(extra='forbid')
    public_source: StrictBool


def remote(url, headers, body=None, limit=MAX_RESPONSE, transport=None):
    with httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False,
                      trust_env=False, transport=transport) as client:
        with client.stream('GET' if body is None else 'POST', url, headers=headers, json=body) as r:
            if r.status_code != 200:
                return r.status_code, None
            raw = bytearray()
            for chunk in r.iter_bytes(16384):
                raw.extend(chunk)
                if len(raw) > limit:
                    raise ValueError('response limit')
            return r.status_code, json.loads(raw)


def identity(cfg, token):
    try:
        status, data = remote(cfg.url+'/auth/v1/user', {'apikey':cfg.anon,'Authorization':'Bearer '+token}, limit=65536)
        if status in (401, 403):
            raise HTTPException(403, 'Sign in again to access your account.')
        if status != 200 or not isinstance(data, dict):
            raise ValueError('verification unavailable')
        uid = str(UUID(data['id']))
        if not data.get('email_confirmed_at') or data.get('is_anonymous') is True:
            raise HTTPException(403, 'A confirmed email account is required.')
        return uid
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        raise HTTPException(503, 'Account verification unavailable. Retry later.') from None


def login(cfg, email, password):
    try:
        status, data = remote(cfg.url+'/auth/v1/token?grant_type=password', {'apikey':cfg.anon},
                              {'email':email,'password':password}, limit=65536)
        if status == 429:
            raise HTTPException(429, 'Sign-in rate limit reached. Try later.')
        if status in (400,401,403):
            raise HTTPException(403, 'Sign-in failed. Check credentials and confirm your email.')
        token = data.get('access_token') if status == 200 and isinstance(data,dict) else None
        if not isinstance(token,str) or not 20 <= len(token) <= 8192:
            raise ValueError('invalid authentication result')
        return token, identity(cfg,token)
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, 'Sign-in unavailable. Retry later.') from None


def signup(cfg, credentials, origin):
    if not cfg.signup:
        raise HTTPException(403, 'Public registration is not enabled.')
    if not 12 <= len(credentials.password) <= 128:
        raise HTTPException(422, 'Use a password with 12 to 128 characters.')
    from urllib.parse import urlencode
    try:
        status, data = remote(cfg.url+'/auth/v1/signup?'+urlencode({'redirect_to':origin+'/'}),
            {'apikey':cfg.anon}, {'email':credentials.email,'password':credentials.password}, limit=65536)
        if status == 429:
            raise HTTPException(429, 'Registration rate limit reached. Try later.')
        if status != 200 or not isinstance(data,dict):
            raise HTTPException(503, 'Registration unavailable. Contact the project operator.')
        # Never return a session from registration; operator must keep email confirmation enabled.
        return {'message':'Check your email to confirm your account, then sign in.'}
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, 'Registration unavailable. Retry later.') from None


def rpc(cfg, uid, action, **args):
    """Only fixed service-only RPCs, with UID derived from verified auth, never from client input."""
    if action not in {'list','save','get','delete'}:
        raise ValueError('Unknown action')
    try:
        status, data = remote(cfg.url+'/rest/v1/rpc/repomind_accounts_v1', {'apikey':cfg.service},
                             {'p_uid':uid,'p_action':action,**args})
        if status != 200 or not isinstance(data,dict) or type(data.get('ok')) is not bool:
            raise ValueError('storage unavailable')
        if not data['ok']:
            if data.get('reason') == 'not_found':
                raise HTTPException(404, 'Saved copy not found.')
            if data.get('reason') == 'limit':
                raise HTTPException(409, 'Account or shared cloud storage limit reached. Delete an older copy or download ZIP instead.')
            raise ValueError('storage rejected')
        return data
    except (httpx.HTTPError, ValueError, TypeError):
        raise HTTPException(503, 'Account storage unavailable. Download or save a browser copy instead.') from None


def save(cfg, uid, name, payload):
    if not 0 < len(payload) <= MAX_ARCHIVE:
        raise HTTPException(413, 'Saved copy exceeds 3 MiB.')
    return rpc(cfg,uid,'save',p_name=name[:180],p_archive=base64.b64encode(payload).decode('ascii'))


def retrieve(cfg, uid, saved_id):
    data=rpc(cfg,uid,'get',p_id=str(saved_id))
    try:
        payload=base64.b64decode(data['archive'],validate=True)
        name=data['name']
        if not isinstance(name,str) or not 1 <= len(name) <= 180 or not 0 < len(payload) <= MAX_ARCHIVE:
            raise ValueError('invalid stored copy')
        return name,payload
    except (KeyError,ValueError,TypeError):
        raise HTTPException(503,'Saved copy invalid. Download another copy or delete this one.') from None
