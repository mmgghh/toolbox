"""Rendering and exporting tabular data (table, markdown, csv, json, excel)."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path

import click

#: Formats understood by ``--format`` across the CLIs.
OUTPUT_FORMATS = ("table", "csv", "markdown", "json", "excel")


def _cell(value: object) -> str:
    return "" if value is None else str(value)


_FORMULA_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")


def _spreadsheet_cell(value: object) -> object:
    """``value`` made safe to open in a spreadsheet.

    A text cell starting with ``=``, ``+``, ``-`` or ``@`` is run as a formula
    by Excel and friends, and some of our text (window and page titles, task
    names) is not ours. Prefixing a ``'`` makes it plain text. Numbers, and
    text that is just a number, are left alone so they still sort and sum.
    """
    if not isinstance(value, str) or not value.startswith(_FORMULA_TRIGGERS):
        return value
    try:
        float(value)
    except ValueError:
        return "'" + value
    return value


def render_table(rows: Sequence[dict], headers: Sequence[str]) -> str:
    """Render rows as a column-aligned text table."""
    if not rows:
        return ""
    widths = {header: len(header) for header in headers}
    for row in rows:
        for header in headers:
            widths[header] = max(widths[header], len(_cell(row.get(header))))
    lines = [
        " | ".join(header.ljust(widths[header]) for header in headers),
        "-+-".join("-" * widths[header] for header in headers),
    ]
    for row in rows:
        lines.append(" | ".join(_cell(row.get(header)).ljust(widths[header]) for header in headers))
    return "\n".join(lines)


def render_markdown(rows: Sequence[dict], headers: Sequence[str]) -> str:
    """Render rows as a GitHub-flavoured Markdown table."""
    if not rows:
        return ""
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row.get(header)) for header in headers) + " |")
    return "\n".join(lines)


def render_csv(rows: Sequence[dict], headers: Sequence[str]) -> str:
    """Render rows as CSV text."""
    import io

    def row_text(values: Sequence[object]) -> str:
        buffer = io.StringIO()
        # Default lineterminator (\r\n) makes csv.writer quote fields
        # containing either newline character on older Python versions too;
        # splice rows with \n so Windows text output does not double them.
        csv.writer(buffer).writerow(values)
        return buffer.getvalue()[:-2]

    lines = [row_text(headers)]
    for row in rows:
        lines.append(row_text([_cell(_spreadsheet_cell(row.get(header))) for header in headers]))
    return "\n".join(lines) + "\n"


def render_json(rows: Sequence[dict], headers: Sequence[str]) -> str:
    """Render rows as a JSON array of objects."""
    payload = [{header: row.get(header, "") for header in headers} for row in rows]
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str)



#: Format name -> renderer, for every format except ``excel``, which writes a
#: workbook rather than text and so cannot go through a string renderer.
_RENDERERS = {
    "table": render_table,
    "csv": render_csv,
    "markdown": render_markdown,
    "json": render_json,
}


def write_excel(path: Path, rows: Sequence[dict], headers: Sequence[str]) -> None:
    """Write rows to an ``.xlsx`` file.

    ``openpyxl`` is imported lazily and is an optional extra: it pulls a
    compiled dependency chain that is awkward to install on Termux, and every
    other format works without it.
    """
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise click.ClickException(
            "Excel output needs openpyxl. Install it with `python -m pip install '.[excel]'`, "
            "or use --format csv / markdown / json instead."
        ) from exc

    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(headers))
    for row in rows:
        sheet.append([_spreadsheet_cell(row.get(header, "")) for header in headers])
    for index, header in enumerate(headers, start=1):
        width = max(len(header), *(len(_cell(row.get(header))) for row in rows)) if rows else len(header)
        sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = min(width + 2, 60)
    workbook.save(path)


def suffix_for(output_format: str) -> str:
    """Default file extension for an output format."""
    return {
        "table": ".txt",
        "csv": ".csv",
        "markdown": ".md",
        "json": ".json",
        "excel": ".xlsx",
    }.get(output_format, ".txt")


#: Suffix -> output format, for detecting ``convert``'s destination format.
_FORMAT_SUFFIXES = {
    ".json": "json",
    ".ndjson": "json",
    ".jsonl": "json",
    ".csv": "csv",
    ".tsv": "csv",
    ".md": "markdown",
    ".markdown": "markdown",
    ".xlsx": "excel",
    ".xlsm": "excel",
}


def detect_format(path: Path) -> str | None:
    """Guess the output format from a filename, or return None if the suffix is new."""
    return _FORMAT_SUFFIXES.get(path.suffix.lower())


def emit(
    rows: Sequence[dict],
    headers: Sequence[str],
    output_format: str = "table",
    output: Path | None = None,
) -> None:
    """Print rows in ``output_format``, or write them to ``output``.

    Returns nothing; a message naming the written file goes to stderr so that
    piping ``--format json`` without ``-o`` stays clean.
    """
    output_format = output_format.lower()
    if output is not None:
        if output_format == "excel":
            write_excel(output, rows, headers)
        else:
            renderer = _RENDERERS[output_format]
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(renderer(rows, headers) + "\n", encoding="utf-8")
        click.echo(f"{output_format.capitalize()} written to {output}", err=True)
        return

    if output_format == "excel":
        raise click.ClickException("--format excel requires -o/--output.")
    renderer = _RENDERERS[output_format]
    click.echo(renderer(rows, headers))
