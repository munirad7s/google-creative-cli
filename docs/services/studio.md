# Google AI Studio

Use [AI Studio](https://aistudio.google.com/apps) to build apps, [run models, manage saved prompts and inspect project usage](#beyond-build). The client uses private web protocols that can change. Browser actions use the English UI.

## Using Studio

Every command below follows `gcreative studio <noun> <verb>`. The same operation is available as `studio_<noun>_<verb>` in MCP and as `StudioClient(session).<noun>_<verb>(...)` in Python. Use a context-managed `GoogleSession()` in Python. CLI output is JSON. Supply required arguments positionally and optional ones as flags. MCP takes named arguments.

```sh
gcreative studio app library
gcreative studio app library --shared-with-me
gcreative studio gallery categories
gcreative studio gallery list --group featured
gcreative studio build options
gcreative studio app create --prompt "Build a small static calendar" --framework React
gcreative studio job wait "$APP_ID" --generation-id "$GENERATION_ID" --timeout 180
gcreative studio file list "$APP_ID"
gcreative studio file read "$APP_ID" src/App.tsx
gcreative studio version list "$APP_ID"
gcreative studio app download "$APP_ID"
```

A hosted ID is a bare app identifier. Use `drive/ID` for legacy Drive files and `bundled/slug` for gallery sources. Dates on the wire are [seconds as a string, nanoseconds]. Version IDs retain all nine fractional digits. Files are relative to the project root. For optimistic edits pass `--expected-hash` from the last read. An empty hash requires a new path. Downloads use unique files under `gcreative.paths.downloads_dir()`. A source ZIP contains the saved project, including any sensitive files the project author checked in. Treat it as private.

## Inputs, permissions and costs

- Prompts and instructions can span multiple lines. They must contain at least one non-whitespace character. Names are trimmed and must be single-line text without control characters.
- Attach local images, audio, video or documents with `--attachments`, once per file. The client checks file types and rejects symbolic links and files over 1 GiB. MCP accepts files only from the downloads and uploads folders by default. Set `GCREATIVE_UPLOAD_DIRS` to change the allowed folders. The selected model can have additional limits.
- Use the full ID returned by Studio for `confirm`. For example, `gcreative studio prompt rename prompts/abc "Trip notes" prompts/abc` changes the title of a prompt you own. Required CLI arguments are positional. App deletion and version restore require the CLI option `--confirm "$APP_ID"`.
- Prompt changes and hosted app edits, restores and deletions require ownership. The response formats used for saved instructions, Spaces, datasets and agents have no separate ownership flag. For these resources the client checks the target ID and relies on Studio to enforce access. Deletions have no undo command. Listings may lag changes, so check the item before retrying.
- Build and playground generations use quota. Stopping a job may still consume quota for submitted work. The client does not select paid keys or claim offers. GitHub operations can publish code and Cloud Run deployments can incur charges.

## Transport

HTTP uses the active profile and core cookie rotation, sign-in recovery, SAPISID signing and auth user 0. The client reads the Build page’s `WIu0Nc` bootstrap field. If missing, it tries `GCREATIVE_STUDIO_CLIENT_KEY`, then the second page key if the page contains exactly two keys. No key is embedded. A refresh invalidates the client's cached RPC objects. Response error bodies, cursors, upload handles, session headers, logging contexts and preview credentials are not exposed.

HTTP calls are JSON arrays with content type application/json+protobuf at `https://HOST/$rpc/SERVICE/Method`. Tables use zero-based response indexes. Unqualified methods use MakerSuiteService.

| Prefix | Host | Service |
|---|---|---|
| M | alkalimakersuite-pa.clients6.google.com | google.internal.alkali.applications.makersuite.v1.MakerSuiteService |
| C | same as M | google.alkali.boq.makersuite.makersuiteappletcontrol.proto.MakersuiteAppletControlService |
| A | alkalimakersuiteapplets.pa.clients6.google.com | google.internal.alkali.applications.makersuite.v1.applets.AppletGenerationService |

Bridge means the shared Chrome profile, headless by default. The page handles WAA, uploads, credentials and its own RPCs. The client only drives controls and observes responses. It blocks UpdateUserPreferences on these pages to prevent notification backfill. There is no automatic browser retry. The core supports GCREATIVE_HEADED=1. Never replay a guarded request. Chrome closes after the action.

chat send to a builder that is working goes into its queue over HTTP (status queued). A finished task answers 400, then the page is used.

One-click handover: when the automated page does not get a message through (refusal, timeout or a changed page), app create, app copy and chat send first look into the history whether the builder started anyway. If not, they open the page in an ordinary Chrome window without a debugging port and leave Send to the person. Build fills its text field from the address: `/apps?prompt=<text>` for a new app, `/apps/<id>?prompt=<text>` in an existing one (measured 2026-12-28). There is no parameter that submits. Addresses up to about 15,000 characters work, 26,300 did not; longer texts and attachments are saved in the app and the message points to them. The start is recognised over HTTP by a newer user message with a generation ID, or by a new own app. Without a click the result has status needs_click and the prepared address.

The JS logging interceptor assigns x-goog-ext-519733851-bin from logging context. The visit ID is separate. The HTTP client needs neither value. Waa/Create at page load alone does not classify an action. The loaded Build and editor bundles attach browser proof to CreateApplet [7], ForkApplet [11], CodeAssistantOffline [1], StreamRunAgentTask [3], ListCloudApiKeys [4], ProvisionAndInitializeApplet [3], ReconcileDevEnvironment [1] and ImportGitHubRepository [6]. Suggestion and generation helpers also use proof. The client never invokes those endpoints directly. Build keeps GenerateAccessToken and MintAppletAuthToken inside the page. Studio Drive reads use the scoped flow described below.

## Library, gallery and settings

| Command or feature | Transport and request | Result |
|---|---|---|
| app list | HTTP ListApplets [[1000],[[],cursor],0]. Source 1 requests Drive only, 2 hosted only. Omit unused subrequests. | [0] rows contain either Drive [0] or hosted [1]. [1] cursor. Local search matches names and descriptions. |
| app library | HTTP ListApplets + ListRecentApplets | Merge by ID, exclude gallery, use ownership for My apps or Shared with me. Recent-only entries count as by others, as in Build. |
| app recent | HTTP ListRecentApplets [] | [0][0] rows give accessed time, second time, source, name, description, pinned flag and app type. Source slots 8, 2 and 1 hold hosted, Drive and bundled references. |
| app forget | HTTP ForgetRecentApplet [[null,null,source],""] | Removes an unpinned reference, keeps the app. Confirmation repeats the ID. Pin/unpin also writes account preferences and is excluded. |
| app shared | HTTP ListSharedApplets [30] | [0] contains hosted sharing-management rows. This differs from the library's Shared with me tab. |
| gallery list | HTTP ListBundledApplets [] | [0] has [group,entries] pairs for showcase and template. Entry [0,1,2,3,6,7,8] gives slug, name, description, tags, categories, video and thumbnail. Search is local. |
| gallery categories, gallery list --group all or a category | HTTP GetAppletGalleryConfig [] | [0][0] contains category metadata and blocks. Block [1][2] holds app cards. Includes featured, templates, games, models, multimedia, Maps, tools and quickstarts. |
| app get, app settings | HTTP GetApplet [id] | [0] is the hosted app and [1] its active trajectory. App fields 0 ID, 1 modified, 2 created, 3 metadata, 4 state, 5 permissions ([0] owner, [1] can edit), 10 deployment. Metadata 0 name, 1 description, 2 prompt, 4 preset, 8 capability enums. The preset may be default. |
| Legacy and bundled app get | HTTP ResolveDriveResource [id,null,""] or LoadBundledApplet [slug] | Drive [1] or bundled [0] contains project [0] with metadata then files. Drive [2] can redirect to a hosted app. Bundled [1] holds display metadata. No automatic migration. |
| app settings with name or description | HTTP SaveApplet [id,metadata] | Check ownership and edit permission, preserve unrelated metadata and read back with GetApplet. |
| app sharing | HTTP GetAppletAccess [id] | Read only. Access code [0], [role,email] entries [1], chat visibility [2]. No access, invite or chat-visibility mutation. |
| app analytics | HTTP BatchGetAppletAnalytics [[id],["7d"],["visits"]] | [0] contains ID and metric pairs. Empty metrics are valid. Only the seven-day range is supported. |
| app delete | HTTP DeleteApplet [id] | Delete a hosted app you own. Repeat the app ID in confirm. An empty successful reply acknowledges deletion. List indexes may lag. No Drive deletion. |
| model list | HTTP ListModels [] | [0] models contain ID, version [2], display label [3], description [4], input/output limits [5,6], methods [7]. This catalog is broader than the chat selector. |
| build options | HTTP ListCodeAssistantFeatures [1] and GetWorkspaceAppConfig [] | Feature [0,1,2,3,8] gives ID, label, description, prompt and slug. Workspace [0][0] supplies IDs and titles. Selectors use the labels displayed in Build. |
| build surprise | HTTP GetImFeelingLuckyOptions with one user content part containing Generate an app | [0] list of prompt options, first field of each. No generation. |

## Building, chat and jobs

| Command or feature | Transport and request | Result |
|---|---|---|
| app create | Bridge Build prompt, Send, M.CreateApplet followed by A.StreamRunAgentTask or M.CodeAssistantOffline | Uses Build quota. If headless key lookup returns 403, check Recents before trying headed Chrome. Create response [0] app ID, [3] trajectory. Offline response [0] generation, [1] trajectory. Streaming acceptance uses HTTP status and the new history ID. |
| app build, agent run, agent send, agent status, agent wait, agent stop, agent files, agent download, agent save | Official Gemini API with the user's key: POST /v1beta/interactions {agent antigravity-preview-09-2026, agent_config {type, model, max_total_tokens}, input, environment, background}, GET and POST cancel on /interactions/ID, GET /environments/ID/files/PATH, ?alt=media for content | No browser, no attestation, no click. App files go in as inline sources (1 MB each, 2 MB in all), binary files stay out and are left alone when saving. Follow-ups reuse environment and previous_interaction_id. The project number comes from the consumer in the error of an API the project has not enabled, its tier from GetCloudProjectQuotaTier; anything but 20 (free) needs allow_cost. Free runs are kept one day, files seven days. Saving uses one CreateUserSnapshot and refuses when the app changed since the start. |
| Model, mode, framework and attachments | Bridge Advanced settings, mode selector and file input | React, Next.js, Angular, XR Blocks, Android. Default, Plan and Max. Neon, Helium, Hydrogen, 3.5 Flash Lite, Flash Latest and Flash-Lite Latest; the old names with "4" still work. Paid Carbon is excluded. Repeat --attachments with local paths. Never authorize a paid key or integration in this flow. |
| Feature chips, Surprise me and instructions | HTTP prompt discovery then Bridge | Repeat --features with slugs. Chips cover native apps, games, 3D/XR, layers, matching, translation, research, files, Maps, Workspace, SQL/auth, speech, music, images, video, chatbot, search, thinking and latency. Instructions are appended to this prompt. Persistent custom instruction changes are excluded. |
| app copy, app create --template | Bridge Copy app, name dialog, Remix app, C.ForkApplet or M.CreateApplet | Key lookup can return 403. [0] must be a distinct app ID. An optional prompt starts chat on that copy only. Multi-step Firebase/API-key setup and history-sharing toggles are not activated. |
| chat send | Bridge editor, optional New chat, textarea and Send, A.StreamRunAgentTask or M.CodeAssistantOffline | Uses Build quota. The stream can return 403 or time out. Creation and follow-ups return IDs without waiting for the finished project. A pending generation ID is flagged. Google may assign a title after submission. Check app settings after generation. |
| chat list | HTTP ListAppletTrajectories [id,pageSize,cursor] | [0] chats with ID, created/modified timestamps and title. [1] next cursor. |
| chat history | HTTP LoadCodeAssistantInteractionHistory [id,limit,null,null,cursor,trajectory] | [1] events, [2] older cursor. Event [0] message, [2] tool, [4] restore, [5] failure, [8] snapshot, [9] action, [12] state, [13] model, [14] message ID, [16] generation, [21] lifecycle. Text excludes thought parts. Tool bodies are omitted. |
| job status, job wait | HTTP history, ListCodeAssistantOfflineGenerations [null,null,[1,2],id] when needed | Poll one generation in the latest 100 events. A chat keeps one generation ID for all its messages, so only what follows the newest message counts: a snapshot ends it, any later work means running again. A failed step is the end only when nothing follows for a minute. quiet_seconds tells how long nothing has happened. Missing evidence stays unknown. Timeout returns timed_out, without canceling. Older jobs may need chat history with a larger limit. |
| job cancel | HTTP A.CancelAgentTask [id,generation] or CancelCodeAssistantOfflineGeneration [generation,id] | Acknowledges a cancel request. |
| queue send, queue edit, queue cancel | HTTP A.SendAgentFollowUpMessage [id,generation,userContent], EditAgentFollowUpMessage [id,generation,message,userContent], CancelAgentFollowUpMessage [id,generation,message] | Only for pending messages during an already running task. The builder takes them in between two steps (measured 2026-12-28, four notes in one run). Send returns message ID [0]. These are distinct from starting another guarded chat turn. |

## Editor, history and downloads

| Command or feature | Transport and request | Result |
|---|---|---|
| version list | HTTP LoadCodeAssistantSnapshots [id,50,search,cursor] | [0] snapshots, [1] continuation. Snapshot fields 0 author, 1 title, 3 timestamp, 4 manifest, 5 prompt. |
| file list | HTTP GetCodeAssistantSnapshot [id,true] or [id,null,timestamp] | [0][4] lists [path,SHA-256]. Legacy and bundled projects use inline base64 files. Empty project and missing snapshot are distinct. |
| file read, file search | HTTP C.StreamAppletBlobs [id,hashes] or inline project | [0] stream with header hash [0], chunks [1], trailer [2]. Verify each SHA-256. Read UTF-8 or base64. Literal search returns relative paths and line numbers. |
| file write, file delete | HTTP POST /_/upload then C.CreateUserSnapshot [id,changes,false,description,null,trajectory] | Same-origin resumable upload verifies the returned digest. Change [path,oldHash,null,[byteCount,newHash]] or deletion [path,oldHash,[]]. Response [2] indicates success. Re-read the manifest. No forced conflict resolution. |
| file move | HTTP C.StreamAppletBlobs and C.CreateUserSnapshot | Add new path and remove old in one revision, verify destination hash and old path absence. Folders are path prefixes. Empty folder operations and unsaved browser buffers are outside saved snapshots. |
| version restore | HTTP C.RestoreAppletToSnapshot [id,timestamp,"user",trajectory] | Response [0] error, [1] manifest. Repeat the hosted app ID in confirm to overwrite current files. The client compares the saved manifest against the selected version. |
| app preview, app run | Local URL construction, Bridge on /apps/ID?showPreview=true | App code can use API quota. Run confirms ProvisionAndInitializeApplet or ReconcileDevEnvironment before closing. Returns the signed-in preview URL. Does not export a bearer URL or keep a server running. Fullscreen is a URL option. |
| app download | HTTP manifest and file reads, local ZIP | Hosted versions, bundled sources and legacy projects. Includes saved project paths. Reject traversal and incomplete streams. |
| artifact download | HTTP DownloadBuildArtifacts [id,android] | Expect a gzip archive or a debug APK for Android. Decode response [0] chunks at [0] per chunk. Returns path and byte count. Does not execute artifacts. |

## GitHub and deployment

These HTTP commands require a connected GitHub account or an authorized Cloud project. External writes require the indicated confirm value. The client does not provision accounts, billing, keys or projects.

| Command | MakerSuiteService request | Result |
|---|---|---|
| github auth | GetGitHubAuthStatus [] | [0] equals 2 when connected, [1] scope state |
| github repositories, github branches | ListGitHubRepositories [page,30,search], ListGitHubBranches [owner/repo,100] | [0] repository rows or branches, [1] more indicator. Repository [2] full name, [3] description, [6] visibility. |
| github create | CreateGitHubRepository [name,description,null,public,null,[id]] | [0] full name, [2] visibility, [3] description. Private by default. Setting public publishes the source. Confirm repository name. |
| github link | LinkGitHubRepository [[id],repository] | Acknowledgement. Confirm owner/repo. |
| github status, github delta | CheckGitHubSyncStatus [[id]], GetGitHubCommitDelta [[id]] | Last sync [3], scenario [4]. Delta [0] when [1] valid. |
| github diff, github message | ComputeStagedGitHubDiff [null,null,null,[id]], GenerateGitHubCommitMessage [null,null,null,null,[id]] | [0] changed paths and enum codes or generated text. Message generation may use quota. Neither action sends a commit. |
| github push, github pull | PushNewCommit [null,null,message,null,[id]], PullGitHubChanges [[id]] | Push publishes a commit to the linked repository. Pull updates app files. Confirm app ID. |
| deploy start | CreateCloudRunService [project,null,service,null,null,null,null,settings,false], or UpdateCloudRunService [project,region,service,null,settings] | Confirm project/service. Create [0,1] returns actual project and region. Create uses Studio's region selection. Update uses the supplied region. Settings include optional operator key, app ID and optional proxy config from GetAppletDeploymentInfo [id,true] response [1]. Key comes only from GCREATIVE_STUDIO_DEPLOY_KEY in the process environment. No key is required as a tool argument. Cloud Run may incur charges. |
| deploy status, deploy wait | CheckCloudRunService [project,region,service] | [0] states 1 absent, 2 building, 3 failed, 4 succeeded unless [6] still building. Wait returns timed_out at the deadline. |

## Build features outside the client

Features in the web app may depend on experiments, deployment state, region or project type. The following controls have limited or no CLI and MCP support.

| UI feature | Browser controls or RPCs | Reason and available scope |
|---|---|---|
| Camera, microphone, dictation, Drive picker, Figma and GitHub import | Bridge media controls, GeminiSpeechToText, GetFigmaAuthStatus, ImportGitHubRepository | Device permission, external picker or connected OAuth flow required. GitHub import also carries WAA. Local file attachments use the site's file input. |
| Prompt completion, idea cards, suggestion carousel, auto-fix, visual edit, design variants, arena comparisons, annotation, thumbs and bug reports | AutocompleteAppletPrompt, ListCodeGenSuggestionCards, GenerateCodeAssistantSuggestionChips, GenerateDesignVariations, GetPendingArenaInteraction, StartArenaInteraction, ResolveArenaInteraction, RecordSessionTurnFeedback | The page owns guarded model calls and editor selection state. Feedback and bug submission would send data externally. No direct guarded RPC fallback. |
| Model entitlement, quota, paid key selector, notifications, persistent custom instructions, theme, editor preferences, pinned apps | ListCloudApiKeys, GetAiStudioBenefitTier, GetUserPreferences, UpdateUserPreferences | Protected key lookup and account settings. No account-setting commands or paid model selection. |
| Editor tabs, split view, formatting, find/replace, folder expansion, context menu, undo/redo, responsive devices, refresh and fullscreen | Local Monaco and preview state, ApplyFileSystemOperation, LoadSnapshotIntoContainer, StreamLogs and GetBufferedLogs | Saved-file search, edits, versions, preview and download are available. In-memory buffers, device emulation, console and hot-reload controls have no durable equivalent in the snapshot API. Logs may contain secrets and are excluded. |
| Android emulator, screenshots and signing, native build outputs | Editor toolbar, BuildApplet, DownloadBuildArtifacts | Download existing debug artifacts. Emulation, screenshots, signing and device setup require the editor or Android tools. |
| Share link, chat visibility, collaborators, hosted app publishing, unpublishing, user secrets, Maps, Workspace, Firebase, SQL, Google sign-in and project linking | GetAppletAccess, UpdateAppletAccess, UpdateAppletChatHistorySharing, CreateSharedAppletDeployment, DeleteSharedAppletDeployment, ListAppletSecrets, GetAppletSecret, UpsertAppletSecret, DeleteAppletSecret | Access reads only. The client does not change sharing, expose secrets, grant consent or configure cloud services. Repository save and Cloud Run publishing are isolated above. |
| Public site controls, custom domain registration and DNS, region migration, billing, live logs and production analytics | ValidateCloudRunVanityUrl, AttachCustomDomain, PurchaseCustomDomain, MigrateCloudRunRegion, DeleteCloudRunService, GetAppletCloudRunServiceLogs | Require a live deployment, cloud permissions, external side effects or possible charges. Limited analytics read available. |
| Drive migration, redirects, deleting legacy apps, linked repository OAuth, Build Wrapped and experimental agent schedules | ResolveDriveResource, SeverAppletRedirect, DeleteDriveApplet, GetBuildWrapped, UpdateBuildWrappedSharing, ListAppletAgents, CreateAppletAgentSchedule | Legacy migration can alter or remove existing data. OAuth, recap sharing and schedules require account or persistent changes. |
| Search, sort, tags, recently viewed, example cards, instructions and docs links | Local filtering of ListApplets, ListRecentApplets, GetAppletGalleryConfig | Use search, group and library filters. Sort the JSON results locally. External help destinations and UI navigation have no separate project operation. |

## Beyond Build

Use `chat send` for Build editor changes, `playground start` for ordinary model calls and `prompt list` for saved Drive chats. Model availability varies by profile.

```sh
gcreative studio model list
gcreative studio model access
gcreative studio model get gemma-4-26b-a4b-it
gcreative studio token count gemma-4-26b-a4b-it "How do tides work?"
gcreative studio playground options
gcreative studio playground start "Explain tides in two sentences." --settings '{"temperature":0.5}'
gcreative studio playground wait "$JOB_ID" --timeout 90
gcreative studio code render "Summarize this paragraph." --language TypeScript
gcreative studio prompt list
gcreative studio voice list --search Fola
gcreative studio project list
gcreative studio usage metrics "$PROJECT" --metric 1
```

### Authentication and results

All service calls below use prefix M above unless otherwise labelled. HTTP uses the same GoogleSession, ApiaryRpc, cookie refresh hook and runtime WIu0Nc lookup as Build. Drive v3 is a separate origin. The page uses M.GenerateAccessToken ["users/me"] for Drive. The service confines its first response field to the in-memory request header for HTTPS GET on www.googleapis.com/drive/v3/files. It disallows redirects and never returns that field. No new OAuth grants. No user key is accepted for generation. The browser handles proof internally. No proof is harvested, supplied or replayed. A transport denylist covers identified guarded calls. No raw RPC tool is exported.

Indexes are zero-based. Unspecified request arguments are empty. Paginated HTTP lists usually return rows [0] and cursor [1]. Cursors stay internal. Downloads go into `downloads_dir()`. Saved outputs may include private text.

### Playground, generation and media

| Operation | Transport, fields and behavior | Usage and limits |
|---|---|---|
| model list, model get, model quota | HTTP ListModels as above, GetModel [models/ID] returns one model in the same shape. [8,9,10] default temperature, top P and top K. GetModelQuota [models/ID] exposes numeric slots only. | An empty quota response means the limits are unspecified. |
| model access | Bridge /prompts/new_chat → Model selection → All. Match visible card ID to ListModels. Check currency, pricing and paid labels. | The picker may offer Gemma 4 26B A4B IT and 31B IT without pricing markers. Video requires an explicit free label. |
| playground options | Local modes, control labels and default model. | Use these labels when specifying settings. |
| token count | HTTP CountTokens [model,contents] or [model,null,request] with system or attachments. Content [parts,role], text part [null,text], file part [null,null,[mime,base64]]. Nested request [0,1,5] model, contents, system content. Result [0] total. | No generation or credits. |
| playground start, chat | Bridge /prompts/new_chat. Run after selecting an exact ID with no user key. GenerateContent request [0] model, [1] contents, [2] safety, [3] config, [4] proof, [5] system, [6] tools. Stream envelope [0] messages, message [0] candidates, candidate [0] content, content [0] parts. Part [1] text or [2] MIME and bytes. Code, execution output and function calls appear in parts [7,8,10]. Function arguments decode protobuf Struct values. Excludes thoughts [12]. | Uses free quota. The client rejects priced models and requests carrying a user API key. Headless requests can return 403. |
| Follow-ups, compare, attachments | Repeated `--followups` sends successive user messages in the same tab. Repeated `--attachments` uses the file input on the first turn. `playground compare` uses two distinct model IDs in independent sessions with the same prompt and settings. | Up to ten chat turns or one media prompt. Compare uses quota twice. Results are ordered independent runs, without native side-by-side state, arena voting or simultaneous streaming. Drive picker, camera capture and mic permissions excluded. |
| Run settings and tools | JSON `--settings` keys temperature, top_p, max_tokens, thinking, media_resolution, stop, system, search, code, url, structured and functions. Use displayed option labels, booleans for switches, an object for structured schema or array for function declarations. Uses Code Editor and Save inside the tool dialog. | Hidden or disabled controls may time out. No arbitrary function execution, persistent preferences or safety override. The UI also offers model-dependent safety, stop chips and Reset. |
| playground status, playground wait, playground stop | Local start returns job_id immediately. Worker closes Chrome on completion, failure or stop. State under `studio-jobs/ID` holds status and visible results. Wait returns timed_out at deadline. Stop requests UI Stop or closes the page. Jobs may wait on the core profile lock. | Streams limited to 35 seconds per turn, no automatic retry. Stop is best effort. Already submitted turns can consume quota. A stale local job is unknown. |
| code templates, code export, code render | HTTP GetGetcodeTemplates [1] rows [type,language,template]. Local export writes a Python Gen AI SDK sample from model, prompt and SDK JSON config. Render uses Bridge Get code and the selected language's code block, no Run. | Render supports Python, TypeScript, REST, Go, Java and .NET. Colab, clipboard and external library links remain browser actions. |
| Image | `playground start --mode image` on /prompts/new_image, or chat image models. GenerateImage [0] model, [1] prompt, [2] proof, [3] options. Result [0] images [base64,mime,blocked reason]. Multimodal GenerateContent uses inline data. | Select a compatible model. Priced Nano Banana cards are excluded. The image page may open without a selected Imagen model. Aspect ratio is available. The client does not set batch size. |
| Video | `--mode video` on /omni. /prompts/new_video and /generate-video redirect here. GenerateVideo [0] model, [1] prompt, [7] proof, [8] reference inputs. Response [0] operation name. UI also exposes duration, aspect_ratio, resolution and frame_rate. | Requires an explicitly free model. Omni interaction streams cannot be treated as GenerateVideo operations. Interactive video WebRTC, reference-frame editing and frame extraction are unsupported. |
| video status, video wait | HTTP GetGenerateVideoOperation [operation] → [0] done, [1] outputs with Drive ID [0][0], [2] filtering reasons. Fetch by asset download. | Poll an existing operation without starting a new generation. |
| Speech | `--mode speech` on /generate-speech. Create new dialog → Speech block text and optional second block. Settings voice, speaker2 and voice2. GenerateContent proof [4]. Audio inline [mime,data] saved locally, raw L16 as .pcm. | Priced TTS models are excluded. Voice style, expressive cues, screenplay previews and per-block playback remain UI controls. |
| voice list, voice custom | HTTP ListModels model [66] built-ins [name,description,pitch,group,language,accent,gender,style,use case]. ListVoices [50,cursor,project,…] with type filters [11] and search [12]. | Built-ins vary by model. ListVoices and GetVoice may return HTTP 400. The UI offers a larger library with language, gender, pitch, style and use-case filters. |
| Voice design, replica, saved voices and dictation | New voice offers design text, recording and upload. CreateVoice [voice,flag,proof], DeleteVoice [name,proof,project], ImprovePrompt [prompt,proof,mode], GeminiSpeechToText [audio,proof]. | Voice replication requires consent and audio. No microphone recording or direct dictation RPC. Use `--mode transcribe` with an audio attachment and an explicit eligible model. Priced Transcribe models are excluded. |
| Music | /new_music. `--mode music` with a Lyria ID, text and optional audio. Generate button, multimodal stream and inline audio handling. | Lyria 4, 3.5, 3 Pro and Clip can show a per-request price. Priced models are excluded. The browser handles submission with no direct HTTP fallback. |
| live options, Live API | HTTP model catalog and built-in voices. /bidi redirects to /live. /live-api is an introduction. Browser uses /v1/bidiGenerateContent or /v1/createInteractionBidiStream with proof in the initial setup. | Discovery only. Microphone, camera, screen, proactive video, function calls, automatic responses, context and live translation need a sustained bidirectional session, user devices and a permitted model. The client does not maintain a live session. |
| Titles, autocomplete, automatic tools and research | GenerateTitle [first text,second text,proof]. CreateInteraction and CreateInteractionStream nested request [3], proof [4]. GetInteractionStream attaches proof [4]. | Browser autosave is suppressed. No standalone title, research or orchestration command. The stream parser rejects unrecognized protocols. |

Catalog families include Gemini 4 Neon, Hydrogen, Carbon, 3.x Flash, Lite, Pro previews, Latest aliases, Decision, Gemma, Antigravity and Deep Research, image, robotics, transcription, TTS, Live and translation, Genie, Omni and Lyria. `model list` is authoritative for the IDs and method list. The Bridge checks the current picker before pressing Run. A mode and model must be compatible. Permission to spend is never inferred from an available project.

### Library, sharing and storage

| Operation | HTTP request and result | Usage and limits |
|---|---|---|
| prompt list | ListPrompts [100,cursor] → [0] prompt objects, [1] next cursor. Metadata [4] has title [0], description [1], owner [2] with ownership flag [2][1], dates [4], capabilities [5]. | History is /library. /prompts routes there. Local title search. |
| prompt get | GetPrompt [prompts/ID]. [0] name, [3] generation settings with model [2], [12][0] system text, [13] chat, [14] comparisons. Chat [0] chunks, [1] draft. Chunk [0] text, [8] role, [18] token count, [19] thought. | Media and tool-only chunks can lack visible text. |
| prompt sharing | GetPrompt and Drive files.get with explicit fields shared, ownedByMe and capabilities. | No invitations or permission writes. |
| prompt create, prompt rename, prompt delete | CreatePrompt [draft] returns prompt [0] ID. UpdatePrompt [full prompt] preserves fields and changes metadata title only. DeletePrompt [name] acknowledges deletion. | Rename and delete require ownership and the full prompts/ID in confirm. Rename reads the updated title back. |
| instruction list, instruction get | ListSavedSystemInstructions [] → [0] instructions. GetSavedSystemInstruction [id] → [0] record [id,title,text,…,created,updated]. | List can omit text. |
| instruction create, instruction update, instruction delete | CreateSavedSystemInstruction [[null,title,text]], UpdateSavedSystemInstruction [record], DeleteSavedSystemInstruction [id]. Create and update [0] record. | Update replaces the text. Update and delete require the full instruction ID in confirm. |
| asset list, asset get, asset download | GetAppFolder [0] Drive folder ID. Drive files.list with parent and trash filters, files.get for metadata or alt=media. Local search and unique media destinations. | Limited to supported image, audio and video MIME types. No Drive-wide crawler or deletion. |
| stash list, agent files | ListFilesInScs [0] references. Agent files use the selected agent's workbench instead of a standalone /files/ page. | SCS can return 403. No SCS keys, independent uploads, secrets or file mutations. |

### Discovery, dashboard and data

| Operation | Transport, request → result | Usage and limits |
|---|---|---|
| sample list, sample get, model starters | Local bundle list with 70 public IDs including the gempix aliases. HTTP GetSample [samples/ID] returns [id,prompt]. GetEmptyStateConfig [model] returns model cards [1]. | No creation or generation. Starter cards vary by model. |
| notice list, service incidents | HTTP ListPromos [0] title and message pairs. ListIncidentsHistory [0][0] incident ID, title, state, updates, severity. | Read only. No offers claimed or messages sent. |
| account status | HTTP GetAiStudioBenefitTier [0] tier, GetUserRestrictions [1,2] flags. | Does not enroll in benefits. |
| project list, project default | HTTP ListImportedProjects [4] names. ListCloudProjects [null,cursor,null,1,null,names] → rows [resource,slug,label,billing,…,tier]. GetDefaultCloudProject [1][0] resource and slug. | ListLinkedProjects without context can return 400. |
| key list | Bridge /api-keys, ListCloudApiKeys [100,cursor,scope,projects,proof,mode] → first visible page [0]. Only display name [1] and project [5] are projected. | Headless mode can return 403. Key values are never returned. |
| key names | HTTP FetchApiKeyNames [project,UIDs,false] → [0] UID/name pairs, names only in output. | Supply key UIDs. Do not pass key values. |
| project tier, project rates, quota models | HTTP GetCloudProjectQuotaTier [project] → [0] tier. ListModelRateLimits [project] → [0] rows [model,tier,metric,window,value,group,…,model ID]. ListQuotaModels [0] model, grouping and metric tables. | Tier 20 free, 25 Builder Pass and 30/40/50/60/70 paid tiers. Enumerations can vary. |
| project limit, project limits | HTTP GetProjectUsageLimit [project] or BatchGetProjectUsageLimits [[projects…]]. Row [0] project, [1] limit, [2] spend, [3] additional amount, meaning unconfirmed. Money [currency,units,nanos]. | A multi-project request can return 403. |
| usage metrics | HTTP FetchMetricTimeSeries. [4] period, [6] aggregation, [7] project, [8] subgroup, [9] tiers, [10] metric codes, [16] time zone offset. [0] series, [1,2,3] start/end/step. Series [0] timestamp/value pairs, [1] model, [3] method, [5] service, [6] model ID. | Dashboard metric codes include 1, 2, 5, 6, 8, 9, 12–17, 21, 22. Some enum combinations may be unavailable. Time buckets can lack values. |
| billing list, billing get, billing credits | HTTP ListBillingAccounts [0] rows, GetBillingAccount [billingAccounts/ID]. Fields [0,1,2,3,6] name, label, currency, tier, numeric amount. BatchGetCredits [[projects…]] → [0] credit rows. | Credit rows may be empty. Amount interpretation is uncertain. /usage routes to /rate-limit or /spend for selected tabs. Embedded billing GetSdui is a separate portal. No invoice or purchase operation. |
| trace status, log functions, log count | HTTP GetTracesLoggingStatus [project,""] → preset [0], enabled [1], state [2]. ListFunctionNames [project] → [0]. CountSessionTurns [project,filter] → [0]. | Does not enable or disable logging. |
| log list, log get | Bridge /logs waits for ListSessionTurns [parent,size,cursor,filter,key,proof]. First page metadata only. HTTP GetSessionTurn [turn,project] → name [0], request model [1][0], created [6]. | The HTTP transport rejects ListSessionTurns because it requires browser proof. No log bodies are returned. |
| dataset list, dataset get | HTTP ListDatasets [project,size,cursor] and GetDataset [datasets/ID,project]. Dataset [name,display name,turn IDs,timestamp,sharing flag,description]. | Access depends on the selected project. |
| dataset create, dataset delete, dataset export | HTTP CreateDataset [project,private empty dataset] → dataset. DeleteDataset [dataset,project]. ExportDataset [project,dataset_id=NAME,"",format] → [base64,mime]. CSV 1, JSONL 2. Local file only. | Creation requires a free-tier project. Delete requires a private dataset and the full datasets/ID in confirm. Logs may show billing setup even on free projects. No turn uploads or export to Sheets. |

### Agents, automation, Spaces and Evals

| Operation | HTTP request → result | Usage and limits |
|---|---|---|
| agent templates, agent template, connector templates | ListAgentTemplates [0] rows [id,title,description,icon,model,…]. GetAgentBuilderTemplate [id] → [0] template with instruction [5]. ListConnectorTemplates [0] ID, name and description. | No OAuth or credential binding. |
| agent list, agent get | ListAgents [20,cursor,project] → [0] agents. GetAgent [agents/ID,project] → [0]. Agent [0] ID, [6,7] description and name, [11] model config, [25] resource. | The agent ID and resource name are separate fields. |
| agent create, agent delete | CreateAgent [definition,project] → [0] agent. Definition [1] model, [2] instruction, [7] display name. DeleteAgent [agents/ID,project] → acknowledgement. | Creation requires a free-tier project. Project and model support may vary. The agent dashboard may require paid access. Delete requires the exact ID from [0] in confirm. No agent execution. |
| environment list, conversation list | ListEnvironments [20,cursor,project], ListConversations [project,20,cursor]. [0] resource IDs. | Agent builder routes such as /agents, /agents/manage, /agents/gallery, /agents/new and /agents/create depend on account access. |
| trigger list, trigger get, trigger history | ListTriggers [20,cursor,filter,project,optional agent]. GetTrigger [name,project] → [0] trigger. [0,4,5,6,8,23] ID, created, modified, state, display, agent. ListTriggerExecutions or ListTriggerDeliveries [name,20,cursor,filter,project] → [0] identifiers. | ListTriggers can return 500 even with project context. Trigger routes require an agent. No scheduling or execution. |
| applet agents, applet sessions | ListAppletAgents [hosted ID], ListAppletAgentSessions [hosted ID] → [0] IDs. | Read only. No schedules or new sessions. |
| item list, item get | ListItems [50,cursor,type,flag], GetItem [items/ID]. Item [0] name, [1] type, [2] title, [6,7] timestamps. | Type 1 conversation, 2 app. The optional flag is provisionally interpreted as archived. Read only. |
| space list, space create, space delete | ListSpaces [50,cursor], CreateSpace [[null,title]] → space [0,1,2,5,6] resource, title, description, created, modified. DeleteSpace [spaces/ID]. | Create an empty Space. Delete requires the full spaces/ID in confirm and a match in ListSpaces. |
| space conversations, space window | ListSpaceConversations [spaces/ID] → [0] conversations. GetSpaceWindow [name] → expected [space,items]. | GetSpaceWindow can return HTTP 400. Its response mapping is provisional. |
| eval list | ListEvalCampaigns, ListEvalTasks, ListEvalSubmissions, ListEvalSkills, ListEvalFeedbackTemplates or ListEvalAutoraters. No arguments, expect [0] ID rows. | Restricted accounts may receive HTTP 403. |
| otto list | ListOttoAgents, ListOttoActivity, ListOttoConversations or ListOttoMemories. Optional agent ID. [0] ID rows expected. | These services may return HTTP 501. |

### Remaining bundle and page surfaces

The web app references these additional RPCs. Their presence in the bundle does not guarantee access or establish a request shape. The client exposes no generic RPC command.

| Surface and RPCs | Boundary |
|---|---|
| Key and project administration | Bridge proof on GenerateCloudApiKey [1], UpdateCloudApiKey [2], DeleteCloudApiKey [1], VerifyCloudProject [2] and CreateCloudProject. The client does not write keys. UpdateCloudProject, ImportProjects, RemoveProjects, UpdateProjectCachingSettings, UpdateProjectUsageLimit and CreateOrGetHostedProjectOAuthClient would change project state. |
| Verification, account and consent | CheckUserStatus, VerifyUser, GetUserVerificationStatus, GetTermsOfServiceStatus, AcceptTerms, AcceptTermsOfService, GetCloudSqlTos, AcceptCloudSqlTos, GetGeminiConnectConsentContext, ToggleExperimentsOptIn, GetEapParticipation and UpdateEapParticipation belong to onboarding or identity gates. No verification, consent or account changes. GetLoggingContext and Log are page infrastructure. |
| Credits, portal and support | GetGdpProfileAndBenefits, CreateGdpProfile, ClaimGdpCredits, LogGdpInteractionEvents, GetEmbeddedPortalParameters, GetPrepayEligibility, StartBillingAccountVerification, UpgradeAndDisablePrepay, GetSupportCase, CreateSupportCaseComment and EvaluateTargeting. Account benefits, payment instruments, portal parameters, targeting and support workflows excluded. No claims, enrollment, portal sessions or contact. |
| Logs and sharing | EnableTracesLogging, DisableTracesLogging, UpdateTracesPreset, ToggleInteractionsLogging, ContributeSessionTurn, BulkDeleteSessionTurns, UpdateDataset, GetSession and RecordSessionTurnFeedback. No sharing, deletion of existing logs, contributions or settings changes. |
| Additional model tools | AutocompletePrompt, CheckImage, GenerateFunctionCallAnswer, CreateDecision, GenerateAppletLogo, StartComparisonGeneration, GetComparison, CancelComparisonGeneration, StartInteractiveVideoWebRtcSession, StreamExtractVideoFrames and UploadVoices. Require a matching model, stream, consent or nonempty editor state. The client runs comparisons in separate browser sessions. ProxyStreamedCall, ProxyUnaryCall and ProxyUnaryFileApiCall depend on method and key context and can carry proof. No arbitrary proxy calls. |
| Agents and agent data | UpdateAgent, GetConversation, ListLegacyConversations, GetInteraction, CancelInteraction, GetVersionedSystemInstruction, GetEnvironment, CreateEnvironment, DeleteEnvironment, GetEnvironmentFiles, GetEnvironmentFileContent, UploadEnvironmentFile, UploadScs, ListCredentials, GetCredential, CreateCredential, UpdateCredential, DeleteCredential and ExchangeAndStoreOAuthCredential. Legacy lists may return 400. No environment provisioning or external connection. |
| Applet jobs and scheduling | CreateAppletAgent, GetAppletAgentFiles, GetAppletAgentSession, CreateAppletAgentInteractionStream, CreateAppletAgentSchedule, UpdateAppletAgentSchedule, DeleteAppletAgentSchedule, CreateTrigger, UpdateTrigger, DeleteTrigger, GetTriggerDelivery and RunTrigger. Applet schedule fields [0,1,3,4] app, agent, prompt, display. Running or scheduling a trigger can invoke external actions or spend quota. |
| Orchestration and Otto | CreateOrchestrationStream, LoadOrchestrationAgent, GenerateOrchestratorSuggestions, ListOrchestratorAgentPermissions, SetOrchestratorAgentPermissions, SyncOrchestratorTriggers. The permissions list may return 403. GetOttoAgent, GetOttoAgentConfig, GetOttoMemory, CreateOttoAgent, DeleteOttoAgent, EnableOttoAgent, DisableOttoAgent, UpdateOttoAgentAccess, UpdateOttoAgentConfig, StartOttoGitHubConnect, StartOttoSlackConnect and DisconnectOttoSlack depend on Otto availability. No connected-account changes. |
| Spaces and ideas | AddItemToSpace and RemoveItemFromSpace take space and item names. UpdateSpace, UpdateItem, DeleteItem and UpdateIdea change existing content. HTTP idea list uses ListIdeas [] → [0] IDs. |
| Evaluation work | GetEvalCampaign, GetEvalUserScratch, ClaimNextEvalTask, ClearEvalActiveAttempt, SaveEvalActiveAttempt, SaveEvalFreePlayDraft, AddEvalSubmission, GetAutoraterResult, RunAutorater, SaveEvalAutorater, DeleteEvalAutorater, SaveEvalCampaign, SetEvalCampaignStatus, DeleteEvalCampaign, SaveEvalFeedbackTemplate, DeleteEvalFeedbackTemplate, SaveEvalSkill, DeleteEvalSkill, SaveEvalTask and DeleteEvalTask. Requires Eval access. No task claims, submissions or destructive actions. |
| Build-adjacent stubs | GetAppletTrajectory, GetAppletAnalytics, StoreRecentApplet, ListCodeAssistantConfigurations, SaveDriveApplet, StreamCodeAssistantOfflineGeneration, GetSharedBuildWrapped, ListProxyAtRiskApplets, ListUnsetAppletSecrets, GetHostedProject, GetFigmaFileMetadata, DisconnectFigmaAccount, DisconnectGitHubAccount, RetryArm. Existing Build alternatives and limits above apply. No account unlink, secret enumeration, legacy conversion or experiment writes. |
| Deployment administration | ListCloudRunServices, BatchCheckCloudRunServices, CheckSharedAppletDeployment, ListUserCustomDomains, GetCustomDomainQuota, GetCustomDomainStatus, SearchCustomDomains, PrepareCustomDomains, DetachCustomDomain and ResendCustomDomainVerificationEmail require deployment context or external changes outside the client. |
| Internal and navigation surfaces | FetchBuganizerIssue, FetchChangelistContent, FetchPiperFile and QueryCodeSearch are internal tools without an authorized target. /home, /learn, /templates, /canvas, /robotics and model landing pages provide navigation, public examples, documentation or existing Build/playground routes. /status shows incidents. Onboarding, sign-in, callback, verification and error routes are not independent content operations. |
