# AGENTS.md

## Purpose

`toolbox` (distribution `pytoolbox`) is a Python CLI suite for local document conversion, data inspection, and everyday developer tasks. It exposes an umbrella `toolbox` command plus standalone `py*` commands covering files, text, Jalali dates, time tracking, SSH, networking, processes, calculations, data/SQL, and Markdown/Word/PDF/HTML conversion. The base install is kept dependency-light for Termux; heavier features live in optional extras. The `pytoolbox` project on PyPI is unrelated; install from this checkout.

## Stack

- **Python:** `>=3.9` (CI: 3.9–3.13 on Ubuntu; 3.12 on macOS/Windows).
- **Packaging:** setuptools (`setuptools>=64`, `wheel`) via PEP 517 `pyproject.toml`; `setup.py` is a compatibility shim only. Package manager: pip; no lockfile.
- **Runtime dependencies:** `click>=8.0`, `requests>=2.25`.
- **Extras:** `pdf`, `rtl`, `pdf2md`, `excel`, `socks`, `tui`, `secrets`, `all`, `dev` (defined in `pyproject.toml`).
- **Tests/lint:** `pytest` (`pytest-cov` in `dev`), `ruff`. Ruff rules: `E,F,W,I,UP,B,C4`; line length 110; target `py39`. No type checker is configured, and no standalone formatter command is documented.
- **Optional system tools:** features also check for external tools such as `soffice`, `ssh`, `sshpass`, `rsync`, `mmdc`, clipboard helpers, and platform window-tracking tools; `toolbox doctor` reports availability.

## Verified commands

Run from the repository root. These commands and variants are sourced from `README.md`, `CONTRIBUTING.md`, and `.github/workflows/ci.yml`.

```bash
# Local environment and development install
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[all,dev]"

# Base/minimal install (README also documents editable: pip install -e .)
python -m pip install .

# Feature extras, for example:
python -m pip install '.[pdf,rtl]'

# Tests (suite is offline; font-dependent tests skip without DejaVu fonts)
pytest

# Single test file (append ::test_name for one test)
pytest tests/test_agent_cli.py -q

# Lint
ruff check .
ruff check . --fix

# Minimal base-install smoke test (requires an installed base-only env with
# toolbox on PATH; asserts optional extras like fpdf are absent)
python -m tests.smoke_agent_cli

# Basic CLI checks
toolbox --help
toolbox doctor
toolbox --version
```

- CI runs `pytest -q`, `ruff check .`, and the base-install smoke commands.
- **Build:** no standalone build command is documented; `python -m pip install .` exercises the setuptools build backend configured in `pyproject.toml`.
- **Typecheck:** not configured; do not assume a type-check command exists.

## Structure and entry points

- `pytoolbox/cli.py` — `toolbox` Click group with lazy `SUBCOMMANDS` loading, plus `schema`, `doctor`, `menu`, `tui`, `completion`, and `where`.
- `pytoolbox/py*.py` — standalone CLI modules registered in `pyproject.toml [project.scripts]`: `pyfm`, `pystr`, `pyjdate`, `pytime`, `pyssh`, `pynet`, `pypass`, `pyps`, `pycalc`, `pydata`, `pymd2pdf`, `pyimg2pdf`, `pymd2html`, `pydocx2md`, `pydocx2pdf`, `pypdf2md`, `pyhtml2md`.
- `pytoolbox/core/` — shared CLI infrastructure: `options.py` (`AliasedGroup`, shared decorators), `paths.py`, `console.py`, `fs.py`, `tables.py`, `clipboard.py`, `intervals.py`, `markdown.py`, `catalog.py`, menu/TUI support, and activity tracking helpers. Shared code used by two or more CLIs belongs here.
- `pytoolbox/dataset/`, `docx/`, `mdpdf/`, `pdf/`, `ssh/`, `tui/` — domain packages. `data.py` and `normalize_data.py` support `pydata`; `tui/app.tcss` is package data.
- `tests/` — pytest suite mirroring the feature areas. `tests/conftest.py` provides `runner` (Click `CliRunner` with separated streams), `tree`, and `isolated_home`. `tests/smoke_agent_cli.py` tests the installed base CLI.
- `docs/` — per-command guides; `skills/toolbox-local/SKILL.md` — agent-facing safe CLI workflows (docx review comments, offline data inspection, calendar conversion); `CONTRIBUTING.md` and `CHANGELOG.md` — contributor conventions and change history.

## Conventions and gotchas

- **CLI surface:** use `AliasedGroup` and `CONTEXT_SETTINGS` from `core.options`, and reuse shared option decorators (`verbose_option`, `yes_option`, `dry_run_option`, `json_option`, `format_option`, `version_option`). Keep existing command/flag names; add new spellings as aliases. End command docstrings with an `Examples:` block inside `\b`.
- **Streams:** results go to stdout; progress, warnings, and errors go to stderr via `console.info/warn/error`. In tests, parse JSON from `result.stdout` (`result.output` includes stderr). `runner` keeps the streams separate across Click versions.
- **Errors and destructive actions:** raise `click.ClickException` with an actionable message, not a traceback. File-changing commands must support `--dry-run`, confirm unless `--yes`, and use `console.confirm` so non-interactive defaults are safe.
- **Termux and portability:** never assume system binaries exist — check with `shutil.which` and use a pure-Python fallback or give an install hint. Never write inside the package directory; use `core.paths`. Keep Python 3.9 compatibility.
- **Optional dependencies:** keep core imports minimal, put heavy dependencies in extras, and import them lazily so a missing extra only disables its command (the umbrella must still work on a base install). `cli.py` maps failed imports to a missing-dependency command.
- **Network:** tests must stay offline; `pymd2pdf`/`pymd2html` render Mermaid via local `mmdc`, then the `mermaid.ink` web API unless `--offline` is passed (which also skips remote images in PDF conversion). Preserve `--offline` as the guaranteed no-network path.
- **Tests:** tests run offline and write only under `tmp_path`. Use `isolated_home` for code touching `pytoolbox`/`pytime` directories. Test behavior through the public CLI surface rather than implementation details.
- **Adding a command:** implement it, register the console script in `pyproject.toml [project.scripts]`, add new areas to `SUBCOMMANDS` in `pytoolbox/cli.py`, add tests and a `docs/` section, and add a `CHANGELOG.md` entry.
- **Repository hygiene:** local/generated artifacts are not package source: `venv/`, `.venv/`, `build/`, `*.egg-info/`, caches, `.coverage`, `.idea/`, `.claude/`, `.codex`, `.python-version`, `docs/superpowers/`, `pytoolbox/temp_data/`, `pytoolbox/tmp_*.py`, `tests/temp/`, and other ignored local files. Do not add or commit `docs/superpowers` or local scratch/planning artifacts.

## Verification checklist

- [ ] `pytest` passes offline (font-dependent skips are expected without DejaVu fonts).
- [ ] `ruff check .` passes.
- [ ] For CLI changes: `toolbox --help`, `toolbox doctor`, and affected standalone/umbrella commands behave as expected.
- [ ] For entry-point/optional-dependency changes: register scripts, update `SUBCOMMANDS` if needed, and run `python -m tests.smoke_agent_cli` in a clean base-only install.
- [ ] For user-facing changes: update `tests/`, the relevant `docs/` guide, and `CHANGELOG.md`.
- [ ] Confirm output/stream separation and non-interactive safety (`--dry-run`, `--yes`) where applicable.
- [ ] Confirm no ignored/local artifacts or secrets are added.
