"""The official agent: who pays, what goes in, what comes back. A small stand-in plays Google's API."""

import hashlib
import json
import zipfile
from unittest.mock import Mock

import httpx
import pytest

from gcreative.errors import GCreativeError, RpcError
from gcreative.services.studio import agents
from gcreative.services.studio.client import StudioClient

APP = "demo-app"
KEY = "AI" + "zaSyTestOnlyKey_bbbbbbbbbbbbbbbbbbbbb2"
RUN = "v1_ChdRun0000001"
INFO = ["Demo", None, None, None, "default", None, None, 1, [1]]


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Google:
    """Plays the Gemini API, one other Google API and the file storage behind a redirect."""

    def __init__(self):
        self.states = ["completed"]
        self.files = {"src/App.tsx": b"new app", "package.json": b"{}", "src/new.ts": b"fresh"}
        self.junk = ["node_modules/react/index.js", "dist/index.html", "package-lock.json"]
        self.asks_project = '{"error":{"details":[{"metadata":{"consumer": "projects/4711"}}]}}'
        self.started, self.seen, self.canceled = [], [], []

    def __call__(self, request):
        url, path = request.url, request.url.path
        self.seen.append((url.host, request.headers.get("x-goog-api-key")))
        if url.host in ("kgsearch.googleapis.com", "factchecktools.googleapis.com", "civicinfo.googleapis.com"):
            return httpx.Response(403, text=self.asks_project)
        if url.host == "storage.googleapis.com":
            return httpx.Response(200, content=self.files[path.removeprefix("/bucket/")])
        assert request.headers["x-goog-api-key"] == KEY
        if path == "/v1beta/interactions":
            self.started.append(json.loads(request.content))
            return httpx.Response(200, json={"id": f"{RUN}{len(self.started)}", "status": "in_progress"})
        if path.endswith("/cancel"):
            self.canceled.append(path)
            return httpx.Response(200, json={})
        if path.startswith("/v1beta/interactions/"):
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            if state == "forgotten":
                return httpx.Response(404, json={"error": {"message": "Not found"}})
            steps = [
                {"type": "code_execution_call", "arguments": {"code": "npm run\n build"}},
                {"type": "model_output", "content": [{"type": "text", "text": "All done."}]},
            ]
            answer = {"id": RUN, "status": state, "environment_id": "env1", "usage": {"total_tokens": 1234}}
            answer["steps"] = steps if state != "in_progress" else steps[:1]
            if state == "failed":
                answer["errors"] = [{"code": "RESOURCE_EXHAUSTED", "message": f"quota for {KEY[:4]}"}]
            return httpx.Response(200, json=answer)
        base = "/v1beta/environments/env1/files/"
        assert path.startswith(base), path
        path = path.removeprefix(base)
        if url.params.get("alt") == "media":
            name = path.removeprefix("workspace/app/")
            return httpx.Response(302, headers={"location": f"https://storage.googleapis.com/bucket/{name}"})
        entries, inside = {}, path + "/"
        for name in [*self.files, *self.junk]:
            full = "workspace/app/" + name
            if full.startswith(inside):
                head, _, rest = full.removeprefix(inside).partition("/")
                size = {} if rest else {"size_bytes": str(len(self.files.get(name, b"x")))}
                entries[head] = {"name": head, "path": inside + head, "type": "DIRECTORY" if rest else "FILE", **size}
        return httpx.Response(200, json={"files": list(entries.values())})


