"""Convert Word ``.docx`` files to Markdown, keeping the comments.

Also available as ``toolbox docx2md``. Needs no optional dependency: the
reader is built on ``zipfile`` and ``xml.etree``, so this works on a bare
install and on Termux.

Comments are the reason this exists. Plenty of tools turn a Word file into
Markdown; they drop the review conversation on the floor. Here each comment
keeps a numbered marker at the text it was written about, with the thread
quoted under the paragraph or table that holds it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import click

from pytoolbox.core.options import CONTEXT_SETTINGS, quiet_option, version_option
from pytoolbox.docx.comments import load_comments
from pytoolbox.docx.document import items_of, parse_document
from pytoolbox.docx.inline import ImageRef
from pytoolbox.docx.markdown import RenderOptions, render
from pytoolbox.docx.notes import load_notes
from pytoolbox.docx.numbering import load_numbering
from pytoolbox.docx.package import open_docx
from pytoolbox.docx.styles import load_styles

#: Suffix for the directory holding a document's extracted images.
ASSETS_SUFFIX = ".assets"


class _OutputConflict(click.ClickException):
    """An output conflict must stop the batch before anything is written."""


def _render_document(
    source: Path, include_comments: bool, assets_dir: Optional[Path] = None,
) -> tuple[str, dict[Path, bytes]]:
    pkg = open_docx(source)
    numbering = load_numbering(pkg)
    blocks = parse_document(pkg, numbering, load_styles(pkg))
    comments = load_comments(pkg) if include_comments else {}
    notes = load_notes(pkg)

    assets = {}
    if assets_dir is not None:
        for part_name in _images_in(blocks):
            data = pkg.media(part_name)
            if data is None:
                continue
            target = assets_dir / Path(part_name).name
            if target in assets:
                raise _OutputConflict(f"{source}: multiple embedded images would write to {target}.")
            assets[target] = data
    options = RenderOptions(
        comments=include_comments,
        assets_dir=assets_dir.name if assets and assets_dir is not None else None,
    )
    return render(blocks, comments, notes=notes, options=options), assets


def _plan(
    source: Path, destination: Path, include_comments: bool, include_images: bool,
) -> dict[Path, bytes]:
    assets_dir = destination.parent / (destination.stem + ASSETS_SUFFIX) if include_images else None
    markdown, assets = _render_document(source, include_comments, assets_dir)
    if assets and assets_dir is not None and assets_dir.is_symlink():
        raise _OutputConflict(f"Refusing to extract images into a symbolic link: {assets_dir}")
    if destination in assets:
        raise _OutputConflict(f"Markdown and an embedded image would write to {destination}.")
    return {destination: markdown.encode("utf-8"), **assets}


def _preflight(
    plans: list[dict[Path, bytes]], sources: tuple[Path, ...], overwrite: bool,
) -> None:
    try:
        protected = {path.resolve() for path in sources}
        source_ids = {(stat.st_dev, stat.st_ino) for path in sources if (stat := path.stat()).st_ino}
        destinations: set[Path] = set()
        for files in plans:
            for path in files:
                resolved = path.resolve()
                if resolved in protected:
                    raise click.ClickException(f"Refusing to replace an input file: {path}")
                if resolved in destinations:
                    raise click.ClickException(f"Multiple outputs would write to {path}. Choose distinct output paths.")
                destinations.add(resolved)
                if path.is_symlink():
                    raise click.ClickException(f"Refusing to write to a symbolic link: {path}")
                if path.exists():
                    if not path.is_file():
                        raise click.ClickException(f"Output is not a regular file: {path}")
                    stat = path.stat()
                    if (stat.st_dev, stat.st_ino) in source_ids:
                        raise click.ClickException(f"Refusing to replace a hard link to an input file: {path}")
                    if not overwrite:
                        raise click.ClickException(f"Output already exists: {path}. Use --overwrite to replace it.")

        for path in destinations:
            for parent in path.parents:
                if parent in destinations or (parent.exists() and not parent.is_dir()):
                    raise click.ClickException(f"Output parent is not an available directory: {parent}")
    except (OSError, RuntimeError) as exc:
        raise click.ClickException(f"Cannot check output paths: {exc}") from exc


def _write_outputs(files: dict[Path, bytes], overwrite: bool) -> list[Path]:
    for path, data in files.items():
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("wb" if overwrite else "xb") as handle:
                handle.write(data)
        except OSError as exc:
            raise click.ClickException(f"Cannot write {path}: {exc}") from exc
    return list(files)


def convert(
    source: Path,
    destination: Path,
    include_comments: bool = True,
    include_images: bool = True,
    *,
    overwrite: bool = False,
) -> list[Path]:
    """Convert one document, returning every path written."""
    files = _plan(source, destination, include_comments, include_images)
    _preflight([files], (source,), overwrite)
    return _write_outputs(files, overwrite)


def _images_in(blocks) -> list[str]:
    """Part names of every image referenced by the document, without repeats."""
    found: list[str] = []
    for block in blocks:
        for item in items_of(block):
            if isinstance(item, ImageRef) and item.part_name not in found:
                found.append(item.part_name)
    return found


def _destination(source: Path, output: Optional[Path], output_dir: Optional[Path]) -> Path:
    if output is not None:
        return output
    if output_dir is not None:
        return output_dir / (source.stem + ".md")
    return source.with_suffix(".md")


@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument(
    "files",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path),
)
@click.option(
    "-o",
    "--output",
    type=click.Path(dir_okay=False, writable=True, path_type=Path),
    help="Output Markdown path. Only valid with a single input file; "
    "otherwise each <input>.docx is written as <input>.md.",
)
@click.option(
    "-d",
    "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Write the Markdown into this directory instead of beside the inputs.",
)
@click.option(
    "--comments/--no-comments",
    default=True,
    show_default=True,
    help="Include comments, anchored to the text they annotate.",
)
@click.option(
    "--images/--no-images",
    default=True,
    show_default=True,
    help="Extract embedded images into <output>.assets and link them.",
)
@click.option("--stdout", "to_stdout", is_flag=True, help="Print one document as Markdown, omitting images.")
@click.option("--overwrite", is_flag=True, help="Allow replacing existing Markdown and extracted images.")
@quiet_option
@version_option
def docx2md_cli(
    files: tuple[Path, ...],
    output: Optional[Path],
    output_dir: Optional[Path],
    comments: bool,
    images: bool,
    to_stdout: bool,
    overwrite: bool,
    quiet: bool,
) -> None:
    """Convert Word documents to Markdown, comments and all.

    \b
    Examples:
      pydocx2md report.docx                 # writes report.md
      pydocx2md a.docx b.docx -d ./md       # one .md per input
      pydocx2md spec.docx --no-comments     # body only
      pydocx2md spec.docx -o notes.md
      pydocx2md spec.docx --stdout         # text and comments, no image files
    """
    if to_stdout:
        if len(files) != 1 or output is not None or output_dir is not None or overwrite:
            raise click.UsageError("--stdout needs one input and cannot be combined with -o, -d, or --overwrite.")
        markdown, _ = _render_document(files[0], comments)
        click.echo(markdown.encode("utf-8"), nl=False)
        return
    if output is not None and len(files) > 1:
        raise click.UsageError("-o/--output takes a single input file; use -d/--output-dir instead.")

    failures = 0
    plans = []
    for source in files:
        destination = _destination(source, output, output_dir)
        try:
            planned = _plan(source, destination, comments, images)
        except _OutputConflict:
            raise
        except click.ClickException as exc:
            # One unreadable input should not abandon the rest of the batch.
            failures += 1
            click.secho(f"error: {exc.format_message()}", fg="red", err=True)
            continue
        plans.append((source, planned))

    # Check every destination before writing, including collisions between
    # documents with the same basename or an existing extracted image.
    _preflight([planned for _, planned in plans], files, overwrite)
    for source, planned in plans:
        written = _write_outputs(planned, overwrite)
        if not quiet:
            click.echo(f"  {source} -> {written[0]}")
            for extra in written[1:]:
                click.echo(f"    + {extra}")

    if failures:
        raise click.exceptions.Exit(1)


if __name__ == "__main__":  # pragma: no cover
    docx2md_cli()
