"""Turn a raw window title/class into a kind, category, project, file, and extension.

There's no reliable, install-free way for a CLI to learn a browser tab's
real URL or an editor's real file path (that needs a browser extension or an
editor plugin -- see ``docs/pytime.md``). This module works from window
*titles* instead, which every windowing system already exposes, and parses
the conventions common editors/terminals/browsers put in them. It is
necessarily heuristic: titles vary across app versions/locales/themes, so
unmatched windows fall back to a generic "other" bucket rather than a
guess presented as fact.

Defaults live in code; a user can extend (not replace) them by dropping a
JSON file at ``~/.pytime/rules.json`` -- see :func:`load_rules`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from pytoolbox.core import activity_catalog, procinfo
from pytoolbox.core.activewindow import WindowInfo
from pytoolbox.core.activity_catalog import SiteRule

# Built-in knowledge lives in activity_catalog, one entry per app; these are
# the lookups the classifier uses, derived from it.
DEFAULT_EDITOR_CLASSES = activity_catalog.classes_of("editor")
DEFAULT_TERMINAL_CLASSES = activity_catalog.classes_of("terminal")
DEFAULT_BROWSER_CLASSES = activity_catalog.classes_of("browser")
DEFAULT_APP_LABELS = activity_catalog.labels()
DEFAULT_APP_CATEGORIES = activity_catalog.app_categories()
DEFAULT_SITES = dict(activity_catalog.SITES)
DEFAULT_APP_PROJECTS = activity_catalog.app_projects()
DEFAULT_REDACT_CLASSES = activity_catalog.redacted_classes()
#: Suffixes editors/browsers append to their window title, stripped before
#: the remainder is treated as a project/page name.
_APP_SUFFIXES = activity_catalog.title_suffixes()
_EDITOR_APP_TITLES = frozenset(
    {app.name.lower() for app in activity_catalog.APPS if app.kind == "editor"}
    | {suffix for app in activity_catalog.APPS if app.kind == "editor" for suffix in app.suffixes}
)
_BROWSER_APP_TITLES = frozenset(
    {app.name.lower() for app in activity_catalog.APPS if app.kind == "browser"}
    | {suffix for app in activity_catalog.APPS if app.kind == "browser" for suffix in app.suffixes}
)
_SITE_PROJECT_CATEGORIES = {
    name.lower(): category
    for name, category in activity_catalog.site_project_categories().items()
}

#: Terminal programs that are AI coding assistants, and their label suffix.
AI_TERMINAL_LABELS = {"claude": "Claude Code", "opencode": "OpenCode", "codex": "Codex"}

_SEPARATOR_RE = re.compile(r"\s+[—–-]\s+")
_BRACKET_RE = re.compile(r"\s*\[([^\]]*)\]\s*$")
_EXT_RE = re.compile(r"\.([A-Za-z0-9_+-]{1,10})$")
_PATH_RE = re.compile(r"([~/][^\s:;]+)")
_CATEGORY_RE = re.compile(r"^[a-z][a-z0-9_-]*$")
_DIRTY_MARKERS = "●•*▪◆◦‣"
_BLANK_BROWSER_TITLES = {"new tab", "newtab", "about:blank"}

#: File extensions (``opencode.py``) must not read as an AI program name.
_AI_TITLE_PATTERNS = (
    ("claude", re.compile(r"(?<![\w./-])claude(?![\w./-])", re.I)),
    ("opencode", re.compile(r"(?<![\w./-])opencode(?![\w./-])|(?<!\w)oc\s*\|", re.I)),
    ("codex", re.compile(r"(?<![\w./-])codex(?![\w./-])", re.I)),
)


def legacy_activity_category(
    kind: str, app: str, project: Optional[str], detail: Optional[str]
) -> str:
    """Best-effort rich category for an entry stored before the two-axis taxonomy.

    Older databases stored only the window kind in the ``category`` column.
    Recover a rich category from the built-in app and site tables, without
    reading anything beyond the fields already stored on the row.
    """
    app_category = activity_catalog.category_for_stored_app(app)
    if kind == "editor":
        return app_category or "development"
    if kind == "terminal":
        app_text = (app or "").strip().lower()
        detail_text = (detail or "").strip().lower()
        for program, label in AI_TERMINAL_LABELS.items():
            label_text = label.lower()
            if app_text == label_text or f"({label_text})" in app_text:
                return "ai"
            if detail_text == program or detail_text.startswith(f"{program} "):
                return "ai"
            if detail_text == label_text or detail_text.startswith(f"{label_text} "):
                return "ai"
        return app_category or "development"
    if kind == "browser":
        if project:
            category = _SITE_PROJECT_CATEGORIES.get(project.strip().lower())
            if category:
                return category
        detail_category = _site_project(detail or "")[1]
        if detail_category:
            return detail_category
        if detail:
            lowered_detail = detail.lower()
            for needle, rule in DEFAULT_SITES.items():
                if _site_matches(needle, lowered_detail):
                    return rule.category
        return app_category or "browsing"
    if kind == "app":
        return app_category or "other"
    return "other"


def _strip_dirty_markers(text: str) -> str:
    text = text.strip()
    while text:
        stripped = text.strip(_DIRTY_MARKERS).strip()
        if stripped == text:
            break
        text = stripped
    return text


def _strip_app_suffix(text: str) -> str:
    lowered = text.lower()
    for suffix in _APP_SUFFIXES:
        for dash in ("-", "—", "–"):
            marker = f" {dash} {suffix}"
            if lowered.endswith(marker):
                return text[: -len(marker)].strip()
    return text.strip()


def _is_bare_app_title(text: str, titles: frozenset[str]) -> bool:
    lowered = text.strip().lower()
    return not lowered or lowered in titles


def _extension_of(filename: str) -> str:
    match = _EXT_RE.search(filename.strip())
    return match.group(1).lower() if match else ""


@dataclass(frozen=True)
class Classified:
    """The result of classifying one :class:`WindowInfo`."""

    kind: str  #: "editor" | "terminal" | "browser" | "app"
    category: str  #: rich category slug, e.g. "development" | "ai" | "other"
    app: str
    project: str
    detail: str
    ext: str


#: Title patterns (regex, case-insensitive) redacted by default: private and
#: incognito browser windows still count toward time, but nothing about
#: which page it was is stored.
DEFAULT_REDACT_TITLES = [r"incognito", r"private browsing", r"inprivate"]


class RulesError(ValueError):
    """``~/.pytime/rules.json`` exists but can't be used as written."""


