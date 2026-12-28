"""One HTTP session on the saved Google login, with self-healing auth.

Every service client goes through `GoogleSession.request`. When Google answers with a sign-in
redirect or 401, the session first asks accounts.google.com to rotate the short-lived cookies
over HTTP and retries. If Google still wants a sign-in, or only Chrome can renew this login, it runs a
hidden Chrome pass on the saved profile and retries once more.
"""

import hashlib
import threading
import time
from collections.abc import Callable
from http.cookiejar import Cookie

import httpx

from gcreative import paths
from gcreative.auth import store
from gcreative.errors import AuthExpired

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
ROTATE_URL = "https://accounts.google.com/RotateCookies"


def cookie_jar(cookies: list[dict]) -> httpx.Cookies:
    """Keep each cookie's secure flag and expiry; httpx's own `set` would drop both."""
    jar = httpx.Cookies()
    for c in cookies:
        expires = c.get("expires")
        domain = c["domain"]
        jar.jar.set_cookie(
            Cookie(
                version=0,
                name=c["name"],
                value=c["value"],
                port=None,
                port_specified=False,
                domain=domain,
                domain_specified=True,
                domain_initial_dot=domain.startswith("."),
                path=c.get("path", "/"),
                path_specified=True,
                secure=bool(c.get("secure")) or c["name"].startswith(("__Secure-", "__Host-")),
                expires=int(expires) if isinstance(expires, int | float) and expires > 0 else None,
                discard=False,
                comment=None,
                comment_url=None,
                rest={"HttpOnly": None} if c.get("httpOnly") else {},
            )
        )
    return jar


def https_only(request: httpx.Request) -> None:
    """Cookies and tokens never travel over plain HTTP, also not after a redirect."""
    if request.url.scheme != "https":
        raise httpx.UnsupportedProtocol(f"Refusing a plain {request.url.scheme} request to {request.url.host}")


def jar_to_list(jar: httpx.Cookies) -> list[dict]:
    return [
        {
            "name": c.name,
            "value": c.value,
            "domain": c.domain,
            "path": c.path or "/",
            "expires": c.expires if c.expires is not None else -1,
            "secure": bool(c.secure),
            "httpOnly": c.has_nonstandard_attr("HttpOnly"),
        }
        for c in jar.jar
    ]


def sapisid_authorization(profile_cookies: dict[str, str], origin: str, now: int | None = None) -> str:
    """Authorization header Google's web apps send to *.clients6.google.com, built from the login cookies."""
    ts = str(now or int(time.time()))
    parts = []
    for label, cookie in (
        ("SAPISIDHASH", "SAPISID"),
        ("SAPISID1PHASH", "__Secure-1PAPISID"),
        ("SAPISID3PHASH", "__Secure-3PAPISID"),
    ):
        value = profile_cookies.get(cookie)
        if value:
            digest = hashlib.sha1(f"{ts} {value} {origin}".encode()).hexdigest()
            parts.append(f"{label} {ts}_{digest}")
    if not parts:
        raise AuthExpired("The saved login has no SAPISID cookie. Run: gcreative login")
    return " ".join(parts)


def looks_signed_out(response: httpx.Response) -> bool:
    if response.status_code == 401:
        return True
    location = response.headers.get("location", "")
    if response.is_redirect and "accounts.google.com" in location and "ServiceLogin" in location:
        return True
    return str(response.url).startswith("https://accounts.google.com/") and "ServiceLogin" in str(
        response.url
    )


class GoogleSession:
    _lock = threading.Lock()

    def __init__(self, profile_name: str | None = None, timeout: float = 60):
        self.profile_name = profile_name or paths.active_profile()
        self.profile = store.load(self.profile_name)
        self.client = httpx.Client(
            cookies=cookie_jar(self.profile.cookies),
            headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
            timeout=timeout,
            follow_redirects=True,
            http2=False,
            event_hooks={"request": [https_only]},
        )
        self._refresh_hooks: list[Callable[[], None]] = []

    def on_refresh(self, hook: Callable[[], None]) -> None:
        """Service clients register here to drop cached page tokens after a cookie refresh."""
        self._refresh_hooks.append(hook)

    def google_cookies(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for c in self.client.cookies.jar:
            if (c.domain or "").lstrip(".") == "google.com":
                out[c.name] = c.value
        return out

    def authorization(self, origin: str) -> str:
        return sapisid_authorization(self.google_cookies(), origin)

    def request(
        self,
        method: str,
        url: str,
        *,
        headers_fn: Callable[[], dict[str, str]] | None = None,
        retry_auth: bool = True,
        **kwargs,
    ) -> httpx.Response:
        """`headers_fn` rebuilds per-attempt headers (e.g. the SAPISID hash) after a refresh."""
        if headers_fn:
            kwargs["headers"] = {**kwargs.get("headers", {}), **headers_fn()}
        response = self.client.request(method, url, **kwargs)
        if not retry_auth or not looks_signed_out(response):
            return response
        for force_browser in (False, True):
            used_chrome = self.refresh(force_browser)
            if headers_fn:
                kwargs["headers"] = {**kwargs.get("headers", {}), **headers_fn()}
            response = self.client.request(method, url, **kwargs)
            if not looks_signed_out(response) or response.status_code == 401:
                return response  # a 401 after a renewal is the service's own refusal, not a lost login
            if used_chrome:
                break
        raise AuthExpired("Google still asks for sign-in after a refresh. Run: gcreative login")

    def refresh(self, force_browser: bool = False) -> bool:
        """Renew the short-lived cookies. True if that took a Chrome pass."""
        from gcreative.auth import login

        with self._lock:
            if not force_browser and not self.profile.chrome_must_renew() and self._rotate():
                self._persist()
                used_chrome = False
            else:
                self.profile = login.headless_refresh(self.profile_name)
                self.client.cookies = cookie_jar(self.profile.cookies)
                used_chrome = True
        for hook in self._refresh_hooks:
            hook()
        return used_chrome

    def _rotate(self) -> bool:
        try:
            r = self.client.post(
                ROTATE_URL,
                headers={"Content-Type": "application/json", "Origin": "https://accounts.google.com"},
                content='[000,"-0000000000000000000"]',
            )
            return r.status_code == 200
        except httpx.HTTPError:
            return False

    def _persist(self) -> None:
        with store.locked(self.profile_name):
            latest = store.load(self.profile_name)
            latest.cookies = store.merge_from_browser(latest.cookies, jar_to_list(self.client.cookies))
            latest.extracted_at = time.time()
            store.save(latest)
        self.profile = latest

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> "GoogleSession":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
