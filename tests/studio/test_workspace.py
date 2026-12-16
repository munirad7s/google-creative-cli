import base64
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, call

import httpx
import pytest

from gcreative import safety
from gcreative.errors import GCreativeError
from gcreative.services.studio import generation, playground, tools, ui
from gcreative.services.studio.client import StudioClient
from gcreative.services.studio.library import pages

NAME = "Travel notes"
PROJECT = "projects/123"
MODEL = "models/demo"
PROMPT = "prompts/new"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_HOME", str(tmp_path))
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path / "downloads"))
    studio = StudioClient(Mock(profile_name="local"))
    studio.transport = Mock()
    return studio


def test_catalog_and_tokens(client, tmp_path):
    rpc = client.transport.call
    model = [MODEL, None, "v", "Demo", "Text", 32, 50, ["generateContent"], 0.8, 0.9, 5]
    rpc.side_effect = [model, [1, 3], [7], [8]]
    assert client.model_get("demo")["top_p"] == 0.9
    assert client.model_quota("demo")["limits"] == [1, 3]
    assert client.token_count("demo", NAME)["tokens"] == 7
    rpc.assert_called_with("CountTokens", [MODEL, [[[[None, NAME]], "user"]]])
    f = tmp_path / (NAME + ".txt")
    f.write_text(NAME)
    assert client.token_count("demo", NAME, [NAME, NAME], NAME, [str(f)])["tokens"] == 8
    request = rpc.call_args.args[1][2]
    assert request[5] == [[[None, NAME]], "user"]
    assert request[1][1][1] == "model"
    assert request[1][2][0][1][2][0] == "text/plain"
    with pytest.raises(GCreativeError):
        client.token_count("demo", "  ")
    with pytest.raises(GCreativeError):
        client.token_count("demo", NAME, ["odd"])


def test_any_prompt_text(client):
    prompt = "  Explain Bearer authentication.\n例を示してください。\n"
    system = "Keep the formatting.\nBe concise."
    rpc = client.transport.call
    rpc.return_value = [PROMPT]
    assert client.prompt_create("  旅 ✈  ", prompt, MODEL, system)["prompt_id"] == PROMPT
    draft = rpc.call_args.args[1][0]
    assert draft[4] == ["旅 ✈"]
    assert draft[12] == [system]
    assert draft[13][1][0][0] == prompt


@pytest.mark.parametrize("text", ["", "  ", "\n\t"])
def test_empty_text_rejected(client, text):
    with pytest.raises(GCreativeError):
        client.prompt_create(NAME, text, MODEL)
    with pytest.raises(GCreativeError):
        client.instruction_create(NAME, text)
    with pytest.raises(GCreativeError):
        client.playground_start("Hello", followups=[text])
    with pytest.raises(GCreativeError):
        client.code_render(text)
    client.transport.call.assert_not_called()


@pytest.mark.parametrize("name", ["", "   ", "a\nb", "a\r", "a\tb", "a\x00b", "a\x7f", "a\x85", "a\u2028b"])
def test_invalid_names(client, name):
    with pytest.raises(GCreativeError, match="single-line"):
        client.space_create(name)
    client.transport.call.assert_not_called()


def test_attachment_validation(client, tmp_path, monkeypatch):
    file = tmp_path / "Photo 1.png"
    file.write_bytes(b"png")
    check = Mock(wraps=safety.upload_file)
    monkeypatch.setattr(safety, "upload_file", check)
    client.transport.call.return_value = [42]
    assert client.token_count(MODEL, "Describe", attachments=[str(file)])["tokens"] == 42
    check.assert_called_once_with(str(file), "image", "audio", "video", "document")
    monkeypatch.setattr(safety, "_untrusted", True)
    monkeypatch.setenv("GCREATIVE_UPLOAD_DIRS", str(tmp_path / "allowed"))
    with pytest.raises(GCreativeError, match="Uploads through MCP"):
        client.token_count(MODEL, "Describe", attachments=[str(file)])
    with pytest.raises(GCreativeError, match="Uploads through MCP"):
        client.playground_start("Describe", attachments=[str(file)])
    with pytest.raises(GCreativeError, match="Uploads through MCP"):
        ui.submit("local", prompt="Describe", attachments=[str(file)])


