# Pomelli by Google Labs (`pomelli`)

Service key: `pomelli`  
Web app: `https://labs.google.com/pomelli/`  
RPC service: `https://labssage-pa.clients6.google.com/$rpc/google.internal.labs.sage.v1.LabsSageService/<Method>`  
Wire format: `application/json+protobuf` (1-indexed protobuf field `N` maps to JSON array index `N - 1`; booleans serialize as `1`/`0`).

## Authentication & Runtime Discovery

1. **Google session cookies (`GoogleSession`)**: Standard Google login cookies (`SAPISID`, `__Secure-1PAPISID`, `__Secure-3PAPISID`, `SID`, etc.) from the saved Chrome profile.
2. **Authorization header**: `SAPISIDHASH` / `SAPISID1PHASH` / `SAPISID3PHASH` computed for origin `https://labs.google.com`.
3. **Runtime API key & config discovery**: `GET https://labs.google.com/pomelli/` embeds a base64-encoded protobuf in `window.BETTANY_CONFIG = '...'` containing:
   - RPC host (`labssage-pa.clients6.google.com`, protobuf field 13)
   - API key (`X-Goog-Api-Key`, protobuf field 14; read at runtime from `window.BETTANY_CONFIG` on the Pomelli page)
   - Origin (`https://labs.google.com`, protobuf field 15)
   - Feature flags (e.g. `enable_video_2026Q4`, `enable_kodak`, `enable_octopus`, `enable_mars`, `sage_enable_business_details_agent`, `sage_enable_create_brandbook_action`, `punctual_v2`, `enable_drive_integration`, `enable_character_attributes`)
4. **RPC headers** from the `zFb` and `AFb` interceptors in `app_bundle.js`
   - `Content-Type: application/json+protobuf`
   - `X-Goog-Api-Key: <key>`
   - `X-Goog-AuthUser: 0`
   - `X-User-Agent: grpc-web-javascript/0.1`
   - `X-Goog-Encode-Response-If-Executable: base64`
   - `Origin: https://labs.google.com` / `Referer: https://labs.google.com/`
   - `Authorization: SAPISIDHASH ...`
5. **Bot checks / WAA**: `waa-pa.clients6.google.com/$rpc/google.internal.waa.v1.Waa/{Create,Ping}` runs on page load using a separate API key solely for Google's OneGoogle top bar (`gbar_`). None of the 47 `LabsSageService` RPCs, Scotty uploads, or resource downloads carry WAA, reCAPTCHA, or BotGuard tokens. All implemented operations run over plain HTTP.
6. **File uploads & downloads**:
   - **Upload (Scotty resumable)**: `POST https://labs.google.com/pomelli_uploads/resource?authuser=0` with cookies, `X-Goog-Upload-Protocol: resumable`, `X-Goog-Upload-Command: start`, `X-Goog-Upload-Header-Content-Length`, `X-Goog-Upload-File-Name` (base64 UTF-8), `X-Goog-Upload-Content-Type`, followed by `POST <X-Goog-Upload-URL>` with `X-Goog-Upload-Command: upload, finalize` and `X-Goog-Upload-Offset: 0`. Returns JSON `{"id": "<resource_id>", "mimeType": "..."}`.
   - **Download**: `GET https://labs.google.com/pomelli_downloads/accounts/{account_id}/{variant}/{resource_id}?authuser=0` with cookies, where `variant` is `resources`, `thumbnails_medium`, or `thumbnails_small`. Website assets use `/pomelli_downloads/websites/{slug}/resources/{resource_id}?authuser=0`.
7. **Live updates / waiting**: The web UI subscribes to `signaler-pa.clients6.google.com/punctual/multi-watch/channel` (`business-<id>`, `sage-limits-v2-<account_id>`). The CLI/MCP client polls `GetBusiness` and `GetBusinessItems` (`wait_for_business`, `wait_for_campaign`, `wait_for_creative`, `wait_for_asset`) over plain HTTP until terminal state (`ready=2` or `failed=3`).

---

## Features and RPCs

