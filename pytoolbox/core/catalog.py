"""Describe registered Click commands without parsing their arguments."""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Optional

import click

from pytoolbox import __version__


class MissingDependencyCommand(click.Command):
    """Keep a command discoverable when its module cannot be imported."""

    def __init__(self, name: str, description: str, exc: ImportError, extra: Optional[str] = None) -> None:
        super().__init__(name, short_help=description)
        self._exc = exc
        self._extra = extra

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        hint = (
            f"From the Toolbox checkout, run `python -m pip install '.[{self._extra}]'`."
            if self._extra
            else "See the Toolbox README for installation and optional dependencies."
        )
        raise click.ClickException(
            f"`toolbox {self.name}` needs a dependency that is not installed: {self._exc}. {hint}"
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


# Only document verified workflows here. Unknown effects are not safe effects.
_AUTOMATION = {
    ("docx2md",): {
        "input": "Local DOCX (one file with --stdout).",
        "output": "Markdown on stdout with --stdout; otherwise Markdown files and optional image assets.",
        "prerequisites": [],
        "side_effects": {"files": "None with --stdout; otherwise writes Markdown and image assets.", "network": "none"},
    },
    ("data", "count"): {
        "input": "JSON, JSON Lines, CSV, or XLSX. Use - and --from for stdin.",
        "output": "JSON with --json: count, and optional per-sheet counts.",
        "prerequisites": ["The excel extra (openpyxl) is required for XLSX."],
        "side_effects": {"files": "none", "network": "none"},
    },
    ("data", "tree"): {
        "input": "JSON, JSON Lines, CSV, or XLSX. Use - and --from for stdin.",
        "output": "JSON with --json: source and a tree of fields.",
        "prerequisites": ["The excel extra (openpyxl) is required for XLSX."],
        "side_effects": {"files": "none", "network": "none"},
    },
    ("jdate", "convert"): {
        "input": "A date or timestamp for the calendar selected by -j, -g, or -e, or a relative interval.",
        "output": "JSON with --json: Gregorian and Jalali fields, Unix timestamp and ISO date/time.",
        "prerequisites": [],
        "side_effects": {"files": "none", "network": "none"},
    },
}


def _context(command: click.Command, path: list[str], parent: Optional[click.Context]) -> click.Context:
    return command.context_class(command, info_name=path[-1], parent=parent, **command.context_settings)


def _entry(ctx: click.Context, path: list[str]) -> dict:
    command = ctx.command
    parent = ctx.parent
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
            if getattr(parameter, "hidden", False):
                continue
            info = _parameter_info(parameter)
            # Click 8.5 renamed the generated help option's storage name.
            # Keep the published name stable unless the command declares its own.
            if (
                parameter not in command.params
                and isinstance(parameter, click.Option)
                and set(parameter.opts) == set(command.get_help_option_names(ctx))
                and not any(p.name == "help" for p in command.params)
            ):
                info["name"] = "help"
            bucket = "options" if isinstance(parameter, click.Option) else "arguments"
            entry[bucket].append(info)
    return entry


def _walk(ctx: click.Context, path: list[str]) -> Iterator[dict]:
    yield _entry(ctx, path)
    if isinstance(ctx.command, click.Group):
        for name in sorted(ctx.command.list_commands(ctx)):
            child = ctx.command.get_command(ctx, name)
            if child is not None and not child.hidden:
                child_path = [*path, name]
                yield from _walk(_context(child, child_path, ctx), child_path)


def _target(ctx: click.Context, requested: tuple[str, ...]) -> dict:
    path = ["toolbox"]
    for token in requested:
        group = ctx.command
        if not isinstance(group, click.Group) or token not in group.list_commands(ctx):
            raise click.UsageError(f"No such command: {' '.join(requested)}. See `toolbox --help`.")
        child = group.get_command(ctx, token)
        if child is None or child.hidden:
            raise click.UsageError(f"No such command: {' '.join(requested)}. See `toolbox --help`.")
        path.append(token)
        ctx = _context(child, path, ctx)

    entry = _entry(ctx, path)
    metadata = _AUTOMATION.get(tuple(entry.get("alias_of", path)[1:]))
    if metadata is not None:
        entry["automation"] = metadata
    if isinstance(ctx.command, click.Group):
        entry["subcommands"] = [
            name
            for name in sorted(ctx.command.list_commands(ctx))
            if (child := ctx.command.get_command(ctx, name)) is not None and not child.hidden
        ]
    return entry


def command_catalog(root: click.Group, requested: tuple[str, ...] = ()) -> dict:
    """Return all registered commands or the metadata for one exact path."""
    path = ["toolbox"]
    ctx = _context(root, path, None)
    return {
        "schema_version": 1,
        "toolbox_version": __version__,
        "commands": [_target(ctx, requested)] if requested else list(_walk(ctx, path)),
    }
