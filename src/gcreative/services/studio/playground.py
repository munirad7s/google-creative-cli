import base64
import json
import re
import tempfile
import time
from contextlib import contextmanager

from playwright.sync_api import Error as PlaywrightError

from gcreative import paths
from gcreative.browser.bridge import Bridge
from gcreative.errors import GCreativeError

from .library import attachment, clean, nonempty, rows
from .protocol import ORIGIN, field
from .ui import _method, _payload

ROUTES = {
    "chat": "/prompts/new_chat",
    "image": "/prompts/new_image",
    "video": "/omni",
    "speech": "/generate-speech",
    "music": "/new_music",
    "transcribe": "/prompts/new_chat",
}
RUN = ("GenerateContent", "GenerateImage", "GenerateVideo", "CreateInteractionStream", "CreateInteraction")
PRICE = re.compile(r"[$€£]\s*\d|\b(?:paid|billing|upgrade|pricing|requires? an? API key)\b", re.IGNORECASE)
DEFAULT = "gemma-4-26b-a4b-it"
TOGGLES = {
    "search": "Grounding with Google Search",
    "code": "Code execution",
    "url": "Browse the url context",
    "structured": "Structured outputs",
    "functions": "Function calling",
}
SELECTS = {
    "thinking": "Thinking Level",
    "aspect_ratio": "Aspect ratio",
    "resolution": "Video Resolution",
    "frame_rate": "Video Frame Rate",
    "media_resolution": "Media resolution",
}
NUMBERS = {
    "temperature": "Temperature",
    "top_p": "Top P",
    "max_tokens": "Maximum output tokens",
    "duration": "Video duration in seconds",
}


@contextmanager
def browser(profile, path, allowed=()):
    refused = []

    def route_handler(route):
        method = _method(route.request)
        if method in allowed:
            if "x-aistudio-user-api-key" in route.request.headers:
                refused.append("Selected API key")
                return route.abort()
        elif (
            method
            and not method.startswith(("Get", "List", "Fetch", "Count", "Check", "BatchGet"))
            and method not in ("Create", "Ping", "GenerateAccessToken")
        ):
            return route.abort()
        route.continue_()

    try:
        with Bridge(profile) as bridge:
            page = bridge.context.new_page()
            page.set_viewport_size({"width": 1600, "height": 1000})
            page.set_default_timeout(6000)
            page.route("**/*", route_handler)
            page.on(
                "response",
                lambda r: (
                    refused.append(f"{_method(r)} HTTP {r.status}")
                    if _method(r) in (*allowed, "ListCloudApiKeys") and r.status >= 400
                    else None
                ),
            )
            page.goto(ORIGIN + path, wait_until="domcontentloaded", timeout=20000)
            yield page, refused
    except PlaywrightError as exc:
        detail = ", ".join(refused) or type(exc).__name__
        raise GCreativeError(
            f"Studio page did not confirm the action ({detail}). No automatic retry."
        ) from None


def dashboard(profile, method):
    path = "/api-keys" if method == "ListCloudApiKeys" else "/logs"
    with browser(profile, path) as (page, _):
        response = page.wait_for_event("response", predicate=lambda r: _method(r) == method, timeout=10000)
        if response.status != 200:
            raise GCreativeError(f"Studio {method} HTTP {response.status}.")
        data = _payload(response)
        if method == "ListCloudApiKeys":
            return [{"name": clean(field(r, 1)), "project": clean(field(r, 5))} for r in rows(data)]
        return [log_info(r) for r in rows(data)]


def log_info(r):
    return {"name": clean(field(r, 0)), "model": clean(field(field(r, 1), 0)), "created": field(r, 6)}


def select(page, model, video=False):
    if not re.fullmatch(r"[a-z0-9._-]+", model):
        raise GCreativeError("Choose a model ID from model list.")
    card = page.locator("button.model-selector-card").first
    card.click()
    panel = page.locator(".cdk-overlay-pane").last
    panel.get_by_text("All", exact=True).first.click()
    row = panel.locator("button.content-button").filter(has=page.get_by_text(model, exact=True)).first
    label = row.inner_text()
    if PRICE.search(label) or (video and not re.search(r"\bfree\b", label, re.IGNORECASE)):
        raise GCreativeError(
            "Model displays pricing or requires paid access, or video lacks an explicit free label."
        )
    row.click()
    card.get_by_text(model, exact=True).wait_for()
    page.get_by_label("No API key selected", exact=True).first.wait_for()
    return label