@dataclass(frozen=True)
class Rules:
    """Effective classification rules: defaults merged with user overrides."""

    editor_classes: set = field(default_factory=lambda: set(DEFAULT_EDITOR_CLASSES))
    terminal_classes: set = field(default_factory=lambda: set(DEFAULT_TERMINAL_CLASSES))
    browser_classes: set = field(default_factory=lambda: set(DEFAULT_BROWSER_CLASSES))
    app_labels: dict = field(default_factory=lambda: dict(DEFAULT_APP_LABELS))
    app_categories: dict = field(default_factory=lambda: dict(DEFAULT_APP_CATEGORIES))
    #: Window classes whose user-provided category differs from the built-in default.
    app_category_overrides: set = field(default_factory=set)
    sites: dict = field(default_factory=lambda: dict(DEFAULT_SITES))
    app_projects: dict = field(default_factory=lambda: dict(DEFAULT_APP_PROJECTS))
    #: lowercased alias -> canonical project name.
    projects: dict = field(default_factory=dict)
    ignore_classes: set = field(default_factory=set)
    ignore_titles: list = field(default_factory=list)
    redact_classes: set = field(default_factory=lambda: set(DEFAULT_REDACT_CLASSES))
    redact_titles: list = field(default_factory=lambda: [re.compile(p, re.I) for p in DEFAULT_REDACT_TITLES])


