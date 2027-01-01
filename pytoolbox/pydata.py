#!/usr/bin/env python3
"""Structure, summarize, filter and load JSON, CSV and Excel.

Exposes the ``pydata`` console script, also available as ``toolbox data``.

Four subcommands read the same inferred schema: ``tree`` draws it, ``summary``
puts statistics beside it, ``filter`` selects part of it, and ``sql`` turns its
top level into a table -- written straight into a SQLite file, or emitted as a
script for SQLite or PostgreSQL. A fifth, ``edit``, writes back: it renames the
keys, titles and headers of the file itself and changes nothing else.

Nothing here needs a driver or an ORM: SQLite comes from the standard library
and PostgreSQL is reached by writing a ``.sql`` file you run yourself.
"""

from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path
from typing import Optional

import click

from pytoolbox.core import console, tables
from pytoolbox.core.options import (
    CONTEXT_SETTINGS,
    AliasedGroup,
    dry_run_option,
    encoding_options,
    format_option,
    json_option,
    version_option,
    yes_option,
)
from pytoolbox.dataset import (
    edit,
    interactive,
    naming,
    readers,
    render,
    schema,
    select,
    sources,
    summarize,
    writers,
)
from pytoolbox.dataset.errors import DataError
from pytoolbox.dataset.sql import dialects, emit
from pytoolbox.dataset.sql import execute as sql_execute
from pytoolbox.dataset.sql import table as table_module

#: ``--dialect`` choices, in the order they appear in help.
DIALECT_NAMES = ("sqlite", "postgres")


def source_options(func):
    """The options every subcommand shares for finding and reading the data."""
    func = click.option(
        "--limit",
        type=int,
        default=None,
        help="Read only the first N records.",
    )(func)
    func = click.option(
        "--raw-names",
        is_flag=True,
        help="Use keys as column names verbatim instead of folding them to snake_case.",
    )(func)
    func = click.option(
        "--no-infer",
        is_flag=True,
        help="Keep CSV and Excel values as text instead of inferring types.",
    )(func)
    func = encoding_options(func)
    func = click.option(
        "--delimiter",
        default=None,
        help="CSV delimiter (default: sniffed from the file).",
    )(func)
    func = click.option(
        "--sheet",
        default=None,
        help="Excel sheet name (default: the active sheet).",
    )(func)
    func = click.option(
        "--from",
        "kind",
        type=click.Choice(list(readers.KINDS), case_sensitive=False),
        default=None,
        help="Input kind, when the suffix does not say.",
    )(func)
    return click.option(
        "--root",
        default=None,
        help="Dotted path to the records inside a JSON document, e.g. data.items.",
    )(func)


def _load(path: Path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit):
    """Read the source and report any choices it made on stderr."""
    source = sources.load(
        path,
        kind=kind,
        root=root,
        sheet=sheet,
        delimiter=delimiter,
        encoding=encoding,
        errors=errors,
        infer=not no_infer,
        limit=limit,
    )
    for note in source.notes:
        console.info(note)
    return source


def _analyze(source, raw_names: bool = False):
    """Infer the schema and resolve the top level into columns."""
    root = schema.infer(source.records, source.columns)
    return root, schema.columns_of(root, raw=raw_names)


