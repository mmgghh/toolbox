"""The ``toolbox`` umbrella command.

Groups every pytoolbox CLI under one name so you only have to remember one:
``toolbox fm partition ...`` is exactly ``pyfm partition ...``. The individual
``py*`` commands remain installed and unchanged.

Submodules are imported lazily: ``pymd2pdf`` pulls in fpdf2 and Pillow, and
paying that import cost for ``toolbox net ping`` would be silly (and would
make the whole umbrella fail when an optional dependency is missing).
"""

from __future__ import annotations

import importlib
from contextlib import redirect_stdout
from typing import Optional

import click

from pytoolbox.core import clipboard, paths
from pytoolbox.core.catalog import MissingDependencyCommand, command_catalog
from pytoolbox.core.console import emit_json
from pytoolbox.core.options import CONTEXT_SETTINGS, AliasedGroup, json_option, version_option

#: name -> (module, attribute, one-line description)
SUBCOMMANDS: dict[str, tuple[str, str, str]] = {
    "fm": ("pytoolbox.pyfm", "file_management", "Files and directories (pyfm)"),
    "str": ("pytoolbox.pystr", "str_cli", "Text, clipboard and encoding (pystr)"),
    "jdate": ("pytoolbox.pyjdate", "jdate_cli", "Jalali/Gregorian dates (pyjdate)"),
    "time": ("pytoolbox.pytime", "time_cli", "Time tracking (pytime)"),
    "ssh": ("pytoolbox.pyssh", "ssh_management", "SSH tunnels and rsync (pyssh)"),
    "net": ("pytoolbox.pynet", "net_cli", "Network diagnostics (pynet)"),
    "pass": ("pytoolbox.pypass", "pass_cli", "Import/export for `pass` (pypass)"),
    "ps": ("pytoolbox.pyps", "ps_cli", "Process and memory management (pyps)"),
    "calc": ("pytoolbox.pycalc", "calc_cli", "Arithmetic from the shell (pycalc)"),
    "data": ("pytoolbox.pydata", "data_cli", "JSON/CSV/Excel to schema, summary and SQL (pydata)"),
    "md2pdf": ("pytoolbox.pymd2pdf", "pymd2pdf_cli", "Markdown to PDF (pymd2pdf)"),
    "img2pdf": ("pytoolbox.pyimg2pdf", "img2pdf_cli", "Combine images into one PDF (pyimg2pdf)"),
    "md2html": ("pytoolbox.pymd2html", "md2html_cli", "Markdown to HTML (pymd2html)"),
    "docx2md": ("pytoolbox.pydocx2md", "docx2md_cli", "Word to Markdown (pydocx2md)"),
    "docx2pdf": ("pytoolbox.pydocx2pdf", "docx2pdf_cli", "Word to PDF (pydocx2pdf)"),
    "pdf2md": ("pytoolbox.pypdf2md", "pdf2md_cli", "PDF to Markdown (pypdf2md)"),
    "html2md": ("pytoolbox.pyhtml2md", "html2md_cli", "HTML to Markdown (pyhtml2md)"),
}


#: Shells Click can generate completion scripts for.
SHELLS = ("bash", "zsh", "fish")


def console_scripts() -> list[str]:
    """Every console script this package installs.

    Derived from :data:`SUBCOMMANDS` rather than hard-coded, since each
    ``toolbox <name>`` is installed standalone as ``py<name>``.
    """
    return ["toolbox", *(f"py{name}" for name in sorted(SUBCOMMANDS))]


