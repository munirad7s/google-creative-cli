import base64
import binascii
import hashlib
import re
import secrets
import tempfile
import time
import zipfile
from pathlib import Path

import httpx

from gcreative import paths
from gcreative.errors import AuthExpired, GCreativeError, ProfileBusy, RpcError
from gcreative.session import GoogleSession

from . import handover, ui
from .agents import Agents
from .dashboard import Dashboard
from .drive import Drive
from .generation import Generation
from .library import Library, attachment, display_name, nonempty
from .protocol import (
    AGENT,
    CONTROL,
    LIFECYCLE,
    Transport,
    app_url,
    field,
    guard,
    hosted,
    metadata,
    progress,
    quiet_seconds,
    recent,
    safe_url,
    turn,
    when,
)
from .publishing import Publishing
from .workspace import Workspace


def _path(path):
    if (
        not path
        or "\\" in path
        or ":" in path
        or "\0" in path
        or any(p in ("", ".", "..") for p in path.split("/"))
    ):
        raise GCreativeError("Expected a safe project-relative file path.")
    return path


def _require_owner(app, app_id):
    if app["app_id"] != app_id or not app["owner"]:
        raise GCreativeError("You must own this hosted app.")


def _timestamp(version):
    if not re.fullmatch(r"\d{1,12}\.\d{9}", version):
        raise GCreativeError("Use the exact seconds.nanoseconds version returned by version list.")
    seconds, nanos = version.split(".")
    return [seconds, int(nanos)]


def _version(row):
    stamp = row[3]
    return {
        "version": f"{stamp[0]}.{field(stamp, 1, 0):09d}",
        "author": row[0],
        "title": field(row, 1),
        "prompt": field(row, 5),
        "files": len(field(row, 4, [])),
    }


def _decode(encoded):
    try:
        return base64.b64decode(encoded, altchars=b"-_", validate=True)
    except (binascii.Error, ValueError):
        raise GCreativeError("Invalid Studio file encoding.") from None


def _blobs(stream, requested):
    result = {}
    current = None
    data = bytearray()
    for part in field(stream, 0, []):
        if field(part, 0):
            current = part[0][0]
            data.clear()
        elif field(part, 1):
            data.extend(_decode(field(part[1], 0, "")))
        elif field(part, 2):
            if (
                current not in requested
                or part[2][0] != current
                or hashlib.sha256(data).hexdigest() != current
            ):
                raise GCreativeError("File stream failed SHA-256 verification.")
            result[current] = bytes(data)
            current = None
        else:
            raise GCreativeError("Studio returned an unreadable file stream.")
    if result.keys() != set(requested):
        raise GCreativeError("Studio returned an incomplete file stream.")
    return result


