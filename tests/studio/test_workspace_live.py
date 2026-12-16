import os
import time
from datetime import datetime, timedelta

import pytest

from gcreative.errors import GCreativeError, RpcError
from gcreative.services.studio.client import StudioClient
from gcreative.session import GoogleSession

pytestmark = pytest.mark.live


@pytest.fixture(scope="module")
def studio():
    with GoogleSession() as session:
        yield StudioClient(session)


@pytest.fixture(scope="module")
def project(studio):
    projects = studio.project_list()
    if not projects:
        pytest.skip("No imported project")
    return projects[0]["project"]


def test_playground_catalog(studio):
    model = "gemma-4-26b-a4b-it"
    assert studio.model_get(model)["model"].endswith(model)
    assert "limits" in studio.model_quota(model)
    assert studio.token_count(model, "gcreative-test count")["tokens"] > 0
    assert studio.code_templates()
    assert studio.voice_list()
    assert studio.live_options()["models"]
    assert studio.playground_options()["routes"]


def test_history(studio):
    prompts = studio.prompt_list()
    if prompts:
        name = prompts[0]["prompt_id"]
        assert studio.prompt_get(name)["prompt_id"] == name
        assert "shared" in studio.prompt_sharing(name)
    instructions = studio.instruction_list()
    if instructions:
        assert studio.instruction_get(instructions[0]["instruction_id"])["instruction_id"]


