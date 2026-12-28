import json
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError

from gcreative.browser.bridge import Bridge
from gcreative.errors import GCreativeError

from .library import attachment
from .protocol import HOME, app_url, field

FRAMEWORKS = ["React", "Next.js", "Angular", "XR Blocks", "Android"]
MODELS = [
    "Gemini Neon",
    "Gemini Helium",
    "Gemini Hydrogen",
    "Gemini 3.5 Flash Lite",
    "Gemini Flash Latest",
    "Gemini Flash-Lite Latest",
]
MODES = ("default", "plan", "max")
START = ("StreamRunAgentTask", "CodeAssistantOffline")
CREATE = ("CreateApplet", "ForkApplet")


class NotSent(GCreativeError):
    """The automated page did not get the message through. `result` holds what it had achieved until then."""

    def __init__(self, message, result):
        super().__init__(message)
        self.result = result


def model_name(name):
    """The name as Build shows it now: Google dropped the generation from "Gemini 4 Neon" and its siblings."""
    return re.sub(r"^Gemini \d+(?:\.\d+)? (?=(?:Neon|Helium|Hydrogen)$)", "Gemini ", name.strip())


def check(model="", framework="", mode="default"):
    if mode not in MODES or model and model_name(model) not in MODELS:
        raise GCreativeError("Choose a supported mode and free model from build options.")
    if framework and framework not in FRAMEWORKS:
        raise GCreativeError("Choose a framework from build options.")


def _method(response):
    url = urlsplit(response.url)
    if not url.hostname or not url.hostname.endswith(".clients6.google.com") or "/$rpc/" not in url.path:
        return ""
    return url.path.rsplit("/", 1)[-1]


def _payload(response):
    try:
        text = response.text()
        return json.loads(text.split("\n", 1)[1] if text.startswith(")]}'") else text)
    except (ValueError, IndexError):
        raise GCreativeError("Unexpected Studio response. Check recent apps before retrying.") from None


def _prompt_box(page):
    # The chat inside an app uses the same editable block as the start page; it was a textarea before.
    return page.locator(
        "div.prompt-textarea[contenteditable]:visible, textarea.cdk-textarea-autosize:visible"
    ).first


def _configure(page, existing, model, framework, mode, attachments):
    if model or framework:
        if existing:
            page.get_by_role("button", name="Settings", exact=True).click()
        else:
            page.locator('button[mattooltip="Settings"]').last.click()
        for index, value in enumerate((model, framework)):
            if value:
                page.locator(".cdk-overlay-pane mat-select").nth(index).click()
                page.get_by_role(
                    "option", name=re.compile("^" + re.escape(value) + r"(?: \(default\)| New)?$")
                ).click()
        page.keyboard.press("Escape")
    if mode != "default":
        # The button carries the current mode, and a notice at the bottom edge can cover it for the mouse.
        current = re.compile(r"^(Default|Plan|Max)\b", re.IGNORECASE)
        page.get_by_role("button", name=current).first.press("Enter")
        page.locator(".cdk-overlay-pane").get_by_role("button", name=mode.title(), exact=True).click()
        page.keyboard.press("Escape")
    if attachments:
        page.locator("input.add-menu-file-input").first.set_input_files(attachments)


def submit(
    profile,
    *,
    app_id="",
    prompt="",
    model="",
    framework="",
    mode="default",
    attachments=None,
    copy=False,
    new_chat=False,
    name="",
):
    check(model, framework, mode)
    model = model_name(model)
    files = [str(attachment(p)) for p in attachments or []]
    if not copy and not prompt.strip():
        raise GCreativeError("Provide a nonempty prompt.")
    result = {} if copy or not app_id else {"app_id": app_id}
    rejected = []
    accepted = []
    ready = []
    stage = "opening the page"

    def observe(response):
        method = _method(response)
        if method in ("ProvisionAndInitializeApplet", "ReconcileDevEnvironment") and response.status == 200:
            ready.append(method)
        if method not in (*CREATE, *START, "ListCloudApiKeys"):
            return
        if response.status >= 400:
            rejected.append(f"{method} HTTP {response.status}")
            return
        if method in CREATE:
            data = _payload(response)
            result["app_id"] = data[0]
            if method == "CreateApplet":
                result["trajectory_id"] = field(data, 3)
        if method in START:
            if method == "CodeAssistantOffline":
                data = _payload(response)
                result.update(generation_id=data[0], trajectory_id=field(data, 1))
            accepted.append(method)

    try:
        with Bridge(profile) as bridge:
            page = bridge.context.new_page()
            page.set_default_timeout(12000)
            page.route("**/*MakerSuiteService/UpdateUserPreferences", lambda route: route.abort())
            page.on("response", observe)
            page.goto(app_url(app_id) if app_id else HOME, wait_until="domcontentloaded", timeout=35000)
            if copy:
                stage = "opening Copy app"
                page.get_by_role("button", name="Copy app", exact=True).click()
                stage = "confirming the remix dialog"
                dialog = page.locator(".cdk-overlay-pane").filter(has=page.locator("#name-input"))
                dialog.wait_for()
                if name:
                    dialog.locator("#name-input").fill(name)
                dialog.get_by_role("button", name=re.compile(r"^(Remix app|Apply)$")).click()
            else:
                stage = "loading the editor"
                box = _prompt_box(page)
                box.wait_for()
                if app_id and not ready:
                    page.wait_for_event(
                        "response",
                        predicate=lambda r: (
                            _method(r) in ("ProvisionAndInitializeApplet", "ReconcileDevEnvironment")
                            and r.status == 200
                        ),
                    )
                if new_chat:
                    page.get_by_role("button", name="New chat", exact=True).click()
                stage = "selecting Build options"
                _configure(page, bool(app_id), model, framework, mode, files)
                stage = "entering the prompt"
                box.fill(prompt)
                send = page.get_by_role("button", name="Send", exact=True)
                if app_id:
                    send.press("Enter")
                else:
                    send.click()
            stage = "waiting for a confirmed submission"
            for _ in range(150):
                page.wait_for_timeout(200)
                if (copy and result.get("app_id")) or (accepted and result.get("app_id")):
                    return result
                if rejected and not rejected[-1].startswith("ListCloudApiKeys"):
                    break
    except (PlaywrightError, ValueError, IndexError) as exc:
        rejected.append(type(exc).__name__ + " while " + stage)
    detail = ", ".join(rejected) or "No confirmed response from the Build UI"
    if result.get("app_id"):
        detail += f" (app {result['app_id']})"
    raise NotSent(
        detail + ". Check recent apps and history before retrying. No automatic resubmission.", result
    )


def run_preview(profile, app_id):
    ready = ("ProvisionAndInitializeApplet", "ReconcileDevEnvironment")
    try:
        with Bridge(profile) as bridge:
            page = bridge.context.new_page()
            page.route("**/*MakerSuiteService/UpdateUserPreferences", lambda route: route.abort())
            with page.expect_response(lambda r: _method(r) in ready, timeout=30000) as response:
                page.goto(app_url(app_id) + "?showPreview=true", wait_until="domcontentloaded", timeout=30000)
            if response.value.status != 200:
                raise GCreativeError(f"Preview provisioning returned HTTP {response.value.status}.")
            return {"provisioned": True}
    except PlaywrightError:
        raise GCreativeError("The page did not confirm preview provisioning.") from None
