"""What happens when Google refuses the automated page, and how a run in a chat is read.

The event order is the one of a real run: a follow-up message, a queued note and a manual edit all keep the
generation ID the chat got with its first message.
"""

import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from gcreative.errors import GCreativeError, ProfileBusy, RpcError
from gcreative.services.studio import handover, ui
from gcreative.services.studio.client import StudioClient
from gcreative.services.studio.protocol import progress, turn

APP = "demo-app"
INFO = ["Demo", None, None, None, "default", None, None, 1, [1]]
NOW = 2000


def row(kind, at, author="model", text="", state=1, generation="job"):
    r = [None] * 23
    slot = {"tool": 2, "error": 5, "snapshot": 8, "action": 9}
    if kind == "message":
        r[0] = [[[[None, text]], author]]
    else:
        r[slot[kind]] = ["x"]
    r[6], r[7], r[12], r[16] = [str(at), 5], [str(at + 1), 0], state, generation
    return r


FIRST = [
    row("message", 100, "user", "build it"),
    row("message", 101),
    row("error", 102, state=4),
    row("message", 103, text="Please send it again."),
    row("snapshot", 110),
    row("message", 500, "user", "I made some changes.", generation=None),
    row("snapshot", 500),
]
FOLLOW_UP = [
    row("message", 1000, "user", "now really"),
    row("message", 1001),
    row("tool", 1100),
    row("message", 1050, "user", "a queued note"),
    row("message", 1101, state=2),
]


def read(rows, now=NOW):
    return progress([turn(r) for r in rows if r[16]], now)


def test_status_belongs_to_the_newest_message():
    assert read(FIRST) == "completed"
    assert read(FIRST + FOLLOW_UP[:1]) == "running"
    assert read(FIRST + FOLLOW_UP) == "running"
    assert read([*FIRST, *FOLLOW_UP, row("snapshot", 1200)]) == "completed"
    assert read([]) == "unknown"


def test_a_failed_step_is_the_end_only_when_nothing_follows():
    failed = [*FIRST, *FOLLOW_UP[:2], row("error", 1990, state=4)]
    assert read(failed, now=1995) == "running"
    assert read(failed, now=2100) == "failed"
    assert read([*failed, row("message", 1992, state=2)], now=2100) == "running"


class Studio:
    """Just enough of the service: apps, their chat and a person who may press Send."""

    def __init__(self):
        self.rows, self.apps, self.on_poll, self.polls = list(FIRST), [APP], None, 0
        self.just_finished = False

    def call(self, method, args=None, **_):
        if method == "GetApplet":
            return [self.app(args[0]), "chat"]
        if method == "ListApplets":
            self.poll()
            return [[[None, self.app(a)] for a in self.apps]]
        if method == "LoadCodeAssistantInteractionHistory":
            self.poll()
            return [None, self.rows[-args[1] :]]
        if method == "SendAgentFollowUpMessage":
            if self.just_finished:
                raise RpcError("Studio SendAgentFollowUpMessage failed (HTTP 400).", 400)
            return ["note-1"]
        assert method == "ListCodeAssistantOfflineGenerations", method
        return []

    def app(self, app_id):
        return [app_id, ["10"], ["9"], INFO, 1, [1, 1, 1]]

    def poll(self):
        self.polls += 1
        if self.on_poll:
            self.on_poll(self.polls)


@pytest.fixture
def studio(monkeypatch):
    client = StudioClient(Mock(profile_name="local"))
    client.transport = client.studio = Studio()
    client.opened = []
    monkeypatch.setattr(handover, "open_page", lambda profile, url: client.opened.append(url) or True)
    monkeypatch.setattr(handover, "account", lambda profile: "me@example.com")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    client.refuse = lambda **result: monkeypatch.setattr(
        ui, "submit", Mock(side_effect=ui.NotSent("StreamRunAgentTask HTTP 403", result))
    )
    client.refuse(app_id=APP)
    return client


def prompt_in(url):
    return parse_qs(urlsplit(url).query)["prompt"][0]


def test_a_follow_up_is_recognised_although_the_chat_keeps_its_id(studio, monkeypatch):
    def accepted(*_, **__):
        studio.studio.rows += FOLLOW_UP[:2]
        return {"app_id": APP}

    monkeypatch.setattr(ui, "submit", accepted)
    result = studio.chat_send(APP, "now really")
    assert result["generation_id"] == "job" and result["status"] == "submitted" and "warning" not in result
    assert studio.opened == []


def test_a_working_builder_gets_the_message_without_browser_and_click(studio, monkeypatch):
    submit = Mock(return_value={"app_id": APP, "generation_id": "job", "trajectory_id": "chat"})
    monkeypatch.setattr(ui, "submit", submit)
    studio.studio.rows += FOLLOW_UP
    result = studio.chat_send(APP, "one more thing")
    assert (result["status"], result["message_id"], result["generation_id"]) == ("queued", "note-1", "job")
    submit.assert_not_called()
    studio.studio.just_finished = True
    assert studio.chat_send(APP, "one more thing")["status"] == "submitted"
    submit.assert_called_once()
    assert studio.opened == []