The routes in `sage/app_bundle.js` include `onboarding`, `review`, `bdna` (`bdna/business-details`, `bdna/assets`, `bdna/catalog`), `campaigns` (`campaigns/create/:campaignId`, `campaigns/:campaignId`, `campaigns/:campaignId/:creativeId`, `campaigns/:campaignId/:creativeId/layout_editor/:creativeVersionId`), `photoshoot`, `video` (`:assetId`), `asset-studio` (`:assetId`), `brand-book` (`brand-book/preview`), `website`.

### 1. Account, Limits, Fonts & IDs

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Get account & settings | http | `LabsSageService/GetAccount` | `[]` | `[1: account_id, 2: settings(26=locale, 27=watermark)]` |
| Update account settings | http | `LabsSageService/UpdateAccountSettings` | `[1: field_mask[], 2: settings_msg]` | `[1: updated_settings]` |
| Get generation rate limits | http | `LabsSageService/GetLimitInfo` | `[]` | `[1: creative_ok, 2: video_ok, 3: image_ok, 4: website_ok, 5: extra_ok, 6..9: period(0=none,1=daily,2=monthly)]` |
| List allowed Google Fonts | http | `LabsSageService/GetAllowedFonts` | `[]` | `[1: font_names[]]` (1,959 fonts) |
| Allocate server IDs | http | `LabsSageService/AllocateIds` | `[1: count]` | `[1: ids[]]` |

### 2. Businesses, Business DNA & Catalog

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| List businesses | http | `LabsSageService/ListBusinesses` | `[]` | `[1: Business[]]` |
| Get business & DNA | http | `LabsSageService/GetBusiness` | `[1?: business_id, 2?: include_inactive(1)]` (empty `[]` returns active business or allocates a new empty one when none is active) | `[1: Business(1=id, 3=ver, 4=created, 5=updated, 6=Profile)]` |
| Create business from URL | http | `MutateBusiness` (deactivate prev) + `GetBusiness([])` + `MutateBusiness` (reset + extract URL) | `MutateBusiness`: `[1: business_id, 2: BusinessMutation[]]` (`field 27=[0/1]` active, `field 5=[]` reset, `field 41=[url, locale]` extract) | `[1: Business]` (`Profile.21` state: `0=empty, 1=extracting, 2=ready_for_review, 3=failed, 4=reviewed`) |
| Select / switch active business | http | `LabsSageService/MutateBusiness` | `[1: business_id, 2: [{27: [1 or 0]}]]` | `[1: Business]` |
| Delete business | http | `LabsSageService/DeleteBusiness` | `[1: business_id]` | `{}` |
| Edit Business DNA properties | http | `LabsSageService/MutateBusiness` | `field 1`: SetProperty `[1: prop_id, 2: Value(1=bool,3=str,4=[str[]],5=ResourceRef)]`, `field 50: [null,null,1]` (user metadata). `prop_id`: `1=name, 2=overview, 3=tagline, 4=brand_values, 5=visual_aesthetics, 6=tone_of_voice, 7=logo, 8=website_url, 9=fonts, 10=logo_background, 11=locale, 12=industries, 13=address, 14=phone, 15=hours, 16=keywords, 17=reviews, 18=social_links, 19=cta_links, 20=merchant_description, 21..23=character_attrs, 24=target_markets, 25=service_area, 26=brand_story`. `field 3`: set colors `[[[hex], ...]]`. `field 6`/`7`/`8`: add/delete/index images. `field 10`: mark reviewed. | `[1: Business]` |
| Extract DNA from uploaded resources | http | `LabsSageService/MutateBusiness` | `field 30`: `[1: resource_ids[], 2: locale]` | `[1: Business]` |
| Infer brand character attributes | http | `LabsSageService/InferCharacterAttributes` | `[1: business_id]` | `[1: CharacterAttributes]` |
| Catalog list / add / update / delete / auto-generate | http | `GetBusiness` / `MutateBusiness` / `ExtractProductFromUrl` | `MutateBusiness`: `14=addProduct`, `15=deleteProduct`, `16=addProductImages`, `17=removeProductImages`, `20=updateProductProperty(1=title,2=desc,3=url)`, `22=generateCatalog`, `38=replaceCatalog`. `ExtractProductFromUrl`: `[1: url]` -> `[1: Product, 2: failed, 3: errors]`. | `[1: Business]` |

