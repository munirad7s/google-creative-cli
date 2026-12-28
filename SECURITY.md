# Security

gcreative holds the keys to your Google account. Read this before you install it on a shared machine.

## What it stores and where

| What | Where | Protection |
|---|---|---|
| Google cookies and the Flow Music session | `~/.gcreative/profiles/<profile>/auth.json` | file mode 600, folder 700 |
| Chrome profile used for sign-in | `~/.gcreative/chrome-profiles/<profile>` | Chrome's own storage |
| Notes on agent runs (IDs and file hashes, no content) | `~/.gcreative/studio-agents` | folder 700 |
| Downloads | `~/.gcreative/downloads` (or `GCREATIVE_DOWNLOADS`) | folder 700 when the tool creates it |
| Playback socket (mpv) | `~/.gcreative/mpv.sock` | inside the 700 folder |

Anyone who can read `auth.json` can act as your Google account in these services until the cookies expire
or you sign out of Google. Never paste it, its contents, or any `Cookie` or `Authorization` header into an
issue, a chat or a log. Signing out of Google in that Chrome profile, or `gcreative login` again, replaces
the cookies.

Cookies keep their secure flag and expiry, every request goes over HTTPS (also after redirects), and the
Flow Music token is only sent to Flow Music's own API host. The tool has no telemetry.

A Gemini API key (only needed for `studio agent` and `studio app build`) is read from the environment or from
the file you name, never stored and never shown, also not in error messages. It is sent to Google's API hosts
only, not to the storage address a download is redirected to.

## Known limits

- **Chrome's debugging port.** Sign-in, login renewal and the few guarded steps start Chrome with a
  debugging port that Chrome picks itself on 127.0.0.1, only for as long as that step runs. While it is
  open, another program running on the same machine can connect to it and read that Chrome profile's
  cookies. On a machine you share with people you do not trust, do not use the tool.
- **AI agents and local files.** An instruction hidden in a web page or document could ask an AI agent to
  upload a private file or overwrite one. Through the MCP server, uploads are only taken from
  `GCREATIVE_UPLOAD_DIRS` (default: the downloads folder and `~/.gcreative/uploads`), only as media or
  document types, never through symbolic links and never larger than 1 GiB; downloads only land inside the
  downloads folder and never overwrite a file; IDs that go into URLs must be plain single path segments.
  The command line trusts the paths you type. Still keep approval prompts on for upload, publish and
  delete tools.
- **Unofficial endpoints.** The tool uses the same internal web endpoints as Google's web apps. Google can
  change them or limit accounts that use them heavily. Use it with your own account and at your own risk.

## Bot checks

Some Google steps are protected by reCAPTCHA or a similar attestation. gcreative never solves, fakes,
replays or bypasses those checks. It runs those steps in a real Chrome page on your profile instead, as you
would by hand. If Google does not accept that page, the tool opens an ordinary Chrome window with everything
filled in and leaves the click to you; it does not click there itself. Work that has to run without a person
goes through Google's official Gemini API instead. Pull requests that work around such checks will not be
accepted.

## Reporting a vulnerability

Please report security problems privately through GitHub's
[private vulnerability reporting](https://github.com/munirad7s/google-creative-cli/security/advisories/new)
instead of a public issue. You will get an answer within a week.
