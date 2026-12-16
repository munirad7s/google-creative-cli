import os
import time
from pathlib import Path

import pytest

from gcreative.services.flow.client import FlowClient
from gcreative.session import GoogleSession

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def flow():
    with GoogleSession() as session:
        yield FlowClient(session)


@pytest.fixture(scope="module")
def project(flow):
    key = os.getenv("FLOW_TEST_PROJECT")
    if key:
        return key
    rows = flow.project_list("owned")
    if not rows:
        pytest.skip("No project available.")
    return rows[0]["project_id"]


@pytest.fixture(scope="module")
def assets(flow, project):
    return flow.asset_list(project)


def available(assets, kind):
    for item in assets:
        if (
            item["kind"] == kind
            and item["status"] == "success"
            and not item["uploaded"]
            and not item["character_id"]
        ):
            return item
    pytest.skip("No suitable media available.")


def test_account(flow):
    assert isinstance(flow.credit_balance()["credits"], int)
    assert flow.model_list()
    assert "settings" in flow.settings_get()
    assert isinstance(flow.banner_list(), list)
    assert isinstance(flow.style_list(), list)
    assert isinstance(flow.project_list(), list)


def test_tools(flow):
    rows = flow.tool_list()
    if rows:
        item = next((r for r in rows if r["version_id"]), None)
        if item:
            assert "files" in flow.tool_get(item["tool_id"], item["version_id"])
            assert "status" in flow.tool_status(item["tool_id"])
            assert "status" in flow.tool_wait(item["tool_id"], timeout=0)


def test_project(flow, project, assets):
    assert flow.project_get(project)["project_id"] == project
    assert "assets" in flow.project_contents(project)
    assert isinstance(assets, list)
    assert isinstance(flow.scene_list(project), list)
    assert isinstance(flow.character_list(project), list)
    assert isinstance(flow.voice_list(project), list)
    assert isinstance(flow.agent_sessions(project), list)


def test_status(flow, assets):
    item = available(assets, "image")
    key = item["media_id"]
    assert flow.asset_get(key)["media_id"] == key
    assert flow.job_status(key)["status"] == "success"
    assert flow.job_wait(key, timeout=2)["status"] == "success"
    assert isinstance(flow.image_segments(key), list)


@pytest.mark.parametrize(
    "kind,quality", [("image", "original"), ("video", "original"), ("video", "gif"), ("video", "thumbnail")]
)
def test_file(flow, assets, kind, quality):
    item = available(assets, kind)
    result = flow.asset_download(item["media_id"], quality)
    assert Path(result["path"]).stat().st_size == result["bytes"] > 0


def test_sharing(flow, project, assets):
    item = available(assets, "image")
    assert "copy_link_available" in flow.sharing_get(project, item["workflow_id"])


def test_formats(flow, project, assets):
    item = available(assets, "video")
    assert flow.asset_formats(project, item["workflow_id"])


def test_scene_export(flow, project):
    if not os.getenv("FLOW_TEST_PROJECT"):
        pytest.skip("Select a test project for bulk exports.")
    scene = next((s for s in flow.scene_list(project) if s["clips"]), None)
    if not scene:
        pytest.skip("No scene available.")
    assert flow.scene_download(project, scene["scene_id"])["bytes"] > 0


def test_project_export(flow, project):
    if not os.getenv("FLOW_TEST_PROJECT"):
        pytest.skip("Select a test project for bulk exports.")
    assert "files" in flow.project_download(project)


def test_preview(flow, project):
    if not os.getenv("FLOW_TEST_PROJECT"):
        pytest.skip("Select a test project to exercise composer controls.")
    assert flow.generation_start(project, "image", "", preview=True)["credits"] >= 0


