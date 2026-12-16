"""Record what a Google web app sends and receives, for building clients. Development aid only.

By default only metadata is written: method, URL without its query, status, content type and sizes.
With bodies=True request and response bodies are written too, with tokens masked. Sign-in traffic is
never recorded. Output is JSON lines under ~/.gcreative/captures/ (mode 600, outside any repo).
"""

import json
import os
import re
import time
from pathlib import Path

import httpx

from gcreative import paths
from gcreative.errors import GCreativeError

KEEP_HEADERS = {
    "content-type",
    "accept",
    "x-goog-authuser",
    "x-user-agent",
    "x-goog-encode-response-if-executable",
}
SKIP_HOSTS = ("accounts.google.com", "sb.flowmusic.app", "oauth2.googleapis.com")
MASKS = [
    (re.compile(r"(\bat=)[^&\s\"]+"), r"\1<masked>"),
    (
        re.compile(r'("(?:access_token|refresh_token|id_token|provider_token|token)"\s*:\s*")[^"]+'),
        r"\1<masked>",
    ),
    (re.compile(r"AIza[0-9A-Za-z_\-]{35}"), "<api-key>"),
    (re.compile(r"ya29\.[0-9A-Za-z_\-\.]+"), "<oauth-token>"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+"), "<jwt>"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]+"), r"\1<masked>"),
]


def capture_dir() -> Path:
    path = paths.home() / "captures"
    path.mkdir(exist_ok=True, mode=0o700)
    return path


def mask(text: str | None) -> str | None:
    if text is None:
        return None
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text


def record(
    page, out: Path, match: tuple[str, ...] = (), bodies: bool = False, body_limit: int = 200_000
) -> None:
    """Attach to a Playwright page and append every XHR/fetch whose URL contains one of `match`."""
    from playwright.sync_api import Error as PlaywrightError

    def on_response(response):
        request = response.request
        if request.resource_type not in ("xhr", "fetch", "eventsource", "websocket", "other"):
            return
        if match and not any(m in request.url for m in match):
            return
        url = httpx.URL(request.url)
        if url.host in SKIP_HOSTS or "/auth/" in url.path:
            return
        entry = {
            "t": round(time.time(), 3),
            "method": request.method,
            "url": str(url.copy_with(query=None, fragment=None)),
            "query_keys": sorted({k for k, _ in url.params.multi_items()}),
            "request_headers": {k: v for k, v in request.headers.items() if k.lower() in KEEP_HEADERS},
            "status": response.status,
            "response_type": response.headers.get("content-type"),
        }
        if bodies:
            try:
                body = response.text()
            except PlaywrightError:
                body = None
            post = request.post_data if request.method != "GET" else None
            entry["post"] = mask(post[:body_limit] if post else post)
            entry["response"] = mask(body[:body_limit] if body else body)
        fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a") as handle:
            handle.write(json.dumps(entry) + "\n")

    page.on("response", on_response)


def capture_url(url: str, seconds: float, match: tuple[str, ...], name: str, bodies: bool = False) -> Path:
    from gcreative.browser.bridge import Bridge

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", name):
        raise GCreativeError("name: use letters, digits, '.', '_' or '-'.")
    out = capture_dir() / f"{name}-{int(time.time())}.jsonl"
    with Bridge() as bridge:
        page = bridge.context.new_page()
        record(page, out, match, bodies)
        page.goto(url, wait_until="domcontentloaded")
        page.wait_for_timeout(int(seconds * 1000))
    return out