def test_create_writes_no_local_files(client, tmp_path):
    rpc = client.transport.call
    rpc.side_effect = [
        [PROMPT],
        [["item", NAME, "Be concise"]],
        ["spaces/s", NAME],
        [20],
        ["datasets/d", NAME],
        [20],
        [["sample"]],
    ]
    client.prompt_create(NAME, "Plan a trip", MODEL)
    client.instruction_create(NAME, "Be concise")
    client.space_create(NAME)
    client.dataset_create(PROJECT, NAME)
    client.agent_create(PROJECT, NAME, "Summarize itineraries", MODEL)
    assert list(tmp_path.iterdir()) == []


def test_existing_prompt_cycle(client):
    rpc = client.transport.call
    new = "Summer plans"
    row = [PROMPT, None, None, [0.7, None, MODEL], [NAME, None, ["owner", 1], None, None, [1, 1]]] + [
        None
    ] * 7
    row += [[NAME], [[[NAME] + [None] * 7 + ["user"], ["secret"] + [None] * 18 + [1]], [[NAME]]]]
    renamed = [*row[:4], [new, *row[4][1:]], *row[5:]]
    rpc.side_effect = [[[row], "c"], [], row, row, [], renamed, renamed, []]
    assert client.prompt_list("travel")[0]["owned"]
    assert rpc.call_args_list[1] == call("ListPrompts", [100, "c"])
    item = client.prompt_get(PROMPT)
    assert item["system"] == NAME and len(item["turns"]) == 1
    assert item["draft"][0]["text"] == NAME
    assert client.prompt_rename(PROMPT, f" {new} ", PROMPT)["title"] == new
    assert rpc.call_args_list[-2] == call("UpdatePrompt", [renamed])
    assert client.prompt_delete("new", PROMPT) == {"deleted": PROMPT}
    rpc.assert_called_with("DeletePrompt", [PROMPT])


@pytest.mark.parametrize("owner", [0, None, "false"])
def test_prompt_requires_owner_and_full_id(client, owner):
    rpc = client.transport.call
    rpc.return_value = [PROMPT, None, None, None, [NAME, None, ["user", owner]]]
    with pytest.raises(GCreativeError, match="confirm"):
        client.prompt_delete("new", "new")
    with pytest.raises(GCreativeError, match="confirm"):
        client.prompt_rename(PROMPT, NAME, "wrong")
    rpc.assert_not_called()
    with pytest.raises(GCreativeError, match="own"):
        client.prompt_delete(PROMPT, PROMPT)
    with pytest.raises(GCreativeError, match="own"):
        client.prompt_rename(PROMPT, NAME, PROMPT)
    assert rpc.call_args_list == [call("GetPrompt", [PROMPT])] * 2


def test_missing_id_and_cursor(client):
    client.transport.call.return_value = []
    with pytest.raises(GCreativeError, match="prompt ID"):
        client.prompt_create(NAME, NAME, MODEL)
    with pytest.raises(GCreativeError, match="pagination"):
        list(pages(Mock(return_value=[[], "x"]), "List", [], 0))


def test_instructions(client):
    row = ["item", NAME, NAME]
    rpc = client.transport.call
    rpc.side_effect = [[row], [row], [row], [row], [row], []]
    assert client.instruction_create(NAME, NAME)["instruction_id"] == "item"
    assert client.instruction_get("item")["title"] == NAME
    assert client.instruction_update("item", NAME, "item")["text"] == NAME
    assert client.instruction_delete("item", "item")["deleted"] == "item"


def test_code(client):
    client.transport.call.return_value = [None, [[1, 2, "demo"]]]
    assert client.code_templates()[0]["language"] == 2
    path = Path(client.code_export(MODEL, NAME + " '\"", '{"temperature":1}')["path"])
    compile(path.read_text(), str(path), "exec")
    with pytest.raises(GCreativeError):
        client.code_export(MODEL, NAME, "[]")