def test_media(studio, tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    assets = studio.asset_list()
    if assets:
        assert studio.asset_get(assets[0]["file_id"])["file_id"]
    for row in assets:
        if row["mime"] in ("image/png", "image/jpeg") and 0 < (row["bytes"] or 0) < 2_000_000:
            assert studio.asset_download(row["file_id"])["bytes"] == row["bytes"]
            return
    pytest.skip("No small Studio image")


def test_dashboard(studio, project):
    assert "project" in studio.project_default()
    assert "tier" in studio.project_tier(project)
    assert "limit" in studio.project_limit(project)
    assert isinstance(studio.project_limits([project]), list)
    assert isinstance(studio.project_rates(project), list)
    assert studio.quota_models()
    assert "series" in studio.usage_metrics(project)
    assert "benefit_tier" in studio.account_status()
    assert isinstance(studio.service_incidents(), list)
    assert isinstance(studio.billing_credits([project]), list)
    accounts = studio.billing_list()
    if accounts:
        assert studio.billing_get(accounts[0]["account"])["account"] == accounts[0]["account"]


def test_traces(studio, project):
    assert "enabled" in studio.trace_status(project)
    assert isinstance(studio.log_functions(project), list)
    assert "count" in studio.log_count(project)
    datasets = studio.dataset_list(project)
    if datasets:
        name = datasets[0]["dataset"]
        assert studio.dataset_get(project, name)["dataset"] == name


def test_workspace(studio, project):
    templates = studio.agent_templates()
    if templates:
        assert studio.agent_template(templates[0]["id"])["id"]
    assert studio.connector_templates()
    agents = studio.agent_list(project)
    if agents:
        assert studio.agent_get(project, agents[0]["id"])["id"]
    assert isinstance(studio.environment_list(project), list)
    assert isinstance(studio.conversation_list(project), list)
    assert isinstance(studio.idea_list(), list)
    items = studio.item_list()
    if items:
        assert studio.item_get(items[0]["item"])["item"]
    apps = studio.app_list("hosted")
    if apps:
        assert isinstance(studio.applet_agents(apps[0]["app_id"]), list)
        assert isinstance(studio.applet_sessions(apps[0]["app_id"]), list)
    spaces = studio.space_list()
    if spaces:
        assert isinstance(studio.space_conversations(spaces[0]["space"]), list)


@pytest.mark.parametrize(
    ("method", "refused"),
    [
        ("eval_list", 403),
        ("otto_list", 501),
        ("stash_list", 403),
        ("trigger_list", 500),
        ("voice_custom", 400),
    ],
)
def test_restricted_reads(studio, project, method, refused):
    args = [project] if method in ("trigger_list", "voice_custom") else []
    try:
        result = getattr(studio, method)(*args)
    except RpcError as exc:
        if exc.status == refused:
            pytest.skip(f"{method} returned HTTP {refused}")
        raise
    assert isinstance(result, list)
    if method == "trigger_list" and result:
        name = result[0]["id"]
        assert studio.trigger_get(project, name)["id"]
        assert isinstance(studio.trigger_history(project, name), list)


@pytest.mark.parametrize("method", ["key_list", "log_list"])
def test_page_lists(studio, method):
    try:
        result = getattr(studio, method)()
    except GCreativeError as exc:
        if "HTTP 403" in str(exc):
            pytest.skip("Page refused the browser")
        raise
    assert isinstance(result, list)
    if method == "key_list":
        assert all(set(row) == {"name", "project"} for row in result)


@pytest.mark.parametrize(
    ("method", "variable"),
    [
        ("log_get", "TURN"),
        ("video_status", "VIDEO"),
        ("space_window", "SPACE"),
        ("key_names", "KEY_UID"),
        ("playground_status", "JOB"),
    ],
)
def test_specific_read(studio, project, method, variable):
    ident = os.getenv("GCREATIVE_STUDIO_TEST_" + variable)
    if not ident:
        pytest.skip("No test resource specified")
    if method == "key_names":
        assert isinstance(studio.key_names(project, [ident]), list)
    elif method == "log_get":
        assert "name" in studio.log_get(project, ident)
    elif method == "video_status":
        assert studio.video_status(ident)["status"]
        assert studio.video_wait(ident, 0)["status"]
    else:
        assert getattr(studio, method)(ident)


def eventually(fn):
    for _ in range(15):
        try:
            if fn():
                return
        except RpcError as e:
            if e.status != 404:
                raise
        time.sleep(2)
    pytest.fail("Change did not become visible")


@pytest.mark.parametrize("kind", ["instruction", "prompt", "space"])
def test_disposable_resource(studio, kind):
    if os.getenv("GCREATIVE_STUDIO_TEST_CREATE") != kind:
        pytest.skip("Requires opt-in for one disposable resource")
    now = datetime.now()
    name = now.strftime("gcreative-test-%H%M")
    new = (now + timedelta(minutes=1)).strftime("gcreative-test-%H%M")
    key = "space" if kind == "space" else kind + "_id"

    def ids():
        return {r[key] for r in getattr(studio, kind + "_list")()}

    original = ids()
    args = {"prompt": [name, name, "gemma-4-26b-a4b-it"], "space": [name], "instruction": [name, name]}[kind]
    ident = getattr(studio, kind + "_create")(*args)[key]
    assert ident not in original
    try:
        eventually(lambda: ident in ids())
        if kind == "prompt":
            assert studio.prompt_rename(ident, new, ident)["title"] == new
        if kind == "instruction":
            eventually(lambda: studio.instruction_get(ident)["title"] == name)
            assert studio.instruction_update(ident, new, ident)["text"] == new
        if kind == "space":
            assert not studio.space_conversations(ident)
    finally:
        getattr(studio, kind + "_delete")(ident, ident)
        eventually(lambda: ident not in ids())


def test_free_turn(studio):
    if os.getenv("GCREATIVE_STUDIO_TEST_CREATE") != "chat":
        pytest.skip("Requires free chat opt-in")
    name = datetime.now().strftime("gcreative-test-%H%M")
    job = studio.playground_start(name + " reply OK")
    assert studio.playground_status(job["job_id"])["status"]
    assert studio.playground_wait(job["job_id"], 90)["status"] == "completed"


@pytest.mark.parametrize("language", ["Python", "TypeScript"])
def test_render(studio, tmp_path, monkeypatch, language):
    from pathlib import Path

    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    result = studio.code_render("gcreative-test code", language=language)
    source = Path(result["path"]).read_text()
    if "gcreative-test code" not in source or ("from google import" in source) != (language == "Python"):
        pytest.fail("Rendered sample did not match prompt and language.")


def test_picker(studio):
    models = studio.model_access()
    assert any("gemma-" in m["model"] for m in models)
    assert any(m["price_or_paid_marker"] for m in models)


def test_starters(studio):
    assert studio.sample_get(studio.sample_list("plot-graph")[0])["id"]
    assert isinstance(studio.notice_list(), list)
    assert isinstance(studio.model_starters("gemini-3.5-flash-lite"), list)
