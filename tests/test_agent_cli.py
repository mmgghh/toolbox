"""Contracts used by unattended clients of the umbrella CLI."""
from __future__ import annotations

import importlib
import json

import pytest

from pytoolbox.cli import toolbox
from tests.docx_fixtures import build_docx, comment, commented, comments, para, run


def test_targeted_schema_loads_only_the_requested_module(runner, monkeypatch):
    imported = importlib.import_module

    def load(name, *args, **kwargs):
        if name == "pytoolbox.pymd2pdf":
            pytest.fail("A targeted query loaded an unrelated command")
        return imported(name, *args, **kwargs)

    monkeypatch.setattr("pytoolbox.cli.importlib.import_module", load)
    result = runner.invoke(toolbox, ["schema", "data", "count", "--compact"])
    assert result.exit_code == 0, result.output
    assert not result.stderr
    assert result.stdout.count("\n") == 1
    assert len(result.stdout) < 8000
    [entry] = json.loads(result.stdout)["commands"]
    assert entry["path"] == ["toolbox", "data", "count"]
    metadata = entry["automation"]
    assert "JSON" in metadata["input"]
    assert metadata["side_effects"] == {"files": "none", "network": "none"}


def test_group_schema_only_lists_immediate_children(runner):
    result = runner.invoke(toolbox, ["schema", "data", "--compact"])
    assert result.exit_code == 0, result.output
    [entry] = json.loads(result.stdout)["commands"]
    assert entry["path"] == ["toolbox", "data"]
    assert "count" in entry["subcommands"]
    assert "docx2md" not in entry["subcommands"]


@pytest.mark.parametrize("path", [["daata"], ["data", "unknown"], ["data", "count", "extra"]])
def test_bad_schema_path_is_a_usage_error(runner, path):
    result = runner.invoke(toolbox, ["schema", *path])
    assert result.exit_code == 2
    assert not result.stdout
    assert "No such command" in result.stderr
    assert " ".join(path) in result.stderr


def test_docx_stdout_preserves_comments_and_does_not_write(runner, tmp_path):
    fixture = build_docx(
        tmp_path / "spec.docx",
        para(runs=commented("1", run("Offline mode"))),
        parts={"word/comments.xml": comments(comment("1", "Reviewer", text="Keep this."))},
    )
    result = runner.invoke(toolbox, ["docx2md", str(fixture), "--stdout"])
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert "Offline mode **[1]**" in result.stdout
    assert "Keep this." in result.stdout
    assert list(tmp_path.iterdir()) == [fixture]


@pytest.mark.parametrize("option", ["--output", "--output-dir"])
def test_docx_stdout_rejects_file_output_options(runner, tmp_path, option):
    fixture = build_docx(tmp_path / "spec.docx", para("Content"))
    result = runner.invoke(toolbox, ["docx2md", str(fixture), "--stdout", option, str(tmp_path / "out")])
    assert result.exit_code == 2
    assert not result.stdout
    assert "--stdout" in result.stderr
    assert list(tmp_path.iterdir()) == [fixture]


def test_batch_conflict_prevents_all_writes_and_overwrite_is_explicit(runner, tmp_path):
    first = build_docx(tmp_path / "first.docx", para("First"))
    second = build_docx(tmp_path / "second.docx", para("Second"))
    existing = tmp_path / "second.md"
    existing.write_text("Keep me", encoding="utf-8")
    args = ["docx2md", str(first), str(second)]
    result = runner.invoke(toolbox, args)
    assert result.exit_code == 1
    assert "--overwrite" in result.stderr
    assert not first.with_suffix(".md").exists()
    assert existing.read_text(encoding="utf-8") == "Keep me"

    result = runner.invoke(toolbox, [*args, "--overwrite"])
    assert result.exit_code == 0, result.output
    assert first.with_suffix(".md").read_text(encoding="utf-8") == "First\n"
    assert existing.read_text(encoding="utf-8") == "Second\n"


def test_overwrite_cannot_replace_input(runner, tmp_path):
    fixture = build_docx(tmp_path / "spec.docx", para("Content"))
    original = fixture.read_bytes()
    result = runner.invoke(toolbox, ["docx2md", str(fixture), "-o", str(fixture), "--overwrite"])
    assert result.exit_code == 1
    assert "input" in result.stderr
    assert fixture.read_bytes() == original
