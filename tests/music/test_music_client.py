import base64
import json
import time

import httpx
import pytest
from typer.testing import CliRunner

from gcreative.cli.main import app as root_cli
from gcreative.errors import AuthExpired, NotLoggedIn, RpcError
from gcreative.mcp.server import mcp
from gcreative.services.music import auth as music_auth
from gcreative.services.music.client import FlowMusicClient, parse_sse_lines, summarize_stream_events


def _fake_jwt(exp: int) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').decode().rstrip("=")
    payload = (
        base64.urlsafe_b64encode(json.dumps({"sub": "user-1", "exp": exp}).encode()).decode().rstrip("=")
    )
    return f"{header}.{payload}.sig"


def _sample_session(exp: int | None = None) -> dict:
    expiry = exp if exp is not None else int(time.time()) + 3600
    return {
        "access_token": _fake_jwt(expiry),
        "refresh_token": "refresh-tok-synthetic",
        "expires_at": expiry,
        "token_type": "bearer",
        "user": {"id": "00000000-0000-0000-0000-000000000001", "email": "test@example.com"},
    }


def _mock_client(handler, session_data: dict | None = None) -> FlowMusicClient:
    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport)
    return FlowMusicClient(http_client=http, supabase_session=session_data)


# --- Auth tests ---


def test_has_session_rejects_analytics_and_pkce_verifier():
    cookies = [
        {"name": "ph_abc_posthog", "value": "x", "domain": ".flowmusic.app"},
        {"name": "theme", "value": "dark", "domain": "www.flowmusic.app"},
        {"name": "mono_app", "value": "1", "domain": "www.flowmusic.app"},
        {"name": "sb-sb-auth-token-code-verifier", "value": "base64-abc", "domain": "www.flowmusic.app"},
        {"name": "SAPISID", "value": "google-only", "domain": ".google.com"},
    ]
    assert not music_auth.has_session(cookies)
    assert music_auth.extract_supabase_session(cookies) is None


def test_encode_decode_single_and_chunked_supabase_cookies():
    sess = _sample_session()
    encoded = music_auth.encode_supabase_cookies(sess)
    assert len(encoded) == 1
    assert encoded[0]["name"] == "sb-sb-auth-token"
    assert encoded[0]["value"].startswith("base64-")
    assert music_auth.has_session(encoded)
    assert music_auth.extract_supabase_session(encoded)["access_token"] == sess["access_token"]

    big_sess = {**sess, "padding": "x" * 5000}
    chunked = music_auth.encode_supabase_cookies(big_sess)
    assert len(chunked) >= 2
    assert [c["name"] for c in chunked] == [f"sb-sb-auth-token.{i}" for i in range(len(chunked))]
    assert music_auth.has_session(chunked)
    decoded = music_auth.extract_supabase_session(chunked)
    assert decoded["refresh_token"] == sess["refresh_token"]
    assert decoded["padding"] == "x" * 5000


def test_replace_session_cookies_clears_old_chunks():
    old = music_auth.encode_supabase_cookies({**_sample_session(), "padding": "z" * 5000})
    other = [{"name": "mono_app", "value": "1", "domain": "www.flowmusic.app"}]
    new_sess = _sample_session(exp=int(time.time()) + 7200)
    merged = music_auth.replace_session_cookies(old + other, new_sess)
    names = [c["name"] for c in merged]
    assert "mono_app" in names
    assert "sb-sb-auth-token" in names
    assert "sb-sb-auth-token.0" not in names


def test_token_is_expired():
    now = 1_700_000_000.0
    assert music_auth.token_is_expired(_sample_session(exp=int(now) + 10), skew_seconds=60, now=now)
    assert not music_auth.token_is_expired(_sample_session(exp=int(now) + 600), skew_seconds=60, now=now)


def test_unauthenticated_call_raises_not_logged_in():
    client = _mock_client(lambda req: httpx.Response(200, json={}), session_data=None)
    with pytest.raises(NotLoggedIn):
        client.credits()


def test_auto_refresh_on_401_and_retry():
    calls = []
    fresh_token = _fake_jwt(int(time.time()) + 7200)

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, str(req.url), req.headers.get("authorization")))
        if str(req.url).startswith("https://sb.flowmusic.app/auth/v1/token"):
            assert req.headers.get("apikey") == music_auth.SUPABASE_ANON_KEY
            return httpx.Response(
                200,
                json={
                    "access_token": fresh_token,
                    "refresh_token": "refresh-tok-2",
                    "expires_in": 3600,
                },
            )
        if req.headers.get("authorization") == f"Bearer {fresh_token}":
            return httpx.Response(200, json={"credits": 420})
        return httpx.Response(401, json={"detail": "Unauthorized"})

    client = _mock_client(handler, session_data=_sample_session())
    result = client.credits()
    assert result == {"credits": 420}
    assert len(calls) == 3


