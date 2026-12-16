from __future__ import annotations

import asyncio
import base64
import json
import os
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from gcreative.mcp.server import mcp
from gcreative.services.pomelli import schemas as S
from gcreative.services.pomelli.cli import app as cli_app
from gcreative.services.pomelli.client import PomelliClient

TEST_SITE = os.environ.get("GCREATIVE_TEST_SITE", "https://example.com")


def _make_synthetic_png(w: int = 32, h: int = 32) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + bytes((16, 128, 220)) * w for _ in range(h))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


class _DummyResponse:
    def __init__(self, status_code: int = 200, text: str = "", content: bytes | None = None, headers: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.content = content if content is not None else text.encode("utf-8")
        self.headers = headers or {}


class _DummySession:
    def __init__(self, responses: list[_DummyResponse] | None = None):
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self._responses = list(responses or [])

    def authorization(self, origin: str) -> str:
        return "SAPISIDHASH 1_synth"

    def request(self, method: str, url: str, **kwargs) -> _DummyResponse:
        self.calls.append((method, url, kwargs))
        if self._responses:
            return self._responses.pop(0)
        return _DummyResponse(200, "[]")

    def close(self) -> None:
        pass


# --- Unit tests on synthetic fixtures ---


def test_parse_bettany_config_extracts_runtime_fields():
    def _len_field(num: int, val: str) -> bytes:
        b = val.encode("utf-8")
        return bytes([(num << 3) | 2, len(b)]) + b

    raw_proto = (
        _len_field(9, "enable_mars")
        + _len_field(9, "enable_video_2026Q4")
        + _len_field(13, "https://labssage-pa.clients6.google.com")
        + _len_field(14, "AIzaSySyntheticTestKey00000000000000000")
        + _len_field(15, "https://labs.google.com")
    )
    b64 = base64.b64encode(raw_proto).decode("ascii")
    html = f"<script>window.BETTANY_CONFIG = '{b64}';</script>"
    cfg = S.parse_bettany_config(html)
    assert cfg["host"] == "labssage-pa.clients6.google.com"
    assert cfg["api_key"] == "AIzaSySyntheticTestKey00000000000000000"
    assert cfg["origin"] == "https://labs.google.com"
    assert cfg["flags"] == ["enable_mars", "enable_video_2026Q4"]


def test_parse_account_and_limits():
    acc = S.parse_account(["acc_synth_1", [None] * 25 + ["en-US", 1]])
    assert acc["account_id"] == "acc_synth_1"
    assert acc["locale"] == "en-US"
    assert acc["watermark_enabled"] is True

    limits = S.parse_limits([1, 0, 1, 1, 1, 0, 1, 2, 0])
    assert limits["creative"] == {"within_limit": True, "period": "none"}
    assert limits["video"] == {"within_limit": False, "period": "daily"}
    assert limits["image"] == {"within_limit": True, "period": "monthly"}
    assert limits["website"] == {"within_limit": True, "period": "none"}


def test_parse_business_and_catalog():
    profile = S.pb_msg(
        {
            1: "Acme Test Co",
            2: "Synthetic brand overview",
            12: "Build faster together",
            13: ["Quality", "Speed"],
            14: ["Minimalist"],
            15: ["Confident"],
            16: ["Inter", "Roboto"],
            17: [["#112233"], ["#445566"]],
            18: "https://example.test",
            21: 4,
            22: ["res_logo_1", "image/png"],
            24: [["res_img_1", "image/jpeg"]],
            27: "#ffffff",
            32: "en-US",
            34: S.pb_msg({1: [S.pb_msg({1: "prod_1", 3: "https://example.test/p", 4: "Widget", 5: "Great widget", 6: [["res_img_1", "image/jpeg"]]})], 3: 4}),
            40: "+1-555-0100",
            42: ["saas", "cloud"],
        }
    )
    raw_biz = S.pb_msg({1: "biz_synth_1", 3: 7, 4: "1000", 5: "2000", 6: profile})
    parsed = S.parse_business([raw_biz])
    assert parsed["business_id"] == "biz_synth_1"
    assert parsed["state"] == "reviewed"
    assert parsed["dna"]["name"] == "Acme Test Co"
    assert parsed["dna"]["colors"] == ["#112233", "#445566"]
    assert parsed["dna"]["fonts"] == ["Inter", "Roboto"]
    assert parsed["dna"]["logo"] == {"resource_id": "res_logo_1", "mime_type": "image/png"}
    assert len(parsed["catalog"]["products"]) == 1
    assert parsed["catalog"]["products"][0]["title"] == "Widget"


def test_parse_all_business_item_types():
    camp_raw = S.pb_msg(
        {
            1: "biz_1",
            2: "camp_1",
            3: 2,
            6: S.pb_msg({1: "Launch Campaign", 11: S.pb_msg({1: "Desc", 2: ["cr_1"], 9: 3, 23: [[], []]})}),
        }
    )
    camp = S.parse_business_item(camp_raw)
    assert camp["item_type"] == "campaign"
    assert camp["campaign"]["creative_ids"] == ["cr_1"]
    assert camp["campaign"]["frames_count"] == 2

    still_cr_raw = S.pb_msg(
        {
            1: "biz_1",
            2: "cr_1",
            3: 3,
            6: S.pb_msg(
                {
                    1: "Hero Ad",
                    12: S.pb_msg(
                        {
                            1: [
                                S.pb_msg(
                                    {
                                        1: "ver_1",
                                        2: 2,
                                        10: S.pb_msg({3: ["Headline"], 4: ["Body"], 5: ["Buy Now"], 8: ["res_cr_1", "image/png"], 13: 1}),
                                    }
                                )
                            ],
                            3: "Sample caption",
                        }
                    ),
                }
            ),
        }
    )
    cr = S.parse_business_item(still_cr_raw)
    assert cr["item_type"] == "creative"
    assert cr["creative"]["latest"]["state"] == "ready"
    assert cr["creative"]["latest"]["still"]["header"] == "Headline"
    assert cr["creative"]["latest"]["still"]["format"] == "1:1"

    gen_img_raw = S.pb_msg(
        {
            1: "biz_1",
            2: "ps_1",
            6: S.pb_msg({13: S.pb_msg({1: ["res_ps_1", "image/png"], 3: 2, 7: 3})}),
        }
    )
    ps = S.parse_business_item(gen_img_raw)
    assert ps["item_type"] == "generated_image"
    assert ps["generated_image"]["state"] == "ready"
    assert ps["generated_image"]["aspect_ratio"] == "1:1"

    va_vid_raw = S.pb_msg(
        {
            1: "biz_1",
            2: "vid_1",
            6: S.pb_msg(
                {
                    19: S.pb_msg(
                        {
                            1: "v1",
                            2: [
                                S.pb_msg(
                                    {
                                        1: "v1",
                                        2: 2,
                                        3: ["res_v1", "video/mp4"],
                                        8: S.pb_msg({1: S.pb_msg({2: 1, 18: [[["res_src", "image/png"]]]})}),
                                    }
                                )
                            ],
                        }
                    )
                }
            ),
        }
    )
    va = S.parse_business_item(va_vid_raw)
    assert va["item_type"] == "versioned_asset"
    assert va["asset"]["latest"]["kind"] == "video"
    assert va["asset"]["latest"]["detail"]["video_type"] == "animation"

    web_raw = S.pb_msg(
        {
            1: "biz_1",
            2: "web_1",
            6: S.pb_msg({1: "Website", 15: S.pb_msg({1: [S.pb_msg({1: "wv1", 2: 2})], 2: "wv1", 3: "acme-slug"})}),
        }
    )
    web = S.parse_business_item(web_raw)
    assert web["item_type"] == "website"
    assert web["website"]["slug"] == "acme-slug"


def test_video_and_photoshoot_payload_builders():
    for vtype in ("animation", "spotlight", "narrative", "demo", "supercut"):
        spec = S.make_video_asset_spec(
            video_type=vtype,
            image_resource_ids=["res_1", "res_2"],
            description="Synthetic promo description",
            category="sale",
            duration_seconds=15,
        )
        assert S.pb_get(spec, 1) is not None

    with pytest.raises(ValueError):
        S.make_video_asset_spec(video_type="invalid_type")

    mut_tpl = S.make_generated_image_mutation(
        business_id="biz_1",
        product_resource_id="res_1",
        template="studio",
        aspect_ratio="4:5",
    )
    hn = S.pb_get(mut_tpl, 21)
    assert S.pb_get(hn, 3) == 2
    assert S.pb_get(hn, 6) is not None

    mut_prompt = S.make_generated_image_mutation(
        business_id="biz_1",
        prompt="Minimalist studio bottle shot",
        aspect_ratio="9:16",
    )
    assert S.pb_get(S.pb_get(mut_prompt, 21), 8) is not None

    mut_style = S.make_generated_image_mutation(
        business_id="biz_1",
        product_resource_id="res_1",
        style_reference_ids=["ref_1"],
    )
    assert S.pb_get(S.pb_get(mut_style, 21), 9) is not None


def test_parse_agent_stream_chunks_triple_nested():
    raw = json.dumps(
        [
            [[None, None, None, 1]],
            [[None, None, "1", 2, [[["1", None, [["Synthetic brand summary."], None, None, None, 0]]]]]],
        ]
    )
    chunks = S.parse_agent_stream_chunks(raw)
    assert len(chunks) == 2
    assert chunks[1]["turn_id"] == "1"
    assert chunks[1]["status_code"] == 2
    assert chunks[1]["turns"][0]["texts"] == ["Synthetic brand summary."]


def test_client_scotty_upload_and_download(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path / "dl"))
    sample = tmp_path / "synthetic.png"
    png = _make_synthetic_png()
    sample.write_bytes(png)

    session = _DummySession(
        [
            _DummyResponse(200, "", headers={"x-goog-upload-url": "https://labs.google.com/pomelli_uploads/session/123"}),
            _DummyResponse(200, json.dumps({"id": "res_uploaded_1", "mimeType": "image/png"})),
            _DummyResponse(200, json.dumps(["acc_synth_1", []])),
            _DummyResponse(200, "", content=png, headers={"content-type": "image/png"}),
        ]
    )
    client = PomelliClient(session=session, api_key="AIzaSySynthetic", discover_config=False)
    up = client.upload_resource(sample, mime_type="image/png")
    assert up["resource_id"] == "res_uploaded_1"
    assert session.calls[0][2]["headers"]["X-Goog-Upload-Command"] == "start"
    assert session.calls[1][2]["headers"]["X-Goog-Upload-Command"] == "upload, finalize"

    dl = client.download_resource("res_uploaded_1")
    saved = Path(dl["file"])
    assert saved.exists()
    assert saved.read_bytes() == png


