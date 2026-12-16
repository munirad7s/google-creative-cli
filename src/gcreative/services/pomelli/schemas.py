from __future__ import annotations

import base64
import re
from typing import Any

DEFAULT_HOST = "labssage-pa.clients6.google.com"
DEFAULT_SERVICE = "google.internal.labs.sage.v1.LabsSageService"
DEFAULT_ORIGIN = "https://labs.google.com"
HOME_URL = "https://labs.google.com/pomelli/"

ITEM_TYPES: dict[str, int] = {
    "campaign": 1,
    "creative": 2,
    "generated_image": 3,
    "generated_video": 4,
    "website": 5,
    "input_source": 7,
    "versioned_asset": 9,
}
ITEM_TYPE_NAMES: dict[int, str] = {v: k for k, v in ITEM_TYPES.items()}

ASPECT_RATIOS: dict[str, int] = {
    "9:16": 1,
    "4:5": 2,
    "1:1": 3,
    "16:9": 4,
    "4:1": 5,
}
ASPECT_RATIO_NAMES: dict[int, str] = {v: k for k, v in ASPECT_RATIOS.items()}

CREATIVE_FORMATS: dict[str, int] = {
    "1:1": 1,
    "9:16": 2,
    "4:5": 3,
    "16:9": 4,
    "4:1": 5,
}
CREATIVE_FORMAT_NAMES: dict[int, str] = {v: k for k, v in CREATIVE_FORMATS.items()}

UPSCALE_RESOLUTIONS: dict[str, int] = {
    "2k": 1,
    "4k": 2,
}

NARRATIVE_CATEGORIES: dict[str, int] = {
    "new_product": 1,
    "sale": 2,
    "brand_education": 3,
    "seasonal_special": 5,
}

PHOTOSHOOT_TEMPLATES: dict[str, int] = {
    "in_use": 2,
    "contextual": 3,
    "seasonal": 4,
    "studio": 5,
    "floating": 6,
    "ingredient": 8,
    "flatlay": 9,
    "amazon": 12,
}

BUSINESS_STATES: dict[int, str] = {
    0: "empty",
    1: "extracting",
    2: "ready_for_review",
    3: "failed",
    4: "reviewed",
}

ASSET_STATES: dict[int, str] = {
    0: "unspecified",
    1: "generating",
    2: "ready",
    3: "failed",
}

LIMIT_PERIODS: dict[int, str] = {
    0: "none",
    1: "daily",
    2: "monthly",
}

DNA_PROPERTY_IDS: dict[str, int] = {
    "name": 1,
    "overview": 2,
    "tagline": 3,
    "brand_values": 4,
    "visual_aesthetics": 5,
    "tone_of_voice": 6,
    "logo": 7,
    "website_url": 8,
    "fonts": 9,
    "logo_background": 10,
    "locale": 11,
    "industries": 12,
    "physical_address": 13,
    "phone_number": 14,
    "operating_hours": 15,
    "keywords": 16,
    "customer_reviews": 17,
    "social_links": 18,
    "cta_links": 19,
    "merchant_description": 20,
    "character_attributes": 21,
    "character_attributes_enabled": 22,
    "character_attributes_allow_override": 23,
    "target_markets": 24,
    "service_area": 25,
    "brand_story": 26,
}

USER_MUTATION_META = [None, None, 1]


def pb_get(arr: Any, field: int, default: Any = None) -> Any:
    if not isinstance(arr, list):
        return default
    idx = field - 1
    if idx < 0 or idx >= len(arr) or arr[idx] is None:
        return default
    return arr[idx]


def pb_msg(fields: dict[int, Any]) -> list[Any]:
    if not fields:
        return []
    max_f = max(fields)
    out: list[Any] = [None] * max_f
    for f, v in fields.items():
        if v is not None:
            out[f - 1] = v
    while out and out[-1] is None:
        out.pop()
    return out


