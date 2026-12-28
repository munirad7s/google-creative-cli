"""Google's building agent through the official Gemini API: no browser and no click.

AI Studio's Build tab only accepts a start from a person. The agent behind that kind of work (Antigravity, on the
same Gemini models) is also a documented API. One call gives it a Linux computer at Google; it plans, writes, installs
and tests there on its own, and this module fetches the files afterwards and can save them in an AI Studio app.

It needs a Gemini API key. Runs on a free-tier project are not charged, on other projects Google bills the tokens. So
the project behind the key is looked up before every run, and one that could cost money is refused unless the caller
allows costs. Docs: https://ai.google.dev/gemini-api/docs/antigravity-agent
"""

import hashlib
import json
import os
import re
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

from gcreative import paths
from gcreative.errors import GCreativeError, RpcError

from .library import nonempty
from .protocol import field, hosted

API = "https://generativelanguage.googleapis.com"
AGENT_ID = "antigravity-preview-09-2026"
AGENT_MODELS = {
    "gemini-4-neon": "the model of the Build tab",
    "gemini-4-hydrogen": "faster and cheaper",
    "gemini-4-carbon": "the most capable, also the most expensive",
}
FREE_TIER = 20  # what Studio reports as quota tier of a project without billing
ROOT = "workspace/app"
SKIP = {"node_modules", "dist", ".git", ".vite", ".cache", ".npm", "package-lock.json"}
FILE_LIMIT, TOTAL_LIMIT = 1_000_000, 1_900_000  # inline sources: 1 MB per file, 2 MB in all
STATES = {
    "in_progress": "running",
    "completed": "completed",
    "failed": "failed",
    "cancelled": "canceled",
    "incomplete": "budget_reached",
    "requires_continuation": "budget_reached",
    "requires_action": "needs_input",
}
IN_APP = (
    f"The folder /{ROOT} holds a Google AI Studio app (React and Vite unless package.json says otherwise). Work only "
    "in this folder and leave the result there. Keep vite.config.ts and the scripts in package.json usable for AI "
    "Studio. Before you finish, install the packages with npm and run the scripts lint and build if they exist."
)
NEW = f"Put the finished project into the folder /{ROOT}."
# A key that calls an API its project has not switched on gets an error naming the project. That is the only
# documented place where Google says which project a key belongs to.
_ASK_PROJECT = (
    "https://kgsearch.googleapis.com/v1/entities:search?query=a&limit=1",
    "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=a",
    "https://civicinfo.googleapis.com/civicinfo/v2/elections",
)


def api_key() -> str:
    """The Gemini key: from the file named in GCREATIVE_GEMINI_KEY_FILE, else from GEMINI_API_KEY. Never shown."""
    named = os.environ.get("GCREATIVE_GEMINI_KEY_FILE")
    if named:
        try:
            text = Path(named).expanduser().read_text()
        except OSError:
            raise GCreativeError("The file in GCREATIVE_GEMINI_KEY_FILE cannot be read.") from None
        line = re.search(r"""(?m)^\s*(?:export\s+)?GEMINI_API_KEY\s*=\s*["']?([^"'\s#]+)""", text)
        key = line.group(1) if line else text.strip()
    else:
        key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not re.fullmatch(r"[\w.-]{20,}", key):
        raise GCreativeError(
            "This needs a Gemini API key. Create one in a free project at https://aistudio.google.com/api-keys and "
            "set GEMINI_API_KEY, or name a file that holds it in GCREATIVE_GEMINI_KEY_FILE."
        )
    return key


