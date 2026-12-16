import re
import tempfile

import httpx

from gcreative import paths
from gcreative.errors import GCreativeError

from .library import clean, resource
from .protocol import field

FIELDS = "id,name,mimeType,size,modifiedTime,shared,ownedByMe,capabilities(canEdit,canShare)"


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w-]+", value):
        raise GCreativeError("Invalid Studio Drive file ID.")
    return value


def _metadata(info):
    capabilities = info.get("capabilities", {})
    return {
        "file_id": _id(info.get("id")),
        "name": clean(info.get("name")),
        "mime": info.get("mimeType"),
        "bytes": int(info["size"]) if info.get("size") else None,
        "modified": info.get("modifiedTime"),
        "shared": info.get("shared"),
        "owner": info.get("ownedByMe"),
        "can_edit": capabilities.get("canEdit"),
        "can_share": capabilities.get("canShare"),
    }


class Drive:
    def _drive_read(self, file_id="", **params):
        path = "/" + _id(file_id) if file_id else ""
        access = field(self._call("GenerateAccessToken", ["users/me"]), 0)
        if not isinstance(access, str) or not access:
            raise GCreativeError("Drive access unavailable.")
        try:
            r = self.transport.session.request(
                "GET",
                "https://www.googleapis.com/drive/v3/files" + path,
                params=params,
                headers={"Authorization": "Bearer " + access},
                retry_auth=False,
                follow_redirects=False,
            )
            if r.status_code != 200:
                raise GCreativeError(f"Studio Drive read failed (HTTP {r.status_code}).")
            return r.content if "alt" in params else r.json()
        except (ValueError, httpx.HTTPError):
            raise GCreativeError("Studio Drive read failed.") from None

    def asset_list(self, search: str = "") -> list:
        """List files in Studio's Drive folder with optional name search. No credits."""
        folder = _id(field(self._call("GetAppFolder"), 0))
        result = []
        args = {
            "q": f"'{folder}' in parents and trashed=false",
            "fields": f"nextPageToken,files({FIELDS})",
            "pageSize": 100,
        }
        seen = set()
        while True:
            data = self._drive_read(**args)
            result.extend(
                _metadata(f)
                for f in data.get("files", [])
                if search.casefold() in f.get("name", "").casefold()
            )
            token = data.get("nextPageToken")
            if not token:
                return result
            if token in seen:
                raise GCreativeError("Repeated Drive cursor.")
            seen.add(token)
            args["pageToken"] = token

    def asset_get(self, file_id: str) -> dict:
        """Read Studio Drive file metadata and sharing state by file ID. No credits."""
        return _metadata(self._drive_read(_id(file_id), fields=FIELDS))

    def asset_download(self, file_id: str) -> dict:
        """Download a Studio Drive image, video or audio file by ID to the downloads folder. No credits."""
        info = self.asset_get(file_id)
        suffix = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "video/mp4": ".mp4",
            "audio/mpeg": ".mp3",
            "audio/wav": ".wav",
            "audio/ogg": ".ogg",
            "video/webm": ".webm",
        }.get(info["mime"])
        if not suffix:
            raise GCreativeError("Only Studio media files can be downloaded.")
        data = self._drive_read(file_id, alt="media")
        if not data or info["bytes"] is not None and len(data) != info["bytes"]:
            raise GCreativeError("Incomplete Drive media response.")
        with tempfile.NamedTemporaryFile(
            dir=paths.downloads_dir(), prefix="studio-", suffix=suffix, delete=False
        ) as out:
            out.write(data)
        return {"path": out.name, "bytes": len(data)}

    def prompt_sharing(self, prompt_id: str) -> dict:
        """Read Drive sharing, ownership and edit rights by prompt ID. No mutations or credits."""
        name = resource(prompt_id, "prompts")
        self._prompt(name)
        data = self.asset_get(name.split("/")[1])
        return {"prompt_id": name, **{k: data[k] for k in ("shared", "owner", "can_edit", "can_share")}}
