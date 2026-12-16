from __future__ import annotations

from pathlib import Path

import typer

from gcreative.output import run
from gcreative.services.pomelli.client import PomelliClient

app = typer.Typer(help="Pomelli by Google Labs (marketing content, Business DNA, photoshoot, promo video).", no_args_is_help=True)

account_app = typer.Typer(help="Account, limits, allowed fonts, and settings.", no_args_is_help=True)
business_app = typer.Typer(help="List, inspect, create, select, or delete businesses.", no_args_is_help=True)
dna_app = typer.Typer(help="Edit and extract Business DNA.", no_args_is_help=True)
catalog_app = typer.Typer(help="Manage business product catalog.", no_args_is_help=True)
campaign_app = typer.Typer(help="Generate, list, inspect, wait, and manage campaigns.", no_args_is_help=True)
creative_app = typer.Typer(help="List, inspect, generate, edit, and animate creatives.", no_args_is_help=True)
photoshoot_app = typer.Typer(help="Product photoshoot suggestions and generation.", no_args_is_help=True)
image_app = typer.Typer(help="Image generation, upscaling, and URL extraction.", no_args_is_help=True)
video_app = typer.Typer(help="Promo video generation (animation, spotlight, narrative, demo, supercut) and GIF export.", no_args_is_help=True)
asset_app = typer.Typer(help="VersionedAsset (Asset Studio) list, status, edit, wait, delete.", no_args_is_help=True)
brandbook_app = typer.Typer(help="Brand Book inspect, generate, PDF download, delete.", no_args_is_help=True)
website_app = typer.Typer(help="Brand Website inspect, slug check, generate, publish.", no_args_is_help=True)
resource_app = typer.Typer(help="Resource info, Scotty upload, download, and URL render.", no_args_is_help=True)
item_app = typer.Typer(help="Low-level BusinessItem list, get, delete.", no_args_is_help=True)
agent_app = typer.Typer(help="Pomelli AI agent sessions and messaging.", no_args_is_help=True)
integrations_app = typer.Typer(help="Google Business Profile, Google Ads, Instagram, and Composio integrations.", no_args_is_help=True)

app.add_typer(account_app, name="account")
app.add_typer(business_app, name="business")
app.add_typer(dna_app, name="dna")
app.add_typer(catalog_app, name="catalog")
app.add_typer(campaign_app, name="campaign")
app.add_typer(creative_app, name="creative")
app.add_typer(photoshoot_app, name="photoshoot")
app.add_typer(image_app, name="image")
app.add_typer(video_app, name="video")
app.add_typer(asset_app, name="asset")
app.add_typer(brandbook_app, name="brandbook")
app.add_typer(website_app, name="website")
app.add_typer(resource_app, name="resource")
app.add_typer(item_app, name="item")
app.add_typer(agent_app, name="agent")
app.add_typer(integrations_app, name="integrations")


def _call(fn, profile: str | None = None):
    def go():
        with PomelliClient(profile=profile) as client:
            return fn(client)

    run(go)


# --- account ---


@account_app.command("get")
def account_get(profile: str | None = typer.Option(None)):
    """Get Pomelli account ID and settings."""
    _call(lambda c: c.get_account(), profile)


@account_app.command("limits")
def account_limits(profile: str | None = typer.Option(None)):
    """Check generation rate limits (creative, video, image, website)."""
    _call(lambda c: c.get_limits(), profile)


@account_app.command("fonts")
def account_fonts(
    search: str | None = typer.Option(None, help="Case-insensitive substring filter."),
    profile: str | None = typer.Option(None),
):
    """List allowed Google Fonts."""
    _call(lambda c: c.get_allowed_fonts(search=search), profile)


@account_app.command("allocate-ids")
def account_allocate_ids(
    count: int = typer.Option(1, min=1, max=100),
    profile: str | None = typer.Option(None),
):
    """Allocate server IDs."""
    _call(lambda c: {"ids": c.allocate_ids(count)}, profile)


