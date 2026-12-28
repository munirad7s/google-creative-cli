"""Start Chrome on a saved profile and talk to it over the DevTools protocol.

Chrome is started the way a person would start it, plus a local debugging port. No automation
flags, no changed user agent, nothing that hides that this is Chrome: Google's sign-in refuses
automation-controlled browsers, and this tool does not try to look like something it is not.
"""

import contextlib
import fcntl
import hashlib
import itertools
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from websockets.sync.client import connect

from gcreative import paths
from gcreative.errors import GCreativeError, ProfileBusy

WINDOW_GRACE = 10.0  # seconds a Chrome that is just closing gets before its profile counts as in use
IN_USE = (
    "A Chrome window with the saved login is open ({}). Quit that Chrome (on a Mac press Cmd+Q, closing the "
    "window is not enough) and run the command again."
)

CHROME_CANDIDATES = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
)


def find_chrome() -> str:
    explicit = os.environ.get("GCREATIVE_CHROME")
    if explicit:
        return explicit
    for candidate in CHROME_CANDIDATES:
        found = shutil.which(candidate) or (candidate if Path(candidate).exists() else None)
        if found:
            return found
    raise GCreativeError("Chrome not found. Install Google Chrome or set GCREATIVE_CHROME.")


def _active_port(user_data_dir: Path, process: subprocess.Popen, timeout: float = 30) -> int:
    """Chrome picks its own debugging port (`--remote-debugging-port=0`) and writes it here."""
    marker = user_data_dir / "DevToolsActivePort"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise GCreativeError(f"Chrome exited at start (code {process.returncode}).")
        with contextlib.suppress(OSError, ValueError, IndexError):
            return int(marker.read_text().splitlines()[0])
        time.sleep(0.2)
    raise GCreativeError("Chrome started but did not report its DevTools port.")


def _singleton_owner_alive(user_data_dir: Path) -> bool:
    lock = user_data_dir / "SingletonLock"
    if not lock.is_symlink():
        return False
    target = os.readlink(lock)
    host, _, pid = target.rpartition("-")
    if host != socket.gethostname() or not pid.isdigit():
        return True
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _lock_path(user_data_dir: Path) -> Path:
    locks = paths.home() / "locks"
    locks.mkdir(exist_ok=True)
    return locks / (hashlib.sha1(str(user_data_dir.resolve()).encode()).hexdigest()[:16] + ".lock")


