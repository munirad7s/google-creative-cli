import json
import sys
from typing import Any

import typer

from gcreative.errors import GCreativeError


def emit(data: Any) -> None:
    print(json.dumps(data, indent=1, ensure_ascii=False, default=str))


def run(fn, *args, **kwargs) -> None:
    """Run a CLI action, print its result as JSON, turn our errors into a clean exit."""
    try:
        emit(fn(*args, **kwargs))
    except GCreativeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
