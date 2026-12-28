"""Sign-in and renewal on computers where Google ties the login to Chrome (seen on macOS)."""

import contextlib
import os
import socket
import time
from unittest.mock import Mock

import httpx
import pytest

from gcreative.auth import chrome, login, store
from gcreative.errors import AuthExpired, NotLoggedIn, ProfileBusy
from gcreative.session import GoogleSession


def cookie(name, minutes=600, value="v"):
    return {"name": name, "value": value, "domain": ".google.com", "path": "/", "expires": time.time() + minutes * 60}


SIGNED_IN = [cookie("SAPISID"), cookie("__Secure-1PSID")]
SIGNIN = "https://accounts.google.com/ServiceLogin?continue=x"


def session(monkeypatch, cookies, answers):
    """A saved login, a Google that answers in order, and a record of how the login was renewed."""
    store.save(store.Profile(name="default", cookies=cookies))
    s = GoogleSession("default")
    renewed = []
    monkeypatch.setattr(s, "_rotate", lambda: renewed.append("http") or True)
    monkeypatch.setattr(
        login, "headless_refresh", lambda name: renewed.append("chrome") or store.Profile("default", SIGNED_IN)
    )
    replies = iter(answers)

    def reply(request):
        status = next(replies)
        return httpx.Response(status, headers={"location": SIGNIN} if status == 302 else {})

    s.client = httpx.Client(transport=httpx.MockTransport(reply))
    return s, renewed


def test_login_that_only_chrome_can_renew(monkeypatch):
    s, renewed = session(monkeypatch, [*SIGNED_IN, cookie("__Secure-1PSIDRTS", -5)], [302, 200])
    assert s.request("GET", "https://aistudio.google.com/apps").status_code == 200
    assert renewed == ["chrome"]
    s, renewed = session(monkeypatch, [*SIGNED_IN, cookie("__Secure-1PSIDRTS", 9)], [302, 200])
    assert s.request("GET", "https://aistudio.google.com/apps").status_code == 200
    assert renewed == ["http"]


def test_chrome_steps_in_when_the_rotation_was_not_enough(monkeypatch):
    s, renewed = session(monkeypatch, SIGNED_IN, [302, 302, 200])
    assert s.request("GET", "https://aistudio.google.com/apps").status_code == 200
    assert renewed == ["http", "chrome"]
    s, renewed = session(monkeypatch, SIGNED_IN, [302, 302, 302])
    with pytest.raises(AuthExpired):
        s.request("GET", "https://aistudio.google.com/apps")
    assert renewed == ["http", "chrome"]


def test_a_refusal_of_the_service_starts_no_chrome(monkeypatch):
    s, renewed = session(monkeypatch, SIGNED_IN, [401, 401])
    assert s.request("GET", "https://x.clients6.google.com/a").status_code == 401
    assert renewed == ["http"]


def test_status_tells_when_the_login_needs_renewal():
    store.save(store.Profile(name="default", cookies=SIGNED_IN))
    assert login.status()["session"] == "ready"
    store.save(store.Profile(name="default", cookies=[*SIGNED_IN, cookie("__Secure-3PSIDRTS", -1)]))
    assert login.status()["session"] == "renews on the next call"


class Window:
    """A Chrome that shows the given tabs, one list per look."""

    def __init__(self, looks, cookies=()):
        self.looks, self.cookies, self.opened = list(looks), list(cookies), []

    def tabs(self):
        return [{"url": u} for u in (self.looks.pop(0) if len(self.looks) > 1 else self.looks[0])]

    def all_cookies(self):
        return self.cookies

    def open_tab(self, url):
        self.opened.append(url)
        return {"webSocketDebuggerUrl": "ws://127.0.0.1:1/x"}


@pytest.fixture
def windows(monkeypatch):
    queue, starts = [], []

    @contextlib.contextmanager
    def launch(folder, headless=True, start_url="about:blank"):
        starts.append("hidden" if headless else "watched")
        yield queue.pop(0)

    monkeypatch.setattr(chrome, "launch", launch)
    monkeypatch.setattr(login, "_visit", lambda running, urls, settle=0: None)
    monkeypatch.setattr(login, "account_email", lambda profile: "me@example.com")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    return queue, starts


def test_rejected_sign_in_moves_to_an_ordinary_window(windows, monkeypatch, capsys):
    queue, starts = windows
    queue += [
        Window([[], ["https://accounts.google.com/v3/signin/identifier"], ["https://accounts.google.com/v3/signin/rejected?x=1"]]),
        Window([[]], SIGNED_IN),
    ]
    process = Mock(poll=Mock(side_effect=[None, None, 0, 0]))
    still_open = iter([True, False])
    monkeypatch.setattr(chrome, "open_window", lambda folder, url: starts.append(url) or process)
    monkeypatch.setattr(chrome, "window_open", lambda folder: next(still_open))
    saved = login.interactive_login("default")
    assert saved.has_google_login() and store.load("default").email == "me@example.com"
    assert starts == ["watched", login.GOOGLE_SIGNIN, "hidden"]
    assert "Cmd+Q" in capsys.readouterr().err


def test_closing_the_window_early_is_said_plainly(windows):
    queue, _ = windows
    queue.append(Window([["https://accounts.google.com/v3/signin/identifier"], []]))
    with pytest.raises(NotLoggedIn, match="closed before the Google sign-in was finished"):
        login.interactive_login("default")


def running_here(folder):
    folder.mkdir()
    (folder / "SingletonLock").symlink_to(f"{socket.gethostname()}-{os.getpid()}")
    return folder


def test_an_open_window_is_reported_at_once_instead_of_waiting(tmp_path, monkeypatch):
    monkeypatch.setattr(chrome, "WINDOW_GRACE", 0.01)
    folder = running_here(tmp_path / "profile")
    assert chrome.window_open(folder)
    begin = time.monotonic()
    with pytest.raises(ProfileBusy, match="Cmd"), chrome.profile_lock(folder):
        pass
    assert time.monotonic() - begin < 3


def test_chrome_started_by_the_tool_is_not_a_persons_window(tmp_path):
    folder = tmp_path / "profile"
    with chrome.profile_lock(folder):
        running_here(folder)
        assert not chrome.window_open(folder)
    assert chrome.window_open(folder)


def test_ordinary_window_has_no_debugging_port(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(chrome, "find_chrome", lambda: "chrome")
    monkeypatch.setattr(
        chrome.subprocess, "Popen", lambda args, **_: calls.append(args) or Mock(wait=Mock(return_value=0))
    )
    monkeypatch.setattr(chrome.sys, "platform", "linux")
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        monkeypatch.delenv(name, raising=False)
    assert chrome.open_window(tmp_path, "https://x.test") is None and calls == []
    monkeypatch.setenv("DISPLAY", ":0")
    assert chrome.open_window(tmp_path, "https://x.test")
    assert calls[0][-1] == "https://x.test" and not [a for a in calls[0] if "remote" in a or "automation" in a]