def test_refresh_failure_raises_auth_expired():
    def handler(req: httpx.Request) -> httpx.Response:
        if "sb.flowmusic.app" in str(req.url):
            return httpx.Response(400, json={"error": "invalid_grant"})
        return httpx.Response(401, json={"detail": "Unauthorized"})

    client = _mock_client(handler, session_data=_sample_session())
    with pytest.raises(AuthExpired):
        client.credits()


def test_401_after_successful_refresh_is_a_refusal_not_a_logout():
    fresh_token = _fake_jwt(int(time.time()) + 3600)

    def handler(req: httpx.Request) -> httpx.Response:
        if "sb.flowmusic.app" in str(req.url):
            return httpx.Response(
                200, json={"access_token": fresh_token, "refresh_token": "r2", "expires_in": 3600}
            )
        return httpx.Response(401, json={"detail": "Unauthorized"})

    client = _mock_client(handler, session_data=_sample_session())
    with pytest.raises(RpcError, match="refused") as err:
        client.chat_transcript("conv-1")
    assert err.value.status == 401


# --- SSE & Tool-Call / Generation / Edit tests ---


def test_parse_sse_and_summarize():
    lines = [
        "event: conversation_id",
        'data: {"id": "conv-1"}',
        "",
        "event: generated-title",
        'data: {"title": "Synthetic Track"}',
        "",
        "event: part",
        'data: {"part": {"part_kind": "text", "content": "Making your song..."}}',
        "",
        "event: part",
        (
            'data: {"part": {"part_kind": "tool-return", "tool_name": "lyria__generate_song", '
            '"tool_call_id": "tc-1", "content": "{\\"clip_id\\": \\"clip-a\\", \\"clip_id_b\\": \\"clip-b\\"}"}}'
        ),
        "",
        "event: complete",
        "data: {}",
        "",
    ]
    events = parse_sse_lines(lines)
    summary = summarize_stream_events(events)
    assert summary["conversation_id"] == "conv-1"
    assert summary["generated_title"] == "Synthetic Track"
    assert summary["text"] == "Making your song..."
    assert summary["clip_ids"] == ["clip-a", "clip-b"]
    assert summary["completed"] is True


def test_song_generate_lyria_two_step_flow():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        seen.append((req.method, path))
        if path == "/__api/models":
            return httpx.Response(200, json={"models": [{"public_name": "Lyria 4", "is_default": True}]})
        if path == "/__api/producer/tool-call":
            body = json.loads(req.content)
            tool = body["part"]["tool_name"]
            if tool == "lyria__write_song_plan":
                assert "synthwave" in body["part"]["args"]["user_intent"]
                assert "120 bpm" in body["part"]["args"]["user_intent"]
                return httpx.Response(200, json={"job_id": "job-plan"})
            if tool == "lyria__generate_song":
                assert body["part"]["args"]["song_plan_id"] == "plan-99"
                return httpx.Response(200, json={"job_id": "job-gen"})
        if path == "/__api/messages/job-plan/stream":
            sse = (
                'event: conversation_id\ndata: {"id":"conv-42"}\n\n'
                'event: message\ndata: {"kind":"request","parts":[{"part_kind":"tool-return",'
                '"tool_name":"lyria__write_song_plan","content":"{\\"song_plan_id\\":\\"plan-99\\"}"}]}\n\n'
                "event: complete\ndata: {}\n\n"
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        if path == "/__api/messages/job-gen/stream":
            sse = (
                'event: message\ndata: {"kind":"request","parts":[{"part_kind":"tool-return",'
                '"tool_name":"lyria__generate_song","content":"{\\"clip_id\\":\\"c1\\",\\"clip_id_b\\":\\"c2\\",'
                '\\"operation_id\\":\\"op1\\",\\"operation_id_b\\":null}"}]}\n\n'
                "event: complete\ndata: {}\n\n"
            )
            return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})
        if path.startswith("/__api/clips/") and req.method == "PATCH":
            renamed.append((path.rsplit("/", 1)[-1], json.loads(req.content)["title"]))
            return httpx.Response(200, json={})
        if path == "/__api/audio-create-song-status/op1":
            return httpx.Response(200, json={"operation_id": "op1", "status": "complete", "clip_id": "c1"})
        return httpx.Response(404)

    renamed = []
    client = _mock_client(handler, session_data=_sample_session())
    out = client.song_generate("synthwave", bpm=120, title="Night Drive", wait=True)
    assert out["song_plan_id"] == "plan-99"
    assert out["conversation_id"] == "conv-42"
    assert out["clip_ids"] == ["c1", "c2"]
    assert out["op_ids"] == ["op1"]
    assert [op["status"] for op in out["operations"]] == ["complete"]
    assert renamed == [("c1", "Night Drive"), ("c2", "Night Drive")]