def _decode_proto_strings(raw: bytes) -> dict[int, list[str]]:
    out: dict[int, list[str]] = {}
    i, n = 0, len(raw)

    def _varint() -> int:
        nonlocal i
        val, shift = 0, 0
        while i < n:
            b = raw[i]
            i += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                return val
            shift += 7
        return val

    while i < n:
        tag = _varint()
        field_num, wire = tag >> 3, tag & 7
        if wire == 0:
            _varint()
        elif wire == 1:
            i += 8
        elif wire == 2:
            length = _varint()
            chunk = raw[i : i + length]
            i += length
            try:
                out.setdefault(field_num, []).append(chunk.decode("utf-8"))
            except UnicodeDecodeError:
                pass
        elif wire == 5:
            i += 4
        else:
            break
    return out


def parse_bettany_config(html: str) -> dict[str, Any]:
    m = re.search(r"window\.BETTANY_CONFIG\s*=\s*'([^']+)'", html)
    if not m:
        return {}
    raw = base64.b64decode(m.group(1))
    fields = _decode_proto_strings(raw)
    out: dict[str, Any] = {"flags": []}
    if fields.get(13):
        out["host"] = fields[13][0].removeprefix("https://").rstrip("/")
    if fields.get(14):
        out["api_key"] = fields[14][0]
    if fields.get(15):
        out["origin"] = fields[15][0].rstrip("/")
    if fields.get(9):
        out["flags"] = sorted(set(fields[9]))
    if "api_key" not in out:
        text = raw.decode("latin-1")
        if hm := re.search(r"https://([a-z0-9-]+-pa\.clients6\.google\.com)", text):
            out["host"] = hm.group(1)
        if km := re.search(r"AIza[0-9A-Za-z_-]{35}", text):
            out["api_key"] = km.group(0)
        if "https://labs.google.com" in text:
            out["origin"] = "https://labs.google.com"
    return out


def parse_resource_ref(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, list) or not pb_get(raw, 1):
        return None
    return {
        "resource_id": pb_get(raw, 1),
        "mime_type": pb_get(raw, 2),
    }


def make_resource_ref(resource_id: str, mime_type: str | None = None) -> list[Any]:
    return pb_msg({1: resource_id, 2: mime_type})


def parse_account(raw: Any) -> dict[str, Any]:
    settings = pb_get(raw, 2, [])
    return {
        "account_id": pb_get(raw, 1),
        "locale": pb_get(settings, 26),
        "watermark_enabled": bool(pb_get(settings, 27)) if pb_get(settings, 27) is not None else None,
        "raw_settings": settings,
    }


def parse_limits(raw: Any) -> dict[str, Any]:
    def _entry(ok_field: int, period_field: int) -> dict[str, Any]:
        ok = pb_get(raw, ok_field)
        period = pb_get(raw, period_field, 0)
        return {
            "within_limit": bool(ok) if ok is not None else True,
            "period": LIMIT_PERIODS.get(period, str(period)),
        }

    return {
        "creative": _entry(1, 6),
        "video": _entry(2, 7),
        "image": _entry(3, 8),
        "website": _entry(4, 9),
        "raw": raw,
    }


def parse_product(raw: Any) -> dict[str, Any]:
    images = [r for x in (pb_get(raw, 6) or []) if (r := parse_resource_ref(x))]
    return {
        "product_id": pb_get(raw, 1),
        "url": pb_get(raw, 3),
        "title": pb_get(raw, 4),
        "description": pb_get(raw, 5),
        "images": images,
        "created_at": pb_get(raw, 9),
        "updated_at": pb_get(raw, 10),
    }