### 3. Business Items (Unified Storage Model)

`ListBusinessItems`: `[1: business_id, 3: page_size, 4?: page_token, 5: item_type]` -> `[1: BusinessItem[], 2?: next_page_token]`.  
`GetBusinessItems`: `[1: business_id, 2: item_ids[]]` -> `[1: BusinessItem[]]`.  
`CreateBusinessItem`: `[1: business_id, 2: ItemData(1=title, 11..19=typed_oneof), 3: item_id, 4?: initial_mutations[]]` -> `[1: BusinessItem]`.  
`MutateBusinessItem`: `[1: business_id, 2: item_id, 3: BusinessItemMutation[]]` -> `[1: BusinessItem]`.  
`DeleteBusinessItem`: `[1: business_id, 2: item_id]` -> `{}`.

Item types (`ListBusinessItems.5` / `ItemData` oneof field):
- `1` / `11`: Campaign (`rL`)
- `2` / `12`: Creative (`yN` -> versions `VI` -> still `PI` (10) or animated `SI` (11))
- `3` / `13`: GeneratedImageAsset (`vN` — Photoshoot & prompt images)
- `4` / `14`: GeneratedVideoAsset (`wN` — legacy video animation)
- `5` / `15`: Website (`ON` -> versions `jK`)
- `7` / `17`: InputSource (`gK` — Brand DNA uploaded documents/sources)
- `9` / `19`: VersionedAsset (`MN` -> versions `IN` -> spec `xM`: `1=video(gM)`, `3=creative(mK)`, `4=image(wK)`, `5=website`)

### 4. Campaigns & Creatives

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| List / get / rename / delete campaigns | http | `ListBusinessItems(type=1)`, `GetBusinessItems`, `MutateBusinessItem(field 1)`, `DeleteBusinessItem` | Campaign `ItemData.11`: `1=desc, 2=creative_ids[], 3=prompt, 9=status, 10=anchor_creative_id, 23=frames[]` | Parsed campaign + creatives |
| Campaign suggestions | http | `LabsSageService/GenerateCampaignSuggestions` | `[1: business_id, 2: count, 3: allocated_ids[]]` | `[1: CampaignIdea[](3=id, 11=title, 12=desc, 13=goal, 15=brief)]` |
| Campaign ideas from prompt | http | `LabsSageService/GenerateCampaignIdeas` | `[1: business_id, 2: count, 5: ids[], 6: Params(1=prompt, 2=products[], 3=images[], 4=format)]` | `[1: CampaignIdea[]]` |
| Generate full campaign + creatives | http | `GenerateCampaign` + `CreateBusinessItem` + `GenerateCreativeIdeaFromCreativeFrame` + `MutateBusinessItem(field 10)` | `GenerateCampaign`: `[1: business_id, 2: idea]`. Frame -> `GenerateCreativeIdeaFromCreativeFrame`: `[1: bid, 2: camp_id, 3: cr_id, 4: frame]`. Render trigger: `MutateBusinessItem` `field 10=[version_id]`. Formats: `1=1:1, 2=9:16, 3=4:5, 4=16:9, 5=4:1`. | `campaign_id`, `creative_ids[]`; poll via `wait_for_campaign` |
| Add creatives to existing campaign | http | `GenerateCreativeIdeas` + `CreateBusinessItem` + `MutateBusinessItem(field 10)` | `[1: bid, 2: camp_id, 3: count, 5: ids[], 6: Params(5=format)]` | `creative_ids[]` |
| Edit creative copy / background image | http | `LabsSageService/MutateBusinessItem` | `field 3` (`UpdateStillCreative`): `[1: version_id, 2: StillCreative(1=img,3=header,4=desc,5=cta), 3: mask(1=img,3=header,4=desc,10=cta)]` | Updated `BusinessItem` |
| AI text overlay copy suggestions | http | `LabsSageService/GenerateTextOverlays` | `[1: business_id, 3: campaign_id, 4: creative_id, 5: prompt]` | `[3: [header], 4: [description], 5: [call_to_action]]` |
| AI social caption | http | `LabsSageService/GenerateCaption` | `[1: bid, 6: [camp_id, cr_id] OR 7: [res_id], 8?: prev_caption]` | `[1: caption, 2: errors]` |
| Fetch editable layout layers | http | `LabsSageService/GetStillCreativeEditableLayout` | `[1: bid, 2: creative_id, 4: StillCreative]` | `[1: EditableLayout]` |
| Animate still creative | http | `CreateBusinessItem` (animated `SI`) + `MutateBusinessItem(field 15)` | `SI`: `[5: StillCreative, 7: with_audio]`; trigger `field 15=[version_id]` | New animated `creative_id` |

