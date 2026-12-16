import pytest

from gcreative.auth import login as auth_login
from gcreative.errors import GCreativeError
from gcreative.services.music.client import FlowMusicClient


def _is_music_logged_in() -> bool:
    try:
        return bool(auth_login.status().get("services", {}).get("music"))
    except GCreativeError:
        return False


@pytest.mark.live
def test_live_public_health_and_explore():
    with FlowMusicClient() as client:
        health = client.health()
        assert health["health"]["status"] == "ok"
        assert health["ready"]["status"] == "ok"

        clips = client.featured_clips(limit=2)
        assert len(clips) >= 1
        clip_id = clips[0]["id"]

        playlists = client.featured_playlists()
        assert len(playlists) >= 1
        pl_clips = client.playlist_clips(playlists[0]["id"], limit=2)
        assert len(pl_clips) >= 1

        spaces = client.featured_spaces(limit=1)
        assert len(spaces) >= 1

        videos = client.featured_videos(limit=1)
        assert len(videos) >= 1

        suggestions = client.suggestions()
        assert len(suggestions) >= 1

        templates = client.templates()
        assert len(templates) >= 1

        oembed = client.song_oembed(clip_id)
        assert oembed.get("provider_name") == "Flow Music"

        profile = client.user_profile(clips[0]["author_id"])
        assert profile["id"] == clips[0]["author_id"]

        releases = client.daw_plugin_releases()
        assert "latest" in releases


@pytest.mark.live
def test_live_public_song_get_and_cover_download(tmp_path):
    with FlowMusicClient() as client:
        clips = client.featured_clips(limit=1)
        clip_id = clips[0]["id"]
        fetched = client.song_get(clip_id, public_only=True)
        assert fetched["id"] == clip_id
        cover = client.song_cover_download(clip_id, output_path=tmp_path / "cover.jpg", public_only=True)
        assert cover["bytes"] > 1000


@pytest.mark.live
def test_live_authenticated_reads():
    if not _is_music_logged_in():
        pytest.skip("Flow Music is not signed in yet (gcreative login --service music).")
    with FlowMusicClient() as client:
        me = client.me()
        assert me.get("id")
        credits = client.credits()
        assert isinstance(credits, dict)
        sub = client.subscription()
        assert isinstance(sub, dict)
        models = client.models()
        assert isinstance(models, list)
        assert isinstance(client.song_list(limit=5), list)
        assert isinstance(client.song_favorites(limit=5), list)
        assert isinstance(client.chat_list(limit=5), list)
        assert isinstance(client.playlist_list(limit=5), list)
        assert isinstance(client.project_list(limit=5), list)
        assert isinstance(client.space_list(limit=5), list)
        assert isinstance(client.video_list(limit=5), list)
        assert isinstance(client.audio_library_list(), list)
        assert isinstance(client.text_library_list(), list)
        assert isinstance(client.settings_get(), dict)
        assert isinstance(client.search_clips("piano", limit=2), list)
