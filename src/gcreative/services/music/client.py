import base64
import hashlib
import json
import mimetypes
import re
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from gcreative import paths, safety
from gcreative.auth import store
from gcreative.errors import AuthExpired, GCreativeError, NotLoggedIn, RpcError
from gcreative.services.music import auth as music_auth
from gcreative.session import USER_AGENT, GoogleSession, cookie_jar

API_BASE = "https://www.flowmusic.app/__api"
LYRIA_4_MODEL = "Lyria 4"
LYRICS_INSTRUMENTAL = "[Instrumental]"


def _safe_filename(name: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w.\- ]+", "_", (name or "").strip()).strip(" .")
    return cleaned[:100] or fallback


def _checked_path(path: str) -> str:
    """IDs are put into paths; one with dot segments, a query or a fragment would reach another route."""
    if any(part in (".", "..") for part in path.split("/")) or any(c in path for c in "?#\\%"):
        raise GCreativeError(f"Invalid ID in request path: {path!r}")
    return path


def _lyrics_id(text: str) -> str:
    if not text:
        return ""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"flowmusic:lyrics:{hashlib.sha256(text.encode()).hexdigest()}"))


def _format_mmss(seconds: int) -> str:
    mins, secs = divmod(max(0, int(seconds)), 60)
    return f"{mins}:{secs:02d}"


def _extract_error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text[:300] or f"HTTP {response.status_code}"
    if isinstance(data, dict):
        for key in ("detail", "message", "error", "msg"):
            val = data.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, list) and val:
                return str(val[0])
    return str(data)[:300]


def _parse_json_maybe(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def _extract_clip_ids_from_payload(payload: Any) -> list[str]:
    found: list[str] = []
    if not isinstance(payload, dict):
        return found
    for key in ("clip_id", "clip_id_b", "id"):
        val = payload.get(key)
        if (
            isinstance(val, str)
            and val
            and val not in found
            and (key != "id" or "op_type" in payload or "audio_url" in payload)
        ):
            found.append(val)
    for key in ("clip_ids", "clips"):
        items = payload.get(key)
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str) and item not in found:
                    found.append(item)
                elif isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"] not in found:
                    found.append(item["id"])
    stems = payload.get("stems")
    if isinstance(stems, dict):
        for val in stems.values():
            if isinstance(val, dict) and isinstance(val.get("clip_id"), str) and val["clip_id"] not in found:
                found.append(val["clip_id"])
    return found


def parse_sse_lines(lines) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    event_name: str | None = None
    data_lines: list[str] = []
    event_id: str | None = None

    def flush() -> None:
        nonlocal event_name, data_lines, event_id
        if not data_lines and event_name is None:
            return
        raw_data = "\n".join(data_lines)
        parsed: Any = _parse_json_maybe(raw_data) if raw_data else None
        events.append({"event": event_name or "message", "id": event_id, "data": parsed})
        event_name = None
        data_lines = []
        event_id = None

    for raw in lines:
        line = raw.rstrip("\r\n")
        if line == "":
            flush()
            continue
        if line.startswith(":"):
            continue
        field, sep, val = line.partition(":")
        if sep and val.startswith(" "):
            val = val[1:]
        if field == "event":
            event_name = val
        elif field == "data":
            data_lines.append(val)
        elif field == "id":
            event_id = val
    flush()
    return events


def summarize_stream_events(events: list[dict[str, Any]]) -> dict[str, Any]:
    conversation_id: str | None = None
    generated_title: str | None = None
    text_chunks: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    tool_returns: list[dict[str, Any]] = []
    suggestions: list[Any] = []
    progress: list[Any] = []
    clip_ids: list[str] = []
    video_ids: list[str] = []
    song_plan_id: str | None = None
    op_ids: list[str] = []
    completed = False
    errors: list[dict[str, Any]] = []

    def inspect_part(part: dict[str, Any]) -> None:
        nonlocal song_plan_id
        kind = part.get("part_kind")
        if kind == "text":
            content = part.get("content")
            if isinstance(content, str):
                text_chunks.append(content)
        elif kind == "tool-call":
            tool_calls.append(part)
        elif kind == "tool-return":
            parsed = _parse_json_maybe(part.get("content"))
            entry = {**part, "content": parsed}
            tool_returns.append(entry)
            if isinstance(parsed, dict):
                if isinstance(parsed.get("song_plan_id"), str):
                    song_plan_id = parsed["song_plan_id"]
                for cid in _extract_clip_ids_from_payload(parsed):
                    if cid not in clip_ids:
                        clip_ids.append(cid)
                for key in ("video_id", "job_id"):
                    val = parsed.get(key)
                    if isinstance(val, str) and val and key == "video_id" and val not in video_ids:
                        video_ids.append(val)
                for key in ("op_id", "operation_id", "operation_id_b"):
                    val = parsed.get(key)
                    if isinstance(val, str) and val and val not in op_ids:
                        op_ids.append(val)

    for ev in events:
        etype = ev.get("event")
        data = ev.get("data")
        if etype == "conversation_id" and isinstance(data, dict):
            conversation_id = data.get("id") or conversation_id
        elif etype == "generated-title" and isinstance(data, dict):
            generated_title = data.get("title") or generated_title
        elif etype == "complete":
            completed = True
        elif etype == "suggestion":
            suggestions.append(data)
        elif etype == "tool_progress":
            progress.append(data)
        elif etype == "error":
            errors.append(data if isinstance(data, dict) else {"message": str(data)})
        elif etype == "part" and isinstance(data, dict):
            part = data.get("part") if "part" in data else data
            if isinstance(part, dict):
                inspect_part(part)
            delta = data.get("delta")
            if isinstance(delta, dict) and isinstance(delta.get("content_delta"), str):
                text_chunks.append(delta["content_delta"])
        elif etype == "message" and isinstance(data, dict):
            for p in data.get("parts") or []:
                if isinstance(p, dict):
                    inspect_part(p)

    return {
        "conversation_id": conversation_id,
        "generated_title": generated_title,
        "text": "".join(text_chunks),
        "tool_calls": tool_calls,
        "tool_returns": tool_returns,
        "clip_ids": clip_ids,
        "video_ids": video_ids,
        "op_ids": op_ids,
        "song_plan_id": song_plan_id,
        "suggestions": suggestions,
        "progress": progress,
        "completed": completed,
        "errors": errors,
    }