### 5. Photoshoot, Images & Asset Studio

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Photoshoot product category suggestions | http | `LabsSageService/GetPhotoshootSuggestions` | `[1: resource_ids[]]` | `[1: product_category_enum]` |
| Generate photoshoot / prompt image | http | `CreateBusinessItem(type=3, XN.13)` + `MutateBusinessItem(field 21 = hN)` (also supports `VersionedAsset` `XN.19` + `field 36` when account flag `lV(64)` is enabled) | `hN`: `[3: aspect_ratio(1=9:16,2=4:5,3=1:1,4=16:9,5=4:1), 6: ProductTemplate(1=[prod_ref], 4=[tpl_enum, prompt]), 8: InterleavedChunks([1=[idx, text/img]]), 9: StyleRef([prod_ref, refs[], bid, bool])]`. Templates: `2=in_use, 3=contextual, 4=seasonal, 5=studio, 6=floating, 8=ingredient, 9=flatlay, 12=amazon`. | `item_id`; poll via `wait_for_asset` -> `generated_image.resource` |
| Standalone image generation | http | `LabsSageService/GenerateImage` | `[1: prompt, 3: count, 4?: aspect_ratio, 5: business_id]` | `[3: [{1: ResourceRef, 2: failed, 3: errors}]]` |
| Upscale image (2K / 4K) | http | `LabsSageService/UpscaleImage` | `[1: resource_id, 2: resolution(1=2k, 2=4k)]` | `[1: ResourceRef]` |
| Extract images from URL | http | `LabsSageService/ExtractImagesFromUrl` | `[1: url]` | `[1: ResourceRef[]]` |
| Edit VersionedAsset to new version | http | `LabsSageService/MutateBusinessItem` | `field 36` (`HM.2 = BM(1=parent_ver_id, 2=AssetSpec, 3=new_ver_id)`) | Updated `VersionedAsset` |

### 6. Promo Videos & Video Utilities

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Generate promo video / animate image | http | `CreateBusinessItem(type=9, XN.19)` with initial `MutateBusinessItem` `field 36` (`HM.1 = DM(1=xM.1(gM), 2=version_id)`) | All 5 Pomelli video types in `gM`: `18=animation` (`[1: [1: img_ref]]`), `17=spotlight` (`[1: [refs[], desc, label]]`), `11=narrative` (`[1: [2: cat(1=new_product,2=sale,3=brand_education,5=seasonal_special), 3: refs[], 4: 1, 5: desc]]`), `12=demo` (`[1: [2: ref, 3: dur_ms, 4: captions, 5: voiceover]]`), `15=supercut` (`[1: [1: refs[], 2: [1: dur_s, 3: 3, 4: voiceover, 5: captions]]]`). | `item_id`, `version_id`; poll via `wait_for_asset` -> `asset.latest.resource` (`video/mp4`) |
| Convert video to GIF | http | `LabsSageService/ConvertVideoToGif` | `[1: business_id, 2: video_item_id]` | `[1: ResourceRef(image/gif)]` |

