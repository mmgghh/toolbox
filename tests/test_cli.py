"""Tests for the ``toolbox`` umbrella command and cross-cutting CLI behaviour."""

from __future__ import annotations

import importlib
import json
import shutil
import sys

import click
import pytest
from click.shell_completion import ShellComplete
from click.testing import CliRunner

from pytoolbox import __version__
from pytoolbox.cli import SHELLS, SUBCOMMANDS, console_scripts, toolbox

#: Every console script declared in pyproject.toml.
ENTRY_POINTS = [
    ("pytoolbox.pyfm", "file_management"),
    ("pytoolbox.pystr", "str_cli"),
    ("pytoolbox.pyjdate", "jdate_cli"),
    ("pytoolbox.pytime", "time_cli"),
    ("pytoolbox.pyssh", "ssh_management"),
    ("pytoolbox.pynet", "net_cli"),
    ("pytoolbox.pycalc", "calc_cli"),
    ("pytoolbox.pymd2pdf", "pymd2pdf_cli"),
    ("pytoolbox.pyimg2pdf", "img2pdf_cli"),
    ("pytoolbox.pymd2html", "md2html_cli"),
    ("pytoolbox.pydocx2pdf", "docx2pdf_cli"),
    ("pytoolbox.cli", "toolbox"),
]


@pytest.mark.parametrize(("module_name", "attribute"), ENTRY_POINTS)
def test_every_entry_point_resolves(module_name, attribute):
    module = importlib.import_module(module_name)
    assert hasattr(module, attribute), f"{module_name}:{attribute} is missing"


@pytest.mark.parametrize(("module_name", "attribute"), ENTRY_POINTS)
def test_every_cli_has_help_and_version(module_name, attribute):
    command = getattr(importlib.import_module(module_name), attribute)
    runner = CliRunner()

    help_result = runner.invoke(command, ["--help"])
    assert help_result.exit_code == 0
    assert "Usage:" in help_result.output

    short_help = runner.invoke(command, ["-h"])
    assert short_help.exit_code == 0

    version_result = runner.invoke(command, ["--version"])
    assert version_result.exit_code == 0
    assert __version__ in version_result.output


def test_umbrella_lists_every_subcommand(runner):
    result = runner.invoke(toolbox, ["--help"])
    assert result.exit_code == 0
    for name in SUBCOMMANDS:
        assert name in result.output


@pytest.mark.parametrize("name", sorted(SUBCOMMANDS))
def test_umbrella_forwards_to_each_subcommand(runner, name):
    result = runner.invoke(toolbox, [name, "--help"])
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


@pytest.mark.parametrize("name", sorted(SUBCOMMANDS))
def test_umbrella_usage_line_names_the_command_you_typed(runner, name):
    """`toolbox fm --help` must not say `Usage: toolbox file-management`.

    The usage line is the thing users copy; it has to be a command that runs.
    """
    result = runner.invoke(toolbox, [name, "--help"])
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith(f"Usage: toolbox {name} ")


def test_umbrella_runs_a_real_subcommand(runner):
    result = runner.invoke(toolbox, ["jdate", "convert", "-g", "2026-01-04"])
    assert result.exit_code == 0, result.output
    assert "1404-10-14" in result.output


def test_umbrella_prefix_matching(runner):
    result = runner.invoke(toolbox, ["jd", "convert", "-g", "2026-01-04"])
    assert result.exit_code == 0, result.output


def test_schema_describes_registered_commands_and_parameters(runner):
    result = runner.invoke(toolbox, ["schema"])
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    catalog = json.loads(result.stdout)
    assert catalog["schema_version"] == 1
    assert catalog["toolbox_version"] == __version__
    entries = catalog["commands"]
    paths = [tuple(entry["path"]) for entry in entries]
    assert paths == sorted(set(paths))
    commands = {tuple(entry["path"]): entry for entry in entries}
    assert commands["toolbox", "jdate", "now"]["alias_of"] == ["toolbox", "jdate", "current"]
    assert commands["toolbox", "schema"]["available"] is True
    tree = commands["toolbox", "data", "tree"]
    assert "structure of the data" in tree["description"]
    path = tree["arguments"][0]
    assert path["name"] == "path"
    assert path["required"] is True
    assert path["type"]["name"] == "path"
    options = {param["name"]: param for param in tree["options"]}
    assert options["kind"]["opts"] == ["--from"]
    assert "json" in options["kind"]["type"]["choices"]
    assert options["encoding"]["default"] == "utf-8"
    assert options["as_json"]["is_flag"] is True
    assert set(options["help"]["opts"]) == {"-h", "--help"}
    calc = commands["toolbox", "calc"]
    assert calc["arguments"][0]["nargs"] == -1
    assert calc["arguments"][0]["repeatable"] is True
    duplicates = commands["toolbox", "fm", "duplicates"]
    assert next(param for param in duplicates["options"] if "--extension" in param["opts"])["repeatable"]
    assert runner.invoke(toolbox, ["schema"]).stdout == result.stdout