@pytest.mark.skipif(
    os.getenv("FLOW_TEST_CREATE") != "yes", reason="Explicit opt-in for one disposable project."
)
def test_new_project(flow):
    title = time.strftime("gcreative-test-%H%M")
    pid = flow.project_create(title)["project_id"]
    try:
        assert flow.project_rename(pid, title)["title"] == title
        assert flow.collection_create(pid, "gcreative-test-folder")["collection_id"]
        assert flow.scene_create(pid, "gcreative-test-scene")["scene_id"]
        assert flow.character_create(pid, "gcreative-test-character")["character_id"]
        if path := os.getenv("FLOW_TEST_UPLOAD"):
            assert Path(path).name.startswith("gcreative-test")
            assert flow.asset_upload(pid, path)["media_ids"]
    finally:
        flow.project_delete(pid, title)


@pytest.mark.skipif(
    not os.getenv("FLOW_TEST_GENERATE"), reason="Explicit opt-in to a single quoted generation."
)
def test_single_generation(flow, project):
    assert os.getenv("FLOW_TEST_PROJECT") == project
    assert flow.project_get(project)["title"].startswith("gcreative-test-")
    mode = os.environ["FLOW_TEST_GENERATE"]
    assert mode in ("image", "image-edit", "video", "frames")
    kwargs = {}
    if mode == "image-edit":
        kwargs["workflow_id"] = os.environ["FLOW_TEST_WORKFLOW"]
    if mode == "frames":
        kwargs["first_frame"] = os.environ["FLOW_TEST_FRAME"]
    if mode in ("frames", "video"):
        kwargs.update(model="Omni 1.2 Flash", resolution="360p", seconds=3, max_credits=3)
    else:
        kwargs.update(model="Nano Banana 3", resolution="1k", max_credits=0)
    assert flow.generation_start(project, mode, "gcreative-test blue paper boat", **kwargs)["media_ids"]


@pytest.mark.skipif(
    os.getenv("FLOW_TEST_LIBRARY") != "yes", reason="Requires a disposable project from this run."
)
def test_library_writes(flow, project, assets):
    assert os.environ["FLOW_TEST_PROJECT"] == project
    assert flow.project_get(project)["title"].startswith("gcreative-test-")
    image = available(assets, "image")
    video = available(assets, "video")
    folder = flow.collection_create(project, "gcreative-test-assets")["collection_id"]
    copy = flow.asset_copy(project, image["media_id"], folder)
    flow.item_update(project, "workflow", copy["workflow_id"], "title", "gcreative-test-copy")
    flow.item_update(project, "workflow", copy["workflow_id"], "favorite", "true")
    crop = flow.image_crop(copy["media_id"], 0.1, 0.1, 0.9, 0.9)
    flow.asset_select(project, copy["workflow_id"], crop["media_id"])
    character = flow.character_create(project, "gcreative-test-portrait", copy["media_id"])
    flow.item_update(project, "character", character["character_id"], "personality", "gcreative-test calm")
    frame = flow.video_frame(video["media_id"], 0.1, "gcreative-test-still")
    assert frame["kind"] == "image"
    scene = flow.scene_create(project, "gcreative-test-clips")["scene_id"]
    clip = flow.scene_add(project, scene, video["workflow_id"])["clip_workflow_id"]
    assert flow.scene_trim(project, scene, clip, "start", 0.125)["clip_id"] == clip
    assert flow.scene_reorder(project, scene, [clip])["clip_ids"] == [clip]
    flow.item_update(project, "workflow", copy["workflow_id"], "trash", "true")
    flow.item_update(project, "workflow", copy["workflow_id"], "trash", "false")


@pytest.mark.skipif(
    os.getenv("FLOW_TEST_TOOL") != "yes", reason="Explicit opt-in to a free text-only tool build."
)
def test_custom_tool(flow, project):
    assert os.environ["FLOW_TEST_PROJECT"] == project
    assert flow.project_get(project)["title"].startswith("gcreative-test-")
    title = "gcreative-test-counter"
    key = flow.tool_create(project, title, "Local word count only. No media or external resources.")[
        "tool_id"
    ]
    assert flow.tool_wait(key, timeout=180)["status"] == "ready"
    assert flow.tool_update(key, title=title)["name"] == title
    flow.tool_favorite(key)
    flow.tool_favorite(key, False)
    assert flow.tool_delete(key, title)["deleted"] == key