def parse_business(raw: Any) -> dict[str, Any]:
    if isinstance(raw, list) and len(raw) == 1 and isinstance(raw[0], list):
        raw = raw[0]
    profile = pb_get(raw, 6, [])
    colors = [pb_get(c, 1) for c in (pb_get(profile, 17) or []) if pb_get(c, 1)]
    resources = [r for x in (pb_get(profile, 24) or []) if (r := parse_resource_ref(x))]
    catalog_raw = pb_get(profile, 34, [])
    products = [parse_product(p) for p in (pb_get(catalog_raw, 1) or []) if isinstance(p, list)]
    state_code = pb_get(profile, 21, 0)
    return {
        "business_id": pb_get(raw, 1),
        "version": pb_get(raw, 3),
        "created_at": pb_get(raw, 4),
        "updated_at": pb_get(raw, 5),
        "state": BUSINESS_STATES.get(state_code, str(state_code)),
        "state_code": state_code,
        "dna": {
            "name": pb_get(profile, 1),
            "overview": pb_get(profile, 2),
            "tagline": pb_get(profile, 12),
            "brand_values": pb_get(profile, 13) or [],
            "visual_aesthetics": pb_get(profile, 14) or [],
            "tone_of_voice": pb_get(profile, 15) or [],
            "fonts": pb_get(profile, 16) or [],
            "colors": colors,
            "website_url": pb_get(profile, 18),
            "logo": parse_resource_ref(pb_get(profile, 22)),
            "logo_background": pb_get(profile, 27),
            "images": resources,
            "locale": pb_get(profile, 32),
            "phone_number": pb_get(profile, 40),
            "keywords": pb_get(profile, 42) or [],
            "merchant_description": pb_get(profile, 46),
            "service_area": pb_get(profile, 52),
            "brand_story": pb_get(profile, 53),
        },
        "catalog": {
            "state": pb_get(catalog_raw, 3),
            "products": products,
        },
    }


def parse_resource_info(raw: Any) -> list[dict[str, Any]]:
    items = pb_get(raw, 1) or []
    out = []
    for item in items:
        if not isinstance(item, list):
            continue
        out.append(
            {
                "resource_id": pb_get(item, 1),
                "mime_type": pb_get(item, 2),
                "description": pb_get(item, 3),
                "image_meta": pb_get(item, 10),
            }
        )
    return out


def parse_errors(raw_errors: Any) -> list[dict[str, Any]]:
    out = []
    for err in raw_errors or []:
        if isinstance(err, list):
            out.append({"code": pb_get(err, 6), "message": pb_get(err, 3) or pb_get(err, 1)})
    return out


def parse_still_creative(still: Any) -> dict[str, Any]:
    if not isinstance(still, list):
        return {}
    fmt = pb_get(still, 13)
    return {
        "header": pb_get(pb_get(still, 3), 1),
        "description": pb_get(pb_get(still, 4), 1),
        "call_to_action": pb_get(pb_get(still, 5), 1),
        "rendered_resource": parse_resource_ref(pb_get(still, 8)),
        "format": CREATIVE_FORMAT_NAMES.get(fmt, fmt),
        "format_code": fmt,
    }


def parse_creative_version(ver: Any) -> dict[str, Any]:
    state = pb_get(ver, 2, 0)
    still = pb_get(ver, 10)
    animated = pb_get(ver, 11)
    entry: dict[str, Any] = {
        "version_id": pb_get(ver, 1),
        "state": ASSET_STATES.get(state, str(state)),
        "state_code": state,
        "description": pb_get(ver, 3),
        "prompt": pb_get(ver, 4),
        "created_at": pb_get(ver, 5),
        "updated_at": pb_get(ver, 6),
        "errors": parse_errors(pb_get(ver, 8)),
    }
    if still:
        entry["kind"] = "still"
        entry["still"] = parse_still_creative(still)
    elif animated:
        entry["kind"] = "animated"
        entry["animated"] = {
            "rendered_resource": parse_resource_ref(pb_get(animated, 1)),
            "source_still": parse_still_creative(pb_get(animated, 5)),
        }
    return entry