def test_schema_reads_metadata_without_running_callbacks_or_exposing_hidden_inputs(runner, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Catalog discovery ran a command, callback, or default")

    @click.group()
    @click.option("--callback", callback=fail)
    @click.option("--factory", default=fail)
    @click.option("--from-env", envvar="TOOLBOX_TEST_SECRET")
    @click.option("--hidden", default="hidden option value", hidden=True)
    def visible(**kwargs):
        fail()

    @visible.command(hidden=True)
    def private():
        fail()

    monkeypatch.setitem(toolbox.commands, "visible", visible)
    monkeypatch.setenv("TOOLBOX_TEST_SECRET", "env secret value")
    result = runner.invoke(toolbox, ["schema"])
    assert result.exit_code == 0, result.output
    assert "env secret value" not in result.stdout
    assert "hidden option value" not in result.stdout
    commands = {tuple(entry["path"]): entry for entry in json.loads(result.stdout)["commands"]}
    assert ("toolbox", "visible", "private") not in commands
    options = {param["name"]: param for param in commands["toolbox", "visible"]["options"]}
    assert "default" not in options["factory"]
    assert "default" not in options["from_env"]
    assert "hidden" not in options


def test_schema_keeps_unavailable_commands_and_routes_import_output_to_stderr(runner, monkeypatch):
    real_import = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == "pytoolbox.pymd2pdf":
            print("optional import notice")
            raise ImportError("No module named 'fpdf'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", fake_import)
    result = runner.invoke(toolbox, ["schema"])
    assert result.exit_code == 0, result.output
    commands = {tuple(entry["path"]): entry for entry in json.loads(result.stdout)["commands"]}
    missing = commands["toolbox", "md2pdf"]
    assert missing["available"] is False
    assert missing["description"] == "Markdown to PDF (pymd2pdf)"
    assert missing["arguments"] == missing["options"] == []
    assert commands["toolbox", "data", "tree"]["available"] is True
    assert "optional import notice" in result.stderr


def test_schema_omits_masked_option_defaults(runner, monkeypatch):
    @click.command()
    @click.option("--token", hide_input=True, default="masked token value")
    def example(token):
        pass

    monkeypatch.setitem(toolbox.commands, "example", example)
    result = runner.invoke(toolbox, ["schema"])
    assert result.exit_code == 0, result.output
    commands = {tuple(entry["path"]): entry for entry in json.loads(result.stdout)["commands"]}
    option = next(option for option in commands["toolbox", "example"]["options"] if option["name"] == "token")
    assert option["opts"] == ["--token"]
    assert "default" not in option
    assert "masked token value" not in result.stdout


def test_schema_help_keeps_optional_modules_lazy(runner, monkeypatch):
    real_import = importlib.import_module
    optional_modules = {module for module, _, _ in SUBCOMMANDS.values()}

    def fake_import(name, *args, **kwargs):
        if name in optional_modules:
            pytest.fail(f"Help loaded optional command module {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", fake_import)
    for args in (["--help"], ["schema", "--help"]):
        result = runner.invoke(toolbox, args)
        assert result.exit_code == 0, result.output
        assert "schema" in result.stdout


def test_doctor_reports_environment(runner):
    result = runner.invoke(toolbox, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "pytoolbox" in result.output
    assert "System tools" in result.output
    assert "Clipboard" in result.output


def test_doctor_json_reports_available_and_missing_capabilities(runner, tmp_path, monkeypatch):
    real_import = importlib.import_module

    def import_without_fpdf(name, *args, **kwargs):
        if name == "fpdf":
            raise ImportError("No module named 'fpdf'")
        return real_import(name, *args, **kwargs)

    ssh_path = str(tmp_path / "bin" / "ssh")
    monkeypatch.setattr(importlib, "import_module", import_without_fpdf)
    monkeypatch.setattr(shutil, "which", lambda name: ssh_path if name == "ssh" else None)
    monkeypatch.setattr("pytoolbox.cli.clipboard.backend_name", lambda: "none")
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr")
    monkeypatch.setenv("PYTOOLBOX_HOME", str(tmp_path))

    result = runner.invoke(toolbox, ["doctor", "--json"], color=True)

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["version"] == __version__
    assert report["platform"] == sys.platform
    assert report["python_version"] == sys.version.split()[0]
    assert report["termux"] is True
    assert report["python_packages"]["click"]["available"] is True
    assert report["python_packages"]["fpdf"]["available"] is False
    assert report["python_packages"]["fpdf"]["install_hint"] == "From the Toolbox checkout: python -m pip install '.[pdf]'"
    assert report["system_tools"]["ssh"]["available"] is True
    assert report["system_tools"]["ssh"]["path"] == ssh_path
    assert report["system_tools"]["rsync"]["available"] is False
    assert report["system_tools"]["rsync"]["path"] is None
    assert report["window_tracking"]["available"] is False
    assert report["window_tracking"]["idle_detection"] is False
    assert report["clipboard"] == {"available": False, "backend": None}
    assert report["paths"]["config"] == str(tmp_path / "config")
    assert report["paths"]["runtime"] == str(tmp_path / "run")


def test_doctor_json_sends_import_output_to_stderr(runner, monkeypatch):
    real_import = importlib.import_module

    def noisy_import(name, *args, **kwargs):
        if name == "fpdf":
            print("optional package notice")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", noisy_import)

    result = runner.invoke(toolbox, ["doctor", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["version"] == __version__
    assert "optional package notice" in result.stderr


def test_where_lists_directories(runner, tmp_path, monkeypatch):
    monkeypatch.setenv("PYTOOLBOX_HOME", str(tmp_path / "home"))
    result = runner.invoke(toolbox, ["where"])
    assert result.exit_code == 0
    assert str(tmp_path / "home") in result.output


def test_where_json_reports_overridden_paths(runner, tmp_path, monkeypatch):
    root = tmp_path / "custom home"
    monkeypatch.setenv("PYTOOLBOX_HOME", str(root))
    monkeypatch.setattr("pytoolbox.core.paths.temp_dir", lambda: tmp_path / "temp")

    result = runner.invoke(toolbox, ["where", "--json"])

    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "config": str(root / "config"),
        "data": str(root / "data"),
        "cache": str(root / "cache"),
        "runtime": str(root / "run"),
        "temp": str(tmp_path / "temp"),
    }


def test_unknown_subcommand_is_reported(runner):
    result = runner.invoke(toolbox, ["nonsense"])
    assert result.exit_code != 0


# --- shell completion ------------------------------------------------------


def test_console_scripts_match_the_installed_entry_points():
    from importlib.metadata import distribution

    installed = {
        entry.name
        for entry in distribution("pytoolbox").entry_points
        if entry.group == "console_scripts"
    }
    assert set(console_scripts()) == installed


@pytest.mark.parametrize("shell", SHELLS)
def test_completion_emits_a_script_for_every_console_script(runner, shell):
    result = runner.invoke(toolbox, ["completion", shell])
    assert result.exit_code == 0, result.output
    for prog_name in console_scripts():
        assert f"_{prog_name.upper()}_COMPLETE" in result.stdout


def test_completion_detects_the_shell_from_the_environment(runner, monkeypatch):
    monkeypatch.setenv("SHELL", "/usr/bin/zsh")
    result = runner.invoke(toolbox, ["completion"])
    assert result.exit_code == 0, result.output
    assert "completion for zsh" in result.stdout


def test_completion_asks_for_a_shell_when_it_cannot_tell(runner, monkeypatch):
    monkeypatch.setenv("SHELL", "/usr/bin/nushell")
    result = runner.invoke(toolbox, ["completion"])
    assert result.exit_code != 0
    assert "Pass one explicitly" in result.stderr


def test_completion_rejects_an_unsupported_shell(runner):
    result = runner.invoke(toolbox, ["completion", "csh"])
    assert result.exit_code != 0


def _complete(args, incomplete=""):
    """Return the completion candidates Click offers for ``toolbox <args>``."""
    completer = ShellComplete(toolbox, {}, "toolbox", "_TOOLBOX_COMPLETE")
    return [item.value for item in completer.get_completions(args, incomplete)]


def test_completion_lists_subcommands_and_their_subcommands():
    top_level = _complete([])
    for name in SUBCOMMANDS:
        assert name in top_level
    assert "completion" in top_level
    assert "ping" in _complete(["net"])


def test_completion_survives_a_missing_optional_dependency(monkeypatch):
    """A broken module must not take completion down for the whole umbrella."""
    real_import = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == "pytoolbox.pymd2pdf":
            raise ImportError("No module named 'fpdf'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", fake_import)

    top_level = _complete([])
    for name in SUBCOMMANDS:
        assert name in top_level, "completion dropped commands because one import failed"


def test_missing_optional_dependency_fails_only_when_invoked(runner, monkeypatch):
    real_import = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == "pytoolbox.pymd2pdf":
            raise ImportError("No module named 'fpdf'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", fake_import)

    listed = runner.invoke(toolbox, ["--help"])
    assert listed.exit_code == 0, listed.output
    assert "md2pdf" in listed.stdout

    result = runner.invoke(toolbox, ["md2pdf", "notes.md"])
    assert result.exit_code != 0
    assert "python -m pip install '.[pdf]'" in result.stderr


def test_pdf2md_is_registered():
    from pytoolbox.cli import SUBCOMMANDS, console_scripts

    assert "pdf2md" in SUBCOMMANDS
    assert "pypdf2md" in console_scripts()


def test_tui_is_listed_and_documented(runner):
    result = runner.invoke(toolbox, ["--help"])
    assert result.exit_code == 0, result.output
    assert "tui" in result.stdout

    result = runner.invoke(toolbox, ["tui", "--help"])
    assert result.exit_code == 0, result.output


def test_tui_reports_a_missing_dependency(runner, monkeypatch):
    real_import = importlib.import_module

    def fake_import(name, *args, **kwargs):
        if name == "textual":
            raise ImportError("No module named 'textual'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", fake_import)

    result = runner.invoke(toolbox, ["tui"])
    assert result.exit_code != 0
    assert "python -m pip install '.[tui]'" in result.stderr


def test_doctor_reports_textual(runner):
    result = runner.invoke(toolbox, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "textual" in result.stdout