@pytest.fixture
def studio(monkeypatch):
    monkeypatch.delenv("GCREATIVE_GEMINI_KEY_FILE", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setattr(agents.time, "sleep", lambda s: None)
    client = StudioClient(Mock(profile_name="local"))
    client.google = Google()
    client._agent_transport = httpx.MockTransport(client.google)
    client.app = {
        "src/App.tsx": b"old app",
        "package.json": b"{}",
        "src/old.ts": b"old",
        "public/logo.png": b"\x89PNG\xff\xfe",
        ".aistudio/artifacts/shot.png": b"\x89PNG\xff\xfe",
    }
    client.tier, client.saves = 20, []
    client.project_tier = lambda project: {"tier": client.tier} if project == "projects/4711" else {}

    def call(method, args=None, **_):
        if method == "GetApplet":
            return [[args[0], ["10"], ["9"], INFO, 1, [1, 1, 1]], "chat"]
        if method == "GetCodeAssistantSnapshot":
            return [["user", "v", None, ["12", 3], [[p, sha(d)] for p, d in client.app.items()], None]]
        if method == "CreateUserSnapshot":
            client.saves.append(args[1])
            for change in args[1]:
                if len(change) == 3:
                    del client.app[change[0]]
                else:
                    client.app[change[0]] = client.uploads[change[3][1]]
            return [None, None, [1]]
        raise AssertionError(method)

    client.uploads = {}
    client.transport = Mock()
    client.transport.call = call
    client.transport.upload = lambda data: client.uploads.setdefault(sha(data), data) and sha(data)
    client._fetch = lambda app_id, manifest, cached: {p: client.app[p] for p in manifest}
    client._edit_trajectory = lambda app_id: "chat"
    return client


def test_build_without_a_click(studio):
    studio.google.states = ["in_progress", "in_progress", "completed"]
    result = studio.app_build(APP, "Make it blue")
    assert result["saved"] and result["price"] == "free" and result["answer"] == "All done."
    assert result["changed"] == ["src/App.tsx", "src/new.ts"] and result["removed"] == ["src/old.ts"]
    assert len(studio.saves) == 1
    assert studio.app["src/App.tsx"] == b"new app" and studio.app["public/logo.png"].startswith(b"\x89PNG")
    assert ".aistudio/artifacts/shot.png" in studio.app and "package-lock.json" not in studio.app


def test_what_the_agent_gets(studio):
    run = studio.agent_run("Make it blue", APP, budget=50_000)
    body = studio.google.started[0]
    assert body["agent"] == "antigravity-preview-09-2026" and body["background"] is True
    assert body["agent_config"] == {
        "type": "antigravity",
        "model": "gemini-4-neon",
        "max_total_tokens": 50_000,
    }
    assert {s["target"]: s["content"] for s in body["environment"]["sources"]} == {
        "/workspace/app/src/App.tsx": "old app",
        "/workspace/app/package.json": "{}",
        "/workspace/app/src/old.ts": "old",
    }
    assert body["input"].endswith("Make it blue") and "public/logo.png" in body["input"]
    assert run["not_given"] == ["public/logo.png"] and ".aistudio" not in body["input"]
    studio.agent_run("A small shop")
    assert studio.google.started[1]["environment"] == "remote"


def test_a_billed_project_is_refused_before_anything_starts(studio):
    studio.tier = 30
    with pytest.raises(GCreativeError, match="billed"):
        studio.agent_run("x", APP)
    studio.google.asks_project = "{}"
    with pytest.raises(GCreativeError, match="cannot be checked"):
        studio.agent_run("x")
    studio.google.asks_project = '{"consumer":"projects/1"}'
    studio.project_tier = Mock(side_effect=RpcError("no access", 403))
    with pytest.raises(GCreativeError, match="cannot see"):
        studio.app_build(APP, "x")
    assert studio.google.started == []
    assert studio.agent_run("x", allow_cost=True)["price"] == "costs allowed"


def test_the_key_goes_only_to_the_api(studio):
    studio.app_build(APP, "x")
    assert {host for host, key in studio.google.seen if key} == {
        "generativelanguage.googleapis.com",
        "kgsearch.googleapis.com",
    }
    assert ("storage.googleapis.com", None) in studio.google.seen
    api = agents.AgentApi(
        KEY, httpx.MockTransport(lambda r: httpx.Response(400, json={"error": {"message": f"bad key {KEY}"}}))
    )
    with pytest.raises(GCreativeError) as caught:
        api.call("GET", "interactions/x")
    assert KEY not in str(caught.value) and "***" in str(caught.value)
    away = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "https://evil.test/x"}))
    with pytest.raises(GCreativeError, match="could not be downloaded"):
        agents.AgentApi(KEY, away).media("environments/e/files/x")