def test_song_extend_replace_cover_trim_classic_and_lyria():
    posted = []

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        body = json.loads(req.content) if req.content else None
        posted.append((req.method, path, body))
        if path == "/__api/models":
            return httpx.Response(200, json={"models": [{"public_name": "FUZZ-2.0", "is_default": True}]})
        if path == "/__api/recipes/create":
            return httpx.Response(200, json={"recipe_id": "rec-1"})
        if path == "/__api/producer/tool-call":
            return httpx.Response(200, json={"job_id": "job-1", "conversation_id": "conv-1"})
        return httpx.Response(404)

    client = _mock_client(handler, session_data=_sample_session())
    res_ext = client.song_extend("clip-1", extend_s=20, use_lyria=False, wait=False)
    assert res_ext["job_id"] == "job-1"
    recipe_posts = [p for p in posted if p[1] == "/__api/recipes/create"]
    assert recipe_posts[0][2]["recipe"]["nodes"][1]["node_type"] == "ExtendSection"

    res_rep = client.song_replace("clip-1", [{"start_s": 5.0, "end_s": 15.0}], use_lyria=False, wait=False)
    assert res_rep["job_id"] == "job-1"

    res_cov = client.song_cover("clip-1", instruction="acoustic", strength=0.7, use_lyria=False, wait=False)
    assert res_cov["job_id"] == "job-1"

    res_trim = client.song_trim("clip-1", start_s=2.0, end_s=10.0, title="Trim", wait=False)
    assert res_trim["tool_name"] == "audio__apply_effect"


def test_song_downloads_and_stems(tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    poll_count = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/__api/download/audio/clip-1":
            assert req.url.params.get("format") == "mp3"
            return httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})
        if path == "/__api/video/clip":
            return httpx.Response(200, json={"job_id": "vjob-1"})
        if path == "/__api/video/clip/vjob-1/status":
            poll_count["n"] += 1
            if poll_count["n"] == 1:
                return httpx.Response(200, json={"status": "processing", "progress": 50})
            return httpx.Response(
                200, json={"status": "complete", "video_url": "https://media.flowmusic.app/v/1.mp4"}
            )
        if str(req.url) == "https://media.flowmusic.app/v/1.mp4":
            return httpx.Response(200, content=b"fake-mp4-bytes", headers={"content-type": "video/mp4"})
        if path == "/__api/stems/clip/clip-1":
            return httpx.Response(
                200,
                json={
                    "stems": {
                        "vocals": base64.b64encode(b"vocals-m4a").decode(),
                        "drums": base64.b64encode(b"drums-m4a").decode(),
                    }
                },
            )
        if path == "/__api/batch-download-clip":
            return httpx.Response(200, content=b"PK\x03\x04zip", headers={"content-type": "application/zip"})
        return httpx.Response(404)

    client = _mock_client(handler, session_data=_sample_session())
    mp3 = client.song_download("clip-1", fmt="mp3")
    assert mp3["bytes"] == len(b"ID3fake-mp3")
    assert tmp_path in (tmp_path / "music" / "clip-1.mp3").parents

    mp4 = client.song_download("clip-1", fmt="mp4", timeout=10)
    assert mp4["format"] == "mp4"
    assert mp4["bytes"] == len(b"fake-mp4-bytes")

    stems = client.song_stems_download("clip-1")
    assert set(stems["stems"].keys()) == {"vocals", "drums"}
    with open(stems["stems"]["vocals"], "rb") as fh:
        assert fh.read() == b"vocals-m4a"

    batch = client.song_batch_download(["clip-1", "clip-2"], fmt="wav")
    assert batch["bytes"] == len(b"PK\x03\x04zip")