def window_open(user_data_dir: Path) -> bool:
    """True when a Chrome that no gcreative command started is running on this profile."""
    if not _singleton_owner_alive(user_data_dir):
        return False
    with open(_lock_path(user_data_dir), "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        fcntl.flock(handle, fcntl.LOCK_UN)
    return True


@contextlib.contextmanager
def profile_lock(user_data_dir: Path, wait_seconds: float | None = None) -> Iterator[None]:
    """One gcreative process at a time per Chrome profile, and never beside a running Chrome on it.

    Another gcreative command finishes by itself, so that is worth waiting for. A person's window is not:
    after a short grace the command says what to do instead of standing still.
    """
    if wait_seconds is None:
        wait_seconds = float(os.environ.get("GCREATIVE_LOCK_WAIT", "600"))
    with open(_lock_path(user_data_dir), "w") as handle:
        deadline = time.monotonic() + wait_seconds
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise ProfileBusy(f"Another gcreative process is using {user_data_dir}.")
                time.sleep(0.5)
        grace = time.monotonic() + min(wait_seconds, WINDOW_GRACE)
        while _singleton_owner_alive(user_data_dir):
            if time.monotonic() > grace:
                raise ProfileBusy(IN_USE.format(user_data_dir))
            time.sleep(0.3)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class Cdp:
    """Minimal synchronous DevTools client for one websocket target."""

    def __init__(self, ws_url: str):
        self._stack = contextlib.ExitStack()
        self._ws = self._stack.enter_context(connect(ws_url, max_size=64 * 1024 * 1024, open_timeout=20))
        self._ids = itertools.count(1)

    def send(self, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        msg_id = next(self._ids)
        self._ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise GCreativeError(f"Chrome did not answer {method} in time.")
            message = json.loads(self._ws.recv(timeout=remaining))
            if message.get("id") == msg_id:
                if "error" in message:
                    raise GCreativeError(f"Chrome refused {method}: {message['error'].get('message')}")
                return message.get("result", {})

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._stack.close()


@dataclass
class RunningChrome:
    process: subprocess.Popen
    port: int
    user_data_dir: Path

    @property
    def http(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def version(self) -> dict:
        with urllib.request.urlopen(f"{self.http}/json/version", timeout=5) as r:
            return json.loads(r.read())

    def browser_cdp(self) -> Cdp:
        return Cdp(self.version()["webSocketDebuggerUrl"])

    def open_tab(self, url: str) -> dict:
        req = urllib.request.Request(f"{self.http}/json/new?{url}", method="PUT")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def tabs(self) -> list[dict]:
        with urllib.request.urlopen(f"{self.http}/json/list", timeout=5) as r:
            return [t for t in json.loads(r.read()) if t.get("type") == "page"]

    def all_cookies(self) -> list[dict]:
        cdp = self.browser_cdp()
        try:
            raw = cdp.send("Storage.getCookies").get("cookies", [])
        finally:
            cdp.close()
        return [
            {
                "name": c["name"],
                "value": c["value"],
                "domain": c["domain"],
                "path": c.get("path", "/"),
                "expires": c.get("expires", -1),
                "secure": c.get("secure", False),
                "httpOnly": c.get("httpOnly", False),
            }
            for c in raw
        ]


def _wait_for_devtools(chrome: RunningChrome, timeout: float = 30) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if chrome.process.poll() is not None:
            raise GCreativeError(f"Chrome exited at start (code {chrome.process.returncode}).")
        with contextlib.suppress(OSError, ValueError):
            chrome.version()
            return
        time.sleep(0.3)
    raise GCreativeError("Chrome started but its DevTools port did not open.")


def open_window(user_data_dir: Path, url: str) -> subprocess.Popen | None:
    """Open `url` in an ordinary Chrome window on the saved profile: no debugging port, nothing attached to it.

    If a window of that profile is already open, it gets a new tab. None where there is no screen or Chrome
    does not start.
    """
    if sys.platform.startswith("linux") and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return None
    user_data_dir.mkdir(parents=True, exist_ok=True)
    try:
        process = subprocess.Popen(
            [
                find_chrome(),
                f"--user-data-dir={user_data_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        return None
    with contextlib.suppress(subprocess.TimeoutExpired):
        if process.wait(timeout=2):
            return None
    return process


def headless_default() -> bool:
    return os.environ.get("GCREATIVE_HEADED", "") not in ("1", "true", "yes")


@contextlib.contextmanager
def launch(user_data_dir: Path, headless: bool = True, start_url: str = "about:blank") -> Iterator[RunningChrome]:
    user_data_dir.mkdir(parents=True, exist_ok=True)
    with profile_lock(user_data_dir):
        (user_data_dir / "DevToolsActivePort").unlink(missing_ok=True)
        args = [
            find_chrome(),
            f"--user-data-dir={user_data_dir}",
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=0",
            "--remote-allow-origins=http://127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
        ]
        if headless:
            args.append("--headless=new")
        args.append(start_url)
        process = subprocess.Popen(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
        try:
            chrome = RunningChrome(process, _active_port(user_data_dir, process), user_data_dir)
        except BaseException:
            _kill(process)
            raise
        try:
            _wait_for_devtools(chrome)
            yield chrome
        finally:
            _shutdown(chrome)


def _shutdown(chrome: RunningChrome) -> None:
    """Close through DevTools first so Chrome writes its cookies to disk, then make sure it is gone."""
    with contextlib.suppress(Exception):
        cdp = chrome.browser_cdp()
        cdp._ws.send(json.dumps({"id": 0, "method": "Browser.close"}))
        cdp.close()
    try:
        chrome.process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        _kill(chrome.process)


def _kill(process: subprocess.Popen) -> None:
    for sig, grace in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, sig)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(timeout=grace)
            return
