import asyncio
import base64
import hashlib
import json
import zipfile
from unittest.mock import Mock

import httpx
import pytest
from fastmcp import FastMCP
from typer.testing import CliRunner

from gcreative.errors import GCreativeError, RpcError
from gcreative.services.studio import tools, ui
from gcreative.services.studio.cli import app
from gcreative.services.studio.client import StudioClient, _blobs, _path
from gcreative.services.studio.protocol import CONTROL, ORIGIN, Transport, discover

APP = "demo-id"
NAME = "City Guide"
INFO = [NAME, "Description", "Hello", None, "default", None, None, 1, [1]]
ROW = [APP, ["10"], ["9"], INFO, 1, [1, 1, 1]]
CONTENT = b"demo"
DIGEST = hashlib.sha256(CONTENT).hexdigest()
ENCODED = base64.b64encode(CONTENT).decode()
SNAP = ["model", "Demo", None, ["12", 3], [["demo.txt", DIGEST]], "Hello"]
VERSION = "12.000000003"


@pytest.fixture
def client():
    studio = StudioClient(Mock(profile_name="local"))
    studio.transport = Mock()
    return studio


def test_catalog(client):
    call = client.transport.call
    drive = [[INFO, [["demo.txt", ENCODED]]], None, [[None, 1]], "old"]
    call.side_effect = [
        [[[None, ROW]], "next"],
        [[[drive]]],
        [[[[["1"], ["2"], [8] + [None] * 7 + [[APP]], "Recent"]]]],
        [[ROW]],
        [[["template", [["starter", "Demo", "Title", ["Blue"]]]]]],
        [None, drive],
        [None, drive],
        [[[INFO, [["demo.txt", ENCODED]]], ["Demo", "Title"]]],
    ]
    assert [a["app_id"] for a in client.app_list()] == [APP, "drive/old"]
    assert call.call_args_list[1].args[1] == [[1000], [[], "next"], 0]
    assert client.app_recent()[0]["app_id"] == APP
    assert client.app_shared()[0]["owner"]
    assert client.gallery_list("template", "blue")[0]["app_id"] == "bundled/starter"
    assert client.app_get("drive/old")["owner"]
    assert client.file_read("drive/old", "demo.txt")["content"] == "demo"
    assert client.app_get("bundled/starter")["description"] == "Title"


def test_project(client):
    call = client.transport.call
    call.side_effect = [
        [ROW, "chat"],
        [],
        [ROW, "chat"],
        [None, [[2, "user@example.invalid"]], 1],
        [[[APP, []]]],
        [[SNAP]],
        [SNAP],
    ]
    client.app_settings(APP, description="Updated")
    assert call.call_args_list[1].args == ("SaveApplet", [APP, [NAME, "Updated", *INFO[2:]]])
    assert INFO[1] == "Description"
    assert client.app_sharing(APP)["chat_shared"]
    assert client.app_analytics(APP)["visits_7d"] == []
    assert client.version_list(APP)[0]["version"] == VERSION
    assert client.file_list(APP, VERSION) == [{"path": "demo.txt", "sha256": DIGEST}]
    call.assert_called_with("GetCodeAssistantSnapshot", [APP, None, ["12", 3]])
    assert "?showPreview" in client.app_preview(APP)["url"]