def default_rules_path() -> Path:
    """Where a user's rule overrides live, next to the pytime database."""
    return Path.home() / ".pytime" / "rules.json"


def _compile_patterns(patterns: list, key: str) -> list:
    compiled = []
    for pattern in patterns:
        try:
            compiled.append(re.compile(pattern, re.I))
        except re.error as exc:
            raise RulesError(f"Invalid regex {pattern!r} in {key}: {exc}") from exc
    return compiled


def _validate_category(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise RulesError(f"Invalid category {value!r} for {where}: must be a lowercase slug.")
    category = value.strip()
    if not _CATEGORY_RE.fullmatch(category):
        raise RulesError(
            f"Invalid category {value!r} for {where}: must match {_CATEGORY_RE.pattern}."
        )
    return category


def _parse_site_rule(key: str, value: object) -> SiteRule:
    if isinstance(value, str):
        project = value.strip()
        if not project:
            raise RulesError(f"Invalid site rule for {key!r}: project must not be empty.")
        return SiteRule(project=project, category="browsing")
    if isinstance(value, dict):
        project = value.get("project")
        category = value.get("category")
        if not isinstance(project, str) or not project.strip():
            raise RulesError(f"Invalid site rule for {key!r}: 'project' must be a non-empty string.")
        if category is None:
            raise RulesError(f"Invalid site rule for {key!r}: 'category' is required.")
        validated = _validate_category(category, f"sites.{key}.category")
        return SiteRule(project=project.strip(), category=validated)
    raise RulesError(
        f"Invalid site rule for {key!r}: expected a project string or an object with project and category."
    )


def load_rules(path: Optional[Path] = None) -> Rules:
    """Build the effective rule set: defaults, extended by an optional JSON file.

    The override file adds to the defaults rather than replacing them; every
    key is optional::

        {
          "editor_classes": [...], "terminal_classes": [...], "browser_classes": [...],
          "app_labels": {"wm_class": "Label"},
          "app_categories": {"wm_class": "category-slug"},
          "sites": {
            "substring": "Project",
            "other-substring": {"project": "Project", "category": "category-slug"}
          },
          "app_projects": {"wm_class": "Project"},
          "projects": {"Canonical": ["alias", "other-alias"]},
          "ignore": {"apps": ["wm_class"], "titles": ["regex"]},
          "redact": {"apps": ["wm_class"], "titles": ["regex"]}
        }

    Raises :class:`RulesError` when the file exists but is malformed, so a
    typo is reported instead of silently falling back to the defaults.
    """
    rules = Rules()
    path = path or default_rules_path()
    if not path.is_file():
        return rules
    try:
        overrides = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RulesError(f"Could not read {path}: {exc}") from exc
    if not isinstance(overrides, dict):
        raise RulesError(f"{path} must contain a JSON object.")

    rules.editor_classes.update(c.lower() for c in overrides.get("editor_classes", []))
    rules.terminal_classes.update(c.lower() for c in overrides.get("terminal_classes", []))
    rules.browser_classes.update(c.lower() for c in overrides.get("browser_classes", []))
    rules.app_labels.update({k.lower(): v for k, v in overrides.get("app_labels", {}).items()})

    raw_app_categories = overrides.get("app_categories", {})
    if not isinstance(raw_app_categories, dict):
        raise RulesError("app_categories must be a JSON object mapping app classes to categories.")
    for cls_name, category in raw_app_categories.items():
        key = str(cls_name).lower()
        validated = _validate_category(category, f"app_categories.{cls_name}")
        if validated != DEFAULT_APP_CATEGORIES.get(key):
            rules.app_category_overrides.add(key)
        rules.app_categories[key] = validated

    raw_sites = overrides.get("sites", {})
    if not isinstance(raw_sites, dict):
        raise RulesError("sites must be a JSON object.")
    for key, value in raw_sites.items():
        rules.sites[str(key).lower()] = _parse_site_rule(str(key), value)

    rules.app_projects.update({k.lower(): v for k, v in overrides.get("app_projects", {}).items()})
    for canonical, aliases in overrides.get("projects", {}).items():
        if isinstance(aliases, str):
            aliases = [aliases]
        for alias in [canonical, *aliases]:
            rules.projects[alias.lower()] = canonical
    for key, classes, titles in (
        ("ignore", rules.ignore_classes, rules.ignore_titles),
        ("redact", rules.redact_classes, rules.redact_titles),
    ):
        section = overrides.get(key, {})
        classes.update(c.lower() for c in section.get("apps", []))
        known = {pattern.pattern for pattern in titles}
        titles.extend(
            pattern
            for pattern in _compile_patterns(section.get("titles", []), f"{key}.titles")
            if pattern.pattern not in known
        )
    return rules


def _site_to_json(rule: object) -> object:
    if isinstance(rule, str):
        return rule
    if rule.category == "browsing":
        return rule.project
    return {"project": rule.project, "category": rule.category}


def rules_to_json(rules: Rules) -> dict:
    """The rules as a ``rules.json``-shaped dict; loading it back gives the same rules."""
    projects: dict[str, list[str]] = {}
    for alias, canonical in rules.projects.items():
        if alias != canonical.lower():
            projects.setdefault(canonical, []).append(alias)
        else:
            projects.setdefault(canonical, [])
    return {
        "editor_classes": sorted(rules.editor_classes),
        "terminal_classes": sorted(rules.terminal_classes),
        "browser_classes": sorted(rules.browser_classes),
        "app_labels": dict(sorted(rules.app_labels.items())),
        "app_categories": dict(sorted(rules.app_categories.items())),
        "app_projects": dict(sorted(rules.app_projects.items())),
        "sites": {key: _site_to_json(rule) for key, rule in rules.sites.items()},
        "projects": {name: sorted(aliases) for name, aliases in projects.items()},
        "ignore": {"apps": sorted(rules.ignore_classes), "titles": [p.pattern for p in rules.ignore_titles]},
        "redact": {"apps": sorted(rules.redact_classes), "titles": [p.pattern for p in rules.redact_titles]},
    }


def privacy_action(win: WindowInfo, rules: Rules) -> str:
    """Return ``"ignore"``, ``"redact"`` or ``""`` for a window."""
    wm_class = (win.wm_class or "").lower()
    title = win.title or ""
    if wm_class in rules.ignore_classes or any(p.search(title) for p in rules.ignore_titles):
        return "ignore"
    if wm_class in rules.redact_classes or any(p.search(title) for p in rules.redact_titles):
        return "redact"
    return ""


def _without_bracket(part: str) -> str:
    return _BRACKET_RE.sub("", part).strip()


def _clean_editor_title(title: str) -> str:
    return _strip_dirty_markers(_strip_app_suffix(_strip_dirty_markers(title)))


def _parse_editor_title(title: str, project_first: bool) -> tuple[str, str]:
    """Return ``(project, file)`` from an editor title, in either order.

    VS Code writes ``file — project``; JetBrains IDEs write ``project – file``
    (optionally ``project [~/path]``). Whichever part carries a file
    extension is taken as the file, so the order only matters as a fallback
    when no part does (a welcome screen, a settings tab, ...).
    """
    text = _clean_editor_title(title)
    if _is_bare_app_title(text, _EDITOR_APP_TITLES):
        return "", ""
    parts = [_strip_dirty_markers(part) for part in _SEPARATOR_RE.split(text)]
    parts = [part for part in parts if part]
    if not parts:
        return "", ""

    file_part = next((part for part in parts if _extension_of(_without_bracket(part))), None)
    if file_part is not None:
        rest = [part for part in parts if part is not file_part]
        project = _without_bracket(rest[0]) if rest else ""
        if not project:
            for part in parts:
                bracket = _BRACKET_RE.search(part)
                if bracket:
                    project = Path(bracket.group(1).rstrip("/")).name
                    break
        return project, _without_bracket(file_part).rsplit("/", 1)[-1]

    if len(parts) == 1:
        return _without_bracket(parts[0]), ""
    project, detail = (parts[0], parts[1]) if project_first else (parts[1], parts[0])
    return _without_bracket(project), _without_bracket(detail)


def _classify_editor(win: WindowInfo, app: str, category: str, project_first: bool = False) -> Classified:
    project, file_part = _parse_editor_title(win.title, project_first)
    return Classified(
        kind="editor",
        category=category,
        app=app,
        project=project,
        detail=file_part,
        ext=_extension_of(file_part),
    )


#: Title written by ``pytime auto shell-init``: ``<command> @ <project dir>``.
_COMMAND_TITLE_RE = re.compile(r"^(?P<cmd>.+?) @ (?P<path>[~/].*)$")


def _ai_terminal_key(text: str) -> str:
    for key, pattern in _AI_TITLE_PATTERNS:
        if pattern.search(text):
            return key
    return ""


def _terminal_label(app: str, ai_key: str) -> str:
    return f"{app} ({AI_TERMINAL_LABELS[ai_key]})" if ai_key else app


def _terminal_category(base_category: str, override: Optional[str], ai_key: str) -> str:
    if override is not None:
        return override
    if ai_key:
        return "ai"
    return base_category


def project_root_name(path_text: str) -> str:
    """Name of the git repository containing ``path_text``, else its last part.

    Lets a terminal sitting in ``~/projects/toolbox/pytoolbox/core`` count as
    project ``toolbox``. Only consults the filesystem when the path exists
    on this machine; never walks above the home directory.
    """
    raw = path_text.rstrip("/") or path_text
    candidate = Path(raw).expanduser()
    try:
        current = candidate.resolve() if candidate.is_dir() else None
        home = Path.home().resolve()
    except OSError:
        current = None
    if current is not None:
        if current == home:
            return ""
        for directory in (current, *current.parents):
            if directory == home or directory == directory.parent:
                break
            if (directory / ".git").exists():
                return directory.name
    name = Path(raw).name
    return "" if name in ("", "~") else name


def _classify_terminal(win: WindowInfo, app: str, base_category: str, override: Optional[str]) -> Classified:
    """What the focused tab runs, and where; from /proc when possible, else its title."""
    context = procinfo.terminal_context(win.pid)
    if context is not None and context.program in procinfo.PASSTHROUGH and context.title:
        # ssh inside tmux: the pane's own title is the only clue left.
        return _classify_terminal_title(
            WindowInfo(title=context.title, wm_class=win.wm_class), app, base_category, override
        )
    if context is not None and context.program not in procinfo.PASSTHROUGH:
        detail = f"{context.program} {context.file}".strip() if context.program else "shell"
        ai_key = context.program if context.program in AI_TERMINAL_LABELS else ""
        return Classified(
            kind="terminal",
            category=_terminal_category(base_category, override, ai_key),
            app=_terminal_label(app, ai_key),
            project=project_root_name(context.cwd),
            detail=detail,
            ext=_extension_of(context.file),
        )
    return _classify_terminal_title(win, app, base_category, override)


def _classify_terminal_title(win: WindowInfo, app: str, base_category: str, override: Optional[str]) -> Classified:
    title = win.title.strip()
    match = _COMMAND_TITLE_RE.match(title)
    ai_key = ""
    if match:
        command = match.group("cmd").strip()
        path_text = match.group("path").strip()
        words = command.split()
        program = Path(words[0]).name.lower() if words else ""
        if program in AI_TERMINAL_LABELS:
            ai_key = program
            detection_text = ""
        elif program in procinfo.TERMINAL_EDITORS:
            # The remaining arguments are file names (e.g. ``nvim opencode.py``).
            detection_text = ""
        else:
            detection_text = command
    else:
        command, program = "", ""
        path_match = _PATH_RE.search(title)
        path_text = path_match.group(1) if path_match else ""
        detection_text = title.replace(path_text, "") if path_text else title
    if not ai_key:
        ai_key = _ai_terminal_key(detection_text)

    project = project_root_name(path_text) if path_text else ""
    detail, ext = (command or title), ""
    if program in procinfo.TERMINAL_EDITORS and len(command.split()) > 1:
        detail = command.split()[-1].rsplit("/", 1)[-1]
        ext = _extension_of(detail)
    return Classified(
        kind="terminal",
        category=_terminal_category(base_category, override, ai_key),
        app=_terminal_label(app, ai_key),
        project=project,
        detail=detail,
        ext=ext,
    )


def _site_matches(needle: str, lowered: str) -> bool:
    # Whole-word match, so "claude" hits "Claude Code" but a site name never
    # matches inside an unrelated longer word.
    return re.search(rf"(?<![\w]){re.escape(needle)}(?![\w])", lowered) is not None


#: GitHub tab titles name the repository: "Title · Issue #1 · owner/repo",
#: "path at main · owner/repo", or a repo home page's "owner/repo: about".
_GITHUB_TRAILING_RE = re.compile(r"·\s*[\w.-]+/(?P<repo>[\w.-]+)\s*$")
_GITHUB_LEADING_RE = re.compile(r"^(?:github - )?[\w.-]+/(?P<repo>[\w.-]+)(?::\s|$)", re.I)
#: GitLab: "Issues · group / sub / project · GitLab" or "project · GitLab".
_GITLAB_RE = re.compile(r"(?:^|·)\s*(?P<path>[^·]+?)\s*·\s*gitlab\s*$", re.I)
#: Jira: "[ABC-123] Title" or a leading "ABC-123 / Title" / "ABC-123: Title".
_JIRA_BRACKET_RE = re.compile(r"\[(?P<key>[A-Z][A-Z0-9]+)-\d+\]")
_JIRA_LEADING_RE = re.compile(r"^\s*(?P<key>[A-Z][A-Z0-9]+)-\d+(?=\s*[/:])")


def _site_project(page_title: str) -> tuple[str, str]:
    """A repository or issue-tracker project named in the tab title, and its category."""
    for pattern in (_GITHUB_TRAILING_RE, _GITHUB_LEADING_RE):
        match = pattern.search(page_title)
        if match:
            return match.group("repo"), "development"
    match = _GITLAB_RE.search(page_title)
    if match:
        return match.group("path").split("/")[-1].strip(), "development"
    for pattern in (_JIRA_BRACKET_RE, _JIRA_LEADING_RE):
        match = pattern.search(page_title)
        if match:
            return match.group("key"), "development"
    return "", ""


def _classify_browser(
    win: WindowInfo, rules: Rules, app: str, base_category: str, override: Optional[str]
) -> Classified:
    page_title = _strip_dirty_markers(_strip_app_suffix(_strip_dirty_markers(win.title)))
    if _is_bare_app_title(page_title, _BROWSER_APP_TITLES) or page_title.lower() in _BLANK_BROWSER_TITLES:
        page_title = ""
    project, category = _site_project(page_title)
    if not project:
        lowered = page_title.lower()
        for needle, rule in rules.sites.items():
            if _site_matches(needle, lowered):
                project = rule.project
                category = rule.category
                break
    if not category:
        category = override if override is not None else base_category
    return Classified(kind="browser", category=category, app=app, project=project, detail=page_title, ext="")


#: Invisible characters: bidi controls (LRM/RLM, embeddings, isolates) that
#: Chrome wraps right-to-left titles in, and zero-width spaces such as the
#: one inside Edge's "Microsoft\u200bEdge". Either would hide the browser's
#: suffix from an ``endswith`` check.
_BIDI_CONTROLS_RE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

#: Control characters (C0, DEL, C1, line/paragraph separators). A window title
#: is attacker-influenced -- a web page picks its own -- and what we derive
#: from it is later echoed to a terminal, so an escape sequence in it must not
#: survive.
_WHITESPACE_CONTROLS_RE = re.compile("[\t\n\r\v\f\u2028\u2029]+")
_CONTROLS_RE = re.compile("[\x00-\x1f\x7f-\x9f]")


def _strip_controls(text: str) -> str:
    return _CONTROLS_RE.sub("", _WHITESPACE_CONTROLS_RE.sub(" ", text))


def _category_for_class(rules: Rules, wm_class: str, kind: str) -> str:
    return rules.app_categories.get(
        wm_class, activity_catalog.DEFAULT_CATEGORY_BY_KIND.get(kind, "other")
    )


def _override_for_class(rules: Rules, wm_class: str) -> Optional[str]:
    if wm_class in rules.app_category_overrides:
        return rules.app_categories.get(wm_class)
    return None


def _classify(win: WindowInfo, rules: Rules) -> Classified:
    wm_class = (win.wm_class or "").lower()
    app = rules.app_labels.get(wm_class, win.wm_class or "Unknown")

    is_jetbrains = wm_class.startswith("jetbrains-")
    if is_jetbrains and wm_class not in rules.app_labels:
        app = "JetBrains " + wm_class[len("jetbrains-"):].replace("-", " ").title()
    if wm_class in rules.editor_classes or is_jetbrains:
        category = _category_for_class(rules, wm_class, "editor")
        return _classify_editor(win, app, category, project_first=is_jetbrains)
    if wm_class in rules.terminal_classes:
        base = _category_for_class(rules, wm_class, "terminal")
        return _classify_terminal(
            win, app if app != "Unknown" else "Terminal", base, _override_for_class(rules, wm_class)
        )
    if wm_class in rules.browser_classes:
        base = _category_for_class(rules, wm_class, "browser")
        return _classify_browser(
            win, rules, app if app != "Unknown" else "Browser", base, _override_for_class(rules, wm_class)
        )
    project = rules.app_projects.get(wm_class, "")
    if project and wm_class not in rules.app_labels:
        app = project
    category = _category_for_class(rules, wm_class, "app")
    return Classified(kind="app", category=category, app=app, project=project, detail=win.title.strip(), ext="")


def classify_window(win: WindowInfo, rules: Optional[Rules] = None) -> Optional[Classified]:
    """Classify a raw window into a kind, category, app, project, file/page, and extension.

    Returns ``None`` for a window the rules say to ignore. A redacted window
    keeps its kind and app (so the time still counts) but loses everything
    derived from its title, including its category.
    """
    rules = rules or Rules()
    title = _strip_controls(_BIDI_CONTROLS_RE.sub("", win.title or "")).strip()
    win = WindowInfo(title=title, wm_class=win.wm_class, pid=win.pid)
    action = privacy_action(win, rules)
    if action == "ignore":
        return None
    classified = _classify(win, rules)
    # Not everything in it comes from the title (procinfo reads /proc), so
    # clean the result rather than only the input.
    classified = Classified(
        kind=_strip_controls(classified.kind),
        category=_strip_controls(classified.category),
        app=_strip_controls(classified.app),
        project=_strip_controls(classified.project),
        detail=_strip_controls(classified.detail),
        ext=_strip_controls(classified.ext),
    )
    if action == "redact":
        wm_class = (win.wm_class or "").lower()
        return Classified(
            kind=classified.kind,
            category=_category_for_class(rules, wm_class, classified.kind),
            app=classified.app,
            project="",
            detail="",
            ext="",
        )
    canonical = rules.projects.get(classified.project.lower()) if classified.project else None
    if canonical:
        classified = Classified(
            kind=classified.kind,
            category=classified.category,
            app=classified.app,
            project=canonical,
            detail=classified.detail,
            ext=classified.ext,
        )
    return classified
