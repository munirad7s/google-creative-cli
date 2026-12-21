import importlib
from pathlib import Path

import typer

from gcreative import paths
from gcreative.auth import login as auth_login
from gcreative.auth import store
from gcreative.output import run
from gcreative.services import SERVICES

app = typer.Typer(
    help="Google Flow, Flow Music, AI Studio apps and Pomelli from the command line. Sign in once with `gcreative login`.",
    no_args_is_help=True,
)


def _show_version(value: bool) -> None:
    if value:
        from gcreative import __version__

        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", callback=_show_version, is_eager=True, help="Show the version."),
):
    """Google Flow, Flow Music, AI Studio apps and Pomelli from the command line."""


@app.command()
def login(
    profile: str = typer.Option(None, help="Profile name (default: GCREATIVE_PROFILE or 'default')."),
    chrome_profile_dir: Path = typer.Option(None, help="Use this Chrome profile folder for the login."),
    from_chrome: Path = typer.Option(
        None, help="Take the login from an already signed-in Chrome profile folder, without a window."
    ),
    service: list[str] = typer.Option([], help="Also sign in to a service with its own login (music)."),
):
    """Sign in once in a Chrome window. Later calls need no browser."""
    name = profile or paths.active_profile()
    if from_chrome:
        run(lambda: _summary(auth_login.import_from_chrome_profile(name, from_chrome)))
    else:
        run(lambda: _summary(auth_login.interactive_login(name, chrome_profile_dir, service)))


@app.command()
def status(profile: str = typer.Option(None)):
    """Show which account is saved and which services it can use."""
    run(auth_login.status, profile)


@app.command()
def refresh(
    profile: str = typer.Option(None),
    browser: bool = typer.Option(False, help="Use a hidden Chrome pass instead of the HTTP rotation."),
):
    """Renew the saved cookies now (useful from cron on always-on machines)."""
    from gcreative.session import GoogleSession

    def go():
        with GoogleSession(profile) as session:
            session.refresh(force_browser=browser)
        return auth_login.status(profile)

    run(go)


@app.command()
def profiles():
    """List saved profiles."""
    run(lambda: [{"name": n, "email": store.load(n).email} for n in store.list_profiles()])


@app.command()
def mcp():
    """Start the MCP server on stdio for MCP clients (the same server as gcreative-mcp)."""
    from gcreative.mcp import server

    server.main()


@app.command(hidden=True)
def capture(
    url: str,
    seconds: float = typer.Option(25),
    match: list[str] = typer.Option([], help="Only record URLs containing this text."),
    name: str = typer.Option("capture"),
    bodies: bool = typer.Option(False, help="Also record request and response bodies, with tokens masked."),
):
    """Development aid: record a web app's own requests to ~/.gcreative/captures/. Never share the file."""
    from gcreative.browser.capture import capture_url

    run(lambda: {"file": str(capture_url(url, seconds, tuple(match), name, bodies))})


def _summary(p: store.Profile) -> dict:
    return auth_login.status(p.name)


for _key, _info in SERVICES.items():
    try:
        _sub = importlib.import_module(f"gcreative.services.{_key}.cli").app
    except ModuleNotFoundError:
        continue
    app.add_typer(_sub, name=_key, help=_info.title)