def test_refused_message_needs_one_click_and_then_goes_on(studio):
    def person(polls):
        if polls == 5:
            studio.studio.rows.append(row("message", 1000, "user", "changed by the person"))

    studio.studio.on_poll = person
    text = "Größe & Maße: 32 €?\nZweite Zeile #2"
    result = studio.chat_send(APP, text, wait_click=60)
    assert result["status"] == "submitted" and result["generation_id"] == "job"
    assert len(studio.opened) == 1 and studio.opened[0].startswith(f"https://aistudio.google.com/apps/{APP}?")
    assert prompt_in(studio.opened[0]) == text


def test_without_a_click_nothing_is_claimed(studio, capsys):
    result = studio.chat_send(APP, "change", mode="max", model="Gemini 4 Hydrogen", wait_click=0)
    assert result["status"] == "needs_click" and result["opened"]
    assert result["next"].startswith("Choose the model Gemini Hydrogen in Settings, then choose Max next to Send")
    assert "press Send" in capsys.readouterr().err


def test_an_unclear_answer_that_did_start_the_builder_asks_for_nothing(studio, monkeypatch):
    def unclear(*_, **__):
        studio.studio.rows += FOLLOW_UP[:1]
        raise ui.NotSent("No confirmed response from the Build UI", {"app_id": APP})

    monkeypatch.setattr(ui, "submit", unclear)
    assert studio.chat_send(APP, "now really")["status"] == "submitted"
    assert studio.opened == []


def test_a_hiccup_does_not_end_the_wait(studio):
    def person(polls):
        if polls in (4, 5):
            raise GCreativeError("Studio failed. Check connectivity and login.")
        if polls == 7:
            studio.studio.rows.append(row("message", 1000, "user", "change"))

    studio.studio.on_poll = person
    assert studio.chat_send(APP, "change", wait_click=60)["status"] == "submitted"


def test_long_text_and_files_go_into_the_app(studio, monkeypatch, tmp_path):
    saved = {"PROMPT.md": "digest of something else"}
    writes = []

    def write(app_id, path, content, encoding="utf-8", expected_hash=None):
        writes.append((path, encoding, content))

    monkeypatch.setattr(studio, "file_write", write)
    monkeypatch.setattr(studio, "file_list", lambda a: [{"path": p, "sha256": h} for p, h in saved.items()])
    picture = tmp_path / "my logo.png"
    picture.write_bytes(b"\x89PNG")
    result = studio.chat_send(APP, "ä" * 5000, attachments=[str(picture)], wait_click=0)
    assert [w[0] for w in writes] == ["attachments/my-logo.png", "PROMPT-2.md"]
    assert writes[1][2].endswith("attachments/my-logo.png")
    assert "PROMPT-2.md" in prompt_in(result["open"]) and len(result["open"]) < 1000


def test_own_window_open_and_login_expired(studio, monkeypatch):
    monkeypatch.setattr(studio, "app_get", Mock(side_effect=ProfileBusy("A Chrome window is open")))
    result = studio.chat_send(APP, "change")
    assert result["status"] == "needs_click" and prompt_in(studio.opened[0]) == "change"
    assert "cannot be watched" in result["next"]
    with pytest.raises(ProfileBusy):
        studio.chat_send(APP, "x" * 20000)


def test_refused_new_app(studio):
    def person(polls):
        if polls == 3:
            studio.studio.apps.insert(0, "new-app")
            studio.studio.rows = [row("message", 1000, "user", "a shop", generation="fresh")]

    studio.refuse()
    studio.studio.on_poll = person
    result = studio.app_create("a shop", wait_click=60)
    assert (result["app_id"], result["generation_id"], result["status"]) == ("new-app", "fresh", "submitted")
    assert studio.opened[0].startswith("https://aistudio.google.com/apps?prompt=a%20shop")
    with pytest.raises(GCreativeError, match="too long"):
        studio.app_create("x" * 20000)


def test_new_app_that_only_lost_its_message(studio):
    studio.refuse(app_id="half-done")
    result = studio.app_create("a shop", framework="React", wait_click=0)
    assert result["status"] == "needs_click" and "/half-done?prompt=" in result["open"]


def test_refused_copy(studio):
    studio.refuse()
    result = studio.app_copy(APP, "Second", "change it", wait_click=0)
    assert result["status"] == "needs_click" and "Remix" in result["next"]


def test_wrong_options_fail_before_anything_opens(studio):
    for call in (
        lambda: studio.app_create("x", model="Gemini Carbon"),
        lambda: studio.app_create("x", framework="Vue"),
        lambda: studio.chat_send(APP, "x", mode="ultra"),
        lambda: studio.chat_send(APP, "  "),
    ):
        with pytest.raises(GCreativeError):
            call()
    assert studio.opened == [] and studio.studio.polls == 0


def test_model_names_of_both_generations():
    assert ui.model_name("Gemini 4 Neon") == ui.model_name("Gemini Neon") == "Gemini Neon"
    assert ui.model_name("Gemini 3.5 Flash Lite") == "Gemini 3.5 Flash Lite"
    page = Mock()
    ui._configure(page, True, "Gemini Helium", "", "default", [])
    pattern = next(
        c.kwargs["name"] for c in page.get_by_role.call_args_list if c.args[0] == "option"
    )
    assert pattern.match("Gemini Helium New") and pattern.match("Gemini Helium (default)")
    assert not pattern.match("Gemini Helium Paid")


def test_address_limit():
    assert handover.address("https://x.test/apps") == "https://x.test/apps"
    assert handover.fits("https://x.test/apps", "a" * 14000)
    assert not handover.fits("https://x.test/apps", "ä" * 14000)