@click.group(cls=AliasedGroup, context_settings=CONTEXT_SETTINGS)
@version_option
def data_cli() -> None:
    """Inspect JSON, CSV and Excel, and load them into SQL tables.

    \b
    Examples:
      pydata tree api.json
      pydata summary sales.csv
      pydata filter api.json --type int
      pydata convert sales.csv sales.xlsx
      pydata count sales.csv
      pydata head sales.csv
      pydata keys staff.xlsx
      pydata sql sales.csv -t sales --db app.db
      pydata edit sales.csv --rename "First Name=full_name"
    """


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@click.option("--depth", type=int, default=None, help="Stop descending after N levels.")
@json_option
def tree(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit, depth, as_json
) -> None:
    """Draw the structure of the data: keys, types and how often each occurs.

    \b
    Examples:
      pydata tree api.json
      pydata tree api.json --root data.users --depth 2
      curl -s https://example.com/users | pydata tree - --from json
    """
    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    root_node, _ = _analyze(source, raw_names)
    if as_json:
        try:
            console.emit_json(render.tree_payload(root_node, source, max_depth=depth), strict=True)
        except RecursionError as exc:
            raise click.ClickException("The schema is too deeply nested for JSON. Set --depth to a lower value.") from exc
    else:
        click.echo(render.render(root_node, source, max_depth=depth))


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@format_option()
@click.option("-o", "--output", type=click.Path(path_type=Path), help="Write to this file.")
def summary(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
    output_format, output,
) -> None:
    """Show per-field statistics: types, nulls, distinct values and extremes.

    \b
    Examples:
      pydata summary sales.csv
      pydata summary api.json --root data.users --format json
      pydata summary staff.xlsx --sheet Q1 -o summary.md --format markdown
    """
    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    root_node, columns = _analyze(source, raw_names)
    if output_format == "table" and output is None:
        console.result(render.header(source, root_node))
        console.result("")
    rows = summarize.summarize(root_node, columns)
    tables.emit(rows, list(summarize.HEADERS), output_format=output_format, output=output)


@data_cli.command("filter")
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@click.option("-k", "--key", "keys", multiple=True, help="Keep fields matching this glob (repeatable).")
@click.option("-t", "--type", "types", multiple=True, help="Keep fields of this value type (repeatable).")
@click.option("--drop-empty", is_flag=True, help="Drop fields that are null in every record.")
@click.option(
    "--deep",
    is_flag=True,
    help="Search every nested object and list too, not just the top level.",
)
@click.option("--rows", type=int, default=None, help="Print only the first N rows.")
@click.option(
    "-s",
    "--sort",
    "sort_specs",
    multiple=True,
    help="Sort by this output column (repeatable; later ones break ties). Suffix :desc to reverse.",
)
@click.option(
    "--concise",
    is_flag=True,
    help="Print bare values only -- no header, sheet or path -- CSV rows for more than one column.",
)
@format_option()
@click.option("-o", "--output", type=click.Path(path_type=Path), help="Write to this file.")
def filter_command(
    path,
    root,
    kind,
    sheet,
    delimiter,
    encoding,
    errors,
    raw_names,
    no_infer,
    limit,
    keys,
    types,
    drop_empty,
    deep,
    rows,
    sort_specs,
    concise,
    output_format,
    output,
) -> None:
    """Print the data, keeping only the fields you ask for.

    Fields are chosen by name with -k/--key (a glob, matched against both the
    original key and the SQL column name) and by value type with -t/--type.
    Types are OR-ed together; names and types narrow the selection together.

    \b
    Types: null bool int float date datetime str list object json mixed
    ("json" matches any container, "mixed" any field seen with two types.)

    --sheet '*' reads every sheet of a workbook instead of just the active
    one. Each row is tagged with the sheet it came from, and a sheet where
    nothing matched is skipped rather than failing the whole command -- so
    -k amount --sheet '*' prints that column from every sheet that has it.

    --deep looks inside every nested object and list too, at any depth, the
    way api.json's orders.[].sku would be reached by hand -- not just the
    top level -k normally stops at. Matching switches from one row per
    record to one row per match, showing where each value was found. Paths
    are always the original names, the way tree shows them; --raw-names has
    no effect here.

    -s/--sort orders the rows by one of the output columns -- record/path/
    value under --deep, sheet plus the matched columns under --sheet '*' --
    applied before --rows caps the count, so --rows keeps the top N. Rows
    missing the column sort after the rest ascending, before it descending.

    --concise drops every bookkeeping column -- sheet, record, path -- and
    prints just the matched values: one bare value per line for a single
    column, or unheaded CSV rows once more than one column is selected.
    --format is ignored when --concise is given.

    \b
    Examples:
      pydata filter api.json --type int --type float
      pydata filter api.json -k 'addr*' -k 'first*'
      pydata filter sales.csv --drop-empty --rows 20 --format csv
      pydata filter sales.csv -k amount -k name --sort amount:desc --rows 5
      pydata filter staff.xlsx -k amount --sheet '*'
      pydata filter api.json -k city --deep
      pydata filter staff.xlsx -k amount --sheet '*' --concise
    """
    resolved_kind = kind or readers.detect_kind(path)
    if sheet == "*":
        if resolved_kind != "excel":
            raise DataError("--sheet '*' only applies to Excel workbooks.")
        if str(path) == "-":
            raise DataError("Excel cannot be read from stdin; give a path to the .xlsx file.")
        printed, headers = _filter_every_sheet(
            path, kind, root, delimiter, encoding, errors, raw_names, no_infer, limit,
            keys, types, drop_empty, deep,
        )
        printed = select.sort_rows(printed, headers, sort_specs)
        if rows is not None:
            printed = printed[:rows]
        _emit_filtered(printed, headers, concise, output_format, output)
        return

    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    if deep:
        printed = select.deep_select(source.records, keys=keys, types=types, drop_empty=drop_empty)
        printed = select.sort_rows(printed, ["record", "path", "value"], sort_specs)
        if rows is not None:
            printed = printed[:rows]
        _emit_filtered(printed, ["record", "path", "value"], concise, output_format, output)
        return

    root_node, columns = _analyze(source, raw_names)
    chosen = select.select(root_node, columns, keys=keys, types=types, drop_empty=drop_empty)
    printed = select.rows_for(source.records, chosen)
    printed = select.sort_rows(printed, [column.name for column in chosen], sort_specs)
    if rows is not None:
        printed = printed[:rows]
    _emit_filtered(printed, [column.name for column in chosen], concise, output_format, output)


