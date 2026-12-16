import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from gcreative import paths, safety
from gcreative.errors import GCreativeError, RpcError
from gcreative.session import GoogleSession
from gcreative.transport.batchexecute import BatchExecute

from . import browser
from .protocol import APP, HOME, TERMINAL, at, check, library, media, models, original, project, uid


class FlowClient:
    def __init__(self, session: GoogleSession):
        self.session = session
        self.rpc = BatchExecute(session, HOME, APP)

    def _call(self, rpc, payload):
        try:
            return self.rpc.call(rpc, payload)
        except (ValueError, RpcError, httpx.HTTPError):
            raise GCreativeError(f"Flow {rpc} failed. Check login and resource access.") from None

    def project_list(self, scope: str = "all", sort: str = "modified") -> list:
        """List Flow projects by scope (all, owned or shared), including all pages. No credits."""
        filters = {"all": ("owned", "shared"), "owned": ("owned",), "shared": ("shared",)}
        sorts = {"modified": 3, "created": 1, "az": 4, "za": 5}
        check(sort in sorts, "Sort must be modified, created, az or za.")
        check(scope in filters, "Scope must be all, owned or shared.")
        result = {}
        for code in filters[scope]:
            cursor = None
            seen = set()
            while True:
                if code == "owned":
                    data = self._call("UpteDb", ["projects/*", 21, cursor, sorts[sort], None, None, [1]])
                else:
                    data = self._call("Qrv5xc", [None, 21, cursor, None, [1]])
                for row in at(data, 0, default=[]):
                    if code == "shared":
                        row = row[0]
                    result.setdefault(row[0], {**project(row, True), "scope": code})
                cursor = at(data, 1)
                if not cursor:
                    break
                check(cursor not in seen, "Flow repeated a pagination cursor.")
                seen.add(cursor)
        return list(result.values())

    def project_get(self, project_id: str) -> dict:
        """Read a project title and cover by project UUID. No credits."""
        return project(self._call("ngNC2", ["tools/PINHOLE/projects/" + uid(project_id)]))

    def project_create(self, title: str) -> dict:
        """Create an empty Flow project with the given title. No credits."""
        check(title.strip(), "A title is required.")
        data = self._call("jHPbke", ["projects/*", [None, [title]], [None, 22]])
        check(at(data, 0), "Missing project ID. Check the list before retrying.")
        return project(data)

    def project_rename(self, project_id: str, title: str) -> dict:
        """Rename a project by UUID and new title. No credits."""
        check(title.strip(), "A title is required.")
        data = self._call("o8DA4", ["projects/" + uid(project_id), [title], [["project_title"]], [None, 22]])
        check(at(data, 0) == title, "Flow did not confirm the requested title.")
        return {"project_id": project_id, "title": title}

    def project_delete(self, project_id: str, confirm_title: str) -> dict:
        """Delete a project and its contents by UUID and exact current title. No credits."""
        check(
            confirm_title and self.project_get(project_id)["title"] == confirm_title,
            "Project title mismatch.",
        )
        self._call("QI2zvc", ["projects/" + uid(project_id)])
        return {"deleted": project_id}

    def project_contents(self, project_id: str) -> dict:
        """Read a project UUID's media history, scenes, collections, characters, text and voices. No credits."""
        return library(self._call("Zzl0ze", ["projects/" + uid(project_id), None, None, None, [1]]))

    def asset_list(
        self,
        project_id: str,
        kind: str = "",
        search: str = "",
        collection_id: str = "",
        favorites: bool = False,
        trash: bool = False,
        history: bool = False,
        orientation: str = "",
        resolution: str = "",
        min_seconds: float = 0,
        max_seconds: float = 0,
        sort: str = "",
        source: str = "",
    ) -> list:
        """Filter project assets by kind, title, collection, favorites, trash, source (upload/generated), orientation, resolution or duration. Sort by newest, oldest, az or za. No credits."""
        check(kind in ("", "image", "video", "audio", "upload"), "Unknown asset kind.")
        check(orientation in ("", "portrait", "landscape", "square"), "Invalid orientation.")
        check(source in ("", "upload", "generated"), "Invalid source.")
        check(sort in ("", "newest", "oldest", "az", "za"), "Invalid sort.")
        check(0 <= min_seconds and (not max_seconds or min_seconds <= max_seconds), "Invalid duration.")
        rows = [
            a
            for a in self.project_contents(project_id)["assets"]
            if (history or a["primary"])
            and a["trashed"] == trash
            and (not favorites or a["favorite"])
            and (not kind or kind == a["kind"] or (kind == "upload" and a["uploaded"]))
            and (not collection_id or collection_id == a["collection_id"])
            and (not orientation or orientation == a["orientation"])
            and (not resolution or resolution.lower() == a["resolution"])
            and (not source or a["uploaded"] == (source == "upload"))
            and (not min_seconds or (a["duration_seconds"] or 0) >= min_seconds)
            and (not max_seconds or 0 < (a["duration_seconds"] or 0) <= max_seconds)
            and search.casefold() in (a["title"] or "").casefold()
        ]
        if sort in ("az", "za"):
            rows.sort(key=lambda a: (a["title"] or "").casefold(), reverse=sort == "za")
        elif sort:
            rows.sort(key=lambda a: a["created_seconds"] or 0, reverse=sort == "newest")
        return rows

    def scene_list(self, project_id: str) -> list:
        """List a project UUID's scenes with ordered clips and trim times. No credits."""
        return self.project_contents(project_id)["scenes"]

    def character_list(self, project_id: str) -> list:
        """List project characters and their workflow references by project UUID. No credits."""
        return [e for e in self.project_contents(project_id)["entities"] if e["kind"] == "character"]

    def voice_list(self, project_id: str) -> list:
        """List voice names, IDs and descriptions available in a project. No credits."""
        return self.project_contents(project_id)["voices"]

    def style_list(self) -> list:
        """List Flow style packs for use as ingredients. No arguments or credits."""
        return [
            {"id": r[0], "name": at(r, 1), "description": at(r, 2), "tags": at(r, 4)}
            for r in at(self._call("orwuxb", []), 0, default=[])
        ]

    def model_list(self) -> list:
        """List image, video, audio and upscale variants with per-tier credit costs. No arguments or credits."""
        return models(self._call("HTrJv", []), self._call("yBhWQ", []))

    def credit_balance(self) -> dict:
        """Read remaining Flow credits and tier codes. No arguments or credits."""
        r = self._call("nzlxg", [])
        return {
            "credits": at(r, 0),
            "tier": at(r, 1),
            "plan_code": at(r, 2),
            "access_code": at(r, 3),
            "subscription_credits": at(r, 5),
            "timestamp_seconds": at(r, 6, 0),
        }

    def settings_get(self) -> dict:
        """Read account preferences and editor settings without changing them. No arguments or credits."""
        row = self._call("Yizz8d", [])
        fields = {
            4: "edit_history",
            5: "clear_prompt",
            6: "hover_sound",
            7: "tile_details",
            8: "tiles_display_mode",
            9: "silent_video",
            11: "agent_mode",
            12: "chat_panel",
            13: "watermark",
            16: "agent_layout_opt_out",
        }
        prefs = self._call("xI9TVb", ["userPreferences/"])
        return {
            "settings": {name: at(row, i) for i, name in fields.items()},
            "preferences": [p if isinstance(p, bool) else None for p in prefs],
        }

    def banner_list(self) -> list:
        """Read Flow home promotions and announcements. No arguments or credits."""
        rows = at(self._call("cPZSdc", []), 1, 0, default=[])
        return [
            {"id": at(r, 0), "title": at(r, 1), "description": at(r, 2), "action": at(r, 3)} for r in rows
        ]

    def tool_list(self, kind: str = "") -> list:
        """List custom tools, optionally filtered by self, template, community or shared. No credits."""
        items = []
        for rpc, index in (("tRARke", 0), ("qJcgMc", 0)):
            for r in at(self._call(rpc, []), index, default=[]):
                shared = rpc == "qJcgMc"
                source = "shared" if shared else {2: "template", 3: "community"}.get(at(r, 12), "self")
                if not kind or kind == source:
                    items.append(
                        {
                            "tool_id": r[0],
                            "kind": source,
                            "name": at(r, 1 if shared else 2),
                            "description": at(r, 2 if shared else 3),
                            "version_id": None if shared else at(r, 5),
                            "favorite": bool(at(r, 5 if shared else 14)),
                            "published_to_team": None if shared else bool(at(r, 27)),
                        }
                    )
        return items

    def tool_get(self, tool_id: str, version_id: str) -> dict:
        """Inspect a custom tool version and source file inventory by tool and version UUID. No credits."""
        r = self._call("ZLaYcd", [f"applets/{uid(tool_id)}/versions/{uid(version_id)}"])
        return {
            "tool_id": at(r, 0, 0),
            "version_id": at(r, 0, 1),
            "files": [
                {"name": at(f, 0), "mime_type": at(f, 1), "size": len(at(f, 2, default=""))}
                for f in at(r, 3, default=[])
            ],
        }

    def tool_remix(self, tool_id: str, shared_project_id: str = "") -> dict:
        """Copy a template, community or owned tool by UUID. For a shared tool also supply the destination project UUID. No generation credits."""
        key = uid(tool_id)
        if shared_project_id:
            row = at(self._call("CSvxid", [key, uid(shared_project_id)]), 0)
        else:
            row = self._call("VVrfbf", [key])
        check(at(row, 0) and row[0] != key, "Copy unconfirmed. Check My tools before retrying.")
        return {"tool_id": row[0], "name": at(row, 2), "version_id": at(row, 5)}

    def agent_sessions(self, project_id: str) -> list:
        """Read creation agent session IDs for a project UUID. No credits."""
        return [{"id": at(s, 0)} for s in at(self._call("mrlkwd", [uid(project_id)]), 0, default=[])]

    def image_segments(self, media_id: str) -> list:
        """Read selectable regions of an image by media UUID. No credits."""
        return [
            {"bounds": r[0], "label": at(r, 1), "type": at(r, 2)}
            for r in at(self._call("CsdYNb", [uid(media_id)]), 0, default=[])
        ]

    def sharing_get(self, project_id: str, workflow_id: str) -> dict:
        """Inspect a workflow's Share dialog without copying or sending links. No credits."""
        return browser.sharing(self.session.profile_name, project_id, workflow_id)

    def asset_get(self, media_id: str) -> dict:
        """Read one media UUID's metadata and source prompt without download links. No credits."""
        return media(self._call("as29s", [uid(media_id)]))

    def job_status(self, media_id: str) -> dict:
        """Get generation status by media UUID returned by a start tool. No credits."""
        key = uid(media_id)
        rows = at(self._call("iFxMud", [[key], None, None, [1]]), 0, default=[])
        for r in rows:
            if at(r, 0) == key:
                return media(r) if at(r, 1) else self.asset_get(key)
        raise GCreativeError("Flow returned no matching job.")

    def job_wait(self, media_id: str, timeout: float = 120, interval: float = 5) -> dict:
        """Wait for a media UUID to succeed, fail or cancel, with timeout and interval in seconds. No credits."""
        check(0 <= timeout <= 86400 and 0 < interval <= 3600, "Invalid timeout or interval.")
        deadline = time.monotonic() + timeout
        while True:
            result = self.job_status(media_id)
            if result["status"] in TERMINAL:
                return result
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {**result, "timed_out": True}
            time.sleep(min(interval, remaining))

    def asset_upload(self, project_id: str, path: str) -> dict:
        """Upload a local PNG, JPEG or WebP to a project UUID via Flow. No generation credits."""
        file = safety.upload_file(path, "image")
        check(file.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"), "Expected a PNG, JPEG or WebP image.")
        return browser.upload(self.session.profile_name, uid(project_id), file)

    def asset_download(self, media_id: str, quality: str = "original") -> dict:
        """Download a media UUID as original, gif or thumbnail. No credits. For upscales use upscale_start first."""
        import base64

        key = uid(media_id)
        check(quality in ("original", "gif", "thumbnail"), "Choose original, gif or thumbnail.")
        row = self._call("as29s", [key])
        check(at(row, 0) == key and media(row)["status"] == "success", "Media is not ready.")
        if quality == "gif":
            check(at(row, 7), "Only videos support GIF.")
            gif = self._call("QZasKb", [None, key])
            url = at(gif, 1)
        else:
            url = at(row, 5, 10) if quality == "thumbnail" else original(row)
        if quality == "gif" and not url:
            try:
                content = base64.b64decode(at(gif, 0, default=""), validate=True)
            except ValueError:
                raise GCreativeError("Invalid GIF response.") from None
            suffix = "gif"
        else:
            target = urlsplit(url or "")
            check(
                target.scheme == "https"
                and target.hostname
                and (
                    target.hostname in ("flow-content.google", "storage.googleapis.com")
                    or target.hostname.endswith(".googleusercontent.com")
                ),
                "Missing or unexpected media host.",
            )
            try:
                response = self.session.request("GET", url, retry_auth=False)
            except httpx.HTTPError:
                raise GCreativeError("Could not retrieve Flow media.") from None
            mime = response.headers.get("content-type", "").split(";")[0]
            suffix = {
                "video/mp4": "mp4",
                "video/webm": "webm",
                "image/jpeg": "jpg",
                "image/gif": "gif",
                "image/png": "png",
                "image/webp": "webp",
                "audio/mpeg": "mp3",
                "audio/wav": "wav",
            }.get(mime)
            check(
                response.status_code == 200 and suffix and response.content, "Flow returned no usable file."
            )
            content = response.content
        if quality == "gif":
            check(suffix == "gif" and content.startswith((b"GIF89a", b"GIF87a")), "Flow returned no GIF.")
        dest = paths.downloads_dir() / f"flow-{key}-{uuid4().hex[:8]}.{suffix}"
        with dest.open("xb") as f:
            f.write(content)
        return {"media_id": key, "path": str(dest), "bytes": len(content), "quality": quality}

    def project_download(self, project_id: str, history: bool = False) -> dict:
        """Download ready project originals to local files, optionally including media history. No credits."""
        ready = [m for m in self.asset_list(project_id, history=history) if m["status"] == "success"]
        return {"files": [self.asset_download(m["media_id"]) for m in ready]}

    def upscale_start(
        self, project_id: str, workflow_id: str, quality: str, allow_unquoted: bool = False
    ) -> dict:
        """Start a potentially credit-spending upscale (2k, 4k, 720p, 1080p) by workflow. Requires explicit permission for unquoted cost. Wait then download the returned media ID."""
        return browser.upscale(
            self.session.profile_name, uid(project_id), uid(workflow_id), quality.lower(), allow_unquoted
        )

    def video_edit(
        self, project_id: str, workflow_id: str, prompt: str, allow_unquoted: bool = False
    ) -> dict:
        """Edit video by project, workflow and prompt. Spends credits without a quote. Requires explicit permission for unquoted cost."""
        return browser.video_edit(
            self.session.profile_name, uid(project_id), uid(workflow_id), prompt, allow_unquoted
        )

    def generation_start(
        self,
        project_id: str,
        mode: str,
        prompt: str,
        model: str = "",
        aspect: str = "",
        resolution: str = "",
        seconds: int = 0,
        thinking: str = "",
        workflow_id: str = "",
        first_frame: str = "",
        last_frame: str = "",
        ingredients: list[str] | None = None,
        max_credits: int = 0,
        preview: bool = False,
        variants: int = 1,
    ) -> dict:
        """Generate image, video, frames, ingredients, image-edit or extend job. Choose 1–4 variants. May spend up to max_credits (default 0). Use preview for a free quote. Use unique asset titles for frames and ingredients, workflow_id for edits or extension. Returns media IDs for job_status."""
        return browser.generate(
            self.session.profile_name,
            uid(project_id),
            mode,
            prompt,
            model,
            aspect,
            resolution,
            seconds,
            thinking,
            workflow_id,
            first_frame,
            last_frame,
            ingredients or [],
            max_credits,
            preview,
            variants,
        )

    def collection_create(self, project_id: str, title: str, parent_id: str = "") -> dict:
        """Create a named collection in a project, optionally inside another collection UUID. No credits."""
        pid = uid(project_id)
        check(title.strip(), "A title is required.")
        item = [str(uuid4()), uid(parent_id) if parent_id else None, [title], pid]
        row = self._call("Uxbujd", ["projects/" + pid, item])
        check(at(row, 0), "No collection ID returned.")
        return {"collection_id": row[0], "title": at(row, 2, 0)}

    def scene_create(
        self, project_id: str, title: str, aspect: str = "16:9", collection_id: str = ""
    ) -> dict:
        """Create a named empty scene in a project with 16:9 or 9:16 aspect. No credits."""
        check(title.strip() and aspect in ("16:9", "9:16"), "Provide a title and 16:9 or 9:16 aspect.")
        pid = uid(project_id)
        parent = uid(collection_id) if collection_id else None
        row = self._call("rqZuUc", ["projects/" + pid, None, parent, None, 2 if aspect == "16:9" else 1])
        sid = at(row, 0, 0)
        check(sid, "Missing scene ID. Check the project before retrying.")
        try:
            self.item_update(pid, "scene", sid, "title", title)
        except GCreativeError:
            raise GCreativeError(f"Created scene {sid}, but its title could not be saved.") from None
        return {"scene_id": sid, "title": title}

    def scene_add(self, project_id: str, scene_id: str, workflow_id: str, position: int = 0) -> dict:
        """Insert a video workflow into a scene at a zero-based clip position. No credits."""
        check(position >= 0, "Clip position must be nonnegative.")
        data = self._call("oWTRd", [uid(project_id), uid(scene_id), [uid(workflow_id)], position])
        check(at(data, 0, 0, 0, 0), "Missing scene clip ID.")
        return {
            "scene_id": scene_id,
            "clip_workflow_id": at(data, 0, 0, 0, 0),
            "media_id": at(data, 0, 0, 0, 3, 4),
        }

    def scene_download(self, project_id: str, scene_id: str) -> dict:
        """Export a scene by project and scene UUID through Flow's editor. No generation credits."""
        dest = paths.downloads_dir() / f"flow-scene-{uid(scene_id)}-{uuid4().hex[:8]}.mp4"
        with browser.page_for(self.session.profile_name, project_id, scene_id, scene=True) as page:
            with page.expect_download(timeout=90000) as ev:
                browser.button(page, "Download scene").click()
            file = ev.value
            check(file.suggested_filename.lower().endswith(".mp4"), "Unexpected scene export format.")
            file.save_as(str(dest))
        return {"scene_id": scene_id, "path": str(dest), "bytes": dest.stat().st_size}

    def character_create(self, project_id: str, title: str, media_id: str = "") -> dict:
        """Create a character with a name and optional existing project image UUID. Copies the image without generation credits."""
        pid = uid(project_id)
        check(title.strip(), "A character name is required.")
        if media_id:
            m = self.asset_get(media_id)
            check(
                m["project_id"] == pid and m["kind"] == "image" and m["status"] == "success",
                "Choose a ready project image.",
            )
        data = self._call("C4BZMd", [[pid, None, None, [1, title, []]]])
        cid = at(data, 0, 1)
        check(cid, "No character ID returned.")
        result = {"character_id": cid, "title": at(data, 0, 3, 1)}
        if media_id:
            try:
                result.update(self.character_attach(pid, cid, media_id))
            except GCreativeError:
                raise GCreativeError(
                    f"Created character {cid}, but the image could not be attached."
                ) from None
        return result

    def character_attach(self, project_id: str, character_id: str, media_id: str) -> dict:
        """Copy an existing project image UUID into a character's portrait slot. No generation credits."""
        pid, cid = uid(project_id), uid(character_id)
        m = self.asset_get(media_id)
        check(
            m["project_id"] == pid and m["kind"] == "image" and m["status"] == "success",
            "Choose a ready project image.",
        )
        r = self._call(
            "Sc7aEb",
            [
                uid(media_id),
                None,
                None,
                pid,
                None,
                None,
                None,
                [None, None, [cid, [0]]],
                None,
                str(uuid4()),
                str(uuid4()),
            ],
        )
        check(at(r, 0, 0), "Missing copied media ID.")
        return {"character_id": cid, "media_id": at(r, 0, 0), "workflow_id": at(r, 1, 0)}

    def project_cover(self, project_id: str, media_id: str) -> dict:
        """Set a project's cover to a media UUID from that project. No credits."""
        pid, mid = uid(project_id), uid(media_id)
        check(self.asset_get(mid)["project_id"] == pid, "Media belongs to another project.")
        row = self._call(
            "o8DA4",
            [
                "projects/" + pid,
                [None, mid, True],
                [["thumbnail_media_key", "is_thumbnail_set_by_user"]],
                [None, 22],
            ],
        )
        check(at(row, 1) == mid, "Cover update not confirmed.")
        return {"project_id": pid, "cover_media_id": mid}

    def item_update(self, project_id: str, kind: str, item_id: str, field: str, value: str) -> dict:
        """Update title, favorite or trash (true/false) by workflow, collection, scene or character ID. Use collection for moving workflows or collections, voice or personality for characters. No credits."""
        pid, key = uid(project_id), uid(item_id)
        if field in ("favorite", "trash"):
            check(value.lower() in ("true", "false"), "Expected true or false.")
            val = value.lower() == "true"
        elif field == "collection":
            val = uid(value) if value else ""
        else:
            check(value.strip(), "Supply a nonempty value.")
            val = value
        if kind in ("workflow", "collection"):
            folder = kind == "collection"
            check(field in ("title", "favorite", "trash", "collection"), "Unknown field.")
            record = [key, None, [], pid] if folder else [key, None, None, [], pid]
            if field == "collection":
                record[1] = val
                mask = "parent_collection_id" if folder else "collection_id"
            else:
                index = {"title": 0, "favorite": 4 if folder else 3, "trash": 2}[field]
                record[-2] = [None] * index + [val]
                mask = (
                    "metadata."
                    + {"title": "display_name", "favorite": "favorited", "trash": "archived"}[field]
                )
            row = self._call("O2COMe" if folder else "mYWVGd", [record, [[mask]]])
        elif kind == "scene":
            patches = {
                "title": ([None, val], "display_name"),
                "favorite": ([key] + [None] * 6 + [[None, val]], "scene_metadata.is_favorited"),
                "trash": ([key] + [None] * 6 + [[val]], "scene_metadata.is_archived"),
            }
            check(field in patches, "Unknown scene field.")
            patch, mask = patches[field]
            row = at(self._call("BpMsoe", [pid, key, patch, [[mask]]]), 0)
        elif kind == "character":
            patches = {
                "title": ([None, val], "display_name"),
                "favorite": ([1, None, None, val], "is_favorited"),
                "trash": ([None] * 4 + [val], "archived"),
                "voice": ([None, None, [None, [[None, val]]]], "character_info.audio_references"),
                "personality": ([None, None, [None, None, val]], "character_info.personality_notes"),
            }
            check(field in patches, "Unknown character field.")
            patch, mask = patches[field]
            row = at(self._call("rzMKMb", [[pid, key, None, patch], [["entity_info." + mask]]]), 0)
        else:
            raise GCreativeError("Expected workflow, collection, scene or character.")
        check(at(row, 1 if kind == "character" else 0) == key, "No matching item returned.")
        return {"kind": kind, "id": key, "field": field, "value": val}

    def job_cancel(self, media_id: str) -> dict:
        """Cancel a still-scheduled media UUID. No new credits, refund not guaranteed."""
        check(self.job_status(media_id)["status"] == "scheduled", "Only scheduled jobs can be canceled.")
        self._call("CK0Pk", [uid(media_id)])
        return {"cancel_requested": media_id}

    def video_frame(self, media_id: str, seconds: float, title: str) -> dict:
        """Save a video frame as a project image at a time in seconds. No generation credits."""
        source = self.asset_get(media_id)
        check(source["kind"] == "video" and source["status"] == "success", "Choose a ready video.")
        check(
            title.strip() and 0 <= seconds < (source["duration_seconds"] or 86400),
            "Invalid title or frame time.",
        )
        t = list(divmod(round(seconds * 1e9), 10**9))
        r = self._call("jeNy9c", [uid(media_id), t, None, str(uuid4()), str(uuid4()), None, None, title])
        return media(at(r, 0))

    def image_crop(self, media_id: str, top: float, left: float, bottom: float, right: float) -> dict:
        """Crop an existing image by media UUID and normalized edges in [0,1]. No generation credits."""
        check(0 <= top < bottom <= 1 and 0 <= left < right <= 1, "Invalid crop bounds.")
        r = self._call(
            "sAVZzc", [1, uid(media_id), None, [top, left, bottom, right], None, None, str(uuid4())]
        )
        return media(at(r, 0))

    def asset_copy(self, project_id: str, media_id: str, collection_id: str = "") -> dict:
        """Copy one existing media UUID into a destination project and optional collection. No credits."""
        r = self._call(
            "Sc7aEb",
            [uid(media_id), None, None, uid(project_id), uid(collection_id) if collection_id else None],
        )
        return media(at(r, 0))

    def scene_trim(self, project_id: str, scene_id: str, clip_id: str, edge: str, seconds: float) -> dict:
        """Set start or end for a scene clip workflow UUID, in seconds from the source start. No credits."""
        pid, sid, wid = uid(project_id), uid(scene_id), uid(clip_id)
        check(edge in ("start", "end") and 0 <= seconds < 86400, "Choose start or end and a valid time.")
        t = list(divmod(round(seconds * 1e9), 10**9))
        timing = [None, None, t] if edge == "start" else [None, None, None, t]
        r = self._call(
            "dtQlBe",
            [[[wid, None, None, None, pid], sid, timing], [[f"scene_workflow_metadata.{edge}_time"]]],
        )
        check(at(r, 0, 0) == wid, "No matching scene clip returned.")
        return {"clip_id": wid, "start": at(r, 2, 2), "end": at(r, 2, 3)}

    def scene_reorder(
        self, project_id: str, scene_id: str, clip_ids: list[str], allow_remove: bool = False
    ) -> dict:
        """Set a scene's clip order using clip workflow UUIDs. Removing omitted clips requires allow_remove. No credits."""
        pid, sid = uid(project_id), uid(scene_id)
        order = [uid(k) for k in clip_ids]
        check(order and len(order) == len(set(order)), "Invalid clip order.")
        for delay in (0, 0.5, 1, 2):
            if delay:
                time.sleep(delay)
            clips = at(self._call("Zzl0ze", ["projects/" + pid, None, None, None, [1]]), 6, default=[])
            current = {at(c, 0, 0): c for c in clips if at(c, 1) == sid}
            if set(order) <= current.keys():
                break
        else:
            raise GCreativeError("Requested clip missing from scene. Refresh scene list before retrying.")
        check(allow_remove or set(order) == current.keys(), "Supply every clip ID to reorder.")
        rows = []
        for i, k in enumerate(order):
            clip = current[k]
            w = [
                k,
                None,
                None,
                [None, None, None, None, at(clip, 0, 3, 4)],
                None,
                None,
                at(clip, 0, 6),
                at(clip, 0, 7),
            ]
            rows.append([w, sid, [i, *clip[2][1:4]]])
        r = self._call("GoMJte", [pid, sid, rows])
        check(len(at(r, 0, default=[])) == len(order), "Flow did not confirm the requested clip count.")
        return {"scene_id": sid, "clip_ids": order}

    def tool_create(self, project_id: str, title: str, description: str) -> dict:
        """Start a custom tool build from its title and description. Requires the free-build UI notice. Running the tool may later spend credits."""
        check(title.strip() and description.strip(), "Provide a title and description.")
        return browser.create_tool(
            self.session.profile_name, project_id, f"Create a tool named {title}. {description}"
        )

    def tool_status(self, tool_id: str) -> dict:
        """Read a tool's current version and whether it has source files. No credits."""
        key = uid(tool_id)
        item = next((x for x in self.tool_list() if x["tool_id"] == key), None)
        check(item, "Tool is not in this account's catalog.")
        version = item["version_id"]
        files = self.tool_get(key, version)["files"] if version else []
        return {**item, "status": "ready" if files else "no_files", "file_count": len(files)}

    def tool_wait(self, tool_id: str, timeout: float = 120, interval: float = 5) -> dict:
        """Wait for a new tool UUID's first source files, with timeout and interval in seconds. No credits."""
        check(0 <= timeout <= 86400 and 0 < interval <= 3600, "Invalid timeout or interval.")
        deadline = time.monotonic() + timeout
        while True:
            result = self.tool_status(tool_id)
            if result["status"] == "ready":
                return result
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return {**result, "timed_out": True}
            time.sleep(min(interval, remaining))

    def tool_update(
        self, tool_id: str, title: str = "", description: str = "", cover_media_id: str = ""
    ) -> dict:
        """Update an owned custom tool's title, description or thumbnail media UUID. No credits."""
        key = uid(tool_id)
        record = [None] * 11 + ["applets/" + key]
        fields = []
        for i, k, v in [
            (2, "display_name", title),
            (3, "description", description),
            (16, "thumbnail_media_id", cover_media_id),
        ]:
            if v:
                fields.append(k)
                record.extend([None] * max(0, i + 1 - len(record)))
                record[i] = uid(v) if i == 16 else v
        check(fields, "Provide at least one change.")
        row = self._call("sd0GXe", [record, [fields]])
        check(at(row, 0) == key, "Tool update not confirmed.")
        return {"tool_id": key, "name": at(row, 2), "description": at(row, 3)}

    def tool_favorite(self, tool_id: str, enabled: bool = True) -> dict:
        """Star a tool by UUID or set enabled false to unstar. No credits."""
        self._call("eDee9c" if enabled else "TsaPHc", [uid(tool_id)])
        return {"tool_id": tool_id, "favorite": enabled}

    def tool_delete(self, tool_id: str, confirm_title: str) -> dict:
        """Delete an owned custom tool by UUID and matching title. No credits."""
        key = uid(tool_id)
        check(
            confirm_title
            and any(x["tool_id"] == key and x["name"] == confirm_title for x in self.tool_list("self")),
            "Owned tool or title mismatch.",
        )
        self._call("zpwzEe", ["applets/" + key])
        return {"deleted": key}

    def asset_select(self, project_id: str, workflow_id: str, media_id: str) -> dict:
        """Select a media version as the primary output of a workflow. No credits."""
        pid, wid, mid = uid(project_id), uid(workflow_id), uid(media_id)
        asset = self.asset_get(mid)
        check(
            asset["project_id"] == pid and asset["workflow_id"] == wid,
            "Version does not belong to this workflow.",
        )
        r = self._call(
            "mYWVGd", [[wid, None, None, [None, None, None, None, mid], pid], [["metadata.primary_media_id"]]]
        )
        check(at(r, 3, 4) == mid, "Flow did not confirm the selected media.")
        return {"workflow_id": wid, "media_id": mid}

    def asset_formats(self, project_id: str, workflow_id: str) -> list:
        """List available and disabled download sizes in a workflow's menu without starting an upscale. No credits."""
        with browser.page_for(self.session.profile_name, project_id, workflow_id) as page:
            browser.button(page, "Download media").click()
            choices = page.get_by_role("menuitem")
            choices.first.wait_for()
            return [
                {"label": " ".join(item.inner_text().split()), "enabled": item.is_enabled()}
                for item in choices.all()
            ]
