import pytest

from gcreative import paths, safety
from gcreative.errors import GCreativeError


@pytest.fixture
def mcp_mode(monkeypatch):
    monkeypatch.setattr(safety, "_untrusted", True)


def test_segment_rejects_path_tricks():
    assert safety.segment("62eb43b5-7aab-4036-86a3-c677a98d0d2d") == "62eb43b5-7aab-4036-86a3-c677a98d0d2d"
    for bad in ["..", "x/../../users/me", "a?b=1", "a#b", "", ".hidden", "a b", "a\\b", "%2e%2e"]:
        with pytest.raises(GCreativeError):
            safety.segment(bad)


def test_upload_checks_type_symlink_and_mcp_roots(tmp_path, mcp_mode, monkeypatch):
    song = tmp_path / "song.mp3"
    song.write_bytes(b"ID3")
    key = tmp_path / "id_rsa"
    key.write_text("secret")
    with pytest.raises(GCreativeError, match="allowed"):
        safety.upload_file(key, "audio")
    with pytest.raises(GCreativeError, match="must come from"):
        safety.upload_file(song, "audio")
    monkeypatch.setenv("GCREATIVE_UPLOAD_DIRS", str(tmp_path))
    assert safety.upload_file(song, "audio") == song.resolve()
    link = tmp_path / "link.mp3"
    link.symlink_to(song)
    with pytest.raises(GCreativeError, match="symbolic link"):
        safety.upload_file(link, "audio")


def test_upload_from_cli_is_not_limited_to_roots(tmp_path):
    song = tmp_path / "song.wav"
    song.write_bytes(b"RIFF")
    assert safety.upload_file(song, "audio") == song.resolve()


def test_output_stays_in_downloads_and_never_overwrites(mcp_mode):
    root = paths.downloads_dir().resolve()
    assert safety.output_file("music/a.mp3", root / "x") == root / "music" / "a.mp3"
    for bad in ["/etc/passwd", "../outside.mp3", str(root / ".." / "x.mp3")]:
        with pytest.raises(GCreativeError, match="inside"):
            safety.output_file(bad, root / "x")
    (root / "old.mp3").write_bytes(b"1")
    with pytest.raises(GCreativeError, match="overwrite"):
        safety.output_file("old.mp3", root / "x")


def test_single_line():
    assert safety.single_line("Title\n/etc/passwd\r\x00x") == "Title /etc/passwd x"
