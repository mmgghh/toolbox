"""Describe registered Click commands without parsing their arguments."""

from __future__ import annotations

import math
from collections.abc import Iterator

import click

from pytoolbox import __version__


class MissingDependencyCommand(click.Command):
    """Keep a command discoverable when its module cannot be imported."""

    def __init__(self, name: str, description: str, exc: ImportError) -> None:
        super().__init__(name, short_help=description)
        self._exc = exc

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        raise click.ClickException(
            f"`toolbox {self.name}` needs a dependency that is not installed: {self._exc}. "
            f"Try `pip install 'pytoolbox[all]'`."
        )


def _is_json_literal(value: object) -> bool:
    if value is None or type(value) in (str, bool, int):
        return True
    if type(value) is float:
        return math.isfinite(value)
    if type(value) in (list, tuple):
        return all(_is_json_literal(item) for item in value)
    return False


def _parameter_info(parameter: click.Parameter) -> dict:
    info = parameter.to_info_dict()
    entry = {key: info[key] for key in ("name", "type", "required", "nargs")}
    entry["repeatable"] = info["multiple"] or info["nargs"] == -1 or info.get("count", False)
    if isinstance(parameter, click.Option):
        entry.update(
            opts=sorted(info["opts"]),
            secondary_opts=sorted(info["secondary_opts"]),
            description=info["help"] or "",
            is_flag=info["is_flag"],
            count=info["count"],
        )
    if parameter.metavar:
        entry["metavar"] = parameter.metavar
    default = info["default"]
    if default is not None and not getattr(parameter, "hide_input", False) and _is_json_literal(default):
        entry["default"] = default
    return entry


def _walk(command: click.Command, path: list[str], parent: click.Context | None = None) -> Iterator[dict]:
    ctx = command.context_class(command, info_name=path[-1], parent=parent, **command.context_settings)
    available = not isinstance(command, MissingDependencyCommand)
    entry = {
        "path": path,
        "description": command.get_short_help_str(limit=max(45, len(command.help or ""))),
        "available": available,
        "arguments": [],
        "options": [],
    }
    if (
        parent is not None
        and isinstance(parent.command, click.Group)
        and command.name != path[-1]
        and parent.command.commands.get(command.name) is command
    ):
        entry["alias_of"] = [*path[:-1], command.name]
    if available:
        for parameter in command.get_params(ctx):
            if not getattr(parameter, "hidden", False):
                bucket = "options" if isinstance(parameter, click.Option) else "arguments"
                entry[bucket].append(_parameter_info(parameter))
    yield entry

    if isinstance(command, click.Group):
        for name in sorted(command.list_commands(ctx)):
            child = command.get_command(ctx, name)
            if child is not None and not child.hidden:
                yield from _walk(child, [*path, name], ctx)


def command_catalog(root: click.Group) -> dict:
    """Return a versioned catalog ordered by registered command path."""
    return {
        "schema_version": 1,
        "toolbox_version": __version__,
        "commands": list(_walk(root, ["toolbox"])),
    }