def parse_versioned_asset_version(ver: Any) -> dict[str, Any]:
    state = pb_get(ver, 2, 0)
    spec = pb_get(ver, 8, [])
    kind = "unknown"
    detail: dict[str, Any] = {}
    if pb_get(spec, 1):
        kind = "video"
        vid = pb_get(spec, 1)
        ar = pb_get(vid, 2)
        if pb_get(vid, 18):
            video_type = "animation"
        elif pb_get(vid, 17):
            video_type = "spotlight"
        elif pb_get(vid, 11):
            video_type = "narrative"
        elif pb_get(vid, 12):
            video_type = "demo"
        elif pb_get(vid, 15):
            video_type = "supercut"
        else:
            video_type = "video"
        detail = {
            "video_type": video_type,
            "aspect_ratio": ASPECT_RATIO_NAMES.get(ar, ar),
            "prompt": pb_get(vid, 13),
        }
    elif pb_get(spec, 4):
        kind = "image"
        img = pb_get(spec, 4)
        ar = pb_get(img, 2)
        detail = {
            "aspect_ratio": ASPECT_RATIO_NAMES.get(ar, ar),
            "prompt": pb_get(img, 3),
            "output_resource": parse_resource_ref(pb_get(img, 1)),
        }
    elif pb_get(spec, 3):
        kind = "creative"
        cr = pb_get(spec, 3)
        detail = {
            "format": CREATIVE_FORMAT_NAMES.get(pb_get(cr, 1), pb_get(cr, 1)),
            "rendered_resource": parse_resource_ref(pb_get(cr, 7)),
            "prompt": pb_get(cr, 10),
        }
    elif pb_get(spec, 5):
        kind = "website"
        detail = {"prompt": pb_get(pb_get(spec, 5), 2)}
    return {
        "version_id": pb_get(ver, 1),
        "state": ASSET_STATES.get(state, str(state)),
        "state_code": state,
        "resource": parse_resource_ref(pb_get(ver, 3)),
        "created_at": pb_get(ver, 4),
        "updated_at": pb_get(ver, 5),
        "errors": parse_errors(pb_get(ver, 7)),
        "kind": kind,
        "detail": detail,
        "parent_version_id": pb_get(ver, 9),
    }


def parse_business_item(raw: Any) -> dict[str, Any]:
    data = pb_get(raw, 6, [])
    base: dict[str, Any] = {
        "business_id": pb_get(raw, 1),
        "item_id": pb_get(raw, 2),
        "version": pb_get(raw, 3),
        "created_at": pb_get(raw, 4),
        "updated_at": pb_get(raw, 5),
        "title": pb_get(data, 1),
    }
    if pb_get(data, 11) is not None:
        camp = pb_get(data, 11)
        base["item_type"] = "campaign"
        base["campaign"] = {
            "description": pb_get(camp, 1),
            "creative_ids": pb_get(camp, 2) or [],
            "prompt": pb_get(camp, 3),
            "status": pb_get(camp, 9),
            "anchor_creative_id": pb_get(camp, 10),
            "frames_count": len(pb_get(camp, 23) or []),
        }
    elif pb_get(data, 12) is not None:
        cr = pb_get(data, 12)
        versions = [parse_creative_version(v) for v in (pb_get(cr, 1) or []) if isinstance(v, list)]
        base["item_type"] = "creative"
        base["creative"] = {
            "versions": versions,
            "latest": versions[-1] if versions else None,
            "caption": pb_get(cr, 3),
        }
    elif pb_get(data, 13) is not None:
        img = pb_get(data, 13)
        state = pb_get(img, 3, 0)
        base["item_type"] = "generated_image"
        base["generated_image"] = {
            "resource": parse_resource_ref(pb_get(img, 1)),
            "state": ASSET_STATES.get(state, str(state)),
            "state_code": state,
            "errors": parse_errors(pb_get(img, 2)),
            "aspect_ratio": ASPECT_RATIO_NAMES.get(pb_get(img, 7), pb_get(img, 7)),
        }
    elif pb_get(data, 14) is not None:
        vid = pb_get(data, 14)
        state = pb_get(vid, 3, 0)
        base["item_type"] = "generated_video"
        base["generated_video"] = {
            "resource": parse_resource_ref(pb_get(vid, 1)),
            "state": ASSET_STATES.get(state, str(state)),
            "state_code": state,
            "errors": parse_errors(pb_get(vid, 2)),
            "aspect_ratio": ASPECT_RATIO_NAMES.get(pb_get(vid, 7), pb_get(vid, 7)),
        }
    elif pb_get(data, 15) is not None:
        web = pb_get(data, 15)
        vers = []
        for v in pb_get(web, 1) or []:
            if isinstance(v, list):
                st = pb_get(v, 2, 0)
                vers.append(
                    {
                        "version_id": pb_get(v, 1),
                        "state": ASSET_STATES.get(st, str(st)),
                        "state_code": st,
                        "errors": parse_errors(pb_get(v, 3)),
                        "created_at": pb_get(v, 4),
                        "updated_at": pb_get(v, 5),
                    }
                )
        base["item_type"] = "website"
        base["website"] = {
            "versions": vers,
            "published_version_id": pb_get(web, 2),
            "slug": pb_get(web, 3),
        }
    elif pb_get(data, 17) is not None:
        src = pb_get(data, 17)
        base["item_type"] = "input_source"
        base["input_source"] = {
            "source_id": pb_get(src, 1),
            "kind": pb_get(src, 2),
            "state": pb_get(src, 3),
            "name": pb_get(src, 5),
            "description": pb_get(src, 8),
        }
    elif pb_get(data, 19) is not None:
        va = pb_get(data, 19)
        versions = [parse_versioned_asset_version(v) for v in (pb_get(va, 2) or []) if isinstance(v, list)]
        base["item_type"] = "versioned_asset"
        base["asset"] = {
            "selected_version_id": pb_get(va, 1),
            "versions": versions,
            "latest": versions[-1] if versions else None,
        }
    else:
        base["item_type"] = "unknown"
    return base


