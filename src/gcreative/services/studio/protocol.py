import base64
import hashlib
import os
import re
from urllib.parse import urlsplit

import httpx

from gcreative.errors import GCreativeError, RpcError
from gcreative.services import SERVICES
from gcreative.transport.rpcjson import ApiaryRpc

HOME = SERVICES["studio"].home_url
ORIGIN = HOME.removesuffix("/apps")
HOST = "alkalimakersuite-pa.clients6.google.com"
MAKER = "google.internal.alkali.applications.makersuite.v1.MakerSuiteService"
AGENT = MAKER.removesuffix("MakerSuiteService") + "applets.AppletGenerationService"
APPLET_HOST = "alkalimakersuiteapplets.pa.clients6.google.com"
CONTROL = "google.alkali.boq.makersuite.makersuiteappletcontrol.proto.MakersuiteAppletControlService"
GUARDED = frozenset(
    [
        "GenerateContent",
        "GenerateImage",
        "GenerateVideo",
        "GenerateTitle",
        "CreateInteraction",
        "CreateInteractionStream",
        "GetInteraction",
        "GetInteractionStream",
        "GeminiSpeechToText",
        "CreateVoice",
        "DeleteVoice",
        "ImprovePrompt",
        "ListSessionTurns",
        "ListCloudApiKeys",
        "GenerateCloudApiKey",
        "DeleteCloudApiKey",
        "UpdateCloudApiKey",
        "CreateCloudProject",
        "VerifyCloudProject",
        "StartInteractiveVideoWebRtcSession",
        "CreateApplet",
        "ForkApplet",
        "CodeAssistantOffline",
        "StreamRunAgentTask",
        "ProvisionAndInitializeApplet",
        "ReconcileDevEnvironment",
        "ImportGitHubRepository",
    ]
)


def field(row, index, default=None):
    if isinstance(row, list) and index < len(row) and row[index] is not None:
        return row[index]
    return default


def app_url(app_id):
    if not re.fullmatch(r"(?:(?:drive|bundled)/)?[\w-]+", app_id):
        raise GCreativeError("Use an app ID, drive/ID or bundled/slug.")
    return f"{HOME}/{app_id}"


def hosted(app_id):
    app_url(app_id)
    if "/" in app_id:
        raise GCreativeError("This operation needs a hosted app ID. Copy the app first.")
    return app_id


def discover(html):
    match = re.search(r'"WIu0Nc"\s*:\s*"(AIza[\w-]{35})"', html)
    if match:
        return match[1]
    keys = re.findall(r"AIza[\w-]{35}", html)
    fallback = os.getenv("GCREATIVE_STUDIO_CLIENT_KEY")
    if fallback and re.fullmatch(r"AIza[\w-]{35}", fallback):
        return fallback
    if len(keys) == 2:
        return keys[-1]
    raise GCreativeError("Could not identify the Studio client key on the Build page.")


class Transport:
    def __init__(self, session):
        self.session = session
        self.clients = {}
        session.on_refresh(self.clients.clear)

    def call(self, method, args=None, *, service=MAKER, timeout=None):
        if method in GUARDED:
            raise GCreativeError("This Studio operation requires the browser.")
        try:
            if service not in self.clients:
                page = self.session.request("GET", HOME)
                if page.status_code != 200:
                    raise GCreativeError(f"Studio page returned HTTP {page.status_code}.")
                key = discover(page.text)
                self.clients.update(
                    {
                        s: ApiaryRpc(self.session, host, s, key, ORIGIN)
                        for s, host in ((MAKER, HOST), (CONTROL, HOST), (AGENT, APPLET_HOST))
                    }
                )
            return self.clients[service].call(method, args, timeout=timeout) or []
        except RpcError as exc:
            raise RpcError(f"Studio {method} failed (HTTP {exc.status}).", exc.status) from None
        except (httpx.HTTPError, ValueError):
            raise GCreativeError(f"Studio {method} failed. Check connectivity and login.") from None

    def upload(self, data):
        digest = hashlib.sha256(data)
        headers = {
            "Origin": ORIGIN,
            "Referer": HOME,
            "X-Goog-Hash": "sha256=" + base64.b64encode(digest.digest()).decode(),
        }
        try:
            start = self.session.request(
                "POST",
                ORIGIN + "/_/upload",
                headers={
                    **headers,
                    "X-Goog-Upload-Header-Content-Type": "application/octet-stream",
                    "X-Goog-Upload-Header-Content-Length": str(len(data)),
                    "X-Goog-Upload-Protocol": "resumable",
                    "X-Goog-Upload-Command": "start",
                },
                follow_redirects=False,
            )
            target = start.headers.get("x-goog-upload-url", "")
            if start.status_code != 200 or not target.startswith(ORIGIN + "/"):
                raise GCreativeError("Studio did not issue a same-origin upload URL.")
            finish = self.session.request(
                "POST",
                target,
                headers={
                    **headers,
                    "Content-Type": "application/octet-stream",
                    "X-Goog-Upload-Command": "upload, finalize",
                    "X-Goog-Upload-Offset": "0",
                },
                content=data,
                follow_redirects=False,
            )
        except httpx.HTTPError:
            raise GCreativeError("Studio upload failed.") from None
        if finish.status_code != 200 or finish.text.strip().split("/")[-1] != digest.hexdigest():
            raise GCreativeError("Studio did not acknowledge the uploaded file hash.")
        return digest.hexdigest()


