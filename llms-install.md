# Installing gcreative for an AI agent

gcreative is a local MCP server (stdio) for Google Flow, Flow Music, Google AI Studio and Pomelli. It uses the
user's own Google login, saved once from a Chrome window. There is no API key.

## Requirements

- Linux or macOS (Windows is not supported yet)
- Python 3.12 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/)
- Google Chrome or Chromium

## Steps

1. Install the command line tool and the server:

   ```bash
   uv tool install git+https://github.com/munirad7s/google-creative-cli
   ```

2. Ask the user to sign in. This opens a Chrome window, and only the user can type their Google password:

   ```bash
   gcreative login
   ```

   For Flow Music, which has its own login, the user also runs `gcreative login --service music`.
   Never ask the user for their password, cookies or tokens, and never read or copy files under `~/.gcreative`.

3. Add the server to the MCP settings. Compact mode publishes five tools that search and run all 404 actions:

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

4. Check the login with the `auth_status` tool. It names the saved account and which of the four services work.

## Notes

- Creating videos, images, songs or campaigns spends the user's credits on that Google service. Tools that
  spend credits, publish something or cannot be undone say so in their description; confirm with the user first.
- `GCREATIVE_PROFILE=<name>` selects another saved login (`gcreative login --profile <name>`).
- Unofficial and not affiliated with Google.
