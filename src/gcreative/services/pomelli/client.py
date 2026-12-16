from __future__ import annotations

import base64
import json
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

import httpx

from gcreative import paths, safety
from gcreative.errors import GCreativeError, RpcError
from gcreative.services.pomelli import schemas as S
from gcreative.session import GoogleSession
from gcreative.transport.rpcjson import ApiaryRpc


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name).strip("_")
    return cleaned or "download"


def _ext_from_mime(mime: str | None) -> str:
    if not mime:
        return ".bin"
    base = mime.split(";")[0].strip().lower()
    mapping = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "application/pdf": ".pdf",
    }
    return mapping.get(base) or mimetypes.guess_extension(base) or ".bin"


class PomelliClient:
    def __init__(
        self,
        session: GoogleSession | None = None,
        profile: str | None = None,
        *,
        api_key: str | None = None,
        host: str | None = None,
        origin: str | None = None,
        discover_config: bool = True,
    ):
        self._owns_session = session is None
        self.session = session or GoogleSession(profile)
        self._api_key = api_key
        self._host = host
        self._origin = origin
        self._discover_config = discover_config
        self._config: dict[str, Any] | None = None
        self._rpc: ApiaryRpc | None = None
        self._account_id: str | None = None
        self._id_pool: list[str] = []

    def close(self) -> None:
        if self._owns_session:
            self.session.close()

    def __enter__(self) -> PomelliClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def discover_runtime_config(self, force: bool = False) -> dict[str, Any]:
        if self._config is not None and not force:
            return self._config
        discovered: dict[str, Any] = {}
        if self._discover_config and not self._api_key:
            try:
                resp = self.session.request("GET", S.HOME_URL)
                if resp.status_code == 200:
                    discovered = S.parse_bettany_config(resp.text)
            except (GCreativeError, httpx.HTTPError, ValueError):
                discovered = {}
        api_key = self._api_key or discovered.get("api_key")
        if not api_key:
            raise GCreativeError("Could not read Pomelli's web configuration. Check the login: gcreative status")
        self._config = {
            "host": self._host or discovered.get("host") or S.DEFAULT_HOST,
            "api_key": api_key,
            "origin": self._origin or discovered.get("origin") or S.DEFAULT_ORIGIN,
            "flags": discovered.get("flags", []),
            "discovered": bool(discovered.get("api_key")),
        }
        return self._config

    @property
    def rpc(self) -> ApiaryRpc:
        if self._rpc is None:
            cfg = self.discover_runtime_config()
            self._rpc = ApiaryRpc(
                self.session,
                cfg["host"],
                S.DEFAULT_SERVICE,
                cfg["api_key"],
                cfg["origin"],
                {"X-Goog-Encode-Response-If-Executable": "base64"},
            )
        return self._rpc

    def call_raw(self, method: str, payload: list[Any] | None = None, timeout: float | None = None) -> Any:
        return self.rpc.call(method, payload, timeout=timeout)

    def allocate_ids(self, count: int = 1) -> list[str]:
        if count < 1:
            return []
        if len(self._id_pool) < count:
            need = max(10, count - len(self._id_pool))
            raw = self.rpc.call("AllocateIds", [need])
            ids = S.pb_get(raw, 1) or []
            self._id_pool.extend(ids)
        if len(self._id_pool) < count:
            raise GCreativeError(f"AllocateIds returned fewer IDs than requested ({count}).")
        out = self._id_pool[:count]
        del self._id_pool[:count]
        return out

    def allocate_id(self) -> str:
        return self.allocate_ids(1)[0]

    # --- Account & Limits ---

    def get_account(self) -> dict[str, Any]:
        raw = self.rpc.call("GetAccount", [])
        parsed = S.parse_account(raw)
        if parsed.get("account_id"):
            self._account_id = parsed["account_id"]
        return parsed

    def account_id(self) -> str:
        if not self._account_id:
            self.get_account()
        if not self._account_id:
            raise GCreativeError("Could not determine Pomelli account_id from GetAccount.")
        return self._account_id

    def get_limits(self) -> dict[str, Any]:
        return S.parse_limits(self.rpc.call("GetLimitInfo", []))

    def get_allowed_fonts(self, search: str | None = None) -> list[str]:
        raw = self.rpc.call("GetAllowedFonts", [])
        fonts: list[str] = S.pb_get(raw, 1) or []
        if search:
            q = search.lower()
            fonts = [f for f in fonts if q in f.lower()]
        return fonts

    def update_account_settings(
        self,
        *,
        locale: str | None = None,
        watermark_enabled: bool | None = None,
    ) -> dict[str, Any]:
        fields: dict[int, Any] = {}
        mask: list[int] = []
        if locale is not None:
            fields[26] = locale
            mask.append(25)
        if watermark_enabled is not None:
            fields[27] = 1 if watermark_enabled else 0
            mask.append(26)
        if not mask:
            raise ValueError("Provide at least one setting (locale or watermark_enabled).")
        raw = self.rpc.call("UpdateAccountSettings", S.pb_msg({1: mask, 2: S.pb_msg(fields)}))
        return {"settings": S.pb_get(raw, 1)}

    # --- Businesses & Business DNA ---

    def list_businesses(self) -> list[dict[str, Any]]:
        raw = self.rpc.call("ListBusinesses", [])
        items = S.pb_get(raw, 1) or []
        return [S.parse_business(b) for b in items if isinstance(b, list)]

    def get_business(self, business_id: str | None = None, *, include_inactive: bool = True) -> dict[str, Any]:
        payload = S.pb_msg({1: business_id, 2: 1 if (business_id and include_inactive) else None})
        raw = self.rpc.call("GetBusiness", payload)
        biz = S.pb_get(raw, 1)
        if not isinstance(biz, list):
            raise GCreativeError(f"Business not found: {business_id or '(active)'}")
        return S.parse_business(biz)

    def mutate_business(self, business_id: str, mutations: list[list[Any]]) -> dict[str, Any]:
        raw = self.rpc.call("MutateBusiness", S.pb_msg({1: business_id, 2: mutations}))
        biz = S.pb_get(raw, 1)
        return S.parse_business(biz) if isinstance(biz, list) else {"raw": raw}

    def select_business(self, business_id: str, active: bool = True) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.make_set_active_mutation(active)])

    def delete_business(self, business_id: str) -> dict[str, Any]:
        self.rpc.call("DeleteBusiness", [business_id])
        return {"deleted": True, "business_id": business_id}

    def create_business(
        self,
        website_url: str,
        *,
        name: str | None = None,
        locale: str = "en-US",
        wait: bool = False,
        timeout_seconds: float = 180.0,
        poll_interval: float = 3.0,
    ) -> dict[str, Any]:
        """Create a new business by deactivating the active pointer, allocating a fresh business via GetBusiness([]), and extracting DNA from website_url."""
        prev_active_id: str | None = None
        try:
            current = self.get_business(None)
            prev_active_id = current.get("business_id")
        except GCreativeError:
            prev_active_id = None

        if prev_active_id:
            self.select_business(prev_active_id, active=False)

        fresh = self.get_business(None)
        new_id = fresh["business_id"]
        if prev_active_id and new_id == prev_active_id:
            raise GCreativeError("Pomelli returned the previous business instead of creating a new one.")

        result = self.extract_dna_from_url(new_id, website_url, locale=locale, reset=True)
        if wait:
            result = self.wait_for_business(new_id, timeout_seconds=timeout_seconds, poll_interval=poll_interval)
        if name:
            result = self.update_business_dna(new_id, name=name)
        result["previous_business_id"] = prev_active_id
        return result

    def extract_dna_from_url(
        self,
        business_id: str,
        website_url: str,
        *,
        locale: str = "en-US",
        reset: bool = False,
    ) -> dict[str, Any]:
        mutations: list[list[Any]] = []
        if reset:
            mutations.append(S.make_reset_profile_mutation())
        mutations.append(S.make_extract_from_url_mutation(website_url, locale))
        return self.mutate_business(business_id, mutations)

    def extract_dna_from_resources(
        self,
        business_id: str,
        resource_ids: list[str],
        *,
        locale: str = "en-US",
    ) -> dict[str, Any]:
        mut = S.pb_msg({30: S.pb_msg({1: resource_ids, 2: locale})})
        return self.mutate_business(business_id, [mut])

    def wait_for_business(
        self,
        business_id: str,
        *,
        timeout_seconds: float = 180.0,
        poll_interval: float = 3.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        biz = self.get_business(business_id)
        while biz.get("state_code") in (0, 1) and time.monotonic() < deadline:
            time.sleep(poll_interval)
            biz = self.get_business(business_id)
        return biz

    def update_business_dna(
        self,
        business_id: str,
        *,
        name: str | None = None,
        overview: str | None = None,
        tagline: str | None = None,
        brand_values: list[str] | None = None,
        visual_aesthetics: list[str] | None = None,
        tone_of_voice: list[str] | None = None,
        fonts: list[str] | None = None,
        colors: list[str] | None = None,
        logo_resource_id: str | None = None,
        logo_mime_type: str | None = None,
        logo_background: str | None = None,
        website_url: str | None = None,
        locale: str | None = None,
        phone_number: str | None = None,
        keywords: list[str] | None = None,
        merchant_description: str | None = None,
        service_area: str | None = None,
        brand_story: str | None = None,
        add_image_resource_ids: list[str] | None = None,
        remove_image_resource_ids: list[str] | None = None,
        mark_reviewed: bool = False,
    ) -> dict[str, Any]:
        mutations: list[list[Any]] = []
        str_fields = {
            "name": name,
            "overview": overview,
            "tagline": tagline,
            "logo_background": logo_background,
            "website_url": website_url,
            "locale": locale,
            "phone_number": phone_number,
            "merchant_description": merchant_description,
            "service_area": service_area,
            "brand_story": brand_story,
        }
        for key, val in str_fields.items():
            if val is not None:
                mutations.append(
                    S.make_set_business_property(
                        S.DNA_PROPERTY_IDS[key],
                        S.make_property_value(val, kind="string"),
                    )
                )

        list_fields = {
            "brand_values": brand_values,
            "visual_aesthetics": visual_aesthetics,
            "tone_of_voice": tone_of_voice,
            "fonts": fonts,
            "keywords": keywords,
        }
        for key, val in list_fields.items():
            if val is not None:
                mutations.append(
                    S.make_set_business_property(
                        S.DNA_PROPERTY_IDS[key],
                        S.make_property_value(val, kind="string_list"),
                    )
                )

        if logo_resource_id is not None:
            mutations.append(
                S.make_set_business_property(
                    S.DNA_PROPERTY_IDS["logo"],
                    S.make_property_value(
                        {"resource_id": logo_resource_id, "mime_type": logo_mime_type},
                        kind="resource",
                    ),
                )
            )
        if colors is not None:
            mutations.append(S.make_set_colors_mutation(colors))
        if add_image_resource_ids:
            refs = [S.make_resource_ref(r) for r in add_image_resource_ids]
            mutations.append(S.make_add_resources_mutation(refs))
            mutations.append(S.pb_msg({8: S.pb_msg({1: add_image_resource_ids})}))
        if remove_image_resource_ids:
            mutations.append(S.make_delete_resources_mutation(remove_image_resource_ids))
        if mark_reviewed:
            mutations.append(S.make_mark_reviewed_mutation())
        if not mutations:
            raise ValueError("No Business DNA fields provided to update.")
        return self.mutate_business(business_id, mutations)

    def infer_character_attributes(self, business_id: str) -> dict[str, Any]:
        raw = self.rpc.call("InferCharacterAttributes", [business_id])
        return {"attributes": S.pb_get(raw, 1), "raw": raw}

    # --- Catalog / Products ---

    def list_catalog_products(self, business_id: str) -> list[dict[str, Any]]:
        biz = self.get_business(business_id)
        return biz.get("catalog", {}).get("products", [])

    def extract_product_from_url(self, url: str) -> dict[str, Any]:
        raw = self.rpc.call("ExtractProductFromUrl", [url], timeout=90)
        failed = bool(S.pb_get(raw, 2))
        prod = S.pb_get(raw, 1)
        return {
            "failed": failed,
            "errors": S.parse_errors(S.pb_get(raw, 3)),
            "product": S.parse_product(prod) if isinstance(prod, list) else None,
            "raw_product": prod,
        }

    def add_catalog_product(
        self,
        business_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        url: str | None = None,
        image_resource_ids: list[str] | None = None,
        extract_from_url: str | None = None,
    ) -> dict[str, Any]:
        if extract_from_url:
            extracted = self.extract_product_from_url(extract_from_url)
            if extracted["failed"] or not extracted["raw_product"]:
                raise GCreativeError(f"Failed to extract product from {extract_from_url}: {extracted['errors']}")
            prod_msg = list(extracted["raw_product"])
            if not S.pb_get(prod_msg, 1):
                prod_msg[0] = self.allocate_id()
            if title:
                while len(prod_msg) < 4:
                    prod_msg.append(None)
                prod_msg[3] = title
        else:
            if not title:
                raise ValueError("Provide either title or extract_from_url.")
            pid = self.allocate_id()
            refs = [S.make_resource_ref(r) for r in (image_resource_ids or [])]
            prod_msg = S.pb_msg({1: pid, 3: url, 4: title, 5: description or "", 6: refs or None})
        mut = S.pb_msg({14: S.pb_msg({1: prod_msg})})
        return self.mutate_business(business_id, [mut])

    def update_catalog_product(
        self,
        business_id: str,
        product_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        url: str | None = None,
        add_image_resource_ids: list[str] | None = None,
        remove_image_resource_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        mutations: list[list[Any]] = []
        for prop_code, val in ((1, title), (2, description), (3, url)):
            if val is not None:
                mutations.append(
                    S.pb_msg(
                        {
                            20: S.pb_msg({1: product_id, 2: prop_code, 3: S.make_property_value(val, kind="string")}),
                            50: S.USER_MUTATION_META,
                        }
                    )
                )
        if add_image_resource_ids:
            refs = [S.make_resource_ref(r) for r in add_image_resource_ids]
            mutations.append(S.pb_msg({16: S.pb_msg({1: product_id, 2: refs})}))
        if remove_image_resource_ids:
            mutations.append(S.pb_msg({17: S.pb_msg({1: product_id, 2: remove_image_resource_ids})}))
        if not mutations:
            raise ValueError("Provide at least one product field to update.")
        return self.mutate_business(business_id, mutations)

    def delete_catalog_product(self, business_id: str, product_id: str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({15: S.pb_msg({1: product_id})})])

    def generate_catalog(self, business_id: str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({22: []})])

    # --- Generic Business Items ---

    def list_items(
        self,
        business_id: str,
        item_type: str | int = "campaign",
        *,
        page_size: int = 100,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        type_code = S.ITEM_TYPES[item_type] if isinstance(item_type, str) else int(item_type)
        raw = self.rpc.call("ListBusinessItems", S.pb_msg({1: business_id, 3: page_size, 4: page_token, 5: type_code}))
        items = [S.parse_business_item(x) for x in (S.pb_get(raw, 1) or []) if isinstance(x, list)]
        return {"items": items, "next_page_token": S.pb_get(raw, 2)}

    def get_items(self, business_id: str, item_ids: list[str]) -> list[dict[str, Any]]:
        if not item_ids:
            return []
        raw = self.rpc.call("GetBusinessItems", [business_id, item_ids])
        return [S.parse_business_item(x) for x in (S.pb_get(raw, 1) or []) if isinstance(x, list)]

    def get_item_raw(self, business_id: str, item_id: str) -> list[Any]:
        raw = self.rpc.call("GetBusinessItems", [business_id, [item_id]])
        items = S.pb_get(raw, 1) or []
        if not items:
            raise GCreativeError(f"Business item not found: {item_id}")
        return items[0]

    def mutate_item(self, business_id: str, item_id: str, mutations: list[list[Any]]) -> dict[str, Any]:
        raw = self.rpc.call("MutateBusinessItem", S.pb_msg({1: business_id, 2: item_id, 3: mutations}))
        item = S.pb_get(raw, 1)
        return S.parse_business_item(item) if isinstance(item, list) else {"raw": raw}

    def delete_item(self, business_id: str, item_id: str) -> dict[str, Any]:
        self.rpc.call("DeleteBusinessItem", [business_id, item_id])
        return {"deleted": True, "business_id": business_id, "item_id": item_id}

    # --- Campaigns ---

    def list_campaigns(self, business_id: str, *, page_size: int = 100) -> list[dict[str, Any]]:
        return self.list_items(business_id, "campaign", page_size=page_size)["items"]

    def get_campaign(self, business_id: str, campaign_id: str, *, include_creatives: bool = True) -> dict[str, Any]:
        items = self.get_items(business_id, [campaign_id])
        if not items:
            raise GCreativeError(f"Campaign not found: {campaign_id}")
        camp = items[0]
        if include_creatives:
            cids = camp.get("campaign", {}).get("creative_ids") or []
            camp["creatives"] = self.get_items(business_id, cids) if cids else []
        return camp

    def suggest_campaigns(self, business_id: str, count: int = 3) -> list[dict[str, Any]]:
        ids = self.allocate_ids(count)
        raw = self.rpc.call("GenerateCampaignSuggestions", S.pb_msg({1: business_id, 2: count, 3: ids}), timeout=120)
        ideas = S.pb_get(raw, 1) or []
        return [
            {
                "title": S.pb_get(i, 1) or S.pb_get(i, 11),
                "campaign_id": S.pb_get(i, 3),
                "description": S.pb_get(i, 12),
                "goal": S.pb_get(i, 13),
                "raw_idea": i,
            }
            for i in ideas
            if isinstance(i, list)
        ]

    def generate_campaign_ideas(
        self,
        business_id: str,
        prompt: str,
        *,
        count: int = 1,
        format: str = "1:1",
        image_resource_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        fmt_code = S.CREATIVE_FORMATS.get(format, 1)
        refs = [S.make_resource_ref(r) for r in (image_resource_ids or [])]
        params = S.pb_msg({1: prompt, 3: refs or None, 4: fmt_code})
        ids = self.allocate_ids(count)
        payload = S.pb_msg({1: business_id, 2: count, 5: ids, 6: params})
        raw = self.rpc.call("GenerateCampaignIdeas", payload, timeout=120)
        ideas = S.pb_get(raw, 1) or []
        return [
            {
                "title": S.pb_get(i, 1) or S.pb_get(i, 11),
                "campaign_id": S.pb_get(i, 3),
                "description": S.pb_get(i, 12),
                "goal": S.pb_get(i, 13),
                "raw_idea": i,
            }
            for i in ideas
            if isinstance(i, list)
        ]

    def create_campaign(
        self,
        business_id: str,
        prompt: str,
        *,
        title: str | None = None,
        format: str = "1:1",
        image_resource_ids: list[str] | None = None,
        max_creatives: int | None = None,
        raw_idea: list[Any] | None = None,
    ) -> dict[str, Any]:
        """Generate a campaign and kick off creative rendering; returns campaign_id and creative_ids immediately."""
        if raw_idea is None:
            ideas = self.generate_campaign_ideas(
                business_id,
                prompt,
                count=1,
                format=format,
                image_resource_ids=image_resource_ids,
            )
            if not ideas:
                raise GCreativeError("GenerateCampaignIdeas returned no campaign ideas.")
            raw_idea = ideas[0]["raw_idea"]
            idea_title = title or ideas[0].get("title") or prompt[:60]
        else:
            idea_title = title or S.pb_get(raw_idea, 1) or prompt[:60]

        gen_raw = self.rpc.call("GenerateCampaign", S.pb_msg({1: business_id, 2: raw_idea}), timeout=120)
        if S.pb_get(gen_raw, 4):
            raise GCreativeError(f"GenerateCampaign failed: {S.parse_errors(S.pb_get(gen_raw, 5))}")
        camp_proto = S.pb_get(gen_raw, 2)
        if not isinstance(camp_proto, list):
            raise GCreativeError("GenerateCampaign returned no campaign object.")

        campaign_id = S.pb_get(gen_raw, 1) or self.allocate_id()
        camp_copy = list(camp_proto)
        while len(camp_copy) < 9:
            camp_copy.append(None)
        camp_copy[8] = 3

        create_payload = S.pb_msg({1: business_id, 2: S.pb_msg({1: idea_title, 11: camp_copy}), 3: campaign_id})
        created = self.rpc.call("CreateBusinessItem", create_payload)
        created_item = S.parse_business_item(S.pb_get(created, 1))

        frames = S.pb_get(camp_proto, 23) or []
        if max_creatives is not None:
            frames = frames[:max_creatives]

        creative_ids: list[str] = []
        for frame in frames:
            cid = self._create_creative_from_frame(business_id, campaign_id, frame)
            if cid:
                creative_ids.append(cid)

        return {
            "business_id": business_id,
            "campaign_id": campaign_id,
            "title": idea_title,
            "creative_ids": creative_ids,
            "campaign": created_item,
        }

    def _create_creative_from_frame(
        self,
        business_id: str,
        campaign_id: str,
        frame: list[Any],
    ) -> str | None:
        creative_id = self.allocate_id()
        self.mutate_item(business_id, campaign_id, [S.pb_msg({6: S.pb_msg({1: [creative_id]})})])
        idea_raw = self.rpc.call(
            "GenerateCreativeIdeaFromCreativeFrame",
            S.pb_msg({1: business_id, 2: campaign_id, 3: creative_id, 4: frame}),
            timeout=120,
        )
        idea = S.pb_get(idea_raw, 1)
        if not isinstance(idea, list):
            return None
        cr_title = S.pb_get(idea, 1) or "Creative"
        ver_proto = S.pb_get(idea, 2)
        if not isinstance(ver_proto, list):
            return None
        ver_id = self.allocate_id()
        ver_copy = list(ver_proto)
        if not ver_copy:
            ver_copy = [ver_id]
        else:
            ver_copy[0] = ver_id
        xn = S.pb_msg({1: cr_title, 12: S.pb_msg({1: [ver_copy]})})
        self.rpc.call("CreateBusinessItem", S.pb_msg({1: business_id, 2: xn, 3: creative_id}))
        # Trigger rendering of the creative version (tN field 10 = MM(version_id))
        self.mutate_item(business_id, creative_id, [S.pb_msg({10: S.pb_msg({1: ver_id})})])
        return creative_id

    def rename_campaign(self, business_id: str, campaign_id: str, title: str) -> dict[str, Any]:
        mut = S.pb_msg({1: S.pb_msg({1: 1, 2: S.make_property_value(title, kind="string")})})
        return self.mutate_item(business_id, campaign_id, [mut])

    def delete_campaign(self, business_id: str, campaign_id: str) -> dict[str, Any]:
        return self.delete_item(business_id, campaign_id)

    def wait_for_campaign(
        self,
        business_id: str,
        campaign_id: str,
        *,
        timeout_seconds: float = 240.0,
        poll_interval: float = 4.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        camp = self.get_campaign(business_id, campaign_id, include_creatives=True)
        while time.monotonic() < deadline:
            creatives = camp.get("creatives") or []
            if creatives and all(
                (c.get("creative", {}).get("latest") or {}).get("state_code") in (2, 3) for c in creatives
            ):
                return camp
            time.sleep(poll_interval)
            camp = self.get_campaign(business_id, campaign_id, include_creatives=True)
        return camp

    # --- Creatives ---

    def list_creatives(
        self,
        business_id: str,
        *,
        campaign_id: str | None = None,
        page_size: int = 100,
    ) -> list[dict[str, Any]]:
        if campaign_id:
            return self.get_campaign(business_id, campaign_id, include_creatives=True).get("creatives", [])
        return self.list_items(business_id, "creative", page_size=page_size)["items"]

    def get_creative(self, business_id: str, creative_id: str) -> dict[str, Any]:
        items = self.get_items(business_id, [creative_id])
        if not items:
            raise GCreativeError(f"Creative not found: {creative_id}")
        return items[0]

    def generate_creatives(
        self,
        business_id: str,
        campaign_id: str,
        *,
        count: int = 1,
        format: str = "1:1",
    ) -> dict[str, Any]:
        """Generate additional creative(s) inside an existing campaign; returns creative_ids immediately."""
        fmt_code = S.CREATIVE_FORMATS.get(format, 1)
        creative_ids = self.allocate_ids(count)
        self.mutate_item(business_id, campaign_id, [S.pb_msg({6: S.pb_msg({1: creative_ids})})])
        params = S.pb_msg({5: fmt_code})
        raw = self.rpc.call(
            "GenerateCreativeIdeas",
            S.pb_msg({1: business_id, 2: campaign_id, 3: count, 5: creative_ids, 6: params}),
            timeout=120,
        )
        ideas = S.pb_get(raw, 1) or []
        created_ids: list[str] = []
        for idx, idea in enumerate(ideas):
            if not isinstance(idea, list):
                continue
            cid = S.pb_get(idea, 3) or creative_ids[idx]
            cr_title = S.pb_get(idea, 1) or "Creative"
            ver_proto = S.pb_get(idea, 2)
            if not isinstance(ver_proto, list):
                continue
            ver_id = self.allocate_id()
            ver_copy = list(ver_proto)
            ver_copy[0] = ver_id
            xn = S.pb_msg({1: cr_title, 12: S.pb_msg({1: [ver_copy]})})
            self.rpc.call("CreateBusinessItem", S.pb_msg({1: business_id, 2: xn, 3: cid}))
            self.mutate_item(business_id, cid, [S.pb_msg({10: S.pb_msg({1: ver_id})})])
            created_ids.append(cid)
        return {"business_id": business_id, "campaign_id": campaign_id, "creative_ids": created_ids}

    def edit_creative_copy(
        self,
        business_id: str,
        creative_id: str,
        *,
        version_id: str | None = None,
        header: str | None = None,
        description: str | None = None,
        call_to_action: str | None = None,
        image_resource_id: str | None = None,
    ) -> dict[str, Any]:
        raw_item = self.get_item_raw(business_id, creative_id)
        versions = S.pb_get(S.pb_get(S.pb_get(raw_item, 6), 12), 1) or []
        if not versions:
            raise GCreativeError(f"Creative {creative_id} has no versions.")
        target = None
        if version_id:
            for v in versions:
                if S.pb_get(v, 1) == version_id:
                    target = v
                    break
        else:
            target = versions[-1]
        if target is None:
            raise GCreativeError(f"Version {version_id} not found on creative {creative_id}.")
        ver_id = S.pb_get(target, 1)
        still = S.pb_get(target, 10)
        if not isinstance(still, list):
            raise GCreativeError(f"Creative {creative_id} version {ver_id} is not a still creative.")

        still_fields: dict[int, Any] = {}
        mask: list[int] = []
        if image_resource_id is not None:
            still_fields[1] = S.pb_msg({1: S.make_resource_ref(image_resource_id)})
            mask.append(1)
        if header is not None:
            existing = list(S.pb_get(still, 3) or [None])
            existing[0] = header
            still_fields[3] = existing
            mask.append(3)
        if description is not None:
            existing = list(S.pb_get(still, 4) or [None])
            existing[0] = description
            still_fields[4] = existing
            mask.append(4)
        if call_to_action is not None:
            existing = list(S.pb_get(still, 5) or [None])
            existing[0] = call_to_action
            still_fields[5] = existing
            mask.append(10)
        if not mask:
            raise ValueError("Provide at least one of header, description, call_to_action, or image_resource_id.")

        # UpdateStillCreative (tN field 3 = Uza(1=version_id, 2=PI, 3=property_mask))
        mut = S.pb_msg({3: S.pb_msg({1: ver_id, 2: S.pb_msg(still_fields), 3: mask})})
        return self.mutate_item(business_id, creative_id, [mut])

    def generate_text_overlays(
        self,
        business_id: str,
        *,
        campaign_id: str,
        creative_id: str,
        prompt: str,
    ) -> dict[str, Any]:
        raw = self.rpc.call(
            "GenerateTextOverlays",
            S.pb_msg({1: business_id, 3: campaign_id, 4: creative_id, 5: prompt}),
            timeout=90,
        )
        return {
            "header": S.pb_get(S.pb_get(raw, 3), 1),
            "description": S.pb_get(S.pb_get(raw, 4), 1),
            "call_to_action": S.pb_get(S.pb_get(raw, 5), 1),
        }

    def generate_caption(
        self,
        business_id: str,
        *,
        creative_id: str | None = None,
        campaign_id: str | None = None,
        resource_id: str | None = None,
        previous_caption: str | None = None,
    ) -> dict[str, Any]:
        fields: dict[int, Any] = {1: business_id, 8: previous_caption}
        if campaign_id and creative_id:
            fields[6] = S.pb_msg({1: campaign_id, 2: creative_id})
        elif resource_id:
            fields[7] = S.pb_msg({1: resource_id})
        else:
            raise ValueError("Provide either (campaign_id and creative_id) or resource_id.")
        raw = self.rpc.call("GenerateCaption", S.pb_msg(fields), timeout=90)
        return {
            "caption": S.pb_get(raw, 1),
            "errors": S.parse_errors(S.pb_get(raw, 2)),
        }

    def get_creative_layout(
        self,
        business_id: str,
        creative_id: str,
        *,
        version_id: str | None = None,
    ) -> dict[str, Any]:
        raw_item = self.get_item_raw(business_id, creative_id)
        versions = S.pb_get(S.pb_get(S.pb_get(raw_item, 6), 12), 1) or []
        target = versions[-1] if (versions and not version_id) else next(
            (v for v in versions if S.pb_get(v, 1) == version_id), None
        )
        if not target or not isinstance(S.pb_get(target, 10), list):
            raise GCreativeError("Still creative version not found.")
        still = S.pb_get(target, 10)
        raw = self.rpc.call(
            "GetStillCreativeEditableLayout",
            S.pb_msg({1: business_id, 2: creative_id, 4: still}),
            timeout=90,
        )
        return {"layout": S.pb_get(raw, 1), "raw": raw}

    def animate_creative(
        self,
        business_id: str,
        campaign_id: str,
        creative_id: str,
        *,
        version_id: str | None = None,
        title: str | None = None,
        with_audio: bool = False,
    ) -> dict[str, Any]:
        """Animate an existing still creative into a new animated creative inside the campaign."""
        raw_item = self.get_item_raw(business_id, creative_id)
        versions = S.pb_get(S.pb_get(S.pb_get(raw_item, 6), 12), 1) or []
        target = versions[-1] if (versions and not version_id) else next(
            (v for v in versions if S.pb_get(v, 1) == version_id), None
        )
        if not target or not isinstance(S.pb_get(target, 10), list):
            raise GCreativeError("Still creative version not found.")
        still = S.pb_get(target, 10)
        new_cid, new_vid = self.allocate_ids(2)
        self.mutate_item(business_id, campaign_id, [S.pb_msg({6: S.pb_msg({1: [new_cid]})})])
        si = S.pb_msg({5: still, 7: 1 if with_audio else 0})
        vi = S.pb_msg({1: new_vid, 11: si})
        cr_title = title or f"{S.pb_get(S.pb_get(raw_item, 6), 1) or 'Creative'} (Animated)"
        xn = S.pb_msg({1: cr_title, 12: S.pb_msg({1: [vi]})})
        self.rpc.call("CreateBusinessItem", S.pb_msg({1: business_id, 2: xn, 3: new_cid}))
        self.mutate_item(business_id, new_cid, [S.pb_msg({15: S.pb_msg({1: new_vid})})])
        return {"business_id": business_id, "campaign_id": campaign_id, "creative_id": new_cid, "version_id": new_vid}

    def delete_creative(
        self,
        business_id: str,
        creative_id: str,
        *,
        campaign_id: str | None = None,
    ) -> dict[str, Any]:
        if campaign_id:
            self.mutate_item(business_id, campaign_id, [S.pb_msg({7: S.pb_msg({1: [creative_id]})})])
        return self.delete_item(business_id, creative_id)

    def wait_for_creative(
        self,
        business_id: str,
        creative_id: str,
        *,
        timeout_seconds: float = 240.0,
        poll_interval: float = 4.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        cr = self.get_creative(business_id, creative_id)
        while time.monotonic() < deadline:
            latest = (cr.get("creative") or {}).get("latest") or {}
            if latest.get("state_code") in (2, 3):
                return cr
            time.sleep(poll_interval)
            cr = self.get_creative(business_id, creative_id)
        return cr

    # --- Photoshoot, Promo Videos & Versioned Assets (Asset Studio) ---

    def get_photoshoot_suggestions(self, resource_ids: list[str]) -> dict[str, Any]:
        raw = self.rpc.call("GetPhotoshootSuggestions", S.pb_msg({1: resource_ids}))
        return {"category_code": S.pb_get(raw, 1, 0), "raw": raw}

    def _resolve_mime_types(self, resource_ids: list[str]) -> dict[str, str]:
        if not resource_ids:
            return {}
        try:
            infos = self.get_resource_info(resource_ids)
        except GCreativeError:
            return {}
        return {i["resource_id"]: i["mime_type"] for i in infos if i.get("resource_id") and i.get("mime_type")}

    def generate_photoshoot(
        self,
        business_id: str,
        *,
        product_resource_id: str | None = None,
        product_mime_type: str | None = None,
        template: str = "studio",
        style_reference_ids: list[str] | None = None,
        prompt: str | None = None,
        chunks: list[dict[str, Any]] | None = None,
        aspect_ratio: str = "1:1",
        title: str | None = None,
        use_versioned_asset: bool = False,
    ) -> dict[str, Any]:
        """Start a Photoshoot image generation; returns item_id immediately. Poll with `wait_for_asset`."""
        need_mimes = []
        if product_resource_id and not product_mime_type:
            need_mimes.append(product_resource_id)
        if style_reference_ids:
            need_mimes.extend(style_reference_ids)
        mimes = self._resolve_mime_types(need_mimes)
        if product_resource_id and not product_mime_type:
            product_mime_type = mimes.get(product_resource_id) or "image/png"

        if use_versioned_asset:
            spec = S.make_photoshoot_asset_spec(
                product_resource_id=product_resource_id,
                product_mime_type=product_mime_type,
                template=template,
                style_reference_ids=style_reference_ids,
                prompt=prompt,
                chunks=chunks,
                aspect_ratio=aspect_ratio,
            )
            return self._create_versioned_asset(business_id, spec, title=title)

        item_id = self.allocate_id()
        xn = S.pb_msg({1: title, 13: []})
        self.rpc.call("CreateBusinessItem", S.pb_msg({1: business_id, 2: xn, 3: item_id}), timeout=60)
        mut = S.make_generated_image_mutation(
            business_id=business_id,
            product_resource_id=product_resource_id,
            product_mime_type=product_mime_type,
            template=template,
            style_reference_ids=style_reference_ids,
            style_mime_types=mimes,
            prompt=prompt,
            chunks=chunks,
            aspect_ratio=aspect_ratio,
        )
        updated = self.mutate_item(business_id, item_id, [mut])
        return {"business_id": business_id, "item_id": item_id, "item": updated}

    def list_photoshoot_images(self, business_id: str, *, page_size: int = 100) -> list[dict[str, Any]]:
        return self.list_items(business_id, "generated_image", page_size=page_size)["items"]

    def generate_video(
        self,
        business_id: str,
        *,
        video_type: str,
        image_resource_ids: list[str] | None = None,
        description: str = "",
        category: str = "brand_education",
        duration_seconds: int = 10,
        voiceover: bool = True,
        captions: bool = True,
        aspect_ratio: str | None = None,
        title: str | None = None,
    ) -> dict[str, Any]:
        """Start a promo video or image animation generation (animation, spotlight, narrative, demo, supercut); returns item_id and version_id immediately."""
        mimes = self._resolve_mime_types(image_resource_ids or [])
        spec = S.make_video_asset_spec(
            video_type=video_type,
            image_resource_ids=image_resource_ids,
            image_mime_types=mimes,
            description=description,
            category=category,
            duration_seconds=duration_seconds,
            voiceover=voiceover,
            captions=captions,
            aspect_ratio=aspect_ratio,
        )
        return self._create_versioned_asset(business_id, spec, title=title)

    def _create_versioned_asset(
        self,
        business_id: str,
        asset_spec: list[Any],
        *,
        title: str | None = None,
    ) -> dict[str, Any]:
        item_id, version_id = self.allocate_ids(2)
        payload = S.make_versioned_asset_create_payload(business_id, item_id, version_id, asset_spec, title=title)
        raw = self.rpc.call("CreateBusinessItem", payload, timeout=120)
        parsed = S.parse_business_item(S.pb_get(raw, 1)) if S.pb_get(raw, 1) else None
        return {
            "business_id": business_id,
            "item_id": item_id,
            "version_id": version_id,
            "item": parsed,
        }

    def list_assets(self, business_id: str, *, page_size: int = 100) -> list[dict[str, Any]]:
        return self.list_items(business_id, "versioned_asset", page_size=page_size)["items"]

    def get_asset(self, business_id: str, item_id: str) -> dict[str, Any]:
        items = self.get_items(business_id, [item_id])
        if not items:
            raise GCreativeError(f"Asset not found: {item_id}")
        return items[0]

    def edit_asset(
        self,
        business_id: str,
        item_id: str,
        prompt: str,
        *,
        parent_version_id: str | None = None,
        aspect_ratio: str = "1:1",
    ) -> dict[str, Any]:
        """Create a new edited version of an existing VersionedAsset image/video."""
        asset = self.get_asset(business_id, item_id)
        versions = (asset.get("asset") or {}).get("versions") or []
        if not versions:
            raise GCreativeError(f"Asset {item_id} has no versions to edit.")
        parent = (
            next((v for v in versions if v["version_id"] == parent_version_id), None)
            if parent_version_id
            else versions[-1]
        )
        if not parent:
            raise GCreativeError(f"Parent version {parent_version_id} not found on asset {item_id}.")
        new_version_id = self.allocate_id()
        if parent.get("kind") == "image":
            ar = S.ASPECT_RATIOS.get(aspect_ratio, 3)
            spec = S.pb_msg({4: S.pb_msg({2: ar, 3: prompt})})
        else:
            spec = S.pb_msg({1: S.pb_msg({13: prompt})})
        mut = S.make_versioned_asset_edit_mutation(parent["version_id"], new_version_id, spec)
        updated = self.mutate_item(business_id, item_id, [mut])
        return {
            "business_id": business_id,
            "item_id": item_id,
            "parent_version_id": parent["version_id"],
            "version_id": new_version_id,
            "item": updated,
        }

    def wait_for_asset(
        self,
        business_id: str,
        item_id: str,
        *,
        version_id: str | None = None,
        timeout_seconds: float = 300.0,
        poll_interval: float = 4.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        item = self.get_asset(business_id, item_id)
        while time.monotonic() < deadline:
            itype = item.get("item_type")
            if itype == "generated_image":
                if (item.get("generated_image") or {}).get("state_code") in (2, 3):
                    return item
            elif itype == "generated_video":
                if (item.get("generated_video") or {}).get("state_code") in (2, 3):
                    return item
            else:
                versions = (item.get("asset") or {}).get("versions") or []
                target = (
                    next((v for v in versions if v["version_id"] == version_id), None)
                    if version_id
                    else (versions[-1] if versions else None)
                )
                if target and target.get("state_code") in (2, 3):
                    return item
            time.sleep(poll_interval)
            item = self.get_asset(business_id, item_id)
        return item

    def delete_asset(self, business_id: str, item_id: str) -> dict[str, Any]:
        return self.delete_item(business_id, item_id)

    # --- Direct Image / Video Utilities ---

    def generate_images(
        self,
        business_id: str,
        prompt: str,
        *,
        count: int = 4,
        aspect_ratio: str | None = None,
    ) -> dict[str, Any]:
        """Generate standalone images via GenerateImage RPC."""
        ar = S.ASPECT_RATIOS.get(aspect_ratio) if aspect_ratio else None
        payload = S.pb_msg({1: prompt, 3: count, 4: ar, 5: business_id})
        raw = self.rpc.call("GenerateImage", payload, timeout=180)
        results = []
        for entry in S.pb_get(raw, 3) or []:
            if isinstance(entry, list):
                results.append(
                    {
                        "resource": S.parse_resource_ref(S.pb_get(entry, 1)),
                        "failed": bool(S.pb_get(entry, 2)),
                        "errors": S.parse_errors(S.pb_get(entry, 3)),
                    }
                )
        return {"images": results}

    def upscale_image(
        self,
        resource_id: str,
        *,
        resolution: str = "2k",
        download: bool = False,
        out_path: str | Path | None = None,
    ) -> dict[str, Any]:
        res_code = S.UPSCALE_RESOLUTIONS.get(resolution.lower(), 1)
        raw = self.rpc.call("UpscaleImage", S.pb_msg({1: resource_id, 2: res_code}), timeout=180)
        ref = S.parse_resource_ref(S.pb_get(raw, 1))
        if not ref:
            raise GCreativeError("UpscaleImage did not return a resource ID.")
        out: dict[str, Any] = {"resource": ref, "resolution": resolution}
        if download:
            dl = self.download_resource(ref["resource_id"], out_path=out_path)
            out["file"] = dl["file"]
        return out

    def convert_video_to_gif(
        self,
        business_id: str,
        item_id: str,
        *,
        download: bool = False,
        out_path: str | Path | None = None,
    ) -> dict[str, Any]:
        raw = self.rpc.call("ConvertVideoToGif", [business_id, item_id], timeout=180)
        ref = S.parse_resource_ref(S.pb_get(raw, 1))
        if not ref:
            raise GCreativeError("ConvertVideoToGif did not return a GIF resource ID.")
        out: dict[str, Any] = {"resource": ref}
        if download:
            dl = self.download_resource(ref["resource_id"], out_path=out_path)
            out["file"] = dl["file"]
        return out

    def extract_images_from_url(self, url: str) -> list[dict[str, Any]]:
        raw = self.rpc.call("ExtractImagesFromUrl", [url], timeout=90)
        return [r for x in (S.pb_get(raw, 1) or []) if (r := S.parse_resource_ref(x))]

    def render_url(self, url: str) -> dict[str, Any]:
        raw = self.rpc.call("RenderUrl", [url], timeout=90)
        return {"resource_id": S.pb_get(raw, 1)}

    # --- Brand Book ---

    def get_brand_book(self, business_id: str) -> dict[str, Any]:
        raw = self.rpc.call("GetBrandBook", [business_id])
        return S.parse_brand_book(raw)

    def generate_brand_book(self, business_id: str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({12: []})])

    def delete_brand_book(self, business_id: str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({40: [], 50: S.USER_MUTATION_META})])

    def download_brand_book_pdf(
        self,
        business_id: str,
        *,
        out_path: str | Path | None = None,
    ) -> dict[str, Any]:
        raw = self.rpc.call("GetBrandBookPdf", S.pb_msg({1: business_id, 2: 1}), timeout=120)
        b64_bytes = S.pb_get(raw, 1)
        if not b64_bytes:
            raise GCreativeError("GetBrandBookPdf returned empty PDF data.")
        pdf_bytes = base64.b64decode(b64_bytes)
        if out_path:
            target = Path(out_path)
        else:
            target = paths.downloads_dir() / f"pomelli_{_safe_filename(business_id)}_brand_book.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(pdf_bytes)
        return {"file": str(target), "bytes": len(pdf_bytes), "business_id": business_id}

    # --- Brand Website ---

    def list_websites(self, business_id: str) -> list[dict[str, Any]]:
        return self.list_items(business_id, "website", page_size=10)["items"]

    def get_website(self, business_id: str, slug: str) -> dict[str, Any]:
        raw = self.rpc.call("GetWebsite", [business_id, slug])
        return {
            "slug": S.pb_get(raw, 2),
            "name": S.pb_get(raw, 4),
            "tagline": S.pb_get(raw, 5),
            "raw": raw,
        }

    def validate_website_slug(self, slug: str) -> dict[str, Any]:
        raw = self.rpc.call("ValidateWebsiteSlug", [slug])
        return {"slug": slug, "valid": bool(S.pb_get(raw, 1)), "reason": S.pb_get(raw, 2)}

    def generate_website(self, business_id: str, *, theme_index: int = 0) -> dict[str, Any]:
        item_id, version_id = self.allocate_ids(2)
        ver = S.pb_msg({1: version_id, 2: 0, 9: theme_index})
        xn = S.pb_msg({1: "Website", 15: S.pb_msg({1: [ver]})})
        self.rpc.call("CreateBusinessItem", S.pb_msg({1: business_id, 2: xn, 3: item_id}))
        self.mutate_item(business_id, item_id, [S.pb_msg({22: S.pb_msg({1: version_id})})])
        return {"business_id": business_id, "item_id": item_id, "version_id": version_id}

    def publish_website(self, business_id: str, item_id: str, version_id: str | None) -> dict[str, Any]:
        mut = S.pb_msg({26: S.pb_msg({1: version_id}) if version_id else []})
        return self.mutate_item(business_id, item_id, [mut])

    # --- Resources (Info, Scotty Upload, HTTP Download) ---

    def get_resource_info(self, resource_ids: list[str]) -> list[dict[str, Any]]:
        if not resource_ids:
            return []
        raw = self.rpc.call("GetResourceInfo", [resource_ids])
        return S.parse_resource_info(raw)

    def resource_url(self, resource_id: str, variant: str = "resources") -> str:
        if variant not in ("resources", "thumbnails_medium", "thumbnails_small"):
            raise GCreativeError("variant must be resources, thumbnails_medium or thumbnails_small")
        safety.segment(resource_id, "resource_id")
        cfg = self.discover_runtime_config()
        acc_id = self.account_id()
        return f"{cfg['origin']}/pomelli_downloads/accounts/{acc_id}/{variant}/{resource_id}?authuser=0"

    def download_resource(
        self,
        resource_id: str,
        *,
        variant: str = "resources",
        out_path: str | Path | None = None,
    ) -> dict[str, Any]:
        url = self.resource_url(resource_id, variant=variant)
        resp = self.session.request("GET", url, timeout=120)
        if resp.status_code != 200:
            raise GCreativeError(f"Failed to download resource {resource_id}: HTTP {resp.status_code}")
        mime = resp.headers.get("content-type")
        if out_path:
            target = Path(out_path)
        else:
            ext = _ext_from_mime(mime)
            prefix = "pomelli" if variant == "resources" else f"pomelli_{variant}"
            target = paths.downloads_dir() / f"{prefix}_{_safe_filename(resource_id)}{ext}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(resp.content)
        return {
            "resource_id": resource_id,
            "variant": variant,
            "mime_type": mime,
            "bytes": len(resp.content),
            "file": str(target),
        }

    def upload_resource(self, file_path: str | Path, *, mime_type: str | None = None) -> dict[str, Any]:
        """Upload a local file via Pomelli's Scotty resumable upload endpoint and return its resource_id."""
        p = safety.upload_file(file_path, "image", "video", "audio")
        data = p.read_bytes()
        mime = mime_type or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        cfg = self.discover_runtime_config()
        origin = cfg["origin"]
        start_url = f"{origin}/pomelli_uploads/resource?authuser=0"
        b64_name = base64.b64encode(p.name.encode("utf-8")).decode("ascii")
        base_headers = {
            "Origin": origin,
            "Referer": S.HOME_URL,
            "X-Goog-Upload-File-Name": b64_name,
            "X-Goog-Upload-Content-Type": mime,
        }
        start_headers = {
            **base_headers,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(data)),
        }
        r1 = self.session.request("POST", start_url, headers=start_headers, content=b"", timeout=60)
        if r1.status_code >= 400:
            raise GCreativeError(f"Scotty upload start failed with HTTP {r1.status_code}: {r1.text[:300]}")
        upload_url = r1.headers.get("x-goog-upload-url")
        if not upload_url:
            raise GCreativeError("Scotty upload start response missing X-Goog-Upload-URL header.")
        target = httpx.URL(upload_url)
        if target.scheme != "https" or not (target.host == "google.com" or target.host.endswith(".google.com")):
            raise GCreativeError(f"Refusing to upload to {target.host}: not a Google host.")

        fin_headers = {
            **base_headers,
            "X-Goog-Upload-Command": "upload, finalize",
            "X-Goog-Upload-Offset": "0",
        }
        r2 = self.session.request("POST", upload_url, headers=fin_headers, content=data, timeout=120)
        if r2.status_code >= 400:
            raise GCreativeError(f"Scotty upload finalize failed with HTTP {r2.status_code}: {r2.text[:300]}")
        text = r2.text.strip()
        if text.startswith(")]}'"):
            text = text[text.index("\n") + 1 :].strip()
        try:
            body = json.loads(text) if text else {}
        except json.JSONDecodeError:
            body = {"raw": text}
        resource_id = (
            body.get("resourceId")
            or body.get("resource_id")
            or (body.get("resource") or {}).get("id")
            or body.get("id")
        )
        return {"resource_id": resource_id, "mime_type": mime, "bytes": len(data), "response": body}

    # --- Agentic Features ---

    def create_agent_session(self, business_id: str, *, agent_type: int = 1) -> dict[str, Any]:
        raw = self.rpc.call("CreateAgentSession", S.pb_msg({3: business_id, 4: agent_type}), timeout=60)
        return {"session_id": S.pb_get(raw, 1), "business_id": business_id, "agent_type": agent_type}

    def agent_message(
        self,
        business_id: str,
        message: str,
        *,
        session_id: str | None = None,
        turn_id: str = "1",
        agent_type: int = 1,
        resource_ids: list[str] | None = None,
        start_mode: int | None = None,
    ) -> dict[str, Any]:
        """Send a message to Pomelli's agent via StreamMessageAgent and return parsed streamed turns."""
        raw_biz = self.rpc.call("GetBusiness", S.pb_msg({1: business_id, 2: 1}))
        raw_profile = S.pb_get(S.pb_get(raw_biz, 1), 6)
        ctx = S.pb_msg({3: S.pb_msg({1: raw_profile})}) if raw_profile is not None else None
        sid = session_id or self.create_agent_session(business_id, agent_type=agent_type)["session_id"]
        if start_mode is not None:
            lp = S.pb_msg({1: S.pb_msg({1: start_mode})})
        else:
            gp = S.pb_msg({1: message, 2: resource_ids or None, 3: business_id})
            lp = S.pb_msg({2: gp})
        payload = S.pb_msg(
            {
                3: sid,
                9: agent_type,
                10: str(turn_id),
                11: ctx,
                12: lp,
                13: int(time.time() * 1_000_000),
            }
        )
        resp = self.session.request(
            "POST",
            f"{self.rpc.base}/StreamMessageAgent",
            content=json.dumps(payload, separators=(",", ":")),
            headers_fn=self.rpc.headers,
            timeout=120,
        )
        if resp.status_code != 200:
            raise RpcError(
                f"StreamMessageAgent failed with HTTP {resp.status_code}: {resp.text[:300]}",
                resp.status_code,
                resp.text,
            )
        chunks = S.parse_agent_stream_chunks(resp.text)
        return {"session_id": sid, "turn_id": str(turn_id), "chunks": chunks}

    # --- Integrations & Feedback ---

    def list_gbp_listings(self) -> list[dict[str, Any]]:
        raw = self.rpc.call("ListGbpListings", [])
        return [
            {"name": S.pb_get(x, 1), "title": S.pb_get(x, 2)}
            for x in (S.pb_get(raw, 1) or [])
            if isinstance(x, list)
        ]

    def link_gbp_profile(self, business_id: str, gbp_listing_name: str) -> dict[str, Any]:
        self.rpc.call("LinkGbpProfile", [business_id, gbp_listing_name])
        return {"linked": True, "business_id": business_id, "listing": gbp_listing_name}

    def list_ads_customers(self) -> list[dict[str, Any]]:
        raw = self.rpc.call("ListAdsCustomers", [])
        return [
            {"customer_id": S.pb_get(x, 1), "display_name": S.pb_get(x, 2)}
            for x in (S.pb_get(raw, 1) or [])
            if isinstance(x, list)
        ]

    def link_ads_customer(self, business_id: str, customer_id: int | str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({34: S.pb_msg({1: str(customer_id)})})])

    def unlink_ads_customer(self, business_id: str) -> dict[str, Any]:
        return self.mutate_business(business_id, [S.pb_msg({33: []})])

    def add_ads_asset(
        self,
        business_id: str,
        customer_id: int | str,
        resource_id: str,
        asset_name: str,
    ) -> dict[str, Any]:
        raw = self.rpc.call(
            "AddAdsAsset",
            S.pb_msg({1: str(customer_id), 2: resource_id, 3: asset_name, 4: business_id}),
        )
        return {"asset_id": S.pb_get(raw, 1), "raw": raw}

    def get_instagram_profile(self, business_id: str | None = None) -> dict[str, Any]:
        payload = S.pb_msg({2: business_id, 3: 2}) if business_id else []
        raw = self.rpc.call("GetInstagramProfile", payload)
        return {"username": S.pb_get(raw, 1), "display_name": S.pb_get(raw, 2)}

    def publish_to_instagram(
        self,
        business_id: str,
        media: list[dict[str, Any]],
        *,
        post_format: int = 1,
        caption: str = "",
    ) -> dict[str, Any]:
        media_msgs = [S.pb_msg({1: m["resource_id"], 2: m.get("media_type", 1)}) for m in media]
        raw = self.rpc.call(
            "PublishToInstagram",
            S.pb_msg({1: business_id, 2: media_msgs, 3: post_format, 4: caption, 7: 2}),
        )
        return {"raw": raw}

    def get_composio_accounts(self, business_id: str) -> dict[str, Any]:
        raw = self.rpc.call("GetUpdatedComposioConnectedAccount", [business_id])
        return {"accounts": S.pb_get(raw, 1), "raw": raw}

    def composio_link_account(self, business_id: str, app_type: int) -> dict[str, Any]:
        raw = self.rpc.call("ComposioLinkConnectedAccount", S.pb_msg({1: business_id, 4: app_type}))
        return {"redirect_url": S.pb_get(raw, 1)}

    def composio_disconnect_account(self, business_id: str, app_type: int) -> dict[str, Any]:
        raw = self.rpc.call("ComposioDisconnectConnectedAccount", S.pb_msg({1: business_id, 2: app_type}))
        return {"accounts": S.pb_get(raw, 1)}

    def submit_feedback(
        self,
        business_id: str,
        *,
        item_id: str,
        rating: int,
        category: int = 0,
        comment: str = "",
        version_id: str | None = None,
    ) -> dict[str, Any]:
        target = S.pb_msg({1: business_id, 2: item_id, 10: S.pb_msg({3: version_id}) if version_id else None})
        self.rpc.call("SubmitFeedback", S.pb_msg({1: target, 2: rating, 3: category, 4: comment}))
        return {"submitted": True}