def test_client_brand_book_pdf_download(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("GCREATIVE_DOWNLOADS", str(tmp_path / "dl"))
    fake_pdf = b"%PDF-1.4\n%synthetic\n"
    session = _DummySession(
        [_DummyResponse(200, json.dumps([base64.b64encode(fake_pdf).decode("ascii")]))]
    )
    client = PomelliClient(session=session, api_key="AIzaSySynthetic", discover_config=False)
    res = client.download_brand_book_pdf("biz_synth_1")
    saved = Path(res["file"])
    assert saved.exists()
    assert saved.read_bytes() == fake_pdf


def test_cli_help_and_mcp_registration():
    runner = CliRunner()
    res = runner.invoke(cli_app, ["--help"])
    assert res.exit_code == 0
    for noun in ("account", "business", "dna", "campaign", "creative", "photoshoot", "video", "asset", "brandbook", "website", "resource", "agent"):
        assert noun in res.stdout

    tools = asyncio.run(mcp.list_tools())
    pomelli_tools = [t for t in tools if t.name.startswith("pomelli_")]
    assert len(pomelli_tools) >= 45
    for t in pomelli_tools:
        assert t.description and len(t.description.strip()) > 10


# --- Live tests (run with `uv run pytest -m live tests/pomelli`) ---


@pytest.mark.live
def test_live_reads_all_endpoints(tmp_path: Path):
    with PomelliClient() as c:
        cfg = c.discover_runtime_config()
        assert cfg["discovered"] is True
        assert cfg["host"] == "labssage-pa.clients6.google.com"

        acc = c.get_account()
        assert acc["account_id"]

        limits = c.get_limits()
        assert "creative" in limits and "video" in limits and "image" in limits and "website" in limits

        fonts = c.get_allowed_fonts(search="Inter")
        assert any(f.lower() == "inter" for f in fonts)

        ids = c.allocate_ids(2)
        assert len(ids) == 2 and ids[0] != ids[1]

        businesses = c.list_businesses()
        assert len(businesses) >= 1
        bid = businesses[0]["business_id"]

        biz = c.get_business(bid)
        assert biz["business_id"] == bid
        assert "dna" in biz

        campaigns = c.list_campaigns(bid)
        assert isinstance(campaigns, list)

        creatives = c.list_creatives(bid)
        assert isinstance(creatives, list)

        assets = c.list_assets(bid)
        assert isinstance(assets, list)

        ps_imgs = c.list_photoshoot_images(bid)
        assert isinstance(ps_imgs, list)

        websites = c.list_websites(bid)
        assert isinstance(websites, list)

        bb = c.get_brand_book(bid)
        assert isinstance(bb, dict)

        slug = c.validate_website_slug("gcreative-test-live-check")
        assert "valid" in slug

        gbp = c.list_gbp_listings()
        assert isinstance(gbp, list)

        ads = c.list_ads_customers()
        assert isinstance(ads, list)

        # Download one existing thumbnail into tmp_path (read-only)
        res_list = biz["dna"].get("images") or []
        if res_list:
            rid = res_list[0]["resource_id"]
            infos = c.get_resource_info([rid])
            assert len(infos) == 1 and infos[0]["resource_id"] == rid
            dl = c.download_resource(rid, variant="thumbnails_small", out_path=tmp_path / "thumb.bin")
            assert dl["bytes"] > 0 and Path(dl["file"]).is_file()


@pytest.mark.live
def test_live_non_quota_url_tools():
    with PomelliClient() as c:
        ren = c.render_url(TEST_SITE)
        assert ren.get("resource_id")
        imgs = c.extract_images_from_url(TEST_SITE)
        assert isinstance(imgs, list)


@pytest.mark.live
@pytest.mark.skipif(
    os.environ.get("POMELLI_LIVE_CREATE") != "1",
    reason="Set POMELLI_LIVE_CREATE=1 to run quota-spending creation tests inside a temporary gcreative-test business.",
)
def test_live_creation_workflow_within_budget(tmp_path: Path):
    """End-to-end creation test: creates `gcreative-test` from the GCREATIVE_TEST_SITE website, tests DNA edit, Scotty upload, catalog, agent, BrandBook PDF, 1 campaign, 1 photoshoot, 1 promo video, then deletes `gcreative-test` and restores the previous active business."""
    with PomelliClient() as c:
        biz = c.create_business(TEST_SITE, name="gcreative-test", wait=True, timeout_seconds=180)
        bid = biz["business_id"]
        prev_bid = biz.get("previous_business_id")
        try:
            updated = c.update_business_dna(
                bid,
                name="gcreative-test",
                tagline="gcreative-test tagline",
                colors=["#0F172A", "#2563EB"],
                fonts=["Inter"],
                mark_reviewed=True,
            )
            assert updated["state"] == "reviewed"

            png_path = tmp_path / "gcreative-test.png"
            png_path.write_bytes(_make_synthetic_png(64, 64))
            up = c.upload_resource(png_path, mime_type="image/png")
            assert up["resource_id"]

            ag = c.agent_message(bid, "Summarize our brand in one sentence.")
            assert ag["session_id"] and any(ch["turns"] for ch in ag["chunks"])

            pdf = c.download_brand_book_pdf(bid, out_path=tmp_path / "brandbook.pdf")
            assert pdf["bytes"] > 1000

            camp = c.create_campaign(bid, "gcreative-test launch campaign", title="gcreative-test campaign", max_creatives=1)
            done_camp = c.wait_for_campaign(bid, camp["campaign_id"], timeout_seconds=180)
            assert done_camp["creatives"]

            ps = c.generate_photoshoot(bid, prompt="gcreative-test studio photo of a minimalist notebook", aspect_ratio="1:1")
            done_ps = c.wait_for_asset(bid, ps["item_id"], timeout_seconds=180)
            ps_rid = done_ps["generated_image"]["resource"]["resource_id"]

            vid = c.generate_video(bid, video_type="animation", image_resource_ids=[ps_rid])
            done_vid = c.wait_for_asset(bid, vid["item_id"], timeout_seconds=300)
            assert done_vid["asset"]["latest"]["state"] == "ready"
        finally:
            c.delete_business(bid)
            if prev_bid:
                c.select_business(prev_bid, active=True)
