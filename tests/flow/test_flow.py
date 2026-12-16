import asyncio
import base64
import json
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import httpx
import pytest
from fastmcp import FastMCP
from typer.testing import CliRunner

from gcreative.errors import GCreativeError, RpcError
from gcreative.services.flow import actions, browser, protocol, tools
from gcreative.services.flow.cli import app
from gcreative.services.flow.client import FlowClient

P, W, M, S, A, B = [str(UUID(int=n)) for n in range(1, 7)]


def row(code=3, kind="image"):
    url = "https://flow-content.google/synthetic"
    common = [M, P, W, None, None, [[100], None, None, None, None, None, None, None, [code], 1, url]]
    if kind == "image":
        return common + [[[None] * 13 + [url], None, [128, 96]]]
    return common + [None, [[None] * 8 + [url], [None, None, [3]]]]


def envelope(rpc, body):
    return ")]}'\n" + json.dumps([["wrb.fr", rpc, json.dumps(body)]])


@pytest.fixture
def flow():
    session = Mock(profile_name="default")
    c = FlowClient(session)
    c.rpc = Mock()
    return c


def test_projects(flow):
    flow.rpc.call.side_effect = [[[[P, ["first"]]], "next"], [[[A, ["second"]]]], [[[[B, ["shared"]]]]]]
    assert [r["project_id"] for r in flow.project_list()] == [P, A, B]
    assert flow.rpc.call.call_args_list[1].args[1][2] == "next"
    assert flow.rpc.call.call_args.args[0] == "Qrv5xc"


def test_project_mutations(flow):
    title = "Coastal trails"
    flow.rpc.call.side_effect = [[P, [title]], [title], [P, [title]], []]
    assert flow.project_create(title)["project_id"] == P
    assert flow.rpc.call.call_args.args == ("jHPbke", ["projects/*", [None, [title]], [None, 22]])
    assert flow.project_rename(P, title)["title"] == title
    assert flow.project_delete(P, title) == {"deleted": P}
    assert flow.rpc.call.call_args.args == ("QI2zvc", ["projects/" + P])


def test_reject_bad_id_and_title(flow):
    with pytest.raises(GCreativeError):
        flow.project_get("../")
    flow.rpc.call.assert_not_called()
    flow.rpc.call.return_value = [P, ["different"]]
    with pytest.raises(GCreativeError):
        flow.project_delete(P, "Sunset")
    assert flow.rpc.call.call_count == 1


def test_no_raw_rpc_errors(flow):
    flow.rpc.call.side_effect = RpcError("private detail", 400, "private response")
    with pytest.raises(GCreativeError) as caught:
        flow.model_list()
    assert "private" not in str(caught.value)


def test_library(flow):
    workflow = [W, A, None, ["Sunset", None, None, True, M], P]
    entity = [P, B, None, [1, "sample", [[[W]], [[None, "voice"]], "quiet"]]]
    clips = [[workflow, S, [pos, [3], [], [3]]] for pos in (1, 0)]
    flow.rpc.call.return_value = [
        [[A, None, ["folder"], P]],
        [workflow],
        [row()],
        [["voice", 3, "sample"]],
        [[S, "scene"]],
        [entity],
        clips,
    ]
    media = flow.asset_list(P, favorites=True, collection_id=A, search="SET")
    assert media[0]["media_id"] == M
    assert not flow.asset_list(P, trash=True)
    assert "https" not in json.dumps(media)
    assert flow.voice_list(P)[0]["name"] == "sample"
    assert flow.character_list(P)[0]["workflows"] == [W]
    assert flow.character_list(P)[0]["voice_id"] == "voice"
    assert flow.scene_list(P)[0]["clips"][0]["position"] == 0


def test_models():
    variant = (
        ["test", None, None, None, [[1, [[None, 0]]], [2, [None, []]]]]
        + [None] * 20
        + [[[[[1, 3, 2], [None, 7]]]]]
    )
    result = protocol.models([[None] * 4 + [[["model", [variant], True, "family"]]]], [[["family", 1]]])
    item = result[0]["variants"][0]
    assert item["credits_by_tier"] == {"1": 0, "2": None}
    assert item["conditional_prices"][0]["credits"] == 7