def _filter_every_sheet(
    path, kind, root, delimiter, encoding, errors, raw_names, no_infer, limit,
    keys, types, drop_empty, deep,
) -> tuple[list[dict], list[str]]:
    """Run the filter on every sheet, skipping one where nothing matched.

    Different sheets can select different columns -- one may have a field
    the others lack -- so the header is the union of every column seen,
    in the order sheets contributed them, rather than fixed in advance.
    """
    printed: list[dict] = []
    headers = ["sheet"]
    seen_headers = {"sheet"}
    matched_any = False
    for name in readers.list_excel_sheets(path):
        sheet_source = _load(path, kind, root, name, delimiter, encoding, errors, no_infer, limit)
        try:
            if deep:
                sheet_rows = select.deep_select(
                    sheet_source.records, keys=keys, types=types, drop_empty=drop_empty
                )
            else:
                root_node, columns = _analyze(sheet_source, raw_names)
                chosen = select.select(root_node, columns, keys=keys, types=types, drop_empty=drop_empty)
                sheet_rows = select.rows_for(sheet_source.records, chosen)
        except DataError:
            continue
        matched_any = True
        for row in sheet_rows:
            for header_name in row:
                if header_name not in seen_headers:
                    seen_headers.add(header_name)
                    headers.append(header_name)
            printed.append({"sheet": name, **row})

    if not matched_any:
        raise DataError("No field matched the filter in any sheet.")
    return printed, headers


#: Columns ``filter`` adds itself to say where a value came from, rather
#: than a value the user asked to see -- dropped by ``--concise``.
_BOOKKEEPING_HEADERS = {"sheet", "record", "path"}


def _emit_filtered(
    printed: list[dict], headers: list[str], concise: bool, output_format: str, output: Optional[Path]
) -> None:
    """Print filtered rows normally, or bare under --concise.

    --concise ignores --format: one value per line for a single column,
    unheaded CSV rows once matching pulled in more than one.
    """
    if not concise:
        tables.emit(printed, headers, output_format=output_format, output=output)
        return
    text = _concise_text(printed, headers)
    if output is None:
        click.echo(text)
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text + "\n", encoding="utf-8")
    console.success(f"Written to {output}.", threshold=0)


def _concise_text(rows: list[dict], headers: list[str]) -> str:
    """Bare values only, dropping sheet/record/path bookkeeping columns."""
    value_headers = [header for header in headers if header not in _BOOKKEEPING_HEADERS]
    if not value_headers:
        return ""
    if len(value_headers) == 1:
        header = value_headers[0]
        return "\n".join(_cell(row.get(header)) for row in rows)
    lines = []
    for row in rows:
        buffer = io.StringIO()
        # Default lineterminator makes csv.writer quote embedded CR/LF on
        # every Python version; join the rows with plain \n below.
        csv.writer(buffer).writerow([_cell(row.get(header)) for header in value_headers])
        lines.append(buffer.getvalue()[:-2])
    return "\n".join(lines)