class AgentApi:
    """The few calls of the Interactions and Environments API that a run needs."""

    def __init__(self, key: str, transport: httpx.BaseTransport | None = None):
        self._key = key
        self._http = httpx.Client(timeout=120, transport=transport, headers={"Api-Revision": "2026-05-20"})

    def _send(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            response = self._http.request(method, url, headers={"x-goog-api-key": self._key}, **kwargs)
        except httpx.HTTPError as exc:
            raise GCreativeError(f"The Gemini API could not be reached ({type(exc).__name__}).") from None
        if response.status_code >= 400:
            raise GCreativeError(f"Gemini API {response.status_code}: {self._reason(response)}")
        return response

    def _reason(self, response) -> str:
        try:
            error = response.json()["error"]
            text = str(error.get("message") or error.get("code"))
        except (ValueError, KeyError, TypeError, AttributeError):
            text = "no readable reason"
        return text.replace(self._key, "***")[:400]

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        response = self._send(method, f"{API}/v1beta/{path}", **({"json": body} if body is not None else {}))
        try:
            return response.json() if response.content else {}
        except ValueError:
            raise GCreativeError("The Gemini API sent an unreadable answer.") from None

    def media(self, path: str) -> bytes:
        """One file. Google may redirect to its storage; the key does not travel there."""
        response = self._send("GET", f"{API}/v1beta/{path}", params={"alt": "media"})
        for _ in range(3):
            if not response.is_redirect:
                return response.content
            target = str(response.next_request.url) if response.next_request else ""
            parts = urlsplit(target)
            if parts.scheme != "https" or not (parts.hostname or "").endswith(
                (".googleapis.com", ".googleusercontent.com")
            ):
                break
            try:
                response = self._http.get(target)
            except httpx.HTTPError:
                break
            if response.status_code >= 400:
                break
        raise GCreativeError("A file of the agent could not be downloaded.")

    def project(self) -> str | None:
        """The number of the project this key belongs to, if Google tells."""
        for url in _ASK_PROJECT:
            try:
                response = self._http.get(url, headers={"x-goog-api-key": self._key})
            except httpx.HTTPError:
                continue
            found = re.search(r'"consumer"\s*:\s*"projects/(\d+)"', response.text)
            if response.status_code >= 400 and found:
                return found.group(1)
        return None


def _readable(data: bytes) -> str | None:
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text


def _answer(run: dict) -> str:
    texts = []
    for step in reversed(run.get("steps") or []):
        if step.get("type") != "model_output":
            break
        texts[:0] = [c.get("text", "") for c in step.get("content") or [] if c.get("type") == "text"]
    return "\n".join(t for t in texts if t).strip()


def _doing(run: dict) -> str:
    """The latest visible step in one line, e.g. the command it runs or the file it writes."""
    for step in reversed(run.get("steps") or []):
        given = step.get("arguments") or {}
        if step.get("type") == "code_execution_call":
            return " ".join(str(given.get("code", "")).split())[:160]
        if step.get("type") == "function_call":
            detail = next((str(v) for k, v in given.items() if "path" in k.lower() or "file" in k.lower()), "")
            return f"{step.get('name', 'tool')} {detail}".strip()[:160]
        if step.get("type") in ("google_search_call", "url_context_call"):
            return "reading the web"
    return ""


class Agents:
    """Mixed into StudioClient. Needs app_get, project_tier, file access and _save_files from there."""

    _agent_transport = None

    def _agent_api(self) -> AgentApi:
        return AgentApi(api_key(), self._agent_transport)

    def _run_file(self, run_id: str) -> Path:
        if not re.fullmatch(r"[\w-]{8,240}", run_id):
            raise GCreativeError("Expected a run ID as returned by agent run.")
        folder = paths.home() / "studio-agents"
        folder.mkdir(exist_ok=True, mode=0o700)
        return folder / f"{hashlib.sha256(run_id.encode()).hexdigest()[:32]}.json"

    def _run(self, run_id: str) -> dict:
        try:
            return json.loads(self._run_file(run_id).read_text())
        except (OSError, ValueError):
            raise GCreativeError("This run was not started from this computer.") from None

    def _keep_run(self, run: dict) -> None:
        file = self._run_file(run["run_id"])
        with tempfile.NamedTemporaryFile("w", dir=file.parent, delete=False) as handle:
            json.dump(run, handle)
        os.replace(handle.name, file)

    def _no_surprise_bill(self, api: AgentApi, allow_cost: bool) -> str:
        """Which kind of project pays. Stops before a run that could cost money without permission."""
        if allow_cost:
            return "costs allowed"
        number = api.project()
        if number is None:
            raise GCreativeError(
                "It cannot be checked whether this key is free, so nothing was started. Use a key of a project "
                "without billing, or set allow_cost if Google may charge for the tokens (a big run can cost several "
                "dollars)."
            )
        try:
            tier = self.project_tier(f"projects/{number}")["tier"]
        except RpcError:
            raise GCreativeError(
                f"The key belongs to project {number}, which the signed-in account cannot see, so it cannot be "
                "checked whether it is free. Nothing was started."
            ) from None
        if tier != FREE_TIER:
            raise GCreativeError(
                f"The key belongs to project {number}, which is billed, so nothing was started. Use a key of a "
                "project without billing, or set allow_cost (a big run can cost several dollars)."
            )
        return "free"

    def _start(self, api, body, model, budget):
        if model not in AGENT_MODELS:
            raise GCreativeError("Choose one of: " + ", ".join(AGENT_MODELS))
        if budget < 10_000:
            raise GCreativeError("Give the agent a budget of at least 10000 tokens.")
        config = {"type": "antigravity", "model": model, "max_total_tokens": budget}
        made = api.call(
            "POST", "interactions", {"agent": AGENT_ID, "agent_config": config, "background": True, **body}
        )
        if not made.get("id"):
            raise GCreativeError("The Gemini API returned no run ID.")
        return made

    def agent_run(
        self,
        prompt: str,
        app_id: str = "",
        model: str = "gemini-4-neon",
        budget: int = 5_000_000,
        allow_cost: bool = False,
    ) -> dict:
        """Let Google's building agent work on a task by itself through the official Gemini API: no browser, no
        click. With an app ID it gets the files of that app. Needs GEMINI_API_KEY. Free on a project without
        billing; any other is refused unless allow_cost is set, then Google charges the tokens. Budget is the
        token limit. Google may use free-tier content to improve its products. Follow with agent status, then
        agent save or agent download."""
        nonempty(prompt)
        api = self._agent_api()
        price = self._no_surprise_bill(api, allow_cost)
        sources, manifest, left_out = [], {}, []
        if app_id:
            app = self.app_get(hosted(app_id))
            if app["app_id"] != app_id or not app["owner"] or not app["can_edit"]:
                raise GCreativeError("You must own this hosted app.")
            manifest = dict(field(self._snapshot(app_id), 4, []))
            own = {path: digest for path, digest in manifest.items() if not path.startswith(".aistudio/")}
            total = 0
            for path, data in sorted(self._fetch(app_id, own, None).items(), key=lambda f: len(f[1])):
                text = _readable(data)
                if text is None or len(data) > FILE_LIMIT or total + len(data) > TOTAL_LIMIT:
                    left_out.append(path)
                    continue
                total += len(data)
                sources.append({"type": "inline", "target": f"/{ROOT}/{path}", "content": text})
        task = IN_APP if app_id else NEW
        if left_out:
            task += " These files exist in the app but are not in the folder, leave them alone: " + ", ".join(
                sorted(left_out)
            )
        environment = {"type": "remote", "sources": sources} if sources else "remote"
        made = self._start(api, {"input": f"{task}\n\n{prompt}", "environment": environment}, model, budget)
        run = {
            "run_id": made["id"],
            "environment_id": made.get("environment_id") or "",
            "app_id": app_id,
            "model": model,
            "app_files": manifest,
            "given": [source["target"].removeprefix(f"/{ROOT}/") for source in sources],
        }
        self._keep_run(run)
        return {
            "run_id": run["run_id"],
            "status": STATES.get(made.get("status"), "running"),
            "price": price,
            "app_id": app_id,
            "not_given": sorted(left_out),
        }

    def agent_send(
        self, run_id: str, prompt: str, budget: int = 5_000_000, allow_cost: bool = False
    ) -> dict:
        """Give the agent a follow-up on the same files after it has finished. Returns a new run ID; no click.
        Same rules for the key and for costs as agent run."""
        nonempty(prompt)
        self._agent_done(run_id)
        before = self._run(run_id)
        api = self._agent_api()
        price = self._no_surprise_bill(api, allow_cost)
        body = {
            "input": prompt,
            "previous_interaction_id": run_id,
            "environment": before["environment_id"],
        }
        made = self._start(api, body, before["model"], budget)
        self._keep_run({**before, "run_id": made["id"]})
        return {"run_id": made["id"], "status": "running", "price": price, "app_id": before["app_id"]}

    def agent_status(self, run_id: str) -> dict:
        """Read what an agent run is doing, its answer when it has finished, and the tokens used. No credits."""
        run = self._run(run_id)
        now = self._agent_api().call("GET", f"interactions/{quote(run_id, safe='')}")
        if now.get("environment_id") and now["environment_id"] != run["environment_id"]:
            run["environment_id"] = now["environment_id"]
            self._keep_run(run)
        status = STATES.get(now.get("status"), "unknown")
        result = {
            "run_id": run_id,
            "status": status,
            "app_id": run["app_id"],
            "steps": len(now.get("steps") or []),
            "tokens": (now.get("usage") or {}).get("total_tokens"),
        }
        if status == "running":
            result["doing"] = _doing(now)
        else:
            result["answer"] = _answer(now)
        if now.get("errors"):
            result["errors"] = [str(e.get("message") or e.get("code") or e)[:300] for e in now["errors"]]
        return result

    def agent_wait(self, run_id: str, timeout: int = 600, interval: int = 10) -> dict:
        """Wait up to timeout seconds until an agent run has finished. No credits."""
        if interval < 1 or timeout < 0:
            raise GCreativeError("Use a positive interval and nonnegative timeout.")
        deadline = time.monotonic() + timeout
        while True:
            state = self.agent_status(run_id)
            left = deadline - time.monotonic()
            if state["status"] not in ("running", "unknown"):
                return state
            if left <= 0:
                return {**state, "timed_out": True}
            time.sleep(min(left, interval))

    def agent_stop(self, run_id: str) -> dict:
        """Stop an agent run. Its files stay for seven days. Tokens already used may count."""
        self._run(run_id)
        self._agent_api().call("POST", f"interactions/{quote(run_id, safe='')}/cancel", {})
        return {"run_id": run_id, "status": "cancel_requested"}

    def _agent_paths(self, api: AgentApi, run: dict) -> dict[str, int]:
        if not run["environment_id"]:
            raise GCreativeError("The agent has no files yet. Check agent status.")
        base = f"environments/{quote(run['environment_id'], safe='')}/files/"
        found, folders = {}, [ROOT]
        while folders:
            for entry in api.call("GET", base + quote(folders.pop())).get("files") or []:
                path = str(entry.get("path", "")).strip("/")
                name = path.rsplit("/", 1)[-1]
                if name in SKIP or not path.startswith(ROOT + "/") or ".." in path.split("/"):
                    continue
                if entry.get("type") == "DIRECTORY":
                    folders.append(path)
                else:
                    found[path.removeprefix(ROOT + "/")] = int(entry.get("size_bytes") or 0)
                if len(found) > 2000 or sum(found.values()) > 60_000_000:
                    raise GCreativeError("The agent left more than 2000 files or 60 MB. Ask it to tidy up.")
        return found

    def _agent_done(self, run_id: str) -> None:
        """Google forgets free runs after a day but keeps their files for a week, so a lost run counts as done."""
        try:
            state = self.agent_status(run_id)["status"]
        except GCreativeError as exc:
            if not str(exc).startswith("Gemini API 404") or not self._run(run_id)["environment_id"]:
                raise
            state = "completed"
        if state == "running":
            raise GCreativeError("The agent is still working. Wait for it with agent wait.")

    def _agent_files(self, run_id: str) -> tuple[dict, dict[str, bytes]]:
        self._agent_done(run_id)
        run, api = self._run(run_id), self._agent_api()
        base = f"environments/{quote(run['environment_id'], safe='')}/files/{ROOT}/"
        files = {path: api.media(base + quote(path)) for path in sorted(self._agent_paths(api, run))}
        if not files:
            raise GCreativeError(f"The agent left no files in /{ROOT}.")
        return run, files

    def agent_files(self, run_id: str) -> list:
        """List the files an agent run has produced, without installed packages. No credits."""
        found = self._agent_paths(self._agent_api(), self._run(run_id))
        return [{"path": path, "bytes": size} for path, size in sorted(found.items())]

    def agent_download(self, run_id: str) -> dict:
        """Download the files of a finished agent run as a local ZIP. No credits."""
        _, files = self._agent_files(run_id)
        with tempfile.NamedTemporaryFile(
            dir=paths.downloads_dir(), prefix="studio-agent-", suffix=".zip", delete=False
        ) as out, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            for path, data in files.items():
                archive.writestr(path, data)
        return {"run_id": run_id, "path": str(Path(out.name).resolve()), "files": len(files)}

    def agent_save(self, run_id: str, app_id: str = "") -> dict:
        """Save the files of a finished agent run in your app as one new version: the app the run started from,
        or another one of yours. No click, no credits. Refused if that app was changed in the meantime."""
        run, files = self._agent_files(run_id)
        target = hosted(app_id or run["app_id"])
        same = target == run["app_id"]
        return self._save_files(
            target,
            files,
            remove=[p for p in run["given"] if p not in files] if same else [],
            expected=run["app_files"] if same else None,
        )

    def app_build(
        self,
        app_id: str,
        prompt: str,
        model: str = "gemini-4-neon",
        budget: int = 5_000_000,
        allow_cost: bool = False,
        timeout: int = 1800,
    ) -> dict:
        """Work on your app without any click: Google's building agent gets its files through the official Gemini
        API, does the task, and the result is saved as a new version. Waits up to timeout seconds. Needs
        GEMINI_API_KEY; same rules for costs as agent run. In steps: agent run, agent wait, agent save."""
        started = self.agent_run(prompt, hosted(app_id), model, budget, allow_cost)
        state = self.agent_wait(started["run_id"], timeout)
        if state["status"] != "completed":
            return {**state, "saved": False, "price": started["price"]}
        saved = self.agent_save(started["run_id"])
        return {**state, **saved, "saved": True, "price": started["price"]}
