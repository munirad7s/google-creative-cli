import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time

from gcreative import paths
from gcreative.errors import GCreativeError

from . import playground as ui
from .library import attachment, nonempty, resource
from .protocol import field


def _directory(job):
    if not re.fullmatch("[a-f0-9]{32}", job):
        raise GCreativeError("Expected a playground job ID.")
    return paths.home() / "studio-jobs" / job


def _publish(folder, **result):
    with tempfile.NamedTemporaryFile("w", dir=folder, delete=False) as handle:
        json.dump(result, handle)
    os.replace(handle.name, folder / "state")


def _execute(folder, request):
    stop = (folder / "stop").exists
    try:
        if stop():
            _publish(folder, status="stopped")
            return
        _publish(folder, status="running")
        results = []
        for model in request.pop("models"):
            if stop():
                break
            results.append(ui.generate(model=model, stop=stop, **request))
        _publish(folder, status="stopped" if stop() else "completed", results=results)
    except (
        GCreativeError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        OSError,
        RuntimeError,
        AttributeError,
    ) as e:
        error = str(e) if isinstance(e, GCreativeError) else "Studio worker failed. No automatic retry."
        _publish(folder, status="stopped" if stop() else "failed", error=error)


def _start(profile, kind, models, prompts, settings, files):
    try:
        options = json.loads(settings)
    except ValueError:
        raise GCreativeError("Expected a JSON settings object.") from None
    if not isinstance(options, dict):
        raise GCreativeError("Expected a JSON settings object.")
    if not 1 <= len(prompts) * len(models) <= 10 or (kind != "chat" and len(prompts) * len(models) != 1):
        raise GCreativeError("Use up to ten chat turns or one media prompt.")
    request = {
        "profile": profile,
        "kind": kind,
        "models": [resource(m, "models").split("/")[1] for m in models],
        "prompts": [nonempty(t) for t in prompts],
        "settings": options,
        "files": [str(attachment(f)) for f in files or []],
    }
    job = secrets.token_hex(16)
    folder = _directory(job)
    folder.mkdir(mode=0o700, parents=True)
    _publish(folder, status="queued")
    try:
        with tempfile.TemporaryFile() as pipe:
            pipe.write(json.dumps(request).encode())
            pipe.seek(0)
            subprocess.Popen(
                [sys.executable, "-P", "-m", "gcreative.services.studio.generation", job],
                cwd=paths.home(),
                stdin=pipe,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
    except OSError:
        _publish(folder, status="failed", error="Cannot start the Studio worker.")
        raise GCreativeError("Cannot start the Studio worker.") from None
    return {"job_id": job, "status": "queued"}


def _wait(poll, timeout, interval):
    end = time.monotonic() + max(0, timeout)
    while True:
        state = poll()
        if state["status"] not in ("queued", "running", "pending"):
            return state
        left = end - time.monotonic()
        if left <= 0:
            return {**state, "timed_out": True}
        time.sleep(min(interval, left))


class Generation:
    def model_access(self) -> list:
        """Check model picker prices and paid badges in Chrome. No arguments, submissions or credits."""
        catalog = {row["model"].removeprefix("models/") for row in self.model_list()}
        with ui.browser(self.profile, ui.ROUTES["chat"]) as (page, _):
            page.locator("button.model-selector-card").first.click()
            panel = page.locator(".cdk-overlay-pane").last
            panel.get_by_text("All", exact=True).first.click()
            cards = panel.locator("button.content-button")
            panel.get_by_text(ui.DEFAULT, exact=True).first.wait_for()
            labels = cards.all_inner_texts()
        result = []
        for label in labels:
            model = next((line.strip() for line in label.splitlines() if line.strip() in catalog), None)
            if model:
                result.append(
                    {
                        "model": "models/" + model,
                        "price_or_paid_marker": bool(ui.PRICE.search(label)),
                        "explicitly_free": bool(re.search(r"\bfree\b", label, re.IGNORECASE)),
                    }
                )
        if not result:
            raise GCreativeError("The model picker contained no recognizable catalog IDs.")
        return result

    def code_render(
        self, prompt: str, model: str = ui.DEFAULT, language: str = "Python", settings: str = "{}"
    ) -> dict:
        """Save Studio's Get code sample in the selected language without running it. No credits."""
        nonempty(prompt)
        formats = {
            "Python": ".py",
            "TypeScript": ".ts",
            "REST": ".sh",
            "Java": ".java",
            "Go": ".go",
            ".NET": ".cs",
        }
        if language not in formats:
            raise GCreativeError("Choose Python, TypeScript, REST, Java, Go or .NET.")
        try:
            options = json.loads(settings)
        except ValueError:
            raise GCreativeError("Expected JSON run settings.") from None
        with ui.browser(self.profile, ui.ROUTES["chat"]) as (page, _):
            ui.select(page, resource(model, "models").split("/")[1])
            ui.configure(page, options)
            page.locator("textarea.cdk-textarea-autosize:visible").first.fill(prompt)
            page.locator("button").filter(has_text="Get code").first.press("Enter")
            panel = page.locator(".cdk-overlay-pane").filter(has=page.locator("ms-code-block")).first
            select = panel.locator("mat-select").first
            code = panel.locator("pre code").first
            code.wait_for()
            if select.inner_text().strip() != language:
                previous = code.text_content()
                select.click()
                page.get_by_role("option", name=language, exact=True).click()
                select.get_by_text(language, exact=True).wait_for()
                for _ in range(50):
                    page.wait_for_timeout(100)
                    if code.text_content() not in ("", None, previous):
                        break
                else:
                    raise GCreativeError("The code panel did not update to the requested language.")
            source = code.text_content()
            if not source or ui.clean(source) != source or re.search(r"(?i)authorization:|cookie:", source):
                raise GCreativeError("Studio code is empty or contains possible credentials.")
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=paths.downloads_dir(),
            prefix="studio-",
            suffix=formats[language],
            delete=False,
        ) as out:
            out.write(source)
        return {"path": out.name, "language": language}

    def playground_options(self) -> dict:
        """List run setting names and modes. No arguments or credits. Use model list for catalog IDs."""
        return {
            "routes": ui.ROUTES,
            "switches": ui.TOGGLES,
            "numbers": ui.NUMBERS,
            "selectors": ui.SELECTS,
            "text": ["system", "stop", "voice", "speaker2", "voice2"],
            "default": ui.DEFAULT,
        }

    def playground_start(
        self,
        prompt: str,
        model: str = ui.DEFAULT,
        mode: str = "chat",
        settings: str = "{}",
        followups: list[str] | None = None,
        attachments: list[str] | None = None,
    ) -> dict:
        """Start chat, image, video, speech, transcribe or music with a prompt, model ID and JSON settings.
        Uses free quota only, no credits. Priced models are refused. Poll playground status by job ID."""
        if mode not in ui.ROUTES:
            raise GCreativeError("Use a mode from playground options.")
        if mode == "transcribe" and not attachments:
            raise GCreativeError("Attach an audio file to transcribe.")
        if mode != "chat" and model == ui.DEFAULT:
            raise GCreativeError("Select an appropriate media model explicitly.")
        return _start(self.profile, mode, [model], [prompt, *(followups or [])], settings, attachments)

    def playground_compare(self, prompt: str, models: list[str], settings: str = "{}") -> dict:
        """Run the same prompt in separate chats on two model IDs. Uses free quota twice. No paid credits."""
        if len(set(models)) != 2 or len(models) != 2:
            raise GCreativeError("Choose two distinct model IDs.")
        return _start(self.profile, "chat", models, [prompt], settings, [])

    def playground_status(self, job_id: str) -> dict:
        """Read a local playground job by ID, including completed text and download paths. No credits."""
        path = _directory(job_id) / "state"
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            raise GCreativeError("Unknown or unreadable Studio job.") from None
        if state["status"] in ("running", "queued") and time.time() - path.stat().st_mtime > 2400:
            state = {"status": "unknown", "error": "Worker stopped reporting. Check Studio before retrying."}
        return {"job_id": job_id, **state}

    def playground_wait(self, job_id: str, timeout: int = 90) -> dict:
        """Wait for a playground job ID with timeout in seconds. No additional credits. Timeout does not cancel."""
        return _wait(lambda: self.playground_status(job_id), timeout, 0.3)

    def playground_stop(self, job_id: str) -> dict:
        """Request stop for a local playground job by ID. No additional credits. Submitted turns may count."""
        state = self.playground_status(job_id)
        if state["status"] in ("queued", "running"):
            (_directory(job_id) / "stop").touch(mode=0o600)
            state["stop_requested"] = True
        return state

    def video_status(self, operation: str) -> dict:
        """Read a video operation name returned by Studio. No credits. Completed output references Drive files."""
        if not re.fullmatch(r"(?:models/[\w.-]+/)?operations/[\w.-]+", operation):
            raise GCreativeError("Use the complete video operation name.")
        response = self._call("GetGenerateVideoOperation", [operation])
        files = [field(field(r, 0), 0) for r in field(response, 1, []) if field(field(r, 0), 0)]
        status = "pending" if not field(response, 0) else "completed" if files else "failed"
        return {"operation": operation, "status": status, "drive_ids": files}

    def video_wait(self, operation: str, timeout: int = 120) -> dict:
        """Wait up to timeout seconds for an existing Studio video operation. No additional credits."""
        return _wait(lambda: self.video_status(operation), timeout, 3)


if __name__ == "__main__":
    _execute(_directory(sys.argv[1]), json.load(sys.stdin))
