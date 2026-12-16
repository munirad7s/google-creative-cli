"""Sign in once in a real Chrome window, then keep the session alive without a window.

Same principle as the NotebookLM CLI: a dedicated Chrome profile holds the Google login. The
cookies are read out of it over DevTools and every later call is plain HTTP. When Google's
short-lived cookies age out, a hidden Chrome pass on the same profile lets Google reissue them.
"""

import json
import re
import sys
import time
from pathlib import Path

import httpx

from gcreative import paths
from gcreative.auth import chrome, store
from gcreative.errors import AuthExpired, GCreativeError, NotLoggedIn

GOOGLE_SIGNIN = "https://accounts.google.com/ServiceLogin?continue=https%3A%2F%2Fmyaccount.google.com%2F"


def _warmup_urls() -> list[str]:
    from gcreative.services import SERVICES

    return [s.home_url for s in SERVICES.values() if s.home_url and not s.own_login]


def _visit(running: chrome.RunningChrome, urls: list[str], settle: float = 6.0) -> None:
    tabs = [running.open_tab(url) for url in urls]
    time.sleep(settle)
    for tab in tabs:
        try:
            cdp = chrome.Cdp(tab["webSocketDebuggerUrl"])
            cdp.send("Page.close")
            cdp.close()
        except GCreativeError:
            pass


def _profile_for(name: str, chrome_dir: Path | None) -> store.Profile:
    existing = store.load(name, required=False)
    profile = existing or store.Profile(name=name)
    if chrome_dir:
        profile.chrome_profile_dir = str(chrome_dir.expanduser().resolve())
    if not profile.chrome_profile_dir:
        profile.chrome_profile_dir = str(paths.default_chrome_profile_dir(name))
    return profile


def _store_cookies(profile: store.Profile, cookies: list[dict], take: set[str] = frozenset()) -> store.Profile:
    """A different Google account must not inherit the previous account's Flow Music session."""
    email = account_email(store.Profile(name=profile.name, cookies=cookies)) or ""
    with store.locked(profile.name):
        latest = store.load(profile.name, required=False)
        if latest is not None:
            profile.cookies, profile.email = latest.cookies, latest.email
        merged = store.merge_from_browser(profile.cookies, cookies, take)
        if profile.email and email and email != profile.email:
            merged = store.without_own_logins(merged, keep=set(take))
            if not take:
                _say(f"Signed in as {email} instead of {profile.email}; run `gcreative login --service music` again.")
        profile.cookies = merged
        profile.email = email or profile.email
        profile.extracted_at = time.time()
        store.save(profile)
    return profile


def account_email(profile: store.Profile) -> str | None:
    from gcreative.session import cookie_jar

    try:
        r = httpx.post(
            "https://accounts.google.com/ListAccounts?gpsia=1&source=ChromiumBrowser&json=standard",
            cookies=cookie_jar(profile.cookies),
            headers={"Origin": "https://www.google.com"},
            timeout=15,
        )
        found = re.search(r'"([^"@\s]+@[^"\s]+)"', r.text)
        return found.group(1) if found else None
    except httpx.HTTPError:
        return None


def interactive_login(
    name: str,
    chrome_dir: Path | None = None,
    services: list[str] | None = None,
    timeout: float = 600,
) -> store.Profile:
    from gcreative.services import SERVICES

    profile = _profile_for(name, chrome_dir)
    wanted = [SERVICES[s] for s in (services or []) if SERVICES[s].own_login]
    with chrome.launch(Path(profile.chrome_profile_dir), headless=False, start_url=GOOGLE_SIGNIN) as running:
        _say("Sign in to Google in the Chrome window that opened.")
        deadline = time.monotonic() + timeout
        while True:
            probe = store.Profile(name=name, cookies=running.all_cookies())
            if probe.has_google_login():
                break
            if time.monotonic() > deadline:
                raise NotLoggedIn("Timed out waiting for the Google sign-in. Nothing was saved.")
            time.sleep(2)
        _say("Google sign-in found.")
        for service in wanted:
            running.open_tab(service.login_url)
            _say(f"Sign in to {service.title} in the new tab (use the same Google account).")
            while not service.logged_in(running.all_cookies()):
                if time.monotonic() > deadline:
                    raise NotLoggedIn(f"Timed out waiting for the {service.title} sign-in.")
                time.sleep(2)
            _say(f"{service.title} sign-in found.")
        _visit(running, _warmup_urls())
        return _store_cookies(profile, running.all_cookies(), take={s.key for s in wanted})


def import_from_chrome_profile(name: str, chrome_dir: Path) -> store.Profile:
    """Read the login of an already signed-in Chrome profile (e.g. the NotebookLM CLI's), hidden."""
    profile = _profile_for(name, chrome_dir)
    with chrome.launch(Path(profile.chrome_profile_dir), headless=True) as running:
        _visit(running, _warmup_urls())
        cookies = running.all_cookies()
    probe = store.Profile(name=name, cookies=cookies)
    if not probe.has_google_login():
        raise NotLoggedIn(f"The Chrome profile at {chrome_dir} is not signed in to Google.")
    return _store_cookies(profile, cookies)


def headless_refresh(name: str | None = None) -> store.Profile:
    profile = store.load(name)
    chrome_dir = Path(profile.chrome_profile_dir)
    if not chrome_dir.exists():
        raise AuthExpired("The saved Chrome profile is gone. Run: gcreative login")
    with chrome.launch(chrome_dir, headless=chrome.headless_default()) as running:
        _visit(running, _warmup_urls())
        cookies = running.all_cookies()
    if not store.Profile(name=profile.name, cookies=cookies).has_google_login():
        raise AuthExpired("Google signed this profile out. Run: gcreative login")
    return _store_cookies(profile, cookies)


def status(name: str | None = None) -> dict:
    from gcreative.services import SERVICES

    profile = store.load(name)
    return {
        "profile": profile.name,
        "email": profile.email,
        "chrome_profile_dir": profile.chrome_profile_dir,
        "cookies_age_hours": round(store.age_hours(profile), 2),
        "google_login": profile.has_google_login(),
        "services": {
            key: (s.logged_in(profile.cookies) if s.own_login else profile.has_google_login())
            for key, s in SERVICES.items()
        },
    }


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def dumps(data: dict) -> str:
    return json.dumps(data, indent=1)
