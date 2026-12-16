import os
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

from gcreative.errors import GCreativeError
from gcreative.services.studio.client import StudioClient
from gcreative.session import GoogleSession

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def studio():
    with GoogleSession() as session:
        yield StudioClient(session)


def test_catalog(studio):
    assert isinstance(studio.app_list(), list)
    assert isinstance(studio.app_library(), list)
    assert isinstance(studio.app_library(shared_with_me=True), list)
    assert studio.gallery_categories()
    assert studio.gallery_list("all")
    assert isinstance(studio.app_recent(), list)
    assert isinstance(studio.app_shared(), list)
    assert studio.gallery_list("showcase")
    assert studio.gallery_list("template")
    assert studio.model_list()
    assert studio.build_options()["features"]
    assert studio.build_surprise()


@pytest.mark.parametrize("source", ["hosted", "bundled", "drive"])
def test_project_reads(studio, source, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    apps = studio.gallery_list("showcase") if source == "bundled" else studio.app_list(source)
    if not apps:
        pytest.skip(f"No {source} apps available")
    for item in apps:
        app_id = item["app_id"]
        try:
            files = studio.file_list(app_id)
        except GCreativeError as exc:
            if str(exc) != "No saved snapshot available.":
                raise
            continue
        if files:
            break
    else:
        pytest.skip("No saved project files")
    assert studio.app_get(app_id)["app_id"] == app_id
    assert studio.app_settings(app_id)["url"] in studio.app_preview(app_id)["url"]
    file = studio.file_read(app_id, files[0]["path"])
    assert file["sha256"] == files[0]["sha256"]
    if source == "hosted":
        assert "roles" in studio.app_sharing(app_id)
        assert "visits_7d" in studio.app_analytics(app_id)
        versions = studio.version_list(app_id)
        if versions:
            studio.file_list(app_id, versions[0]["version"])
        assert isinstance(studio.chat_list(app_id), list)
        assert isinstance(studio.chat_history(app_id), list)
        assert studio.job_status(app_id)["status"]
        assert studio.job_wait(app_id, timeout=0)["status"]
    if source == "bundled":
        assert isinstance(studio.file_search(app_id, "index"), list)
        result = studio.app_download(app_id)
        assert Path(result["path"]).parent == tmp_path
        with zipfile.ZipFile(result["path"]) as archive:
            assert len(archive.namelist()) == len(files)
            assert archive.testzip() is None


@pytest.mark.skipif(
    os.getenv("GCREATIVE_STUDIO_LIVE_BUILD") != "1", reason="Explicit free Build quota opt-in"
)
def test_build_cycle(studio, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    name = datetime.now().strftime("gcreative-test-%H%M")
    before = {item["app_id"] for item in studio.app_list()}
    start = studio.app_create(prompt="One static page showing the title. No APIs.", name=name)
    app_id = start["app_id"]
    assert app_id not in before
    try:
        job = studio.job_wait(app_id, start.get("generation_id", ""))
        assert job["status"] == "completed"
        assert studio.app_settings(app_id, name=name)["name"] == name
        assert studio.app_run(app_id)["provisioned"]
        assert studio.artifact_download(app_id)["bytes"] > 0
        previous = studio.version_list(app_id)[0]["version"]
        path = f"{name}.txt"
        studio.file_write(app_id, path, "hello", expected_hash="")
        file = studio.file_read(app_id, path)
        assert file["content"] == "hello"
        studio.file_delete(app_id, path, file["sha256"])
        studio.version_restore(app_id, previous, confirm=app_id)
        edit = studio.chat_send(app_id, "Set the page background to pale blue.")
        assert edit["generation_id"] != job["generation_id"]
        assert studio.job_wait(app_id, edit["generation_id"])["status"] == "completed"
    finally:
        if studio.app_get(app_id)["name"] != name:
            studio.app_settings(app_id, name=name)
        studio.app_delete(app_id, confirm=app_id)
        if any(row["app_id"] == app_id for row in studio.app_recent()):
            studio.app_forget(app_id, confirm=app_id)
