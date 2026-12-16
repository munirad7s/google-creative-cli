"""A real Chrome page on the saved profile, for the few actions Google only accepts from a browser.

Creating a video in Flow, for example, is guarded by an invisible reCAPTCHA check that the page
runs itself. This tool never fakes, replays or works around such checks: no token harvesting, no
CAPTCHA services, no stealth patches, no changed user agent. Guarded actions are done by driving
the site's own page in a Chrome started on the saved profile, the same way a person would click.
If Google rejects that, the action fails and says so.

Everything else (lists, status, downloads) stays plain HTTP through `GoogleSession`.
"""

import contextlib
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gcreative import paths
from gcreative.auth import chrome, store
from gcreative.errors import GCreativeError


class Bridge:
    def __init__(self, profile_name: str | None = None, headless: bool | None = None):
        self.profile = store.load(profile_name or paths.active_profile())
        self.headless = chrome.headless_default() if headless is None else headless
        self._stack = contextlib.ExitStack()
        self.context = None

    def __enter__(self) -> "Bridge":
        from playwright.sync_api import sync_playwright

        try:
            running = self._stack.enter_context(chrome.launch(Path(self.profile.chrome_profile_dir), self.headless))
            self._running = running
            pw = self._stack.enter_context(sync_playwright())
            browser = pw.chromium.connect_over_cdp(running.http)
            self._stack.callback(browser.close)
            self.context = browser.contexts[0]
        except BaseException:
            self._stack.close()
            raise
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.suppress(Exception):
            cookies = self._running.all_cookies()
            if store.Profile(name=self.profile.name, cookies=cookies).has_google_login():
                with store.locked(self.profile.name):
                    latest = store.load(self.profile.name)
                    latest.cookies = store.merge_from_browser(latest.cookies, cookies)
                    latest.extracted_at = time.time()
                    store.save(latest)
        self._stack.close()

    def open(self, url: str, wait_until: str = "domcontentloaded", timeout_ms: int = 60000):
        page = self.context.new_page()
        page.goto(url, wait_until=wait_until, timeout=timeout_ms)
        return page

    @staticmethod
    def json_response(page, url_part: str, action: Callable[[], Any], timeout_ms: int = 120000) -> Any:
        """Run `action` (clicks in the page) and return the decoded JSON of the first response whose URL contains `url_part`."""
        with page.expect_response(lambda r: url_part in r.url, timeout=timeout_ms) as info:
            action()
        response = info.value
        text = response.text()
        if response.status >= 400:
            raise GCreativeError(f"The page's own request to {url_part} failed with HTTP {response.status}: {text[:300]}")
        if text.startswith(")]}'"):
            text = text[text.index("\n") + 1 :]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
