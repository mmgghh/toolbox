# `pytime` — time tracking

Also available as `toolbox time`.

```
start      Start timing a task
status     Show what is currently being timed
end        Stop the running entry
resume     Start a new entry with a previous entry's project and task
add        Insert a completed entry
edit       Change an existing entry
delete     Remove entries matching filters
report     Report on tracked time, grouped and exported
projects   List projects with entry counts and total hours
tasks      List tasks with entry counts and total hours
auto       Automatic tracking from the active window (watch, service, today, report, suggest, ...)
```

Entries live in one SQLite file, so the data stays readable with any SQLite
client and syncs as a single file.

| Setting | Default |
| --- | --- |
| Database | `~/.pytime/pytime.db` |
| Override for one run | `--db /path/to/file.db` |
| Override permanently | `export PYTIME_DB=/path/to/file.db` |

---

## Daily use

```shell
pytime start -p toolbox "write docs"
pytime status
pytime end
pytime resume            # start the same task again
```

`start` closes any entry that is still running first, so you can never
accidentally have two timers going. `status` reports the running entry and how
long it has been open; `--json` makes it script- or statusline-friendly:

```shell
pytime status --json | jq -r '.entries[0].elapsed'
```

## Recording past work

```shell
# Explicit end time.
pytime add -p toolbox "review PR" "2026-04-24 09:00" --end "2026-04-24 10:15" -c g

# Or a duration.
pytime add -p toolbox "deep work" "1405/02/04 14:00" --duration "2 hours 30 minutes" -c j
```

`-c/--calendar` picks how the dates are read (`g`/`gregorian`, `j`/`jalali`).
Without it, pytime tries Jalali first and falls back to Gregorian, preferring
whichever lands closer to now — pass `-c` explicitly when it matters.

Entries longer than five hours print a warning, since that usually means a
timer was left running.

## Editing and deleting

```shell
pytime edit --id 3 --task "rewrite README"
pytime edit --last --duration "90 minutes"
pytime edit --id 7 --start "2026-04-24 09:30" -c g

pytime delete --id 7 --yes
pytime delete --project toolbox --interval "30 days" --backup --yes
```

`--backup` exports the matching rows to an Excel file before deleting (needs
the `excel` extra). Deletion asks for confirmation unless `--yes`.

## Reports

```shell
pytime report                                   # everything
pytime report --interval "7 days"               # relative window
pytime report -p toolbox -t docs                # filter by project/task
pytime report -p '^tool' --regex                # regex filters
pytime report -s "2026-04-01" -e "2026-04-30" -c g
```

**Grouping** with `-g/--group-by` (repeatable, comma lists allowed):
`project`, `task`, `year`, `month`, `day`. Grouping by month requires year,
and by day requires month.

```shell
pytime report -g project
pytime report -g project -g year,month,day -c g
```

**Formats** with `--format`: `table` (default), `csv`, `markdown`, `json`,
`excel`. Table output ends with a totals line unless `--no-total`:

```
Total: 12.5 hours (12:30) across 9 entries
```

```shell
pytime report --format json                     # to stdout
pytime report --format markdown -o week.md
pytime report --format excel -o report.xlsx     # needs the excel extra
```

With `-o`, the "written to ..." message goes to stderr, so
`pytime report --format json | jq` stays clean.

## Summaries

```shell
pytime projects
pytime tasks -p toolbox
pytime projects --json
```

```
project | entries | hours | last_used
--------+---------+-------+-----------
toolbox | 12      | 18.25 | 2026-08-09
notes   | 3       | 2.5   | 2026-08-02
```

## Automatic tracking (`pytime auto`)

`start`/`end` require you to remember to run them. `pytime auto` instead
watches the focused window and records time on its own, from what the window
title/class say -- no browser extension or editor plugin, nothing to
remember to type. Auto entries live in their own table and never mix with
manual ones (until you choose to copy them over with `suggest --apply`).

### Setup

```shell
toolbox doctor                             # which window backend works here (see Platform support)
pytime auto service install --now          # run the watcher now and at every login
# only needed for tmux/ssh; see "Terminals and AI coding tools" below
echo 'eval "$(pytime auto shell-init bash)"' >> ~/.bashrc
```

### Day to day

```shell
pytime auto today                            # hours per project, category, and app, today
pytime auto today --days 7
pytime auto status                           # what's being tracked right now (kind, category, ...)
pytime auto report -g app -g project         # detailed, filterable, exportable
pytime auto report -g kind -g category       # time by kind and rich category
pytime auto report --kind editor -g ext      # editors only, grouped by extension
pytime auto report --category ai -g project  # AI tools, grouped by project
pytime auto suggest                          # proposed manual entries for today
pytime auto suggest --apply                  # ...added to your manual pytime entries
```