def parse_brand_book(raw: Any) -> dict[str, Any]:
    bb = pb_get(raw, 1)
    if not isinstance(bb, list):
        return {"exists": False}
    return {
        "exists": True,
        "name": pb_get(bb, 1),
        "images": [r for x in (pb_get(bb, 3) or []) if (r := parse_resource_ref(x))],
        "overview": pb_get(bb, 6),
        "tagline": pb_get(bb, 7),
        "brand_values": pb_get(bb, 8) or [],
        "visual_aesthetics": pb_get(bb, 9) or [],
        "tone_of_voice": pb_get(bb, 10) or [],
        "colors": [pb_get(c, 1) for c in (pb_get(bb, 11) or []) if pb_get(c, 1)],
        "logo": parse_resource_ref(pb_get(bb, 12)),
        "fonts": pb_get(bb, 13) or [],
        "is_public": bool(pb_get(bb, 17)) if pb_get(bb, 17) is not None else False,
    }


def make_property_value(value: Any, *, kind: str = "string") -> list[Any]:
    if kind == "bool":
        return pb_msg({1: 1 if value else 0})
    if kind == "string":
        return pb_msg({3: str(value)})
    if kind == "string_list":
        return pb_msg({4: pb_msg({1: list(value)})})
    if kind == "resource":
        if isinstance(value, str):
            res = make_resource_ref(value)
        else:
            res = make_resource_ref(value["resource_id"], value.get("mime_type"))
        return pb_msg({5: res})
    raise ValueError(f"Unsupported property value kind: {kind}")


def make_set_business_property(prop_id: int, value_msg: list[Any]) -> list[Any]:
    return pb_msg({1: pb_msg({1: prop_id, 2: value_msg}), 50: USER_MUTATION_META})


def make_set_colors_mutation(hex_colors: list[str]) -> list[Any]:
    color_msgs = [pb_msg({1: c}) for c in hex_colors]
    return pb_msg({3: pb_msg({1: color_msgs}), 50: USER_MUTATION_META})


def make_set_active_mutation(active: bool) -> list[Any]:
    return pb_msg({27: pb_msg({1: 1 if active else 0})})


def make_extract_from_url_mutation(url: str, locale: str = "en-US") -> list[Any]:
    return pb_msg({41: pb_msg({1: url, 2: locale})})


def make_reset_profile_mutation() -> list[Any]:
    return pb_msg({5: []})


def make_mark_reviewed_mutation() -> list[Any]:
    return pb_msg({10: []})


def make_add_resources_mutation(resources: list[list[Any]]) -> list[Any]:
    return pb_msg({6: pb_msg({1: resources})})


def make_delete_resources_mutation(resource_ids: list[str]) -> list[Any]:
    return pb_msg({7: pb_msg({1: resource_ids})})


