"""When Google does not accept a message from an automated page, a person sends it with one click.

AI Studio fills its text field from the address (`?prompt=`). This module prepares that page and opens it in an
ordinary Chrome window: no debugging port, nothing attached to it. Pressing Send stays with the person. The
caller then notices the start over plain HTTP. Nothing here tries to pass as a person.
"""

import sys
from pathlib import Path
from urllib.parse import quote

from gcreative.auth import chrome, store

LIMIT = 15000  # Google answers longer addresses with an error page (15,372 characters worked, 26,300 did not)


def address(page: str, text: str = "") -> str:
    return f"{page}?prompt={quote(text, safe='')}" if text else page


def fits(page: str, text: str) -> bool:
    return len(address(page, text)) <= LIMIT


def folder(profile: str) -> Path:
    return Path(store.load(profile).chrome_profile_dir)


def open_page(profile: str, url: str) -> bool:
    return chrome.open_window(folder(profile), url) is not None


def account(profile: str) -> str:
    return store.load(profile).email or "the same Google account"


def say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)
