# `pydocx2md` — Word to Markdown, with comments

Also available as `toolbox docx2md`. Needs no extra: the reader is built on
`zipfile` and `xml.etree`, so it works on a bare install and on Termux.

```shell
pydocx2md report.docx                 # writes report.md
pydocx2md spec.docx -o notes.md
pydocx2md a.docx b.docx -d ./md       # one .md per input
pydocx2md spec.docx --no-comments     # body only
pydocx2md scan.docx --no-images -q
pydocx2md reviewed.docx --stdout     # Markdown and comments only
```

Plenty of tools turn a Word file into Markdown. This one keeps the review
conversation: every comment gets a numbered marker at the text it was written
about, and the thread is quoted under the paragraph or table that holds it.

## Unattended conversion

`--stdout` takes one input and prints only Markdown, including comments
unless `--no-comments` is set. Embedded images are omitted, including their
links. This mode does not write any files and cannot be combined with
`--output`, `--output-dir`, or `--overwrite`.

For file output, existing Markdown and extracted images are protected.
Choose a new destination or opt in with `--overwrite`. Output collisions
are checked before the batch writes anything. Symbolic links at output file
paths and output paths pointing to an input are refused.

## Comments

```markdown
| Feature              | Status  |
| -------------------- | ------- |
| Offline mode **[1]** | Planned |
| SQLite store **[2]** | Done    |

> **[1]** Sara Ahmadi · 2026-03-14
> Is offline mode in scope for v1?
>
> > **[1.1]** Mohammad · 2026-03-15
> > Yes, hard requirement for Termux.
>
> **[2]** Ali Rezaei · 2026-03-16 (resolved)
> Why not Postgres here?
```

- Comments are numbered **in document order**. Word's own comment ids are
  arbitrary and are not shown.
- The marker goes **after** the commented text, where it cannot break emphasis
  or a table row.
- Bodies follow the block that holds the anchor — after the paragraph, or after
  the whole table for a comment on a cell, since Markdown cannot put a
  blockquote inside one.
- Replies nest as `[1.1]` and never take a top-level number, so a marker in the
  text always names a thread. Threading comes from `commentsExtended.xml`;
  documents without that part have flat comments, which is normal.
- Comments marked done in Word are labelled `(resolved)`.

## What is supported

| Word | Markdown |
| --- | --- |
| Heading 1–6 | `#`–`######` |
| Bold, italic, strikethrough | `**`, `*`, `~~` |
| Monospace fonts (Consolas, Courier New, …) | `` `code` `` |
| Hyperlink | `[text](url)` |
| Bullet and numbered lists, nested | `- ` / `1. `, indented per level |
| Table | Pipe table |
| Embedded image | `![alt](<name>.assets/imageN.png)` |
| Equation | LaTeX in `$…$`, or `$$…$$` on its own lines |
| Symbol-font glyph (Wingdings, Symbol) | The Unicode character — `☑`, `✓`, `β` |
| Footnote and endnote | `[^n]`, defined at the end |
| Comment | Numbered marker plus a quoted thread |
| Tracked insertion | Kept |
| Tracked deletion | Dropped |

Headings are matched on the style **id**, not its display name, so a document
written in a localised Word still converts. A style that names no built-in
heading is read from the outline level it sets, which is how a document
written with its own chapter styles keeps its structure; because Word numbers
those headings through the same machinery a list uses, an outline level makes
a heading even when the style also carries numbering. Persian and Arabic text passes
through untouched — Markdown is plain text, so none of the reshaping
`pymd2pdf` needs applies here.

### Headings a document never styled

Some documents are written without a single heading style: the title is simply
set bigger. A short line that is **bold throughout**, set at one size, and at
least 15% larger than the body text becomes a heading, with one level per
distinct size, largest first. The body size is the one most of the document's
characters use, and sizes are read the way Word reads them: from the run, else
the paragraph's style, else the document's defaults.

Only the lines that are plainly titles qualify, and each test fails towards
plain text. A line over 120 characters, one that is large but not bold, one
that is bold at the body size, and anything inside a table (where a bold,
larger line is a column heading the table already marks) stays a paragraph.
The heading drops the bold markers its text had, since the `#` already says it.