### The service

`pytime auto service` manages a systemd *user* service (no root) that runs
`pytime auto watch` from login, restarting it if it exits -- e.g. when it
starts before the desktop is ready to say which window is focused.

```shell
pytime auto service install [--now] [--interval 5] [--idle-timeout 5] [--force]
pytime auto service enable [--now]         # start at login (--now: also start it now)
pytime auto service disable [--now]        # don't start at login (--now: also stop it)
pytime auto service start | stop | restart | status
pytime auto service logs [-f]              # activity changes and pauses, from the journal
pytime auto service uninstall              # stop, disable, remove the unit file
```

The unit pins the Python it was installed with (so a virtualenv keeps
working) and the database path, and records your `PATH` (backends like
`kdotool` often live in `~/.cargo/bin`). Re-run `install --force` after
moving either. If your desktop never reaches `graphical-session.target`
(some plain X11 window managers), install with `--target default.target`.
Restart the service after editing `~/.pytime/rules.json`.

Without systemd, run `pytime auto watch` from your desktop's autostart instead.

### Pauses

The watcher stops the current entry, rather than counting the time, while:
the screen is locked (GNOME, or any desktop with the freedesktop screensaver
D-Bus interface); you've been idle longer than `--idle-timeout` minutes (GNOME,
or X11 with `xprintidle`); no window is focused; or the focused window matches
an `ignore` rule.

Suspend is not counted either. If a check comes much later than the previous
one (3× `--interval`, at least 30 seconds), the watcher assumes the machine was
asleep and ends the open entry at the last check before the jump.

If the watcher dies without cleaning up (`kill -9`, power loss, an OOM kill),
its entry doesn't keep running forever. The watcher stamps its open entry about
once a minute (`last_seen_ts`), and any entry without a stamp for 10 minutes is
ended at its last one: by `status`, `report` and the other readers, or right
away by the next `watch` that starts. `--interval` is capped at 120 seconds so a
live watcher is never mistaken for a dead one.

Only one watcher records into a database at a time: a second `pytime auto
watch` (say, run by hand while the service is running) refuses to start and
names the pid holding `<database>.watch.lock`, instead of counting every
minute twice.

### Terminals and AI coding tools

For a focused terminal, `pytime auto` doesn't trust the title: it follows the
window's process in `/proc` to each tab's shell, takes the tab you typed into
most recently, and reads what's running there and in which directory. That
directory is resolved to its git repository root:

```
claude running in ~/projects/samt/src   -> Terminal (Claude Code), project samt, category ai
opencode @ ~/projects/toolbox           -> Terminal (OpenCode), project toolbox, category ai
nvim pytime.py in ~/projects/toolbox    -> Terminal, project toolbox, file pytime.py (py)
a prompt in ~/projects/toolbox          -> Terminal, project toolbox, detail "shell"
a prompt in ~                           -> Terminal, no project
```