def test_archive(client, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    parts = [[[DIGEST]], [None, [ENCODED]], [None, None, [DIGEST]]]
    client.transport.call.side_effect = [[SNAP], [parts], [SNAP], [parts]]
    assert client.file_read(APP, "demo.txt")["content"] == "demo"
    result = client.app_download(APP)
    with zipfile.ZipFile(result["path"]) as archive:
        assert archive.read("demo.txt") == CONTENT
    with pytest.raises(GCreativeError):
        _blobs([parts[:-1]], [DIGEST])
    with pytest.raises(GCreativeError):
        _blobs([[parts[0], parts[2]]], [DIGEST])


@pytest.mark.parametrize("path", ["../a", "x/../../a", "/root", "./a", "C:/a", r"a\b", "x//y", "a\0b"])
def test_unsafe_path(path):
    with pytest.raises(GCreativeError):
        _path(path)


def test_save_conflict_edit_delete_and_restore(client):
    call = client.transport.call
    call.return_value = [SNAP]
    with pytest.raises(GCreativeError):
        client.file_write(APP, "demo.txt", "changed", expected_hash="stale")
    client.transport.upload.assert_not_called()
    second = [*SNAP[:4], [*SNAP[4], ["other", DIGEST]]]
    client.transport.upload.return_value = DIGEST
    call.side_effect = [
        [SNAP],
        [ROW, "chat"],
        [None, None, [1]],
        [second],
        [second],
        [ROW, "chat"],
        [None, None, [1]],
        [SNAP],
        [SNAP],
        [ROW, "chat"],
        [],
        [SNAP],
    ]
    assert client.file_write(APP, "other", "demo", expected_hash="")["version"] == VERSION
    assert call.call_args_list[3].args[1][1] == [["other", "", None, ["4", DIGEST]]]
    assert client.file_delete(APP, "other", DIGEST)["deleted"]
    assert call.call_args_list[7].args[1][1] == [["other", DIGEST, []]]
    assert client.version_restore(APP, VERSION, APP)["restored"] == VERSION
    assert call.call_args_list[-2].kwargs == {"service": CONTROL}


def test_delete_guard(client):
    rpc = client.transport.call
    with pytest.raises(GCreativeError, match="confirm"):
        client.app_delete(APP)
    with pytest.raises(GCreativeError, match="confirm"):
        client.app_delete(APP, "demo")
    rpc.assert_not_called()
    for row in ([*ROW[:5], [0, 1]], ROW[:5], ["other", *ROW[1:]]):
        rpc.return_value = [row]
        with pytest.raises(GCreativeError, match="own"):
            client.app_delete(APP, APP)
        rpc.assert_called_with("GetApplet", [APP])
    rpc.side_effect = [[ROW], []]
    assert client.app_delete(APP, APP)["deleted"] == APP
    rpc.assert_called_with("DeleteApplet", [APP])


def test_app_changes_require_ownership(client):
    shared = [[*ROW[:5], [0, 1]], "chat"]
    rpc = client.transport.call
    with pytest.raises(GCreativeError, match="confirm"):
        client.version_restore(APP, VERSION, "wrong")
    rpc.assert_not_called()
    rpc.side_effect = [shared, [SNAP], shared, [SNAP], shared]
    with pytest.raises(GCreativeError, match="own"):
        client.app_settings(APP, name="New name")
    with pytest.raises(GCreativeError, match="own"):
        client.version_restore(APP, VERSION, APP)
    with pytest.raises(GCreativeError, match="own"):
        client.file_write(APP, "demo.txt", "changed")
    client.transport.upload.assert_not_called()


def test_jobs(client):
    msg = [[[[[None, "hello"]], "user"]]] + [None] * 11 + [1, None, None, None, "job"]
    snapshot = [None] * 8 + [SNAP] + [None] * 3 + [1, None, None, None, "job"]
    call = client.transport.call
    call.side_effect = [
        [None, [msg]],
        [None, [msg]],
        [],
        [None, [msg, snapshot]],
        [None, [msg, snapshot]],
        [],
    ]
    assert client.chat_history(APP, "chat")[0]["text"] == "hello"
    assert client.job_wait(APP, "job", "chat", timeout=0)["timed_out"]
    assert client.job_wait(APP, "job", "chat")["status"] == "completed"
    assert client.job_status(APP, "different", "chat")["status"] == "unknown"


def test_options_and_bridge(client, monkeypatch):
    submit = Mock(return_value={"app_id": APP, "trajectory_id": "chat", "generation_id": "job"})
    monkeypatch.setattr(ui, "submit", submit)
    client.transport.call.side_effect = [
        [[["idea"]]],
        [[[1, "label", "desc", "extra", None, None, 1, [], "slug"]]],
        [],
    ]
    assert client.app_create(surprise=True, features=["slug"], framework="React")["generation_id"] == "job"
    assert "extra" in submit.call_args.kwargs["prompt"]
    assert "idea" in submit.call_args.kwargs["prompt"]
    assert client.app_copy("bundled/demo")["app_id"] == APP
    assert submit.call_args.kwargs["copy"]
    with pytest.raises(GCreativeError):
        client.app_delete(APP, "wrong")


def test_transport_redaction_and_upload():
    session = Mock()
    fake_key = "AI" + "za" + "z" * 35
    session.request.side_effect = [
        httpx.Response(200, text=json.dumps({"WIu0Nc": fake_key})),
        httpx.Response(403, text="private response"),
    ]
    assert discover(json.dumps({"WIu0Nc": fake_key})) == fake_key
    transport = Transport(session)
    with pytest.raises(RpcError) as error:
        transport.call("ListModels")
    assert "private" not in str(error.value)
    assert error.value.body is None
    session.request.side_effect = [
        httpx.Response(200, headers={"x-goog-upload-url": "https://other.invalid"})
    ]
    with pytest.raises(GCreativeError):
        transport.upload(CONTENT)
    session.request.side_effect = [
        httpx.Response(200, headers={"x-goog-upload-url": ORIGIN + "/_/upload"}),
        httpx.Response(200, text="blobs/" + DIGEST),
    ]
    assert transport.upload(CONTENT) == DIGEST


def test_cli_mcp_parity(monkeypatch):
    server = FastMCP("test")
    tools.register(server)
    registered = asyncio.run(server.list_tools())
    assert {t.name for t in registered} == {"studio_" + name for name, _ in tools.actions()}
    assert all(t.description for t in registered)
    monkeypatch.setattr(tools, "GoogleSession", lambda: MockSession())
    result = CliRunner().invoke(app, ["app", "preview", APP])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["app_id"] == APP
    assert (
        asyncio.run(server.call_tool("studio_app_preview", {"app_id": APP})).structured_content["app_id"]
        == APP
    )


class MockSession:
    profile_name = "test"

    def on_refresh(self, hook):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def test_github(client):
    call = client.transport.call
    with pytest.raises(GCreativeError):
        client.github_create(APP, "demo")
    call.side_effect = [["test/demo", None, False], [], [None, None, None, ["42"], 3], [], []]
    assert client.github_create(APP, "demo", confirm="demo")["repository"] == "test/demo"
    call.assert_called_with("CreateGitHubRepository", ["demo", "", None, False, None, [APP]])
    client.github_link(APP, "test/demo", "test/demo")
    call.assert_called_with("LinkGitHubRepository", [[APP], "test/demo"])
    assert client.github_status(APP)["scenario"] == 3
    client.github_push(APP, "Save updates", APP)
    call.assert_called_with("PushNewCommit", [None, None, "Save updates", None, [APP]])
    client.github_pull(APP, APP)
    call.assert_called_with("PullGitHubChanges", [[APP]])


def test_deploy(client, monkeypatch):
    monkeypatch.delenv("GCREATIVE_STUDIO_DEPLOY_KEY", raising=False)
    call = client.transport.call
    with pytest.raises(GCreativeError):
        client.deploy_start(APP, "proj", "demo")
    call.side_effect = [["proj", "region"], [2], [4, "https://demo.invalid/"], []]
    job = client.deploy_start(APP, "proj", "demo", confirm="proj/demo")
    call.assert_called_with(
        "CreateCloudRunService",
        ["proj", None, "demo", None, None, None, None, [None, APP, None, None, False], False],
    )
    assert client.deploy_wait(**job, timeout=0)["timed_out"]
    assert client.deploy_status(**job)["status"] == "completed"
    client.deploy_start(APP, **job, update=True, confirm="proj/demo")
    call.assert_called_with("UpdateCloudRunService", ["proj", "region", "demo", None, [None, APP]])


def test_guarded_actions(monkeypatch, client):
    page = Mock()
    ctx = Mock()
    ctx.__enter__ = Mock(return_value=ctx)
    ctx.__exit__ = Mock(return_value=False)
    ctx.context.new_page.return_value = page
    monkeypatch.setattr(ui, "Bridge", lambda profile: ctx)

    def send(*args):
        receive = page.on.call_args.args[1]
        for method, data in [("CreateApplet", [APP, ROW, None, "chat"]), ("StreamRunAgentTask", [])]:
            response = Mock(status=200, url="https://test.clients6.google.com/$rpc/service/" + method)
            response.text.return_value = json.dumps(data)
            receive(response)

    page.wait_for_timeout.side_effect = send
    event = [[[[[None, "hello"]], "user"]]] + [None] * 11 + [1, None, None, None, "new-job"]
    client.transport.call.return_value = [None, [event]]
    result = client.app_create(prompt="hello", model="Gemini 4 Neon", mode="plan")
    assert result["generation_id"] == "new-job"
    assert result["app_id"] == APP
    assert [call.args[0] for call in client.transport.call.call_args_list] == [
        "LoadCodeAssistantInteractionHistory"
    ]
    with pytest.raises(GCreativeError):
        ui.submit("test", prompt="hello", model="paid")

    def denied(*args):
        page.on.call_args.args[1](
            Mock(status=403, url="https://test.clients6.google.com/$rpc/service/ForkApplet")
        )

    page.wait_for_timeout.side_effect = denied
    with pytest.raises(ui.NotSent, match="403"):
        ui.submit("test", app_id=APP, copy=True, name=NAME)


def test_chat(client, monkeypatch):
    submit = Mock(return_value={"app_id": APP, "trajectory_id": "chat", "generation_id": "job"})
    monkeypatch.setattr(ui, "submit", submit)
    client.transport.call.side_effect = [[ROW, "chat"], [ROW, "chat"], []]
    assert client.chat_send(APP, "change", new_chat=True)["generation_id"] == "job"
    assert submit.call_args.kwargs["new_chat"]
    assert submit.call_args.kwargs["app_id"] == APP


def test_catalog_extras(client, monkeypatch, tmp_path):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    catalog = [[[[["all", "All"], [[None, [None, None, [["demo", "Title"]]]]]]]]]
    recent = [[[[["1"], ["2"], [8] + [None] * 7 + [[APP]], NAME]]]]
    client.transport.call.side_effect = [
        catalog,
        catalog,
        [[[None, ROW]]],
        recent,
        recent,
        [],
        [],
        [],
        [[[base64.b64encode(b"\x1f\x8btest").decode()]]],
    ]
    assert client.gallery_categories()[0]["count"] == 1
    assert client.gallery_list("all")[0]["name"] == "Title"
    assert client.app_library()[0]["owner"]
    assert client.app_forget(APP, APP)["removed"] == APP
    assert client.job_cancel(APP, "job")["status"] == "cancel_requested"
    client.job_cancel(APP, "job", offline=True)
    assert client.artifact_download(APP)["bytes"] == 6
    monkeypatch.setattr(ui, "run_preview", lambda profile, app_id: {"provisioned": True})
    assert client.app_run(APP)["provisioned"]


def test_additional_github_shapes(client):
    call = client.transport.call
    call.side_effect = [
        [2, 1],
        [[["1", "r", "owner/r", "Demo", None, None, False]], False, 1],
        [["main"]],
        [[["path", 2]]],
        [3, 1],
        ["Save"],
    ]
    assert client.github_auth()["authenticated"]
    assert client.github_repositories()["repositories"][0]["name"] == "owner/r"
    assert client.github_branches("owner/r")["branches"] == ["main"]
    assert client.github_diff(APP) == [{"path": "path", "change": 2}]
    assert client.github_delta(APP)["commits"] == 3
    assert client.github_message(APP)["message"] == "Save"


def test_queue(client):
    call = client.transport.call
    call.side_effect = [["m"], [], []]
    assert client.queue_send(APP, "j", "hello")["message_id"] == "m"
    assert call.call_args.args[1] == [APP, "j", [[[None, "hello"]], "user"]]
    assert client.queue_edit(APP, "j", "m", "updated")["edited"] == "m"
    assert client.queue_cancel(APP, "j", "m")["canceled"] == "m"


def test_file_search_and_move(client):
    parts = [[[DIGEST]], [None, [ENCODED]], [None, None, [DIGEST]]]
    moved = [*SNAP[:4], [["src/other.txt", DIGEST]]]
    client.transport.call.side_effect = [
        [SNAP],
        [parts],
        [SNAP],
        [parts],
        [ROW, "chat"],
        [None, None, [1]],
        [moved],
    ]
    assert client.file_search(APP, "DEMO") == [{"path": "demo.txt", "line": 1}]
    assert client.file_move(APP, "demo.txt", "src/other.txt", DIGEST)["path"] == "src/other.txt"
    assert client.transport.call.call_args_list[-2].args[1][1] == [
        ["src/other.txt", "", None, ["4", DIGEST]],
        ["demo.txt", DIGEST, []],
    ]


def test_copy_dialog_and_attachment_controls(monkeypatch, tmp_path):
    page = Mock()
    ctx = Mock()
    ctx.__enter__ = Mock(return_value=ctx)
    ctx.__exit__ = Mock(return_value=False)
    ctx.context.new_page.return_value = page
    monkeypatch.setattr(ui, "Bridge", lambda profile: ctx)

    def fork(*args):
        response = Mock(status=200, url="https://test.clients6.google.com/$rpc/service/ForkApplet")
        response.text.return_value = json.dumps(["new-app"])
        page.on.call_args.args[1](response)

    page.wait_for_timeout.side_effect = fork
    assert ui.submit("test", app_id=APP, name=NAME, copy=True)["app_id"] == "new-app"
    page.locator.return_value.filter.return_value.locator.return_value.fill.assert_called_with(NAME)
    attachment = tmp_path / "example.txt"
    attachment.write_text("demo")
    ui._configure(page, False, "Gemini 4 Neon", "React", "plan", [str(attachment)])
    page.locator.return_value.first.set_input_files.assert_called_with([str(attachment)])


def test_prompt_box_and_mode_button():
    page = Mock()
    ui._prompt_box(page)
    assert "div.prompt-textarea[contenteditable]" in page.locator.call_args.args[0]
    ui._configure(page, True, "", "", "max", None)
    current = page.get_by_role.call_args.kwargs["name"]
    assert all(current.search(text) for text in ("Default keyboard_arrow_down", "Plan", "MAX"))
    page.get_by_role.return_value.first.press.assert_called_once_with("Enter")
    page.locator.return_value.get_by_role.assert_called_once_with("button", name="Max", exact=True)


def test_keys_and_rejection(monkeypatch):
    monkeypatch.delenv("GCREATIVE_STUDIO_CLIENT_KEY", raising=False)
    with pytest.raises(GCreativeError):
        discover("no page configuration")
    with pytest.raises(GCreativeError):
        ui.submit("test", prompt="hello", mode="unknown")
    with pytest.raises(GCreativeError):
        ui.submit("test", prompt="hello", framework="unknown")
    with pytest.raises(GCreativeError):
        ui.submit("test", prompt="hello", attachments=["does-not-exist"])


def test_artifact_apk(client, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    client.transport.call.return_value = [[[base64.b64encode(b"PKdemo").decode()]]]
    assert client.artifact_download(APP, android=True)["path"].endswith(".apk")
    client.transport.call.assert_called_with("DownloadBuildArtifacts", [APP, True])
