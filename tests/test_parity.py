import asyncio

import typer.main

from gcreative.cli.main import app

SERVICES = ("flow", "music", "studio", "pomelli")
COVERED_ELSEWHERE = {
    "music_player_pause",
    "music_player_resume",
    "music_player_next",
    "music_player_prev",
    "music_player_stop",
    "music_player_now",
}


def _cli_names():
    names = set()

    def walk(cmd, path):
        sub = getattr(cmd, "commands", None)
        if sub:
            for name, child in sub.items():
                walk(child, [*path, name])
        elif path[0] in SERVICES:
            names.add("_".join(path).replace("-", "_"))

    walk(typer.main.get_command(app), [])
    return names


def test_every_cli_command_is_an_mcp_tool(monkeypatch):
    monkeypatch.setenv("GCREATIVE_MCP_MODE", "full")
    monkeypatch.delenv("GCREATIVE_MCP_SERVICES", raising=False)
    from gcreative.mcp import server

    tools = {t.name for t in asyncio.run(server.mcp.list_tools())}
    missing = sorted(_cli_names() - tools - COVERED_ELSEWHERE)
    assert missing == []
    assert "music_player" in tools