def test_code_render_accepts_multiline_prompt(client, monkeypatch):
    page = Mock()

    @contextmanager
    def browser(*args):
        yield page, []

    monkeypatch.setattr(playground, "browser", browser)
    monkeypatch.setattr(playground, "select", Mock())
    page.get_by_label.return_value.count.return_value = 0
    panel = page.locator.return_value.filter.return_value.first
    panel.locator.return_value.first.inner_text.return_value = "Python"
    panel.locator.return_value.first.text_content.return_value = "print(42)"
    prompt = "What is six times seven?\nShow your work."
    result = client.code_render(prompt, settings=json.dumps({"system": "Use plain English."}))
    page.locator.return_value.first.fill.assert_called_once_with(prompt)
    page.get_by_placeholder.return_value.fill.assert_called_once_with("Use plain English.")
    assert Path(result["path"]).read_text() == "print(42)"


def test_dashboard(client):
    rpc = client.transport.call
    bill = ["billingAccounts/x", "demo", "USD", 20]
    lim = [PROJECT, ["USD", "10"]]
    rpc.side_effect = [
        [None] * 4 + [[[PROJECT, 1]]],
        [[[PROJECT, "slug", "Demo", ["bill"], 1, 20]]],
        [None, [[PROJECT, "slug"]]],
        [20],
        lim,
        [[lim]],
        [[["demo", 20, 2, 1, ["32"]]]],
        [[["demo"]]],
        [[[[[["1"], ["5"]]], "demo"]], ["1"], ["2"], ["1"]],
        [[bill]],
        bill,
        [[lim]],
        [1],
        [None, 1, [1]],
        [[[["id", "outage", 1]]]],
    ]
    assert client.project_list()[0]["tier"] == 20
    assert client.project_default()["project"] == PROJECT
    assert client.project_tier(PROJECT)["tier"] == 20
    assert client.project_limit(PROJECT)["limit"]["currency"] == "USD"
    assert len(client.project_limits([PROJECT])) == 1
    assert client.project_rates(PROJECT)[0]["value"] == "32"
    assert client.quota_models()[0]["model"] == "demo"
    assert client.usage_metrics(PROJECT)["series"][0]["points"][0]["value"] == "5"
    assert client.billing_list()[0] == client.billing_get("x")
    assert client.billing_credits([PROJECT])[0]["credit"]["units"] == "10"
    assert client.account_status()["benefit_tier"] == 1
    assert client.service_incidents()[0]["id"] == "id"


def test_browser_lists(client, monkeypatch):
    page = Mock()
    response = page.wait_for_event.return_value
    response.status = 200

    @contextmanager
    def browser(*args):
        yield page, []

    monkeypatch.setattr(playground, "browser", browser)
    response.text.return_value = json.dumps([[["resource", "Demo", "hidden", None, None, PROJECT]]])
    assert client.key_list() == [{"name": "Demo", "project": PROJECT}]
    response.text.return_value = json.dumps([[["turn", [MODEL, "hidden"]]]])
    assert client.log_list() == [{"name": "turn", "model": MODEL, "created": None}]
    client.transport.call.assert_not_called()
    response.status = 403
    with pytest.raises(GCreativeError, match="403"):
        client.key_list()
    client.transport.call.side_effect = [
        [[["uid", "Display"]]],
        [["preset", "default"], None, 1],
        [["demo"]],
        [2],
        ["turn", [MODEL]],
    ]
    assert client.key_names(PROJECT, ["uid"]) == [{"name": "Display", "project": PROJECT}]
    assert not client.trace_status(PROJECT)["enabled"]
    assert client.log_functions(PROJECT) == ["demo"]
    assert client.log_count(PROJECT)["count"] == 2
    assert client.log_get(PROJECT, "turn")["model"] == MODEL


