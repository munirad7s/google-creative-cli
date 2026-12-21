import functools
import importlib
import inspect
import os

from fastmcp import FastMCP

from gcreative import safety
from gcreative.auth import login as auth_login
from gcreative.services import SERVICES

INSTRUCTIONS = """Google Flow (video and images), Google Flow Music (songs), Google AI Studio apps (Build) and
Pomelli (marketing content) through the user's own Google login. Tools are prefixed by service:
flow_*, music_*, studio_*, pomelli_*. Start with auth_status if a call reports a login problem.
Creating media spends the user's credits on that service; list and read tools are free."""

mcp = FastMCP("gcreative", instructions=INSTRUCTIONS)


@mcp.tool
def auth_status(profile: str | None = None) -> dict:
    """Which Google account is saved and which of the four services it can use."""
    return auth_login.status(profile)


@mcp.tool
def auth_refresh(profile: str | None = None, browser: bool = False) -> dict:
    """Renew the saved login now. browser=True runs a hidden Chrome pass on the saved profile."""
    from gcreative.session import GoogleSession

    with GoogleSession(profile) as session:
        session.refresh(force_browser=browser)
    return auth_login.status(profile)


class _Collector:
    """Stands in for FastMCP in compact mode: records each service tool instead of publishing it."""

    def __init__(self):
        self.tools: dict[str, object] = {}

    def tool(self, fn=None, *, name: str | None = None, **_):
        if fn is None or isinstance(fn, str):
            chosen = fn if isinstance(fn, str) else name
            return lambda f: self._add(f, chosen)
        return self._add(fn, name)

    def _add(self, fn, name):
        self.tools[name or fn.__name__] = fn
        return fn


def _ids_checked(fn):
    """IDs a model passes end up in URL paths; each must be one plain path segment."""
    signature = inspect.signature(fn)

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        for name, value in signature.bind_partial(*args, **kwargs).arguments.items():
            if name.endswith(("_id", "_ids")) or name == "username":
                for item in value if isinstance(value, list) else [value]:
                    if item is not None:
                        safety.segment(item, name)
        return fn(*args, **kwargs)

    return wrapper


class _IdGuard:
    def __init__(self, target):
        self.target = target

    def tool(self, fn=None, **options):
        if fn is None:
            return lambda f: self.target.tool(_ids_checked(f), **options)
        return self.target.tool(_ids_checked(fn), **options)


_PATH_IDS = {"music"}
_enabled = {k.strip() for k in (os.environ.get("GCREATIVE_MCP_SERVICES") or ",".join(SERVICES)).split(",") if k.strip()}
_compact = os.environ.get("GCREATIVE_MCP_MODE", "full") == "compact"
_actions = _Collector()

for _key in SERVICES:
    if _key not in _enabled:
        continue
    try:
        _target = _actions if _compact else mcp
        importlib.import_module(f"gcreative.services.{_key}.tools").register(
            _IdGuard(_target) if _key in _PATH_IDS else _target
        )
    except ModuleNotFoundError:
        continue


def _type_name(annotation) -> str:
    if annotation is inspect.Parameter.empty:
        return "any"
    if isinstance(annotation, type):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _summary(fn) -> str:
    return (inspect.getdoc(fn) or "").split("\n\n")[0].replace("\n", " ")


if _compact:

    @mcp.tool
    def gcreative_actions(service: str | None = None, search: str | None = None) -> list[dict]:
        """List the available actions (flow_*, music_*, studio_*, pomelli_*) with a one-line summary.
        Filter by service key and/or a search word. Then call gcreative_describe for one action's
        parameters and gcreative_run to execute it."""
        out = []
        for name, fn in sorted(_actions.tools.items()):
            if service and not name.startswith(service + "_"):
                continue
            summary = _summary(fn)
            if search and search.lower() not in (name + " " + summary).lower():
                continue
            out.append({"action": name, "summary": summary})
        return out

    @mcp.tool
    def gcreative_describe(action: str) -> dict:
        """Full description and parameters of one action from gcreative_actions."""
        fn = _actions.tools.get(action)
        if fn is None:
            raise ValueError(f"Unknown action {action}. Call gcreative_actions first.")
        params = {
            p.name: {
                "type": _type_name(p.annotation),
                "default": None if p.default is p.empty else p.default,
                "required": p.default is p.empty,
            }
            for p in inspect.signature(fn).parameters.values()
        }
        return {"action": action, "description": inspect.getdoc(fn) or "", "parameters": params}

    @mcp.tool
    def gcreative_run(action: str, arguments: dict | None = None):
        """Run one action from gcreative_actions with its arguments as an object. Actions that create
        media spend credits on that service, as their description says."""
        fn = _actions.tools.get(action)
        if fn is None:
            raise ValueError(f"Unknown action {action}. Call gcreative_actions first.")
        return fn(**(arguments or {}))


def main() -> None:
    safety.untrusted()
    mcp.run()


if __name__ == "__main__":
    main()
