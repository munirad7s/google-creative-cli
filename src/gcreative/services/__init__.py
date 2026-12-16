"""Registry of the Google creative services. Each service is a package with:

- client.py  the Python API (plain HTTP through GoogleSession; guarded actions through browser.Bridge)
- cli.py     `app = typer.Typer(...)`, mounted as `gcreative <key> …`
- tools.py   `register(mcp)` adding MCP tools named `<key>_<verb>`
"""

import importlib
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class ServiceInfo:
    key: str
    title: str
    home_url: str
    own_login: bool = False
    login_url: str = ""
    session_check: Callable[[list[dict]], bool] | None = None
    cookie_domains: tuple[str, ...] = ()

    def logged_in(self, cookies: list[dict]) -> bool:
        if self.session_check:
            return self.session_check(cookies)
        return any(c["name"] == "SAPISID" for c in cookies)


def _music_session(cookies: list[dict]) -> bool:
    from gcreative.services.music.auth import has_session

    return has_session(cookies)


SERVICES: dict[str, ServiceInfo] = {
    "flow": ServiceInfo("flow", "Google Flow", "https://flow.google.com/"),
    "music": ServiceInfo(
        "music",
        "Google Flow Music",
        "https://www.flowmusic.app/",
        own_login=True,
        login_url="https://www.flowmusic.app/",
        session_check=_music_session,
        cookie_domains=("flowmusic.app", "flowmusic.google"),
    ),
    "studio": ServiceInfo("studio", "Google AI Studio apps", "https://aistudio.google.com/apps"),
    "pomelli": ServiceInfo("pomelli", "Pomelli", "https://labs.google.com/pomelli/"),
}


def module(key: str, part: str):
    return importlib.import_module(f"gcreative.services.{key}.{part}")