def _cell(value: object) -> str:
    return "" if value is None else str(value)


#: ``--to`` choices for ``convert`` -- every format ``tables.emit`` can write to a file.
CONVERT_FORMATS = ("json", "csv", "markdown", "excel")


@data_cli.command("convert")
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@click.argument("destination", type=click.Path(path_type=Path))
@source_options
@click.option("-k", "--key", "keys", multiple=True, help="Keep fields matching this glob (repeatable).")
@click.option("-t", "--type", "types", multiple=True, help="Keep fields of this value type (repeatable).")
@click.option("--drop-empty", is_flag=True, help="Drop fields that are null in every record.")
@click.option(
    "-s",
    "--sort",
    "sort_specs",
    multiple=True,
    help="Sort by this output column (repeatable; later ones break ties). Suffix :desc to reverse.",
)
@click.option(
    "--to",
    "to_format",
    type=click.Choice(CONVERT_FORMATS, case_sensitive=False),
    default=None,
    help="Output format, when DESTINATION's suffix does not say.",
)
def convert(
    path,
    destination,
    root,
    kind,
    sheet,
    delimiter,
    encoding,
    errors,
    raw_names,
    no_infer,
    limit,
    keys,
    types,
    drop_empty,
    sort_specs,
    to_format,
) -> None:
    """Convert JSON, CSV or Excel into another of the three, or Markdown.

    The output format comes from DESTINATION's suffix (.json, .csv, .xlsx,
    .md) unless --to says otherwise. -k/-t/--drop-empty narrow the columns
    the same way they do for filter; leave them out to keep every column.
    -s/--sort orders the rows by one of the kept columns -- a name that
    isn't one of them is an error. Rows missing the column sort after the
    rest ascending, before it descending.

    \b
    Examples:
      pydata convert sales.csv sales.xlsx
      pydata convert api.json users.csv -k id -k first_name
      pydata convert staff.xlsx staff.json --sheet Q1
      pydata convert sales.csv top.csv --sort amount:desc
      pydata convert data.txt data.json --to json
    """
    resolved_format = to_format or tables.detect_format(destination)
    if resolved_format is None:
        raise DataError(f"Can't tell the output format from {destination.suffix!r}; pass --to.")

    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    root_node, columns = _analyze(source, raw_names)
    chosen = select.select(root_node, columns, keys=keys, types=types, drop_empty=drop_empty)
    rows = select.rows_for(source.records, chosen)
    rows = select.sort_rows(rows, [column.name for column in chosen], sort_specs)
    tables.emit(rows, [column.name for column in chosen], output_format=resolved_format, output=destination)


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@json_option
def count(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit, as_json
) -> None:
    """Print how many rows or objects the data has.

    For a workbook read without --sheet, every sheet is counted.

    \b
    Examples:
      pydata count sales.csv
      pydata count api.json --root data.users
      pydata count staff.xlsx
      pydata count staff.xlsx --sheet Q1
    """
    resolved_kind = kind or readers.detect_kind(path)
    if resolved_kind == "excel" and sheet is None and str(path) != "-":
        counts = readers.count_excel_sheets(path)
        rows = [{"sheet": name, "count": total} for name, total in counts.items()]
        if as_json:
            console.emit_json({"count": sum(counts.values()), "sheets": rows}, strict=True)
        else:
            console.result(tables.render_table(rows, ["sheet", "count"]))
        return

    total, notes = sources.count(
        path,
        kind=kind,
        root=root,
        sheet=sheet,
        delimiter=delimiter,
        encoding=encoding,
        errors=errors,
        limit=limit,
    )
    for note in notes:
        console.info(note)
    if as_json:
        console.emit_json({"count": total}, strict=True)
    else:
        console.result(console.plural(total, "record"))


#: Suffixes read line by line instead of parsed as one JSON document.
_NDJSON_SUFFIXES = {".ndjson", ".jsonl"}


