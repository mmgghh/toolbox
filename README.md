# Toolbox: Python CLI for document conversion, data, and everyday tasks

`toolbox` brings together local command-line utilities for developers and
technical writers. Convert Markdown, Word, PDF, and HTML files, inspect
JSON, CSV, and Excel data, and use the same CLI for Jalali date conversion,
file cleanup, and time tracking.

- **Documents** — Convert Markdown to PDF with right-to-left Persian and
  Arabic text, extract Word review comments into Markdown, or generate a
  self-contained HTML page from Markdown.
- **Data** — Inspect a JSON file's structure, summarize tabular data, or
  turn CSV and Excel data into SQL tables.
- **Local utilities** — Find duplicate files, normalize Persian text, convert
  Jalali and Gregorian dates, and track time in SQLite.

## Install from source

You need Python 3.9 or later and Git. On Linux, macOS, or Termux, run:

```bash
git clone https://github.com/mmgghh/toolbox.git
cd toolbox
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
toolbox --help
toolbox doctor
```

On Windows PowerShell, create the environment with `py -m venv .venv` and
activate it with `.venv\Scripts\Activate.ps1`. The available commands and
backends depend on the platform and installed tools. The `pytoolbox` name on
PyPI belongs to a different project. Use this checkout to install the CLI.

## Quick start

```bash
toolbox data tree api.json
toolbox fm duplicates ~/photos
toolbox jdate now
toolbox calc '2^10 / 8'
toolbox md2html notes.md
toolbox docx2md reviewed.docx
```