class StudioClient(Agents, Publishing, Library, Dashboard, Generation, Drive, Workspace):
    def __init__(self, session: GoogleSession):
        self.transport = Transport(session)
        self.profile = session.profile_name

    def _call(self, *args, **kwargs):
        return self.transport.call(*args, **kwargs)

    def app_list(self, source: str = "all", search: str = "") -> list:
        """List Build apps. Filter by source all, hosted or drive and optional search. Free, no credits."""
        if source not in ("all", "hosted", "drive"):
            raise GCreativeError("Use all, hosted or drive.")
        items = []
        cursor = None
        while True:
            req = [
                [1000] if source != "hosted" else None,
                [[], cursor] if cursor else [[]],
                {"all": 0, "drive": 1, "hosted": 2}[source],
            ]
            if source == "drive":
                req[1] = None
            page = self._call("ListApplets", req)
            for row in field(page, 0, []):
                if field(row, 1):
                    items.append(metadata(row[1]))
                elif field(row, 0):
                    drive = row[0]
                    info = field(drive[0], 0)
                    ident = "drive/" + drive[3]
                    items.append(
                        {
                            "app_id": ident,
                            "url": app_url(ident),
                            "name": field(info, 0),
                            "description": field(info, 1),
                            "framework": field(info, 4),
                            "owner": bool(field(field(drive[2], 0), 1)),
                        }
                    )
            if not field(page, 1) or cursor == page[1] or source == "drive":
                break
            cursor = page[1]
        return [x for x in items if search.casefold() in f"{x['name']} {x['description']}".casefold()]

    def app_library(self, shared_with_me: bool = False) -> list:
        """List My apps, or Shared with me with shared_with_me enabled. No credits."""
        by_id = {a["app_id"]: a for a in self.app_list()}
        merged = {}
        for item in self.app_recent():
            ident = item["app_id"]
            if not ident.startswith("bundled/"):
                merged[ident] = {**item, **by_id.get(ident, {})}
        for ident, app in by_id.items():
            merged.setdefault(ident, app)
        return [v for v in merged.values() if bool(v.get("owner")) != shared_with_me]

    def app_recent(self) -> list:
        """List recent hosted, Drive and gallery apps with IDs. No arguments or credits."""
        data = self._call("ListRecentApplets")
        return [item for row in field(field(data, 0), 0, []) if (item := recent(row))]

    def app_forget(self, app_id: str, confirm: str = "") -> dict:
        """Remove an unpinned app from Recents without deleting it. Repeat app_id in confirm. No credits."""
        guard(confirm, app_id)
        rows = field(field(self._call("ListRecentApplets"), 0), 0, [])
        for row in rows:
            item = recent(row)
            if item and item["app_id"] == app_id and not item["pinned"]:
                self._call("ForgetRecentApplet", [[None, None, row[2]], ""])
                return {"removed": app_id}
        raise GCreativeError("No matching unpinned entry.")

    def app_shared(self) -> list:
        """List apps with sharing enabled. No arguments or credits."""
        result = []
        req = [30]
        while True:
            page = self._call("ListSharedApplets", req)
            result.extend(metadata(x) for x in field(page, 0, []))
            if not field(page, 1) or field(req, 1) == page[1]:
                return result
            req = [30, page[1]]

    def gallery_categories(self) -> list:
        """List curated gallery categories with IDs, titles and available app counts. No arguments or credits."""
        return [
            {
                "id": meta[0],
                "name": meta[1],
                "count": len({r[0] for block in blocks for r in field(field(block, 1), 2, [])}),
            }
            for meta, blocks in field(field(self._call("GetAppletGalleryConfig"), 0), 0, [])
        ]

    def gallery_list(self, group: str = "", search: str = "") -> list:
        """Browse showcase, template or curated category IDs (e.g. all or featured) and search. No credits."""
        result = []
        if group and group not in ("showcase", "template"):
            catalog = field(field(self._call("GetAppletGalleryConfig"), 0), 0, [])
            groups = [
                (meta[0], [r for block in blocks for r in field(field(block, 1), 2, [])])
                for meta, blocks in catalog
            ]
        else:
            groups = field(self._call("ListBundledApplets"), 0, [])
        for category, entries in groups:
            if group and group != category:
                continue
            for row in entries:
                ident = "bundled/" + row[0]
                item = {
                    "app_id": ident,
                    "url": app_url(ident),
                    "group": category,
                    "name": row[1],
                    "description": field(row, 2),
                    "tags": field(row, 3, []),
                    "categories": field(row, 6, []),
                    "thumbnail": safe_url(field(row, 8) or field(row, 5)),
                    "video": safe_url(field(row, 7)),
                }
                if search.casefold() in str(item).casefold():
                    result.append(item)
        return result

    def model_list(self) -> list:
        """List Studio model IDs, token limits and methods. No arguments or credits."""
        return [
            {
                "model": r[0],
                "version": field(r, 2),
                "name": field(r, 3),
                "description": field(r, 4),
                "input_limit": field(r, 5),
                "output_limit": field(r, 6),
                "methods": field(r, 7, []),
            }
            for r in field(self._call("ListModels"), 0, [])
        ]

    def build_options(self) -> dict:
        """List Build feature chips, frameworks, modes and Workspace integrations. No arguments or credits."""
        features = field(self._call("ListCodeAssistantFeatures", [1]), 0, [])
        config = field(self._call("GetWorkspaceAppConfig"), 0)
        return {
            "features": [
                {"id": f[0], "label": f[1], "description": f[2], "prompt": field(f, 3), "slug": field(f, 8)}
                for f in features
            ],
            "integrations": [{"id": r[0], "name": r[1]} for r in field(config, 0, [])],
            "modes": ["default", "plan", "max"],
            "frameworks": ui.FRAMEWORKS,
            "models": ui.MODELS,
        }

    def build_surprise(self) -> list:
        """Read Surprise me ideas without starting a build. No arguments or credits."""
        return [
            r[0]
            for r in field(
                self._call("GetImFeelingLuckyOptions", [[[[[None, "Generate an app"]], "user"]]]), 0, []
            )
        ]

    def _bundle(self, app_id):
        app_url(app_id)
        return self._call("LoadBundledApplet", [app_id.split("/", 1)[1]])[0]

    def _drive(self, app_id):
        app_url(app_id)
        result = self._call("ResolveDriveResource", [app_id.split("/", 1)[1], None, ""])
        if field(result, 2):
            raise GCreativeError("Drive app migrated. Use hosted ID " + hosted(result[2][0]))
        if not field(result, 1):
            raise GCreativeError("Drive app unavailable.")
        return result[1]

    def app_get(self, app_id: str) -> dict:
        """Read details and project settings by hosted, drive/ID or bundled/slug ID. No credits."""
        app_url(app_id)
        if app_id.startswith("bundled/"):
            _, info = self._bundle(app_id)
            return {
                "app_id": app_id,
                "url": app_url(app_id),
                "name": info[0],
                "description": field(info, 1),
                "tags": field(info, 6, []),
                "framework": field(info, 13),
            }
        if app_id.startswith("drive/"):
            drive = self._drive(app_id)
            info = drive[0][0]
            return {
                "app_id": app_id,
                "url": app_url(app_id),
                "name": info[0],
                "description": field(info, 1),
                "prompt": field(info, 2),
                "framework": field(info, 4),
                "owner": bool(field(field(drive[2], 0), 1)),
            }
        result = self._call("GetApplet", [app_id])
        if not result or not field(result, 0):
            raise GCreativeError("App unavailable.")
        return {**metadata(result[0]), "trajectory_id": field(result, 1)}

    def app_settings(self, app_id: str, name: str = "", description: str | None = None) -> dict:
        """Read app settings or change your hosted app's name or description. No credits."""
        if not name and description is None:
            return self.app_get(app_id)
        row = self._call("GetApplet", [hosted(app_id)])[0]
        app = metadata(row)
        _require_owner(app, app_id)
        if not app["can_edit"]:
            raise GCreativeError("This app is read-only.")
        info = list(row[3])
        if name:
            info[0] = display_name(name)
        if description is not None:
            if len(info) < 2:
                info.append("")
            info[1] = description
        self._call("SaveApplet", [app_id, info])
        return self.app_get(app_id)

    def app_sharing(self, app_id: str) -> dict:
        """Read access roles and chat sharing by hosted app ID. Never changes permissions. No credits."""
        result = self._call("GetAppletAccess", [hosted(app_id)])
        return {
            "app_id": app_id,
            "access": field(result, 0, 0),
            "chat_shared": bool(field(result, 2)),
            "roles": [{"role": r[0], "email": field(r, 1)} for r in field(result, 1, [])],
        }

    def app_analytics(self, app_id: str) -> dict:
        """Fetch the seven-day visits metric for a hosted app ID. No credits."""
        result = self._call("BatchGetAppletAnalytics", [[hosted(app_id)], ["7d"], ["visits"]])
        return {"app_id": app_id, "visits_7d": dict(field(result, 0, [])).get(app_id)}

    def app_preview(self, app_id: str, fullscreen: bool = False) -> dict:
        """Return the signed-in Studio preview URL by app ID. Opening the app may use its APIs. No credits here."""
        return {
            "app_id": app_id,
            "url": app_url(app_id) + "?showPreview=true" + ("&fullscreenApplet=true" if fullscreen else ""),
        }

    def app_run(self, app_id: str) -> dict:
        """Open a hosted preview in Chrome and verify provisioning. App code can spend API quota. No Build credits."""
        return {**self.app_preview(hosted(app_id)), **ui.run_preview(self.profile, app_id)}

    def app_delete(self, app_id: str, confirm: str = "") -> dict:
        """Delete your hosted app. Repeat its full ID in confirm. There is no undo command. No credits."""
        guard(confirm, hosted(app_id))
        _require_owner(self.app_get(app_id), app_id)
        self._call("DeleteApplet", [app_id])
        return {"deleted": app_id}

    def _snapshot(self, app_id, version=""):
        hosted(app_id)
        req = [app_id, None, _timestamp(version)] if version else [app_id, True]
        result = self._call("GetCodeAssistantSnapshot", req)
        if not field(result, 0):
            raise GCreativeError("No saved snapshot available.")
        return result[0]

    def version_list(self, app_id: str, search: str = "") -> list:
        """List saved checkpoints by hosted app ID, optionally filtered by text. No credits."""
        req = [hosted(app_id), 50, search]
        versions = []
        while True:
            result = self._call("LoadCodeAssistantSnapshots", req)
            versions.extend(_version(x) for x in field(result, 0, []))
            if not field(result, 1) or field(req, 3) == result[1]:
                return versions
            req = [app_id, 50, search, result[1]]

    def _edit_trajectory(self, app_id):
        app = self.app_get(app_id)
        _require_owner(app, app_id)
        return app["trajectory_id"] or ""

    def version_restore(self, app_id: str, version: str, confirm: str = "") -> dict:
        """Restore a checkpoint from version list, overwriting current files. Repeat app_id in confirm. No credits."""
        guard(confirm, hosted(app_id))
        expected = self._snapshot(app_id, version)
        trajectory = self._edit_trajectory(app_id)
        response = self._call(
            "RestoreAppletToSnapshot", [app_id, expected[3], "user", trajectory], service=CONTROL
        )
        if field(response, 0) or dict(field(self._snapshot(app_id), 4, [])) != dict(field(expected, 4, [])):
            raise GCreativeError("Restore could not be verified. Check versions before retrying.")
        return {"app_id": app_id, "restored": version}

    def _manifest(self, app_id, version):
        if "/" in app_id:
            app_url(app_id)
            if version:
                raise GCreativeError("Only hosted apps have version history.")
            project = self._bundle(app_id) if app_id.startswith("bundled/") else self._drive(app_id)
            files = {_path(name): _decode(content) for name, content in project[0][1]}
            return {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}, files
        row = self._snapshot(app_id, version)
        return {_path(name): digest for name, digest in field(row, 4, [])}, {}

    def _fetch(self, app_id, manifest, cached):
        if cached:
            return cached
        hashes = list(dict.fromkeys(manifest.values()))
        blobs = {}
        for offset in range(0, len(hashes), 32):
            batch = hashes[offset : offset + 32]
            stream = self._call("StreamAppletBlobs", [app_id, batch], service=CONTROL)
            blobs.update(_blobs(stream, batch))
        return {name: blobs[digest] for name, digest in manifest.items()}

    def file_list(self, app_id: str, version: str = "") -> list:
        """List project paths and SHA-256 hashes by hosted, Drive or bundled app ID and optional version. No credits."""
        manifest, _ = self._manifest(app_id, version)
        return [{"path": name, "sha256": digest} for name, digest in sorted(manifest.items())]

    def file_read(self, app_id: str, path: str, version: str = "") -> dict:
        """Read a project-relative path by app ID and optional version. Binary files use base64. No credits."""
        _path(path)
        manifest, cached = self._manifest(app_id, version)
        if path not in manifest:
            raise GCreativeError("File not in project.")
        data = self._fetch(app_id, {path: manifest[path]}, cached)[path]
        try:
            content, encoding = data.decode("utf-8"), "utf-8"
        except UnicodeDecodeError:
            content, encoding = base64.b64encode(data).decode(), "base64"
        return {"path": path, "sha256": manifest[path], "encoding": encoding, "content": content}

    def file_search(
        self, app_id: str, query: str, version: str = "", case_sensitive: bool = False, limit: int = 100
    ) -> list:
        """Find a literal string in saved source by app ID. Returns paths and line numbers. No credits."""
        if not query or limit < 1:
            raise GCreativeError("Use a nonempty query and a positive limit.")
        manifest, cached = self._manifest(app_id, version)
        files = self._fetch(app_id, manifest, cached)
        needle = query if case_sensitive else query.casefold()
        matches = []
        for path, data in files.items():
            try:
                lines = data.decode("utf-8").splitlines()
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(lines, 1):
                if needle in (line if case_sensitive else line.casefold()):
                    matches.append({"path": path, "line": number})
                    if len(matches) == limit:
                        return matches
        return matches

    def file_move(self, app_id: str, path: str, destination: str, expected_hash: str) -> dict:
        """Move a file in your hosted app to a new relative path using its current hash. No credits."""
        _path(path)
        _path(destination)
        manifest, cached = self._manifest(hosted(app_id), "")
        if not expected_hash or manifest.get(path) != expected_hash or destination in manifest:
            raise GCreativeError("Source changed, missing, or destination already exists.")
        data = self._fetch(app_id, {path: expected_hash}, cached)[path]
        changes = [[destination, "", None, [str(len(data)), expected_hash]], [path, expected_hash, []]]
        saved = self._save_changes(app_id, changes, self._edit_trajectory(app_id))
        files = dict(field(saved, 4, []))
        if path in files or files.get(destination) != expected_hash:
            raise GCreativeError("Move could not be verified. Check current files before retrying.")
        return {"app_id": app_id, "path": destination, "version": _version(saved)["version"]}

    def artifact_download(self, app_id: str, android: bool = False) -> dict:
        """Download the existing compiled build by hosted app ID. Use android for a debug APK. No credits."""
        stream = self._call("DownloadBuildArtifacts", [hosted(app_id), android])
        data = b"".join(_decode(chunk[0]) for chunk in field(stream, 0, []) if field(chunk, 0))
        if not data.startswith(b"PK" if android else b"\x1f\x8b"):
            raise GCreativeError("No matching compiled artifact available.")
        with tempfile.NamedTemporaryFile(
            dir=paths.downloads_dir(), prefix="studio-", suffix=".apk" if android else ".tar.gz", delete=False
        ) as out:
            out.write(data)
        return {"app_id": app_id, "path": str(Path(out.name).resolve()), "bytes": len(data)}

    def app_download(self, app_id: str, version: str = "") -> dict:
        """Download a hosted, Drive or bundled project as a local ZIP by ID and optional version. No credits."""
        manifest, cached = self._manifest(app_id, version)
        files = self._fetch(app_id, manifest, cached)
        if not files:
            raise GCreativeError("No project files to download.")
        with tempfile.NamedTemporaryFile(
            dir=paths.downloads_dir(), prefix="studio-", suffix=".zip", delete=False
        ) as out:
            try:
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
                    for path, data in files.items():
                        archive.writestr(_path(path), data)
            except Exception:
                Path(out.name).unlink(missing_ok=True)
                raise
        return {"app_id": app_id, "path": str(Path(out.name).resolve()), "files": len(files)}

    def _save_changes(self, app_id, changes, trajectory):
        result = self._call(
            "CreateUserSnapshot",
            [app_id, changes, False, "I made some changes.", None, trajectory],
            service=CONTROL,
        )
        if field(result, 2) is None:
            raise GCreativeError("Snapshot rejected. Check for running tasks or concurrent edits.")
        return self._snapshot(app_id)

    def _save_files(self, app_id, files, remove=(), expected=None):
        """Save several files as one version and check every one of them."""
        app = self.app_get(hosted(app_id))
        _require_owner(app, app_id)
        if not app["can_edit"]:
            raise GCreativeError("Copy the read-only app before editing.")
        snapshot = self._snapshot(app_id)
        current = dict(field(snapshot, 4, []))
        if expected is not None and current != expected:
            raise GCreativeError(
                "The app was changed in the meantime, so nothing was saved. The result can still be downloaded, "
                "or saved in another app."
            )
        wanted = {_path(path): hashlib.sha256(data).hexdigest() for path, data in files.items()}
        changed = sorted(path for path, digest in wanted.items() if current.get(path) != digest)
        removed = sorted(path for path in remove if path in current)
        if changed or removed:
            trajectory = self._edit_trajectory(app_id)
            changes = [
                [p, current.get(p, ""), None, [str(len(files[p])), self.transport.upload(files[p])]]
                for p in changed
            ]
            changes += [[p, current[p], []] for p in removed]
            snapshot = self._save_changes(app_id, changes, trajectory)
            after = dict(field(snapshot, 4, []))
            if any(after.get(p) != wanted[p] for p in changed) or any(p in after for p in removed):
                raise GCreativeError("Saved, but not every file could be verified. Compare the files first.")
        return {
            "app_id": app_id,
            "url": app_url(app_id),
            "version": _version(snapshot)["version"],
            "changed": changed,
            "removed": removed,
        }

    def _change(self, app_id, path, data, expected_hash):
        _path(path)
        snapshot = self._snapshot(app_id)
        manifest = dict(field(snapshot, 4, []))
        previous = manifest.get(path, "")
        if expected_hash is not None and previous != expected_hash:
            raise GCreativeError("File changed. Re-read it before saving.")
        if data is None and (not previous or len(manifest) <= 1):
            raise GCreativeError("Cannot remove a missing file or the last project file.")
        trajectory = self._edit_trajectory(app_id)
        if data is None:
            change = [path, previous, []]
        else:
            if hashlib.sha256(data).hexdigest() == previous:
                return {"app_id": app_id, "unchanged": path, "version": _version(snapshot)["version"]}
            digest = self.transport.upload(data)
            change = [path, previous, None, [str(len(data)), digest]]
        saved = self._save_changes(app_id, [change], trajectory)
        if dict(field(saved, 4, [])).get(path) != (None if data is None else digest):
            raise GCreativeError("Snapshot saved but file verification failed. Re-read before retrying.")
        return {
            "app_id": app_id,
            "path": path,
            "version": _version(saved)["version"],
            "deleted": data is None,
        }

    def file_write(
        self, app_id: str, path: str, content: str, encoding: str = "utf-8", expected_hash: str | None = None
    ) -> dict:
        """Write or overwrite a file in your hosted app using text or base64.
        Pass expected_hash to detect conflicts. No credits."""
        if encoding not in ("utf-8", "base64"):
            raise GCreativeError("Choose utf-8 or base64.")
        return self._change(
            app_id, path, _decode(content) if encoding == "base64" else content.encode(), expected_hash
        )

    def file_delete(self, app_id: str, path: str, expected_hash: str) -> dict:
        """Remove a file in your hosted app by path and its current SHA-256 from file list. No credits."""
        return self._change(app_id, path, None, expected_hash)

    def chat_list(self, app_id: str) -> list:
        """List chat IDs and titles in a hosted app. No credits."""
        result = []
        req = [hosted(app_id)]
        while True:
            page = self._call("ListAppletTrajectories", req)
            result.extend(
                {"trajectory_id": r[0], "title": field(r, 3), "created": field(r, 1), "modified": field(r, 2)}
                for r in field(page, 0, [])
            )
            if not field(page, 1) or field(req, 2) == page[1]:
                return result
            req = [app_id, None, page[1]]

    def chat_history(self, app_id: str, trajectory_id: str = "", limit: int = 100) -> list:
        """Read hosted app conversation events. Defaults to active chat and latest 100 events. No credits."""
        if limit < 1:
            raise GCreativeError("Use a positive history limit.")
        trajectory = trajectory_id or self.app_get(hosted(app_id))["trajectory_id"] or ""
        events = []
        cursor = None
        while len(events) < limit:
            page = self._call(
                "LoadCodeAssistantInteractionHistory",
                [hosted(app_id), min(limit - len(events), 100), None, None, cursor, trajectory],
            )
            events[:0] = [turn(x) for x in field(page, 1, [])]
            if not field(page, 2) or page[2] == cursor or not field(page, 1):
                break
            cursor = page[2]
        return events

    def job_status(self, app_id: str, generation_id: str = "", trajectory_id: str = "") -> dict:
        """Read a Build job by app ID and optional generation and chat IDs. quiet_seconds tells how long nothing
        has happened. No credits."""
        events = self.chat_history(app_id, trajectory_id)
        if not generation_id:
            generation_id = next((e["generation_id"] for e in reversed(events) if e["generation_id"]), "")
        turns = [e for e in events if generation_id and e["generation_id"] == generation_id]
        now = time.time()
        status = progress(turns, now)
        if status in ("unknown", "running"):
            jobs = self._call("ListCodeAssistantOfflineGenerations", [None, None, [1, 2], app_id])
            for job in field(jobs, 0, []):
                if job[0] == generation_id:
                    status = LIFECYCLE.get(field(job[1], 0), status)
        return {
            "app_id": app_id,
            "generation_id": generation_id,
            "status": status,
            "events": len(turns),
            "quiet_seconds": quiet_seconds(turns, now),
        }

    def job_cancel(self, app_id: str, generation_id: str, offline: bool = False) -> dict:
        """Stop an active generation by app and generation IDs. No extra credits. Quota already used may count."""
        if not generation_id:
            raise GCreativeError("Provide the generation ID.")
        if offline:
            self._call("CancelCodeAssistantOfflineGeneration", [generation_id, hosted(app_id)])
        else:
            self._call("CancelAgentTask", [hosted(app_id), generation_id], service=AGENT)
        return {"app_id": app_id, "generation_id": generation_id, "status": "cancel_requested"}

    def job_wait(
        self,
        app_id: str,
        generation_id: str = "",
        trajectory_id: str = "",
        timeout: int = 180,
        interval: int = 4,
    ) -> dict:
        """Wait up to timeout seconds for an app generation. Pass the IDs returned by start. No credits."""
        if interval < 1 or timeout < 0:
            raise GCreativeError("Use a positive interval and nonnegative timeout.")
        deadline = time.monotonic() + timeout
        while True:
            job = self.job_status(app_id, generation_id, trajectory_id)
            generation_id = job["generation_id"]
            if job["status"] in ("failed", "completed", "canceled"):
                return job
            left = deadline - time.monotonic()
            if left <= 0:
                return {**job, "timed_out": True}
            time.sleep(min(left, interval))

    def _started(self, result, since=None, name=""):
        """Complete the IDs of a message that has just been sent. `since` is the newest event before it: a
        follow-up keeps the generation ID of its chat, so only the time tells it from the message before."""
        if result.get("status") == "needs_click":
            return result
        app_id = hosted(result["app_id"])
        if name:
            try:
                self.app_settings(app_id, name=name)
            except GCreativeError:
                raise GCreativeError(
                    f"App {app_id} started but its name could not be saved. Check it before retrying."
                ) from None
        if not result.get("trajectory_id"):
            result["trajectory_id"] = self.app_get(app_id)["trajectory_id"] or ""
        if not result.get("generation_id"):
            for _ in range(3):
                turns = self.chat_history(app_id, result["trajectory_id"], limit=20)
                current = next(
                    (
                        t["generation_id"]
                        for t in reversed(turns)
                        if t["generation_id"] and (since is None or when(t) > since)
                    ),
                    None,
                )
                if current:
                    result["generation_id"] = current
                    break
                time.sleep(0.5)
        if not result.get("generation_id"):
            result["warning"] = "Generation ID pending. Check chat history before submitting again."
        return {**result, "url": app_url(app_id), "status": "submitted"}

    def _newest(self, app_id):
        return max((when(e) for e in self.chat_history(app_id, limit=20)), default=(0, 0))

    def _sent(self, app_id, since):
        """The message a person or the page has sent in this app after `since`, if any."""
        for event in reversed(self.chat_history(app_id, limit=20)):
            if (event["kind"], event["author"]) == ("message", "user") and event["generation_id"]:
                return (
                    {"app_id": app_id, "generation_id": event["generation_id"]}
                    if when(event) > since
                    else None
                )
        return None

    def _created(self, known):
        """An own app that was not there before, if any."""
        fresh = [a["app_id"] for a in self.app_list("hosted") if a["owner"] and a["app_id"] not in known]
        return {"app_id": fresh[0]} if fresh else None

    def _hand_over(self, page, text, started, wait_click, do):
        """Open the prepared page in the person's own Chrome and wait until they have pressed Send."""
        url = handover.address(page, text)
        opened = handover.open_page(self.profile, url)
        ready = "with everything filled in" if text else "with the app"
        handover.say(
            "Google does not accept this from an automated page, so it needs one click from you. "
            + (
                f"An ordinary Chrome window has opened {ready}.\n{do}"
                if opened
                else f"Open this address in a browser signed in as {handover.account(self.profile)}:\n{url}\n{do}"
            )
            + (f"\nWaiting up to {wait_click} seconds for it." if started and wait_click > 0 else "")
        )
        unwatched = " The start cannot be watched from here while that window is open."
        note = "" if started else unwatched
        deadline = time.monotonic() + max(0, wait_click)
        while started and wait_click > 0:
            try:
                result = started()
            except (ProfileBusy, AuthExpired):
                note = unwatched
                break
            except (GCreativeError, httpx.HTTPError):
                result = None  # a hiccup of the network or the service; the person may be about to click
            if result:
                return result
            left = deadline - time.monotonic()
            if left <= 0:
                break
            time.sleep(min(3, left))
        return {
            "status": "needs_click",
            "open": url,
            "opened": opened,
            "next": do + note,
            "without_a_click": "studio app build works on an existing app through Google's official Gemini API, "
            "studio agent run starts from nothing. Both need a Gemini API key.",
        }

    def _into_app(self, app_id, prompt, attachments):
        """Files and long texts do not fit into an address: store them in the app and point to them."""
        names = []
        for path in attachments or []:
            file = attachment(path)
            name = "attachments/" + re.sub(r"[^\w.-]+", "-", file.name)
            self.file_write(app_id, name, base64.b64encode(file.read_bytes()).decode(), "base64")
            names.append(name)
        text = prompt + ("\n\nThe attached files are in this project: " + ", ".join(names) if names else "")
        if handover.fits(app_url(app_id), text):
            return text
        digest = hashlib.sha256(text.encode()).hexdigest()
        saved = {f["path"]: f["sha256"] for f in self.file_list(app_id)}
        number = 1
        while saved.get(name := f"PROMPT{'' if number == 1 else f'-{number}'}.md", digest) != digest:
            number += 1
        self.file_write(app_id, name, text)
        return f"Read the whole file {name} in this project first, then do exactly what it says."

    @staticmethod
    def _click(model, mode, extra=""):
        choose = [f"choose the model {ui.model_name(model)} in Settings"] if model else []
        choose += [f"choose {mode.title()} next to Send"] if mode != "default" else []
        before = "".join(step + ", then " for step in choose)
        step = f"{before}press Send (the black arrow).{extra}"
        return step[0].upper() + step[1:]

    def _to_running_builder(self, app_id, events, prompt):
        """Put a message into the queue of a builder that is working. None if it is not, or has just finished."""
        generation_id = next((e["generation_id"] for e in reversed(events) if e["generation_id"]), "")
        turns = [e for e in events if e["generation_id"] == generation_id]
        if not generation_id or progress(turns, time.time()) != "running":
            return None
        try:
            queued = self.queue_send(app_id, generation_id, prompt)
        except RpcError:
            return None
        return {**queued, "url": app_url(app_id), "status": "queued"}

    def _send_in_app(self, app_id, prompt, attachments, wait_click, model, mode):
        text = self._into_app(app_id, prompt, attachments)
        since = self._newest(app_id)
        return self._hand_over(
            app_url(app_id), text, lambda: self._sent(app_id, since), wait_click, self._click(model, mode)
        )

    def app_create(
        self,
        prompt: str = "",
        name: str = "",
        model: str = "",
        framework: str = "",
        mode: str = "default",
        surprise: bool = False,
        template: str = "",
        attachments: list[str] | None = None,
        features: list[str] | None = None,
        instructions: str = "",
        wait_click: int = 120,
    ) -> dict:
        """Start a free Build generation using a prompt or surprise, optional template slug and file paths.
        If Google refuses the automatic way, Build opens in your own Chrome with everything filled in and this
        waits up to wait_click seconds for your click on Send; without it the status is needs_click.
        Uses Build quota. No credit purchase. Check job status by returned IDs."""
        ui.check(model, framework, mode)
        if name:
            name = display_name(name)
        if not (prompt.strip() or features or template or surprise):
            raise GCreativeError("Provide a prompt, features, a template or surprise.")
        if surprise:
            ideas = self.build_surprise()
            if not ideas:
                raise GCreativeError("No Surprise me prompts available.")
            prompt = secrets.choice(ideas) + "\n" + prompt
        if features:
            options = {f["slug"]: f["prompt"] for f in self.build_options()["features"]}
            for slug in features:
                if not options.get(slug):
                    raise GCreativeError("Unknown feature. Use build options to list feature slugs.")
                prompt += "\n" + options[slug]
        if instructions:
            prompt += "\nProject instructions:\n" + nonempty(instructions)
        if template:
            if framework:
                raise GCreativeError("The template determines the framework.")
            source = "bundled/" + template.removeprefix("bundled/")
            return self.app_copy(source, name, prompt, model, mode, attachments, wait_click)
        if name:
            prompt = f"{name}\nName the app exactly {name}.\n{prompt}"
        try:
            result = ui.submit(
                self.profile,
                prompt=prompt,
                model=model,
                framework=framework,
                mode=mode,
                attachments=attachments,
            )
        except (ui.NotSent, ProfileBusy) as refusal:
            half_done = getattr(refusal, "result", {}).get("app_id")
            if half_done:  # the app exists, only the message is missing
                result = self._send_in_app(half_done, prompt, attachments, wait_click, model, mode)
            elif not handover.fits(ui.HOME, prompt):
                raise GCreativeError(
                    f"{refusal} The prompt is too long to prepare the page for you: start the app with a short "
                    "prompt, then send the long one with studio chat send, which stores it in the app."
                ) from None
            else:
                extra = f" Choose the framework {framework} in Settings first." if framework else ""
                if attachments:
                    extra += " Add your files with the plus button first: " + ", ".join(map(str, attachments))
                known = {a["app_id"] for a in self.app_list("hosted")}
                do = self._click(model, mode, extra)
                result = self._hand_over(ui.HOME, prompt, lambda: self._created(known), wait_click, do)
        return self._started(result, None, name)

    def app_copy(
        self,
        app_id: str,
        name: str = "",
        prompt: str = "",
        model: str = "",
        mode: str = "default",
        attachments: list[str] | None = None,
        wait_click: int = 120,
    ) -> dict:
        """Copy an app or bundled/slug and optionally remix the copy with a prompt. Copy is free.
        If Google refuses the automatic way, the app opens in your own Chrome and this waits up to wait_click
        seconds for you to copy it there. An optional edit uses Build quota, no credit purchase."""
        ui.check(model, "", mode)
        if name:
            name = display_name(name)
        if prompt:
            nonempty(prompt)
        try:
            result = ui.submit(self.profile, app_id=app_id, copy=True, name=name)
        except (ui.NotSent, ProfileBusy):
            known = {a["app_id"] for a in self.app_list("hosted")}
            do = "Press Remix at the top right and confirm the copy."
            result = self._hand_over(app_url(app_id), "", lambda: self._created(known), wait_click, do)
            if result.get("status") == "needs_click":
                return result
        target = hosted(result["app_id"])
        if target == app_id:
            raise GCreativeError("No distinct copy ID returned.")
        if name:
            self.app_settings(target, name)
        if prompt:
            return self.chat_send(target, prompt, model, mode, attachments, wait_click=wait_click)
        return {"app_id": target, "url": app_url(target)}

    def chat_send(
        self,
        app_id: str,
        prompt: str,
        model: str = "",
        mode: str = "default",
        attachments: list[str] | None = None,
        new_chat: bool = False,
        wait_click: int = 120,
    ) -> dict:
        """Edit a hosted app you own with a prompt, optionally in a new chat with local attachments.
        While the builder is working, the message goes into its queue (status queued). Otherwise, if Google refuses
        the automatic way, the app opens in your own Chrome with the message filled in (long texts and files are
        stored in the app) and this waits up to wait_click seconds for your click on Send; without it the status
        is needs_click.
        Uses free Build quota, no credit purchase. Poll by returned IDs."""
        ui.check(model, "", mode)
        nonempty(prompt)
        page = app_url(hosted(app_id))
        try:
            app = self.app_get(app_id)
            _require_owner(app, app_id)
            if not app["can_edit"]:
                raise GCreativeError("Copy the read-only app before editing.")
            events = self.chat_history(app_id)
            since = max(map(when, events), default=(0, 0))
        except ProfileBusy:
            # Their own window is open and only Chrome can renew this login: use that window, unwatched.
            if attachments or not handover.fits(page, prompt):
                raise
            return self._hand_over(page, prompt, None, 0, self._click(model, mode))
        queued = None if attachments or new_chat or model else self._to_running_builder(app_id, events, prompt)
        if queued:
            return queued
        try:
            result = ui.submit(
                self.profile,
                app_id=app_id,
                prompt=prompt,
                model=model,
                mode=mode,
                attachments=attachments,
                new_chat=new_chat,
            )
        except (ui.NotSent, ProfileBusy):
            # An unclear answer may still have started the builder, so look before asking for a click.
            result = self._sent(app_id, since) or self._send_in_app(
                app_id, prompt, attachments, wait_click, model, mode
            )
        return self._started(result, since)

    def queue_send(self, app_id: str, generation_id: str, prompt: str) -> dict:
        """Queue a text instruction for a currently running task. Needs app and generation IDs.
        Uses Build quota when processed. No credit purchase."""
        if not generation_id or not prompt.strip():
            raise GCreativeError("Provide the running task ID and nonempty text.")
        row = self._call(
            "SendAgentFollowUpMessage",
            [hosted(app_id), generation_id, [[[None, prompt]], "user"]],
            service=AGENT,
        )
        return {"app_id": app_id, "generation_id": generation_id, "message_id": row[0]}

    def queue_edit(self, app_id: str, generation_id: str, message_id: str, prompt: str) -> dict:
        """Replace a pending message by app, generation and message IDs. No additional credits."""
        if not prompt.strip():
            raise GCreativeError("Provide nonempty text.")
        self._call(
            "EditAgentFollowUpMessage",
            [hosted(app_id), generation_id, message_id, [[[None, prompt]], "user"]],
            service=AGENT,
        )
        return {"edited": message_id}

    def queue_cancel(self, app_id: str, generation_id: str, message_id: str) -> dict:
        """Cancel a queued message by app, generation and message IDs. No additional credits."""
        self._call("CancelAgentFollowUpMessage", [hosted(app_id), generation_id, message_id], service=AGENT)
        return {"canceled": message_id}
