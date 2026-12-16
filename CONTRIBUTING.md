# Contributing

Bug reports and pull requests are welcome.

## Setup

```bash
git clone https://github.com/munirad7s/google-creative-cli
cd google-creative-cli
uv sync
uv run pytest                 # unit tests, no network
uv run ruff check src tests
```

`uv run pytest -m live` runs tests against the real services with your own saved login. Some of them spend
credits; read the test before running it.

## Rules

- Every terminal command is also an MCP tool. `tests/test_parity.py` fails when one is missing.
- New endpoints come with a unit test that uses `httpx.MockTransport`, never a real account.
- Never commit cookies, tokens, `auth.json`, HAR files or captures, and never paste them into issues.
  Redact IDs of your own projects, songs and businesses.
- No code that solves, fakes, replays or bypasses reCAPTCHA, BotGuard or similar checks (see SECURITY.md).
- Keep descriptions of tools short and say plainly when a tool spends credits, publishes something or
  cannot be undone.
