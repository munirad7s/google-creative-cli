"""Checks for values that come from an MCP client, which may be a model reading untrusted text.

The CLI trusts its user with any local path. The MCP server calls `untrusted()` at start, and from then on
uploads must come from the allowed folders and downloads must stay inside the downloads folder.
"""

import os
import re
from pathlib import Path

from gcreative import paths
from gcreative.errors import GCreativeError

MAX_UPLOAD_BYTES = 1024**3
KINDS = {
    "image": {".png", ".jpg", ".jpeg", ".webp", ".gif"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".aif", ".aiff"},
    "video": {".mp4", ".mov", ".webm", ".m4v"},
    "document": {
        ".pdf",
        ".txt",
        ".md",
        ".csv",
        ".json",
        ".html",
        ".css",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".py",
    },
}
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@+=,-]*")
_untrusted = False


def untrusted() -> None:
    global _untrusted
    _untrusted = True


def upload_roots() -> list[Path]:
    configured = os.environ.get("GCREATIVE_UPLOAD_DIRS")
    if configured:
        return [Path(p).expanduser().resolve() for p in configured.split(os.pathsep) if p]
    return [paths.downloads_dir().resolve(), (paths.home() / "uploads").resolve()]


def _inside(path: Path, roots: list[Path]) -> bool:
    return any(path == root or path.is_relative_to(root) for root in roots)


def upload_file(path: str | os.PathLike, *kinds: str) -> Path:
    """A local file that may be sent to a service: a regular media or document file of an allowed kind."""
    given = Path(path).expanduser()
    if given.is_symlink():
        raise GCreativeError(f"Refusing to upload a symbolic link: {given}")
    resolved = given.resolve()
    if not resolved.is_file():
        raise GCreativeError(f"Not a file: {given}")
    allowed = set().union(*(KINDS[k] for k in kinds or KINDS))
    if resolved.suffix.lower() not in allowed:
        raise GCreativeError(
            f"Refusing to upload {resolved.suffix or 'this file type'}; allowed: {' '.join(sorted(allowed))}"
        )
    if resolved.stat().st_size > MAX_UPLOAD_BYTES:
        raise GCreativeError("File is larger than 1 GiB.")
    if _untrusted and not _inside(resolved, upload_roots()):
        raise GCreativeError(
            f"Uploads through MCP must come from {os.pathsep.join(map(str, upload_roots()))}. "
            "Copy the file there or set GCREATIVE_UPLOAD_DIRS."
        )
    return resolved


def output_file(path: str | os.PathLike | None, default: Path) -> Path:
    """Where a download may be written. Through MCP: inside the downloads folder, never over a file."""
    target = Path(path).expanduser() if path else default
    if not _untrusted:
        return target
    root = paths.downloads_dir().resolve()
    resolved = (target if target.is_absolute() else root / target).resolve()
    if not _inside(resolved, [root]):
        raise GCreativeError(f"Downloads through MCP must stay inside {root}.")
    if resolved.exists() or resolved.is_symlink():
        raise GCreativeError(f"Refusing to overwrite {resolved}.")
    return resolved


def output_dir(path: str | os.PathLike | None, default: Path) -> Path:
    """A folder for several downloads. Through MCP: inside the downloads folder and not a link."""
    target = Path(path).expanduser() if path else default
    if not _untrusted:
        return target
    root = paths.downloads_dir().resolve()
    resolved = (target if target.is_absolute() else root / target).resolve()
    if not _inside(resolved, [root]) or target.is_symlink():
        raise GCreativeError(f"Downloads through MCP must stay inside {root}.")
    return resolved


def segment(value: str, what: str = "ID") -> str:
    """One URL path segment taken from a caller: no slashes, dots-only names, queries or fragments."""
    if not isinstance(value, str) or not _SEGMENT.fullmatch(value):
        raise GCreativeError(f"Invalid {what}: {value!r}")
    return value


def single_line(text: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()