def configure(page, settings):
    if not isinstance(settings, dict) or settings.keys() - set(TOGGLES) - set(SELECTS) - set(NUMBERS) - {
        "system",
        "stop",
        "voice",
        "voice2",
        "speaker2",
    }:
        raise GCreativeError("Unknown run settings. See playground options.")
    if settings.get("system"):
        page.get_by_label("System instructions", exact=True).click()
        page.get_by_placeholder("Optional tone and style instructions for the model").fill(
            nonempty(settings["system"])
        )
        page.keyboard.press("Escape")
    advanced = page.get_by_label("Expand or collapse advanced settings")
    if (
        advanced.count()
        and any(k in settings for k in ("top_p", "stop", "max_tokens", "media_resolution"))
        and not page.get_by_label("Maximum output tokens", exact=True).is_visible()
    ):
        advanced.click()
    for key, value in settings.items():
        if key in TOGGLES:
            editing = (key == "structured" and isinstance(value, dict)) or (
                key == "functions" and isinstance(value, list)
            )
            if not editing and not isinstance(value, bool):
                raise GCreativeError("Expected a boolean, a JSON schema or a function list.")
            toggle = page.get_by_role("switch", name=TOGGLES[key], exact=True)
            if (toggle.get_attribute("aria-checked") == "true") != (editing or value):
                toggle.click()
            if editing:
                dialog = page.locator(".cdk-overlay-pane").filter(has=page.locator("textarea")).last
                if not dialog.is_visible():
                    label = "Edit JSON schema" if key == "structured" else "Edit function declarations"
                    page.get_by_label(label, exact=True).click()
                code = dialog.get_by_role("button", name="Code Editor")
                if not dialog.locator("textarea").is_visible() and code.is_visible():
                    code.click()
                dialog.locator("textarea").fill(json.dumps(value))
                dialog.get_by_role("button", name="Save", exact=True).click()
                dialog.wait_for(state="hidden")
        elif key in SELECTS:
            page.get_by_label(SELECTS[key], exact=True).first.click()
            page.get_by_role("option", name=str(value), exact=True).click()
        elif key in NUMBERS:
            box = page.get_by_label(NUMBERS[key], exact=True).last
            box.fill(str(value))
            box.press("Tab")
            if float(box.input_value()) != float(value):
                raise GCreativeError("The page did not accept a numeric setting.")
        elif key == "stop":
            box = page.get_by_label("Add stop sequence")
            box.fill(str(value))
            box.press("Enter")


def save_media(mime, data):
    suffix = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "video/mp4": ".mp4",
        "audio/wav": ".wav",
        "audio/mpeg": ".mp3",
        "audio/l16": ".pcm",
        "audio/ogg": ".ogg",
    }.get(mime.split(";")[0].lower())
    if not suffix:
        raise GCreativeError("Unsupported generated media type.")
    try:
        blob = base64.b64decode(data, altchars=b"-_", validate=True)
    except (TypeError, ValueError):
        raise GCreativeError("Unreadable generated media.") from None
    with tempfile.NamedTemporaryFile(
        dir=paths.downloads_dir(), prefix="studio-", suffix=suffix, delete=False
    ) as f:
        f.write(blob)
    return {"path": f.name, "bytes": len(blob), "mime": mime}


def _arguments(struct):
    def unpack(value):
        if field(value, 4) is not None:
            return _arguments(value[4])
        if field(value, 5) is not None:
            return [unpack(v) for v in rows(value[5])]
        if field(value, 3) is not None:
            return bool(value[3])
        if field(value, 2) is not None:
            return clean(value[2])
        return field(value, 1)

    return {
        clean(key): unpack(value)
        for key, value in rows(struct)
        if isinstance(key, str)
        and not re.search("token|cookie|secret|password|api.?key|authorization", key, re.IGNORECASE)
    }


