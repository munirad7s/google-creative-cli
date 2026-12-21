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


def test_install_manifests_match_the_package():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    bundle = json.loads((ROOT / "manifest.json").read_text())
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())
    gemini = json.loads((ROOT / "gemini-extension.json").read_text())
    versions = {bundle["version"], plugin["version"], marketplace["plugins"][0]["version"], gemini["version"]}
    assert versions == {__version__}
    commands = [
        bundle["server"]["mcp_config"]["args"],
        plugin["mcpServers"]["gcreative"]["args"],
        gemini["mcpServers"]["gcreative"]["args"],
    ]
    for args in commands:
        assert args[-1] in project["scripts"]
    assert (ROOT / bundle["icon"]).is_file()
    assert (ROOT / bundle["server"]["entry_point"]).is_file()


def test_bundle_leaves_out_private_folders():
    ignored = (ROOT / ".mcpbignore").read_text().split()
    for folder in (".git/", ".lanes/", ".venv/", "tests/"):
        assert folder in ignored