def safe_url(value):
    if value:
        parts = urlsplit(value)
        if parts.scheme == "https" and parts.hostname and not parts.username:
            return parts._replace(query="", fragment="").geturl()


def metadata(row):
    info, caps = field(row, 3), field(row, 5)
    return {
        "app_id": row[0],
        "url": app_url(row[0]),
        "name": field(info, 0),
        "description": field(info, 1),
        "prompt": field(info, 2),
        "framework": field(info, 4),
        "capabilities": field(info, 8, []),
        "created": field(row, 2),
        "modified": field(row, 1),
        "state": field(row, 4),
        "owner": field(caps, 0) == 1,
        "can_edit": bool(field(caps, 1)),
        "deployment_url": safe_url(field(field(row, 10), 0)),
        "integrations": [field(x, 0) for x in field(field(row, 10), 6, []) if isinstance(field(x, 0), str)],
    }


def recent(row):
    src = row[2]
    for index, prefix in ((8, ""), (1, "bundled/"), (2, "drive/")):
        if ident := field(field(src, index), 0):
            app_id = prefix + ident
            return {
                "app_id": app_id,
                "url": app_url(app_id),
                "name": field(row, 3),
                "description": field(row, 4),
                "accessed": field(row, 0),
                "pinned": bool(field(row, 5)),
            }


def turn(row):
    content = field(field(row, 0), 0)
    kind = next(
        (
            name
            for i, name in (
                (0, "message"),
                (2, "tool"),
                (4, "restore"),
                (5, "error"),
                (8, "snapshot"),
                (9, "action"),
                (17, "design"),
                (18, "arena"),
                (21, "lifecycle"),
            )
            if field(row, i) is not None
        ),
        "event",
    )
    return {
        "kind": kind,
        "generation_id": field(row, 16),
        "timestamp": field(row, 6),
        "finished": field(row, 7),
        "author": field(content, 1),
        "model": field(row, 13),
        "message_id": field(row, 14),
        "text": "".join(
            field(p, 1, "")
            for p in field(content, 0, [])
            if not field(p, 12) and isinstance(field(p, 1), str)
        ),
        "state": field(row, 12),
        "lifecycle": field(field(row, 21), 0),
    }


LIFECYCLE = {1: "running", 2: "completed", 3: "canceled", 4: "failed"}
_WORK = {"message", "tool", "action", "error", "event"}


def when(event, key="timestamp"):
    """The time of a chat event as a pair that can be compared."""
    stamp = event.get(key) or [0, 0]
    return int(stamp[0] or 0), int(field(stamp, 1, 0))


def quiet_seconds(events, now):
    """How long nothing has happened in these events. None without any time stamp."""
    latest = max((when(e, key)[0] for e in events for key in ("timestamp", "finished")), default=0)
    return max(0, round(now - latest)) if latest else None


def progress(events, now):
    """State of the newest message in a chat.

    AI Studio keeps one generation ID per chat, so the saved result of an earlier message says nothing about
    the current one: anything that happens after a snapshot means the builder is working again. A failed step
    is part of normal work; it only counts as the end when nothing follows it for a minute.
    """
    status = "unknown"
    for event in events:
        if event["lifecycle"]:
            status = LIFECYCLE.get(event["lifecycle"], "unknown")
        elif event["kind"] == "snapshot" and event["state"] == 1:
            status = "completed"
        elif event["kind"] in _WORK:
            status = "running"
    if events and events[-1]["kind"] == "error":
        age = quiet_seconds(events[-1:], now)
        status = "failed" if age is None or age > 60 else "running"
    return status


def guard(confirm, target):
    if not target or confirm != target:
        raise GCreativeError("Confirm this operation by repeating the target ID in confirm.")