def test_dataset(client):
    row = ["datasets/d", NAME, [], None, False]
    rpc = client.transport.call
    populated = [row[0], row[1], ["turn"], None, False]
    rpc.side_effect = [[20], row, [base64.b64encode(b"{}\n").decode()], populated, []]
    assert client.dataset_create(PROJECT, NAME)["name"] == NAME
    assert rpc.call_args.args[1][1][4] is False
    assert Path(client.dataset_export(PROJECT, "d")["path"]).read_bytes() == b"{}\n"
    assert client.dataset_delete(PROJECT, "d", "datasets/d")["deleted"] == "datasets/d"
    rpc.side_effect = [[base64.b64encode(b'{"authorization":"hidden"}').decode()]]
    with pytest.raises(GCreativeError, match="withheld"):
        client.dataset_export(PROJECT, "d")


def test_assets(client):
    rpc = client.transport.call
    rpc.side_effect = [["folder"], ["secret"], ["secret"], [PROMPT], ["secret"], ["secret"], ["secret"]]
    meta = {"id": "new", "name": "media", "mimeType": "image/png", "size": "3", "shared": True}
    request = client.transport.session.request
    request.side_effect = [
        httpx.Response(200, json={"files": [meta], "nextPageToken": "cursor"}),
        httpx.Response(200, json={"files": []}),
        httpx.Response(200, json=meta),
        httpx.Response(200, json=meta),
        httpx.Response(200, content=b"png"),
    ]
    assert len(client.asset_list()) == 1
    assert client.prompt_sharing(PROMPT)["shared"]
    assert Path(client.asset_download("new")["path"]).read_bytes() == b"png"
    with pytest.raises(GCreativeError):
        client.asset_get("../other")
    assert request.call_args.kwargs["follow_redirects"] is False


def test_agents(client):
    rpc = client.transport.call
    agent = ["sample", None, None, None, None, None, "summary", NAME]
    rpc.side_effect = [
        [[["t", "Demo"]]],
        [["t", "Demo"]],
        [[["connector"]]],
        [30],
        [20],
        [agent],
        [agent],
        [],
        [[["env"]]],
        [[["chat"]]],
        [[["trigger"]]],
        [["trigger"]],
        [[["event"]]],
        [[["a"]]],
        [[["s"]]],
    ]
    assert client.agent_templates()[0]["title"] == client.agent_template("t")["title"]
    assert client.connector_templates()[0]["id"] == "connector"
    with pytest.raises(GCreativeError, match="free-tier"):
        client.agent_create(PROJECT, NAME, NAME, MODEL)
    assert client.agent_create(PROJECT, NAME, NAME, MODEL)["id"] == "sample"
    assert client.agent_delete(PROJECT, "sample", "sample")["deleted"] == "sample"
    assert client.environment_list(PROJECT)[0]["id"] == "env"
    assert client.conversation_list(PROJECT)[0]["id"] == "chat"
    assert client.trigger_list(PROJECT)[0]["id"] == client.trigger_get(PROJECT, "trigger")["id"]
    assert client.trigger_history(PROJECT, "trigger")[0]["id"] == "event"
    assert client.applet_agents("app")[0]["id"] == "a"
    assert client.applet_sessions("app")[0]["id"] == "s"


def test_spaces_and_discovery(client):
    rpc = client.transport.call
    sp = ["spaces/s", NAME]
    item = ["items/i", 2, "App"]
    rpc.side_effect = [
        [[item]],
        [item],
        sp,
        [sp, [item]],
        [],
        [[sp]],
        [],
        [[["campaign"]]],
        [[["agent"]]],
        [[["hidden", 2]]],
        [[["idea"]]],
    ]
    assert client.item_list()[0] == client.item_get("i")
    assert client.space_create(NAME) == client.space_window("s")["space"]
    assert not client.space_conversations("s")
    assert client.space_delete("s", "spaces/s")["deleted"] == "spaces/s"
    assert client.eval_list()[0]["id"] == "campaign"
    assert client.otto_list()[0]["id"] == "agent"
    assert client.stash_list() == [{"size": 2}]
    assert client.idea_list() == [{"id": "idea"}]


