#!/usr/bin/env python3
"""Convert Markdown files to document.PDF using fpdf2 and DejaVu/Vazir fonts.

Exposes the ``pymd2pdf`` console script (see ``pymd2pdf --help``).

Supports: headings, bold, italic, strikethrough, links, inline code, code
blocks, tables, bullet/numbered/task lists, blockquotes, horizontal rules,
nested lists, images and Mermaid diagrams. Persian/Arabic text is shaped and
rendered right-to-left when a Vazir/Vazirmatn face and the RTL extras are
present.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import click

from pytoolbox.core.options import CONTEXT_SETTINGS, version_option
from pytoolbox.mdpdf import document, fonts, media, render, shaping, state, tables

#: Page geometry presets accepted by ``--page-size``.
PAGE_SIZES = ("a3", "a4", "a5", "letter", "legal")


# ═══════════════════════════════════════════════════════════════════
# Parsing and rendering
# ═══════════════════════════════════════════════════════════════════

#: A fenced code block's opening/closing marker, and the language tag on
#: the opening one. Matched against the stripped line, so an indented fence
#: (e.g. inside a blockquote-less nested context) is still recognised.
_FENCE_RE = re.compile(r'^```\s*(\S*)')
#: A table's separator/rule row, e.g. ``|---|:--:|``.
_TABLE_SEP_RE = re.compile(r'^[\s|:-]+$')
_HR_RE = re.compile(r'^---+\s*$')
_HEADING_RE = re.compile(r'^(#{1,6})\s+(.*)')
#: A whole-line HTML heading, ``<h3 style="text-align: center;">text</h3>``:
#: level, attribute string, inner text.
_HTML_HEADING_RE = re.compile(r'^\s*<h([1-6])(\s[^>]*)?>(.*?)</h\1>\s*$', re.I | re.S)
_ALIGN_RE = re.compile(r'(?:text-align\s*:|\balign\s*=)\s*["\']?\s*(left|right|center)', re.I)
_ALIGN_CODES = {"left": "L", "right": "R", "center": "C"}
_ORDERED_RE = re.compile(r'^(\s*)(\d+)\.\s+(.*)')
_BULLET_RE = re.compile(r'^(\s*)[-*+]\s+(.*)')


def parse_html_heading(line: str):
    """``(level, text, align)`` for a whole-line ``<hN ...>text</hN>``, else ``None``.

    ``align`` is ``"L"``/``"R"``/``"C"`` from a ``text-align`` style or
    ``align`` attribute, or ``None`` when the heading does not set one.
    """
    m = _HTML_HEADING_RE.match(line)
    if not m:
        return None
    align = _ALIGN_RE.search(m.group(2) or "")
    return int(m.group(1)), m.group(3).strip(), _ALIGN_CODES[align.group(1).lower()] if align else None


def _extract_title(lines):
    """Return the first H1 text, or empty string."""
    for ln in lines:
        m = re.match(r'^#\s+(.*)', ln)
        if m:
            return render.strip_md(m.group(1))
    return ""


def _wrap_title_words(pdf, title: str) -> list[str]:
    """Split a long title into lines that fit the page width."""
    words = title.split()
    chunk: list[str] = []
    chunks: list[str] = []
    for word in words:
        chunk.append(word)
        if pdf.get_string_width(" ".join(chunk)) > 140:
            chunks.append(" ".join(chunk[:-1]))
            chunk = [word]
    chunks.append(" ".join(chunk))
    return chunks


def _add_title_page(pdf, title: str) -> None:
    pdf.add_page()
    pdf.ln(40)
    pdf.set_text_color(*document.CLR_HEADING)
    if shaping.is_rtl(title) and pdf.has_persian:
        pdf.set_font(fonts.FONT_FA, "B", 24)
        for line in shaping.shape_rtl_lines(pdf, title, 140):
            pdf.cell(0, 14, line, align="C", new_x="LMARGIN", new_y="NEXT")
        return
    pdf.set_font(fonts.FONT_SANS, "B", 24)
    for chunk in _wrap_title_words(pdf, title):
        pdf.cell(0, 14, chunk, align="C", new_x="LMARGIN", new_y="NEXT")


class _Renderer:
    """Draws Markdown ``lines`` onto ``pdf``, one block at a time.

    Flat and line-oriented, like the source format it reads: no recursive
    block content (a blockquote's lines are not themselves re-parsed for
    nested markdown), matching ``add_blockquote`` and friends in
    :mod:`pytoolbox.mdpdf.render`, which each take already-resolved text.
    """

    def __init__(self, pdf, lines: list[str], md_path: Path, table_text: str = "auto") -> None:
        self.pdf = pdf
        self.table_text = table_text
        self.lines = lines
        self.md_path = md_path
        self._in_code = False
        self._code_lines: list[str] = []
        self._code_lang = ""
        self._list_indent: Optional[int] = None
        self._in_table = False
        self._table_header: list[str] = []
        self._table_rows: list[list[str]] = []

    def run(self) -> None:
        index = 0
        while index < len(self.lines):
            line = self.lines[index]
            list_indent = self._list_indent
            if line.strip() and not (_ORDERED_RE.match(line) or _BULLET_RE.match(line)):
                # Any other block ends the list; only an indented plain line,
                # handled below, carries on the item it follows.
                self._list_indent = None

            consumed = self._code_fence(index)
            if consumed is not None:
                index = consumed
                continue

            consumed = self._table_row(index)
            if consumed is not None:
                index = consumed
                continue
            self._flush_table()

            if _HR_RE.match(line.strip()):
                render.add_hr(self.pdf)
                index += 1
                continue

            heading = _HEADING_RE.match(line)
            if heading:
                render.add_heading(self.pdf, len(heading.group(1)), heading.group(2))
                index += 1
                continue

            html_heading = parse_html_heading(line)
            if html_heading:
                level, text, align = html_heading
                render.add_heading(self.pdf, level, text, align=align)
                index += 1
                continue

            ordered = _ORDERED_RE.match(line)
            if ordered:
                indent, number, text = ordered.groups()
                render.add_list_item(self.pdf, f"  {number}. ", text, len(indent))
                self._list_indent = len(indent)
                index += 1
                continue

            if line.lstrip().startswith('>'):
                index = self._blockquote(index)
                continue

            bullet = _BULLET_RE.match(line)
            if bullet:
                self._bullet_item(bullet)
                index += 1
                continue

            image = media.IMG_RE.match(line.strip())
            if image:
                media.add_image(self.pdf, image.group(2), image.group(1), self.md_path.parent)
                index += 1
                continue

            if line.strip() == '':
                self.pdf.ln(3)
                index += 1
                continue

            if list_indent is not None and len(line) - len(line.lstrip()) > list_indent:
                # A continuation of the list item above: same indent as the
                # item, no marker, so it lines up with the item's own lines.
                self._list_indent = list_indent
                render.add_list_item(self.pdf, "", line, list_indent)
            else:
                render.add_paragraph(self.pdf, line)
            index += 1

        self._flush_table()

    # ── one block per method ────────────────────────────────────

    def _code_fence(self, index: int) -> Optional[int]:
        """Open/close a fenced block, or absorb one of its lines. ``None`` if not one."""
        line = self.lines[index]
        fence = _FENCE_RE.match(line.strip())
        if fence:
            if self._in_code:
                if self._code_lang == 'mermaid':
                    media.add_mermaid(self.pdf, self._code_lines)
                else:
                    render.add_code_block(self.pdf, self._code_lines, self._code_lang)
                self._code_lines, self._in_code, self._code_lang = [], False, ""
            else:
                self._flush_table()
                self._in_code, self._code_lang = True, fence.group(1).lower()
            return index + 1
        if self._in_code:
            self._code_lines.append(line)
            return index + 1
        return None

    def _table_row(self, index: int) -> Optional[int]:
        """Consume one header/separator/data row. ``None`` to fall through.

        Falls through (rather than starting a table) when a ``|``-led line's
        next line is not a valid separator row -- it is then read as whatever
        other block it turns out to be, typically a paragraph.
        """
        line = self.lines[index]
        if not ('|' in line and line.strip().startswith('|')):
            return None
        cells = tables.parse_table_row(line)
        if not self._in_table:
            if index + 1 < len(self.lines) and _TABLE_SEP_RE.match(self.lines[index + 1]):
                self._in_table, self._table_header = True, cells
                return index + 2
            return None
        if _TABLE_SEP_RE.match(line):
            return index + 1
        self._table_rows.append(cells)
        if index + 1 >= len(self.lines) or not self.lines[index + 1].strip().startswith('|'):
            self._flush_table()
        return index + 1

    def _flush_table(self) -> None:
        if self._in_table:
            tables.add_table(self.pdf, self._table_header, self._table_rows, self.table_text)
            self._in_table, self._table_header, self._table_rows = False, [], []

    def _blockquote(self, index: int) -> int:
        quote_lines = []
        while index < len(self.lines) and self.lines[index].lstrip().startswith('>'):
            quote_lines.append(re.sub(r'^\s*>\s?', '', self.lines[index]))
            index += 1
        render.add_blockquote(self.pdf, quote_lines)
        return index

    def _bullet_item(self, match: re.Match) -> None:
        indent = len(match.group(1))
        body = match.group(2)
        self._list_indent = indent
        task = render.TASK_RE.match(body)
        if task:
            marker = "  [x] " if task.group(1).lower() == "x" else "  [ ] "
            render.add_list_item(self.pdf, marker, task.group(2), indent)
        else:
            render.add_list_item(self.pdf, f"  {render.bullet_char(indent)} ", body, indent)


def convert(
    md_path,
    pdf_path,
    page_size="A4",
    orientation="P",
    margin=20,
    font_size=None,
    title_page=True,
    quiet=False,
    table_text="auto",
):
    """Render one Markdown file to a document.PDF.

    ``font_size`` scales body text by rebinding the module-level ``state.BODY_SIZE``;
    the block renderers read that constant directly, and threading an explicit
    size through every one of them would add a parameter to a dozen functions
    for one rarely-changed knob.
    """
    original_body_size = state.BODY_SIZE
    if font_size:
        state.BODY_SIZE = font_size

    md_path = Path(md_path)
    # The document.PDF is built first because loading its faces is what determines
    # which characters can be drawn, and hence which ones shaping.substitute_glyphs
    # has to replace with text stand-ins.
    pdf = document.PDF(orientation=orientation, unit="mm", format=page_size)
    md_text = shaping.substitute_glyphs(md_path.read_text(encoding="utf-8"))
    lines = md_text.split('\n')
    title = _extract_title(lines) if title_page else ""
    pdf.set_doc_title(title)
    pdf.alias_nb_pages()
    pdf.set_auto_page_break(auto=True, margin=margin)
    pdf.set_margins(margin, margin, margin)
    pdf.set_title(title or md_path.stem)
    # Document-wide base direction: a block with no RTL characters of its own
    # (e.g. an English-only list item in an otherwise-Persian list) still
    # follows this instead of snapping to LTR mid-list. See render.use_rtl_layout.
    rtl_chars = len(shaping.RTL_RE.findall(md_text))
    latin_chars = len(re.findall(r'[A-Za-z]', md_text))
    pdf.doc_is_rtl = rtl_chars > latin_chars

    if title:
        _add_title_page(pdf, title)

    pdf.add_page()
    _Renderer(pdf, lines, md_path, table_text).run()

    try:
        pdf.output(str(pdf_path))
    finally:
        state.BODY_SIZE = original_body_size
    if not quiet:
        print(f"  {md_path} -> {pdf_path}")


# ═══════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════

@click.command(context_settings=CONTEXT_SETTINGS)
@click.argument(
    "files",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path),
)
@click.option(
    "-o", "--output",
    type=click.Path(dir_okay=False, writable=True, path_type=Path),
    help="Output document.PDF path. Only valid with a single input file; "
         "otherwise each <input>.md is written as <input>.pdf.",
)
@click.option(
    "-d", "--output-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Write the PDFs into this directory instead of beside the inputs.",
)
@click.option(
    "--page-size",
    type=click.Choice(PAGE_SIZES, case_sensitive=False),
    default="a4",
    show_default=True,
    help="Paper size.",
)
@click.option(
    "--landscape", is_flag=True, help="Use landscape orientation instead of portrait."
)
@click.option(
    "--margin",
    type=click.FloatRange(5, 60),
    default=20,
    show_default=True,
    help="Page margin in millimetres.",
)
@click.option(
    "--font-size",
    type=click.FloatRange(4, 24),
    default=None,
    help=f"Body text size in points (default: {state.BODY_SIZE}).",
)
@click.option(
    "--fallback-font",
    multiple=True,
    type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path),
    help="Extra TTF/OTF to draw glyphs the main fonts lack (repeatable). "
         "Tried before the auto-detected symbol font. Colour-bitmap emoji "
         "fonts (e.g. NotoColorEmoji) cannot be used.",
)
@click.option(
    "--table-text",
    type=click.Choice(["auto", "ltr", "rtl", "center"], case_sensitive=False),
    default="auto",
    show_default=True,
    help="Text inside table cells: left-to-right (left-aligned), right-to-left "
         "(right-aligned, columns mirrored) or centered.",
)
@click.option("--no-title-page", is_flag=True, help="Skip the generated cover page.")
@click.option(
    "--offline",
    is_flag=True,
    help="Never use the network: skip remote images and the mermaid.ink fallback.",
)
@click.option("-q", "--quiet", is_flag=True, help="Do not print the output paths.")
@version_option
def pymd2pdf_cli(
    files: tuple[Path, ...],
    output: Path | None,
    output_dir: Path | None,
    page_size: str,
    landscape: bool,
    margin: float,
    font_size: float | None,
    fallback_font: tuple[Path, ...],
    table_text: str,
    no_title_page: bool,
    offline: bool,
    quiet: bool,
):
    """Convert Markdown file(s) to document.PDF.

    \b
    Supports headings, bold, italic, strikethrough, links, inline code, code
    blocks, tables, bullet and numbered lists, task lists, blockquotes,
    horizontal rules, nested lists, images and Mermaid diagrams.
    Persian/Arabic text is shaped and rendered right-to-left when the optional
    deps and a Vazir/Vazirmatn font are available.

    \b
    Examples:
      pymd2pdf README.md                     # writes README.pdf
      pymd2pdf doc.md -o report.pdf          # writes report.pdf
      pymd2pdf a.md b.md c.md                # writes a.pdf, b.pdf, c.pdf
      pymd2pdf *.md -d ./pdfs --page-size a5
      pymd2pdf notes.md --no-title-page --font-size 11 --offline
      pymd2pdf report.md --table-text center

    \b
    ── Fonts ──────────────────────────────────────────────────────────
    DejaVu (REQUIRED) — installed at a system font path:
      Debian/Ubuntu : sudo apt-get install fonts-dejavu-core
      Fedora/RHEL   : sudo dnf install dejavu-sans-fonts dejavu-sans-mono-fonts
      Arch          : sudo pacman -S ttf-dejavu
      Termux        : pkg install fontconfig-utils ttf-dejavu
      macOS (brew)  : brew install --cask font-dejavu

    \b
    Vazirmatn or Vazir (OPTIONAL, for Persian/Arabic) — download from
    https://github.com/rastikerdar/vazirmatn and drop the TTFs in one of:
      ~/.local/share/fonts
      ~/.termux/fonts          (Termux)
      $PREFIX/share/fonts      (Termux)
      /usr/share/fonts/truetype/vazir
    Run `fc-cache -f` afterwards on Linux.

    \b
    ── Missing glyphs ─────────────────────────────────────────────────
    Characters the main face cannot draw (symbols, arrows, emoji in a
    Persian document) are taken from DejaVu and then from a symbol font
    if one is installed — Symbola gives the widest coverage:
      Debian/Ubuntu : sudo apt-get install fonts-symbola
      Fedora/RHEL   : sudo dnf install gdouros-symbola-fonts
      Arch          : sudo pacman -S ttf-symbola
    Point at any other face with --fallback-font FILE (repeatable).
    Colour emoji fonts (NotoColorEmoji and friends) store bitmaps rather
    than outlines and cannot be embedded. Whatever no installed face can
    draw degrades to a text stand-in (✅ -> ✓, → -> ->); colour-coded
    status emoji always become ● ◐ ○, since a one-colour document.PDF would render
    🟢 and 🔴 as the same black disc.

    \b
    ── Images ─────────────────────────────────────────────────────────
    Standalone ``![alt](path)`` lines are embedded, scaled to fit the
    page. ``path`` may be a local file (relative to the Markdown file)
    or an http(s) URL.

    \b
    ── Mermaid diagrams ────────────────────────────────────────────────
    ```` ```mermaid ```` fenced blocks are rendered to an image using, in
    order: a local mermaid-cli (`mmdc`) install, then the mermaid.ink web
    API. If neither is available the raw diagram source is shown as a
    code block instead. For offline rendering:
      npm install -g @mermaid-js/mermaid-cli

    \b
    ── Python dependencies ────────────────────────────────────────────
    Required : fpdf2, requests, Pillow
    Persian  : arabic-reshaper, python-bidi
                 python -m pip install '.[rtl]'
                 # or: pip install arabic-reshaper python-bidi
    """

    if output and len(files) > 1:
        raise click.UsageError("-o/--output can only be used with a single input file.")
    if output and output_dir:
        raise click.UsageError("Use either -o/--output or -d/--output-dir, not both.")

    state.offline = offline
    state.extra_fallback_fonts = fallback_font
    if output_dir:
        output_dir.mkdir(parents=True, exist_ok=True)

    for md_path in files:
        if output:
            out = output
        elif output_dir:
            out = output_dir / md_path.with_suffix(".pdf").name
        else:
            out = md_path.with_suffix(".pdf")
        convert(
            md_path,
            out,
            page_size=page_size.upper(),
            orientation="L" if landscape else "P",
            margin=margin,
            font_size=font_size,
            title_page=not no_title_page,
            quiet=quiet,
            table_text=table_text.lower(),
        )


if __name__ == "__main__":  # pragma: no cover
    pymd2pdf_cli()