class LazyGroup(AliasedGroup):
    """Resolves each subcommand's module only when that subcommand is invoked."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted({*super().list_commands(ctx), *SUBCOMMANDS})

    def get_command(self, ctx: click.Context, cmd_name: str) -> Optional[click.Command]:
        entry = SUBCOMMANDS.get(cmd_name)
        if entry is not None:
            return self._load(cmd_name, entry)
        return super().get_command(ctx, cmd_name)

    @staticmethod
    def _load(name: str, entry: tuple[str, str, str]) -> click.Command:
        module_name, attribute, description = entry
        try:
            module = importlib.import_module(module_name)
        except ImportError as exc:
            extra = "pdf" if name == "md2pdf" and exc.name in (None, "fpdf", "PIL") else None
            return MissingDependencyCommand(name, description, exc, extra)
        command = getattr(module, attribute)
        command.short_help = description
        # Rename to the umbrella's alias so usage and error lines read
        # `toolbox fm ...` rather than `toolbox file-management ...`, which is
        # not a command anyone can type. AliasedGroup.resolve_command reports
        # command.name, so this is what makes those lines copy-pasteable.
        command.name = name
        return command

    def format_commands(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        # Built from the table above rather than by importing every module,
        # which is the whole point of the lazy group.
        rows = [(name, entry[2]) for name, entry in sorted(SUBCOMMANDS.items())]
        rows += [
            (name, self.commands[name].get_short_help_str(limit=60))
            for name in sorted(self.commands)
            if name not in SUBCOMMANDS
        ]
        with formatter.section("Commands"):
            formatter.write_dl(rows)


@click.group(cls=LazyGroup, context_settings=CONTEXT_SETTINGS)
@version_option
def toolbox() -> None:
    """Small command-line tools for everyday local work.

    \b
    Each subcommand is also installed as a standalone command:
      toolbox fm ...      ==  pyfm ...
      toolbox str ...     ==  pystr ...
      toolbox jdate ...   ==  pyjdate ...
      toolbox time ...    ==  pytime ...
      toolbox ssh ...     ==  pyssh ...
      toolbox net ...     ==  pynet ...
      toolbox pass ...    ==  pypass ...
      toolbox ps ...      ==  pyps ...
      toolbox calc ...    ==  pycalc ...
      toolbox md2pdf ...  ==  pymd2pdf ...
      toolbox img2pdf ... ==  pyimg2pdf ...
      toolbox md2html ... ==  pymd2html ...
      toolbox docx2md ... ==  pydocx2md ...
      toolbox docx2pdf ... == pydocx2pdf ...
      toolbox pdf2md ...  ==  pypdf2md ...
      toolbox html2md ... ==  pyhtml2md ...

    \b
    Examples:
      toolbox jdate now
      toolbox fm duplicates ~/downloads
      toolbox net ip
      toolbox doctor
      toolbox menu
      toolbox tui
    """


@toolbox.command()
@click.argument("command", nargs=-1)
@click.option("--compact", is_flag=True, help="Write single-line JSON.")
def schema(command: tuple[str, ...], compact: bool) -> None:
    """Print a versioned JSON catalog or look up a single command.

    Use the exact command words, excluding `toolbox`, to avoid dumping the
    full catalog. For example: `toolbox schema data count --compact`.
    """
    with redirect_stdout(click.get_text_stream("stderr")):
        catalog = command_catalog(toolbox, command)
    emit_json(catalog, strict=True, compact=compact)


@toolbox.command()
@json_option
def doctor(as_json: bool) -> None:
    """Check which optional dependencies and system tools are available.

    \b
    Reports what works on this machine and what to install for the rest --
    useful on a fresh Termux setup where most system tools are absent.
    """
    if as_json:
        with redirect_stdout(click.get_text_stream("stderr")):
            report = _doctor_report()
        emit_json(report, strict=True)
    else:
        _print_doctor_report(_doctor_report())


def _directory_paths() -> dict[str, str]:
    return {
        "config": str(paths.config_dir()),
        "data": str(paths.data_dir()),
        "cache": str(paths.cache_dir()),
        "runtime": str(paths.runtime_dir()),
    }


def _doctor_report() -> dict:
    import shutil
    import sys

    from pytoolbox import __version__
    from pytoolbox.core.activewindow import backend_hint, detect_backend, get_idle_seconds

    python_packages = {}
    for module, purpose, extra in (
        ("click", "all commands", ""),
        ("requests", "pynet, pyfm extract-links, pymd2pdf", ""),
        ("fpdf", "pymd2pdf, pyimg2pdf", "pdf"),
        ("PIL", "pymd2pdf images, pyimg2pdf", "pdf"),
        ("pypdf", "pypdf2md", "pdf2md"),
        ("openpyxl", "XLSX input and output", "excel"),
        ("arabic_reshaper", "Persian shaping in pymd2pdf", "rtl"),
        ("bidi", "Persian shaping in pymd2pdf", "rtl"),
        ("socks", "SOCKS proxy checks in pyssh", "socks"),
        ("textual", "toolbox tui", "tui"),
        ("keyring", "SSH passwords in the OS keyring", "secrets"),
    ):
        try:
            importlib.import_module(module)
        except ImportError:
            available = False
        else:
            available = True
        python_packages[module] = {
            "available": available,
            "purpose": purpose,
            "install_hint": f"From the Toolbox checkout: python -m pip install '.[{extra}]'" if extra and not available else None,
        }

    system_tools = {}
    for tool, purpose in (
        ("ssh", "pyssh tunnel / double-tunnel"),
        ("sshpass", "pyssh password authentication"),
        ("rsync", "pyssh sync"),
        ("ping", "pynet ping (falls back to TCP probes)"),
        ("soffice", "pydocx2pdf (falls back to the Markdown pipeline)"),
        ("mmdc", "offline Mermaid rendering in pymd2pdf"),
        ("fc-cache", "font cache refresh for pymd2pdf"),
        ("xdotool", "pytime auto watch (X11 active-window polling)"),
        ("xprop", "pytime auto watch (X11 fallback if xdotool is absent)"),
        ("xprintidle", "pytime auto watch (X11 idle/AFK detection)"),
        ("swaymsg", "pytime auto watch (Sway active-window polling)"),
        ("hyprctl", "pytime auto watch (Hyprland active-window polling)"),
        ("kdotool", "pytime auto watch (KDE Wayland active-window polling)"),
        ("gdbus", "pytime auto watch (GNOME Wayland, with the Focused Window D-Bus extension)"),
    ):
        found = shutil.which(tool)
        system_tools[tool] = {"available": found is not None, "path": found, "purpose": purpose}

    window_backend = detect_backend()
    clipboard_backend = clipboard.backend_name()
    return {
        "version": __version__,
        "platform": sys.platform,
        "python_version": sys.version.split()[0],
        "termux": paths.is_termux(),
        "python_packages": python_packages,
        "system_tools": system_tools,
        "window_tracking": {
            "available": window_backend is not None,
            "backend": window_backend,
            "hint": backend_hint() if window_backend is None else None,
            "idle_detection": get_idle_seconds() is not None,
        },
        "clipboard": {
            "available": clipboard_backend != "none",
            "backend": None if clipboard_backend == "none" else clipboard_backend,
        },
        "shell_completion": "toolbox completion",
        "paths": _directory_paths(),
    }


def _availability_label(available: bool) -> str:
    return click.style("ok", fg="green") if available else click.style("missing", fg="yellow")


def _print_doctor_report(report: dict) -> None:
    click.echo(f"pytoolbox {report['version']} on {report['platform']}, Python {report['python_version']}")
    click.echo(f"Termux: {'yes' if report['termux'] else 'no'}")
    click.echo("")

    click.echo("Python packages")
    for module, package in report["python_packages"].items():
        status = _availability_label(package["available"])
        if package["install_hint"]:
            status += f"  ({package['install_hint']})"
        click.echo(f"  {module:<18} {status:<30} {package['purpose']}")

    click.echo("")
    click.echo("System tools")
    for tool, info in report["system_tools"].items():
        status = _availability_label(info["available"])
        click.echo(f"  {tool:<18} {status:<30} {info['purpose']}")

    click.echo("")
    click.echo("Window tracking (pytime auto)")
    window = report["window_tracking"]
    status = _availability_label(window["available"])
    if window["available"]:
        click.echo(f"  {status} using {window['backend']}")
    else:
        click.echo(f"  {status} -- {window['hint']}")
    idle_status = (
        click.style("ok", fg="green") if window["idle_detection"] else click.style("unavailable", fg="yellow")
    )
    click.echo(f"  idle/AFK detection: {idle_status} (X11 xprintidle, or GNOME)")

    click.echo("")
    click.echo("Clipboard")
    clipboard_info = report["clipboard"]
    status = _availability_label(clipboard_info["available"])
    if clipboard_info["available"]:
        click.echo(f"  {status} using {clipboard_info['backend']}")
    else:
        click.echo(f"  {status} -- pystr clipboard commands are unavailable")

    click.echo("")
    click.echo("Shell completion")
    click.echo(f"  run `{report['shell_completion']}` and follow the instructions it prints")

    click.echo("")
    click.echo("Paths")
    for name, directory in report["paths"].items():
        click.echo(f"  {name:<9}{directory}")


@toolbox.command()
def menu() -> None:
    """Browse every command interactively and build its arguments step by step.

    \b
    Picks a tool, then a subcommand, then prompts for its arguments and
    options one at a time -- useful when you don't remember the exact flags.
    Prints the equivalent command line before running it.
    """
    from pytoolbox.core.menu import run_menu

    run_menu(toolbox)


@toolbox.command()
def tui() -> None:
    """Browse commands and build their arguments in a full-screen interface.

    \b
    Same job as `toolbox menu`, but full-screen: search and browse every
    command, fill in its arguments with real widgets, and see a live
    preview of the command line before running it.
    """
    try:
        importlib.import_module("textual")
    except ImportError as exc:
        raise click.ClickException(
            f"`toolbox tui` needs a dependency that is not installed: {exc}. "
            "From the Toolbox checkout, run `python -m pip install '.[tui]'`."
        ) from exc

    from pytoolbox.tui import run_tui

    run_tui(toolbox)


@toolbox.command()
@click.argument("shell", type=click.Choice(SHELLS), required=False)
def completion(shell: Optional[str]) -> None:
    """Print shell-completion setup for every pytoolbox command.

    \b
    Covers `toolbox` and every standalone `py*` command at once.
    SHELL defaults to the one named by $SHELL.

    \b
    Examples:
      toolbox completion                      # print, to see what it does
      eval "$(toolbox completion bash)"       # enable for this session
      toolbox completion bash >> ~/.bashrc    # enable permanently
    """
    import os

    from click.shell_completion import get_completion_class

    if shell is None:
        detected = os.path.basename(os.environ.get("SHELL", ""))
        if detected not in SHELLS:
            raise click.ClickException(
                f"Could not tell which shell you use from $SHELL={os.environ.get('SHELL', '')!r}. "
                f"Pass one explicitly: {', '.join(SHELLS)}."
            )
        shell = detected

    completion_class = get_completion_class(shell)
    if completion_class is None:  # pragma: no cover - guarded by click.Choice
        raise click.ClickException(f"Click cannot generate completion for {shell!r}.")

    click.echo(f"# pytoolbox completion for {shell}. To enable it:")
    if shell == "fish":
        click.echo("#   toolbox completion fish > ~/.config/fish/completions/pytoolbox.fish")
    else:
        click.echo(f'#   eval "$(toolbox completion {shell})"      # this session')
        click.echo(f"#   toolbox completion {shell} >> ~/.{shell}rc   # every session")
    click.echo("")

    for prog_name in console_scripts():
        # `source()` only formats the program name and env var into a template;
        # it never inspects the command object. Passing the umbrella group for
        # every script therefore avoids importing every module just to
        # print a few lines of shell.
        source = completion_class(toolbox, {}, prog_name, f"_{prog_name.upper()}_COMPLETE").source()
        click.echo(source.strip())
        click.echo("")


@toolbox.command("where")
@json_option
def where_command(as_json: bool) -> None:
    """Print the directories pytoolbox reads and writes."""
    directories = {**_directory_paths(), "temp": str(paths.temp_dir())}
    if as_json:
        emit_json(directories, strict=True)
        return
    for name, directory in directories.items():
        label = f"{name}:"
        click.echo(f"{label:<9}{directory}")


if __name__ == "__main__":  # pragma: no cover
    toolbox()
