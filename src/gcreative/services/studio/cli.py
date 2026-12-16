import typer

from gcreative.output import run

from .tools import actions

app = typer.Typer(no_args_is_help=True)
groups = {}


def _command(action):
    from functools import wraps

    @wraps(action)
    def command(*args, **kwargs):
        run(action, *args, **kwargs)

    return command


for name, action in actions():
    noun, verb = name.split("_", 1)
    if noun not in groups:
        groups[noun] = typer.Typer(no_args_is_help=True)
        app.add_typer(groups[noun], name=noun)
    groups[noun].command(verb)(_command(action))