def test_media(client):
    m = ["models/gemini-4-live"] + [None] * 65 + [[["demo", "Voice"]]]
    client.transport.call.side_effect = [[[m]], [[m]], [], [], [1, [[["file"]]]]]
    assert client.live_options()["voices"][0]["name"] == "demo"
    assert client.voice_custom(PROJECT) == []
    assert client.video_wait("operations/demo", 0)["timed_out"]
    assert client.video_status("operations/demo")["drive_ids"] == ["file"]
    part = [None, "visible"]
    hidden = [None, "hidden"] + [None] * 10 + [1]
    audio = [None, None, ["audio/wav", "YWJj"]]
    stream = [[[[[[[part, hidden, audio], "model"]]]]]]
    result = playground.decode("GenerateContent", stream)
    assert result["text"] == "visible"
    assert Path(result["media"][0]["path"]).read_bytes() == b"abc"
    assert playground.decode("GenerateImage", [[["YWJj", "image/png"]]])["media"][0]["bytes"] == 3
    assert playground.decode("GenerateVideo", ["operations/demo"])["operation"] == "operations/demo"


def test_jobs(client, monkeypatch):
    def launch(*args, stdin, **kwargs):
        generation._execute(generation._directory(args[0][-1]), json.load(stdin))

    monkeypatch.setattr(generation.subprocess, "Popen", launch)
    send = Mock(return_value={"text": "demo"})
    monkeypatch.setattr(playground, "generate", send)
    job = client.playground_start(NAME, followups=[NAME])
    assert client.playground_wait(job["job_id"])["status"] == "completed"
    assert send.call_args.kwargs["prompts"] == [NAME, NAME]
    job = client.playground_compare(NAME, ["a", "b"])
    assert len(client.playground_status(job["job_id"])["results"]) == 2
    monkeypatch.setattr(generation.subprocess, "Popen", Mock())
    job = client.playground_start(NAME)["job_id"]
    assert client.playground_wait(job, 0)["timed_out"]
    assert client.playground_stop(job)["stop_requested"]
    generation._execute(generation._directory(job), {})
    assert client.playground_status(job)["status"] == "stopped"
    with pytest.raises(GCreativeError):
        client.playground_status("../")
    with pytest.raises(GCreativeError):
        client.playground_start("  ")
    assert "thinking" in client.playground_options()["selectors"]


@pytest.mark.parametrize("price", ["Input: $1", "Paid", "upgrade", "€ 1"])
def test_price_gate(price):
    page = Mock()
    row = page.locator.return_value.last.locator.return_value.filter.return_value.first
    row.inner_text.return_value = price
    with pytest.raises(GCreativeError, match="pricing"):
        playground.select(page, "demo")
    row.click.assert_not_called()


def test_surface():
    names = {name for name, _ in tools.actions()}
    assert {"app_get", "playground_start", "key_list", "prompt_get", "space_list", "asset_list"} <= names
    assert not {"key_create", "key_delete", "trace_enable", "billing_enable", "trigger_run"} & names


def test_http_denies_guarded(client):
    from gcreative.services.studio.protocol import GUARDED, Transport

    session = Mock()
    rpc = Transport(session)
    for name in GUARDED:
        with pytest.raises(GCreativeError, match="browser"):
            rpc.call(name)
    session.request.assert_not_called()


def test_starters(client):
    assert "gempix-plot-graph" in client.sample_list("plot")
    client.transport.call.side_effect = [["demo", [None] * 4 + [["title"]]], [], [[["title", "text"]]]]
    assert client.sample_get("demo")["title"] == "title"
    assert client.model_starters("demo") == []
    assert client.notice_list() == [{"title": "title", "text": "text"}]


def test_tool_parts():
    args = [[["amount", [None, 0]], ["city", [None, None, "demo"]], ["token", [None, None, "hidden"]]]]
    parts = [[None] * 7 + [[1, "print(1)"]], [None] * 8 + [[1, "1"]], [None] * 10 + [["lookup", args]]]
    stream = [[[[[[parts, "model"]]]]]]
    events = playground.decode("GenerateContent", stream)["tools"]
    assert events == [
        {"language": 1, "code": "print(1)"},
        {"outcome": 1, "output": "1"},
        {"function": "lookup", "arguments": {"city": "demo", "amount": 0}},
    ]


