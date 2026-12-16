import typer

from .actions import actions

app = typer.Typer(no_args_is_help=True)
groups = {}
for name, action in actions(cli=True):
    noun, verb = name.split("_", 1)
    if noun not in groups:
        groups[noun] = typer.Typer(no_args_is_help=True)
        app.add_typer(groups[noun], name=noun)
    groups[noun].command(verb)(action)