def test_playlists_projects_spaces_videos_and_library():
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/__api/users/me":
            return httpx.Response(200, json={"id": "u-1"})
        if path == "/__api/users/u-1/playlists":
            return httpx.Response(200, json={"playlists": [{"id": "pl-1", "name": "Mix"}]})
        if path == "/__api/playlists" and req.method == "POST":
            return httpx.Response(200, json={"playlist": {"id": "pl-2", "name": "Road Trip"}})
        if path == "/__api/playlists/add":
            return httpx.Response(200, json={"ok": True})
        if path == "/__api/projects" and req.method == "GET":
            return httpx.Response(200, json={"projects": [{"id": "pr-1", "title": "Album"}]})
        if path == "/__api/spaces/get":
            return httpx.Response(200, json={"data": [{"version_id": "sp-1", "name": "Synth"}]})
        if path == "/__api/music-videos/get":
            return httpx.Response(200, json={"data": [{"video_id": "mv-1"}]})
        if path == "/__api/mono/library/audio":
            return httpx.Response(200, json=[{"id": "aud-1", "title": "Kick"}])
        if path == "/__api/mono/library/text":
            return httpx.Response(200, json=[{"id": "txt-1", "title": "Hook"}])
        if path == "/__api/clips/c-1" and req.method == "PATCH":
            body = json.loads(req.content)
            return httpx.Response(200, json={"clip": {"id": "c-1", **body}})
        if path == "/__api/audio-create-song-status/op-1":
            return httpx.Response(200, json={"status": "completed", "clip_id": "c-1"})
        if path == "/__api/search/clips":
            return httpx.Response(200, json=[{"id": "c-9", "title": "Jazz"}])
        return httpx.Response(404)

    client = _mock_client(handler, session_data=_sample_session())
    assert client.playlist_list()[0]["id"] == "pl-1"
    assert client.playlist_create("Road Trip")["id"] == "pl-2"
    assert client.playlist_add_clips("pl-2", ["c-1"]) == {"ok": True}
    assert client.project_list()[0]["id"] == "pr-1"
    assert client.space_list()[0]["version_id"] == "sp-1"
    assert client.video_list()[0]["video_id"] == "mv-1"
    assert client.audio_library_list()[0]["id"] == "aud-1"
    assert client.text_library_list()[0]["id"] == "txt-1"
    assert client.song_publish("c-1", "public")["privacy"] == "public"
    assert client.song_wait("op-1")["status"] == "completed"
    assert client.search_clips("jazz")[0]["id"] == "c-9"


def test_rpc_error_on_http_500():
    client = _mock_client(
        lambda req: httpx.Response(500, json={"detail": "boom"}), session_data=_sample_session()
    )
    with pytest.raises(RpcError) as exc:
        client.credits()
    assert exc.value.status == 500
    assert "boom" in str(exc.value)


# --- CLI and MCP registration tests ---


def test_cli_mounts_music_subcommands():
    runner = CliRunner()
    res = runner.invoke(root_cli, ["music", "--help"])
    assert res.exit_code == 0
    for group in (
        "account",
        "song",
        "chat",
        "lyrics",
        "cover",
        "playlist",
        "project",
        "space",
        "video",
        "library",
        "explore",
        "search",
        "user",
        "after-hours",
    ):
        assert group in res.stdout


def test_mcp_registers_music_tools_with_docstrings():
    import asyncio

    tools = asyncio.run(mcp.list_tools())
    music_tools = [t for t in tools if t.name.startswith("music_")]
    names = {t.name for t in music_tools}
    assert len(music_tools) >= 50
    for required in (
        "music_account_me",
        "music_account_credits",
        "music_song_list",
        "music_song_generate",
        "music_song_extend",
        "music_song_replace",
        "music_song_cover",
        "music_song_stems_split",
        "music_song_stems_download",
        "music_song_download",
        "music_song_status",
        "music_song_wait",
        "music_song_publish",
        "music_chat_send",
        "music_chat_stream",
        "music_playlist_list",
        "music_playlist_create",
        "music_explore_clips",
    ):
        assert required in names
    for tool in music_tools:
        assert tool.description and len(tool.description.strip()) > 15


def test_refresh_adopts_session_saved_by_another_process():
    from gcreative.auth import store

    held = _sample_session(exp=int(time.time()) - 10)
    fresh = {**_sample_session(), "refresh_token": "refresh-tok-from-other-process"}
    store.save(store.Profile(name="default", cookies=music_auth.encode_supabase_cookies(fresh)))
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(500)

    client = _mock_client(handler, held)
    assert client._refresh_music_auth() == fresh["access_token"]
    assert not any("/auth/v1/token" in path for path in calls)