A list is recognised whether the paragraph carries the numbering itself — what
Word writes for the toolbar buttons — or takes it from its style, as the
built-in *List Bullet* and *List Number* do. Styles are followed up their
`basedOn` chain, so a house style built on `Heading2` is a heading and one
built on a list style is a list.

A tick in a Word form is not text: it is a glyph named by font and code point,
which is why converters tend to drop it and leave a column of blank cells.
Wingdings and Symbol are mapped to their Unicode equivalents, so a ticked box
converts as `☑` and a Symbol beta as `β`; a glyph from any other font falls
back to the plain character at that code point.

## Pages and links

Markdown has no pages, so what only a page needed is left out:

- A page or column break inside a paragraph is a space, not a line break, so it
  cannot split a heading in two. A line break still is one.
- The page numbers of a table of contents -- the results of `PAGEREF`, `PAGE`,
  `NUMPAGES` and `SECTIONPAGES` fields -- are dropped, so an entry reads
  `[Scope](#scope)` and not `[Scope 4](#_Toc229559997)`. The result of any other
  field is kept.
- A link to a Word bookmark such as `_Toc229559997` points at the heading that
  carries the bookmark, by the anchor `pymd2html` gives that heading
  (`#scope`, `#scope-2` for a repeat). A link whose bookmark is not on a
  heading has nowhere to go and keeps its text only.
- A picture anchored in a heading is a flourish laid under it, not part of what
  it says, and is dropped. A picture set in the line of text stays.
- Bold or italic text with a link in the middle is one stretch and gets one pair
  of markers: `**see ([my.tax.gov.ir](http://my.tax.gov.ir))**`.

## Equations

Word's equations are Office MathML, which Markdown has no notion of, so they
are written as LaTeX between dollars — `$…$` inside a sentence, and `$$…$$` on
lines of its own for one Word centres on its own line:

```markdown
$$
T_{B}(t) = T_{B,0} × D(λ, t, A_{B})
$$
```

Fractions, radicals, sub- and superscripts, brackets, n-ary operators (`∑`,
`∫`, …), accents, over- and underlines, function names, matrices and equation
arrays are translated. Anything else falls back to the text inside it: a poor
equation, but never a missing one.

## Options

| Option | Meaning |
| --- | --- |
| `-o, --output` | Output path. Single input only |
| `-d, --output-dir` | Write outputs into this directory |
| `--comments / --no-comments` | Include comments. On by default |
| `--images / --no-images` | Extract images to `<name>.assets/`. On by default |
| `-q, --quiet` | Do not print output paths |
| `-h, --help`, `-V, --version` | As everywhere else |

Several inputs each produce their own `.md`; one unreadable file is reported on
stderr and the rest still convert, with a non-zero exit code at the end.

## Limits

- **Merged cells** cannot be expressed in Markdown. A horizontal merge becomes
  empty continuation cells and a vertical merge repeats blank.
- **Multi-paragraph cells** join with `<br>`, since a pipe table row is one line.
  A list in a cell keeps its markers, one item to a line: `1. one<br>2. two`.
- **Floating pictures outside headings are kept.** A picture anchored behind the
  text of an ordinary paragraph is written where it is anchored, whether or not
  it decorates anything.
- **Size is the only sign of an unstyled heading.** A title set bigger but not
  bold, or bold at the same size as the body, is not guessed at.
- Colours, fonts, headers and footers, text boxes and charts are dropped.
- **Unicode in equations** is passed through as-is (`λ`, `×`). KaTeX, MathJax
  and Typst render it; a plain LaTeX toolchain needs `unicode-math`.
- Tracked deletions are accepted silently. There is no flag to review them; use
  Word for that.

## Errors

| Message | Meaning |
| --- | --- |
| `is a Word 97-2003 .doc` | The old binary format. Convert first: `libreoffice --headless --convert-to docx <file>` |
| `is password-protected` | Remove the password in Word |
| `is not a Word .docx file` | Not a zip, or no `word/document.xml` inside |