Claude Code, OpenCode and Codex are recognised from the foreground program or
title (including OpenCode's `OC | ...` titles), labelled `<App> (Claude Code)`,
`<App> (OpenCode)` or `<App> (Codex)`, and categorised `ai`. Other terminal
sessions default to `development` unless their window class has an
`app_categories` override.

If the tab is attached to tmux, tmux is asked which pane is active and that
pane is read the same way -- no tmux configuration needed, and `-L`/`-S`
sockets are followed.

Only the program's name (and, for terminal editors, the file's name) is
stored, never its arguments. This needs no setup, but it can't see inside
`ssh`, `screen`/`zellij` or containers, and sandboxed (Flatpak) terminals
hide their processes entirely. There the title is used -- the tmux pane's
title for ssh inside tmux, else the window's -- and `pytime auto shell-init
bash|zsh` makes the title useful: it keeps it as `<command> @ <git root>`,
and works across ssh if the remote shell runs it too:

```shell
# pytime must be on PATH when the rc file runs; from a virtualenv, use its full path:
echo 'eval "$(~/projects/toolbox/venv/bin/pytime auto shell-init bash)"' >> ~/.bashrc
```

Like the `/proc` reader, the hook only puts a command's first word in the
title. It also sets `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1` and
`OPENCODE_DISABLE_TERMINAL_TITLE=1`, since Claude Code and OpenCode would
otherwise replace the title with their conversation topic or session name
(`OC | ...`). In bash it uses bash-preexec if you have it, or a `DEBUG` trap
otherwise (replacing any `DEBUG` trap you had).

Terminal wrapper anomalies -- process wrappers that hide the real foreground
program, plus remote, multiplexer, container and Flatpak terminals where
`/proc` can't see inside -- remain a follow-up; `pytime auto probe` shows
which path was used for a window.

`pytime auto probe` on a terminal shows both what `/proc` found and the raw
title, so you can see which one was used.

### Reports, search and cleanup

`report` and `delete` take the same filters: `--id`, `-p/--project`,
`--no-project`, `--app`, `--kind` (`editor`, `terminal`, `browser`, `app`),
`--category` (any built-in or custom slug, case-insensitive), `--ext`,
`-q/--search` (substring of the captured title/file/page), `--interval`,
`-s/--start`, `-e/--end`.

```shell
pytime auto report --no-project -g app       # what the rules didn't attribute
pytime auto report --kind browser -g app     # browser entries by app
pytime auto report --category ai -g project  # AI time by project
pytime auto report -g kind -g category       # time by kind and rich category
pytime auto report -q youtube                # search captured titles
pytime auto report --min-seconds 0           # every stored entry, unfolded
pytime auto delete --app Chrome -q youtube   # preview + confirm, then delete
pytime auto delete --kind browser --yes      # delete browser entries without asking
pytime auto delete --interval "1 hour" --yes
pytime auto delete --all --yes               # every auto entry; manual entries are never touched
```

`report` folds back-to-back entries shorter than `--min-seconds` (default 10)
into the entry before them, so an alt-tab through three windows doesn't show
as three rows; totals are unchanged and stored entries are never modified.
`-g/--group-by` accepts `kind`, `category`, `app`, `project`, `ext`, `year`,
`month` and `day` (repeat it or use comma lists; month/day require year and
day requires month). Grouping by `project` alone puts everything unattributed
in one blank row -- add `-g app` to split it. `today` prints separate tables
for project, category and app (its `--json` payload includes `categories`).

### Suggested manual entries

`pytime auto suggest` turns auto entries into timesheet-style blocks: a
project's entries join across breaks shorter than `--merge-gap` (10 minutes),
a brief detour inside a stretch of work (a two-minute look at chat) is
absorbed into it, unattributed time is dropped, and blocks shorter than
`--min-block` (15 minutes) are left out. `--apply` adds them as manual
entries (task `auto-tracked`, or `-t`), skipping any block that overlaps an
existing manual entry -- so running it twice never double-counts.

### How windows are classified

There is no install-free way for a CLI to read a browser tab's real URL or an
editor's real open file -- tools that do that (WakaTime, ActivityWatch's
browser integration) rely on an editor plugin or a browser extension.
`pytime auto` works from the window title and class, with heuristics for
common apps:

- **Editors** (VS Code, any JetBrains IDE, Sublime, vim/nvim): the title's
  `file — project` (VS Code) or `project – file` (JetBrains) convention gives
  a file (and its extension) and a project. Dirty markers (`●`, `•`, ...)
  before or after a filename are stripped, and bare app titles such as
  `Visual Studio Code` leave project/detail/ext blank.
- **Terminals**: the focused tab's program and directory from `/proc` (see
  above); otherwise a `~/path` or `shell-init` title, resolved to its git root.
- **Browsers** (Chrome, Chromium, Firefox, Brave, Edge, Opera, Vivaldi):
  GitHub tabs are attributed to their repository (`… · owner/repo` →
  `repo`), GitLab tabs to their project, Jira tabs (`[ABC-12] …` or a leading
  `ABC-12 / …`, with or without the word "Jira") to the project key; other
  tabs are matched against a table of known sites (ChatGPT, Claude, Notion,
  Figma, Slack, YouTube, Gmail, Google Docs/Sheets/Calendar, Linear, Trello,
  ...). Site words match whole words only; bare browser titles and `New Tab`
  leave project/detail/ext blank.
- **Desktop apps** whose titles say nothing useful (the Claude and ChatGPT
  apps, Slack, Discord, Telegram, Obsidian, Zoom, ...) take the app itself as
  the project -- the Claude app can't tell which of your projects a
  conversation was about.
- Anything else is kind `app` and category `other`, with the raw title as
  `detail` and no project rather than a guessed one.

If a report shows a blank project or the wrong app, run `pytime auto probe`,
focus that window within 3 seconds, and compare the raw `wm_class`/`title`
with the classification.

### Kinds and categories

Every auto entry records two independent axes: **kind** says what sort of
window produced it, and **category** says what the time was spent on. The
kind comes from the window class and title parsing; the category comes from
the matched catalog app or site, or from your rules. Categories are lowercase
slugs (`^[a-z][a-z0-9_-]*$`) and can be extended with custom values in
`rules.json` (for example `learning`).

| Kind | Window / what it represents | Default category |
| --- | --- | --- |
| `editor` | Editors and IDEs; the title is parsed for a file and project. | `development` |
| `terminal` | Terminal emulators; the focused tab's program and directory come from `/proc` (or the title). | `development` |
| `browser` | Browser windows; the tab title is matched to a site, repository, or issue key. | `browsing` |
| `app` | Desktop apps recorded under their own name; chat, AI, mail, and tools may set a project. | `other` |

Built-in categories:

| Category | What it covers |
| --- | --- |
| `development` | Code editors, terminals, developer tools, code hosting, Q&A/docs, package registries, cloud/CI, notebooks and data sites; GitHub, GitLab and Jira tabs. |
| `ai` | AI assistants (Claude, ChatGPT, OpenCode, ...), AI sites and AI coding tools in a terminal (Claude Code, OpenCode, Codex). |
| `documents` | Notes, office suites, PDF viewers, calendars, planners, learning sites; Typora and WordCraft. |
| `communication` | Chat, meetings and mail apps/sites (Slack, Discord, Teams, Zoom, Thunderbird, Gmail, ...). |
| `media` | Design, audio, video, streaming and social apps/sites (Figma, GIMP, Blender, VLC, Spotify, YouTube, ...). |
| `system` | System utilities, file managers and password managers (Settings, Files, KeePassXC, ...). |
| `browsing` | Browser tabs that didn't match a known site; the default for plain-string `sites` rules. |
| `other` | Unknown apps and sites assigned `other` (Wikipedia, Reddit, shopping, ...). |

A known app's or site's own category wins over the kind default; Claude Code,
OpenCode and Codex terminal sessions become `ai` unless you override that
window class in `app_categories`.

### The built-in catalog

`pytime auto` ships with a catalog (`pytoolbox/core/activity_catalog.py`) of
about 170 apps, each listed with every window class it's known to report
(X11 class, Wayland app id, Flatpak id), the suffix it adds to titles, its
kind and its rich category:

- **Editors and IDEs:** VS Code (+ Insiders, OSS, VSCodium), Cursor,
  Windsurf, Zed, every JetBrains IDE and Android Studio, Sublime Text, Kate,
  GNOME Text Editor, gedit, Geany, Emacs, Vim/Neovim/Neovide, Lapce,
  Eclipse, NetBeans, Qt Creator, KDevelop, GNOME Builder, Spyder, RStudio,
  Arduino IDE, Godot.
- **Terminals:** GNOME Terminal, Console, Ptyxis, Konsole, Yakuake, Kitty,
  Alacritty, WezTerm, Ghostty, Foot, Tilix, Terminator, Guake, Warp, Tabby,
  Wave, Black Box and more.
- **Browsers:** Chrome, Chromium, Firefox (+ Developer Edition, Nightly),
  LibreWolf, Floorp, Zen, Brave, Edge, Opera, Vivaldi, qutebrowser, ...
- **Developer tools**, recorded under their own name with no project:
  Postman, Insomnia, Bruno, DBeaver, pgAdmin, Beekeeper Studio, MySQL
  Workbench, MongoDB Compass, Redis Insight, Docker/Podman Desktop, Lens,
  GitKraken, GitHub Desktop, Sublime Merge, Meld, Wireshark, VirtualBox,
  Remmina, FileZilla, ...
- **AI, chat, mail and notes**, whose time goes to the app as the project:
  Claude, ChatGPT, Slack, Discord, Telegram, Signal, Element, Mattermost,
  Teams, Zoom, Thunderbird/Evolution/Geary (project `Mail`), Obsidian,
  Notion, Logseq, Joplin, Zotero, ...
- **Password managers** (KeePassXC, Bitwarden, 1Password, ...) are redacted:
  their time counts, their titles are never stored.

Plus about 75 sites for browser tabs: AI assistants, code hosting, docs and
package registries (MDN, PyPI, npm, crates.io, ...), cloud and monitoring
consoles, notebooks, planning tools, mail and chat. Common words that would
misfire on unrelated pages ("linear", "meet", "zoom", "medium") are left out
on purpose.

`pytime auto rules --dump` prints everything in effect -- the catalog merged
with your `rules.json` -- in the same JSON shape `rules.json` uses
(including `app_categories` and object-form site rules), so you can search it
(`| jq`) or copy a section to adapt.

### `~/.pytime/rules.json`

Extends the built-in rules (never replaces them), so it only needs what's
missing or different; every key is optional, and `pytime auto rules`
validates the file and prints this shape:

```json
{
  "projects": {"SAMT": ["samt", "samt-backend"]},
  "ignore": {"apps": ["org.keepassxc.keepassxc"], "titles": ["bank"]},
  "redact": {"apps": ["thunderbird"], "titles": ["private"]},
  "sites": {
    "my-site.com": "My Site",
    "docs.example.com": {"project": "Docs", "category": "documents"}
  },
  "app_categories": {
    "my-editor-wm-class": "documents",
    "my-app-wm-class": "learning"
  },
  "app_projects": {"com.example.app": "Example"},
  "editor_classes": ["my-editor-wm-class"],
  "terminal_classes": [],
  "browser_classes": [],
  "app_labels": {"my-editor-wm-class": "My Editor"}
}
```

- `projects` rolls different names for one project into one: a PyCharm
  project `samt`, a terminal in `~/work/samt`, and GitHub repo
  `org/samt-backend` can all report as `SAMT`. Aliases match the detected
  project name, case-insensitively.
- `app_categories` maps a window class to a rich category slug, overriding
  the built-in category (and, for terminal classes, winning over the
  automatic Claude Code/OpenCode/Codex `ai` category). Setting a terminal
  class to its built-in default `development` does not override AI detection;
  pick another category to suppress it. Values must be lowercase slugs
  matching `[a-z][a-z0-9_-]*`; custom slugs are allowed and work with
  `--category` filtering and `-g category`.
- `sites` maps a page-title substring to a project. A plain string is
  shorthand for category `browsing`; the object form
  `{"project": "...", "category": "..."}` sets a rich category. Existing
  plain-string entries keep loading, and `rules --dump` round-trips to the
  same rules (an object-form site with category `browsing` normalizes to a
  plain string).
- `ignore` (by window class, or title regex) skips a window entirely: while
  it's focused nothing is recorded. `redact` keeps the time, kind and app but
  stores no project, title or file; its category comes from the app class's
  default, never from the title. Private and incognito browser windows are
  redacted by default.
- A malformed file or invalid category slug is reported (by `watch`, `probe`
  and `rules`) instead of silently ignored.

### Platform support

Wayland deliberately hides the focused window from ordinary programs, so each
desktop needs its own helper:

| Session | Needs |
| --- | --- |
| X11 | `xdotool` (or `xprop` as a fallback) |
| GNOME on Wayland | the [Focused Window D-Bus](https://extensions.gnome.org/extension/5592/focused-window-d-bus/) Shell extension, enabled, then log out/in |
| KDE Plasma on Wayland | [`kdotool`](https://github.com/jinliu/kdotool) |
| Sway / Hyprland | `swaymsg` / `hyprctl` (ship with the compositor) |

`xprop` is not used on Wayland even when installed: it only sees XWayland
windows and would misattribute everything else. `toolbox doctor` and
`pytime auto rules` say which backend this machine uses, or exactly what to
install if none.

## Schema

```sql
CREATE TABLE time_entries (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    project  TEXT,
    task     TEXT NOT NULL,
    start_ts REAL NOT NULL,   -- Unix timestamp
    end_ts   REAL             -- NULL while running
);

CREATE TABLE activity_entries (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    kind         TEXT NOT NULL,   -- "editor" | "terminal" | "browser" | "app"
    category     TEXT NOT NULL,   -- rich slug: "development" | "ai" | "documents" | "communication"
                                  -- | "media" | "system" | "browsing" | "other", or a custom slug
    app          TEXT NOT NULL,
    project      TEXT,
    detail       TEXT,            -- filename (editor) or page/window title
    ext          TEXT,            -- file extension, editor entries only
    start_ts     REAL NOT NULL,
    end_ts       REAL,            -- NULL while running
    last_seen_ts REAL             -- the watcher's last "still here" stamp
);
```

Existing databases from before the two-axis taxonomy migrate automatically
the next time `pytime` connects (any `pytime auto` command or `pytime auto
watch`): `kind` is added and backfilled from the old `category` column
(`editor`, `terminal` and `browser` keep their name; anything else becomes
`app`), and `category` is recomputed as a rich slug from the stored app,
project and detail. Row ids, timestamps, open entries and manual
`time_entries` are left untouched, and the migration runs only once.

Timestamps are stored as epoch seconds and rendered in the local timezone, so
the database is unambiguous across timezone changes.