def test_status_follow_up_and_stop(studio):
    studio.google.states = ["in_progress"]
    run = studio.agent_run("x", APP)["run_id"]
    state = studio.agent_status(run)
    assert (state["status"], state["doing"], state["tokens"]) == ("running", "npm run build", 1234)
    assert studio.agent_wait(run, timeout=0)["timed_out"]
    with pytest.raises(GCreativeError, match="still working"):
        studio.agent_send(run, "and green")
    with pytest.raises(GCreativeError, match="still working"):
        studio.agent_save(run)
    studio.google.states = ["completed"]
    second = studio.agent_send(run, "and green")
    body = studio.google.started[1]
    assert (body["previous_interaction_id"], body["environment"], body["input"]) == (run, "env1", "and green")
    assert studio.agent_save(second["run_id"])["app_id"] == APP
    assert studio.agent_stop(run)["status"] == "cancel_requested" and studio.google.canceled


def test_a_run_that_did_not_finish_changes_nothing(studio):
    studio.google.states = ["failed"]
    result = studio.app_build(APP, "x")
    assert result["status"] == "failed" and not result["saved"] and "quota" in result["errors"][0]
    studio.google.states = ["incomplete"]
    assert studio.app_build(APP, "x")["status"] == "budget_reached"
    assert studio.saves == []


def test_changes_made_meanwhile_are_not_overwritten(studio):
    run = studio.agent_run("x", APP)["run_id"]
    studio.app["src/App.tsx"] = b"edited by hand"
    with pytest.raises(GCreativeError, match="changed in the meantime"):
        studio.agent_save(run)
    assert studio.saves == []


def test_files_of_a_run_google_has_already_forgotten(studio, monkeypatch, tmp_path):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path))
    run = studio.agent_run("a small shop")["run_id"]
    with pytest.raises(GCreativeError, match="no files yet"):
        studio.agent_files(run)
    studio.agent_status(run)
    studio.google.states = ["forgotten"]
    assert [f["path"] for f in studio.agent_files(run)] == ["package.json", "src/App.tsx", "src/new.ts"]
    with zipfile.ZipFile(studio.agent_download(run)["path"]) as archive:
        assert sorted(archive.namelist()) == ["package.json", "src/App.tsx", "src/new.ts"]


def test_where_the_key_comes_from(monkeypatch, tmp_path):
    file = tmp_path / "keys.env"
    file.write_text(f"OTHER=1\nexport GEMINI_API_KEY='{KEY}'  # free\n")
    monkeypatch.setenv("GEMINI_API_KEY", "x" * 30)
    monkeypatch.setenv("GCREATIVE_GEMINI_KEY_FILE", str(file))
    assert agents.api_key() == KEY
    file.write_text(KEY + "\n")
    assert agents.api_key() == KEY
    file.write_text("OTHER=secret-value\nMORE=2\n")
    with pytest.raises(GCreativeError) as caught:
        agents.api_key()
    assert "secret-value" not in str(caught.value)
    monkeypatch.delenv("GCREATIVE_GEMINI_KEY_FILE")
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(GCreativeError, match="aistudio.google.com/api-keys"):
        agents.api_key()


def test_wrong_options_start_nothing(studio):
    for call in (
        lambda: studio.agent_run("x", model="gpt"),
        lambda: studio.agent_run("x", budget=5),
        lambda: studio.agent_run("  "),
        lambda: studio.agent_status("../../etc/passwd"),
        lambda: studio.agent_status("v1_unknownrun"),
    ):
        with pytest.raises(GCreativeError):
            call()
    assert studio.google.started == []