def _edge_options(func):
    """The options ``head`` and ``tail`` add on top of ``source_options``."""
    func = click.option("-o", "--output", type=click.Path(path_type=Path), help="Write to this file.")(func)
    func = format_option()(func)
    return click.option(
        "-n", "--lines", "lines", type=int, default=10, show_default=True,
        help="Number of records to print.",
    )(func)


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@_edge_options
def head(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
    lines, output_format, output,
) -> None:
    """Print the first N records.

    Reads only as much of the source as it takes to find them: a CSV or
    Excel file is streamed and reading stops once N rows are collected, and
    a .ndjson/.jsonl file is read line by line the same way. A plain JSON
    document has to be parsed whole regardless, the same as every other
    command that reads one.

    \b
    Examples:
      pydata head sales.csv
      pydata head api.json -n 5
      pydata head events.ndjson -n 20
      pydata head staff.xlsx --sheet Q1
    """
    _edge(
        path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
        lines, output_format, output, from_end=False,
    )


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@_edge_options
def tail(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
    lines, output_format, output,
) -> None:
    """Print the last N records.

    A CSV, Excel or .ndjson/.jsonl file is still read all the way through --
    there is no way to find the true end without it -- but only the last N
    rows are ever held in memory, not the whole file. A plain JSON document
    has to be parsed whole regardless, the same as every other command that
    reads one.

    \b
    Examples:
      pydata tail sales.csv
      pydata tail api.json -n 5
      pydata tail events.ndjson -n 20
      pydata tail staff.xlsx --sheet Q1
    """
    _edge(
        path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
        lines, output_format, output, from_end=True,
    )


def _edge(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
    lines, output_format, output, from_end,
) -> None:
    """Shared body of ``head`` and ``tail``: pick the cheapest way to get N rows."""
    resolved_kind = kind or readers.detect_kind(path)

    if resolved_kind == "csv":
        if root:
            raise DataError("--root applies to JSON only; csv input is already a table.")
        records, columns, notes = readers.edge_csv_records(
            path, encoding=encoding, errors=errors, delimiter=delimiter,
            infer=not no_infer, n=lines, from_end=from_end, limit=limit,
        )
        for note in notes:
            console.info(note)
        _emit_edge(records, columns, raw_names, output_format, output)
        return

    if resolved_kind == "excel" and str(path) != "-":
        records, columns, notes = readers.edge_excel_records(
            path, sheet=sheet, infer=not no_infer, n=lines, from_end=from_end, limit=limit,
        )
        for note in notes:
            console.info(note)
        _emit_edge(records, columns, raw_names, output_format, output)
        return

    if (
        resolved_kind == "json"
        and not root
        and str(path) != "-"
        and path.suffix.lower() in _NDJSON_SUFFIXES
    ):
        raw_lines, notes = readers.edge_ndjson_lines(
            path, encoding=encoding, errors=errors, n=lines, from_end=from_end, limit=limit,
        )
        for note in notes:
            console.info(note)
        try:
            records = [json.loads(line) for line in raw_lines]
        except json.JSONDecodeError as exc:
            raise DataError(f"Not valid JSON: {exc.msg} (column {exc.colno}).") from exc
        columns = sources.ordered_columns(records)
        _emit_edge(records, columns, raw_names, output_format, output)
        return

    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    if lines <= 0:
        records = []
    elif from_end:
        records = source.records[-lines:]
    else:
        records = source.records[:lines]
    _emit_edge(records, source.columns, raw_names, output_format, output)


