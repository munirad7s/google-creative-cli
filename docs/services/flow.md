# Google Flow

[Flow](https://flow.google.com/) features vary by project, account, rollout and subscription. The browser controls below use the English interface. A reference in the web app bundle does not guarantee access.

## Calling Flow

Each `FlowClient` method below maps to the same CLI and MCP action. For example, `asset_list` becomes `gcreative flow asset list` and `flow_asset_list`. CLI arguments use hyphens, MCP arguments use underscores. Use `--help` on a verb for its signature. Results are JSON. A project ID, workflow ID, media version ID, scene ID and scene clip workflow ID have different meanings. Always keep the IDs returned by starts.

```sh
gcreative flow project list --scope owned
gcreative flow project contents "$PROJECT"
gcreative flow credit balance
gcreative flow model list
gcreative flow generation start "$PROJECT" video "A paper boat" --model "Omni 1.2 Flash" --resolution 360p --seconds 3 --preview
gcreative flow job wait "$MEDIA" --timeout 180
gcreative flow asset download "$MEDIA" --quality original
```

Remove `--preview` only to generate. The default ceiling is zero credits. Set `--max-credits` to the authorized total. A preview only inspects the final quote. Every submission checks the UI price again. A timeout after a click may mean the server already accepted a job. Check project history before retrying. Unpriced actions have a separate explicit opt-in with **no price ceiling**. Some starts may return an inline file immediately.

## Login and transports

* **HTTP** uses `GoogleSession` on the selected saved profile. `BatchExecute` fetches `https://flow.google.com/` for page state (`at`, `f.sid` and `bl`), then posts form-encoded `f.req` RPC batches to `/_/AiSandboxAngularFrontend/data/batchexecute` with the signed-in cookies. Decode the matching `wrb.fr` payload as JSON. Page state is invalidated on session refresh. The core first tries cookie rotation, then the saved Chrome profile. The observed traffic did not need the legacy labs.google/fx auth-session exchange or a bearer request to aisandbox-pa.googleapis.com.
* **Bridge** opens a short, locked headless Chrome session on the same profile. The site handles authentication, proof and submission. Network observations on `Z9cAtf` and `YhhmEf` showed long proof fields in the request context (2,382 and 2,489 characters respectively). The bundle identifies image and video generation challenges and a conditional upload challenge. No challenge values are extracted for reuse. Uploads and all media generation use the actual UI. The custom tool builder uses its own WebChannel. Other browser actions inspect UI-only state or save a browser download.
* Inline media and signed downloads go under `gcreative.paths.downloads_dir()`. Returned results contain paths and byte counts. Treat local files, prompts and project data as private. No signed download links are exposed by the media API.

Numeric paths below are zero-based. P, W, M, S and T stand for project, workflow, media, scene and tool UUIDs. A client context ending in 22 identifies the Flow client on project writes.

## Home, account and projects

| Action or feature | Transport and request | Response and behavior |
| --- | --- | --- |
| `banner_list` | HTTP `cPZSdc []` | [1][0] cards with ID, title, description and action. |
| `settings_get` | HTTP `Yizz8d []` and `xI9TVb ["userPreferences/"]` | Fields 4–9 edit history, clear prompt, hover sound, tile details, tile display and silent videos. Fields 11–13 agent mode, chat panel, watermark. Field 16 agent layout opt-out. Only boolean preference slots exposed, other values null. Read only. |
| `credit_balance` | HTTP `nzlxg []` | [0] remaining, [1–3] tier and plan/access codes, [5] subscription allocation, [6][0] timestamp. |
| `model_list` | HTTP `HTrJv []` and `yBhWQ []` | Catalog [0] groups 4 video, 5 image, 7 audio. Family [0] label, [1] variants, [3] key joined to access pairs. Variant [0] key, [4] tier and price rows, [16] duration, [25][0] condition, cost and resolution rows. Missing prices mean unknown |
| `project_list` | HTTP `UpteDb` owned with projects/*, page size 21, cursor, sort code and [1] flag. `Qrv5xc` shared with null, size, cursor, null, [1] | [0] rows, shared rows wrapped once. [1] continuation. Project [0] ID, [1] title at 0, update seconds at 2/0, cover at 4. Owned sort by created 1, modified 3, A–Z 4 or Z–A 5. |
| `project_get` | HTTP `ngNC2 ["tools/PINHOLE/projects/P"]` | ID, metadata [title, cover]. |
| `project_create` | HTTP `jHPbke` with projects/*, [null,[title]], [null,22] | Returns the new project ID and metadata. |
| `project_rename` and `project_cover` | HTTP `o8DA4` with projects/P, metadata patch, nested mask and context. Masks project_title or thumbnail_media_key plus is_thumbnail_set_by_user | Confirm returned title or cover ID. |
| `project_delete` | HTTP `QI2zvc ["projects/P"]` after exact current title check | Acknowledgement. Re-list to check for removal. |
| `project_contents` | HTTP `Zzl0ze` with projects/P and [1] in slot 4 | Arrays [0] collections, [1] workflows, [2] media, [3] voices, [4] scenes, [5] entities, [6] scene clips. |
| `project_download` | HTTP project contents followed by `as29s` and GET per ready untrashed primary, optional history | Local files array. Individual originals, no ZIP packaging |
| `agent_sessions` | HTTP `mrlkwd [P]` | [0] session rows. The first-field mapping for populated sessions is provisional. |

The catalog has separate access data for each model family. Composer options include Nano Banana 3, 2.1 and 2 Lite. The catalog also has older image families, image upsamplers, Omni, Veo and audio models. Access to a catalog entry does not guarantee a selectable button. Example single-output quotes include 0 for Nano Banana 3 at 1k, 3 for Omni 1.2 Flash at 360p for 3 seconds, 9 at 720p and 10 for Veo 3.1 Lite at 8 seconds. Use current quotes for billing.


## Library, ingredients and editors

| Action or feature | Transport and request | Response and behavior |
| --- | --- | --- |
| `asset_list`, search, filters, bin and edit history | HTTP `Zzl0ze`. Join media [2] to workflow [0]. Workflow [1] folder, [3] metadata, [5] entity | Metadata [0] title, [2] archived, [3] favorite, [4] primary ID. Filter by title, kind, source, favorites, folder, archive, primary/history, orientation, duration and resolution. Sort newest, oldest or title. Image size bucket from pixel count, video resolution from generation metadata. Unknown values stay null |
| `asset_get` and reuse prompt | HTTP `as29s [M]` | [0–2] M, P, W. [5] common metadata, [6] image, [7] video, [10] audio. Generated image/video [0][7] prompt and [0][8 or 12] model. Image [2] dimensions. Video [1][2][0] seconds. Pass the returned prompt to a new start to reuse it |
| `asset_select` | HTTP `mYWVGd` workflow patch with metadata.primary_media_id after checking P and W | Updated workflow [3][4] primary. |
| `asset_upload` | Bridge Add media → Upload → local PNG, JPEG or WebP. `maseQ` carries project context, image bytes, type and filename | [0] media, [1] workflow. Wait for the upload response before closing |
| `asset_copy` | HTTP `Sc7aEb` source M at 0, target P at 3 and optional collection at 4 | [0] copied media, [1] workflow. Supports copying within a project |
| `collection_create` | HTTP `Uxbujd` projects/P and [new ID, parent, [title], P] | Collection ID, parent and metadata. |
| `item_update` workflow and collection | HTTP `mYWVGd` or `O2COMe` with sparse record and field mask. Metadata display_name, favorited, archived, or collection_id / parent_collection_id. Empty destination moves to root | Updated record [0] ID. Supports rename, favorite, move, trash and restore. Other combinations use the same masks |
| `sharing_get` | Bridge `/project/P/edit/W` Share dialog | Anyone-with-link wording and presence of Copy link. Inspects the dialog only. Inbound project and tool shares are in the lists. No ACL, publication or link creation inferred |
| `image_segments` | HTTP `CsdYNb [M]` | [0] regions with bounds, label and type. |
| `image_crop` | HTTP `sAVZzc` operation 1, M, normalized top/left/bottom/right at 3, new ID at 7 | [0] cropped media. |
| `video_frame` | HTTP `jeNy9c` with M, [seconds,nanoseconds], new IDs at 3–4, title at 7 | [0] still image. |
| `style_list` | HTTP `orwuxb []` | [0] style IDs, names, descriptions and tags. |
| `voice_list` | HTTP `Zzl0ze` [3] | ID, type, name and description. |
| `character_list` | HTTP `Zzl0ze` [5] | Entity [1] ID, [2] folder, [3] type, name, character info, favorite, archive. Info holds workflows, voice references and personality. Type 2 text records are read-only here |
| `character_create` | HTTP `C4BZMd` record P, empty ID/folder, [1,title,[]] | [0][1] character ID. |
| `character_attach` | HTTP `Sc7aEb` with project image M, P, portrait destination [character,[0]] nested at 7 and new IDs | Copied media and workflow. Upload first for a local portrait |
| `item_update` character | HTTP `rzMKMb` entity patch with entity_info mask for display_name, character_info.personality_notes, character_info.audio_references, is_favorited or archived | Updated entity [0][1]. Supports name, personality and stock voice changes. Favorite/archive use inferred sparse patches |
| `scene_list` | HTTP `Zzl0ze` [4] scenes and [6] clips | ID, title, folder, archive/favorite, clips sorted by position. Clip [0] nested workflow, [1] scene ID, [2] position, duration, start and end. |
| `scene_create` | HTTP `rqZuUc` projects/P, optional folder at 2, orientation at 4 (2 landscape, 1 portrait), followed by rename | [0][0] S. |
| `item_update` scene | HTTP `BpMsoe` with P, S, patch and mask display_name or scene_metadata.is_favorited / is_archived | [0][0] S. Patches other than rename are inferred |
| `scene_add` | HTTP `oWTRd [P,S,[W],position]` | First returned clip contains a **new** workflow ID and primary M. |
| `scene_trim` | HTTP `dtQlBe` clip, S, timing and scene_workflow_metadata.start_time or end_time mask | [2][2–3] source-relative time pairs. |
| `scene_reorder` and removal | HTTP `GoMJte [P,S,clips]` with indexed workflows and preserved trim. Re-read missing IDs briefly after inserts | [0] clip rows. Omissions require `allow_remove` and at least one clip must remain |
| `scene_download` | Bridge `/project/P/scene/S` → Download scene | Browser MP4 download assembled by the editor. Includes sound |


## Generation, jobs and formats

`generation_start` uses the compact project composer for new outputs and the workflow editor for edits and extensions. Supply exact, unique asset titles via `--first-frame`, `--last-frame` and repeated `--ingredients` options. Use `--workflow-id` for an edit or extension. Controls include model display name, model-specific aspect ratios, resolution, thinking level (low, medium, high), seconds and one to four outputs. The observed Omni slider ran from 3 to 15 seconds. Edits and extensions request a single output. An unavailable or ambiguous choice can fail before submission.

Requests below are issued by the web app. Image starts carry text, references or base media, model, sizing and project/proof context. Image replies have [0] media and [1] workflows. Video starts carry the project context, prompt, selected video variant and the indicated source media. Video replies have [1] remaining credits, [2] workflows, [3] media and [4] cost where provided. The client returns the quote, settings, RPC name, media IDs and workflow IDs without waiting for rendering.

| Action or feature | Transport and inputs | Response and behavior |
| --- | --- | --- |
| `generation_start image` | Bridge `Z9cAtf` or alternate `ogiZ0b`. Optional references | Image reply. Text and reference inputs use `Z9cAtf`. The alternate response shape is provisional. |
| `generation_start image-edit` | Bridge `Z9cAtf` on W with edit instruction | Image reply. Supports editing an uploaded PNG |
| `generation_start video` | Bridge `YhhmEf`. Video composer with no references | Video reply. Uses the text prompt |
| `generation_start frames`, animate | Bridge `eb1hJf` start frame or `nprQif` first and last. Flow handles frame cropping | Video reply. The two-frame response shape is provisional. |
| `generation_start ingredients` | Bridge `MZZa6b` with named ingredients from the asset picker | Video reply. Preview shows the quote. The response shape is provisional. |
| `generation_start extend` | Bridge `fZytfe` from Add clip → Extend on W | Video reply. Preview shows the quote. The response shape is provisional. |
| `video_edit` | Bridge `jIps6` editor instruction on W, requires `allow_unquoted` | Expected video reply. The UI may omit the price. |
| `job_status` and `job_wait` | HTTP `iFxMud [[M],null,null,[1]]`, `as29s` fallback for sparse non-job media | [0] media rows. [5][8][0] codes 6 scheduled, 1/2 pending, 3 succeeded, 4/7 failed, 5 canceled. Terminal state or timed_out. |
| `job_cancel` | HTTP `CK0Pk [M]` only for scheduled state | Acknowledgement. Refunds are not guaranteed. |
| `asset_formats` | Bridge Download media on W | Menu labels and enablement. Image options can include 1K original, 2K upscale and a plan-gated 4K upgrade. Video options include 270p GIF, 360p original and 720p upscale. |
| `asset_download` original or thumbnail | HTTP `as29s [M]` then GET allowed signed URL. Image [6][0][13] or upload [6][1][3]. Video [7][0][8] or import [7][4][2]. Thumbnail [5][10] | Local image or movie. JPEG, MP4 and thumbnail downloads are supported. Use the actual original regardless of its size. MIME also supports PNG, WebP, WebM, GIF, MP3 and WAV when served. Audio-only rows unverified |
| `asset_download` GIF | HTTP `QZasKb [null,M]` | [0] base64 GIF bytes or an expected signed URL at [1] |
| `upscale_start` | Bridge enabled Upscaled menu entry on W. Image `SPrCad` or `LcEY2c`, video `p0UkFb`. Requests 2k, 4k, 720p or 1080p only when offered. Requires `allow_unquoted` | Expected image response [0] media or [1] inline bytes and video job reply. Wait then download the new M if supplied. The menu may omit prices. 1080p and higher video levels depend on source/model and plan |

## Custom tools

| Action or feature | Transport and inputs | Response and behavior |
| --- | --- | --- |
| `tool_list` | HTTP `tRARke []` and `qJcgMc []` | [0] rows. Tool IDs, titles, descriptions, version [5], favorite [14], owner type [12] (2 template, 3 community, otherwise self) and team publication [27]. Shared rows have name [1], description [2], favorite [5]. Shared mapping from bundle |
| `tool_get`, code explorer inventory | HTTP `ZLaYcd ["applets/T/versions/V"]` | [0] IDs, [3] source files. Only filenames, MIME types and lengths returned. |
| `tool_create` | Bridge `/project/P/create-tool`. Requires free creation notice. Title and description sent through the site's `https://aisandbox-pa-webchannel.clients6.google.com/v1/flowAppletAgent/streamAppletAgentChat/channel` | Successful WebChannel response, T from resulting tool route. Text-only creation. Running a tool can incur costs |
| `tool_status` and `tool_wait` | HTTP `tRARke`, `qJcgMc` and `ZLaYcd` for current version | Ready means the version has files. A timeout does not cancel the build |
| `tool_update` | HTTP `sd0GXe` sparse applet with resource name at 11 and masks display_name, description or thumbnail_media_id | Updated ID, title and description. Description and thumbnail masks are inferred from the bundle |
| `tool_favorite` | HTTP `eDee9c [T]` or `TsaPHc [T]` | Acknowledgement. Star or unstar |
| `tool_remix` | HTTP `VVrfbf [T]` or shared `CSvxid [T,P]` | Copied applet or [0] applet. Flow chooses the name of the copy. |
| `tool_delete` | HTTP `zpwzEe ["applets/T"]` after owned ID and title check | Acknowledgement. Re-list to check for removal. |


## Other visible controls and bundle-only capabilities

| Feature group | Availability and boundary |
| --- | --- |
| Home search, recent grid, sidebar Library, Collections, Tools, Bin, multiselect and drag/drop | Project and content lists plus per-item actions cover data, folder changes, copy, rename, favorites, cover and bin/restore. Repeat actions for multiple items. Grid/batch mode, tile S/M/L, drag gestures and shortcuts are presentation controls. No remote result to return. Permanent empty-bin and last-clip removal were not established as safe distinct operations |
| Canvas and playback | Seek, zoom, hover play/sound, loop, mute, fullscreen, focus, timeline selection, panel layout, copy to clipboard and local history navigation are browser state. Use local downloads and returned metadata. Freehand masks, object-specific selection, ingredient trim overlays and manual frame positioning lack a stable addressable selection in the editor. Only segment inspection, normalized crop, source selection, full-image edits and timeline trims are exposed |
| Camera and Jump To | No dedicated generation controls found in the inspected composer, editor or loaded bundles. Camera access in the custom tool SDK concerns device input. A user can supply motion or cut instructions as prompt text. A separate experimental video response (`IJhj9c`) is recognized but had no selectable start control |
| Model restrictions | Disabled upgrades, low-priority variants, unsupported aspect/duration combinations, Gemini TTS and plan-gated output sizes depend on account access and model availability. A catalog entry alone cannot supply an actionable quote |
| Characters and ingredients | Portrait and stock voice selection, style and character lists, named references and character metadata are covered. Character presets, body/headshot creation, reroll, custom voice and avatar enrollment lack a reliable price quote or require account changes or consent. No separate guaranteed character animation endpoint |
| Agent side panel | Session listing only. Instructions, memory, conversation, suggested prompts, planning, approval and stop belong to a stateful agent interaction. Plans can invoke additional unbounded generations. `DA4VGb` is a preference write and is excluded |
| Suggested tasks | Bundle mentions animate image, create image/video, edit image/video, extend, upscale, create character/headshot, poster designer, recast, relight, remove background/object, resize, stylize, swap outfit/subject, captions and Y2K. Explicit image/video modes are covered above. The other suggestions had no separate priced controls or confirmed standalone RPCs |
| Applet workspace | Tool reset/clear, dock, pin and local storage affect browser state. Preview/run, custom inputs, camera, tool-specific file handling, code edits, version restoration and builder follow-ups depend on arbitrary tool code or a continuing WebChannel session. No general bounded execution contract. Read-only file inventory avoids returning arbitrary source contents. Team tools depend on account access |
| Sharing and publishing | Sharing is read-only. No copying or sending links, inviting, revoking, saving/removing inbound shares, team publish, public gallery submission, YouTube publish, Photos export, flag or report. No project ACL editor was observed. Collaboration, labels and standalone text creation appeared in code without available creation controls in the editor |
| Account, navigation and support | Settings writes, credit purchases, subscription/upgrade, accepting terms, account switch, feedback and external submissions excluded. Help center, tutorials, changelog, About, Academy, Flow TV, Flow Music, legal and privacy are navigation links outside this service |