For Persian or Arabic Markdown-to-PDF conversion, install the `pdf` and
`rtl` extras from the checkout, then follow the
[font setup guide](docs/pymd2pdf.md#installing-a-persian-font).

```bash
python -m pip install '.[pdf,rtl]'
toolbox md2pdf notes.md --offline
```

To combine images into a PDF, install the `pdf` extra and list the images in
page order. Each page keeps its image's proportions and uses 150 DPI by
default. Use `--dpi` to change the printed size.

```bash
python -m pip install '.[pdf]'
toolbox img2pdf receipt1.jpg receipt2.png receipt3.webp -o receipts.pdf
```

With one image, the default output is a PDF beside the input with the same
base name. With multiple images, the default is `images.pdf` in the current
directory. Choose a new output path if the file already exists.

## The commands

| Command    | Also as        | What it does                                                    | Docs |
| ---------- | -------------- | --------------------------------------------------------------- | ---- |
| `pyfm`     | `toolbox fm`     | Split, merge, rename, deduplicate, organize and open files      | [docs/pyfm.md](docs/pyfm.md) |
| `pystr`    | `toolbox str`    | Search, replace, clipboard, case conversion, encoding, Persian normalization | [docs/pystr.md](docs/pystr.md) |
| `pyjdate`  | `toolbox jdate`  | Jalali ↔ Gregorian conversion, intervals, distances              | [docs/pyjdate.md](docs/pyjdate.md) |
| `pytime`   | `toolbox time`   | Time tracking in a single SQLite file, with reports, plus best-effort automatic tracking from the active window (`pytime auto`) | [docs/pytime.md](docs/pytime.md) |
| `pyssh`    | `toolbox ssh`    | SSH connections, tunnels, remote exec across hosts, rsync, and host/secret management | [docs/pyssh.md](docs/pyssh.md) |
| `pynet`    | `toolbox net`    | IP and its location, DNS, ports, ping, HTTP, WHOIS, quick file server | [docs/pynet.md](docs/pynet.md) |
| `pypass`   | `toolbox pass`   | Import a Chrome/Edge password CSV into `pass`, export/import the whole store for migration | [docs/pypass.md](docs/pypass.md) |
| `pyps`     | `toolbox ps`     | Top memory/swap consumers, search and kill by name or port, `free`-like summary (Linux/Termux) | [docs/pyps.md](docs/pyps.md) |
| `pycalc`   | `toolbox calc`   | Arithmetic from the shell, with `^` as a power and no `eval`     | [docs/pycalc.md](docs/pycalc.md) |
| `pydata`   | `toolbox data`   | JSON/CSV/Excel to a struct tree, a summary and a SQL table, and renaming their columns | [docs/pydata.md](docs/pydata.md) |
| `pymd2pdf` | `toolbox md2pdf` | Markdown to PDF, including right-to-left Persian/Arabic          | [docs/pymd2pdf.md](docs/pymd2pdf.md) |
| `pyimg2pdf` | `toolbox img2pdf` | Combine images into one PDF, one page per file               | `toolbox img2pdf --help` |
| `pymd2html` | `toolbox md2html` | Markdown to one self-contained HTML page, no dependencies     | [docs/pymd2html.md](docs/pymd2html.md) |
| `pydocx2md` | `toolbox docx2md` | Word to Markdown, with every comment anchored to its text      | [docs/pydocx2md.md](docs/pydocx2md.md) |
| `pydocx2pdf` | `toolbox docx2pdf` | Word to PDF using LibreOffice or a Markdown-based fallback     | [docs/pydocx2pdf.md](docs/pydocx2pdf.md) |
| `pypdf2md` | `toolbox pdf2md` | PDF to Markdown, structure inferred from the page               | [docs/pypdf2md.md](docs/pypdf2md.md) |
| `pyhtml2md` | `toolbox html2md` | HTML to Markdown, no dependencies, raw HTML only when truly needed | [docs/pyhtml2md.md](docs/pyhtml2md.md) |

Every command supports `-h/--help` and `-V/--version`, accepts unambiguous
subcommand prefixes (`pyfm part` == `pyfm partition`), suggests alternatives
when you mistype one, and has [shell completion](#shell-completion).

## Extras

The base install depends on `click` and `requests`. From the checkout, add the
extras you need with `python -m pip install '.[extra]'`.

| Extra   | Adds                              | Needed for                              |
| ------- | --------------------------------- | --------------------------------------- |
| `pdf`   | `fpdf2`, `Pillow`                 | `pymd2pdf`, `pyimg2pdf`, `pydocx2pdf` without LibreOffice |
| `pdf2md`| `pypdf`, `python-bidi`            | `pypdf2md`                              |
| `rtl`   | `arabic-reshaper`, `python-bidi`  | Persian/Arabic shaping in `pymd2pdf`    |
| `excel` | `openpyxl`                        | `pytime report --format excel`          |
| `socks` | `requests[socks]`                 | `pyssh --reconnect` proxy health checks |
| `tui`   | `textual`                        | `toolbox tui`                            |
| `secrets` | `keyring`                     | OS keyring storage for SSH passwords    |
| `all`   | all runtime extras               |                                         |
| `dev`   | `pytest`, `pytest-cov`, `ruff`    | working on toolbox itself               |

## Shell completion

`toolbox completion` prints the setup for `toolbox` **and** every `py*`
command in one go. It supports bash, zsh and fish, and detects your shell from
`$SHELL` when you do not name one.

```shell
eval "$(toolbox completion bash)"        # this session only
toolbox completion bash >> ~/.bashrc     # every session
toolbox completion zsh  >> ~/.zshrc
toolbox completion fish > ~/.config/fish/completions/pytoolbox.fish
```

Subcommands, options, `--format` choices and path arguments all complete. A
missing optional dependency only affects its own command: `toolbox <TAB>` keeps
working even without the `pdf` extra installed.

## Interactive menu

```shell
toolbox menu
```

Don't remember the flags? Browse the commands, pick a subcommand, and
answer a prompt per argument/option -- it prints the equivalent command line
before running it, so you can learn it for next time.

## Full-screen interface

```shell
toolbox tui
```

Same job as `toolbox menu`, full-screen: search and browse every command,
fill in its arguments with real widgets, and see a live preview of the
command line before running it. Every command is numbered -- type its
number to jump straight to it, no mouse required. Needs the `tui` extra
(`python -m pip install '.[tui]'` from the checkout).

## Check your setup

```shell
toolbox doctor
```

Reports which Python packages, system tools and clipboard helpers are
available on this machine, and what to install for the rest.

## Automation and JSON

```sh
toolbox schema data count --compact
toolbox doctor --json
toolbox where --json
printf '%s\n' '2+2' 'ans*10' | toolbox calc --json
printf '%s\n' '[{"id":1},{"id":2}]' | toolbox data tree - --from json --json
printf '%s\n' '[{"id":1},{"id":2}]' | toolbox data count - --from json --json
printf '%s\n' '[{"id":1},{"id":2}]' | toolbox data summary - --from json --format json
```

`toolbox schema` reports `schema_version`, `toolbox_version` and a list of
`commands` sorted by `path`. Each path is an array of command words, such as
`["toolbox", "data", "tree"]`. An explicit alias includes its canonical path
in `alias_of`. Each entry has a description and lists of arguments and
options. Parameter metadata includes types, choices where applicable,
required and repeatable status, and literal defaults where available. Use
`opts` and `secondary_opts` for option spellings. An entry with
`"available": false` identifies a command whose module could not load.
The flag describes metadata availability. Execution may require extras,
platform tools, or permissions. For example, `toolbox tui` loads Textual
when launched. Use `doctor` to check the local setup.

Pass exact command words for a focused lookup: `toolbox schema data count`.
The same JSON envelope then contains one entry. A group entry lists its
immediate `subcommands`. Selected commands include an `automation` object
with formats, prerequisites and side effects; no entry means those details
aren't documented there. Add `--compact` for one-line JSON. Bare
`toolbox schema` still returns the complete catalog.

| Invocation | JSON result |
| --- | --- |
| `doctor --json` | Toolbox and Python versions, platform, Termux status, Python package and system tool availability, window and clipboard support, shell completion command, and paths. |
| `where --json` | Directory paths under `config`, `data`, `cache`, `runtime`, and `temp`. |
| `calc --json` | A `results` array with the expression, typed value, and formatted answer for each calculation. See the [calculator guide](docs/pycalc.md#json-output). |
| `data tree --json` | A `source` object and a hierarchy of `fields` with types and counts. See the [data guide](docs/pydata.md#tree--the-structure). |
| `data count --json` | A `count` and, for a workbook read across all sheets, a `sheets` array of per-sheet counts. |
| `data summary --format json` | An array of summary rows. Other commands that expose a `json` choice for `--format` retain their existing formats. |

`schema` and the five `--json` modes write one UTF-8 JSON document to stdout
on success. Isolated surrogate code points, such as those in paths with
undecodable bytes, are escaped in the JSON string. Diagnostics go to stderr.
Check the exit status before parsing stdout. Success is status 0, an
operational error is generally 1, and Click usage errors are 2. `doctor`
reports missing capabilities in its result and exits with status 0.

For commands that expose `--dry-run`, use it to preview changes without
writing them. `--yes` skips the confirmation where the command offers it and
allows the operation to proceed. Commands using the shared confirmation
helper take the default answer when stdin is non-interactive. For example,
`data edit` defaults to declining an in-place rename in a script unless
`--yes` is supplied.

## For terminal agents

The [Toolbox Local skill](skills/toolbox-local/SKILL.md) covers extracting Word
review comments, local JSON/CSV inspection, and Jalali date conversion. After
installing Toolbox from this checkout, copy the `skills/toolbox-local` folder
to `.agents/skills/` in a Codex project or `.claude/skills/` in a Claude Code
project. Create the destination directory if it is missing. Both clients use
the same `SKILL.md`.

For safe Word conversion, use `toolbox docx2md reviewed.docx --stdout` for
Markdown and comments without writing files or extracting images. For file
output, choose a new path; replacing existing Markdown or image assets
requires `--overwrite`. For Markdown-to-HTML/PDF conversion on private
inputs, pass `--offline` to skip the Mermaid web rendering fallback.

## Termux

For file, network, and document commands on Termux, install the system tools
you need. Run this from the source checkout:

```shell
pkg install python git openssh rsync fontconfig-utils
pkg install termux-api          # for pystr clipboard commands
python -m pip install ".[all]"
```

Notes specific to Termux:

- `pynet ping` uses TCP handshakes when ICMP is unavailable, so it needs no
  root. Force it anywhere with `--tcp`.
- `pynet serve` is the easiest way to move a file between phone and laptop.
- `pymd2pdf` looks for fonts in `$PREFIX/share/fonts` and `~/.termux/fonts`
  as well as the usual Linux locations.
- Clipboard commands use `termux-clipboard-get/set` (install `termux-api`
  and the Termux:API app).
- If a compiled dependency will not build, skip the extra: `pip install -e .`
  installs the base CLI. Use the extra and system requirements in the
  command guides for features that need them.

## Where files are kept

| Purpose               | Location                                                  |
| --------------------- | --------------------------------------------------------- |
| Time-tracking database | `~/.pytime/pytime.db`, or `$PYTIME_DB`                    |
| `pytime auto` custom rules | `~/.pytime/rules.json` (optional)                     |
| Config                | `$XDG_CONFIG_HOME/pytoolbox` (`~/.config/pytoolbox`)      |
| Cache                 | `$XDG_CACHE_HOME/pytoolbox` (`~/.cache/pytoolbox`)        |
| Tunnel state/secrets  | `$XDG_RUNTIME_DIR/pytoolbox`, owner-only                  |

Set `PYTOOLBOX_HOME` to keep everything under one directory. `toolbox where`
prints the paths in use. macOS and Windows use their conventional locations
instead of the XDG ones.

## Shared conventions

- `-h/--help` everywhere, `-V/--version` everywhere, completion everywhere
  (`toolbox completion`).
- `-v/--verbose` (repeatable) for progress detail, `-q/--quiet` to suppress it.
- `-n/--dry-run` on anything that changes files, `-y/--yes` to skip prompts.
- `--json` (or `--format json`) wherever output is structured.
- Results go to **stdout**; progress, warnings and errors go to **stderr**, so
  piping works even with `-v`.
- Colour is disabled automatically when output is not a terminal, and by
  `NO_COLOR=1`.

## Development

```shell
pip install -e ".[all,dev]"
python -m pytest
ruff check .
```

The suite runs fully offline. Tests that need DejaVu fonts skip themselves
when the fonts are absent.

Shared code lives in [`pytoolbox/core/`](pytoolbox/core/): filesystem walking,
interval parsing, clipboard access, table rendering, output paths and the
Click option set every CLI reuses.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CHANGELOG.md](CHANGELOG.md).

## License

See [LICENSE](LICENSE).