@pytest.mark.parametrize("rpc", [*protocol.VIDEO_RPCS, "Z9cAtf", "ogiZ0b", "maseQ"])
def test_starts(rpc):
    if rpc in protocol.VIDEO_RPCS:
        data = [None, 0, [], [row(6, "video")]]
    elif rpc == "maseQ":
        data = [row(), [W]]
    else:
        data = [[row(6)], [[W]]]
    result = protocol.started(envelope(rpc, data), {rpc}, P)
    assert result == {"rpc": rpc, "project_id": P, "media_ids": [M], "workflow_ids": [W]}
    with pytest.raises(GCreativeError):
        protocol.started(envelope(rpc, data), {rpc}, B)


def test_credits():
    assert protocol.price("0 credits", 0) == 0
    assert protocol.price("1 credit", 1) == 1
    for label in ("3 credits", "1,234 credits", "Free", "-1 credits", "0.1 credits", ""):
        with pytest.raises(GCreativeError):
            protocol.price(label, 2)


def test_wait(flow, monkeypatch):
    monkeypatch.setattr("gcreative.services.flow.client.time.sleep", lambda s: None)
    flow.rpc.call.side_effect = [[[row(code)]] for code in (6, 2, 3, 4, 5, 1)]
    assert flow.job_wait(M)["status"] == "success"
    assert flow.job_wait(M)["status"] == "failed"
    assert flow.job_wait(M)["status"] == "canceled"
    assert flow.job_wait(M, timeout=0)["timed_out"]


def test_copied_media_has_no_job(flow):
    flow.rpc.call.side_effect = [[[[M, None, None, None, None, [None] * 8 + [[4]]]]], row()]
    assert flow.job_status(M)["status"] == "success"
    assert flow.rpc.call.call_args.args == ("as29s", [M])


def test_cancel_only_scheduled(flow):
    flow.rpc.call.side_effect = [[[row(2)]], [[row(6)]], []]
    with pytest.raises(GCreativeError):
        flow.job_cancel(M)
    assert flow.job_cancel(M)["cancel_requested"] == M
    assert flow.rpc.call.call_args.args == ("CK0Pk", [M])


