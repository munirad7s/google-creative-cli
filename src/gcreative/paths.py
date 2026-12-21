import os
import re
from pathlib import Path

from gcreative.errors import GCreativeError


def home() -> Path:
    root = Path(os.environ.get("GCREATIVE_HOME", Path.home() / ".gcreative"))
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.stat().st_uid == os.getuid() and root.stat().st_mode & 0o077:
        root.chmod(0o700)
    return root


def profile_name(profile: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", profile or ""):
        raise GCreativeError(f"Invalid profile name {profile!r}: use letters, digits, '.', '_' or '-'.")
    return profile


def profile_dir(profile: str) -> Path:
    path = home() / "profiles" / profile_name(profile)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def default_chrome_profile_dir(profile: str) -> Path:
    return home() / "chrome-profiles" / profile_name(profile)


def downloads_dir() -> Path:
    path = Path(os.environ.get("GCREATIVE_DOWNLOADS", home() / "downloads"))
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path


def active_profile() -> str:
    return os.environ.get("GCREATIVE_PROFILE") or "default"