def _emit_edge(
    records: list[dict], columns: list[str], raw_names: bool, output_format: str, output: Optional[Path]
) -> None:
    """Fold column names and print one row per record, the way ``filter`` does."""
    names = naming.unique(columns, raw=raw_names)
    rows = [
        {display: select.display(record.get(source_name)) for source_name, display in zip(columns, names)}
        for record in records
    ]
    tables.emit(rows, names, output_format=output_format, output=output)


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@format_option()
@click.option("-o", "--output", type=click.Path(path_type=Path), help="Write to this file.")
def keys(
    path, root, kind, sheet, delimiter, encoding, errors, raw_names, no_infer, limit,
    output_format, output,
) -> None:
    """Print the keys, titles or column headers of the data.

    For a workbook read without --sheet, every sheet's headers are printed.
    Names are folded to snake_case, the same as elsewhere; --raw-names prints
    them exactly as they appear in the file.

    \b
    Examples:
      pydata keys api.json
      pydata keys sales.csv
      pydata keys staff.xlsx
      pydata keys staff.xlsx --sheet Q1
    """
    resolved_kind = kind or readers.detect_kind(path)
    if resolved_kind == "excel" and sheet is None and str(path) != "-":
        headers = readers.read_excel_headers(path)
        folded = {
            sheet_name: naming.unique(sheet_headers, raw=raw_names)
            for sheet_name, sheet_headers in headers.items()
        }
        if output_format == "table":
            text = _sheet_keys_table(folded)
            _write_text(text, output)
            return
        rows = [
            {"sheet": sheet_name, "key": key} for sheet_name, keys in folded.items() for key in keys
        ]
        tables.emit(rows, ["sheet", "key"], output_format=output_format, output=output)
        return

    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    rows = [{"key": name} for name in naming.unique(source.columns, raw=raw_names)]
    tables.emit(rows, ["key"], output_format=output_format, output=output)


def _sheet_keys_table(headers: dict[str, list[str]]) -> str:
    """One block per distinct set of keys, naming every sheet that shares it.

    Workbooks commonly repeat the same columns across many sheets; listing
    each sheet's keys separately would just be that list over and over, so
    sheets with identical keys are grouped and the keys shown once.
    """
    groups: list[tuple[list[str], list[str]]] = []
    for sheet_name, sheet_keys in headers.items():
        for sheet_names, keys in groups:
            if keys == sheet_keys:
                sheet_names.append(sheet_name)
                break
        else:
            groups.append(([sheet_name], sheet_keys))

    blocks = []
    for sheet_names, keys in groups:
        lines = [", ".join(sheet_names) + ":"]
        lines.extend(f"  {key}" for key in keys)
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _write_text(text: str, output: Optional[Path]) -> None:
    """Print ``text``, or write it to ``output`` with the usual stderr note."""
    if output is None:
        click.echo(text)
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text + "\n", encoding="utf-8")
    console.success(f"Written to {output}.", threshold=0)


@data_cli.command("edit")
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@click.option(
    "--root",
    default=None,
    help="Dotted path to the records inside a JSON document, e.g. data.items.",
)
@click.option(
    "--from",
    "kind",
    type=click.Choice(list(readers.KINDS), case_sensitive=False),
    default=None,
    help="Input kind, when the suffix does not say.",
)
@click.option("--sheet", default=None, help="Excel sheet name (default: the active sheet).")
@click.option("--delimiter", default=None, help="CSV delimiter (default: sniffed from the file).")
@encoding_options
@click.option(
    "-c",
    "--column",
    "--rename",
    "renames",
    multiple=True,
    metavar="OLD=NEW",
    help="Rename a column, key or header (repeatable).",
)
@click.option("-i", "--interactive", "ask", is_flag=True, help="Ask for every name, one at a time.")
@click.option("--suggest", is_flag=True, help="Offer the snake_case spelling as each default.")
@click.option(
    "-o",
    "--output",
    type=click.Path(path_type=Path),
    help="Write a copy here instead of editing the file in place.",
)
@click.option("--no-backup", is_flag=True, help="Do not write FILE.bak before editing in place.")
@dry_run_option
@yes_option
def edit_command(
    path,
    root,
    kind,
    sheet,
    delimiter,
    encoding,
    errors,
    renames,
    ask,
    suggest,
    output,
    no_backup,
    dry_run,
    assume_yes,
) -> None:
    """Rename the titles, keys or column names of a file, in place.

    Only names change: values, types, row order and -- for a workbook --
    formulas and formatting are left exactly as they were. A copy is kept as
    FILE.bak unless --no-backup or --output is given.

    \b
    Examples:
      pydata edit sales.csv --rename "First Name=full_name"
      pydata edit api.json --root data.users -i
      pydata edit staff.xlsx --sheet Q1 -i --suggest -o staff-clean.xlsx
    """
    if str(path) == "-":
        raise DataError("edit needs a real file; it cannot read from stdin.")
    if not renames and not ask:
        raise DataError("Nothing to rename; pass --rename OLD=NEW or -i/--interactive.")
    if output is not None and output.resolve() == path.resolve():
        raise DataError("--output names the same file as the input; leave it off to edit in place.")

    source = _load(path, kind, root, sheet, delimiter, encoding, errors, False, None)
    names = tuple(source.columns)
    pairs = edit.parse_pairs(renames)

    if ask:
        root_node, columns = _analyze(source)
        presets = {edit.resolve(names, old): new for old, new in pairs}
        pairs = interactive.rename_columns(source, root_node, columns, names, presets, suggest)

    plan = edit.build(names, pairs)
    if not plan:
        console.info("Nothing to change.", threshold=0)
        return

    console.result(_change_table(plan))
    if dry_run:
        console.dry_run_notice(True)
        return

    destination = output or path
    if not _agreed(plan, destination, ask, assume_yes):
        raise DataError("Cancelled.")

    backup = writers.apply(
        plan,
        path,
        source.kind,
        target=output,
        sheet=sheet,
        delimiter=source.delimiter or ",",
        encoding=encoding,
        errors=errors,
        root=source.root,
        backup=not no_backup,
    )
    kept = f" (backup: {backup.name})" if backup else ""
    console.success(
        f"Renamed {console.plural(len(plan.renames), 'column')} in {destination}{kept}.",
        threshold=0,
    )


