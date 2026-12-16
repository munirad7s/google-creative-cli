import json
import socket
import threading

import pytest

from gcreative.errors import GCreativeError
from gcreative.services.music import player


def test_tracks_from_clips_skips_songs_without_audio():
    clips = [
        {"id": "a", "title": "One", "audio_url": "https://media.flowmusic.app/clips/a.m4a"},
        {"id": "b", "title": "Pending", "audio_url": None},
        None,
        {"id": "c", "audio_url": "https://media.flowmusic.app/clips/c.m4a"},
    ]
    assert player.tracks_from_clips(clips) == [
        {"id": "a", "title": "One", "url": "https://media.flowmusic.app/clips/a.m4a"},
        {"id": "c", "title": "Untitled", "url": "https://media.flowmusic.app/clips/c.m4a"},
    ]


def test_tracks_from_clips_blocks_playlist_injection():
    clips = [
        {"id": "a", "title": "Song\n/etc/passwd", "audio_url": "https://media.flowmusic.app/clips/a.m4a"},
        {"id": "b", "title": "Local", "audio_url": "file:///etc/passwd"},
        {"id": "c", "title": "Split", "audio_url": "https://x/c.m4a\nfile:///etc/passwd"},
    ]
    assert player.tracks_from_clips(clips) == [
        {"id": "a", "title": "Song /etc/passwd", "url": "https://media.flowmusic.app/clips/a.m4a"}
    ]


def test_play_background_starts_mpv_with_playlist(monkeypatch):
    started = {}

    class FakePopen:
        pid = 4242

        def __init__(self, args, **kwargs):
            started["args"] = args
            started["kwargs"] = kwargs

    monkeypatch.setattr(player.shutil, "which", lambda name: "/usr/bin/mpv" if name == "mpv" else None)
    monkeypatch.setattr(player.subprocess, "Popen", FakePopen)
    tracks = [{"id": "a", "title": "One", "url": "https://x/a.m4a"}]
    out = player.play(tracks, background=True, loop=True)
    assert out == {"player": "mpv", "background": True, "tracks": ["One"], "pid": 4242}
    assert started["args"][0] == "/usr/bin/mpv"
    assert "--loop-playlist=inf" in started["args"]
    assert started["kwargs"]["start_new_session"] is True
    m3u = (player.paths.home() / "now-playing.m3u").read_text()
    assert "#EXTINF:-1,One\nhttps://x/a.m4a" in m3u
    assert json.loads(player.state_path().read_text()) == tracks


def test_play_needs_mpv_and_tracks(monkeypatch):
    monkeypatch.setattr(player.shutil, "which", lambda name: None)
    with pytest.raises(GCreativeError, match="No playable"):
        player.play([])
    with pytest.raises(GCreativeError, match="mpv"):
        player.play([{"id": "a", "title": "One", "url": "u"}])


def test_control_talks_to_mpv_ipc():
    player.state_path().write_text(json.dumps([{"id": "a", "title": "One", "url": "u"}]))
    props = {"playlist-pos": 0, "pause": False, "time-pos": 3.5, "duration": None}
    commands = []
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(player.socket_path()))
    server.listen()

    def serve():
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                request = json.loads(conn.recv(65536).split(b"\n")[0])
                command = request["command"]
                commands.append(command)
                conn.sendall(b'{"event":"idle"}\n')
                if command[0] == "set_property":
                    props[command[1]] = command[2]
                    reply = {"error": "success", "request_id": 1}
                elif command[0] == "get_property" and props.get(command[1]) is None:
                    reply = {"error": "property unavailable", "request_id": 1}
                else:
                    reply = {"error": "success", "data": props.get(command[1]), "request_id": 1}
                conn.sendall(json.dumps(reply).encode() + b"\n")

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        out = player.control("pause")
    finally:
        server.close()
    assert ["set_property", "pause", True] in commands
    assert out == {
        "title": "One",
        "id": "a",
        "position": "1/1",
        "paused": True,
        "time_s": 3.5,
        "duration_s": None,
    }


def test_control_without_player_and_bad_action():
    with pytest.raises(GCreativeError, match="Nothing is playing"):
        player.control("now")
    assert player.control("stop") == {"stopped": False}
    with pytest.raises(GCreativeError, match="action must be"):
        player.control("louder")
