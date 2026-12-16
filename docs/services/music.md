# Google Flow Music (`music`, `www.flowmusic.app`)

Google Flow Music (formerly ProducerAI / Riffusion, running Lyria 4) is a Next.js Pages Router web app at `https://www.flowmusic.app/` (`https://flowmusic.google/` 301-redirects to `https://flowmusic.app/`). Its backend API is a FastAPI service (`wb.flowmusic.app`) exposed to the browser through the Next.js rewrite `/__api/:path*` → `/api/backend/:path*` → `https://wb.flowmusic.app/:path*`.

Direct HTTP requests to `https://wb.flowmusic.app/...` return edge HTTP `403` HTML; **all API calls must go through `https://www.flowmusic.app/__api/...`**. Static media (M4A/WAV audio, cover JPEGs, animated cover MP4s, music videos) is served from `https://media.flowmusic.app/`.

No reCAPTCHA, BotGuard, Turnstile, or WAA attestation is used on Flow Music API endpoints. Every implemented feature runs over plain HTTP + Server-Sent Events (SSE).

---

## Authentication

Flow Music uses **Supabase Auth (`@supabase/ssr` v0.5.2)** hosted at `https://sb.flowmusic.app` with Google OAuth PKCE (`flowType: "pkce"`):

1. **Interactive sign-in (`gcreative login --service music`)**:
   - The web app calls `supabase.auth.signInWithOAuth({ provider: "google", options: { redirectTo: "https://www.flowmusic.app/auth?login=true&..." } })`.
   - After OAuth completes on `/auth`, `@supabase/ssr` stores the Supabase session in **cookies** on `www.flowmusic.app` under storage key **`sb-sb-auth-token`** (derived from `sb-${new URL("https://sb.flowmusic.app").hostname.split(".")[0]}-auth-token`).
   - Because Chrome stores this in cookies (not `localStorage`), `gcreative`'s existing DevTools cookie extraction (`Storage.getCookies` → `~/.gcreative/profiles/<name>/auth.json`) captures it automatically without core changes.
   - During login, `@supabase/ssr` temporarily sets `sb-sb-auth-token-code-verifier`; `auth.py::has_session` ignores that cookie and all analytics cookies (`ph_*`, `theme`, `mono_app`), returning `True` only when `sb-sb-auth-token` (or chunked `sb-sb-auth-token.0`, `sb-sb-auth-token.1`, …) decodes to a JSON object with a non-empty `access_token` or `refresh_token`.

2. **Cookie encoding and chunking (`@supabase/ssr` v0.5.2)**:
   - Value format: `"base64-" + base64url_no_pad(JSON.stringify(session))`.
   - If the URL-encoded string exceeds **3180 bytes**, `@supabase/ssr` splits it across `sb-sb-auth-token.0`, `sb-sb-auth-token.1`, … (`MAX_CHUNK_SIZE = 3180`).
   - The decoded JSON contains `{access_token, refresh_token, expires_at, expires_in, token_type, user}`.

3. **Request authentication**:
   - Authenticated requests to `https://www.flowmusic.app/__api/...` carry `Authorization: Bearer <access_token>`.
   - Note: `GET /users/me` returns HTTP `200` with JSON `null` when unauthenticated (not `401`), whereas protected endpoints such as `GET /billing/credits` and `POST /search/clips` return HTTP `401 {"detail": "Unauthorized"}`.

