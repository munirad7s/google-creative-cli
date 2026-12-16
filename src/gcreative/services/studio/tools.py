import inspect
from functools import wraps

from gcreative.session import GoogleSession

from .client import StudioClient


def _bind(method):
    @wraps(method)
    def action(*args, **kwargs):
        with GoogleSession() as session:
            return method(StudioClient(session), *args, **kwargs)

    signature = inspect.signature(method)
    action.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    return action


def actions():
    for name, method in inspect.getmembers(StudioClient, inspect.isfunction):
        if not name.startswith("_"):
            yield name, _bind(method)


def register(mcp):
    for name, action in actions():
        mcp.tool(name="studio_" + name)(action)
