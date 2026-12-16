import base64
import json
import re
from uuid import UUID, uuid4

from gcreative import paths
from gcreative.errors import GCreativeError
from gcreative.transport.batchexecute import decode_response

HOME = "https://flow.google.com/"
APP = "/_/AiSandboxAngularFrontend"
IMAGE_UPSCALE = {"SPrCad", "LcEY2c"}
VIDEO_RPCS = {"eb1hJf", "IJhj9c", "p0UkFb", "YhhmEf", "nprQif", "fZytfe", "MZZa6b", "jIps6"}
STATES = {1: "pending", 2: "pending", 3: "success", 4: "failed", 5: "canceled", 6: "scheduled", 7: "failed"}
TERMINAL = {"success", "failed", "canceled"}


def check(value, message):
    if not value:
        raise GCreativeError(message)


def uid(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise GCreativeError("Expected a Flow UUID.") from None


def at(obj, *path, default=None):
    for index in path:
        if not isinstance(obj, list) or index >= len(obj):
            return default
        obj = obj[index]
    return default if obj is None else obj


def project(row, summary=False):
    return {
        "project_id": at(row, 0),
        "title": at(row, 1, 0),
        "cover_media_id": at(row, 1, 4 if summary else 1),
        "updated_seconds": at(row, 1, 2, 0) if summary else None,
    }


def media(row):
    check(at(row, 0) and at(row, 1), "Unexpected Flow media record.")
    kind = "image" if at(row, 6) else "video" if at(row, 7) else "audio" if at(row, 10) else "unknown"
    code = at(row, 5, 8, 0)
    uploaded = bool(at(row, 6, 1) or at(row, 7, 4))
    state = STATES.get(code, "success" if code is None and kind in ("image", "video") else "unknown")
    width, height = at(row, 6, 2, 0), at(row, 6, 2, 1)
    orientation = resolution = None
    if kind == "video":
        orientation = {1: "portrait", 2: "landscape"}.get(at(row, 7, 0, 16))
        resolution = {1: "720p", 2: "1080p", 3: "4k", 4: "360p"}.get(at(row, 5, 6, 1, 0, 5))
    elif width and height:
        orientation = "square" if width == height else "landscape" if width > height else "portrait"
        resolution = "2k" if width * height >= 2_500_000 else "1k"
    return {
        "media_id": row[0],
        "project_id": row[1],
        "workflow_id": at(row, 2),
        "kind": kind,
        "status": state,
        "status_code": code,
        "uploaded": uploaded,
        "created_seconds": at(row, 5, 0, 0),
        "dimensions": at(row, 6, 2),
        "resolution": resolution,
        "orientation": orientation,
        "duration_seconds": at(row, 7, 1, 2, 0),
        "model": at(row, 7, 0, 12) or at(row, 6, 0, 8),
        "prompt": at(row, 6, 0, 7) or at(row, 7, 0, 7),
    }


def original(row):
    return (
        at(row, 6, 0, 13)
        or at(row, 6, 1, 3)
        or at(row, 7, 0, 8)
        or at(row, 7, 4, 2)
        or at(row, 10, 0, 3)
        or at(row, 10, 0, 5)
    )


def library(data):
    workflows = {w[0]: w for w in at(data, 1, default=[]) if w}
    assets = []
    for row in at(data, 2, default=[]):
        item = media(row)
        w = workflows.get(item["workflow_id"])
        item.update(
            title=at(w, 3, 0),
            primary=at(w, 3, 4) == row[0],
            collection_id=at(w, 1),
            character_id=at(w, 5),
            favorite=bool(at(w, 3, 3)),
            trashed=bool(at(w, 3, 2)),
        )
        assets.append(item)
    scenes = []
    for s in at(data, 4, default=[]):
        clips = [
            {
                "workflow_id": at(c, 0, 0),
                "media_id": at(c, 0, 3, 4),
                "position": at(c, 2, 0, default=0),
                "duration": at(c, 2, 1),
                "start": at(c, 2, 2),
                "end": at(c, 2, 3),
            }
            for c in at(data, 6, default=[])
            if at(c, 1) == s[0]
        ]
        scenes.append(
            {
                "scene_id": s[0],
                "title": at(s, 1),
                "collection_id": at(s, 6),
                "trashed": bool(at(s, 7, 0)),
                "favorite": bool(at(s, 7, 1)),
                "clips": sorted(clips, key=lambda x: x["position"]),
            }
        )
    entities = [
        {
            "id": at(e, 1),
            "title": at(e, 3, 1),
            "collection_id": at(e, 2),
            "trashed": bool(at(e, 3, 4)),
            "favorite": bool(at(e, 3, 3)),
            "kind": "text" if at(e, 3, 0) == 2 else "character",
            "voice_id": at(e, 3, 2, 1, 0, 1),
            "personality": at(e, 3, 2, 2),
            "workflows": [w[0] for w in at(e, 3, 2, 0, default=[]) if w],
        }
        for e in at(data, 5, default=[])
    ]
    return {
        "assets": assets,
        "scenes": scenes,
        "entities": entities,
        "collections": [
            {
                "collection_id": c[0],
                "parent_id": at(c, 1),
                "title": at(c, 2, 0),
                "favorite": bool(at(c, 2, 4)),
                "trashed": bool(at(c, 2, 2)),
            }
            for c in at(data, 0, default=[])
        ],
        "voices": [
            {"id": v[0], "name": at(v, 2), "kind": at(v, 1), "description": at(v, 3, 10, 0, 1)}
            for v in at(data, 3, default=[])
        ],
    }


def models(data, access):
    available = dict(at(access, 0, default=[]))
    out = []
    for kind, idx in [("video", 4), ("image", 5), ("audio", 7)]:
        for f in at(data, 0, idx, default=[]):
            variants = []
            for v in at(f, 1, default=[]):
                prices = {str(p[0]): at(p, 1, 0, 1) for p in at(v, 4, default=[])}
                variants.append(
                    {
                        "key": v[0],
                        "credits_by_tier": prices,
                        "seconds": at(v, 16),
                        "conditional_prices": [
                            {"conditions": p[0], "credits": at(p, 1, 1), "resolutions": at(p, 2)}
                            for p in at(v, 25, 0, default=[])
                            if p
                        ],
                    }
                )
            out.append(
                {
                    "kind": kind,
                    "name": f[0],
                    "family": at(f, 3),
                    "access": available.get(at(f, 3)),
                    "variants": variants,
                }
            )
    return out


def started(text, expected, project_id):
    try:
        envelopes = decode_response(text)
    except ValueError:
        raise GCreativeError("Invalid Flow response. Check project history before retrying.") from None
    for env in envelopes:
        if at(env, 0) != "wrb.fr" or at(env, 1) not in expected:
            continue
        rpc = env[1]
        check(at(env, 2), f"Flow rejected {rpc}. Check project history before retrying.")
        try:
            data = json.loads(env[2])
        except (ValueError, TypeError):
            raise GCreativeError("Invalid job data. Check project history before retrying.") from None
        if rpc == "SPrCad" and isinstance(at(data, 1), str) and at(data, 1):
            try:
                content = base64.b64decode(data[1], validate=True)
            except ValueError:
                raise GCreativeError("Invalid upscaled image.") from None
            suffix = (
                "jpg"
                if content.startswith(bytes.fromhex("ffd8ff"))
                else "png"
                if content.startswith(bytes.fromhex("89504e47"))
                else None
            )
            check(suffix, "Unknown upscaled image format.")
            dest = paths.downloads_dir() / f"flow-upscale-{uuid4().hex}.{suffix}"
            with dest.open("xb") as file:
                file.write(content)
            return {"project_id": project_id, "path": str(dest), "bytes": len(content), "rpc": rpc}
        if rpc in VIDEO_RPCS:
            rows = at(data, 3)
        elif rpc in IMAGE_UPSCALE or rpc == "maseQ":
            rows = [at(data, 0)]
        else:
            rows = at(data, 0)
        items = [media(r) for r in rows or [] if at(r, 1) == project_id]
        check(items, "No job ID returned. Check the project before retrying.")
        return {
            "project_id": project_id,
            "media_ids": [i["media_id"] for i in items],
            "workflow_ids": [i["workflow_id"] for i in items],
            "rpc": rpc,
        }
    raise GCreativeError("No matching Flow response. Check the project before retrying.")


def price(label, limit):
    found = re.fullmatch(r"([0-9][0-9,]*)\s+credits?", label.strip(), re.IGNORECASE)
    check(found, "Missing Flow price. Nothing submitted.")
    cost = int(found[1].replace(",", ""))
    check(0 <= cost <= limit, f"Flow quoted {cost} credits, above the {limit} credit limit.")
    return cost
