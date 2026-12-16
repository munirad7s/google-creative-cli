"""Local playback of Flow Music songs through mpv, controllable over mpv's IPC socket."""

import json
import os
import random
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any

from gcreative import paths, safety
from gcreative.errors import GCreativeError

ACTIONS = ("pause", "resume", "next", "prev", "stop", "now")


def socket_path() -> Path:
    return paths.home() / "mpv.sock"


def state_path() -> Path:
    return paths.home() / "now-playing.json"


def tracks_from_clips(clips: list[dict[str, Any] | None]) -> list[dict[str, str]]:
    """Titles and URLs come from the service and go into an m3u file: one line each, HTTPS only."""
    tracks = []
    for clip in clips:
        if not isinstance(clip, dict) or not isinstance(clip.get("audio_url"), str):
            continue
        url = clip["audio_url"]
        if not url.startswith("https://") or safety.single_line(url) != url:
            continue
        title = safety.single_line(str(clip.get("title") or "")) or "Untitled"
        tracks.append({"id": safety.single_line(str(clip.get("id", ""))), "title": title, "url": url})
    return tracks


def _write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)


def resolve_tracks(
    client,
    *,
    clip_ids: list[str] | None = None,
    playlist_id: str | None = None,
    mine: int = 0,
    favorites: int = 0,
) -> list[dict[str, str]]:
    clips: list[dict[str, Any] | None] = []
    if clip_ids:
        found = client.songs_get(clip_ids)
        clips += [found.get(cid) for cid in clip_ids] if isinstance(found, dict) else []
    if playlist_id:
        clips += [entry.get("clip") for entry in client.playlist_clips(playlist_id, limit=200, resolve=True)]
    if mine:
        clips += client.song_list(limit=mine)
    if favorites:
        clips += client.song_favorites(limit=favorites)
    return tracks_from_clips(clips)


def _ipc(*command: Any) -> Any:
    sock_file = socket_path()
    if not sock_file.exists():
        raise GCreativeError("Nothing is playing.")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.connect(str(sock_file))
        except (ConnectionRefusedError, FileNotFoundError):
            sock_file.unlink(missing_ok=True)
            raise GCreativeError("Nothing is playing.") from None
        sock.settimeout(5)
        sock.sendall(json.dumps({"command": list(command), "request_id": 1}).encode() + b"\n")
        buffer = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                return None
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                message = json.loads(line)
                if message.get("request_id") != 1:
                    continue
                if message.get("error") == "property unavailable":
                    return None
                if message.get("error") != "success":
                    raise GCreativeError(f"mpv refused {command[0]}: {message.get('error')}")
                return message.get("data")


def _stop_running() -> bool:
    try:
        _ipc("quit")
    except GCreativeError:
        return False
    return True


def play(
    tracks: list[dict[str, str]], *, background: bool = False, shuffle: bool = False, loop: bool = False
) -> dict[str, Any]:
    if not tracks:
        raise GCreativeError("No playable songs found.")
    mpv = shutil.which("mpv")
    if not mpv:
        raise GCreativeError("Playback needs mpv: sudo apt install mpv")
    _stop_running()
    if shuffle:
        tracks = random.sample(tracks, len(tracks))
    playlist = paths.home() / "now-playing.m3u"
    lines = ["#EXTM3U"]
    for track in tracks:
        lines += [f"#EXTINF:-1,{track['title']}", track["url"]]
    _write_private(playlist, "\n".join(lines) + "\n")
    _write_private(state_path(), json.dumps(tracks))
    args = [mpv, "--no-video", f"--input-ipc-server={socket_path()}", f"--playlist={playlist}"]
    if loop:
        args.append("--loop-playlist=inf")
    summary = {"player": "mpv", "background": background, "tracks": [t["title"] for t in tracks]}
    if background:
        proc = subprocess.Popen(
            [*args, "--really-quiet"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return {**summary, "pid": proc.pid}
    subprocess.run(args, check=False)
    return summary


def control(action: str) -> dict[str, Any]:
    if action not in ACTIONS:
        raise GCreativeError(f"action must be one of: {', '.join(ACTIONS)}")
    if action == "stop":
        return {"stopped": _stop_running()}
    if action in ("pause", "resume"):
        _ipc("set_property", "pause", action == "pause")
    elif action in ("next", "prev"):
        _ipc("playlist-next" if action == "next" else "playlist-prev", "force")
        _ipc("set_property", "pause", False)
    return now_playing()


def now_playing() -> dict[str, Any]:
    position = _ipc("get_property", "playlist-pos")
    tracks = json.loads(state_path().read_text()) if state_path().exists() else []
    track = tracks[position] if isinstance(position, int) and 0 <= position < len(tracks) else {}
    return {
        "title": track.get("title"),
        "id": track.get("id"),
        "position": f"{position + 1}/{len(tracks)}" if isinstance(position, int) else None,
        "paused": _ipc("get_property", "pause"),
        "time_s": _ipc("get_property", "time-pos"),
        "duration_s": _ipc("get_property", "duration"),
    }