class FlowMusicClient:
    def __init__(
        self,
        session: GoogleSession | None = None,
        *,
        profile_name: str | None = None,
        base_url: str = API_BASE,
        http_client: httpx.Client | None = None,
        supabase_session: dict[str, Any] | None = None,
        timeout: float = 60.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.profile_name = profile_name or (session.profile_name if session else paths.active_profile())
        self._owns_session = False
        self._owns_http = False
        self._session = session
        self._supabase_session = supabase_session
        self._default_model_cache: str | None = None
        self._timeout = timeout

        if http_client is not None:
            self._http = http_client
        elif session is not None:
            self._http = session.client
        else:
            profile = store.load(self.profile_name, required=False)
            if profile is not None:
                self._session = GoogleSession(self.profile_name, timeout=timeout)
                self._owns_session = True
                self._http = self._session.client
            else:
                self._http = httpx.Client(
                    headers={"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"},
                    timeout=timeout,
                    follow_redirects=True,
                    http2=False,
                )
                self._owns_http = True

        if self._session is not None:
            self._session.on_refresh(self._drop_cached_auth)

    def _drop_cached_auth(self) -> None:
        self._supabase_session = None
        self._default_model_cache = None

    def close(self) -> None:
        if self._owns_session and self._session is not None:
            self._session.close()
        elif self._owns_http:
            self._http.close()

    def __enter__(self) -> "FlowMusicClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _current_supabase_session(self) -> dict[str, Any] | None:
        if self._supabase_session is not None:
            return self._supabase_session
        if self._session is not None:
            extracted = music_auth.extract_supabase_session(self._session.profile.cookies)
            if extracted is not None:
                self._supabase_session = extracted
                return extracted
        return None

    def _persist_supabase_session(self, new_session: dict[str, Any]) -> None:
        self._supabase_session = new_session
        if self._session is None:
            return
        updated_cookies = music_auth.replace_session_cookies(self._session.profile.cookies, new_session)
        self._session.profile.cookies = updated_cookies
        self._session.client.cookies = cookie_jar(updated_cookies)
        latest = store.load(self.profile_name, required=False)
        if latest is not None:
            latest.cookies = music_auth.replace_session_cookies(latest.cookies, new_session)
            latest.extracted_at = time.time()
            store.save(latest)
            self._session.profile = latest

    def _refresh_music_auth(self) -> str:
        """Refresh tokens are single-use: refresh under the profile lock, and adopt a session another
        process already refreshed instead of spending the old token a second time."""
        held = self._current_supabase_session()
        held_refresh = held.get("refresh_token") if held else None
        with store.locked(self.profile_name):
            latest = store.load(self.profile_name, required=False)
            saved = music_auth.extract_supabase_session(latest.cookies) if latest else None
            if saved and saved.get("refresh_token") != held_refresh and not music_auth.token_is_expired(saved):
                self._adopt(latest, saved)
                return str(saved["access_token"])
            refresh_token = (saved or held or {}).get("refresh_token")
            if not refresh_token:
                raise AuthExpired("Not signed in to Flow Music. Run: gcreative login --service music")
            refreshed = music_auth.refresh_supabase_session(self._http, refresh_token)
            self._persist_supabase_session(refreshed)
            return str(refreshed["access_token"])

    def _adopt(self, latest: store.Profile, session_data: dict[str, Any]) -> None:
        self._supabase_session = session_data
        if self._session is not None:
            self._session.profile = latest
            self._session.client.cookies = cookie_jar(latest.cookies)

    def _access_token(self, required: bool = True) -> str | None:
        sb = self._current_supabase_session()
        if sb is None:
            if required:
                raise NotLoggedIn("Not signed in to Flow Music. Run: gcreative login --service music")
            return None
        if music_auth.token_is_expired(sb):
            if required:
                return self._refresh_music_auth()
            try:
                return self._refresh_music_auth()
            except AuthExpired:
                return None
        token = sb.get("access_token")
        if not token:
            if required:
                return self._refresh_music_auth()
            return None
        return str(token)

    def _headers(self, *, auth_required: bool, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"Origin": "https://www.flowmusic.app", "Referer": "https://www.flowmusic.app/"}
        token = self._access_token(required=auth_required)
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if extra:
            headers.update(extra)
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        auth_required: bool = True,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        files: Any = None,
        data: Any = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        url = f"{self.base_url}{_checked_path(path)}" if path.startswith("/") else path
        clean_params = self._encode_params(params) if params else None
        req_kwargs: dict[str, Any] = {}
        if clean_params:
            req_kwargs["params"] = clean_params
        if json_body is not None:
            req_kwargs["json"] = json_body
        if files is not None:
            req_kwargs["files"] = files
        if data is not None:
            req_kwargs["data"] = data
        if timeout is not None:
            req_kwargs["timeout"] = timeout

        req_headers = self._headers(auth_required=auth_required, extra=headers)
        response = self._http.request(method, url, headers=req_headers, **req_kwargs)
        if response.status_code == 401 and auth_required:
            self._refresh_music_auth()
            req_headers = self._headers(auth_required=True, extra=headers)
            response = self._http.request(method, url, headers=req_headers, **req_kwargs)
            if response.status_code == 401:
                raise RpcError(
                    f"{method.upper()} {path} refused (401) even with a fresh Flow Music login: "
                    "this account has no access to it.",
                    status=401,
                    body=response.text[:500],
                )
        if response.status_code >= 400:
            raise RpcError(
                f"{method.upper()} {path} failed ({response.status_code}): {_extract_error_message(response)}",
                status=response.status_code,
                body=response.text[:500],
            )
        return response

    @staticmethod
    def _encode_params(params: dict[str, Any]) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for key, value in params.items():
            if value is None:
                continue
            if isinstance(value, bool):
                pairs.append((key, "true" if value else "false"))
            elif isinstance(value, (list, tuple)):
                for item in value:
                    if item is not None:
                        pairs.append((key, str(item)))
            else:
                pairs.append((key, str(value)))
        return pairs

    def _json(
        self,
        method: str,
        path: str,
        *,
        auth_required: bool = True,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        files: Any = None,
        data: Any = None,
        timeout: float | None = None,
    ) -> Any:
        response = self._request(
            method,
            path,
            auth_required=auth_required,
            params=params,
            json_body=json_body,
            files=files,
            data=data,
            timeout=timeout,
        )
        if not response.text:
            return None
        try:
            return response.json()
        except ValueError:
            return response.text

    def _stream_sse(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{_checked_path(path)}"
        clean_params = self._encode_params(params) if params else None
        req_headers = self._headers(auth_required=True, extra={"Accept": "text/event-stream"})

        def _read_once(hdrs: dict[str, str]) -> tuple[int, list[dict[str, Any]], str]:
            with self._http.stream("GET", url, params=clean_params, headers=hdrs, timeout=timeout) as resp:
                if resp.status_code >= 400:
                    body = resp.read().decode("utf-8", errors="replace")
                    return resp.status_code, [], body
                return resp.status_code, parse_sse_lines(resp.iter_lines()), ""

        status, events, body = _read_once(req_headers)
        if status == 401:
            self._refresh_music_auth()
            req_headers = self._headers(auth_required=True, extra={"Accept": "text/event-stream"})
            status, events, body = _read_once(req_headers)
            if status == 401:
                raise AuthExpired("Flow Music rejected stream credentials. Run: gcreative login --service music")
        if status >= 400:
            raise RpcError(f"GET {path} stream failed ({status}): {body[:300]}", status=status, body=body[:500])
        summary = summarize_stream_events(events)
        if summary["errors"]:
            first = summary["errors"][0]
            msg = first.get("message") if isinstance(first, dict) else str(first)
            raise RpcError(f"Flow Music stream error: {msg}")
        return summary

    def _download_dir(self) -> Path:
        target = paths.downloads_dir() / "music"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def _download_binary(
        self,
        url: str,
        dest: Path,
        *,
        auth_required: bool = False,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        method: str = "GET",
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        dest.parent.mkdir(parents=True, exist_ok=True)
        if url.startswith("/"):
            response = self._request(
                method, url, auth_required=auth_required, params=params, json_body=json_body, timeout=timeout
            )
        else:
            target = httpx.URL(url)
            if target.scheme != "https":
                raise GCreativeError(f"Refusing a download over {target.scheme}: {target.host}")
            own_api = target.host == httpx.URL(self.base_url).host
            headers = self._headers(auth_required=True) if auth_required and own_api else {}
            response = self._http.request(method, url, headers=headers, params=params, json=json_body, timeout=timeout)
            if response.status_code >= 400:
                raise RpcError(
                    f"Download from {target.copy_with(query=None)} failed ({response.status_code})",
                    status=response.status_code,
                    body=response.text[:300],
                )
        dest.write_bytes(response.content)
        return {
            "path": str(dest),
            "bytes": len(response.content),
            "content_type": response.headers.get("content-type", ""),
        }

    # --- General / Health / Models ---

    def health(self) -> dict[str, Any]:
        return {
            "health": self._json("GET", "/health", auth_required=False),
            "ready": self._json("GET", "/ready", auth_required=False),
        }

    def models(self) -> list[dict[str, Any]]:
        data = self._json("GET", "/models", auth_required=True)
        return data.get("models", []) if isinstance(data, dict) else data

    def default_model(self) -> str:
        if self._default_model_cache:
            return self._default_model_cache
        try:
            models = self.models()
            for m in models:
                if m.get("is_default") and m.get("public_name"):
                    self._default_model_cache = str(m["public_name"])
                    return self._default_model_cache
            if models and models[0].get("public_name"):
                self._default_model_cache = str(models[0]["public_name"])
                return self._default_model_cache
        except GCreativeError:
            pass
        return LYRIA_4_MODEL

    # --- Account / Billing / Users / Settings ---

    def me(self) -> dict[str, Any]:
        data = self._json("GET", "/users/me", auth_required=True)
        if data is None:
            raise AuthExpired("Flow Music returned null for /users/me. Run: gcreative login --service music")
        return data

    def credits(self) -> dict[str, Any]:
        return self._json("GET", "/billing/credits", auth_required=True)

    def subscription(self) -> dict[str, Any]:
        return self._json("GET", "/billing/subscription", auth_required=True)

    def billing_summary(self, tz: str = "+00:00") -> dict[str, Any]:
        return self._json("GET", "/billing/summary", auth_required=True, params={"tz": tz})

    def user_profile(self, user_id: str) -> dict[str, Any]:
        return self._json("GET", f"/users/profile/{user_id}", auth_required=False)

    def update_profile(self, *, bio: str | None = None, cover_image_id: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if bio is not None:
            body["bio"] = bio
        if cover_image_id is not None:
            body["cover_image_id"] = cover_image_id
        return self._json("PATCH", "/users/profile", auth_required=True, json_body=body)

    def user_by_username(self, username: str) -> dict[str, Any] | None:
        return self._json("GET", f"/usernames/{username}", auth_required=False)

    def user_details(self, user_ids: list[str]) -> list[dict[str, Any]]:
        data = self._json("POST", "/users", auth_required=True, json_body={"user_ids": user_ids})
        return data.get("data", []) if isinstance(data, dict) else data

    def user_stats(self, user_ids: list[str]) -> dict[str, Any]:
        data = self._json("POST", "/users/stats", auth_required=True, json_body={"user_uids": user_ids})
        return data.get("data", data) if isinstance(data, dict) else data

    def is_following(self, user_id: str) -> dict[str, Any]:
        return self._json("GET", f"/follow/{user_id}", auth_required=True)

    def set_follow(self, user_id: str, follow: bool = True) -> dict[str, Any]:
        return self._json("POST", f"/follow/{user_id}", auth_required=True, params={"follow": follow})

    def followers(self, user_id: str, *, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        data = self._json(
            "GET", f"/followers/{user_id}", auth_required=True, params={"limit": limit, "offset": offset}
        )
        return data.get("followers", []) if isinstance(data, dict) else data

    def following(self, user_id: str, *, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        data = self._json(
            "GET", f"/following/{user_id}", auth_required=True, params={"limit": limit, "offset": offset}
        )
        return data.get("following", []) if isinstance(data, dict) else data

    def pinned_clips(self, user_id: str) -> list[dict[str, Any]]:
        data = self._json("GET", f"/users/{user_id}/clip-pins", auth_required=False)
        return data.get("pinned_clips", []) if isinstance(data, dict) else data

    def pin_clip(self, clip_id: str) -> Any:
        return self._json("POST", f"/users/clip-pin/{clip_id}", auth_required=True)

    def unpin_clip(self, clip_id: str) -> Any:
        return self._json("DELETE", f"/users/clip-pin/{clip_id}", auth_required=True)

    def reorder_pinned_clips(self, pinned_clips: list[dict[str, Any]]) -> Any:
        return self._json(
            "POST", "/users/clip-pins/reorder", auth_required=True, json_body={"pinned_clips": pinned_clips}
        )

    def settings_get(self) -> dict[str, Any]:
        endpoints = {
            "custom_instructions": "/users/settings/custom-instructions",
            "generated_memories": "/users/settings/generated-memories",
            "memories_enabled": "/users/settings/memories-enabled",
            "safe_mode": "/users/settings/safe-mode",
            "after_hours": "/users/settings/after-hours",
            "enable_watermark": "/users/settings/enable-watermark",
            "allow_model_training": "/users/settings/allow-model-training",
        }
        result: dict[str, Any] = {}
        for key, path in endpoints.items():
            try:
                result[key] = self._json("GET", path, auth_required=True)
            except RpcError as exc:
                result[key] = {"error": str(exc), "status": exc.status}
        return result

    def update_custom_instructions(self, payload: dict[str, Any]) -> Any:
        return self._json("PATCH", "/users/settings/custom-instructions", auth_required=True, json_body=payload)

    def update_safe_mode(self, enabled: bool) -> Any:
        return self._json(
            "PATCH", "/users/settings/safe-mode", auth_required=True, json_body={"safe_mode": enabled}
        )

    def update_after_hours(self, enabled: bool) -> Any:
        return self._json(
            "PATCH",
            "/users/settings/after-hours",
            auth_required=True,
            json_body={"after_hours_enabled": enabled},
        )

    def update_watermark(self, enabled: bool) -> Any:
        return self._json(
            "PATCH",
            "/users/settings/enable-watermark",
            auth_required=True,
            json_body={"enable_watermark": enabled},
        )

    def update_memories_enabled(self, enabled: bool) -> Any:
        return self._json(
            "PATCH",
            "/users/settings/memories-enabled",
            auth_required=True,
            json_body={"memories_enabled": enabled},
        )

    def persona_get(self) -> Any:
        return self._json("GET", "/mono/persona", auth_required=True)

    def persona_update(self, payload: dict[str, Any]) -> Any:
        return self._json("PATCH", "/mono/persona", auth_required=True, json_body=payload)

    def personalize_stats(self) -> dict[str, Any]:
        return self._json("GET", "/personalize/stats", auth_required=True)

    def personalize_actions(self) -> Any:
        return self._json("GET", "/personalize/actions", auth_required=True)

    def personalize_scores(self, user_ids: list[str]) -> dict[str, Any]:
        return self._json("POST", "/personalize/scores", auth_required=True, json_body={"user_ids": user_ids})

    def account_export(self) -> Any:
        return self._json("GET", "/account/export", auth_required=True)

    def account_export_download(self, export_id: str, output_path: str | Path | None = None) -> dict[str, Any]:
        link = self._json("POST", f"/account/export/{export_id}/download-link", auth_required=True)
        path = link["path"] if isinstance(link, dict) and link.get("path") else f"/account/export/{export_id}/download"
        if not path.startswith("/"):
            path = "/" + path
        dest = safety.output_file(output_path, self._download_dir() / f"account-export-{export_id}.zip")
        return self._download_binary(path, dest, auth_required=True)

    # --- Songs / Clips ---

    def song_list(
        self,
        *,
        filter: str | None = None,
        limit: int = 30,
        offset: int = 0,
        include_disliked: bool = False,
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            "/clips/auth-user",
            auth_required=True,
            params={"filter": filter, "limit": limit, "offset": offset, "include_disliked": include_disliked},
        )
        return data.get("clips", []) if isinstance(data, dict) else data

    def song_favorites(
        self, *, limit: int = 30, offset: int = 0, author: str | None = None
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            "/clips/favorites",
            auth_required=True,
            params={"limit": limit, "offset": offset, "author": author},
        )
        return data.get("clips", []) if isinstance(data, dict) else data

    def song_user(
        self, user_id: str, *, limit: int = 30, offset: int = 0, public_only: bool = True
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/clips/user/{user_id}",
            auth_required=not public_only,
            params={"limit": limit, "offset": offset, "public_only": public_only},
        )
        return data.get("clips", []) if isinstance(data, dict) else data

    def songs_get(self, clip_ids: list[str], *, public_only: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {"clip_ids": clip_ids}
        if public_only:
            body["public_only"] = True
        data = self._json("POST", "/clips", auth_required=not public_only, json_body=body)
        return data.get("clips", data) if isinstance(data, dict) else data

    def song_get(self, clip_id: str, *, public_only: bool = False) -> dict[str, Any]:
        clips = self.songs_get([clip_id], public_only=public_only)
        clip = clips.get(clip_id) if isinstance(clips, dict) else None
        if not clip:
            raise RpcError(f"Song '{clip_id}' not found.", status=404)
        return clip

    def song_update(
        self,
        clip_id: str,
        *,
        title: str | None = None,
        privacy: str | None = None,
        allow_public_use: bool | None = None,
        user_edited_lyrics: str | None = None,
        image_id: str | None = None,
        video_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if privacy is not None:
            body["privacy"] = privacy
        if allow_public_use is not None:
            body["allow_public_use"] = allow_public_use
        if user_edited_lyrics is not None:
            body["user_edited_lyrics"] = user_edited_lyrics
        if image_id is not None:
            body["image_id"] = image_id
        if video_id is not None:
            body["video_id"] = video_id
        data = self._json("PATCH", f"/clips/{clip_id}", auth_required=True, json_body=body)
        return data.get("clip", data) if isinstance(data, dict) else data

    def song_publish(self, clip_id: str, privacy: str = "public") -> dict[str, Any]:
        if privacy not in ("public", "unlisted", "private"):
            raise GCreativeError("privacy must be one of: public, unlisted, private")
        return self.song_update(clip_id, privacy=privacy)

    def song_delete(self, clip_ids: list[str]) -> Any:
        return self._json("POST", "/clips/delete", auth_required=True, json_body={"clip_ids": clip_ids})

    def song_like(self, clip_id: str, preference_state: str | None = "liked") -> Any:
        if preference_state not in ("liked", "disliked", None):
            raise GCreativeError("preference_state must be 'liked', 'disliked', or None")
        return self._json(
            "POST",
            "/v2/generations/user_clip_state_preference",
            auth_required=True,
            json_body={"clip_id": clip_id, "preference_state": preference_state},
        )

    def song_status(self, op_id: str) -> dict[str, Any]:
        return self._json("GET", f"/audio-create-song-status/{op_id}", auth_required=True)

    def song_wait(
        self, op_id: str, *, timeout: float = 300.0, poll_interval: float = 3.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            status = self.song_status(op_id)
            state = str(status.get("status", "")).lower() if isinstance(status, dict) else ""
            if state in ("completed", "complete", "succeeded", "error", "failed"):
                return status
            if time.monotonic() >= deadline:
                raise GCreativeError(f"Timed out waiting for song operation {op_id} (last status: {state}).")
            time.sleep(poll_interval)

    def song_recipes(self, clip_ids: list[str]) -> dict[str, Any]:
        data = self._json("POST", "/recipes/for-clips", auth_required=True, json_body={"clip_ids": clip_ids})
        return data.get("recipes", data) if isinstance(data, dict) else data

    def recipe_get(self, recipe_ids: list[str]) -> dict[str, Any]:
        data = self._json("POST", "/recipes", auth_required=True, json_body={"recipe_ids": recipe_ids})
        return data.get("recipes", data) if isinstance(data, dict) else data

    def recipe_create(self, recipe: dict[str, Any]) -> dict[str, Any]:
        return self._json("POST", "/recipes/create", auth_required=True, json_body={"recipe": recipe})

    def song_lineage(self, clip_id: str) -> Any:
        return self._json("GET", f"/mono/clips/{clip_id}/lineage", auth_required=True)

    def song_oembed(self, clip_id: str) -> dict[str, Any]:
        return self._json(
            "GET",
            "/oembed",
            auth_required=False,
            params={"url": f"https://www.flowmusic.app/song/{clip_id}"},
        )

    # --- Structured Tool Calls & Song Generation / Editing ---

    def _client_context(
        self,
        *,
        model_name: str | None = None,
        project_id: str | None = None,
        lyrics_id_map: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        return {
            "current_song_id": None,
            "song_queue": [],
            "project_id": project_id,
            "selected_model": model_name or self.default_model(),
            "lyrics_id_map": lyrics_id_map or {},
            "ghostwriter_version": "standard",
            "client_platform": "web",
        }

    def tool_call(
        self,
        tool_name: str,
        args: dict[str, Any],
        *,
        conversation_id: str | None = None,
        model_name: str | None = None,
        lyrics_id_map: dict[str, str] | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        call_id = str(uuid.uuid4())
        payload = {
            "conversation_id": conversation_id,
            "part": {
                "tool_name": tool_name,
                "args": args,
                "tool_call_id": call_id,
                "part_kind": "tool-call",
            },
            "client_context": self._client_context(model_name=model_name, lyrics_id_map=lyrics_id_map),
        }
        ack = self._json("POST", "/producer/tool-call", auth_required=True, json_body=payload)
        job_id = ack.get("job_id") if isinstance(ack, dict) else None
        if not wait or not job_id:
            return {
                "job_id": job_id,
                "conversation_id": (ack.get("conversation_id") if isinstance(ack, dict) else None)
                or conversation_id,
                "tool_call_id": call_id,
                "tool_name": tool_name,
            }
        streamed = self._stream_sse(f"/messages/{job_id}/stream", params={"last_id": "0"}, timeout=timeout)
        streamed["job_id"] = job_id
        streamed["tool_call_id"] = call_id
        streamed["tool_name"] = tool_name
        if not streamed.get("conversation_id") and conversation_id:
            streamed["conversation_id"] = conversation_id
        return streamed

    def song_generate(
        self,
        prompt: str,
        *,
        lyrics: str = "",
        title: str = "",
        instrumental: bool = False,
        bpm: int | None = None,
        length_s: int | None = None,
        seed: int | None = None,
        image_id: str | None = None,
        prompt_strength: float = 1.0,
        conversation_id: str | None = None,
        model_name: str | None = None,
        use_lyria: bool | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        selected_model = model_name or self.default_model()
        lyria = (selected_model == LYRIA_4_MODEL) if use_lyria is None else use_lyria

        if lyria:
            has_lyrics = not instrumental and bool(lyrics.strip())
            intent_parts = [
                prompt.strip(),
                f"{bpm} bpm" if bpm else "",
                f"length {_format_mmss(length_s)}" if length_s else "",
                "instrumental, no vocals" if instrumental else "",
            ]
            user_intent = ", ".join(p for p in intent_parts if p) or (
                "A song with these lyrics" if has_lyrics else "A new song"
            )
            plan_args: dict[str, Any] = {
                "user_intent": user_intent,
                "reference_clip_ids": [],
                "region_edits": [],
            }
            if has_lyrics:
                plan_args["lyrics"] = lyrics
            if title.strip():
                plan_args["title"] = title.strip()

            plan_res = self.tool_call(
                "lyria__write_song_plan",
                plan_args,
                conversation_id=conversation_id,
                model_name=selected_model,
                wait=True,
                timeout=timeout,
            )
            song_plan_id = plan_res.get("song_plan_id")
            if not song_plan_id:
                raise RpcError("lyria__write_song_plan did not return a song_plan_id.")
            conv_id = plan_res.get("conversation_id") or conversation_id
            gen_args: dict[str, Any] = {
                "song_plan_id": song_plan_id,
                "prompt_strength": prompt_strength,
            }
            if seed is not None:
                gen_args["seed"] = seed
            if image_id:
                gen_args["image_id"] = image_id
            gen_res = self.tool_call(
                "lyria__generate_song",
                gen_args,
                conversation_id=conv_id,
                model_name=selected_model,
                wait=wait,
                timeout=timeout,
            )
            gen_res["song_plan_id"] = song_plan_id
            if title.strip():
                for clip_id in gen_res.get("clip_ids") or []:
                    self.song_update(clip_id, title=title.strip())
            if wait:
                gen_res["operations"] = [self.song_wait(op, timeout=timeout) for op in gen_res.get("op_ids") or []]
            return gen_res

        effective_lyrics = LYRICS_INSTRUMENTAL if instrumental else lyrics
        if length_s:
            end_tag = f"[End - {_format_mmss(length_s)}]"
            effective_lyrics = f"{effective_lyrics}\n{end_tag}" if effective_lyrics else end_tag
        sound_prompt = prompt.strip()
        if bpm:
            sound_prompt = f"{sound_prompt}, {bpm} bpm" if sound_prompt else f"{bpm} bpm"
        lid = _lyrics_id(effective_lyrics)
        lyrics_map = {lid: effective_lyrics} if lid and effective_lyrics else {}
        args: dict[str, Any] = {
            "sound_prompt": sound_prompt,
            "lyrics_id": lid,
            "title": title.strip() or "Untitled",
            "seed": seed,
            "image_id": image_id,
        }
        return self.tool_call(
            "audio__create_song",
            args,
            conversation_id=conversation_id,
            model_name=selected_model,
            lyrics_id_map=lyrics_map,
            wait=wait,
            timeout=timeout,
        )

    def _song_edit_lyria(
        self,
        clip_id: str,
        *,
        user_intent: str,
        region_edits: list[dict[str, float]],
        prompt_strength: float = 1.0,
        instruction: str | None = None,
        title: str | None = None,
        seed: int | None = None,
        image_id: str | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        plan_args: dict[str, Any] = {
            "user_intent": user_intent,
            "reference_clip_ids": [clip_id],
            "region_edits": region_edits,
        }
        if title and title.strip():
            plan_args["title"] = title.strip()
        plan_res = self.tool_call(
            "lyria__write_song_plan",
            plan_args,
            conversation_id=conversation_id,
            model_name=model_name or LYRIA_4_MODEL,
            wait=True,
            timeout=timeout,
        )
        song_plan_id = plan_res.get("song_plan_id")
        if not song_plan_id:
            raise RpcError("lyria__write_song_plan did not return a song_plan_id.")
        conv_id = plan_res.get("conversation_id") or conversation_id
        gen_args: dict[str, Any] = {
            "song_plan_id": song_plan_id,
            "prompt_strength": prompt_strength,
        }
        if seed is not None:
            gen_args["seed"] = seed
        if instruction:
            gen_args["instruction"] = instruction
        if image_id:
            gen_args["image_id"] = image_id
        gen_res = self.tool_call(
            "lyria__generate_song",
            gen_args,
            conversation_id=conv_id,
            model_name=model_name or LYRIA_4_MODEL,
            wait=wait,
            timeout=timeout,
        )
        gen_res["song_plan_id"] = song_plan_id
        return gen_res

    def song_extend(
        self,
        clip_id: str,
        *,
        extend_s: float = 30.0,
        extend_from_s: float | None = None,
        instruction: str = "",
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        use_lyria: bool | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        selected_model = model_name or self.default_model()
        lyria = (selected_model == LYRIA_4_MODEL) if use_lyria is None else use_lyria
        if lyria:
            start_s = extend_from_s
            if start_s is None:
                clip = self.song_get(clip_id)
                dur = clip.get("duration", {})
                dur_val = float(dur.get("value", 0)) if isinstance(dur, dict) else float(dur or 0)
                if dur_val <= 0:
                    raise GCreativeError("Cannot extend: unknown clip duration; pass extend_from_s.")
                start_s = max(0.0, dur_val - 2.0)
            return self._song_edit_lyria(
                clip_id,
                user_intent=instruction.strip() or "Extend audio",
                region_edits=[{"start_s": start_s, "end_s": start_s + extend_s}],
                instruction=instruction.strip() or None,
                title=title or None,
                seed=seed,
                conversation_id=conversation_id,
                model_name=selected_model,
                wait=wait,
                timeout=timeout,
            )
        recipe = {
            "nodes": [
                {"node_type": "Input", "clip_id": clip_id, "input_ids": [], "output_ids": ["input"]},
                {
                    "node_type": "ExtendSection",
                    "input_ids": ["input"],
                    "output_ids": ["processing"],
                    "instruction": instruction,
                    "extend_s": extend_s,
                    "extend_from_s": extend_from_s,
                    "seed": seed,
                },
                {
                    "node_type": "Output",
                    "input_ids": ["processing"],
                    "output_ids": ["output"],
                    "title": title or "Untitled Extend",
                    "generate_image": True,
                },
            ],
            "instruction": instruction or None,
        }
        created = self.recipe_create(recipe)
        return self.tool_call(
            "audio__render_edit",
            {"recipe_id": created["recipe_id"], "title": title or "Untitled Extend", "image_id": None},
            conversation_id=conversation_id,
            model_name=selected_model,
            wait=wait,
            timeout=timeout,
        )

    def song_replace(
        self,
        clip_id: str,
        masks: list[dict[str, float]],
        *,
        instruction: str = "",
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        use_lyria: bool | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        selected_model = model_name or self.default_model()
        lyria = (selected_model == LYRIA_4_MODEL) if use_lyria is None else use_lyria
        if lyria:
            return self._song_edit_lyria(
                clip_id,
                user_intent=instruction.strip() or "Replace section",
                region_edits=[{"start_s": m["start_s"], "end_s": m["end_s"]} for m in masks],
                instruction=instruction.strip() or None,
                title=title or None,
                seed=seed,
                conversation_id=conversation_id,
                model_name=selected_model,
                wait=wait,
                timeout=timeout,
            )
        recipe = {
            "nodes": [
                {"node_type": "Input", "clip_id": clip_id, "input_ids": [], "output_ids": ["input"]},
                {
                    "node_type": "ReplaceSection",
                    "input_ids": ["input"],
                    "output_ids": ["processing"],
                    "instruction": instruction,
                    "masks": masks,
                    "seed": seed,
                },
                {
                    "node_type": "Output",
                    "input_ids": ["processing"],
                    "output_ids": ["output"],
                    "title": title or "Untitled Replace",
                    "generate_image": True,
                },
            ],
            "instruction": instruction or None,
        }
        created = self.recipe_create(recipe)
        return self.tool_call(
            "audio__render_edit",
            {"recipe_id": created["recipe_id"], "title": title or "Untitled Replace", "image_id": None},
            conversation_id=conversation_id,
            model_name=selected_model,
            wait=wait,
            timeout=timeout,
        )

    def song_cover(
        self,
        clip_id: str,
        *,
        instruction: str = "",
        strength: float = 0.5,
        title: str = "",
        seed: int | None = None,
        conversation_id: str | None = None,
        model_name: str | None = None,
        use_lyria: bool | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        selected_model = model_name or self.default_model()
        lyria = (selected_model == LYRIA_4_MODEL) if use_lyria is None else use_lyria
        if lyria:
            return self._song_edit_lyria(
                clip_id,
                user_intent=instruction.strip() or "Cover song",
                region_edits=[],
                prompt_strength=max(strength, 0.01),
                instruction=instruction.strip() or None,
                title=title or None,
                seed=seed,
                conversation_id=conversation_id,
                model_name=selected_model,
                wait=wait,
                timeout=timeout,
            )
        recipe = {
            "nodes": [
                {"node_type": "Input", "clip_id": clip_id, "input_ids": [], "output_ids": ["input"]},
                {
                    "node_type": "CoverSong",
                    "input_ids": ["input"],
                    "output_ids": ["processing"],
                    "instruction": instruction,
                    "strength": strength,
                    "seed": seed,
                },
                {
                    "node_type": "Output",
                    "input_ids": ["processing"],
                    "output_ids": ["output"],
                    "title": title or "Untitled Cover",
                    "generate_image": True,
                },
            ],
            "instruction": instruction or None,
        }
        created = self.recipe_create(recipe)
        return self.tool_call(
            "audio__render_edit",
            {"recipe_id": created["recipe_id"], "title": title or "Untitled Cover", "image_id": None},
            conversation_id=conversation_id,
            model_name=selected_model,
            wait=wait,
            timeout=timeout,
        )

    def song_trim(
        self,
        clip_id: str,
        *,
        start_s: float,
        end_s: float,
        title: str = "Trimmed",
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        args = {
            "graph": [
                {"node_type": "Input", "node_id": "input", "track_id": clip_id},
                {
                    "node_type": "Trim",
                    "node_id": "trim",
                    "input_ids": ["input"],
                    "start_s": start_s,
                    "end_s": end_s,
                },
                {"node_type": "Output", "input_ids": ["trim"]},
            ],
            "output_title": title,
        }
        return self.tool_call(
            "audio__apply_effect", args, conversation_id=conversation_id, wait=wait, timeout=timeout
        )

    def song_stems_split(
        self,
        clip_id: str,
        *,
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        return self.tool_call(
            "audio__split_stems",
            {"clip_id": clip_id},
            conversation_id=conversation_id,
            wait=wait,
            timeout=timeout,
        )

    def song_stems_download(
        self, clip_id: str, *, output_dir: str | Path | None = None
    ) -> dict[str, Any]:
        data = self._json("GET", f"/stems/clip/{clip_id}", auth_required=True, timeout=300.0)
        stems_map = data.get("stems", {}) if isinstance(data, dict) else {}
        target_dir = safety.output_dir(output_dir, self._download_dir() / f"stems-{clip_id}")
        target_dir.mkdir(parents=True, exist_ok=True)
        files: dict[str, str] = {}
        for stem_name, b64_audio in stems_map.items():
            raw = base64.b64decode(b64_audio)
            stem_path = target_dir / f"{_safe_filename(stem_name, 'stem')}.m4a"
            stem_path.write_bytes(raw)
            files[stem_name] = str(stem_path)
        return {"clip_id": clip_id, "output_dir": str(target_dir), "stems": files}

    def song_video_start(self, clip_id: str, *, preset: str = "modern") -> dict[str, Any]:
        return self._json(
            "POST", "/video/clip", auth_required=True, json_body={"clip_id": clip_id, "preset": preset}
        )

    def song_video_status(self, job_id: str) -> dict[str, Any]:
        return self._json("GET", f"/video/clip/{job_id}/status", auth_required=True)

    def song_video_wait(
        self, job_id: str, *, timeout: float = 180.0, poll_interval: float = 2.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            status = self.song_video_status(job_id)
            state = str(status.get("status", "")).lower() if isinstance(status, dict) else ""
            if state in ("complete", "completed"):
                return status
            if state in ("failed", "error"):
                raise RpcError(f"Clip video export {job_id} failed: {status}")
            if time.monotonic() >= deadline:
                raise GCreativeError(f"Timed out waiting for clip video export {job_id}.")
            time.sleep(poll_interval)

    def song_download(
        self,
        clip_id: str,
        *,
        fmt: str = "mp3",
        preset: str = "modern",
        output_path: str | Path | None = None,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        fmt = fmt.lower().lstrip(".")
        if fmt not in ("mp3", "wav", "m4a", "mp4"):
            raise GCreativeError("fmt must be one of: mp3, wav, m4a, mp4")
        dest = safety.output_file(output_path, self._download_dir() / f"{clip_id}.{fmt}")
        if fmt == "mp4":
            started = self.song_video_start(clip_id, preset=preset)
            video_url = started.get("video_url")
            if not video_url and started.get("job_id"):
                done = self.song_video_wait(started["job_id"], timeout=timeout)
                video_url = done.get("video_url")
            if not video_url:
                raise RpcError(f"Clip video export for {clip_id} returned no video_url.")
            result = self._download_binary(video_url, dest, auth_required=False, timeout=timeout)
            result.update({"clip_id": clip_id, "format": "mp4", "video_url": video_url})
            return result
        result = self._download_binary(
            f"/download/audio/{clip_id}",
            dest,
            auth_required=True,
            params={"format": fmt},
            timeout=timeout,
        )
        result.update({"clip_id": clip_id, "format": fmt})
        return result

    def song_batch_download(
        self,
        clip_ids: list[str],
        *,
        fmt: str = "m4a",
        output_path: str | Path | None = None,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        fmt = fmt.lower().lstrip(".")
        dest = safety.output_file(output_path, self._download_dir() / f"songs-{int(time.time())}.zip")
        result = self._download_binary(
            "/batch-download-clip",
            dest,
            auth_required=True,
            method="POST",
            json_body={"clip_ids": clip_ids, "format": fmt},
            timeout=timeout,
        )
        result.update({"clip_ids": clip_ids, "format": fmt})
        return result

    def song_cover_download(
        self, clip_id: str, *, output_path: str | Path | None = None, public_only: bool = False
    ) -> dict[str, Any]:
        clip = self.song_get(clip_id, public_only=public_only)
        image_url = clip.get("image_url")
        if not image_url:
            raise RpcError(f"Song '{clip_id}' has no cover image.")
        dest = safety.output_file(output_path, self._download_dir() / f"{clip_id}-cover.jpg")
        result = self._download_binary(image_url, dest, auth_required=False)
        result.update({"clip_id": clip_id, "image_url": image_url})
        return result

    # --- Lyrics & Cover Art ---

    def lyrics_generate(
        self,
        prompt: str,
        *,
        conversation_id: str | None = None,
        use_lyria: bool = True,
        timeout: float = 180.0,
    ) -> dict[str, Any]:
        if use_lyria:
            return self.tool_call(
                "lyria__write_song_plan",
                {"user_intent": prompt, "reference_clip_ids": [], "region_edits": []},
                conversation_id=conversation_id,
                model_name=LYRIA_4_MODEL,
                wait=True,
                timeout=timeout,
            )
        return self.tool_call(
            "lyrics__create",
            {"prompt": prompt},
            conversation_id=conversation_id,
            wait=True,
            timeout=timeout,
        )

    def lyrics_edit(
        self,
        lyrics: str,
        prompt: str,
        *,
        reference_clip_ids: list[str] | None = None,
        conversation_id: str | None = None,
        use_lyria: bool = True,
        timeout: float = 180.0,
    ) -> dict[str, Any]:
        if use_lyria:
            return self.tool_call(
                "lyria__write_song_plan",
                {
                    "user_intent": prompt,
                    "reference_clip_ids": reference_clip_ids or [],
                    "lyrics": lyrics,
                    "region_edits": [],
                },
                conversation_id=conversation_id,
                model_name=LYRIA_4_MODEL,
                wait=True,
                timeout=timeout,
            )
        reg = self.tool_call(
            "lyrics__register",
            {"lyrics": lyrics},
            conversation_id=conversation_id,
            wait=True,
            timeout=timeout,
        )
        lyrics_id = None
        for ret in reg.get("tool_returns", []):
            content = ret.get("content")
            if isinstance(content, dict) and content.get("lyrics_id"):
                lyrics_id = content["lyrics_id"]
                break
        if not lyrics_id:
            raise RpcError("lyrics__register did not return a lyrics_id.")
        return self.tool_call(
            "lyrics__edit",
            {"lyrics_id": lyrics_id, "prompt": prompt},
            conversation_id=reg.get("conversation_id") or conversation_id,
            wait=True,
            timeout=timeout,
        )

    def cover_generate(self, prompt: str, *, image_type: str = "clip") -> dict[str, Any]:
        return self._json(
            "POST", "/generate/image", auth_required=True, json_body={"prompt": prompt, "type": image_type}
        )

    def cover_upload(self, file_path: str | Path, *, image_type: str = "clip") -> dict[str, Any]:
        path = safety.upload_file(file_path, "image")
        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        with path.open("rb") as fh:
            return self._json(
                "POST",
                "/image/upload",
                auth_required=True,
                files={"image": (path.name, fh, mime)},
                data={"image_type": image_type},
            )

    def cover_animate_start(self, image_id: str, prompt: str) -> dict[str, Any]:
        return self._json(
            "POST", "/video/generate", auth_required=True, json_body={"image_id": image_id, "prompt": prompt}
        )

    def cover_animate_status(self, job_id: str) -> dict[str, Any]:
        return self._json("GET", f"/video/status/{job_id}", auth_required=True)

    def cover_animate_wait(
        self, job_id: str, *, timeout: float = 300.0, poll_interval: float = 3.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            status = self.cover_animate_status(job_id)
            state = str(status.get("status", "")).lower() if isinstance(status, dict) else ""
            if state in ("complete", "completed"):
                return status
            if state in ("failed", "error"):
                raise RpcError(f"Cover video generation {job_id} failed: {status}")
            if time.monotonic() >= deadline:
                raise GCreativeError(f"Timed out waiting for cover video {job_id}.")
            time.sleep(poll_interval)

    # --- Producer Chat / Sessions ---

    def chat_list(
        self, *, limit: int = 30, offset: int = 0, include_internal: bool = False
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit, "offset": offset}
        if include_internal:
            params["include_internal"] = True
        return self._json("GET", "/conversations", auth_required=True, params=params)

    def chat_get(
        self,
        conversation_id: str,
        *,
        mono: bool = False,
        limit: int | None = None,
        before: str | None = None,
    ) -> dict[str, Any]:
        if mono:
            return self._json(
                "GET",
                f"/mono/conversations/{conversation_id}",
                auth_required=True,
                params={"limit": limit, "before": before},
            )
        return self._json("GET", f"/conversations/{conversation_id}", auth_required=True)

    def chat_create(self, *, project_id: str | None = None, is_headless_space: bool = False) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if project_id is not None:
            body["project_id"] = project_id
        if is_headless_space:
            body["is_headless_space"] = True
        return self._json("POST", "/conversation/create", auth_required=True, json_body=body)

    def chat_rename(self, conversation_id: str, title: str) -> Any:
        return self._json(
            "PATCH", f"/conversations/{conversation_id}", auth_required=True, json_body={"title": title}
        )

    def chat_delete(
        self,
        conversation_id: str,
        *,
        delete_clips: bool = False,
        delete_spaces: bool = False,
        delete_music_videos: bool = False,
    ) -> Any:
        return self._json(
            "DELETE",
            f"/conversations/{conversation_id}",
            auth_required=True,
            json_body={
                "delete_clips": delete_clips,
                "delete_spaces": delete_spaces,
                "delete_music_videos": delete_music_videos,
            },
        )

    def chat_send(
        self,
        message: str,
        *,
        conversation_id: str | None = None,
        model_name: str | None = None,
        mode: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "conversation_id": conversation_id,
            "parts": [{"part_kind": "user-prompt", "content": message}],
            "client_context": self._client_context(model_name=model_name),
        }
        if model_name:
            payload["model_name"] = model_name
        if mode:
            payload["mode"] = mode
        ack = self._json("POST", "/conversation", auth_required=True, json_body=payload)
        job_id = ack.get("job_id") if isinstance(ack, dict) else None
        if not wait or not job_id:
            return {
                "job_id": job_id,
                "conversation_id": (ack.get("conversation_id") if isinstance(ack, dict) else None)
                or conversation_id,
            }
        streamed = self.chat_stream(job_id, timeout=timeout)
        streamed["job_id"] = job_id
        if not streamed.get("conversation_id") and conversation_id:
            streamed["conversation_id"] = conversation_id
        return streamed

    def chat_stream(
        self, job_id: str, *, last_id: str = "0", timeout: float = 300.0
    ) -> dict[str, Any]:
        return self._stream_sse(
            f"/messages/{job_id}/stream",
            params={"last_id": last_id, "tool_progress": True},
            timeout=timeout,
        )

    def chat_running_job(self, conversation_id: str) -> dict[str, Any]:
        return self._json("GET", f"/conversations/{conversation_id}/running-job", auth_required=True)

    def chat_stop(self, conversation_id: str, *, mono: bool = False) -> Any:
        prefix = "/mono/conversations" if mono else "/conversations"
        return self._json("POST", f"{prefix}/{conversation_id}/stop", auth_required=True)

    def chat_summary(self, conversation_id: str) -> dict[str, Any]:
        return self._json("GET", f"/conversations/{conversation_id}/summary", auth_required=True)

    def chat_transcript(self, conversation_id: str) -> Any:
        return self._json("GET", f"/conversations/{conversation_id}/transcript", auth_required=True)

    def chat_artifacts(self, conversation_id: str) -> Any:
        data = self._json("GET", f"/conversations/{conversation_id}/artifact-summary", auth_required=True)
        return data.get("data", data) if isinstance(data, dict) else data

    def chat_clip_count(self, conversation_id: str) -> dict[str, Any]:
        return self._json("GET", f"/conversations/{conversation_id}/clip_count", auth_required=True)

    def chat_lyrics(self, conversation_id: str, lyrics_ids: list[str]) -> dict[str, Any]:
        data = self._json(
            "POST",
            f"/mono/conversations/{conversation_id}/lyrics",
            auth_required=True,
            json_body={"lyrics_ids": lyrics_ids},
        )
        return data.get("lyrics", data) if isinstance(data, dict) else data

    def chat_react(self, conversation_id: str, part_id: str, emoji: str) -> Any:
        return self._json(
            "POST",
            f"/mono/conversations/{conversation_id}/reactions",
            auth_required=True,
            json_body={"part_id": part_id, "emoji": emoji},
        )

    def chat_main(self, *, create: bool = False) -> Any:
        return self._json("POST" if create else "GET", "/mono/main-chat", auth_required=True)

    # --- Playlists ---

    def playlist_list(
        self,
        *,
        user_id: str | None = None,
        favorites: bool = False,
        public_only: bool = False,
        limit: int = 30,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        uid = user_id or self.me()["id"]
        data = self._json(
            "GET",
            f"/users/{uid}/playlists",
            auth_required=not public_only,
            params={"favorites": favorites, "public": public_only, "limit": limit, "offset": offset},
        )
        return data.get("playlists", data) if isinstance(data, dict) else data

    def playlist_get(self, playlist_ids: list[str]) -> list[dict[str, Any]]:
        data = self._json(
            "GET", "/playlists", auth_required=False, params={"playlist_ids": playlist_ids}
        )
        return data.get("playlists", data) if isinstance(data, dict) else data

    def playlist_clips(
        self,
        playlist_id: str,
        *,
        limit: int = 50,
        offset: int = 0,
        resolve: bool = False,
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/playlists/{playlist_id}",
            auth_required=False,
            params={"limit": limit, "offset": offset},
        )
        entries = data.get("clips", []) if isinstance(data, dict) else data
        if not resolve or not entries:
            return entries
        ids = [e["clip_id"] for e in entries if isinstance(e, dict) and e.get("clip_id")]
        if not ids:
            return entries
        clips_map = self.songs_get(ids, public_only=not music_auth.has_session(self._session.profile.cookies) if self._session else True)
        return [{**e, "clip": clips_map.get(e.get("clip_id"))} for e in entries]

    def playlist_create(
        self, name: str, *, description: str | None = None, image_id: str | None = None
    ) -> dict[str, Any]:
        data = self._json(
            "POST",
            "/playlists",
            auth_required=True,
            json_body={"name": name, "description": description, "image_id": image_id},
        )
        return data.get("playlist", data) if isinstance(data, dict) else data

    def playlist_update(
        self,
        playlist_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        privacy: str | None = None,
        image_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if description is not None:
            body["description"] = description
        if privacy is not None:
            body["privacy"] = privacy
        if image_id is not None:
            body["image_id"] = image_id
        data = self._json("PATCH", f"/playlists/{playlist_id}", auth_required=True, json_body=body)
        return data.get("playlist", data) if isinstance(data, dict) else data

    def playlist_delete(self, playlist_id: str) -> Any:
        return self._json("DELETE", f"/playlists/{playlist_id}", auth_required=True)

    def playlist_add_clips(self, playlist_id: str, clip_ids: list[str]) -> Any:
        return self._json(
            "POST",
            "/playlists/add",
            auth_required=True,
            json_body={"playlist_id": playlist_id, "clip_ids": clip_ids},
        )

    def playlist_remove_clips(self, playlist_id: str, clip_ids: list[str]) -> Any:
        return self._json(
            "DELETE",
            f"/playlists/{playlist_id}/songs",
            auth_required=True,
            json_body={"clip_ids": clip_ids},
        )

    def playlist_reorder_clips(self, playlist_id: str, clip_ids: list[str]) -> Any:
        return self._json(
            "POST",
            "/playlists/clips/reorder",
            auth_required=True,
            json_body={"playlist_id": playlist_id, "clip_ids": clip_ids},
        )

    def playlist_reorder(self, playlist_ids: list[str]) -> Any:
        return self._json(
            "POST", "/playlists/reorder", auth_required=True, json_body={"playlist_ids": playlist_ids}
        )

    def playlist_favorite(self, playlist_id: str, set_favorite: bool = True) -> Any:
        return self._json(
            "POST",
            "/playlist/favorite",
            auth_required=True,
            json_body={"playlist_id": playlist_id, "set_favorite": set_favorite},
        )

    def playlist_following(self, *, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        data = self._json(
            "GET", "/playlists/following", auth_required=True, params={"limit": limit, "offset": offset}
        )
        return data.get("playlists", data) if isinstance(data, dict) else data

    def playlist_trending(
        self, *, period: str = "daily", limit: int = 30, offset: int = 0
    ) -> list[dict[str, Any]]:
        if period not in ("daily", "weekly", "monthly"):
            raise GCreativeError("period must be one of: daily, weekly, monthly")
        data = self._json(
            "GET",
            f"/playlists/trending/{period}",
            auth_required=True,
            params={"limit": limit, "offset": offset},
        )
        return data.get("playlists", data) if isinstance(data, dict) else data

    # --- Projects ---

    def project_list(self, *, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        data = self._json(
            "GET", "/projects", auth_required=True, params={"limit": limit, "offset": offset}
        )
        return data.get("projects", data) if isinstance(data, dict) else data

    def project_get(self, project_id: str) -> dict[str, Any]:
        data = self._json("GET", f"/projects/{project_id}", auth_required=True)
        return data.get("project", data) if isinstance(data, dict) else data

    def project_create(
        self, title: str, *, description: str = "", cover_image_id: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"title": title, "description": description}
        if cover_image_id is not None:
            body["cover_image_id"] = cover_image_id
        return self._json("POST", "/projects", auth_required=True, json_body=body)

    def project_update(
        self,
        project_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        cover_image_id: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if description is not None:
            body["description"] = description
        if cover_image_id is not None:
            body["cover_image_id"] = cover_image_id
        return self._json("PATCH", f"/projects/{project_id}", auth_required=True, json_body=body)

    def project_delete(self, project_id: str, *, delete_conversations: bool = False) -> Any:
        return self._json(
            "DELETE",
            f"/projects/{project_id}",
            auth_required=True,
            params={"delete_conversations": delete_conversations},
        )

    def project_conversations(
        self, project_id: str, *, limit: int = 30, offset: int = 0
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/projects/{project_id}/conversations",
            auth_required=True,
            params={"limit": limit, "offset": offset},
        )
        return data.get("conversations", data) if isinstance(data, dict) else data

    def project_clip_ids(self, project_id: str) -> list[str]:
        data = self._json("GET", f"/projects/{project_id}/clips/ids", auth_required=True)
        return data.get("clip_ids", data) if isinstance(data, dict) else data

    def project_add_conversations(self, project_id: str, conversation_ids: list[str]) -> Any:
        return self._json(
            "POST",
            f"/projects/{project_id}/add",
            auth_required=True,
            json_body={"conversation_ids": conversation_ids},
        )

    def project_remove_conversations(self, project_id: str, conversation_ids: list[str]) -> Any:
        return self._json(
            "DELETE",
            f"/projects/{project_id}/remove",
            auth_required=True,
            json_body={"conversation_ids": conversation_ids},
        )

    def project_reorder(self, project_ids: list[str]) -> Any:
        return self._json(
            "POST", "/projects/reorder", auth_required=True, json_body={"project_ids": project_ids}
        )

    # --- Spaces ---

    def space_list(
        self,
        *,
        user_id: str | None = None,
        filter: str | None = None,
        space_type: list[str] | None = None,
        limit: int = 30,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            "/spaces/get",
            auth_required=True,
            params={
                "user_id": user_id,
                "filter": filter,
                "space_type": space_type,
                "limit": limit,
                "offset": offset,
            },
        )
        return data.get("data", data) if isinstance(data, dict) else data

    def space_get(self, version_id: str) -> dict[str, Any]:
        data = self._json("GET", f"/space/{version_id}", auth_required=False)
        return data.get("data", data) if isinstance(data, dict) else data

    def space_metadata(self, version_id: str) -> dict[str, Any]:
        data = self._json("GET", f"/space/{version_id}/metadata", auth_required=False)
        return data.get("data", data) if isinstance(data, dict) else data

    def space_update(
        self,
        version_id: str,
        *,
        name: str | None = None,
        privacy: str | None = None,
        description: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if name is not None:
            body["name"] = name
        if privacy is not None:
            body["privacy"] = privacy
        if description is not None:
            body["description"] = description
        return self._json("PATCH", f"/space/{version_id}", auth_required=True, json_body=body)

    def space_delete(self, space_id: str) -> Any:
        return self._json("DELETE", f"/space/{space_id}", auth_required=True)

    def space_version_delete(self, version_id: str) -> Any:
        return self._json("DELETE", f"/space/version/{version_id}", auth_required=True)

    def space_favorite(self, version_id: str, set_favorite: bool = True) -> Any:
        return self._json(
            "POST",
            "/space/favorite",
            auth_required=True,
            json_body={"space_version_id": version_id, "set_favorite": set_favorite},
        )

    def space_remix_session(self, version_id: str) -> dict[str, Any]:
        return self._json(
            "POST",
            "/space/session",
            auth_required=True,
            json_body={"space_version_id": version_id, "client_context": self._client_context()},
        )

    def space_versions(self, conversation_id: str, space_ids: list[str]) -> dict[str, Any]:
        data = self._json(
            "POST",
            "/spaces/versions",
            auth_required=True,
            json_body={"conversation_id": conversation_id, "space_ids": space_ids},
        )
        return data.get("versions", data) if isinstance(data, dict) else data

    # --- Music Videos ---

    def video_list(
        self, *, user_id: str | None = None, filter: str | None = None, limit: int = 30, offset: int = 0
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            "/music-videos/get",
            auth_required=True,
            params={"user_id": user_id, "filter": filter, "limit": limit, "offset": offset},
        )
        return data.get("data", data) if isinstance(data, dict) else data

    def video_get(self, video_id: str) -> dict[str, Any]:
        data = self._json("GET", f"/music-video/get/{video_id}", auth_required=False)
        return data.get("data", data) if isinstance(data, dict) else data

    def video_status(self, video_id: str) -> dict[str, Any]:
        return self._json("GET", f"/music-video/{video_id}/status", auth_required=True)

    def video_wait(
        self, video_id: str, *, timeout: float = 600.0, poll_interval: float = 5.0
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        while True:
            status = self.video_status(video_id)
            state_obj = status.get("state") if isinstance(status, dict) else None
            state = str(state_obj.get("status", "")).lower() if isinstance(state_obj, dict) else ""
            if state in ("completed", "complete", "error", "failed") or status.get("expired"):
                return status
            if time.monotonic() >= deadline:
                raise GCreativeError(f"Timed out waiting for music video {video_id}.")
            time.sleep(poll_interval)

    def video_quota(self) -> dict[str, Any]:
        return self._json("GET", "/music-video/social-quota", auth_required=True)

    def video_create_social(
        self,
        clip_id: str,
        *,
        length_s: float = 15.0,
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        return self.tool_call(
            "video__create_social_video",
            {"clip_id": clip_id, "length_s": length_s},
            conversation_id=conversation_id,
            wait=wait,
            timeout=timeout,
        )

    def video_create_music_video(
        self,
        clip_id: str,
        *,
        user_message: str = "",
        aspect_ratio: str = "9:16",
        resolution: str = "720p",
        start_s: float = 0.0,
        duration_s: float = 30.0,
        render_lyrics: bool = True,
        conversation_id: str | None = None,
        wait: bool = True,
        timeout: float = 300.0,
    ) -> dict[str, Any]:
        args = {
            "clip_id": clip_id,
            "user_message": user_message,
            "aspect_ratio": aspect_ratio,
            "resolution": resolution,
            "start_s": start_s,
            "duration_s": duration_s,
            "render_lyrics": render_lyrics,
        }
        return self.tool_call(
            "video__create_music_video",
            args,
            conversation_id=conversation_id,
            wait=wait,
            timeout=timeout,
        )

    def video_update(self, video_id: str, *, privacy: str) -> dict[str, Any]:
        return self._json(
            "PATCH", f"/music-video/{video_id}", auth_required=True, json_body={"privacy": privacy}
        )

    def video_delete(self, video_id: str) -> Any:
        return self._json("DELETE", f"/music-video/{video_id}", auth_required=True)

    def video_favorite(self, video_id: str, set_favorite: bool = True) -> Any:
        return self._json(
            "POST",
            "/music-video/favorite",
            auth_required=True,
            json_body={"video_id": video_id, "set_favorite": set_favorite},
        )

    def video_download(self, video_id: str, *, output_path: str | Path | None = None) -> dict[str, Any]:
        video = self.video_get(video_id)
        video_url = video.get("video_url")
        if not video_url:
            raise RpcError(f"Music video '{video_id}' has no video_url.")
        dest = safety.output_file(output_path, self._download_dir() / f"video-{video_id}.mp4")
        result = self._download_binary(video_url, dest, auth_required=False)
        result.update({"video_id": video_id, "video_url": video_url})
        return result

    # --- Audio Upload & Mono Ingredient Library ---

    def audio_upload(
        self,
        file_path: str | Path,
        *,
        is_recording: bool = False,
        confirm: bool = True,
        wait_timeout: float = 180.0,
    ) -> dict[str, Any]:
        path = safety.upload_file(file_path, "audio")
        mime = mimetypes.guess_type(path.name)[0] or "audio/mpeg"
        form_data: dict[str, Any] = {"file_type": mime, "filename": path.name}
        if is_recording:
            form_data["is_recording"] = "true"
        with path.open("rb") as fh:
            uploaded = self._json(
                "POST",
                "/producer/upload-audio",
                auth_required=True,
                files={"file": (path.name, fh, mime)},
                data=form_data,
                timeout=300.0,
            )
        if not confirm or not isinstance(uploaded, dict) or not uploaded.get("clip_id"):
            return uploaded
        clip_id = uploaded["clip_id"]
        op_id = uploaded.get("operation_id")
        deadline = time.monotonic() + wait_timeout
        check: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            check = self._json(
                "GET",
                f"/producer/upload-audio/{clip_id}/upload-check-status",
                auth_required=True,
                params={"operation_id": op_id},
            )
            if isinstance(check, dict) and check.get("status") != "pending":
                break
            time.sleep(2.0)
        if not isinstance(check, dict) or check.get("status") != "complete":
            raise RpcError(f"Audio upload check did not complete for {clip_id}: {check}")
        confirmed = self._json(
            "POST",
            f"/producer/upload-audio/{clip_id}/confirm",
            auth_required=True,
            json_body={"operation_id": op_id},
        )
        return {"uploaded": uploaded, "check": check, "confirmed": confirmed}

    def audio_library_list(self, *, asset_type: str = "Sound") -> list[dict[str, Any]]:
        return self._json("GET", "/mono/library/audio", auth_required=True, params={"asset_type": asset_type})

    def audio_library_save(self, audio_clip_id: str, *, asset_type: str = "Sound") -> dict[str, Any]:
        return self._json(
            "POST",
            "/mono/library/audio",
            auth_required=True,
            json_body={"audio_clip_id": audio_clip_id, "asset_type": asset_type},
        )

    def audio_library_rename(self, item_id: str, title: str) -> dict[str, Any]:
        return self._json(
            "PATCH", f"/mono/library/audio/{item_id}", auth_required=True, json_body={"title": title}
        )

    def audio_library_trim(self, item_id: str, *, start_s: float, end_s: float) -> dict[str, Any]:
        return self._json(
            "POST",
            f"/mono/library/audio/{item_id}/trim",
            auth_required=True,
            json_body={"start_s": start_s, "end_s": end_s},
        )

    def audio_library_delete(self, item_id: str) -> Any:
        return self._json("DELETE", f"/mono/library/audio/{item_id}", auth_required=True)

    def text_library_list(self, *, asset_type: str = "Lyrics") -> list[dict[str, Any]]:
        return self._json("GET", "/mono/library/text", auth_required=True, params={"asset_type": asset_type})

    def text_library_save(self, title: str, text: str, *, asset_type: str = "Lyrics") -> dict[str, Any]:
        return self._json(
            "POST",
            "/mono/library/text",
            auth_required=True,
            json_body={"title": title, "text": text, "asset_type": asset_type},
        )

    def text_library_update(
        self, item_id: str, *, title: str | None = None, text: str | None = None
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if text is not None:
            body["text"] = text
        return self._json("PATCH", f"/mono/library/text/{item_id}", auth_required=True, json_body=body)

    def text_library_delete(self, item_id: str) -> Any:
        return self._json("DELETE", f"/mono/library/text/{item_id}", auth_required=True)

    # --- Explore / Search / Templates / After Hours / DAW Plugin ---

    def featured_clips(
        self, *, category: str = "featured", limit: int = 20, offset: int = 0
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/featured/clips/{category}",
            auth_required=False,
            params={"limit": limit, "offset": offset},
        )
        return data.get("clips", data) if isinstance(data, dict) else data

    def featured_playlists(self) -> list[dict[str, Any]]:
        data = self._json("GET", "/featured/playlists", auth_required=False)
        return data.get("playlists", data) if isinstance(data, dict) else data

    def featured_spaces(
        self, *, category: str = "featured", limit: int = 20, offset: int = 0
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/featured/spaces/{category}",
            auth_required=False,
            params={"limit": limit, "offset": offset},
        )
        return data.get("data", data) if isinstance(data, dict) else data

    def featured_videos(
        self, *, category: str = "featured", limit: int = 20, offset: int = 0
    ) -> list[dict[str, Any]]:
        data = self._json(
            "GET",
            f"/featured/videos/{category}",
            auth_required=False,
            params={"limit": limit, "offset": offset},
        )
        return data.get("data", data) if isinstance(data, dict) else data

    def suggestions(self) -> list[str]:
        data = self._json("GET", "/suggestions", auth_required=False)
        return data.get("suggestions", data) if isinstance(data, dict) else data

    def templates(self) -> list[dict[str, Any]]:
        data = self._json("GET", "/templates", auth_required=False)
        return data.get("templates", data) if isinstance(data, dict) else data

    def search_clips(
        self,
        query: str,
        *,
        limit: int = 20,
        offset: int = 0,
        fields: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        return self._json(
            "POST",
            "/search/clips",
            auth_required=True,
            json_body={
                "query": query,
                "limit": limit,
                "offset": offset,
                "fields": fields or ["title", "sound"],
            },
        )

    def search_playlists(self, query: str, *, limit: int = 20, offset: int = 0) -> list[dict[str, Any]]:
        return self._json(
            "POST",
            "/search/playlists",
            auth_required=True,
            json_body={"query": query, "limit": limit, "offset": offset},
        )

    def search_users(self, query: str) -> list[dict[str, Any]]:
        return self._json("POST", "/search/users", auth_required=True, json_body={"query": query})

    def daw_plugin_releases(self, *, channel: str = "prod") -> dict[str, Any]:
        return self._json("GET", "/daw-plugin/releases", auth_required=False, params={"channel": channel})

    def daw_plugin_download_info(self, *, version: str | None = None, channel: str = "prod") -> dict[str, Any]:
        return self._json(
            "GET", "/daw-plugin/download", auth_required=True, params={"version": version, "channel": channel}
        )

    def after_hours_sessions(
        self, *, limit: int = 30, offset: int = 0, mono: bool = True
    ) -> list[dict[str, Any]]:
        path = "/mono/after-hours/sessions" if mono else "/after-hours/sessions"
        return self._json("GET", path, auth_required=True, params={"limit": limit, "offset": offset})

    def after_hours_accept(
        self, conversation_id: str, *, accepted: bool = True, mono: bool = True
    ) -> Any:
        path = "/mono/after-hours/accept" if mono else "/after-hours/sessions/accept"
        return self._json(
            "POST", path, auth_required=True, json_body={"conversation_id": conversation_id, "accepted": accepted}
        )

    def after_hours_status(self, conversation_id: str) -> Any:
        return self._json(
            "GET", f"/after-hours/sessions/by-conversation/{conversation_id}/status", auth_required=True
        )