def test_files(flow, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    flow.rpc.call.side_effect = [row(), row(kind="video"), [base64.b64encode(b"GIF89atest").decode()]]
    flow.session.request.return_value = httpx.Response(
        200, headers={"content-type": "image/jpeg"}, content=b"test"
    )
    dest = Path(flow.asset_download(M)["path"])
    assert dest.parent == tmp_path and dest.read_bytes() == b"test"
    assert Path(flow.asset_download(M, "gif")["path"]).read_bytes() == b"GIF89atest"


def test_bad_host(flow):
    data = row()
    data[6][0][13] = "https://invalid.example/"
    flow.rpc.call.return_value = data
    with pytest.raises(GCreativeError):
        flow.asset_download(M)
    flow.session.request.assert_not_called()


def test_masks(flow):
    flow.rpc.call.return_value = [W]
    flow.item_update(P, "workflow", W, "favorite", "true")
    assert flow.rpc.call.call_args.args == (
        "mYWVGd",
        [[W, None, None, [None, None, None, True], P], [["metadata.favorited"]]],
    )
    flow.item_update(P, "workflow", W, "trash", "false")
    assert flow.rpc.call.call_args.args[1][0][3] == [None, None, False]
    with pytest.raises(GCreativeError):
        flow.item_update(P, "workflow", W, "trash", "maybe")


def test_scene_guards(flow):
    flow.rpc.call.return_value = [None] * 6 + [[[[W], S, [0]], [[A], S, [1]]]]
    with pytest.raises(GCreativeError):
        flow.scene_reorder(P, S, [W])
    assert flow.rpc.call.call_count == 1


def test_scene_reorder_after_insert(flow, monkeypatch):
    monkeypatch.setattr("gcreative.services.flow.client.time.sleep", lambda s: None)
    clip = [[W, None, None, [None] * 4 + [M]], S, [0, [3], [1], [3]]]
    flow.rpc.call.side_effect = [[], [None] * 6 + [[clip]], [[clip]]]
    assert flow.scene_reorder(P, S, [W])["clip_ids"] == [W]
    assert [c.args[0] for c in flow.rpc.call.call_args_list] == ["Zzl0ze", "Zzl0ze", "GoMJte"]
    assert flow.rpc.call.call_args.args[1][2][0][2] == clip[2]


def test_unquoted_and_invalid_modes(flow, monkeypatch):
    bridge = Mock()
    monkeypatch.setattr(browser, "Bridge", bridge)
    for mode in ("frames", "ingredients", "image-edit", "unknown"):
        with pytest.raises(GCreativeError):
            flow.generation_start(P, mode, "Sunset")
    with pytest.raises(GCreativeError):
        flow.video_edit(P, W, "Sunset")
    bridge.assert_not_called()


def test_cli_and_mcp(monkeypatch):
    session = Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(actions, "GoogleSession", lambda: session)
    monkeypatch.setattr(FlowClient, "_call", lambda *args: [14])
    result = CliRunner().invoke(app, ["credit", "balance"])
    assert result.exit_code == 0 and json.loads(result.stdout)["credits"] == 14
    mcp = FastMCP("test")
    tools.register(mcp)
    registered = asyncio.run(mcp.list_tools())
    assert {t.name for t in registered} == {"flow_" + n for n, _ in actions.actions()}
    assert all("credit" in t.description.lower() for t in registered)
    assert all("self" not in t.parameters["properties"] for t in registered)
    assert asyncio.run(mcp.call_tool("flow_credit_balance", {})).structured_content["credits"] == 14


@pytest.mark.parametrize("rpc", ["SPrCad", "LcEY2c"])
def test_image_upscale(rpc):
    result = protocol.started(envelope(rpc, [row()]), {rpc}, P)
    assert result["media_ids"] == [M]


def test_inline_upscale(monkeypatch, tmp_path):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    content = bytes.fromhex("89504e470d0a1a0a")
    text = envelope("SPrCad", [None, base64.b64encode(content).decode()])
    result = protocol.started(text, {"SPrCad"}, P)
    assert Path(result["path"]).read_bytes() == content


def test_tool_metadata_and_delete(flow):
    flow.rpc.call.side_effect = [[A, None, "Sunset"], [[[A, None, "Sunset"]]], [], []]
    assert flow.tool_update(A, "Sunset")["tool_id"] == A
    assert flow.tool_delete(A, "Sunset")["deleted"] == A
    assert flow.rpc.call.call_args.args == ("zpwzEe", ["applets/" + A])


def test_scene_creation(flow):
    clip = [[W, None, None, [None] * 4 + [M]], S, [0]]
    flow.rpc.call.side_effect = [[[S]], [[S, "Sunset"]], [[clip]]]
    assert flow.scene_create(P, "Sunset")["scene_id"] == S
    assert flow.scene_add(P, S, W)["media_id"] == M


def test_character_from_image(flow):
    flow.rpc.call.side_effect = [row(), [[P, A, None, [1, "sample"]]], row(), [row(), [W]]]
    result = flow.character_create(P, "sample", M)
    assert result["workflow_id"] == W and result["character_id"] == A
    assert flow.rpc.call.call_args.args[0] == "Sc7aEb"


@pytest.mark.parametrize("shared", [True, False])
def test_remix(flow, shared):
    tool = [A, None, "Sunset", None, None, B]
    flow.rpc.call.return_value = [tool] if shared else tool
    assert flow.tool_remix(W, P if shared else "")["version_id"] == B
    assert flow.rpc.call.call_args.args == (("CSvxid", [W, P]) if shared else ("VVrfbf", [W]))


def test_filters(flow):
    video = row(kind="video")
    video[5][6] = [None, [[None] * 5 + [4]]]
    video[7][0] += [None] * 7 + [2]
    flow.rpc.call.return_value = [[], [[W, None, None, ["title", None, None, None, M]]], [video]]
    assert flow.asset_list(P, resolution="360p", orientation="landscape", min_seconds=3, sort="az")
    assert not flow.asset_list(P, max_seconds=2)
    assert not flow.asset_list(P, source="upload")


def test_malformed_start():
    with pytest.raises(GCreativeError):
        protocol.started("not JSON", {"Z9cAtf"}, P)


def test_gif_url(flow, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    flow.rpc.call.side_effect = [row(kind="video"), [None, "https://flow-content.google/synthetic"]]
    flow.session.request.return_value = httpx.Response(
        200, headers={"content-type": "image/gif"}, content=b"GIF87atest"
    )
    assert Path(flow.asset_download(M, "gif")["path"]).read_bytes() == b"GIF87atest"


@pytest.fixture
def composer(monkeypatch):
    page = Mock()
    page.get_by_role.return_value.inner_text.return_value = "3 credits"
    page.get_by_role.return_value.is_checked.return_value = True
    page.get_by_role.return_value.is_enabled.return_value = True
    page.get_by_role.return_value.get_by_role.return_value.count.return_value = 1
    monkeypatch.setattr(browser, "page_for", lambda *a, **k: nullcontext(page))
    return page


@pytest.mark.parametrize(
    "mode,rpc,args",
    [
        ("video", "YhhmEf", {}),
        ("frames", "nprQif", {"first_frame": "start", "last_frame": "finish"}),
        ("ingredients", "MZZa6b", {"ingredients": ["one", "two"]}),
        ("extend", "fZytfe", {"workflow_id": W}),
    ],
)
def test_composer_limits(flow, composer, mode, rpc, args, monkeypatch):
    response = Mock(return_value=envelope(rpc, [None, 0, [], [row(6, "video")]]))
    monkeypatch.setattr(browser, "response_for", response)
    assert flow.generation_start(P, mode, "test", preview=True, **args)["credits"] == 3
    with pytest.raises(GCreativeError, match="above"):
        flow.generation_start(P, mode, "test", max_credits=2, **args)
    response.assert_not_called()
    assert flow.generation_start(P, mode, "test", max_credits=3, **args)["media_ids"] == [M]
    response.assert_called_once()
    assert rpc in response.call_args.args[1]


def test_unquoted_calls(flow, composer, monkeypatch):
    response = Mock(
        side_effect=[
            envelope("p0UkFb", [None, 0, [], [row(6, "video")]]),
            envelope("jIps6", [None, 0, [], [row(6, "video")]]),
        ]
    )
    monkeypatch.setattr(browser, "response_for", response)
    with pytest.raises(GCreativeError, match="no credit quote"):
        flow.upscale_start(P, W, "720p")
    response.assert_not_called()
    assert flow.upscale_start(P, W, "720p", allow_unquoted=True)["media_ids"] == [M]
    assert flow.video_edit(P, W, "test", allow_unquoted=True)["media_ids"] == [M]
    composer.get_by_role.return_value.is_enabled.return_value = False
    with pytest.raises(GCreativeError, match="unavailable"):
        flow.upscale_start(P, W, "4k", allow_unquoted=True)
    assert response.call_count == 2


@pytest.mark.parametrize(
    "kind,rpc,record",
    [
        ("collection", "O2COMe", [W]),
        ("scene", "BpMsoe", [[W]]),
        ("character", "rzMKMb", [[P, W]]),
    ],
)
def test_item_patches(flow, kind, rpc, record):
    flow.rpc.call.return_value = record
    for field in ("favorite", "trash"):
        assert flow.item_update(P, kind, W, field, "true")["value"] is True
        assert flow.rpc.call.call_args.args[0] == rpc
        assert ("favorited" if field == "favorite" else "archived") in flow.rpc.call.call_args.args[1][-1][0][
            0
        ]
