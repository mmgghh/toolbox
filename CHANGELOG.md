# Changelog

All notable changes to this project are documented here.
This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Changed

- `pytime auto watch` on X11 now reads `WM_CLASS` via `xprop` when the
  installed `xdotool` lacks `getwindowclassname` (for example 3.20160805),
  instead of recording every window as `Unknown` with no project.
- Word-to-Markdown conversion now refuses to replace existing Markdown or
  image assets unless `--overwrite` is explicit. Check batch destinations
  before writing.
- Optional-dependency hints point to extras in the Toolbox source checkout,
  not the unrelated PyPI package named `pytoolbox`.
- Preserve the generated help option's name in the catalog on Click 8.5.
- Fix `pytime auto shell-init bash` title hooks naming another `PROMPT_COMMAND`
  entry (such as a project tool's prompt hook) instead of the command being run.

### Added

- **`pyssh sync --two-way`** compares both directories first, copies newer files
  in either direction, leaves equal-timestamp conflicts untouched, and lists
  one-sided files so you can copy, delete or skip them (`--missing ask|copy|delete|skip`,
  with per-file prompts by default). `--dry-run` prints the full plan without
  prompting or changing anything. Sync targets now accept
  `[user[:password]@]host[:port]:path` as well as `~/.ssh/config` host names
  like `host:/path`; omitting `-p/--ssh-port` honors the config's `Port` instead
  of forcing 22.

- **`pytime auto` entries now carry a two-axis taxonomy: a window `kind`
  (`editor`, `terminal`, `browser`, `app`) and a rich `category`
  (`development`, `ai`, `documents`, `communication`, `media`, `system`,
  `browsing`, `other`, or a custom lowercase slug).** Editors and terminals
  default to `development`, unmatched browsers to `browsing`, and desktop apps
  to `other`; catalog apps and sites carry their own categories, and Claude
  Code, OpenCode and Codex terminal sessions are detected as `ai`. Detection
  fixes cover dirty title markers, bare app and `New Tab` titles (left blank
  instead of producing bogus project/detail/ext values), Jira keys without the
  word "Jira", and single-segment GitLab titles. `shell-init` also exports
  `OPENCODE_DISABLE_TERMINAL_TITLE=1`; terminal wrapper anomalies remain
  follow-up work.

  `auto report`, `delete` and `today` now expose both axes: `--kind` filters
  the four kinds, `--category` accepts built-in or custom slugs,
  `-g kind -g category` groups by either axis, `today` adds a category table,
  and JSON output plus `auto status`/`auto probe` include `kind` and
  `category`. `~/.pytime/rules.json` gains `app_categories` and the site
  object form `{"project": ..., "category": ...}` (existing plain-string
  `sites` still load as `browsing`), with invalid category slugs reported as
  rules errors. Existing databases migrate automatically on connection: `kind`
  is backfilled from the legacy column and rich categories are recovered from
  stored app/project data without changing ids, timestamps, open entries or
  manual entries.

- **`pystr normalize-fa`** converts Arabic letters and Arabic-Indic digits to
  their Persian forms in a string, stdin, or a file, leaving punctuation and
  other text untouched. Both categories are converted by default;
  `--only-letters` and `--only-digits` restrict the conversion, and `--inplace`
  rewrites an input file.
- `toolbox schema COMMAND...` returns one command or group's metadata; use
  `--compact` to keep it on one line. The full catalog is still available.
- `toolbox docx2md --stdout` emits one document as Markdown without writing
  files or extracting images.
- A Toolbox Local skill for document review, local data, and calendar dates.

- `toolbox schema` prints a versioned JSON catalog of Click commands, aliases,
  arguments and options, including entries whose optional modules cannot load.
- `toolbox doctor`, `toolbox where`, `toolbox calc`, `toolbox data tree` and
  `toolbox data count` accept `--json` for machine-readable results.
  `pycalc` and `pydata` expose the same flags in their standalone commands.

- **`pydocx2md` reads a heading from its size when the document styled none.**
  A document written without heading styles still shows its structure the one
  way left: the title is bigger. A short line (up to 120 characters) that is
  bold throughout, set at one size and at least 15% larger than the body text
  becomes a heading, one level per distinct size, largest first. Sizes are
  resolved as Word does -- run, paragraph style, default paragraph style,
  document defaults -- and the body size is the one most characters use. Lines
  in a table never qualify, and the heading does not repeat the bold markers
  its text had.

- **`pymd2pdf` draws inline code in right-to-left text as boxed monospace.**
  `` `code` `` in a Persian/Arabic heading, paragraph, list item or blockquote
  is now a monospace run on a light rounded box, as in Typora and the HTML
  output, instead of plain text with the backticks dropped. A span holding only
  combining marks (a lone diacritic) sits centred in a box of its own. Spans
  are laid out as units, so they wrap with the line and `*args` or
  `snake_case` inside them are no longer mistaken for emphasis. Spans follow
  CommonMark's backtick rules, so ``` `` ` `` ``` is a boxed literal backtick.

- **`--table-text auto|ltr|rtl|center` for `pymd2pdf` and `pymd2html`.** Sets how
  text sits inside table cells: `ltr` left-aligned with columns left to right,
  `rtl` right-aligned with the columns mirrored, `center` centered. `auto` (the
  default) keeps the old behaviour. In HTML a column's own `:---:` marker still
  wins over the option.

- **`pytime auto`.** Records time automatically from the focused window --
  `watch` polls it every few seconds and starts/stops entries on its own,
  `status`/`report` mirror the manual commands (with `-g app`/`-g ext`/`-g
  category` grouping), and `rules` shows the active backend plus where to add
  custom classification rules. Built from window titles alone (X11 via
  `xdotool`/`xprop`; Wayland via the GNOME "Focused Window D-Bus" extension,
  `kdotool` on KDE, or Sway/Hyprland -- see `toolbox doctor`),
  since real file paths and browser URLs need an editor plugin or browser
  extension respectively, which this is not; titles are parsed with
  heuristics for common editors/terminals/browsers instead, extensible via
  `~/.pytime/rules.json`. Auto-tracked entries live in their own table and
  never mix with manual `pytime` entries.

  Also in `pytime auto`:
  - A built-in catalog of about 170 apps (editors and IDEs, terminals,
    browsers, AI/chat/mail/notes apps, database, API, git and container
    tools, password managers) with every window class each is known to
    report, and about 75 sites. `rules --dump` prints the effective rules as
    a `rules.json`-shaped file. Edge titles (with their zero-width space)
    are now parsed, and password managers are redacted by default.
  - `service install|uninstall|enable|disable|start|stop|restart|status|logs`
    runs the watcher as a systemd user service from login, restarting it if
    it exits. The unit pins the installing Python and the database.
  - Terminal windows are traced through `/proc` to the tab typed into most
    recently: its foreground program (so `claude` is recognised as Claude
    Code) and its working directory, resolved to the git repository root.
    A tab attached to tmux is resolved to tmux's active pane. Only program
    names are stored, never arguments. Where `/proc` can't see (ssh, screen,
    Flatpak terminals) the title is used, and `shell-init bash|zsh` prints a
    hook keeping it as `<command> @ <git root>`.
  - `today` summarizes hours per project and app; `suggest [--apply]` turns
    auto entries into timesheet-style manual entries, absorbing short
    detours and never double-counting an existing manual entry.
  - `report --min-seconds` (default 10) folds quick window switches into the
    entry before them; `-q/--search`, `--no-project` and `delete` filter and
    clean up entries.
  - `rules.json` gains `projects` aliases (roll `samt`, `samt-backend`,
    `org/samt` into one project), `ignore` and `redact` rules (private and
    incognito windows are redacted by default), and is now validated rather
    than silently ignored when malformed.
  - GitHub, GitLab and Jira tabs are attributed to their repository or
    project key; JetBrains IDEs (project-first titles), Wayland terminal app
    ids and desktop apps like Claude are classified.
  - Tracking pauses while the screen is locked, and on GNOME when idle.
  - Suspend is not counted: after a jump in the clock the open entry ends
    at the last check before it. An entry left open by a watcher that was
    killed or lost power ends at its last heartbeat instead of running
    forever. `--interval` is limited to 120 seconds. Only one watcher can
    record into a database at a time, so running `watch` by hand next to
    the service no longer counts time twice.

