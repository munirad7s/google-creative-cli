from functools import wraps
from inspect import getmembers, isfunction, signature

from gcreative.output import run
from gcreative.session import GoogleSession

from .client import FlowClient


def bind(method, cli):
    @wraps(method)
    def action(*args, **kwargs):
        def execute():
            with GoogleSession() as session:
                return method(FlowClient(session), *args, **kwargs)

        return run(execute) if cli else execute()

    sig = signature(method)
    action.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:])
    return action


def actions(cli=False):
    for name, method in getmembers(FlowClient, isfunction):
        if not name.startswith("_"):
            yield name, bind(method, cli)