@pytest.mark.parametrize(
    ("kind", "model"),
    [
        ("image", "image"),
        ("speech", "tts"),
        ("video", "omni"),
        ("music", "lyria"),
        ("chat", "demo"),
        ("transcribe", "stt"),
    ],
)
def test_ui_submission(monkeypatch, kind, model, tmp_path):
    page = Mock()

    @contextmanager
    def browser(profile, path, allowed):
        assert path == playground.ROUTES[kind]
        assert "GenerateContent" in allowed
        yield page, []

    monkeypatch.setattr(playground, "browser", browser)
    monkeypatch.setattr(playground, "select", Mock())
    page.locator.return_value.first.inner_text.return_value = model
    page.get_by_label.return_value.count.return_value = 0
    request = Mock(url="https://example.clients6.google.com/$rpc/service/GenerateContent")
    response = request.response.return_value
    response.url = request.url
    response.status = 200
    response.text.return_value = json.dumps([[[[[[[[None, "yes"]], "model"]]]]]])

    def submit(*args):
        page.on.call_args.args[1](request)

    page.get_by_role.return_value.first.press.side_effect = submit
    file = tmp_path / (NAME + ".wav")
    file.write_bytes(b"synthetic")
    result = playground.generate(
        "local",
        kind,
        model,
        [NAME, NAME] if kind == "chat" else [NAME],
        {"voice": "test", "speaker2": NAME} if kind == "speech" else {},
        [str(file)] if kind == "transcribe" else [],
    )
    assert result["turns"][-1]["text"] == "yes"
    assert len(result["turns"]) == (2 if kind == "chat" else 1)
    if kind == "transcribe":
        page.locator.return_value.first.set_input_files.assert_called_once_with([str(file)])


def test_settings_editors():
    page = Mock()
    page.get_by_label.return_value.count.return_value = 0
    page.get_by_label.return_value.last.input_value.return_value = "0.5"
    page.get_by_role.return_value.get_attribute.return_value = "false"
    playground.configure(
        page,
        {
            "temperature": 0.5,
            "system": NAME,
            "thinking": "Low",
            "stop": "end",
            "functions": [{"name": "demo"}],
            "structured": {"type": "object"},
            "code": True,
        },
    )
    assert page.get_by_role.return_value.click.call_count == 4
    with pytest.raises(GCreativeError):
        playground.configure(page, {"invalid": True})


def test_paid_dataset_rejection(client):
    client.transport.call.return_value = [30]
    with pytest.raises(GCreativeError, match="free-tier"):
        client.dataset_create(PROJECT, NAME)
    assert client.transport.call.call_count == 1


def test_resource_checks_before_mutation(client):
    rpc = client.transport.call
    with pytest.raises(GCreativeError, match="confirm"):
        client.instruction_update("item", NAME, "wrong")
    with pytest.raises(GCreativeError, match="confirm"):
        client.space_delete("s", "s")
    with pytest.raises(GCreativeError, match="confirm"):
        client.agent_delete(PROJECT, "sample", "")
    with pytest.raises(GCreativeError, match="confirm"):
        client.dataset_delete(PROJECT, "d", "d")
    rpc.assert_not_called()
    rpc.side_effect = [[["other", NAME, NAME]], ["datasets/d", NAME, [], None, True]]
    with pytest.raises(GCreativeError, match="mismatch"):
        client.instruction_delete("item", "item")
    with pytest.raises(GCreativeError, match="private"):
        client.dataset_delete(PROJECT, "d", "datasets/d")
    assert rpc.call_count == 2


def test_worker_without_saved_profile(client):
    job = client.playground_start(NAME)
    state = client.playground_wait(job["job_id"], timeout=15)
    assert state["status"] == "failed"
    assert NAME not in state["error"]