### 7. Brand Book & Brand Website

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Get Brand Book | http | `LabsSageService/GetBrandBook` | `[1: business_id]` | `[1: BrandBook(1=name, 3=images, 6=overview, 7=tagline, 8=values, 9=aesthetics, 10=tone, 11=colors, 12=logo, 13=fonts, 17=public)]` |
| Download Brand Book PDF | http | `LabsSageService/GetBrandBookPdf` | `[1: business_id, 2: 1]` | `[1: base64_pdf_bytes]` -> saved to `downloads_dir()` |
| Generate / delete Brand Book | http | `LabsSageService/MutateBusiness` | `field 12=[]` (generate), `field 40=[]` (delete) | `[1: Business]` |
| List / get / generate / publish Brand Website | http | `ListBusinessItems(type=5)`, `GetWebsite`, `ValidateWebsiteSlug`, `CreateBusinessItem(XN.15)`, `MutateBusinessItem(22/26)` | `ValidateWebsiteSlug`: `[1: slug]` -> `[1: valid, 2: reason]`. `GetWebsite`: `[1: bid, 2: slug]`. | Website items, versions, slug validation |

### 8. Resources & Agentic Features

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Get resource metadata & AI descriptions | http | `LabsSageService/GetResourceInfo` | `[1: resource_ids[]]` | `[1: [{1: id, 2: mime, 3: description, 10: image_meta}]]` |
| Upload local file (Scotty) | http | `POST /pomelli_uploads/resource?authuser=0` | Resumable 2-step Scotty upload | `{"id": resource_id, "mimeType": ...}` |
| Download resource / thumbnail | http | `GET /pomelli_downloads/accounts/{account_id}/{variant}/{resource_id}?authuser=0` | `variant`: `resources`, `thumbnails_medium`, `thumbnails_small` | File saved under `downloads_dir()` |
| Render webpage screenshot | http | `LabsSageService/RenderUrl` | `[1: url]` | `[1: resource_id]` |
| Create agent session & stream messages | http | `LabsSageService/CreateAgentSession` + `LabsSageService/StreamMessageAgent` | `CreateAgentSession`: `[3: business_id, 4: agent_type(1)]` -> `[1: session_id]`. `StreamMessageAgent`: `[3: session_id, 9: agent_type, 10: turn_id, 11: [null,null,[raw_profile]], 12: UserMessage([2: [1: text, 2: res_ids, 3: bid]]), 13: ts_us]`. | Triple-nested JSON stream frames (`status_code=1` progress, `2` done, `3` failed, `4` waiting subagents) with `turns[].texts` |

### 9. Integrations, Publishing & Feedback

| Feature | Transport | Endpoint / RPC | Request fields | Response fields |
|---|---|---|---|---|
| Google Business Profile (list / link) | http | `ListGbpListings`, `LinkGbpProfile` | `ListGbpListings`: `[]`; `LinkGbpProfile`: `[1: bid, 2: listing_name]` | `[{name, title}]` |
| Google Ads (list / link / unlink / export asset) | http | `ListAdsCustomers`, `MutateBusiness(34/33)`, `AddAdsAsset` | `AddAdsAsset`: `[1: customer_id, 2: resource_id, 3: asset_name, 4: bid]` | Customers / `asset_id` |
| Instagram (profile / publish) | http | `GetInstagramProfile`, `PublishToInstagram` | `GetInstagramProfile`: `[2: bid, 3: 2]`; `PublishToInstagram`: `[1: bid, 2: media[], 3: format, 4: caption, 7: 2]` | Profile / publish result (requires linked IG account) |
| Composio social accounts (status / link / disconnect) | http | `GetUpdatedComposioConnectedAccount`, `ComposioLinkConnectedAccount`, `ComposioDisconnectConnectedAccount` | `[1: bid, ...]` | Redirect URL / connected accounts (OAuth completion requires user browser consent) |
| Export to Google Drive | not possible (CLI/HTTP) | Browser OAuth2 popup (`accounts.google.com/o/oauth2/v2/auth`) + Drive API `/upload/drive/v3/files` | Interactive OAuth consent popup in browser | Not implemented in CLI/MCP; use `resource download` instead |
| Submit item feedback | http | `LabsSageService/SubmitFeedback` | `[1: Target(1=bid,2=item_id,10=[3=ver_id]), 2: rating, 3: category, 4: comment]` | `{}` |