def decode(method, data):
    if method == "GenerateVideo":
        op = field(data, 0)
        if isinstance(op, str) and re.fullmatch(r"(?:models/[\w.-]+/)?operations/[\w.-]+", op):
            return {"operation": op}
        raise GCreativeError("Missing video operation name.")
    if method == "GenerateImage":
        images = [save_media(field(r, 1), field(r, 0)) for r in rows(data) if field(r, 1) and field(r, 0)]
        if not images:
            raise GCreativeError("No image returned.")
        return {"media": images}
    if method != "GenerateContent":
        raise GCreativeError("Studio selected the Interactions protocol. No automatic retry.")
    texts = []
    media = []
    tools = []
    for message in rows(data):
        for candidate in rows(message):
            for part in rows(field(candidate, 0)):
                if field(part, 12):
                    continue
                if isinstance(field(part, 1), str):
                    texts.append(part[1])
                inline = field(part, 2)
                if inline:
                    media.append(save_media(field(inline, 0), field(inline, 1)))
                if code := field(part, 7):
                    tools.append({"language": field(code, 0), "code": clean(field(code, 1))})
                if output := field(part, 8):
                    tools.append({"outcome": field(output, 0), "output": clean(field(output, 1))})
                if function := field(part, 10):
                    tools.append(
                        {"function": clean(field(function, 0)), "arguments": _arguments(field(function, 1))}
                    )
    if not media and not texts and not tools:
        raise GCreativeError("No visible output in the Studio stream.")
    return {"text": clean("".join(texts)), "media": media, "tools": tools}


def generate(profile, kind, model, prompts, settings, files, stop=lambda: False):
    if kind not in ROUTES:
        raise GCreativeError("Unknown playground mode.")
    for prompt in prompts:
        nonempty(prompt)
    attachments = [str(attachment(p)) for p in files]
    with browser(profile, ROUTES[kind], RUN) as (page, refused):
        select(page, model, kind == "video")
        if kind == "speech":
            page.get_by_text("Create new dialog", exact=True).first.click()
        configure(page, settings)
        results = []
        for i, prompt in enumerate(prompts):
            if stop():
                raise GCreativeError("Stopped before submission.")
            if not i and attachments:
                page.locator("input.file-input").first.set_input_files(attachments)
            if kind == "speech":
                page.get_by_label("Speech block text").first.fill(prompt)
                if settings.get("speaker2"):
                    page.locator(".add-speech-block-button").click()
                    page.get_by_label("Speech block text").last.fill(nonempty(settings["speaker2"]))
                for index, key in enumerate(("voice", "voice2")):
                    if voice := settings.get(key):
                        page.locator(".voice-chip").nth(index).click()
                        panel = page.locator(".cdk-overlay-pane").last
                        panel.get_by_placeholder("Search 2,000+ voices").fill(voice)
                        panel.locator("button.voice-card-content").filter(
                            has=page.get_by_text(voice, exact=True)
                        ).first.click()
            else:
                page.locator("textarea.cdk-textarea-autosize:visible").first.fill(prompt)
            page.get_by_label("No API key selected", exact=True).first.wait_for()
            card = page.locator("button.model-selector-card").first.inner_text()
            if model not in card.splitlines() or PRICE.search(card):
                raise GCreativeError("Selected model or price changed. Stopped.")
            done = []

            def finished(request, done=done):
                if _method(request) in RUN:
                    done.append(request)

            page.on("requestfinished", finished)
            try:
                page.get_by_role(
                    "button", name=re.compile(r"^(Run|Generate)\b.*Ctrl", re.IGNORECASE)
                ).first.press("Enter")
                deadline = time.monotonic() + 35
                while not done and time.monotonic() < deadline:
                    page.wait_for_timeout(150)
                    if stop():
                        button = page.get_by_role("button", name=re.compile(r"^Stop\b")).first
                        if button.is_visible():
                            button.click()
                        raise GCreativeError("Stopped the browser turn.")
                    if refused:
                        raise GCreativeError(", ".join(refused))
                if not done:
                    raise GCreativeError(
                        "No completed Studio response within 35 seconds. Do not retry automatically."
                    )
                response = done[0].response()
                if not response or response.status != 200:
                    raise GCreativeError("Studio rejected generation.")
                results.append(decode(_method(response), _payload(response)))
            finally:
                page.remove_listener("requestfinished", finished)
        return {"model": model, "turns": results}