def make_generated_image_mutation(
    *,
    business_id: str,
    product_resource_id: str | None = None,
    product_mime_type: str | None = None,
    template: str | int | None = None,
    style_reference_ids: list[str] | None = None,
    style_mime_types: dict[str, str] | None = None,
    prompt: str | None = None,
    chunks: list[dict[str, Any]] | None = None,
    aspect_ratio: str = "1:1",
) -> list[Any]:
    # tN field 21 = hN: field 3 = aspect_ratio, field 6 = product template (eN), field 8 = interleaved chunks (Zza), field 9 = style ref (Vza)
    ar = ASPECT_RATIOS.get(aspect_ratio, 3)
    hn_fields: dict[int, Any] = {3: ar}
    mimes = style_mime_types or {}
    if chunks:
        chunk_msgs = []
        for idx, ch in enumerate(chunks):
            if "text" in ch:
                g_n = pb_msg({1: ch["text"]})
            elif "resource_id" in ch:
                rid = ch["resource_id"]
                g_n = pb_msg({2: make_resource_ref(rid, ch.get("mime_type") or mimes.get(rid) or "image/png")})
            else:
                continue
            chunk_msgs.append(pb_msg({1: idx if idx > 0 else None, 2: g_n}))
        hn_fields[8] = pb_msg({1: chunk_msgs})
    elif style_reference_ids and product_resource_id:
        prod = make_resource_ref(product_resource_id, product_mime_type or "image/png")
        refs = [make_resource_ref(r, mimes.get(r) or "image/png") for r in style_reference_ids]
        hn_fields[9] = pb_msg({1: prod, 2: refs, 3: business_id, 4: 0})
    elif product_resource_id is not None:
        prod = make_resource_ref(product_resource_id, product_mime_type or "image/png")
        tpl = PHOTOSHOOT_TEMPLATES.get(template, 5) if isinstance(template, str) else (template or 5)
        dn = pb_msg({1: tpl, 2: prompt or None})
        hn_fields[6] = pb_msg({1: [prod], 4: dn})
    elif prompt:
        hn_fields[8] = pb_msg({1: [pb_msg({2: pb_msg({1: prompt})})]})
    else:
        raise ValueError("Provide product_resource_id, prompt, or chunks for photoshoot/image generation.")
    return pb_msg({21: pb_msg(hn_fields)})


def make_photoshoot_asset_spec(
    *,
    product_resource_id: str | None = None,
    product_mime_type: str | None = None,
    template: str | int | None = None,
    style_reference_ids: list[str] | None = None,
    prompt: str | None = None,
    chunks: list[dict[str, Any]] | None = None,
    aspect_ratio: str = "1:1",
) -> list[Any]:
    ar = ASPECT_RATIOS.get(aspect_ratio, 3)
    wk_fields: dict[int, Any] = {2: ar}
    if chunks:
        chunk_msgs = []
        for ch in chunks:
            if "text" in ch:
                chunk_msgs.append(pb_msg({1: ch["text"]}))
            elif "resource_id" in ch:
                chunk_msgs.append(pb_msg({2: make_resource_ref(ch["resource_id"], ch.get("mime_type"))}))
        wk_fields[5] = pb_msg({1: pb_msg({1: chunk_msgs})})
    elif style_reference_ids and product_resource_id:
        prod = make_resource_ref(product_resource_id, product_mime_type)
        refs = [make_resource_ref(r) for r in style_reference_ids]
        wk_fields[6] = pb_msg({1: pb_msg({1: prod, 2: refs, 3: 0})})
    elif product_resource_id is not None:
        prod = make_resource_ref(product_resource_id, product_mime_type)
        tpl = PHOTOSHOOT_TEMPLATES.get(template, 5) if isinstance(template, str) else (template or 5)
        wk_fields[4] = pb_msg({1: pb_msg({1: [prod], 2: tpl, 3: prompt or ""})})
    elif prompt:
        wk_fields[7] = pb_msg({1: pb_msg({1: prompt})})
    else:
        raise ValueError("Provide product_resource_id, prompt, or chunks for photoshoot/image generation.")
    return pb_msg({4: pb_msg(wk_fields)})


