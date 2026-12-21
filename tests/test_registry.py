import json
import tomllib
from pathlib import Path

from typer.testing import CliRunner

from gcreative import __version__
from gcreative.cli.main import app

ROOT = Path(__file__).resolve().parent.parent


def test_server_json_matches_the_package():
    server = json.loads((ROOT / "server.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    package = server["packages"][0]
    assert server["version"] == package["version"] == __version__
    assert package["identifier"] == project["name"]
    assert len(server["description"]) <= 100
    assert project["scripts"][project["name"]] == "gcreative.cli.main:app"
    assert f"<!-- mcp-name: {server['name']} -->" in (ROOT / "README.md").read_text()


def test_mcp_command_exists():
    result = CliRunner().invoke(app, ["mcp", "--help"])
    assert result.exit_code == 0
    assert "MCP server" in result.output
