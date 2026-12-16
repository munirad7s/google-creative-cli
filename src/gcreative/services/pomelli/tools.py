from __future__ import annotations

from typing import Any

from gcreative.services.pomelli.client import PomelliClient


def register(mcp) -> None:
    # --- Account & Limits ---

    @mcp.tool
    def pomelli_account_get(profile: str | None = None) -> dict[str, Any]:
        """Get the signed-in Pomelli account ID, locale, and settings. Free (does not spend credits)."""
        with PomelliClient(profile=profile) as c:
            return c.get_account()

    @mcp.tool
    def pomelli_account_limits(profile: str | None = None) -> dict[str, Any]:
        """Check Pomelli generation rate limits for creative, video, image, and website generation. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_limits()

    @mcp.tool
    def pomelli_account_fonts(search: str | None = None, profile: str | None = None) -> list[str]:
        """List allowed Google Fonts for Business DNA. Optional case-insensitive `search` filter. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_allowed_fonts(search=search)

    # --- Businesses & Business DNA ---

    @mcp.tool
    def pomelli_business_list(profile: str | None = None) -> list[dict[str, Any]]:
        """List all Pomelli businesses in the account with their Business DNA summaries. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_businesses()

    @mcp.tool
    def pomelli_business_get(business_id: str | None = None, profile: str | None = None) -> dict[str, Any]:
        """Get full Business DNA (logo, colors, fonts, tone, images, catalog) for `business_id` (or active business if omitted). Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_business(business_id)

    @mcp.tool
    def pomelli_business_create(
        website_url: str,
        name: str | None = None,
        locale: str = "en-US",
        wait: bool = False,
        timeout_seconds: float = 180.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a new Pomelli business from `website_url` and start Business DNA extraction. Free (no media quota spent). Returns `business_id`; pass `wait=True` or call `pomelli_dna_wait` to wait for extraction."""
        with PomelliClient(profile=profile) as c:
            return c.create_business(
                website_url, name=name, locale=locale, wait=wait, timeout_seconds=timeout_seconds
            )

    @mcp.tool
    def pomelli_business_select(
        business_id: str,
        active: bool = True,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Set which business is active in Pomelli (`active=True` selects it). Free."""
        with PomelliClient(profile=profile) as c:
            return c.select_business(business_id, active=active)

    @mcp.tool
    def pomelli_business_delete(business_id: str, profile: str | None = None) -> dict[str, Any]:
        """Permanently delete a Pomelli business by `business_id`. Free."""
        with PomelliClient(profile=profile) as c:
            return c.delete_business(business_id)

    @mcp.tool
    def pomelli_dna_update(
        business_id: str,
        name: str | None = None,
        overview: str | None = None,
        tagline: str | None = None,
        brand_values: list[str] | None = None,
        visual_aesthetics: list[str] | None = None,
        tone_of_voice: list[str] | None = None,
        fonts: list[str] | None = None,
        colors: list[str] | None = None,
        logo_resource_id: str | None = None,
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
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Edit Business DNA fields (name, overview, tagline, values, aesthetics, tone, fonts, hex colors, logo, images, description, etc.). Free."""
        with PomelliClient(profile=profile) as c:
            return c.update_business_dna(
                business_id,
                name=name,
                overview=overview,
                tagline=tagline,
                brand_values=brand_values,
                visual_aesthetics=visual_aesthetics,
                tone_of_voice=tone_of_voice,
                fonts=fonts,
                colors=colors,
                logo_resource_id=logo_resource_id,
                logo_background=logo_background,
                website_url=website_url,
                locale=locale,
                phone_number=phone_number,
                keywords=keywords,
                merchant_description=merchant_description,
                service_area=service_area,
                brand_story=brand_story,
                add_image_resource_ids=add_image_resource_ids,
                remove_image_resource_ids=remove_image_resource_ids,
                mark_reviewed=mark_reviewed,
            )

    @mcp.tool
    def pomelli_dna_wait(
        business_id: str,
        timeout_seconds: float = 180.0,
        poll_interval: float = 3.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Poll `business_id` until Business DNA extraction finishes (state leaves 'extracting'). Free."""
        with PomelliClient(profile=profile) as c:
            return c.wait_for_business(
                business_id, timeout_seconds=timeout_seconds, poll_interval=poll_interval
            )

    @mcp.tool
    def pomelli_dna_infer_characters(business_id: str, profile: str | None = None) -> dict[str, Any]:
        """Infer brand character/model attributes from Business DNA. Free."""
        with PomelliClient(profile=profile) as c:
            return c.infer_character_attributes(business_id)

    # --- Catalog ---

    @mcp.tool
    def pomelli_catalog_list(business_id: str, profile: str | None = None) -> list[dict[str, Any]]:
        """List products in a business's catalog. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_catalog_products(business_id)

    @mcp.tool
    def pomelli_catalog_add(
        business_id: str,
        title: str | None = None,
        description: str | None = None,
        url: str | None = None,
        image_resource_ids: list[str] | None = None,
        extract_from_url: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Add a product manually (`title`, `description`, `image_resource_ids`) or scraped from `extract_from_url`. Free."""
        with PomelliClient(profile=profile) as c:
            return c.add_catalog_product(
                business_id,
                title=title,
                description=description,
                url=url,
                image_resource_ids=image_resource_ids,
                extract_from_url=extract_from_url,
            )

    @mcp.tool
    def pomelli_catalog_delete(
        business_id: str,
        product_id: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Remove a product from the business catalog. Free."""
        with PomelliClient(profile=profile) as c:
            return c.delete_catalog_product(business_id, product_id)

    # --- Campaigns ---

    @mcp.tool
    def pomelli_campaign_list(business_id: str, profile: str | None = None) -> list[dict[str, Any]]:
        """List all campaigns in a business. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_campaigns(business_id)

    @mcp.tool
    def pomelli_campaign_get(
        business_id: str,
        campaign_id: str,
        include_creatives: bool = True,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Get a campaign's status, metadata, and creatives. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_campaign(business_id, campaign_id, include_creatives=include_creatives)

    @mcp.tool
    def pomelli_campaign_suggest(
        business_id: str,
        count: int = 3,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Generate AI campaign suggestions from Business DNA. Free (does not generate creatives)."""
        with PomelliClient(profile=profile) as c:
            return c.suggest_campaigns(business_id, count=count)

    @mcp.tool
    def pomelli_campaign_ideas(
        business_id: str,
        prompt: str,
        count: int = 1,
        format: str = "1:1",
        image_resource_ids: list[str] | None = None,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Generate campaign brief ideas from a `prompt` and `format` ('1:1', '9:16', '4:5', '16:9', '4:1'). Free."""
        with PomelliClient(profile=profile) as c:
            return c.generate_campaign_ideas(
                business_id,
                prompt,
                count=count,
                format=format,
                image_resource_ids=image_resource_ids,
            )

    @mcp.tool
    def pomelli_campaign_create(
        business_id: str,
        prompt: str,
        title: str | None = None,
        format: str = "1:1",
        image_resource_ids: list[str] | None = None,
        max_creatives: int | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate a new campaign and start rendering creatives. SPENDS creative generation quota. Returns `campaign_id` and `creative_ids` immediately; poll with `pomelli_campaign_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.create_campaign(
                business_id,
                prompt,
                title=title,
                format=format,
                image_resource_ids=image_resource_ids,
                max_creatives=max_creatives,
            )

    @mcp.tool
    def pomelli_campaign_wait(
        business_id: str,
        campaign_id: str,
        timeout_seconds: float = 240.0,
        poll_interval: float = 4.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Wait until all creatives in `campaign_id` finish generating or fail. Free."""
        with PomelliClient(profile=profile) as c:
            return c.wait_for_campaign(
                business_id,
                campaign_id,
                timeout_seconds=timeout_seconds,
                poll_interval=poll_interval,
            )

    @mcp.tool
    def pomelli_campaign_rename(
        business_id: str,
        campaign_id: str,
        title: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Rename a campaign. Free."""
        with PomelliClient(profile=profile) as c:
            return c.rename_campaign(business_id, campaign_id, title)

    @mcp.tool
    def pomelli_campaign_delete(
        business_id: str,
        campaign_id: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Delete a campaign by ID. Free."""
        with PomelliClient(profile=profile) as c:
            return c.delete_campaign(business_id, campaign_id)

    # --- Creatives ---

    @mcp.tool
    def pomelli_creative_list(
        business_id: str,
        campaign_id: str | None = None,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List creatives in a business (or inside a specific `campaign_id`). Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_creatives(business_id, campaign_id=campaign_id)

    @mcp.tool
    def pomelli_creative_get(
        business_id: str,
        creative_id: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Get a creative's versions, copy (header, description, CTA), status, and rendered resource IDs. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_creative(business_id, creative_id)

    @mcp.tool
    def pomelli_creative_generate(
        business_id: str,
        campaign_id: str,
        count: int = 1,
        format: str = "1:1",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate additional creative(s) in an existing campaign. SPENDS creative generation quota. Returns `creative_ids` immediately; poll with `pomelli_creative_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.generate_creatives(business_id, campaign_id, count=count, format=format)

    @mcp.tool
    def pomelli_creative_edit_copy(
        business_id: str,
        creative_id: str,
        header: str | None = None,
        description: str | None = None,
        call_to_action: str | None = None,
        image_resource_id: str | None = None,
        version_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Edit header, description, CTA, or background image on a still creative. Free (triggers re-render)."""
        with PomelliClient(profile=profile) as c:
            return c.edit_creative_copy(
                business_id,
                creative_id,
                version_id=version_id,
                header=header,
                description=description,
                call_to_action=call_to_action,
                image_resource_id=image_resource_id,
            )

    @mcp.tool
    def pomelli_creative_text_overlays(
        business_id: str,
        campaign_id: str,
        creative_id: str,
        prompt: str,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """AI-generate header, description, and CTA text overlay suggestions for a creative. Free."""
        with PomelliClient(profile=profile) as c:
            return c.generate_text_overlays(
                business_id, campaign_id=campaign_id, creative_id=creative_id, prompt=prompt
            )

    @mcp.tool
    def pomelli_creative_caption(
        business_id: str,
        campaign_id: str | None = None,
        creative_id: str | None = None,
        resource_id: str | None = None,
        previous_caption: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """AI-generate a social media caption for a creative (`campaign_id` + `creative_id`) or `resource_id`. Free."""
        with PomelliClient(profile=profile) as c:
            return c.generate_caption(
                business_id,
                campaign_id=campaign_id,
                creative_id=creative_id,
                resource_id=resource_id,
                previous_caption=previous_caption,
            )

    @mcp.tool
    def pomelli_creative_layout(
        business_id: str,
        creative_id: str,
        version_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Get the editable layer layout for a still creative. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_creative_layout(business_id, creative_id, version_id=version_id)

    @mcp.tool
    def pomelli_creative_animate(
        business_id: str,
        campaign_id: str,
        creative_id: str,
        version_id: str | None = None,
        title: str | None = None,
        with_audio: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Animate a still creative into a video creative. SPENDS video generation quota. Returns new `creative_id` immediately; poll with `pomelli_creative_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.animate_creative(
                business_id,
                campaign_id,
                creative_id,
                version_id=version_id,
                title=title,
                with_audio=with_audio,
            )

    @mcp.tool
    def pomelli_creative_wait(
        business_id: str,
        creative_id: str,
        timeout_seconds: float = 240.0,
        poll_interval: float = 4.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Poll `creative_id` until its latest version finishes rendering or fails. Free."""
        with PomelliClient(profile=profile) as c:
            return c.wait_for_creative(
                business_id, creative_id, timeout_seconds=timeout_seconds, poll_interval=poll_interval
            )

    @mcp.tool
    def pomelli_creative_delete(
        business_id: str,
        creative_id: str,
        campaign_id: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Delete a creative (and unlink from `campaign_id` if provided). Free."""
        with PomelliClient(profile=profile) as c:
            return c.delete_creative(business_id, creative_id, campaign_id=campaign_id)

    # --- Photoshoot & Images ---

    @mcp.tool
    def pomelli_photoshoot_list(
        business_id: str,
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """List photoshoot / generated image items in a business. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_photoshoot_images(business_id)

    @mcp.tool
    def pomelli_photoshoot_suggestions(
        resource_ids: list[str],
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Get recommended photoshoot scene category for product image resource ID(s). Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_photoshoot_suggestions(resource_ids)

    @mcp.tool
    def pomelli_photoshoot_generate(
        business_id: str,
        product_resource_id: str | None = None,
        template: str = "studio",
        style_reference_ids: list[str] | None = None,
        prompt: str | None = None,
        aspect_ratio: str = "1:1",
        title: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start a product photoshoot or image asset generation. SPENDS image generation quota. Templates: studio, in_use, contextual, floating, ingredient, flatlay, amazon, seasonal. Returns `item_id` and `version_id` immediately; poll with `pomelli_asset_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.generate_photoshoot(
                business_id,
                product_resource_id=product_resource_id,
                template=template,
                style_reference_ids=style_reference_ids,
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                title=title,
            )

    @mcp.tool
    def pomelli_image_generate(
        business_id: str,
        prompt: str,
        count: int = 4,
        aspect_ratio: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Generate standalone images via GenerateImage RPC. SPENDS image generation quota."""
        with PomelliClient(profile=profile) as c:
            return c.generate_images(business_id, prompt, count=count, aspect_ratio=aspect_ratio)

    @mcp.tool
    def pomelli_image_upscale(
        resource_id: str,
        resolution: str = "2k",
        download: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Upscale an image resource to '2k' or '4k'. Optionally downloads to downloads_dir."""
        with PomelliClient(profile=profile) as c:
            return c.upscale_image(resource_id, resolution=resolution, download=download)

    @mcp.tool
    def pomelli_image_extract_url(url: str, profile: str | None = None) -> list[dict[str, Any]]:
        """Extract images from a webpage URL into Pomelli resource IDs. Free."""
        with PomelliClient(profile=profile) as c:
            return c.extract_images_from_url(url)

    # --- Promo Videos ---

    @mcp.tool
    def pomelli_video_generate(
        business_id: str,
        video_type: str = "spotlight",
        image_resource_ids: list[str] | None = None,
        description: str = "",
        category: str = "brand_education",
        duration_seconds: int = 10,
        voiceover: bool = True,
        captions: bool = True,
        aspect_ratio: str | None = None,
        title: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start generating a promo video or image animation. SPENDS video generation quota. `video_type`: 'animation', 'spotlight', 'narrative', 'demo', or 'supercut'. Returns `item_id` and `version_id` immediately; poll with `pomelli_asset_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.generate_video(
                business_id,
                video_type=video_type,
                image_resource_ids=image_resource_ids,
                description=description,
                category=category,
                duration_seconds=duration_seconds,
                voiceover=voiceover,
                captions=captions,
                aspect_ratio=aspect_ratio,
                title=title,
            )

    @mcp.tool
    def pomelli_video_to_gif(
        business_id: str,
        item_id: str,
        download: bool = False,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Convert a generated video BusinessItem (`item_id`) into an animated GIF. Optionally downloads to downloads_dir. Free."""
        with PomelliClient(profile=profile) as c:
            return c.convert_video_to_gif(business_id, item_id, download=download)

    # --- Versioned Assets (Asset Studio) ---

    @mcp.tool
    def pomelli_asset_list(business_id: str, profile: str | None = None) -> list[dict[str, Any]]:
        """List all VersionedAssets (photoshoots, promo videos, Asset Studio images) in a business. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_assets(business_id)

    @mcp.tool
    def pomelli_asset_get(business_id: str, item_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get status, versions, and output resource IDs of a VersionedAsset. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_asset(business_id, item_id)

    @mcp.tool
    def pomelli_asset_edit(
        business_id: str,
        item_id: str,
        prompt: str,
        parent_version_id: str | None = None,
        aspect_ratio: str = "1:1",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Create a new edited version of an existing photoshoot/video asset using `prompt`. SPENDS image or video quota. Returns `version_id` immediately; poll with `pomelli_asset_wait`."""
        with PomelliClient(profile=profile) as c:
            return c.edit_asset(
                business_id,
                item_id,
                prompt,
                parent_version_id=parent_version_id,
                aspect_ratio=aspect_ratio,
            )

    @mcp.tool
    def pomelli_asset_wait(
        business_id: str,
        item_id: str,
        version_id: str | None = None,
        timeout_seconds: float = 300.0,
        poll_interval: float = 4.0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Poll a VersionedAsset (photoshoot, promo video, image) until generation finishes ('ready') or fails. Free."""
        with PomelliClient(profile=profile) as c:
            return c.wait_for_asset(
                business_id,
                item_id,
                version_id=version_id,
                timeout_seconds=timeout_seconds,
                poll_interval=poll_interval,
            )

    @mcp.tool
    def pomelli_asset_delete(business_id: str, item_id: str, profile: str | None = None) -> dict[str, Any]:
        """Delete a VersionedAsset by ID. Free."""
        with PomelliClient(profile=profile) as c:
            return c.delete_asset(business_id, item_id)

    # --- Brand Book & Website ---

    @mcp.tool
    def pomelli_brandbook_get(business_id: str, profile: str | None = None) -> dict[str, Any]:
        """Get a business's Brand Book contents. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_brand_book(business_id)

    @mcp.tool
    def pomelli_brandbook_pdf(business_id: str, profile: str | None = None) -> dict[str, Any]:
        """Download a business's Brand Book as a PDF into downloads_dir and return the file path. Free."""
        with PomelliClient(profile=profile) as c:
            return c.download_brand_book_pdf(business_id)

    @mcp.tool
    def pomelli_brandbook_generate(business_id: str, profile: str | None = None) -> dict[str, Any]:
        """Trigger Brand Book generation for a business. Free."""
        with PomelliClient(profile=profile) as c:
            return c.generate_brand_book(business_id)

    @mcp.tool
    def pomelli_website_list(business_id: str, profile: str | None = None) -> list[dict[str, Any]]:
        """List generated Brand Website items for a business. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_websites(business_id)

    @mcp.tool
    def pomelli_website_validate_slug(slug: str, profile: str | None = None) -> dict[str, Any]:
        """Check whether a Brand Website slug is valid and available. Free."""
        with PomelliClient(profile=profile) as c:
            return c.validate_website_slug(slug)

    @mcp.tool
    def pomelli_website_generate(
        business_id: str,
        theme_index: int = 0,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Start generating a Brand Website. SPENDS website generation quota. Returns `item_id` and `version_id` immediately."""
        with PomelliClient(profile=profile) as c:
            return c.generate_website(business_id, theme_index=theme_index)

    # --- Resources, Items & Agent ---

    @mcp.tool
    def pomelli_resource_info(
        resource_ids: list[str],
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get MIME types and AI descriptions for Pomelli resource IDs. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_resource_info(resource_ids)

    @mcp.tool
    def pomelli_resource_upload(
        file_path: str,
        mime_type: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Upload a local image/media file to Pomelli via Scotty upload and return its `resource_id`. Free."""
        with PomelliClient(profile=profile) as c:
            return c.upload_resource(file_path, mime_type=mime_type)

    @mcp.tool
    def pomelli_resource_download(
        resource_id: str,
        variant: str = "resources",
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Download a Pomelli resource ('resources', 'thumbnails_medium', or 'thumbnails_small') into downloads_dir and return the file path. Free."""
        with PomelliClient(profile=profile) as c:
            return c.download_resource(resource_id, variant=variant)

    @mcp.tool
    def pomelli_resource_render_url(url: str, profile: str | None = None) -> dict[str, Any]:
        """Render a webpage screenshot into a Pomelli resource ID. Free."""
        with PomelliClient(profile=profile) as c:
            return c.render_url(url)

    @mcp.tool
    def pomelli_item_list(
        business_id: str,
        item_type: str = "campaign",
        page_size: int = 100,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """List BusinessItems by `item_type` ('campaign', 'creative', 'generated_image', 'generated_video', 'website', 'input_source', 'versioned_asset'). Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_items(business_id, item_type, page_size=page_size)

    @mcp.tool
    def pomelli_item_get(
        business_id: str,
        item_ids: list[str],
        profile: str | None = None,
    ) -> list[dict[str, Any]]:
        """Get one or more BusinessItems by ID. Free."""
        with PomelliClient(profile=profile) as c:
            return c.get_items(business_id, item_ids)

    @mcp.tool
    def pomelli_agent_message(
        business_id: str,
        message: str,
        session_id: str | None = None,
        turn_id: str = "1",
        agent_type: int = 1,
        resource_ids: list[str] | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """Chat with Pomelli's Business Details / Brand DNA agent (`CreateAgentSession` + `StreamMessageAgent`). Free."""
        with PomelliClient(profile=profile) as c:
            return c.agent_message(
                business_id,
                message,
                session_id=session_id,
                turn_id=turn_id,
                agent_type=agent_type,
                resource_ids=resource_ids,
            )

    # --- Integrations ---

    @mcp.tool
    def pomelli_integrations_gbp_list(profile: str | None = None) -> list[dict[str, Any]]:
        """List Google Business Profile listings available to link. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_gbp_listings()

    @mcp.tool
    def pomelli_integrations_ads_customers(profile: str | None = None) -> list[dict[str, Any]]:
        """List Google Ads customer accounts available to link. Free."""
        with PomelliClient(profile=profile) as c:
            return c.list_ads_customers()

    # --- Added for parity with the CLI ---

    @mcp.tool
    def pomelli_account_allocate_ids(count: int = 1, profile: str | None = None) -> Any:
        """Allocate server IDs. Args: count."""
        with PomelliClient(profile=profile) as c:
            return {"ids": c.allocate_ids(count)}

    @mcp.tool
    def pomelli_account_settings_update(
        locale: str | None = None, watermark: bool | None = None, profile: str | None = None
    ) -> Any:
        """Update account settings (locale or watermark preference). Args: locale, watermark."""
        with PomelliClient(profile=profile) as c:
            return c.update_account_settings(locale=locale, watermark_enabled=watermark)

    @mcp.tool
    def pomelli_dna_extract_url(
        business_id: str,
        website_url: str,
        locale: str = "en-US",
        reset: bool = False,
        profile: str | None = None,
    ) -> Any:
        """Extract Business DNA from a website URL. Args: business_id, website_url, locale, reset."""
        with PomelliClient(profile=profile) as c:
            return c.extract_dna_from_url(business_id, website_url, locale=locale, reset=reset)

    @mcp.tool
    def pomelli_catalog_update(
        business_id: str,
        product_id: str,
        title: str | None = None,
        description: str | None = None,
        url: str | None = None,
        add_image: list[str] | None = None,
        remove_image: list[str] | None = None,
        profile: str | None = None,
    ) -> Any:
        """Update a catalog product. Args: business_id, product_id, title, description, url, add_image, remove_image."""
        with PomelliClient(profile=profile) as c:
            return c.update_catalog_product(
                business_id,
                product_id,
                title=title,
                description=description,
                url=url,
                add_image_resource_ids=add_image,
                remove_image_resource_ids=remove_image,
            )

    @mcp.tool
    def pomelli_catalog_generate(business_id: str, profile: str | None = None) -> Any:
        """Trigger automatic product catalog extraction from the business website. Args: business_id."""
        with PomelliClient(profile=profile) as c:
            return c.generate_catalog(business_id)

    @mcp.tool
    def pomelli_brandbook_delete(business_id: str, profile: str | None = None) -> Any:
        """Delete a business's Brand Book. Args: business_id. Cannot be undone."""
        with PomelliClient(profile=profile) as c:
            return c.delete_brand_book(business_id)

    @mcp.tool
    def pomelli_website_get(business_id: str, slug: str, profile: str | None = None) -> Any:
        """Get a published Brand Website by slug. Args: business_id, slug."""
        with PomelliClient(profile=profile) as c:
            return c.get_website(business_id, slug)

    @mcp.tool
    def pomelli_website_publish(
        business_id: str, item_id: str, version_id: str | None = None, profile: str | None = None
    ) -> Any:
        """Publish or unpublish a Brand Website version. Args: business_id, item_id, version_id (Version ID to publish, or omit to unpublish.). Publishing makes the website public on the internet; omitting version_id unpublishes it."""
        with PomelliClient(profile=profile) as c:
            return c.publish_website(business_id, item_id, version_id)

    @mcp.tool
    def pomelli_item_delete(business_id: str, item_id: str, profile: str | None = None) -> Any:
        """Delete a BusinessItem by ID. Args: business_id, item_id. Cannot be undone."""
        with PomelliClient(profile=profile) as c:
            return c.delete_item(business_id, item_id)

    @mcp.tool
    def pomelli_agent_session_create(
        business_id: str, agent_type: int = 1, profile: str | None = None
    ) -> Any:
        """Create a Pomelli AI agent session for a business. Args: business_id, agent_type."""
        with PomelliClient(profile=profile) as c:
            return c.create_agent_session(business_id, agent_type=agent_type)

    @mcp.tool
    def pomelli_integrations_gbp_link(business_id: str, listing_name: str, profile: str | None = None) -> Any:
        """Link a Google Business Profile listing to a business. Args: business_id, listing_name. Changes which Business Profile listing is connected."""
        with PomelliClient(profile=profile) as c:
            return c.link_gbp_profile(business_id, listing_name)

    @mcp.tool
    def pomelli_integrations_ads_link(
        business_id: str, customer_id: str | None = None, unlink: bool = False, profile: str | None = None
    ) -> Any:
        """Link or unlink a Google Ads customer account. Args: business_id, customer_id (Customer ID to link, or omit with unlink=true.), unlink. Changes which Google Ads account is connected."""
        with PomelliClient(profile=profile) as c:
            return (
                c.unlink_ads_customer(business_id)
                if unlink
                else c.link_ads_customer(business_id, customer_id or "")
            )

    @mcp.tool
    def pomelli_integrations_ads_add_asset(
        business_id: str, customer_id: str, resource_id: str, asset_name: str, profile: str | None = None
    ) -> Any:
        """Export a Pomelli resource to Google Ads. Args: business_id, customer_id, resource_id, asset_name. Sends the resource into that Google Ads account."""
        with PomelliClient(profile=profile) as c:
            return c.add_ads_asset(business_id, customer_id, resource_id, asset_name)

    @mcp.tool
    def pomelli_integrations_instagram_profile(
        business_id: str | None = None, profile: str | None = None
    ) -> Any:
        """Get connected Instagram profile info. Args: business_id."""
        with PomelliClient(profile=profile) as c:
            return c.get_instagram_profile(business_id)

    @mcp.tool
    def pomelli_integrations_composio_status(business_id: str, profile: str | None = None) -> Any:
        """Get connected Composio social accounts for a business. Args: business_id."""
        with PomelliClient(profile=profile) as c:
            return c.get_composio_accounts(business_id)

    @mcp.tool
    def pomelli_integrations_composio_link(
        business_id: str, app_type: int, profile: str | None = None
    ) -> Any:
        """Get OAuth redirect URL to link a Composio account. Args: business_id, app_type."""
        with PomelliClient(profile=profile) as c:
            return c.composio_link_account(business_id, app_type)

    @mcp.tool
    def pomelli_integrations_composio_disconnect(
        business_id: str, app_type: int, profile: str | None = None
    ) -> Any:
        """Disconnect a Composio connected account. Args: business_id, app_type. Removes the social account connection."""
        with PomelliClient(profile=profile) as c:
            return c.composio_disconnect_account(business_id, app_type)