def make_video_asset_spec(
    *,
    video_type: str,
    image_resource_ids: list[str] | None = None,
    image_mime_types: dict[str, str] | None = None,
    description: str = "",
    category: str = "brand_education",
    duration_seconds: int = 10,
    voiceover: bool = True,
    captions: bool = True,
    aspect_ratio: str | None = None,
) -> list[Any]:
    vtype = video_type.lower().strip()
    mimes = image_mime_types or {}
    refs = [make_resource_ref(r, mimes.get(r) or "image/png") for r in (image_resource_ids or [])]
    gm_fields: dict[int, Any] = {}
    if aspect_ratio and aspect_ratio in ASPECT_RATIOS:
        gm_fields[2] = ASPECT_RATIOS[aspect_ratio]

    if vtype == "animation":
        if not refs:
            raise ValueError("video_type='animation' requires at least one image_resource_id.")
        gm_fields[18] = pb_msg({1: pb_msg({1: refs[0]})})
    elif vtype == "spotlight":
        if not refs and not description:
            raise ValueError("video_type='spotlight' requires image_resource_ids or description.")
        label = category.replace("_", " ").title()
        gm_fields[17] = pb_msg({1: pb_msg({1: refs, 2: description, 3: label})})
    elif vtype == "narrative":
        cat_code = NARRATIVE_CATEGORIES.get(category.lower().replace(" ", "_"), 3)
        wl = pb_msg({2: cat_code, 3: refs, 4: 1, 5: description})
        gm_fields[11] = pb_msg({1: wl})
    elif vtype == "demo":
        if not refs:
            raise ValueError("video_type='demo' requires at least one product image_resource_id.")
        gl = pb_msg(
            {
                2: refs[0],
                3: duration_seconds * 1000,
                4: 1 if captions else 0,
                5: 1 if voiceover else 0,
            }
        )
        gm_fields[12] = pb_msg({1: gl})
    elif vtype == "supercut":
        if not refs:
            raise ValueError("video_type='supercut' requires at least one image_resource_id.")
        bl = pb_msg({1: duration_seconds, 3: 3, 4: 1 if voiceover else 0, 5: 1 if captions else 0})
        gm_fields[15] = pb_msg({1: pb_msg({1: refs, 2: bl})})
    else:
        raise ValueError(f"Unknown video_type {video_type!r}. Use: animation, spotlight, narrative, demo, supercut.")
    return pb_msg({1: pb_msg(gm_fields)})


def make_versioned_asset_create_payload(
    business_id: str,
    item_id: str,
    version_id: str,
    asset_spec: list[Any],
    title: str | None = None,
) -> list[Any]:
    # Initial CreateBusinessItem mutation: tN(field 36 = HM(field 1 = DM(field 1 = asset_spec, field 2 = version_id)))
    dm = pb_msg({1: asset_spec, 2: version_id})
    hm = pb_msg({1: dm})
    mutation = pb_msg({36: hm})
    xn = pb_msg({1: title, 19: []})
    return pb_msg({1: business_id, 2: xn, 3: item_id, 4: [mutation]})


def make_versioned_asset_edit_mutation(
    parent_version_id: str,
    new_version_id: str,
    asset_spec: list[Any],
) -> list[Any]:
    bm = pb_msg({1: parent_version_id, 2: asset_spec, 3: new_version_id})
    hm = pb_msg({2: bm})
    return pb_msg({36: hm})


def parse_agent_stream_chunks(text: str) -> list[dict[str, Any]]:
    import json

    cleaned = text.strip()
    if cleaned.startswith(")]}'"):
        cleaned = cleaned[cleaned.index("\n") + 1 :].strip()
    if not cleaned:
        return []
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        return [{"raw": cleaned}]
    # gRPC-web JSON streaming wraps chunks as [[[frame1]], [[frame2]], ...] or [[frame1, frame2]].
    frames: list[Any] = []

    def _collect(node: Any) -> None:
        if not isinstance(node, list) or not node:
            return
        if isinstance(node[0], list) and (len(node) <= 2 or all(isinstance(x, list) for x in node)):
            for child in node:
                _collect(child)
        else:
            frames.append(node)

    _collect(parsed)
    out = []
    for frame in frames:
        if not isinstance(frame, list):
            continue
        status_code = pb_get(frame, 4)
        convo = pb_get(frame, 5)
        turns = []
        if isinstance(convo, list):
            for op in pb_get(convo, 1) or []:
                if not isinstance(op, list):
                    continue
                reply = pb_get(op, 3)
                texts = pb_get(reply, 1) if isinstance(reply, list) else None
                turns.append(
                    {
                        "turn_id": pb_get(op, 1),
                        "texts": texts or [],
                        "failed": bool(pb_get(reply, 5)) if isinstance(reply, list) else False,
                    }
                )
        out.append({"turn_id": pb_get(frame, 3), "status_code": status_code, "turns": turns})
    return out