def _change_table(plan) -> str:
    """The old and new name of every column the plan touches."""
    rows = [
        {"column": item.index + 1, "old": item.old, "new": item.new} for item in plan.renames
    ]
    return tables.render_table(rows, ["column", "old", "new"])


def _agreed(plan, destination: Path, ask: bool, assume_yes: bool) -> bool:
    """Ask before writing; in interactive mode the user is already there."""
    if ask:
        return assume_yes or click.confirm("Go ahead?", default=True, err=True)
    question = f"Rename {console.plural(len(plan.renames), 'column')} in {destination}?"
    return console.confirm(question, assume_yes=assume_yes)


@data_cli.command()
@click.argument("path", type=click.Path(path_type=Path, allow_dash=True))
@source_options
@click.option("-t", "--table", "table_name", default=None, help="Name of the table to create.")
@click.option("--db", "db_path", type=click.Path(path_type=Path), help="SQLite file to write into.")
@click.option(
    "--sql",
    "sql_path",
    type=click.Path(path_type=Path, allow_dash=True),
    help="Write a .sql script instead of a database ('-' for stdout).",
)
@click.option(
    "--dialect",
    type=click.Choice(list(DIALECT_NAMES), case_sensitive=False),
    default="sqlite",
    show_default=True,
    help="SQL dialect for the generated script.",
)
@click.option("-c", "--column", "renames", multiple=True, metavar="OLD=NEW", help="Rename a column (repeatable).")
@click.option("-k", "--key", "keys", multiple=True, metavar="GLOB", help="Keep only the columns matching this glob (repeatable).")
@click.option("--pk", "primary_key", multiple=True, help="Primary-key column (repeat for a compound key).")
@click.option("--index", "indexes", multiple=True, metavar="COLS", help="Index on comma-separated columns (repeatable).")
@click.option("--unique-index", "unique_indexes", multiple=True, metavar="COLS", help="Unique index (repeatable).")
@click.option(
    "--if-exists",
    type=click.Choice(list(table_module.IF_EXISTS), case_sensitive=False),
    default="fail",
    show_default=True,
    help="What to do when the table is already there.",
)
@click.option(
    "--nested",
    type=click.Choice(list(table_module.NESTED), case_sensitive=False),
    default="json",
    show_default=True,
    help="Store nested values as jsonb or as text (PostgreSQL only).",
)
@click.option(
    "--batch",
    type=int,
    default=table_module.DEFAULT_BATCH,
    show_default=True,
    help="Rows per INSERT statement in a generated script.",
)
@click.option("-i", "--interactive", "ask", is_flag=True, help="Show a summary, then ask what to build.")
@click.option("-n", "--dry-run", is_flag=True, help="Print the script instead of writing anything.")
def sql(
    path,
    root,
    kind,
    sheet,
    delimiter,
    encoding,
    errors,
    raw_names,
    no_infer,
    limit,
    table_name,
    db_path,
    sql_path,
    dialect,
    renames,
    keys,
    primary_key,
    indexes,
    unique_indexes,
    if_exists,
    nested,
    batch,
    ask,
    dry_run,
) -> None:
    """Create a table from the data and insert it.

    With --db the table is created in a SQLite file. With --sql a script is
    written instead, in whichever --dialect you name; '--sql -' sends it to
    stdout, ready to pipe into psql or sqlite3.

    \b
    Examples:
      pydata sql sales.csv -t sales --db app.db
      pydata sql api.json -t users --pk id --index email --db app.db
      pydata sql api.json -t users -k id -k '*name*' --sql users.sql
      pydata sql api.json -i --db app.db
    """
    source = _load(path, kind, root, sheet, delimiter, encoding, errors, no_infer, limit)
    root_node = schema.infer(source.records, source.columns)
    columns = schema.columns_of(
        root_node, table_module.parse_renames(renames, raw_names), raw=raw_names
    )
    every_name = [column.name for column in columns]
    if keys:
        columns = select.select(root_node, columns, keys=keys)

    if db_path is not None and sql_path is not None:
        raise DataError("Use either --db or --sql, not both.")
    if dialect == "postgres" and db_path is not None:
        raise DataError("--db writes SQLite; for PostgreSQL use --sql to generate a script.")

    spec, columns = _spec(
        source, root_node, columns, table_name, primary_key, indexes,
        unique_indexes, if_exists, nested, batch, ask,
    )
    for note in spec.notes:
        console.info(note)
    kept = {column.name for column in columns}
    excluded = [name for name in every_name if name not in kept]
    table_module.validate(spec, columns, source.records, excluded=excluded)

    engine = dialects.get(dialect)
    if engine.name == "sqlite" and _explicit("nested"):
        console.warn(
            "SQLite has no JSON column type; --nested is ignored and nested values are TEXT."
        )
    if dry_run or sql_path is not None or db_path is None:
        script = emit.build(
            spec, columns, source.records, engine, origin=source.origin, root=source.root
        )
        _write_script(script, sql_path, dry_run)
        return

    written = sql_execute.write(db_path, spec, columns, source.records)
    console.success(
        f"Wrote {console.plural(written, 'row')} to {spec.name} in {db_path}.", threshold=0
    )