- **`pydata convert`.** Converts JSON, CSV or Excel into another of the
  three, or Markdown -- `pydata convert sales.csv sales.xlsx`. The output
  format comes from the destination's suffix, or `--to` when it doesn't say.
  `-k`/`-t`/`--drop-empty` narrow the columns the same way they do for
  `filter`.

- **`-s`/`--sort` on `pydata filter` and `pydata convert`.** Orders rows by
  one or more output columns, e.g. `--sort amount:desc`; repeat it and later
  keys break ties. Applied before `--rows` caps the count, so `--rows` keeps
  the top N. Rows missing the column sort after the rest ascending, before
  it descending -- the same default SQL uses.

- **`toolbox menu`.** Browses every command interactively: pick a tool, pick
  a subcommand, then answer a prompt per argument and option -- flags,
  choices, repeatable and variadic values all included -- built generically
  from Click's own parameter metadata, so it stays correct as commands gain
  or lose options without carrying its own per-command wizard code. Prints
  the equivalent command line before running it.

- **`pyhtml2md`, also `toolbox html2md`.** Converts HTML to Markdown with no
  optional dependency, using the standard library's `html.parser`. Tags with
  a clean Markdown equivalent (headings, lists, tables, links, images,
  emphasis, code, blockquotes...) convert to it. Pure layout wrappers with no
  content of their own (`<div>`, `<span>`, `<header>`, `<footer>`, `<main>`,
  `<article>`, `<section>`, `<aside>`, `<nav>`, `<hgroup>`, `<address>`) are
  unwrapped — tag and attributes dropped, content kept — since a Markdown
  reader never saw their styling anyway. Raw HTML is used only where there is
  truly no other way to keep the content (`<iframe>`, `<svg>`, `<video>`,
  form controls, custom elements, HTML comments), so nothing reader-visible
  is ever silently dropped. A block-level raw tag's open and close tags each
  sit alone on their own line, blank-line-separated from their content — a
  raw HTML block runs verbatim to the next blank line and nothing inside it
  is reprocessed as Markdown, so gluing them to the content would leave
  nested `**bold**`, links, etc. as literal syntax, or corrupt whatever line
  a closing tag happened to land on (a table's last row, for instance).

### Removed

- **`pymd2pdf` no longer prints the source file's name on the cover page.**
  It was the one line of the document that went to the page raw — no shaping,
  no bidi reordering, and in the Latin face — so a file called
  `نقشه شناخت پروژه.md` came out as unjoined letters running the wrong way
  under a title that was set correctly. The cover now carries the title alone.

### Changed

- **`pyssh tunnel`, `double-tunnel` and `rsync-dir` now refuse a stored
  password to a host missing from `known_hosts`, matching `connect`, `exec`
  and `copy-id`.** `sshpass` can only answer the password prompt, not a
  host-key prompt, so these three used to fall back to
  `StrictHostKeyChecking=accept-new` and hand the password to whoever
  answered on first contact. They now verify the key up front like the newer
  commands do, and go strict (`=yes`) once it is verified. Key-based auth is
  unaffected — ssh does its own host-key prompting in that case, and there is
  no secret to leak. `double-tunnel`'s second hop is the one exception: its
  ssh process dials the local loopback bridge rather than the real remote
  host, so there is no meaningful `known_hosts` entry for it to check
  strictly against; the real remote key is still verified up front, before
  either hop opens.

### Fixed

- `pydata edit` keeps header fields containing line breaks quoted on Python 3.10 and older.
- `pydata` CSV output and `filter --concise` now use platform-independent newlines on Windows.
- Strict `--json` output writes UTF-8 bytes directly, avoiding a BOM under a UTF-16 `PYTHONIOENCODING` on Windows.
- `pyps` imports cleanly on Windows and reports its `/proc` requirement instead of failing at startup.
- `pyssh status` checks PIDs without terminating the process on Windows.
- `pytime auto shell-init bash` works on macOS's bash 3.2 as well as newer bash releases.

- `pystr search` now matches both the query and the selected tags when
  reading from `--text` or `--stdin`. Previously only the tags were used.

- `pydata edit` preserves mixed line endings inside quoted CSV fields when renaming a column.

- **`pypdf2md` read a merged cell as several.** The cells of a table were
  taken from columns shared by every row, but a merged cell is only a row where
  a rule between two columns was not drawn. Each row's cells are now read from
  that row's own rules, with the columns taken from every rule inside the
  table's bounds, joined or not, and a merged cell's text goes in the first
  column its reader reaches (the rightmost on a right-to-left table). On a
  meeting-minutes form full of merged cells, the text now matches the `.docx`
  conversion of the same document at 0.99 similarity, where it was 0.40. Columns nothing is written in and blank
  rows above the header are dropped, and a table continued on the next page is
  sewn back together whether or not the header is repeated.

- **`pypdf2md` split words in a justified Word line.** Word fits a line with
  character spacing, added after every glyph, and the reader counted it once
  per string -- so runs ended in the wrong place and a space squeezed to
  nothing was read as a gap, splitting `تهیه` in two. Spacing is counted per
  glyph, a run ends where its last glyph's ink does, and whitespace is judged
  by the room it takes: squeezed spaces are dropped, two that add up to one
  gap become one, and a space covered by both neighbours is not a gap.

- **`pypdf2md` put zero-width non-joiners inside words that had none.** A
  space glyph lapping a letter looks like a non-joiner to a geometric test. A
  letter known to be drawn joined now vetoes the marker after it. Across the
  three documents that exist as both `.pdf` and `.docx`, and counting the
  `.docx` as the truth, false markers went from 1 to 0 and correct ones from
  1042 to 1066 (with the spacing fix above).

- **`pypdf2md` lost list markers Word writes unusually, and ran contents
  entries together.** `1-` numbering (common in Persian documents), Word's
  Symbol-font bullets and its Courier `o` second-level bullets are now list
  items, a list that opens at 14 keeps saying 14, and a list inside a table
  cell keeps its markers one item to a line. A contents entry with a row of
  dots to its page number is its own line, the dots a space. A blank line set
  at a heading's size no longer becomes an empty `######`.

- **`pydocx2md` kept what only a printed page needed.** A page or column break
  in a paragraph was written as a newline, splitting a heading in two; the
  page numbers of a table of contents (`PAGEREF`, `PAGE`, `NUMPAGES`,
  `SECTIONPAGES` fields, including the one-element `fldSimple` form) were glued
  to the title; and a picture anchored in a heading to decorate it became part
  of the heading and of its anchor. A break is now a space, those fields are
  dropped, and the picture is left out.

- **`pydocx2md` wrote internal links that went nowhere.** A table of contents
  entry links to a Word bookmark such as `_Toc229559997`, which exists nowhere
  in Markdown. The link now points at the anchor of the heading carrying the
  bookmark, computed the way `pymd2html` does it (`#scope`, `#scope-2` for a
  repeat); a link whose bookmark is not on a heading keeps its text only.

- **`pydocx2md` fragmented emphasis around a link and flattened lists in
  cells.** Bold text with a link in the middle had asterisks around each of
  its three pieces, which fragments the emphasis and trips some renderers; it
  is now one pair of markers around the stretch. A list in a table cell lost its bullets
  and numbers; each item now keeps its marker on a line of its own.

- **`pymd2pdf` reordered a parenthesised Latin run in RTL text.** A phrase like
  `(U+0652)، U+0653` after Persian text came out with its two Latin runs merged
  (`U+0652)، U+0653`) and the parentheses split from their contents. python-bidi's
  algorithm predates Unicode's paired-bracket rule (UAX #9, N0), so bracket
  pairs are now resolved explicitly before reordering. This also corrects
  nested pairs and `f(x)`-style text, which previously mirrored the wrong
  brackets.

- **`pymd2html` showed Mermaid diagrams as a plain code block instead of
  rendering them.** ` ```mermaid ` fences went through the same path as any
  other fenced code, since the HTML converter had never had `pymd2pdf`'s
  diagram support added to it. A fence in that language is now rendered to an
  inline SVG (embedded as a `data:` URI, so the page stays self-contained),
  using a local `mmdc` install or the mermaid.ink API, with the code block as
  a fallback when neither is reachable. `--offline` skips the web fallback.

- **`pymd2pdf` printed a table cell's `<br>` as literal text instead of
  breaking the line.** fpdf2 parses its own `**bold**` markdown but not HTML,
  so a cell's line-break tag went to the page unchanged, and the column width
  was measured against the whole unbroken string besides. `<br>` (any of
  `<br>`, `<br/>`, `<br />`) is now turned into a real line break before a
  cell is measured or drawn, in both LTR and RTL tables.

- **`pymd2pdf` ran a blockquote's indent bar down the side of several
  sections the quote had nothing to do with.** The bar is drawn last, once
  the quote's height is known, from the y where it started to the y where it
  ended. When the quote spilled onto the next page those two ys belonged to
  different pages, and `pdf.line` — which draws on whichever page is current
  by then — read the first as a y on the second page, so a quote whose last
  line landed at the top of a page got a bar running from there to the bottom
  of it. The bar is now cut into one segment per page the quote covers, each
  drawn on its own page and starting below that page's running header.

- **`pymd2pdf` drew Persian inside a code fence backwards.** Fenced blocks
  went straight to the page in the mono face with no shaping and no bidi
  reordering — the one text-bearing block that skipped both — so Persian came
  out as unjoined letters in logical order, laid out left to right. A fence
  whose text is Persian is now shaped, drawn in the Persian face and
  right-aligned, keeping its indentation on the right. Unlike prose, a fence
  does not follow the document's base direction: only the characters inside
  it decide, so an ASCII snippet in a Persian document stays left-aligned.

- **`pydocx2md` dropped every tick, cross and bullet drawn from a symbol
  font.** Word does not store those as text: a ticked box is
  `<w:sym w:font="Wingdings" w:char="F0FE"/>`, the font name plus a code
  point, and nothing about it reaches the run's `w:t`. The reader collected
  only `w:t`, so a contract whose requirements table marks each row as in or
  out of scope converted to a column of blank cells — and the sentence
  explaining the convention lost the tick from inside its own brackets.
  Wingdings and Symbol are now mapped to their Unicode equivalents; a glyph
  from any other font falls back to the plain character at its code point.

- **`pydocx2md` shredded a table of contents into one link per word.** Word
  starts a fresh `w:r` wherever its revision tracking needs one, so a single
  entry arrives as a dozen runs that share every property. Each was rendered
  on its own, giving `[Chapter](#_Toc1)[ 1](#_Toc1)[Aims](#_Toc1)` and, where
  a run held only the space between two words, an empty `[](#_Toc1)`. Runs
  that agree on their formatting are joined back together first, which also
  ends the `**bold****text**` the same splitting produced in body text.

- **`pydocx2md` lost every heading in a document written with its own chapter
  styles.** A heading was recognised by its style *id* — `Heading1` and the
  styles based on it — or by an outline level the paragraph carried directly.
  A localised Word names those styles in the author's language and gives them
  generated ids like `a0`, and records the depth once in the style, so neither
  test found them. Outline level is now inherited through the `basedOn` chain
  like the other style properties, and Word's 9 is read as "body text" rather
  than as a tenth heading level.

- **`pydocx2md` turned numbered headings into list items.** Word numbers
  headings through the same `numPr` a bulleted list uses, and paragraphs were
  tested for list membership first, so every chapter heading in a document
  with automatic heading numbers came out as a one-line list. Headings are
  now tested first: an outline level makes a heading whatever numbering the
  style also carries.

- **A digit-*looking* character could crash `pyjdate`, `pyps`, `pydocx2md`
  and dataset's interactive column picker instead of producing a clean
  error.** Several places checked `value.isdigit()` and then called
  `int(value)`, but `isdigit()` accepts characters `int()` cannot parse —
  a superscript like `²` is the clearest example. `pyjdate`'s month and date
  parsing, and the two `w:val` readers in `pydocx2md`'s outline/list-level
  handling, now check `isdecimal()` instead, which is exactly the set `int()`
  accepts — decimal digits from any script, including Persian, still work.
  `pyps`'s PID and signal-number parsing, and dataset's `--interactive`
  column picker, check `isascii() and isdigit()` instead, since a PID, a
  signal number and a column position have no legitimate non-Latin form.

### Added

- **`pyssh keygen`, `copy-id` and `check`.** Generate a key, install it on a
  server, and confirm authentication works — the path off password
  authentication, in three commands.

- **`pyssh exec` runs a command on one host or on a whole tag.**
  `pyssh exec --tag prod --parallel 8 'systemctl is-active nginx'` fans out
  across every tagged host and exits non-zero if any of them failed. With a
  stored password it refuses to connect to a host missing from `known_hosts`,
  naming the command that fixes it.

- **`pyssh connect`, `forward` and `reverse`.** One connection can carry local
  (`-L`), remote (`-R`) and dynamic (`-D`) forwards together, in the
  foreground or backgrounded with `-b`. A bare `-R 1080` gives the server a
  SOCKS proxy through your machine.

- **`pyssh` can remember a server's password and group servers by tag.**
  `pyssh secret set prod-web` puts the password in the OS keyring;
  `pyssh hosts tag add prod web1 web2` groups hosts so one command can address
  them together. Both are keyed by `~/.ssh/config` host name — pyssh does not
  keep a second copy of your server list.

- **`pyssh` now accepts an `~/.ssh/config` host name anywhere a server is
  expected.** `-s prod` connects exactly as `ssh prod` would, including
  `ProxyJump`, `IdentityFile` and a non-default `Port`, because pyssh asks
  `ssh -G` rather than keeping a second copy of your server list.

- **`pyfm open` finds the file you meant and hands it to the desktop.**
  `pyfm open ~/downloads '*.pdf'` lists every match with its size and
  modification date, numbered and counted, then asks which to open: a number,
  a list, a range like `1,4-6`, `a` for all of them, or `q` for none. Each
  choice goes to `xdg-open` — `open` on macOS, `start` on Windows, or whatever
  `--opener` names — launched detached with its streams closed, so the command
  returns immediately and a chatty viewer cannot scribble over the listing.

  The pattern is a shell glob against the filename, so one argument covers
  both "by name" (`report*`) and "by extension" (`*.pdf`); `--regex` reads it
  as a regex instead and `-x/--extension` filters by extension directly. The
  listing can recurse, include hidden files, and sort by name, size or time.
  `--all` and `--pick` answer the question up front for scripts, `--json`
  lists and stops without asking, and opening more than five files confirms
  first — as does any non-interactive session, which takes the safe default
  and opens nothing rather than filling a screen with windows.

- **`pydata sql` can build a table from some of the fields rather than all of
  them.** `-k/--key` takes a glob and keeps the columns matching it, spelled
  and matched exactly as it already is in `pydata filter` — against both the
  original key and the SQL column name, repeatable and OR-ed together — so an
  export with thirty fields can become a table with the four that matter.
  `-i/--interactive` asks the same question by listing the columns and taking
  numbers, names or a mix of the two, with Enter keeping all of them. A
  primary key or an index on a column the selection dropped is refused, and
  says that it was excluded rather than that it is missing.

- **`pydata edit` renames the titles, keys and column names of a file in
  place.** `pydata edit sales.csv --rename "First Name=full_name"` fixes a
  header without opening a spreadsheet, and `pydata edit api.json -i` walks
  the keys one at a time, offering each current name as the default so Enter
  keeps it and `--suggest` offers the snake_case spelling instead.

  Only names change. A CSV keeps every data row byte for byte, because just
  the header line is rewritten; a workbook keeps its formulas, styles, column
  widths and other sheets, because only the header cells are assigned; a JSON
  document keeps its key order, its indentation and the envelope around
  `--root`. A copy is kept as `FILE.bak` unless `--no-backup` or `--output` is
  given, the new file is moved into place rather than written over the old
  one, and `--dry-run` shows the change table without touching anything.

- **`pydata` reads JSON, CSV and Excel and turns them into a schema, a
  summary and a SQL table.** `pydata tree api.json` draws the structure —
  every key, its types, and how many records actually had a value there;
  `pydata summary` puts statistics beside it; `pydata filter --key 'addr*'
  --type int` prints part of it; and `pydata sql -t users --db app.db` creates
  the table and inserts the rows.

  A JSON document is rarely already a list of rows, so it looks for one: a
  top-level list is the rows, a single object is one row, and an envelope like
  `{"data": {"items": [...]}}` is followed to its one list of objects — or, if
  there are several, refused with each candidate named so `--root data.items`
  can pick. Records with missing keys are fine: a key present in 80 of 120
  records becomes a nullable column.

  `--db` writes a real SQLite file through the standard library; `--dialect
  postgres --sql out.sql` writes a script instead, with `--sql -` piping
  straight into `psql`. Nested objects and lists are stored whole, as `jsonb`
  on PostgreSQL and as `TEXT` on SQLite. Column names are folded to lower
  `snake_case` and quoted — so the table stays comfortable to query, since a
  verbatim `"userID"` column would have to be quoted in every later query on
  PostgreSQL. Folding is not transliteration: Latin accents are dropped
  (`Prénom` to `prenom`), while a script with no ASCII spelling keeps its
  letters (`نام واحد` to `نام_واحد`, `日本語 の 列` to `日本語_の_列`), and names
  are cut to PostgreSQL's 63-*byte* limit without splitting a character.
  `--raw-names` keeps the keys exactly as they are and `--column OLD=NEW`
  renames one; `--pk`,
  `--index` and `--unique-index` are validated against the data first, so a
  primary key that is not unique is refused with the offending value named
  rather than failing halfway through the insert. `-i/--interactive` shows the
  summary and asks for the table name, key and indexes, keeping every prompt
  on stderr so a piped script stays clean.

  CSV types are inferred a column at a time — one unparseable cell keeps the
  whole column as text, and leading zeros keep `01730` a postcode rather than
  a number — while Excel keeps the types the sheet recorded. Reading `.xlsx`
  needs the existing `excel` extra; everything else is standard library.

- **`pycalc` does arithmetic from the shell.** `pycalc '2**5+56-1'` prints
  `87`. `^` means "to the power of", as it does on a calculator and in a
  spreadsheet rather than in Python, with `--caret xor` and an always-present
  `xor(a, b)` for the other meaning. It takes `+ - * / // % **`, bitwise
  operators, comparisons, parentheses, decimal, hex, binary, octal and
  scientific numbers, `pi`/`e`/`tau`, and the usual library of functions —
  `sqrt`, `log`, `factorial`, the trigonometric family and the rest — with a
  "did you mean" for a name you misremember.

  Whole answers stay exact (`2**100` prints all of it), and everything else is
  rounded to twelve significant digits, so `0.1 + 0.2` prints `0.3` instead of
  the true-but-useless `0.30000000000000004`; `--precision 17` shows the exact
  binary value and `--base hex|bin|oct` re-bases a whole one. With no
  expression it reads one per line from stdin, where `ans` is the previous
  answer.

  The expression is parsed with Python's parser and then walked node by node,
  evaluating only the arithmetic listed above: no `eval`, no attributes, no
  indexing, no imports. Two calculations that are quick to type and impossible
  to finish — a power with more than 100,000 digits, a factorial over 10,000 —
  are refused rather than attempted.

- **`pydocx2pdf` converts Word documents to PDF.** Nothing renders a `.docx`
  faithfully except software that has read the same specification, and none of
  that runs on a phone — so there are two engines and the command picks the
  better one it can find. With LibreOffice installed the file goes to a
  headless conversion that keeps the document's own layout; without it, the
  `.docx` reader and `pymd2pdf` typeset the content from scratch, which needs
  no system binary and therefore works on Termux. `--engine` pins one
  explicitly, and asking for LibreOffice where there is none is an error
  rather than a silent downgrade; in `auto` a LibreOffice *failure* still
  falls back, because a PDF of the content beats no PDF. The output line names
  the engine that did the work. The headless run gets a throwaway user
  profile, which is what stops it from quietly converting nothing while you
  have LibreOffice open, and success is judged by the file on disk rather than
  by an exit code LibreOffice sets to 0 either way. Comments are left out by
  default — a PDF is the copy you send, not the copy you review — and
  `--comments` puts them back; `--keep-md` keeps the intermediate Markdown.

- **`pymd2html` converts Markdown to HTML.** One self-contained page per
  input: the stylesheet is embedded and nothing is fetched from the network,
  so the file opens the same from an email attachment, a USB stick or a phone
  with no signal. It follows the reader's light/dark preference and lays out
  in either direction from the same rules. The parser is part of pytoolbox
  rather than a Markdown library, so this needs no optional dependency and
  runs on Termux: headings with anchors, emphasis, code spans and fences,
  tables with per-column alignment, nested and task lists, blockquotes, rules,
  images, links, autolinks and raw HTML passthrough. A document with more
  Persian, Arabic or Hebrew letters than Latin ones becomes a right-to-left
  page on its own; `--rtl`/`--ltr` and `--lang` override that. `--fragment`
  emits the body alone for a template, `--css`/`--no-css` replace the
  stylesheet, `-o -` writes to stdout, and `--escape-html` shows raw HTML as
  text for documents you did not write. Link targets that would run code
  (`javascript:` and friends) never become links.

- **`pynet ip` can say where an address is.** `pynet ip --geo` adds city,
  region, country, coordinates, timezone and network to the public address,
  and `pynet ip 1.1.1.1` (or a hostname, which is resolved first) locates any
  address. The lookup is opt-in and never load-bearing: plain `pynet ip`
  contacts no geolocation service, and when the lookup fails — offline, or a
  blocked provider — the addresses still print and the exit code stays 0. Only
  an explicit `pynet ip ADDRESS`, where the location is the whole answer,
  exits 1. Three free keyless providers are tried in turn (ipwho.is, ipapi.co,
  freeipapi.com), all over HTTPS so the address is not sent in the clear, and
  each one's answer is normalised to the same field names. What comes back is
  where the address block is registered, which is often the ISP rather than
  anyone's actual location.

- **`pypdf2md` reads tables.** A PDF has no idea what a table is, and position
  alone cannot tell one from a two-column page — both are text, a band of air,
  then more text, lined up down the page. But a table is *drawn*, so the grid
  is now read off the rectangles the writer painted, which also settles where
  an empty cell was and which lines belong to a cell that wrapped. Cells come
  out as a GitHub-flavoured Markdown table, right-aligned for a right-to-left
  document, and a table split over a page break is sewn back together by its
  repeated header. A table nobody drew a border for is still read as running
  text, which is the old behaviour: no table is invented from spacing alone.

- **`pypdf2md` reads Persian, Arabic and Hebrew in the right order.** A PDF
  stores glyphs in the order they are painted, which for these scripts is the
  order they appear on the page, not the order they are read in. Everything
  after the reader now works from that assumption: the bidirectional algorithm
  is run in reverse to recover reading order, shaped presentation forms
  (`ﻣ`, `ﯽ`) fold back to the letters someone can search for (`م`, `ی`), and
  the zero-width non-joiners that make `می‌شود` a different word from `میشود`
  are put back — recovered from the unjoined shapes the letters kept, or from
  a space the writer drew but never advanced past. Vowel marks are returned to
  the letters they sit on, headings and lists are measured from the margin the
  text starts at rather than always from the left, and a table's first column
  is the rightmost one. Needs `python-bidi`, now part of the `pdf2md` extra;
  without it those documents still convert, but stay in painted order.

- **`pymd2pdf` draws glyphs its main font lacks instead of dropping them.**
  Vazir has no arrows, maths symbols or emoji, so a Persian document full of
  `⚠ ↔ ✗ ✅ 🔴` printed a wall of *"Font Vazir is missing the following
  glyphs"* and left blanks in the PDF. DejaVu is now registered as a per-glyph
  fallback face, followed by a symbol font (Symbola, Noto Sans Symbols, Segoe
  UI Symbol, Apple Symbols) when one is installed — so each character is drawn
  by the first face that actually has it. `--fallback-font FILE` adds any other
  face and is repeatable.

  Colour emoji fonts are rejected on purpose: they store bitmaps rather than
  outlines, so registering one would claim coverage of every emoji and then
  draw nothing.

  What no installed face can draw still degrades to a text stand-in (`→` to
  `->`, `✅` to `✓`), but that table is now driven by the fonts' real coverage
  rather than assumed from the font's name, and applies to Latin text as well
  as Persian. Colour-coded status emoji are always replaced with `●` `◐` `○`:
  PDF text is one colour, so 🟢 and 🔴 would otherwise render as the same black
  disc. Invisible variation selectors (`U+FE0F`) are dropped rather than
  reported as missing.

### Changed

- **`pyssh connect`, `forward` and `reverse` sessions are tracked by a control
  socket rather than a PID.** `pyssh stop` closes them with `ssh -O exit`, and
  `pyssh status` asks the connection itself whether it is alive, so a reused
  PID can no longer be mistaken for a running session. `tunnel` and
  `double-tunnel` are unchanged and remain PID-tracked.

- **`pyssh r` is no longer an abbreviation for `rsync-dir`.** Commands resolve
  by unambiguous prefix, and the new `reverse` command makes a bare `r`
  ambiguous. Use `pyssh rs`, or spell it out. `pyssh t`, `pyssh d` and
  `pyssh rs` are unaffected.

- **`pymd2pdf` is now a package rather than one 1500-line module.** Font
  discovery, Persian shaping, the fpdf2 subclass, the block renderers, tables
  and images/Mermaid each live in their own module under `pytoolbox/mdpdf/`,
  matching how `pydocx2md` and `pypdf2md` were already laid out; `pymd2pdf`
  itself is left with the conversion loop and the command line. The settings a
  conversion shares — body size, offline mode, the glyph substitution table —
  moved to `mdpdf.state`, because a value written in one module and read in
  another has to live somewhere both can see it rebound. Rendered output is
  unchanged, byte for byte.

- **`pyjdate interval` and `pynet whois` learned `--json`.** They were the
  last two commands in their tools that printed a result without one —
  `interval` gives `start` and `end` in the shape `convert --json` already
  used, and `whois` keeps the free-form record as a single string alongside
  the server that answered, which is what makes it safe to embed.

- **`pyssh` no longer accepts `--reconnecting` as a second spelling of
  `--reconnect`.** It was an undocumented alias, not the off-switch of a
  `--flag/--no-flag` pair, and reading it as one was the natural mistake.

- **`-n` means `--dry-run` in every `pyfm` command that changes files.** It
  used to mean `--partitions` in `pyfm partition`, which was the one command
  where the flag everything else uses for "show me what you would do" instead
  took a number and did the thing — so `partition`'s own dry-run had to be
  spelled out in full. `--partitions` keeps working; it just no longer has a
  short form. `pyfm generate-text-file` still takes `-n` as its file count:
  it creates new files rather than rewriting existing ones, so it has no
  dry-run for `-n` to collide with.

- **`pyfm generate-text-file` drops the `--num_files`, `--num_lines` and
  `--name_prefix` spellings** in favour of the hyphenated names that every
  other option in the project uses. `--num-files`, `--num-lines` and
  `--name-prefix` are unchanged.

- **`pystr` states its `--encoding` and `--errors` identically everywhere.**
  The eight commands that take them described the same two options in two
  different ways and showed the default in half of them; they now share one
  definition, so `--help` reads the same whichever command you asked about.

### Fixed

- **`pymd2pdf --font-size` left bold and italic text at the old size.** The
  helper that draws a line's styled runs took the body size as a default
  argument, and a default is evaluated once when the module is imported —
  so it kept the original 10pt while the plain text around it scaled. A
  document set at `--font-size 20` came out with every bold word rendered at
  half the size of the sentence containing it. The size is now read when the
  helper runs.

- **`pypdf2md` dropped every half-space in a word-processor document.** A word
  processor draws the four shapes of an Arabic letter as four different glyphs
  and maps all four back to the one plain letter, so nothing about the shaping
  reaches the text and `به‌موقع` came back as `بهموقع` — a different word. The
  glyph *numbers* still differ, and reading the whole document tells them
  apart: a glyph most of whose uses are where nothing could follow it is a
  shape that joins nothing after it, and one of those used anywhere else was
  closed by something invisible. The two kinds are nowhere near each other on
  that measure — 1–5% against 66–99% in the file this was written against — and
  a font that draws a letter only one way is left alone, since guessing from a
  single glyph would put a non-joiner inside every second word. 989 joiners
  came back in a 27-page document, none of them wrong.

- **`pypdf2md` reported some Persian digits as ASCII.** Digit glyphs come as a
  block of ten and a font draws one set of them, so a font claiming eight of
  its ten are Persian and the other two ASCII is not describing a font that
  mixes the two — no such font exists — but two entries filled in wrongly.
  Taken at face value they turned `۱۴۰۵` into `1۴0۵`. A font with a clear
  majority for one set now has the odd ones out read as that set; a font that
  really holds both keeps both.

- **`pypdf2md` let one line's character spacing squeeze the whole page.**
  `Tc` belongs to the graphics state, so `Q` puts back whatever it was; neither
  pypdf's text-state stack nor the walk on top of it did that. A Word document
  setting `Tc -2.9` inside a `q … Q` to squeeze one justified line went on
  shrinking every measured width after it, which left runs overlapping, the
  page in the wrong order and Persian words interleaved letter by letter
  (`این سند` as `اینس ند`). `Tc`, `Tw`, `Tz`, `TL` and `Ts` are now saved and
  restored with the rest of the state.

- **`pypdf2md` reversed Arabic ligatures.** One glyph can stand for several
  letters — `لا` is drawn as a single shape — and the file spells them out in
  *reading* order while everything around them is in paint order. Reversing the
  line then turned the one piece that was already right, so `لازم` came back as
  `الزم` and `تلاش` as `تالش`. Multi-letter Arabic glyphs are now turned to face
  the same way as their neighbours before anything else looks at them.

- **`pypdf2md` read a bordered table as several empty ones.** Two writer habits
  broke the grid: giving borders a thickness with padding inside them, which
  leaves a three-point sliver beside every real row and column; and painting a
  background behind each *line* of a cell as well as behind the cell, whose
  edges look exactly like row boundaries. A track too narrow to hold a glyph is
  now given back to the row or column it was cut from, and a box drawn inside
  another box is left out of the grid — a drawn *line* still counts wherever it
  sits, since writers that stroke their borders draw them along the edge of the
  cell they have already filled.

- **`pypdf2md` had no real position for any word but the first on a line.**
  pypdf's text extraction never advances the text matrix for the glyphs it
  draws, so every run on a line reported the line's own origin — and some
  reported (0, 0). Every geometric rule in the package reads positions, so
  columns, paragraph breaks, indentation and the difference between a space
  and a kern were all being decided from coordinates that did not exist. The
  page's content stream is now walked directly, measuring each run against the
  font's own widths, and each run also reports where it stops. pypdf's
  supported visitor stays as a fallback if that walk ever fails.

  The same extraction was also mangling Persian on its own account: it treats
  Arabic-Indic digits as right-to-left, so `۲۵ مرداد ۱۴۰۵` came back as
  `۵۲ ﻣﺮﺩﺍﺩ ۵۰۴۱`, and it emitted direction changes as separate fragments that
  were then concatenated in painted order. Text now comes out of the reader
  untouched, in painted order, and is reordered once, properly.

- **`pymd2pdf` printed raw Markdown inside table cells.** fpdf2's own markdown
  parser understands `**bold**` but not links, so a cell holding
  `[Mercor](https://www.mercor.com/)` printed that source verbatim — and
  padded the column to the width of the URL. Cells now show the label; a cell
  that is *only* a link becomes a real, clickable PDF link annotation, drawn
  blue and underlined like links in body text.

  Persian cells were worse off: their text is shaped and bidi reordered before
  fpdf2 sees it, so no markdown in them could be parsed and emphasis around
  *part* of a cell printed its `**` markers literally. Those markers are now
  removed (whole-cell bold still renders bold, as before).

  Linked cells also each left a stray invisible click target behind, because
  fpdf2's cell-measuring pass leaks the annotations it creates whenever the
  page already has one. `pymd2pdf` now hands each table an empty annotation
  list and merges the real annotations back afterwards.

- **`pydocx2md` dropped bullets from style-based lists.** A paragraph is a list
  item in Word either because it carries the numbering itself or because its
  paragraph style does; only the first was read, so documents written with the
  built-in *List Bullet* and *List Number* styles came out as plain text with
  no markers at all. Styles are now resolved through their `basedOn` chain, a
  paragraph's own `numPr` still wins over the style's, and `numId="0"` — Word's
  way of cancelling a style's numbering — no longer makes a list item.

  Heading detection follows the same chain: a house style based on `Heading2`
  is now a level-2 heading instead of a paragraph.

- **`pydocx2md` dropped equations entirely.** Word writes them as Office
  MathML, which the inline reader never visited, so every formula vanished
  without trace. They are now converted to LaTeX between dollars: `$…$` inline
  and `$$…$$` for a displayed equation. Fractions, radicals, scripts,
  delimiters, n-ary operators, accents, bars, limits, matrices and equation
  arrays are translated; anything unrecognised degrades to the text inside it
  rather than disappearing.

- **`pydocx2md` could write a broken table row.** A line break inside a cell —
  from `w:br`, or now from a displayed equation — ended the row early. Breaks
  inside a cell become `<br>`.

- **`pyssh rsync-dir` built a broken command for an identity path containing a
  space.** The `-e` value was assembled with `" ".join(...)`, so
  `--identity '/my keys/id_ed25519'` reached ssh as two arguments. It is now
  built with `shlex.join`.

### Added

- **`pyssh rsync-dir` can now say what to copy, not just what to skip.**
  `--match GLOB` transfers only matching files, at any depth — the recursive
  "only these" form, which in raw rsync means remembering to write
  `--include '*/' --include GLOB --exclude '*' --prune-empty-dirs` in that
  order. Because rsync applies filter rules first-match-wins while Click cannot
  preserve order between two different options, the order is now fixed and
  documented: excludes always beat matches, so `-e node_modules --match '*.js'`
  skips `node_modules`.

  Patterns are globs, and the two ways that silently transfer nothing are now
  handled. `{a,b}` is expanded before rsync sees it, since rsync has no brace
  expansion and a quoted `*.{jpg,png}` would match zero files without
  complaint. Regex-shaped patterns are rejected with the glob they probably
  meant, triggering only on markers meaningless to a glob — `.*` stays valid,
  being the ordinary way to say "dotfiles". `--raw-patterns` opts out of both.

  Also added: `--gitignore`, `--match-from`/`--exclude-from`, `--files-from`,
  `--min-size`/`--max-size`; `--mirror`, `--backup-dir`, `--stats` and a
  confirmation prompt before any deleting run (`-y` to skip, never prompted for
  `--dry-run`); `--bwlimit`, `--no-compress`, `--sudo`, `-o/--ssh-option`, and
  `user:password@host:/path` targets via `sshpass`, which the tunnel commands
  already accepted but `rsync-dir` did not; `-c/--checksum`, `--size-only` and
  `--existing`. Combinations that cancel out are rejected up front rather than
  handed to rsync.

- **New `pypdf2md` command** (`toolbox pdf2md`) — converts a digital PDF to
  Markdown, working the structure out from the page. A PDF stores placed
  glyphs, not structure, so headings come from the outline where the author
  left bookmarks and from font size where they did not; paragraphs are
  reflowed and words split by a hyphen at a line break are rejoined; bullet
  and numbered lists keep their nesting; links come from annotations and from
  bare URLs; embedded images are extracted to `<name>.assets/`.

  Running headers, footers and page numbers are dropped once they have
  repeated on three pages, with digits normalised on short lines so `Page 3`
  and `Page 4` count as one footer while `Chapter 3: Methods` stays a heading.
  Two-column pages are detected from the whitespace gutter and read one column
  at a time — necessarily before lines are assembled, since both columns share
  their baselines. `--single-column` overrides it.

  Tables are deliberately **not** inferred: guessing one from column-aligned
  text destroys content that otherwise survives as plain lines. Scanned files
  are reported with a pointer to `ocrmypdf` rather than converted to nothing.
  Needs the new `pdf2md` extra (`pypdf`), which is pure Python and installs on
  Termux without a compiler.

- **New `pydocx2md` command** (`toolbox docx2md`) — converts Word `.docx` to
  Markdown and keeps the comments, which is the part every other converter
  drops. Each comment gets a numbered marker at the text it annotates and its
  thread quoted under the containing paragraph or table; replies nest as
  `[1.1]`, and comments marked done are labelled `(resolved)`. Headings, lists,
  tables, images, footnotes and hyperlinks convert; tracked insertions are kept
  and tracked deletions dropped, so the output reads as the final text.

  The reader is built on `zipfile` and `xml.etree`, so this adds **no
  dependency** and works on a bare Termux install. Headings are matched on the
  OOXML style id rather than its display name, so documents authored in a
  localised Word convert correctly.

- **Shell completion for every command.** `toolbox completion [bash|zsh|fish]`
  prints the setup for `toolbox` and every standalone `py*` command at
  once, and detects the shell from `$SHELL` when none is given. Subcommands,
  options, `--format` choices and path arguments all complete.
- `toolbox doctor` points at `toolbox completion`.

### Fixed

- A missing optional dependency no longer breaks shell completion for the
  *whole* umbrella command. Completion asks the lazy group for every
  subcommand, so the import error raised while loading (say) `md2pdf` without
  `fpdf2` installed left `toolbox <TAB>` printing a traceback and no
  candidates. The subcommand now stays listed and raises its install hint only
  when it is actually invoked.

## [0.2.0] — 2026-08-09

A broad overhaul: new commands, a shared core, real tests, and fixes for
several bugs that made parts of `pyssh` unusable. Existing command and flag
names are unchanged; everything below is additive except where noted.

### Added

**New `toolbox` umbrella command** — `toolbox fm|str|jdate|time|ssh|net|md2pdf`
mirrors the standalone `py*` commands, which all still work. Subcommand
modules load lazily, so an optional dependency missing for one command does
not break the rest.

- `toolbox doctor` — reports which Python packages, system tools, clipboard
  helpers and directories are available, with install hints for what is not.
- `toolbox where` — prints the directories pytoolbox reads and writes.

**New `pynet` command** — the entry point existed in `setup.py` but the module
did not, so every install shipped a broken `pynet` script. It now exists:
`ip`, `dns`, `port`, `scan`, `ping`, `http`, `serve`, `whois`, `url`. All of
it works unprivileged, including on Termux; `ping` falls back to timed TCP
handshakes where ICMP is unavailable.

**`pyfm`**

- `duplicates` — finds files with identical contents (size grouping first,
  hashing only where sizes collide), with `--delete`.
- `organize` — sorts loose files into subdirectories by extension, date or
  first letter.
- `--dry-run` on every destructive command.
- `-R/--recursive` for `batch-find-replace`.
- `--copy` for `partition` and `merge`; `--stdout`, `--unique`, `-o` and
  `--no-filter` for `extract-links`.

**`pystr`**

- `case` — lower, upper, title, snake, kebab, camel, pascal, slug,
  slug-unicode.
- `encode` / `decode` — base64, base64url, hex, url, url-plus, rot13.
- `count` — line, word, character and byte counts, plus `--top N` words.
- `--json` for `search`.

**`pyjdate`**

- Weekday names in both calendars in all output.
- `--fa` prints Jalali month and weekday names in Persian script.
- `--json` for `current`, `convert`, `distance` and `distance-between`.
- `now` as an alias for `current`.
- A human-readable duration line (`1d 12h`) in distance output.

**`pytime`**

- `status` — what is being timed right now, with elapsed time (`--json` for
  statuslines).
- `resume` — start a new entry from a previous entry's project and task.
- `projects` / `tasks` — summaries with entry counts, total hours and last use.
- `--format json` for reports, and a totals line under table output
  (`--no-total` to omit).
- `$PYTIME_DB` to set the database path without passing `--db`.

**`pyssh`**

- `status` and `stop` for tunnels started in the background.
- `-b/--background`, `-i/--identity`, `-o/--ssh-option` for both tunnel
  commands.
- `--delete`, `-e/--exclude`, `--identity` and `-n/--dry-run` for `rsync-dir`.

**`pymd2pdf`**

- Blockquotes, task lists, links (as real PDF links), italic and
  strikethrough.
- `--page-size`, `--landscape`, `--margin`, `--font-size`, `--no-title-page`,
  `-d/--output-dir`, `-q/--quiet`.
- `--offline` — never touches the network (no remote images, no mermaid.ink).
- Vazirmatn is preferred over Vazir, with Noto Naskh Arabic as a last resort.

**Project**

- A test suite: 290 tests covering calendar conversion, interval parsing,
  filesystem logic, and every CLI. Runs offline in a few seconds.
- GitHub Actions CI across Python 3.9–3.13 on Linux plus macOS and Windows,
  a lint job, and a job that verifies a bare install still works.
- `docs/` with a page per command, `CONTRIBUTING.md`, this changelog.
- `pyproject.toml` replaces the metadata in `setup.py`, with `pdf`, `rtl`,
  `excel`, `socks`, `all` and `dev` extras.

### Fixed

- **`pyssh tunnel` never stayed up.** The non-reconnecting path started ssh
  and then immediately ran its cleanup handler, killing the tunnel it had just
  reported as running. It now blocks until Ctrl-C (or detaches with
  `--background`) and waits for the port to actually listen before claiming
  success.
- **`pyssh` crashed on key-only servers.** A spec without a password wrote
  `None` to the sshpass file and raised `TypeError`. Key authentication is now
  the normal path, and `sshpass` is only required — and only reported as
  missing — when a password is actually supplied.
- **`pyssh` wrote PID and password files inside the installed package.** They
  now go to `$XDG_RUNTIME_DIR/pytoolbox` with owner-only permissions and are
  removed once the handshake completes. This is the one behaviour change in
  this release; a `pip install`ed copy could not write to its own directory at
  all before.
- **`pyssh rsync-dir` built a shell string** with a mis-quoted `-e` value, so
  the ssh port was passed inside literal quotes and paths with spaces broke.
  It now passes an argument list with no shell involved.
- **`pystr search --text/--stdin` required a PATH** despite the help saying it
  could be omitted.
- **`pymd2pdf` could not find fonts on Termux** — no `$PREFIX/share/fonts` or
  `~/.termux/fonts` in the search path, and a partial DejaVu install crashed
  instead of falling back.
- `pyfm merge` no longer prunes source directories when nothing was moved, and
  no longer harvests files out of the destination directory when it sits
  inside the source tree.
- `pyfm batch-rename` skips and reports renames that would overwrite an
  existing entry instead of silently clobbering it.
- `pyfm partition` rolls back the directories it created when a name collides,
  rather than leaving a half-built layout behind.
- Interval parsing errors now name the unit that was not understood and list
  the ones that are.

### Changed

- Shared logic moved into `pytoolbox/core/`: the PostgreSQL interval parser
  (previously duplicated between `pyjdate` and `pytime`), directory walking
  (duplicated between `pyfm` and `pystr`), clipboard access, and table
  rendering. Public names are re-exported from their old modules.
- `-h` works as `--help`, and `-V/--version` was added, on every command.
- Command groups accept unambiguous prefixes (`pyfm part` → `pyfm partition`)
  and suggest alternatives for typos.
- Progress, warnings and errors moved to stderr so results can be piped; and
  colour is suppressed when output is not a terminal or `NO_COLOR` is set.
- `pyfm merge` defaults to `--overwrite keep-both` instead of prompting.
- `pytime` records whole-second timestamps; sub-second precision was noise.
- `readme.md` renamed to `README.md`.

## [0.1.0]

Initial version: `pyfm`, `pystr`, `pyjdate`, `pytime`, `pyssh`, `pymd2pdf`.
