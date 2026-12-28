# google-creative-cli

**Unofficial command line tool and MCP server for Google's creative AI apps:** Google Flow (Veo 3.1 video,
Nano Banana images), Flow Music (Lyria 4 songs), Google AI Studio (Gemini and Gemma, Build apps) and
Pomelli by Google Labs (marketing campaigns). Sign in once in Chrome. No API key, no browser left open.

[![CI](https://github.com/munirad7s/google-creative-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/munirad7s/google-creative-cli/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![MCP server](https://img.shields.io/badge/MCP-server-black.svg)
[![Glama MCP server score](https://glama.ai/mcp/servers/munirad7s/google-creative-cli/badges/score.svg)](https://glama.ai/mcp/servers/munirad7s/google-creative-cli)

<!-- mcp-name: io.github.munirad7s/google-creative-cli -->

```bash
gcreative login                                        # once, in Chrome
gcreative music song generate "warm lo-fi, Rhodes piano" --instrumental --length-s 60
gcreative music play                                   # listen to your latest songs
gcreative flow generation start ...                    # Veo video or Nano Banana image in a Flow project
gcreative pomelli campaign create ...                  # a social media campaign from your Business DNA
gcreative studio file read <app-id> src/App.tsx        # code of an AI Studio Build app
```

419 commands, every one also available as an MCP tool for Claude Code, Claude Desktop, Cursor, Codex,
Gemini CLI or any other MCP client. Each command explains itself with `--help`; each service has a document
under [`docs/services/`](docs/services).

## What you can do

| Service | Web app | Commands | Highlights |
|---|---|---|---|
| **Flow Music** | [flowmusic.app](https://www.flowmusic.app/) | `gcreative music` (139) | Generate songs with Lyria 4 from a prompt or your own lyrics, extend, replace sections, cover/remix, split stems, download MP3/WAV/M4A/MP4, lyrics, cover art, music videos, playlists, the producer chat, playback through your speakers |
| **AI Studio** | [aistudio.google.com](https://aistudio.google.com/) | `gcreative studio` (138) | Build apps: list, read and write files, versions, ZIP and APK downloads, GitHub sync; saved prompts and system instructions; models, quotas, rate limits, usage and billing; token counting; Get code; playground (Gemini chat, image, video, speech and music generation); agents, datasets, logs |
| **Pomelli** | [labs.google.com/pomelli](https://labs.google.com/pomelli) | `gcreative pomelli` (77) | Business DNA from a website, campaigns and creatives, product photoshoots, promo videos and GIFs, brand book PDF, brand website, Google Ads and Business Profile integrations |
| **Flow** | [flow.google.com](https://flow.google.com/) | `gcreative flow` (52) | Projects, Veo 3.1 video and Nano Banana image generation, extend and edit, upscale to 1080p/4K, scenes, characters, assets, custom tools, credits and model pricing |

## Install

Needs Python 3.12+, Google Chrome (or Chromium) and Linux or macOS. Windows is not supported yet.

```bash
uv tool install google-creative-cli
```

`pipx install google-creative-cli` works too, and `uv tool install git+https://github.com/munirad7s/google-creative-cli`
installs the latest code from GitHub. Playback needs [mpv](https://mpv.io). For Claude Desktop, Claude Code and
Gemini CLI there are one-step installs below.

## Sign in

```bash
gcreative login                    # opens Chrome; sign in to Google
gcreative login --service music    # also sign in to Flow Music (it has its own login)
gcreative status                   # which account, which services work
```

Already signed in to Google in another dedicated Chrome profile, for example the one of
[notebooklm-mcp-cli](https://github.com/jacob-bd/gemini-notebook-mcp-cli)? Take that login without a window:

```bash
gcreative login --from-chrome ~/.notebooklm-mcp-cli/chrome-profiles/default
```

Several accounts: `--profile work` on any command, or `GCREATIVE_PROFILE=work`. Always-on machines can renew
the login on a schedule: `*/30 * * * * gcreative refresh`.

## Use with Claude, Cursor, Codex and other MCP clients

The MCP server publishes all 413 tools (about 42,000 tokens of descriptions). Most clients do better with
**compact mode**: five tools (`gcreative_actions`, `gcreative_describe`, `gcreative_run`, `auth_status`,
`auth_refresh`) that search and run the same actions.

Sign in with `gcreative login` first. Without the command line tool installed:
`uvx --from google-creative-cli gcreative login`. The one-step installs
below need [uv](https://docs.astral.sh/uv/getting-started/installation/) and run the server in compact mode.

| Client | One-step install |
|---|---|
| Claude Desktop | Download `gcreative-<version>.mcpb` from the [latest release](https://github.com/munirad7s/google-creative-cli/releases/latest) and open it |
| Claude Code | `/plugin install gcreative --marketplace munirad7s/google-creative-cli` |
| Gemini CLI | `gemini extensions install https://github.com/munirad7s/google-creative-cli` |

With the command line tool installed, Claude Code:

```bash
claude mcp add --scope user gcreative -e GCREATIVE_MCP_MODE=compact -- gcreative-mcp
```

Codex CLI and Gemini CLI:

```bash
codex mcp add gcreative --env GCREATIVE_MCP_MODE=compact -- gcreative-mcp
gemini mcp add -e GCREATIVE_MCP_MODE=compact gcreative gcreative-mcp
```

Claude Desktop, Cursor, Windsurf and other clients with a JSON config:

```json
{
  "mcpServers": {
    "gcreative": {
      "command": "gcreative-mcp",
      "env": { "GCREATIVE_MCP_MODE": "compact" }
    }
  }
}
```

`gcreative mcp` starts the same server as `gcreative-mcp`. To publish only some services in full instead:
`GCREATIVE_MCP_SERVICES=flow,music`. Tools that spend credits, publish something or cannot be undone say so
in their description, so the client can ask first.

The server is in the [official MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.munirad7s/google-creative-cli)
as `io.github.munirad7s/google-creative-cli`, and [Glama](https://glama.ai/mcp/servers/munirad7s/google-creative-cli)
lists it with its tools and quality score.

## Listen

```bash
gcreative music play                          # your latest 20 songs
gcreative music play <song-id> <song-id>      # these songs
gcreative music play --playlist <id> --shuffle
gcreative music play --favorites 30 --background
gcreative music player now                    # also pause, resume, next, prev, stop
```

Songs stream through [mpv](https://mpv.io); nothing is downloaded. In the foreground mpv's keys work:
space pauses, arrows seek, `>` skips, `q` quits.

## How it works

It is built the way [notebooklm-mcp-cli](https://github.com/jacob-bd/gemini-notebook-mcp-cli) is built:

1. `gcreative login` opens Chrome on a dedicated profile (`~/.gcreative/chrome-profiles/<profile>`). You
   sign in there once. The tool reads the cookies over Chrome's DevTools port and stores them in
   `~/.gcreative/profiles/<profile>/auth.json` (mode 600).
2. Every command then calls the same internal endpoints the web apps call, over plain HTTP: batchexecute
   for Flow, `*.clients6.google.com/$rpc` with a SAPISID hash for AI Studio and Pomelli, and Flow Music's
   own session.
3. When Google's short-lived cookies age out, the tool rotates them over HTTP; if that is not enough, it
   starts Chrome hidden on the saved profile for a few seconds so Google reissues them. On some computers
   (seen on macOS) Google ties the login to Chrome, and only Chrome can renew it, every ten minutes. The tool
   does that by itself, but it needs the profile for it: quit a Chrome window that is open on it (Cmd+Q).

### What needs a browser

Google protects some creation steps with an invisible bot check (reCAPTCHA or a similar attestation) that
only a real browser page passes. **This tool never fakes, replays or works around those checks.** It runs
those steps in a real Chrome page on your profile, the way you would click. Everything else is plain HTTP.

If Google does not accept that page either (AI Studio often answers 403), you are asked for **one click**:
`studio app create`, `studio chat send` and `studio app copy` open AI Studio in an ordinary Chrome window with
your prompt filled in, wait until you have pressed Send, and go on with the IDs as usual. Long prompts and
attachments are stored in the app as files first. Without a screen you get the prepared address to open
anywhere. `--wait-click 0` does not wait and returns `"status": "needs_click"`. While the builder is working,
`studio chat send` puts further instructions straight into its queue: no browser, no click.

### Building without any click

The Build tab of AI Studio only accepts a start from a person, and this tool does not get around that. Google
offers its building agent (Antigravity, on the same Gemini models) officially through the
[Gemini API](https://ai.google.dev/gemini-api/docs/antigravity-agent) as well, and there nobody has to click:

```bash
export GEMINI_API_KEY=...                       # or GCREATIVE_GEMINI_KEY_FILE=~/path/to/file
gcreative studio app build <app-id> "$(cat brief.md)"
```

The agent gets the files of your app, works on a Linux computer at Google, and the result is saved in the app as
a new version. In single steps: `studio agent run`, `agent status`, `agent wait`, `agent send` for follow-ups,
`agent files`, `agent download` and `agent save`; `agent run` without an app starts from nothing.

Runs on a project without billing are [not charged](https://ai.google.dev/gemini-api/docs/billing). The tool looks
up the project behind your key before every run and refuses one that is billed, unless you pass `--allow-cost`.
On the free tier Google may use what you send to improve its products, so keep confidential data out of it.
Creating an empty app in AI Studio still takes a person.

| Service | Plain HTTP | Through a Chrome page |
|---|---|---|
| Flow Music | everything, including making songs | nothing |
| Pomelli | everything, including campaigns, photoshoots and promo videos | nothing |
| Flow | projects, media, scenes, characters, models, pricing, exports, downloads | image and video generation, uploads, custom tool builds (hidden Chrome works) |
| AI Studio | apps and their files, versions, downloads, saved prompts, token counting, code export, projects, usage, limits, billing, datasets, agent templates, Spaces | creating an app, builder chat, copying an app (one click from you if Google refuses the page), chat and media generation, API key names, logs (these need a visible window: `GCREATIVE_HEADED=1`) |

## FAQ

**Is this the Gemini API?** No. The [Gemini API](https://ai.google.dev/) uses an API key per Google Cloud
project and is the official way to call Gemini models from code. This tool drives the web apps with your
own login, so it also reaches things the API does not have: Flow projects, Flow Music songs, AI Studio Build
apps and Pomelli.

**Does it cost money?** Only what the web apps would charge you. Generating in Flow and Flow Music uses your
plan's credits; the commands that spend credits say so. Reading, listing and downloading are free.

**Can Google block my account?** The tool uses unofficial endpoints. Google can change them at any time or
limit accounts that use them heavily. Use your own account, at a human pace, at your own risk.

**Why not drive a browser for everything?** A browser for every call is slow and fragile. Plain HTTP calls
take milliseconds and keep working without a window; Chrome only starts where Google insists.

## Security

Your `auth.json` is as good as your Google password for these services: keep it private, never paste it
into an issue. [SECURITY.md](SECURITY.md) explains what is stored where, the known limits (Chrome's local
debugging port, AI agents and local files) and how to report a vulnerability privately.

## Settings

| Variable | Meaning |
|---|---|
| `GCREATIVE_HOME` | Where logins, captures and locks live (default `~/.gcreative`) |
| `GCREATIVE_PROFILE` | Profile to use (default `default`) |
| `GCREATIVE_DOWNLOADS` | Where downloads go (default `~/.gcreative/downloads`) |
| `GCREATIVE_UPLOAD_DIRS` | Folders the MCP server may upload from, separated by `:` (default: the downloads folder and `~/.gcreative/uploads`) |
| `GCREATIVE_CHROME` | Path to Chrome |
| `GEMINI_API_KEY` | Your Gemini API key, only for `studio agent` and `studio app build` |
| `GCREATIVE_GEMINI_KEY_FILE` | A file that holds this key, alone or as a `GEMINI_API_KEY=` line; goes first |
| `GCREATIVE_HEADED=1` | Show the Chrome window for guarded steps instead of running it hidden |
| `GCREATIVE_LOCK_WAIT` | Seconds to wait for another gcreative command on the same Chrome profile (default 600) |
| `GCREATIVE_MCP_SERVICES` | MCP server: only these services, e.g. `flow,music` (default all) |
| `GCREATIVE_MCP_MODE=compact` | MCP server: five generic tools instead of 413 |

## Development

```bash
uv sync
uv run pytest            # unit tests, no network
uv run pytest -m live    # tests against the real services with your saved login (some spend credits)
uv run ruff check src tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md). Every terminal command must also be an MCP tool; a test checks it.

## Disclaimer

Not affiliated with, endorsed by or supported by Google. Google, Flow, Flow Music, AI Studio, Gemini, Veo,
Lyria, Nano Banana and Pomelli are trademarks of Google LLC. The tool uses the same web endpoints the Google
web apps use, which can change without notice. MIT licensed, see [LICENSE](LICENSE).
