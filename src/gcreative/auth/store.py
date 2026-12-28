import contextlib
import fcntl
import json
import os
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from gcreative import paths
from gcreative.errors import NotLoggedIn

KEEP_DOMAINS = ("google.com", "flowmusic.app", "flowmusic.google", "labs.google")


def keep_cookie(domain: str) -> bool:
    bare = domain.lstrip(".").lower()
    return any(bare == d or bare.endswith("." + d) for d in KEEP_DOMAINS)


@dataclass
class Profile:
    name: str
    cookies: list[dict] = field(default_factory=list)
    chrome_profile_dir: str = ""
    email: str = ""
    extracted_at: float = 0.0
    revision: int = 0

    def cookie(self, name: str, domain_suffix: str = "google.com") -> str | None:
        for c in self.cookies:
            if c["name"] == name and c["domain"].lstrip(".").endswith(domain_suffix):
                return c["value"]
        return None

    def has_google_login(self) -> bool:
        return bool(self.cookie("SAPISID") and self.cookie("__Secure-1PSID"))

    def chrome_must_renew(self) -> bool:
        """On some computers (seen on macOS) Google ties the login to Chrome itself: the ...PSIDRTS cookies last
        ten minutes and only Chrome can renew them. Rotating over HTTP looks fine there but changes nothing."""
        soon = time.time() + 30
        return any(c["name"].endswith("PSIDRTS") and 0 < (c.get("expires") or -1) < soon for c in self.cookies)

    def cookie_names(self, domain_suffix: str) -> list[str]:
        return sorted({c["name"] for c in self.cookies if c["domain"].lstrip(".").endswith(domain_suffix)})


def _on_domains(cookie: dict, domains: tuple[str, ...]) -> bool:
    bare = cookie.get("domain", "").lstrip(".").lower()
    return any(bare == d or bare.endswith("." + d) for d in domains)


def merge_from_browser(existing: list[dict], fresh: list[dict], take: set[str] = frozenset()) -> list[dict]:
    """Browser cookies replace saved ones, except for services with their own login.

    After signing in to such a service the tool owns its session: its refresh tokens are single-use,
    so the copy left in Chrome goes stale and must never overwrite the saved one. Their browser
    cookies are taken only right after signing in (`take`) or when nothing is saved for them yet.
    """
    from gcreative.services import SERVICES

    result = [c for c in fresh if keep_cookie(c.get("domain", ""))]
    for key, service in SERVICES.items():
        if not service.own_login or not service.cookie_domains:
            continue
        if key in take or not service.logged_in(existing):
            continue
        result = [c for c in result if not _on_domains(c, service.cookie_domains)]
        result += [c for c in existing if _on_domains(c, service.cookie_domains)]
    return result


def without_own_logins(cookies: list[dict], keep: set[str] = frozenset()) -> list[dict]:
    """Drop the sessions of services with their own login, e.g. after the Google account changed."""
    from gcreative.services import SERVICES

    domains = [d for k, s in SERVICES.items() if s.own_login and k not in keep for d in s.cookie_domains]
    return [c for c in cookies if not _on_domains(c, domains)]


def _auth_path(name: str) -> Path:
    return paths.profile_dir(name) / "auth.json"


def load(name: str | None = None, required: bool = True) -> Profile | None:
    name = name or paths.active_profile()
    path = _auth_path(name)
    if not path.exists():
        if required:
            raise NotLoggedIn(f"No saved login for profile '{name}'. Run: gcreative login")
        return None
    data = json.loads(path.read_text())
    return Profile(**{k: v for k, v in data.items() if k in Profile.__dataclass_fields__})


def save(profile: Profile) -> None:
    profile.cookies = [c for c in profile.cookies if keep_cookie(c.get("domain", ""))]
    profile.revision += 1
    path = _auth_path(profile.name)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".auth-", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(asdict(profile), f, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def list_profiles() -> list[str]:
    root = paths.home() / "profiles"
    return sorted(p.name for p in root.iterdir() if (p / "auth.json").exists()) if root.exists() else []


def age_hours(profile: Profile) -> float:
    return (time.time() - profile.extracted_at) / 3600 if profile.extracted_at else float("inf")


_held = threading.local()


@contextlib.contextmanager
def locked(name: str | None = None) -> Iterator[None]:
    """Serialize read-refresh-write of one profile's saved login across processes. Re-entrant per thread."""
    key = name or paths.active_profile()
    held = _held.__dict__.setdefault("names", set())
    if key in held:
        yield
        return
    lock_path = paths.profile_dir(key) / ".lock"
    with open(lock_path, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        held.add(key)
        try:
            yield
        finally:
            held.discard(key)
            fcntl.flock(handle, fcntl.LOCK_UN)