def _spec(
    source, root_node, columns, table_name, primary_key, indexes,
    unique_indexes, if_exists, nested, batch, ask,
):
    """Build the table spec and its columns, asking when --interactive.

    Only the interactive flow can narrow the columns further, so every other
    path hands back the ones it was given.
    """
    defaults = table_module.TableSpec(
        name=table_name or table_module.default_table_name(source.origin, source.root) or "",
        primary_key=tuple(primary_key),
        indexes=tuple(tuple(part.strip() for part in group.split(",") if part.strip()) for group in indexes),
        unique_indexes=tuple(
            tuple(part.strip() for part in group.split(",") if part.strip()) for group in unique_indexes
        ),
        if_exists=if_exists,
        nested=nested,
        batch=batch,
    )
    if ask:
        return interactive.choose(source, root_node, columns, defaults)
    if not table_name:
        raise DataError("A table name is required; pass -t/--table or use -i/--interactive.")
    spec = table_module.build_spec(
        name=table_name,
        primary_key=primary_key,
        indexes=indexes,
        unique_indexes=unique_indexes,
        if_exists=if_exists,
        nested=nested,
        batch=batch,
    )
    return spec, list(columns)


def _explicit(name: str) -> bool:
    """True when the user typed this option rather than taking its default."""
    ctx = click.get_current_context(silent=True)
    if ctx is None:
        return False
    source = ctx.get_parameter_source(name)
    return source is not None and source.name == "COMMANDLINE"


def _write_script(script: str, sql_path: Optional[Path], dry_run: bool) -> None:
    if sql_path is None or str(sql_path) == "-":
        click.echo(script, nl=False)
        return
    if dry_run:
        console.dry_run_notice(True)
        click.echo(script, nl=False)
        return
    sql_path.parent.mkdir(parents=True, exist_ok=True)
    sql_path.write_text(script, encoding="utf-8")
    console.success(f"SQL written to {sql_path}.", threshold=0)


def main() -> None:  # pragma: no cover - console-script entry point
    data_cli()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(data_cli())