4. **Plain-HTTP token refresh & browser fallback**:
   - Before sending an authenticated request (if `expires_at` or the JWT `exp` claim is within 60 seconds) or on HTTP `401`, `FlowMusicClient` calls:
     `POST https://sb.flowmusic.app/auth/v1/token?grant_type=refresh_token`
     with headers `apikey: <public_anon_key>`, `Authorization: Bearer <public_anon_key>`, and JSON `{"refresh_token": "<refresh_token>"}`.
   - The refreshed session is re-encoded into `sb-sb-auth-token` (chunked if >3180 bytes) and saved back to `~/.gcreative/profiles/<name>/auth.json`.
   - If Supabase rejects the refresh token, `FlowMusicClient` falls back once to `GoogleSession.refresh(force_browser=True)` (which visits `https://www.flowmusic.app/` in headless Chrome so `@supabase/ssr`'s `autoRefreshToken` can renew cookies) before raising `AuthExpired`.

---

## Features and endpoints

The web app lists 50 Next.js pages in `_buildManifest.js`. Its API client is in `_app` module `65674`.

### 1. Songs / Clips (`gcreative music song ...`, `music_song_*`)

| Feature | Transport | Endpoint / Tool | Request fields | Response fields |
|---|---|---|---|---|
| List own songs | http | `GET /clips/auth-user` | Query: `filter` (`generations`, `uploads`), `limit`, `offset`, `include_disliked` | `{"clips": [Clip]}` |
| List liked/favorite songs | http | `GET /clips/favorites` | Query: `limit`, `offset`, `author` | `{"clips": [Clip]}` |
| List user's songs | http | `GET /clips/user/{user_id}` | Query: `limit`, `offset`, `public_only` | `{"clips": [Clip]}` |
| Get clip(s) by ID | http | `POST /clips` | JSON: `{"clip_ids": [str], "public_only"?: bool}` | `{"clips": {id: Clip}}` (public) |
| Generate song (Lyria 4) | http + sse | `POST /producer/tool-call` (`lyria__write_song_plan` → `lyria__generate_song`) + `GET /messages/{job_id}/stream` | Plan: `{user_intent, reference_clip_ids: [], lyrics?, region_edits: [], title?}`; Gen: `{song_plan_id, prompt_strength, seed?, image_id?}` | SSE events: `conversation_id`, `message`/`part` (`tool-return` with `song_plan_id`, `clip_id`, `clip_id_b`), `complete` |
| Generate song (Classic models) | http + sse | `POST /producer/tool-call` (`audio__create_song`) + `GET /messages/{job_id}/stream` | `{sound_prompt, lyrics_id, title, seed, image_id}` + `client_context.lyrics_id_map` | SSE `tool-return` with `clip_id`, `clip_id_b` |
| Extend song | http + sse | Lyria 4: `lyria__write_song_plan` (`region_edits: [{start_s, end_s}]`) → `lyria__generate_song`; Classic: `POST /recipes/create` (`ExtendSection`) → `audio__render_edit` | `clip_id`, `extend_s`, `extend_from_s`, `instruction`, `title`, `seed` | SSE `tool-return` with new `clip_id`(s) |
| Replace / inpaint section | http + sse | Lyria 4: `lyria__write_song_plan` (`region_edits: masks`) → `lyria__generate_song`; Classic: `POST /recipes/create` (`ReplaceSection`) → `audio__render_edit` | `clip_id`, `masks: [{start_s, end_s}]`, `instruction`, `title`, `seed` | SSE `tool-return` with new `clip_id`(s) |
| Cover / remix song | http + sse | Lyria 4: `lyria__write_song_plan` + `lyria__generate_song` (`prompt_strength`); Classic: `POST /recipes/create` (`CoverSong`) → `audio__render_edit` | `clip_id`, `instruction`, `strength` (0.01–1.0), `title`, `seed` | SSE `tool-return` with new `clip_id`(s) |
| Trim audio | http + sse | `POST /producer/tool-call` (`audio__apply_effect`) | `{graph: [Input, Trim(start_s, end_s), Output], output_title}` | SSE `tool-return` with trimmed `clip_id` |
| Split stems | http + sse | `POST /producer/tool-call` (`audio__split_stems`) | `{clip_id}` | SSE `tool-return` with stem clip references |
| Download stems | http | `GET /stems/clip/{clip_id}` | Path: `clip_id` | `{"stems": {stem_name: base64_m4a}}` (decoded to `.m4a` files in `downloads_dir/music/stems-<id>/`) |
| Download audio (MP3/WAV/M4A) | http | `GET /download/audio/{clip_id}` | Query: `format` (`mp3`, `wav`, `m4a`) | Raw audio bytes saved to `downloads_dir/music/` |
| Batch download ZIP | http | `POST /batch-download-clip` | JSON: `{"clip_ids": [str], "format": "m4a"\|"mp3"\|"wav"}` | Raw ZIP bytes saved to `downloads_dir/music/` |
| Export clip MP4 video (start/status/wait/download) | http | `POST /video/clip`, `GET /video/clip/{job_id}/status` | JSON: `{"clip_id", "preset": "modern"\|"player"\|"simple"}` | `{job_id}` or `{video_url}`; status: `{status: "complete"\|"failed"\|..., progress, video_url}` |
| Download cover art | http | `GET {clip.image_url}` (`media.flowmusic.app/assets/{image_id}.jpg`) | `clip_id` | Raw JPEG saved to `downloads_dir/music/` (public) |
| Check / wait song operation status | http | `GET /audio-create-song-status/{op_id}` | Path: `op_id` | `{status, ...}` |
| Update / publish clip metadata | http | `PATCH /clips/{clip_id}` | JSON: `title`, `privacy` (`public`\|`unlisted`\|`private`), `allow_public_use`, `user_edited_lyrics`, `image_id`, `video_id` | `{"clip": Clip}` |
| Delete clip(s) | http | `POST /clips/delete` | JSON: `{"clip_ids": [str]}` | Deletion confirmation |
| Like / dislike / clear preference | http | `POST /v2/generations/user_clip_state_preference` | JSON: `{"clip_id", "preference_state": "liked"\|"disliked"\|null}` | Status object |
| Get recipes (by ID or clip) | http | `POST /recipes`, `POST /recipes/for-clips` | `{"recipe_ids": [...]}` / `{"clip_ids": [...]}` | `{"recipes": {id: Recipe}}` |
| Clip lineage | http | `GET /mono/clips/{clip_id}/lineage` | Path: `clip_id` | Parent/child lineage graph |
| oEmbed metadata | http | `GET /oembed` | Query: `url=https://www.flowmusic.app/song/{id}` | `{version, type, title, author_name, html, ...}` (public) |

**Public clip fields** `id`, `author_id`, `op_id`, `op_type`, `duration` (`{status, value}`), `lyrics` (`{status, value: {id, text}}`), `lyrics_timing`, `user_edited_lyrics_id`, `title`, `privacy`, `allow_public_use`, `has_vocals`, `has_cid_match`, `image_id`, `video_id`, `song_plan_id`, `created_at`, `deleted_at`, `operation` (`{op_type, conversation_id, sound_prompt, title, seed, lyrics_id, ingredients}`), `is_remix_eligible`, `short_description`, `medium_description`, `user_style_prompt`, `is_favorite`, `preference_state`, `favorite_count`, `play_count`, `audio_url`, `wav_url`, `image_url`, `video_url`.

### 2. Producer Chat / Sessions (`gcreative music chat ...`, `music_chat_*`)

| Feature | Transport | Endpoint | Request fields | Response fields |
|---|---|---|---|---|
| List sessions | http | `GET /conversations` | Query: `limit`, `offset`, `include_internal` | `[ConversationSummary]` |
| Get session history (Classic / Mono) | http | `GET /conversations/{id}` / `GET /mono/conversations/{id}` | Mono query: `limit`, `before` | Conversation metadata + `messages` |
| Create session | http | `POST /conversation/create` | JSON: `{project_id?, is_headless_space?}` | `{conversation_id}` |
| Rename session | http | `PATCH /conversations/{id}` | JSON: `{title}` | Updated conversation |
| Delete session | http | `DELETE /conversations/{id}` | JSON: `{delete_clips, delete_spaces, delete_music_videos}` | Status |
| Send chat message | http + sse | `POST /conversation` + `GET /messages/{job_id}/stream` | `{conversation_id, parts: [{part_kind: "user-prompt", content}], client_context, model_name?, mode?}` | `{job_id}`; SSE events: `conversation_id`, `part`, `generated-title`, `suggestion`, `tool_progress`, `complete`, `error` |
| Stream in-flight job | sse | `GET /messages/{job_id}/stream` | Query: `last_id`, `tool_progress` | Summarized SSE output (`text`, `tool_calls`, `tool_returns`, `clip_ids`, `song_plan_id`) |
| Check running job | http | `GET /conversations/{id}/running-job` | Path: `id` | `{job_id}` |
| Stop generation | http | `POST /conversations/{id}/stop` / `POST /mono/conversations/{id}/stop` | Path: `id` | Status |
| Summary / transcript / artifacts / clip count | http | `GET /conversations/{id}/{summary,transcript,artifact-summary,clip_count}` | Path: `id` | Summary text / JSON transcript / artifact counts |
| Mono main chat | http | `GET` / `POST /mono/main-chat` | — | Main chat conversation object |
| Mono conversation lyrics / reactions | http | `POST /mono/conversations/{id}/lyrics`, `POST /mono/conversations/{id}/reactions` | `{lyrics_ids}` / `{part_id, emoji}` | `{lyrics}` / `{tool_call_id}` |
| Direct tool call | http + sse | `POST /producer/tool-call` | `{conversation_id, part: {tool_name, args, tool_call_id, part_kind: "tool-call"}, client_context}` | `{job_id}` + SSE stream |
| Mono live conversation stream & inbox | sse / http | `GET /mono/conversations/{id}/stream`, `GET/PATCH/DELETE /mono/conversations/{id}/inbox`, `POST /mono/conversation/sends` | Multi-send batching + persistent SSE subscription | Used by Mono SPA live UI; single-turn CLI/MCP uses `/conversation` + `/messages/{job_id}/stream`. Use `chat send` and `chat stream` |

### 3. Lyrics & Cover Art (`gcreative music lyrics ...`, `gcreative music cover ...`)

| Feature | Transport | Endpoint / Tool | Request fields | Response fields |
|---|---|---|---|---|
| Generate lyrics | http + sse | `lyria__write_song_plan` or `lyrics__create` | `{user_intent}` or `{prompt}` | SSE `tool-return` with lyrics / song plan |
| Edit lyrics | http + sse | `lyria__write_song_plan` or `lyrics__register` → `lyrics__edit` | `{lyrics, user_intent, reference_clip_ids}` | SSE `tool-return` with edited lyrics |
| Generate cover art | http | `POST /generate/image` | `{prompt, type: "clip"\|"playlist"\|"project"\|"profile"}` | `{image_id, image_url}` |
| Upload cover art | http | `POST /image/upload` (multipart) | `image` (file), `image_type` | `{image_id, image_url}` |
| Animate cover to video (start/status/wait) | http | `POST /video/generate`, `GET /video/status/{job_id}` | `{image_id, prompt}` | `{job_id}`; status: `{status, video_id, video_url, image_url}` |

### 4. Playlists (`gcreative music playlist ...`, `music_playlist_*`)

| Feature | Transport | Endpoint | Request fields | Response fields |
|---|---|---|---|---|
| List user playlists | http | `GET /users/{user_id}/playlists` | Query: `favorites`, `public`, `limit`, `offset` | `{"playlists": [Playlist]}` |
| Get playlists by IDs | http | `GET /playlists` | Query: `playlist_ids` (repeated) | `{"playlists": [Playlist]}` |
| List clips in playlist | http | `GET /playlists/{id}` | Query: `limit`, `offset` | `{"clips": [{id, clip_id, playlist_id, sort_index, created_at}]}` (public) |
| Create / update / delete playlist | http | `POST /playlists`, `PATCH /playlists/{id}`, `DELETE /playlists/{id}` | `{name, description, image_id, privacy?}` | `{"playlist": Playlist}` |
| Add / remove / reorder clips | http | `POST /playlists/add`, `DELETE /playlists/{id}/songs`, `POST /playlists/clips/reorder` | `{playlist_id, clip_ids}` / `{clip_ids}` | Status |
| Reorder playlists / favorite | http | `POST /playlists/reorder`, `POST /playlist/favorite` | `{playlist_ids}` / `{playlist_id, set_favorite}` | Status |
| Following & trending playlists | http | `GET /playlists/following`, `GET /playlists/trending/{daily,weekly,monthly}` | Query: `limit`, `offset` | `{"playlists": [Playlist]}` |

### 5. Projects (`gcreative music project ...`, `music_project_*`)

| Feature | Transport | Endpoint | Request fields | Response fields |
|---|---|---|---|---|
| List / get / create / update / delete projects | http | `GET/POST /projects`, `GET/PATCH/DELETE /projects/{id}` | `{title, description, cover_image_id}`; delete query `delete_conversations` | `{projects}` / `{project}` / `{id}` |
| Project sessions & clip IDs | http | `GET /projects/{id}/conversations`, `GET /projects/{id}/clips/ids` | Query: `limit`, `offset` | `{conversations}` / `{clip_ids}` |
| Add / remove sessions / reorder projects | http | `POST /projects/{id}/add`, `DELETE /projects/{id}/remove`, `POST /projects/reorder` | `{conversation_ids}` / `{project_ids}` | Status |

### 6. Spaces (`gcreative music space ...`, `music_space_*`)

| Feature | Transport | Endpoint | Request fields | Response fields |
|---|---|---|---|---|
| List user Spaces | http | `GET /spaces/get` | Query: `user_id`, `filter`, `space_type` (`frontend_component`, `vst_effect`, `vst_instrument`), `limit`, `offset` | `{"data": [Space]}` |
| Get Space / metadata / versions | http | `GET /space/{version_id}`, `GET /space/{version_id}/metadata`, `POST /spaces/versions` | Path `version_id` / `{conversation_id, space_ids}` | `{"data": Space}` (includes `files: [{filepath, text}]`) |
| Update / delete / favorite / remix Space | http | `PATCH /space/{version_id}`, `DELETE /space/{space_id}`, `DELETE /space/version/{version_id}`, `POST /space/favorite`, `POST /space/session` | `{name, privacy, description}` / `{space_version_id, set_favorite}` / `{space_version_id, client_context}` | Updated Space / `{conversation_id, space}` |
| VST Space bundle token | http | `POST /space/{version_id}/auth` | Path: `version_id` | `{token}` for VST booth runtime. Desktop only, unavailable through CLI/MCP |

### 7. Music Videos (`gcreative music video ...`, `music_video_*`)

| Feature | Transport | Endpoint / Tool | Request fields | Response fields |
|---|---|---|---|---|
| List / get / download music videos | http | `GET /music-videos/get`, `GET /music-video/get/{id}` | Query: `user_id`, `filter`, `limit`, `offset` | `{"data": [MusicVideo]}` (contains `video_url`, `inputs`, `privacy`, `num_plays`) |
| Status / wait / social quota | http | `GET /music-video/{id}/status`, `GET /music-video/social-quota` | Path: `id` | `{state: {status, error_message}, preview, expired}` |
| Create music video / social video | http + sse | `video__create_music_video`, `video__create_social_video` | `{clip_id, user_message, aspect_ratio, resolution, start_s, duration_s, render_lyrics}` / `{clip_id, length_s}` | SSE `tool-return` with `video_id`/`job_id` |
| Update / delete / favorite music video | http | `PATCH /music-video/{id}`, `DELETE /music-video/{id}`, `POST /music-video/favorite` | `{privacy}` / `{video_id, set_favorite}` | Status |

### 8. Audio Upload & Mono Library (`gcreative music library ...`, `music_library_*`)

| Feature | Transport | Endpoint | Request fields | Response fields |
|---|---|---|---|---|
| Upload audio + check + confirm | http | `POST /producer/upload-audio`, `GET /producer/upload-audio/{id}/upload-check-status`, `POST /producer/upload-audio/{id}/confirm` | Multipart `file`, `file_type`, `filename`, `is_recording?`; poll `operation_id`; confirm `{operation_id}` | `{clip_id, operation_id}` → confirmed `{clip_id}` |
| Audio ingredient library (Sound/Vocal/Stem) | http | `GET/POST /mono/library/audio`, `PATCH/DELETE /mono/library/audio/{id}`, `POST /mono/library/audio/{id}/trim` | Query/body `asset_type`, `audio_clip_id`, `title`, `{start_s, end_s}` | Library items |
| Text/Lyrics ingredient library | http | `GET/POST /mono/library/text`, `PATCH/DELETE /mono/library/text/{id}` | `asset_type: "Lyrics"`, `title`, `text` | Library items |

### 9. Explore, Search, Social, Account, Billing, After Hours & DAW Plugin

| Feature | Transport | Endpoint | Request / Response |
|---|---|---|---|
| Health & readiness | http | `GET /health`, `GET /ready` | `{"status": "ok"}` (public) |
| Featured clips / playlists / spaces / videos | http | `GET /featured/{clips,spaces,videos}/{featured,live}`, `GET /featured/playlists` | Lists of public clips, playlists, spaces, videos (public) |
| Prompt suggestions & templates | http | `GET /suggestions`, `GET /templates` | `{"suggestions": [str]}` / `{"templates": [...]}` (public) |
| Search clips / playlists / users | http | `POST /search/{clips,playlists,users}` | `{query, limit, offset, fields?}` |
| Account me / credits / subscription / billing summary / models | http | `GET /users/me`, `GET /billing/credits`, `GET /billing/subscription`, `GET /billing/summary`, `GET /models` | Account, credit balance, plan tier, available models (`Lyria 4`) |
| Settings & Persona & Account Export | http | `GET/PATCH /users/settings/*`, `GET/PATCH /mono/persona`, `GET /account/export`, `POST /account/export/{id}/download-link` | Custom instructions, memories, safe mode, watermark, after hours, persona, export ZIP |
| User profiles, usernames, follow, pins | http | `GET /users/profile/{id}`, `GET /usernames/{u}`, `POST /users`, `POST /users/stats`, `GET/POST /follow/{id}`, `GET /followers/{id}`, `GET /following/{id}`, `GET /users/{id}/clip-pins`, `POST/DELETE /users/clip-pin/{id}` | Public profiles & social graph. Public profiles are available through `user_profile` |
| After Hours sessions | http | `GET /mono/after-hours/sessions`, `POST /mono/after-hours/accept`, `GET /after-hours/sessions/by-conversation/{id}/status` | Background-generated sessions |
| DAW Plugin releases | http | `GET /daw-plugin/releases`, `GET /daw-plugin/download` | Latest macOS DMG version/SHA256. Release information is public |

### 10. Features Present in Web App but Intentionally Not Implemented

| Feature | Endpoint / Mechanism | Reason |
|---|---|---|
| Billing checkout / plan purchase / cancel / delete account | `POST /billing/checkout/*`, `POST /billing/update/subscription`, `POST /billing/cancel/subscription`, `DELETE /users/me` | These actions can incur charges, change a subscription or permanently delete an account. |
| Voice Producer & Lyria RealTime live audio WebSocket | `WS /ws/...` (`/ws/__schema`, `/ws/realtime/__schema`) | Real-time bidirectional audio streaming (microphone / low-latency playback), not suited to request/response CLI/MCP |
| Seasonal Holiday Gift Cards (`/gift`, `/covers`) | `POST /v2/holiday-covers/generate`, `PATCH /v2/holiday-covers/{id}/card`, `GET /v2/holiday-covers/{id}/status` | Ephemeral promotional greeting-card microsite |
| Play / share analytics telemetry & A/B vote logging | `POST /events/log`, `POST /events/share/log`, `POST /mono/telemetry/ttfs`, `POST /mono/presence`, `POST /mono/conversations/{id}/ab-tests/{ab}/vote` | Browser analytics/telemetry beacons |
| Internal staff admin / moderation / Turntable rating / cron / QA | `/admin/*`, `/turntable/*`, `/cron/*`, `/qa/*` | Employee-only internal operations (`403` for regular accounts) |
