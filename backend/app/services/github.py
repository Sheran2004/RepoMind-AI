"""Fetch only public GitHub archives; never clone, run hooks, or send credentials."""
import re
from urllib.parse import urlsplit
import httpx
from app.services.scanner import MAX_ARCHIVE_BYTES

OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}")

def parse_github_url(url):
    try:
        parsed = urlsplit(url.strip())
        if parsed.scheme != "https" or parsed.netloc.lower() != "github.com" or parsed.query or parsed.fragment:
            raise ValueError
        parts = parsed.path.strip("/").split("/")
        if len(parts) != 2: raise ValueError
        owner, repo = parts
        if repo.endswith(".git"): repo = repo[:-4]
        if not OWNER.fullmatch(owner) or not REPO.fullmatch(repo) or repo in {".", ".."}: raise ValueError
        return owner, repo
    except ValueError as exc:
        raise ValueError("Enter a public repository URL such as https://github.com/owner/repo") from exc

def download_archive(url, transport=None):
    owner, repo = parse_github_url(url)
    # HEAD resolves the default branch. Restrict redirects to GitHub's archive host.
    endpoint = f"https://codeload.github.com/{owner}/{repo}/zip/HEAD"
    try:
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=False, transport=transport, headers={"User-Agent":"RepoMind-AI/0.2","Accept":"application/zip"}, trust_env=False) as client:
            for _ in range(3):
                with client.stream("GET", endpoint) as response:
                    if response.is_redirect:
                        target = response.headers.get("location", "")
                        parsed = urlsplit(target)
                        if parsed.scheme != "https" or parsed.netloc.lower() != "codeload.github.com":
                            raise ValueError("GitHub returned an unexpected redirect")
                        endpoint = target
                        continue
                    if response.status_code == 404: raise ValueError("Repository not found, private, or empty")
                    if response.status_code in {403,429}: raise ValueError("GitHub access denied or rate limited. Try again later.")
                    if response.status_code != 200: raise ValueError(f"GitHub download failed (HTTP {response.status_code})")
                    data = bytearray()
                    for chunk in response.iter_bytes(65536):
                        data.extend(chunk)
                        if len(data) > MAX_ARCHIVE_BYTES: raise ValueError("GitHub ZIP exceeds 15 MiB; import a smaller repository")
                    return bytes(data)
            raise ValueError("Too many GitHub redirects")
    except httpx.HTTPError as exc:
        raise ValueError("Could not download from GitHub. Check internet connection and retry.") from exc