@account_app.command("settings-update")
def account_settings_update(
    locale: str | None = typer.Option(None),
    watermark: bool | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update account settings (locale or watermark preference)."""
    _call(lambda c: c.update_account_settings(locale=locale, watermark_enabled=watermark), profile)


# --- business ---


@business_app.command("list")
def business_list(profile: str | None = typer.Option(None)):
    """List all businesses in the account."""
    _call(lambda c: c.list_businesses(), profile)


@business_app.command("get")
def business_get(
    business_id: str | None = typer.Argument(None, help="Business ID (default: active business)."),
    profile: str | None = typer.Option(None),
):
    """Get business details and Business DNA."""
    _call(lambda c: c.get_business(business_id), profile)


@business_app.command("create")
def business_create(
    website_url: str = typer.Argument(..., help="Website URL to extract Business DNA from."),
    name: str | None = typer.Option(None, help="Override business name after creation."),
    locale: str = typer.Option("en-US"),
    wait: bool = typer.Option(False, help="Wait until DNA extraction finishes."),
    timeout: float = typer.Option(180.0),
    profile: str | None = typer.Option(None),
):
    """Create a new business from a website URL."""
    _call(lambda c: c.create_business(website_url, name=name, locale=locale, wait=wait, timeout_seconds=timeout), profile)


@business_app.command("select")
def business_select(
    business_id: str = typer.Argument(...),
    active: bool = typer.Option(True, help="Set active (true) or deactivate (false)."),
    profile: str | None = typer.Option(None),
):
    """Set the active business pointer."""
    _call(lambda c: c.select_business(business_id, active=active), profile)


@business_app.command("delete")
def business_delete(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a business."""
    _call(lambda c: c.delete_business(business_id), profile)


# --- dna ---


@dna_app.command("update")
def dna_update(
    business_id: str = typer.Argument(...),
    name: str | None = typer.Option(None),
    overview: str | None = typer.Option(None),
    tagline: str | None = typer.Option(None),
    brand_value: list[str] | None = typer.Option(None),
    aesthetic: list[str] | None = typer.Option(None),
    tone: list[str] | None = typer.Option(None),
    font: list[str] | None = typer.Option(None),
    color: list[str] | None = typer.Option(None, help="Hex colors like #1A2B3C."),
    logo_resource_id: str | None = typer.Option(None),
    logo_background: str | None = typer.Option(None),
    website_url: str | None = typer.Option(None),
    locale: str | None = typer.Option(None),
    phone_number: str | None = typer.Option(None),
    keyword: list[str] | None = typer.Option(None),
    merchant_description: str | None = typer.Option(None),
    service_area: str | None = typer.Option(None),
    brand_story: str | None = typer.Option(None),
    add_image: list[str] | None = typer.Option(None, help="Image resource ID(s) to add."),
    remove_image: list[str] | None = typer.Option(None, help="Image resource ID(s) to remove."),
    mark_reviewed: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Edit Business DNA properties."""
    _call(
        lambda c: c.update_business_dna(
            business_id,
            name=name,
            overview=overview,
            tagline=tagline,
            brand_values=brand_value,
            visual_aesthetics=aesthetic,
            tone_of_voice=tone,
            fonts=font,
            colors=color,
            logo_resource_id=logo_resource_id,
            logo_background=logo_background,
            website_url=website_url,
            locale=locale,
            phone_number=phone_number,
            keywords=keyword,
            merchant_description=merchant_description,
            service_area=service_area,
            brand_story=brand_story,
            add_image_resource_ids=add_image,
            remove_image_resource_ids=remove_image,
            mark_reviewed=mark_reviewed,
        ),
        profile,
    )


@dna_app.command("extract-url")
def dna_extract_url(
    business_id: str = typer.Argument(...),
    website_url: str = typer.Argument(...),
    locale: str = typer.Option("en-US"),
    reset: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Extract Business DNA from a website URL."""
    _call(lambda c: c.extract_dna_from_url(business_id, website_url, locale=locale, reset=reset), profile)


@dna_app.command("wait")
def dna_wait(
    business_id: str = typer.Argument(...),
    timeout: float = typer.Option(180.0),
    poll_interval: float = typer.Option(3.0),
    profile: str | None = typer.Option(None),
):
    """Wait until Business DNA extraction completes."""
    _call(lambda c: c.wait_for_business(business_id, timeout_seconds=timeout, poll_interval=poll_interval), profile)


@dna_app.command("infer-characters")
def dna_infer_characters(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Infer brand character attributes for image/video generation."""
    _call(lambda c: c.infer_character_attributes(business_id), profile)


# --- catalog ---


@catalog_app.command("list")
def catalog_list(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """List catalog products in a business."""
    _call(lambda c: c.list_catalog_products(business_id), profile)


@catalog_app.command("add")
def catalog_add(
    business_id: str = typer.Argument(...),
    title: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    url: str | None = typer.Option(None),
    image: list[str] | None = typer.Option(None, help="Product image resource ID(s)."),
    extract_from_url: str | None = typer.Option(None, help="Scrape product info from a webpage URL."),
    profile: str | None = typer.Option(None),
):
    """Add a product to the business catalog."""
    _call(
        lambda c: c.add_catalog_product(
            business_id,
            title=title,
            description=description,
            url=url,
            image_resource_ids=image,
            extract_from_url=extract_from_url,
        ),
        profile,
    )


@catalog_app.command("update")
def catalog_update(
    business_id: str = typer.Argument(...),
    product_id: str = typer.Argument(...),
    title: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    url: str | None = typer.Option(None),
    add_image: list[str] | None = typer.Option(None),
    remove_image: list[str] | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Update a catalog product."""
    _call(
        lambda c: c.update_catalog_product(
            business_id,
            product_id,
            title=title,
            description=description,
            url=url,
            add_image_resource_ids=add_image,
            remove_image_resource_ids=remove_image,
        ),
        profile,
    )


@catalog_app.command("delete")
def catalog_delete(
    business_id: str = typer.Argument(...),
    product_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a catalog product."""
    _call(lambda c: c.delete_catalog_product(business_id, product_id), profile)


@catalog_app.command("generate")
def catalog_generate(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Trigger automatic product catalog extraction from the business website."""
    _call(lambda c: c.generate_catalog(business_id), profile)


# --- campaign ---


@campaign_app.command("list")
def campaign_list(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """List campaigns in a business."""
    _call(lambda c: c.list_campaigns(business_id), profile)


@campaign_app.command("get")
def campaign_get(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    include_creatives: bool = typer.Option(True),
    profile: str | None = typer.Option(None),
):
    """Get a campaign and its creatives."""
    _call(lambda c: c.get_campaign(business_id, campaign_id, include_creatives=include_creatives), profile)


@campaign_app.command("suggest")
def campaign_suggest(
    business_id: str = typer.Argument(...),
    count: int = typer.Option(3, min=1, max=10),
    profile: str | None = typer.Option(None),
):
    """Generate AI campaign suggestions based on Business DNA."""
    _call(lambda c: c.suggest_campaigns(business_id, count=count), profile)


@campaign_app.command("ideas")
def campaign_ideas(
    business_id: str = typer.Argument(...),
    prompt: str = typer.Argument(...),
    count: int = typer.Option(1, min=1, max=5),
    format: str = typer.Option("1:1", help="1:1, 9:16, 4:5, 16:9, or 4:1"),
    image: list[str] | None = typer.Option(None, help="Optional ingredient image resource ID(s)."),
    profile: str | None = typer.Option(None),
):
    """Generate campaign brief ideas from a prompt."""
    _call(
        lambda c: c.generate_campaign_ideas(
            business_id, prompt, count=count, format=format, image_resource_ids=image
        ),
        profile,
    )


@campaign_app.command("create")
def campaign_create(
    business_id: str = typer.Argument(...),
    prompt: str = typer.Argument(...),
    title: str | None = typer.Option(None),
    format: str = typer.Option("1:1", help="1:1, 9:16, 4:5, 16:9, or 4:1"),
    image: list[str] | None = typer.Option(None),
    max_creatives: int | None = typer.Option(None, help="Cap number of creatives generated."),
    profile: str | None = typer.Option(None),
):
    """Start generating a full campaign and its creatives; returns IDs immediately."""
    _call(
        lambda c: c.create_campaign(
            business_id,
            prompt,
            title=title,
            format=format,
            image_resource_ids=image,
            max_creatives=max_creatives,
        ),
        profile,
    )


@campaign_app.command("rename")
def campaign_rename(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    title: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Rename a campaign."""
    _call(lambda c: c.rename_campaign(business_id, campaign_id, title), profile)


@campaign_app.command("delete")
def campaign_delete(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a campaign."""
    _call(lambda c: c.delete_campaign(business_id, campaign_id), profile)


@campaign_app.command("wait")
def campaign_wait(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    timeout: float = typer.Option(240.0),
    poll_interval: float = typer.Option(4.0),
    profile: str | None = typer.Option(None),
):
    """Wait until all creatives in a campaign finish generating."""
    _call(
        lambda c: c.wait_for_campaign(
            business_id, campaign_id, timeout_seconds=timeout, poll_interval=poll_interval
        ),
        profile,
    )


# --- creative ---


@creative_app.command("list")
def creative_list(
    business_id: str = typer.Argument(...),
    campaign_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """List creatives in a business or campaign."""
    _call(lambda c: c.list_creatives(business_id, campaign_id=campaign_id), profile)


@creative_app.command("get")
def creative_get(
    business_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get creative details, versions, copy, and rendered resource IDs."""
    _call(lambda c: c.get_creative(business_id, creative_id), profile)


@creative_app.command("generate")
def creative_generate(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    count: int = typer.Option(1, min=1, max=4),
    format: str = typer.Option("1:1"),
    profile: str | None = typer.Option(None),
):
    """Add new AI creative(s) to an existing campaign; returns creative IDs immediately."""
    _call(lambda c: c.generate_creatives(business_id, campaign_id, count=count, format=format), profile)


@creative_app.command("edit-copy")
def creative_edit_copy(
    business_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    version_id: str | None = typer.Option(None),
    header: str | None = typer.Option(None),
    description: str | None = typer.Option(None),
    cta: str | None = typer.Option(None),
    image_resource_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Edit text overlays or background image on a still creative."""
    _call(
        lambda c: c.edit_creative_copy(
            business_id,
            creative_id,
            version_id=version_id,
            header=header,
            description=description,
            call_to_action=cta,
            image_resource_id=image_resource_id,
        ),
        profile,
    )


@creative_app.command("text-overlays")
def creative_text_overlays(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    prompt: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """AI-generate header, description, and CTA text overlays."""
    _call(lambda c: c.generate_text_overlays(business_id, campaign_id=campaign_id, creative_id=creative_id, prompt=prompt), profile)


@creative_app.command("caption")
def creative_caption(
    business_id: str = typer.Argument(...),
    campaign_id: str | None = typer.Option(None),
    creative_id: str | None = typer.Option(None),
    resource_id: str | None = typer.Option(None),
    previous_caption: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """AI-generate a social caption for a creative or media resource."""
    _call(
        lambda c: c.generate_caption(
            business_id,
            campaign_id=campaign_id,
            creative_id=creative_id,
            resource_id=resource_id,
            previous_caption=previous_caption,
        ),
        profile,
    )


@creative_app.command("layout")
def creative_layout(
    business_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    version_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Fetch the editable layer layout for a still creative."""
    _call(lambda c: c.get_creative_layout(business_id, creative_id, version_id=version_id), profile)


@creative_app.command("animate")
def creative_animate(
    business_id: str = typer.Argument(...),
    campaign_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    version_id: str | None = typer.Option(None),
    title: str | None = typer.Option(None),
    with_audio: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Animate a still creative into a video creative; returns new creative ID immediately."""
    _call(
        lambda c: c.animate_creative(
            business_id,
            campaign_id,
            creative_id,
            version_id=version_id,
            title=title,
            with_audio=with_audio,
        ),
        profile,
    )


@creative_app.command("wait")
def creative_wait(
    business_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    timeout: float = typer.Option(240.0),
    poll_interval: float = typer.Option(4.0),
    profile: str | None = typer.Option(None),
):
    """Wait until a creative finishes rendering."""
    _call(lambda c: c.wait_for_creative(business_id, creative_id, timeout_seconds=timeout, poll_interval=poll_interval), profile)


@creative_app.command("delete")
def creative_delete(
    business_id: str = typer.Argument(...),
    creative_id: str = typer.Argument(...),
    campaign_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Delete a creative (and unlink it from its campaign if campaign_id is given)."""
    _call(lambda c: c.delete_creative(business_id, creative_id, campaign_id=campaign_id), profile)


# --- photoshoot ---


@photoshoot_app.command("list")
def photoshoot_list(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """List photoshoot / generated image items in a business."""
    _call(lambda c: c.list_photoshoot_images(business_id), profile)


@photoshoot_app.command("suggestions")
def photoshoot_suggestions(
    resource_id: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get recommended photoshoot product category for uploaded product image(s)."""
    _call(lambda c: c.get_photoshoot_suggestions(resource_id), profile)


@photoshoot_app.command("generate")
def photoshoot_generate(
    business_id: str = typer.Argument(...),
    product_resource_id: str | None = typer.Option(None, help="Product image resource ID."),
    template: str = typer.Option("studio", help="studio, in_use, contextual, floating, ingredient, flatlay, amazon, seasonal"),
    style_ref: list[str] | None = typer.Option(None, help="Style reference image resource ID(s)."),
    prompt: str | None = typer.Option(None, help="Custom prompt or scene instructions."),
    aspect_ratio: str = typer.Option("1:1", help="1:1, 4:5, 9:16, 16:9, or 4:1"),
    title: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Start a product photoshoot generation; returns item_id and version_id immediately."""
    _call(
        lambda c: c.generate_photoshoot(
            business_id,
            product_resource_id=product_resource_id,
            template=template,
            style_reference_ids=style_ref,
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            title=title,
        ),
        profile,
    )


# --- image ---


@image_app.command("generate")
def image_generate(
    business_id: str = typer.Argument(...),
    prompt: str = typer.Argument(...),
    count: int = typer.Option(4, min=1, max=4),
    aspect_ratio: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Generate standalone images via GenerateImage RPC."""
    _call(lambda c: c.generate_images(business_id, prompt, count=count, aspect_ratio=aspect_ratio), profile)


@image_app.command("upscale")
def image_upscale(
    resource_id: str = typer.Argument(...),
    resolution: str = typer.Option("2k", help="2k or 4k"),
    download: bool = typer.Option(False),
    out: Path | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Upscale an image resource to 2K or 4K."""
    _call(lambda c: c.upscale_image(resource_id, resolution=resolution, download=download, out_path=out), profile)


@image_app.command("extract-url")
def image_extract_url(
    url: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Extract images from a webpage URL into Pomelli resources."""
    _call(lambda c: c.extract_images_from_url(url), profile)


# --- video ---


@video_app.command("generate")
def video_generate(
    business_id: str = typer.Argument(...),
    video_type: str = typer.Option("spotlight", help="animation, spotlight, narrative, demo, or supercut"),
    image: list[str] | None = typer.Option(None, help="Input image resource ID(s)."),
    description: str = typer.Option("", help="Prompt or script guidance."),
    category: str = typer.Option("brand_education", help="brand_education, sale, new_product, seasonal_special"),
    duration: int = typer.Option(10, help="Duration in seconds (for demo/supercut)."),
    voiceover: bool = typer.Option(True),
    captions: bool = typer.Option(True),
    aspect_ratio: str | None = typer.Option(None),
    title: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Start generating a promo video or animating an image; returns item_id and version_id immediately."""
    _call(
        lambda c: c.generate_video(
            business_id,
            video_type=video_type,
            image_resource_ids=image,
            description=description,
            category=category,
            duration_seconds=duration,
            voiceover=voiceover,
            captions=captions,
            aspect_ratio=aspect_ratio,
            title=title,
        ),
        profile,
    )


@video_app.command("to-gif")
def video_to_gif(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(..., help="Video BusinessItem ID (not resource ID)."),
    download: bool = typer.Option(False),
    out: Path | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Convert a generated video item to an animated GIF."""
    _call(lambda c: c.convert_video_to_gif(business_id, item_id, download=download, out_path=out), profile)


# --- asset (VersionedAsset / Asset Studio) ---


@asset_app.command("list")
def asset_list(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """List VersionedAssets (photoshoots, promo videos, Asset Studio images)."""
    _call(lambda c: c.list_assets(business_id), profile)


@asset_app.command("get")
def asset_get(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get status, versions, and output resource IDs of a VersionedAsset."""
    _call(lambda c: c.get_asset(business_id, item_id), profile)


@asset_app.command("edit")
def asset_edit(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    prompt: str = typer.Argument(...),
    parent_version_id: str | None = typer.Option(None),
    aspect_ratio: str = typer.Option("1:1"),
    profile: str | None = typer.Option(None),
):
    """Create a new edited version of a VersionedAsset."""
    _call(
        lambda c: c.edit_asset(
            business_id,
            item_id,
            prompt,
            parent_version_id=parent_version_id,
            aspect_ratio=aspect_ratio,
        ),
        profile,
    )


@asset_app.command("wait")
def asset_wait(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    version_id: str | None = typer.Option(None),
    timeout: float = typer.Option(300.0),
    poll_interval: float = typer.Option(4.0),
    profile: str | None = typer.Option(None),
):
    """Poll a VersionedAsset until generation finishes or fails."""
    _call(
        lambda c: c.wait_for_asset(
            business_id,
            item_id,
            version_id=version_id,
            timeout_seconds=timeout,
            poll_interval=poll_interval,
        ),
        profile,
    )


@asset_app.command("delete")
def asset_delete(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a VersionedAsset."""
    _call(lambda c: c.delete_asset(business_id, item_id), profile)


# --- brandbook ---


@brandbook_app.command("get")
def brandbook_get(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get Brand Book metadata and contents."""
    _call(lambda c: c.get_brand_book(business_id), profile)


@brandbook_app.command("pdf")
def brandbook_pdf(
    business_id: str = typer.Argument(...),
    out: Path | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Download Brand Book as a PDF file."""
    _call(lambda c: c.download_brand_book_pdf(business_id, out_path=out), profile)


@brandbook_app.command("generate")
def brandbook_generate(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Trigger Brand Book generation for a business."""
    _call(lambda c: c.generate_brand_book(business_id), profile)


@brandbook_app.command("delete")
def brandbook_delete(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a business's Brand Book."""
    _call(lambda c: c.delete_brand_book(business_id), profile)


# --- website ---


@website_app.command("list")
def website_list(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """List generated Brand Website items for a business."""
    _call(lambda c: c.list_websites(business_id), profile)


@website_app.command("get")
def website_get(
    business_id: str = typer.Argument(...),
    slug: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get a published Brand Website by slug."""
    _call(lambda c: c.get_website(business_id, slug), profile)


@website_app.command("validate-slug")
def website_validate_slug(
    slug: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Validate whether a Brand Website slug is available."""
    _call(lambda c: c.validate_website_slug(slug), profile)


@website_app.command("generate")
def website_generate(
    business_id: str = typer.Argument(...),
    theme_index: int = typer.Option(0),
    profile: str | None = typer.Option(None),
):
    """Start generating a Brand Website; returns item_id and version_id immediately."""
    _call(lambda c: c.generate_website(business_id, theme_index=theme_index), profile)


@website_app.command("publish")
def website_publish(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    version_id: str | None = typer.Option(None, help="Version ID to publish, or omit to unpublish."),
    profile: str | None = typer.Option(None),
):
    """Publish or unpublish a Brand Website version."""
    _call(lambda c: c.publish_website(business_id, item_id, version_id), profile)


# --- resource ---


@resource_app.command("info")
def resource_info(
    resource_id: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get metadata and AI descriptions for resource IDs."""
    _call(lambda c: c.get_resource_info(resource_id), profile)


@resource_app.command("upload")
def resource_upload(
    file: Path = typer.Argument(...),
    mime_type: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Upload a local image or media file to Pomelli via Scotty upload."""
    _call(lambda c: c.upload_resource(file, mime_type=mime_type), profile)


@resource_app.command("download")
def resource_download(
    resource_id: str = typer.Argument(...),
    variant: str = typer.Option("resources", help="resources, thumbnails_medium, or thumbnails_small"),
    out: Path | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Download a resource (image, video, GIF) into downloads_dir."""
    _call(lambda c: c.download_resource(resource_id, variant=variant, out_path=out), profile)


@resource_app.command("render-url")
def resource_render_url(
    url: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Render a webpage screenshot into a Pomelli resource ID."""
    _call(lambda c: c.render_url(url), profile)


# --- item ---


@item_app.command("list")
def item_list(
    business_id: str = typer.Argument(...),
    item_type: str = typer.Option("campaign", help="campaign, creative, generated_image, generated_video, website, input_source, versioned_asset"),
    page_size: int = typer.Option(100),
    profile: str | None = typer.Option(None),
):
    """List raw BusinessItems by type."""
    _call(lambda c: c.list_items(business_id, item_type, page_size=page_size), profile)


@item_app.command("get")
def item_get(
    business_id: str = typer.Argument(...),
    item_id: list[str] = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Fetch one or more BusinessItems by ID."""
    _call(lambda c: c.get_items(business_id, item_id), profile)


@item_app.command("delete")
def item_delete(
    business_id: str = typer.Argument(...),
    item_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Delete a BusinessItem by ID."""
    _call(lambda c: c.delete_item(business_id, item_id), profile)


# --- agent ---


@agent_app.command("session-create")
def agent_session_create(
    business_id: str = typer.Argument(...),
    agent_type: int = typer.Option(1),
    profile: str | None = typer.Option(None),
):
    """Create a Pomelli AI agent session for a business."""
    _call(lambda c: c.create_agent_session(business_id, agent_type=agent_type), profile)


@agent_app.command("message")
def agent_message(
    business_id: str = typer.Argument(...),
    message: str = typer.Argument(...),
    session_id: str | None = typer.Option(None),
    turn_id: str = typer.Option("1"),
    agent_type: int = typer.Option(1),
    resource_id: list[str] | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Send a message to Pomelli's Business Details / Brand DNA agent."""
    _call(
        lambda c: c.agent_message(
            business_id,
            message,
            session_id=session_id,
            turn_id=turn_id,
            agent_type=agent_type,
            resource_ids=resource_id,
        ),
        profile,
    )


# --- integrations ---


@integrations_app.command("gbp-list")
def integrations_gbp_list(profile: str | None = typer.Option(None)):
    """List Google Business Profile listings for this account."""
    _call(lambda c: c.list_gbp_listings(), profile)


@integrations_app.command("gbp-link")
def integrations_gbp_link(
    business_id: str = typer.Argument(...),
    listing_name: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Link a Google Business Profile listing to a business."""
    _call(lambda c: c.link_gbp_profile(business_id, listing_name), profile)


@integrations_app.command("ads-customers")
def integrations_ads_customers(profile: str | None = typer.Option(None)):
    """List Google Ads customer accounts."""
    _call(lambda c: c.list_ads_customers(), profile)


@integrations_app.command("ads-link")
def integrations_ads_link(
    business_id: str = typer.Argument(...),
    customer_id: str | None = typer.Option(None, help="Customer ID to link, or omit with --unlink."),
    unlink: bool = typer.Option(False),
    profile: str | None = typer.Option(None),
):
    """Link or unlink a Google Ads customer account."""
    _call(
        lambda c: c.unlink_ads_customer(business_id) if unlink else c.link_ads_customer(business_id, customer_id or ""),
        profile,
    )


@integrations_app.command("ads-add-asset")
def integrations_ads_add_asset(
    business_id: str = typer.Argument(...),
    customer_id: str = typer.Argument(...),
    resource_id: str = typer.Argument(...),
    asset_name: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Export a Pomelli resource to Google Ads."""
    _call(lambda c: c.add_ads_asset(business_id, customer_id, resource_id, asset_name), profile)


@integrations_app.command("instagram-profile")
def integrations_instagram_profile(
    business_id: str | None = typer.Option(None),
    profile: str | None = typer.Option(None),
):
    """Get connected Instagram profile info."""
    _call(lambda c: c.get_instagram_profile(business_id), profile)


@integrations_app.command("composio-status")
def integrations_composio_status(
    business_id: str = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get connected Composio social accounts for a business."""
    _call(lambda c: c.get_composio_accounts(business_id), profile)


@integrations_app.command("composio-link")
def integrations_composio_link(
    business_id: str = typer.Argument(...),
    app_type: int = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Get OAuth redirect URL to link a Composio account."""
    _call(lambda c: c.composio_link_account(business_id, app_type), profile)


@integrations_app.command("composio-disconnect")
def integrations_composio_disconnect(
    business_id: str = typer.Argument(...),
    app_type: int = typer.Argument(...),
    profile: str | None = typer.Option(None),
):
    """Disconnect a Composio connected account."""
    _call(lambda c: c.composio_disconnect_account(business_id, app_type), profile)
