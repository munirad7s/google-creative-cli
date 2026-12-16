import base64
import json
import time
import urllib.parse
from typing import Any

import httpx

from gcreative.errors import AuthExpired

MUSIC_DOMAINS = ("flowmusic.app", "flowmusic.google")
SUPABASE_URL = "https://sb.flowmusic.app"
SUPABASE_ANON_KEY = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImVkbmpjY3FjbWJ4ZWF4YmlkaW5yIiwicm9sZSI6ImFub24iLC"
    "JpYXQiOjE3NzE1NjEwNjQsImV4cCI6MjA4NzEzNzA2NH0."
    "XCXSuL7Th1xHecfRrP0vAOFmKwJxwBqVFLu06SxtVzg"
)
SESSION_COOKIE_NAME = "sb-sb-auth-token"
BASE64_PREFIX = "base64-"
CHUNK_SIZE = 3180
DEFAULT_COOKIE_MAX_AGE = 34560000


def _is_music_cookie(cookie: dict) -> bool:
    domain = (cookie.get("domain") or "").lstrip(".").lower()
    return any(domain == d or domain.endswith("." + d) for d in MUSIC_DOMAINS)


def _reassemble_cookie(cookies: list[dict], name: str = SESSION_COOKIE_NAME) -> str | None:
    by_name: dict[str, str] = {}
    for c in cookies:
        if _is_music_cookie(c):
            cname = c.get("name", "")
            if cname == name or cname.startswith(f"{name}."):
                by_name[cname] = c.get("value", "")
    if by_name.get(name):
        return by_name[name]
    parts: list[str] = []
    idx = 0
    while True:
        chunk = by_name.get(f"{name}.{idx}")
        if not chunk:
            break
        parts.append(chunk)
        idx += 1
    return "".join(parts) if parts else None


def decode_supabase_session(raw: str | None) -> dict[str, Any] | None:
    if not raw:
        return None
    text = raw
    if "%" in text and not text.startswith(BASE64_PREFIX):
        text = urllib.parse.unquote(text)
    if text.startswith(BASE64_PREFIX):
        payload = text[len(BASE64_PREFIX) :]
        padding = "=" * (-len(payload) % 4)
        try:
            decoded = base64.urlsafe_b64decode(payload + padding).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            return None
    else:
        decoded = text
    try:
        data = json.loads(decoded)
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict) and (data.get("access_token") or data.get("refresh_token")):
        return data
    return None


def extract_supabase_session(cookies: list[dict]) -> dict[str, Any] | None:
    raw = _reassemble_cookie(cookies)
    return decode_supabase_session(raw)


def encode_supabase_cookies(
    session_data: dict[str, Any],
    domain: str = "www.flowmusic.app",
    name: str = SESSION_COOKIE_NAME,
) -> list[dict[str, Any]]:
    raw_json = json.dumps(session_data, separators=(",", ":"), ensure_ascii=False)
    b64 = base64.urlsafe_b64encode(raw_json.encode("utf-8")).decode("ascii").rstrip("=")
    encoded_value = BASE64_PREFIX + b64
    expires = time.time() + DEFAULT_COOKIE_MAX_AGE
    chunks = _chunk_cookie_value(name, encoded_value)
    return [
        {
            "name": chunk_name,
            "value": chunk_val,
            "domain": domain,
            "path": "/",
            "expires": expires,
            "secure": True,
            "httpOnly": False,
        }
        for chunk_name, chunk_val in chunks
    ]


def _chunk_cookie_value(name: str, value: str, max_size: int = CHUNK_SIZE) -> list[tuple[str, str]]:
    if len(urllib.parse.quote(value, safe="")) <= max_size:
        return [(name, value)]
    chunks: list[tuple[str, str]] = []
    remaining = value
    idx = 0
    while remaining:
        part = remaining[:max_size]
        chunks.append((f"{name}.{idx}", part))
        remaining = remaining[max_size:]
        idx += 1
    return chunks


def has_session(cookies: list[dict]) -> bool:
    return extract_supabase_session(cookies) is not None


def jwt_expiry(token: str) -> float | None:
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        pad = "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + pad))
    except (ValueError, json.JSONDecodeError):
        return None
    exp = payload.get("exp")
    return float(exp) if isinstance(exp, (int, float)) else None


def token_is_expired(session_data: dict[str, Any], skew_seconds: float = 60.0, now: float | None = None) -> bool:
    current = time.time() if now is None else now
    expires_at = session_data.get("expires_at")
    if isinstance(expires_at, (int, float)):
        return current + skew_seconds >= float(expires_at)
    access_token = session_data.get("access_token")
    if isinstance(access_token, str):
        exp = jwt_expiry(access_token)
        if exp is not None:
            return current + skew_seconds >= exp
    return False


def refresh_supabase_session(
    http_client: httpx.Client,
    refresh_token: str,
) -> dict[str, Any]:
    response = http_client.post(
        f"{SUPABASE_URL}/auth/v1/token",
        params={"grant_type": "refresh_token"},
        headers={
            "apikey": SUPABASE_ANON_KEY,
            "Authorization": f"Bearer {SUPABASE_ANON_KEY}",
            "Content-Type": "application/json",
            "X-Client-Info": "supabase-ssr/0.5.2",
        },
        json={"refresh_token": refresh_token},
    )
    if response.status_code >= 400:
        raise AuthExpired(
            f"Flow Music session refresh failed (HTTP {response.status_code}). Run: gcreative login --service music"
        )
    data = response.json()
    if not isinstance(data, dict) or not data.get("access_token"):
        raise AuthExpired("Flow Music session refresh returned no access token. Run: gcreative login --service music")
    if "expires_at" not in data and isinstance(data.get("expires_in"), (int, float)):
        data["expires_at"] = int(time.time() + float(data["expires_in"]))
    return data


def replace_session_cookies(
    cookies: list[dict],
    session_data: dict[str, Any],
    domain: str = "www.flowmusic.app",
) -> list[dict]:
    kept = [
        c
        for c in cookies
        if not (
            _is_music_cookie(c)
            and (
                c.get("name") == SESSION_COOKIE_NAME
                or str(c.get("name", "")).startswith(f"{SESSION_COOKIE_NAME}.")
            )
        )
    ]
    kept.extend(encode_supabase_cookies(session_data, domain=domain))
    return kept
