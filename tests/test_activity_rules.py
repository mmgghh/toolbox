"""Tests for window-title classification heuristics (``pytime auto``)."""

from __future__ import annotations

import json

import pytest

from pytoolbox.core.activewindow import WindowInfo
from pytoolbox.core.activity_catalog import SiteRule
from pytoolbox.core.activity_rules import (
    AI_TERMINAL_LABELS,
    RulesError,
    classify_window,
    legacy_activity_category,
    load_rules,
    rules_to_json,
)


def test_classify_vscode_title_with_em_dash():
    win = WindowInfo(title="pytime.py — toolbox", wm_class="code")
    result = classify_window(win)
    assert result.kind == "editor"
    assert result.category == "development"
    assert result.app == "VS Code"
    assert result.project == "toolbox"
    assert result.detail == "pytime.py"
    assert result.ext == "py"


def test_classify_vscode_title_strips_dirty_marker_and_app_suffix():
    win = WindowInfo(title="● pytime.py — toolbox - Visual Studio Code", wm_class="code")
    result = classify_window(win)
    assert result.kind == "editor"
    assert result.category == "development"
    assert result.project == "toolbox"
    assert result.detail == "pytime.py"
    assert result.ext == "py"


def test_classify_pycharm_ce_project_first_title():
    win = WindowInfo(title="toolbox – pytime.py", wm_class="jetbrains-pycharm-ce")
    result = classify_window(win)
    assert result.kind == "editor"
    assert result.category == "development"
    assert result.app == "PyCharm CE"
    assert result.project == "toolbox"
    assert result.detail == "pytime.py"
    assert result.ext == "py"


def test_classify_jetbrains_title_with_path_bracket():
    win = WindowInfo(title="toolbox [~/projects/toolbox] – pytoolbox/pytime.py", wm_class="jetbrains-pycharm")
    result = classify_window(win)
    assert result.project == "toolbox"
    assert result.detail == "pytime.py"
    assert result.ext == "py"


def test_classify_unknown_jetbrains_product_is_still_an_editor():
    win = WindowInfo(title="shop – main.go", wm_class="jetbrains-fleet")
    result = classify_window(win)
    assert result.kind == "editor"
    assert result.category == "development"
    assert result.app == "JetBrains Fleet"
    assert result.project == "shop"
    assert result.ext == "go"


def test_classify_jetbrains_without_open_file_uses_project_first():
    win = WindowInfo(title="toolbox – Settings", wm_class="jetbrains-pycharm-ce")
    result = classify_window(win)
    assert result.project == "toolbox"
    assert result.detail == "Settings"
    assert result.ext == ""


def test_classify_terminal_extracts_project_from_path():
    win = WindowInfo(title="user@host: ~/toolbox", wm_class="gnome-terminal-server")
    result = classify_window(win)
    assert result.kind == "terminal"
    assert result.category == "development"
    assert result.app == "Terminal"
    assert result.project == "toolbox"
    assert result.ext == ""


def test_classify_terminal_flags_claude_code():
    win = WindowInfo(title="running claude in ~/toolbox", wm_class="alacritty")
    result = classify_window(win)
    assert result.kind == "terminal"
    assert result.category == "ai"
    assert "Claude Code" in result.app
    assert result.project == "toolbox"


def test_classify_browser_matches_known_site():
    win = WindowInfo(title="ChatGPT - Google Chrome", wm_class="google-chrome")
    result = classify_window(win)
    assert result.kind == "browser"
    assert result.category == "ai"
    assert result.app == "Chrome"
    assert result.project == "ChatGPT"
    assert result.detail == "ChatGPT"


def test_classify_browser_matches_claude_code_page():
    win = WindowInfo(title="Claude Code - Google Chrome", wm_class="google-chrome")
    result = classify_window(win)
    assert result.project == "Claude"
    assert result.category == "ai"


def test_classify_browser_site_needs_whole_word():
    win = WindowInfo(title="Reading about claudetown - Google Chrome", wm_class="google-chrome")
    assert classify_window(win).project == ""


def test_classify_browser_strips_bidi_marks_around_rtl_title():
    win = WindowInfo(title="‎‫خانه - Google Chrome‬‎", wm_class="google-chrome")
    result = classify_window(win)
    assert result.detail == "خانه"
    assert result.project == ""


def test_classify_browser_new_tab_has_empty_detail():
    win = WindowInfo(title="Google Chrome", wm_class="google-chrome")
    result = classify_window(win)
    assert result.detail == ""
    assert result.project == ""
    assert result.ext == ""
    assert result.category == "browsing"

    new_tab = classify_window(WindowInfo(title="New Tab - Google Chrome", wm_class="google-chrome"))
    assert (new_tab.project, new_tab.detail, new_tab.ext) == ("", "", "")


def test_classify_browser_unknown_site_leaves_project_blank():
    win = WindowInfo(title="Some Random Page - Google Chrome", wm_class="google-chrome")
    result = classify_window(win)
    assert result.kind == "browser"
    assert result.category == "browsing"
    assert result.project == ""
    assert result.detail == "Some Random Page"


def test_classify_claude_desktop_app_uses_app_as_project():
    win = WindowInfo(title="Claude", wm_class="com.anthropic.Claude")
    result = classify_window(win)
    assert result.kind == "app"
    assert result.category == "ai"
    assert result.app == "Claude"
    assert result.project == "Claude"


def test_app_projects_override(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"app_projects": {"com.example.Notes": "Notes"}}), encoding="utf-8")
    result = classify_window(WindowInfo(title="x", wm_class="com.example.Notes"), load_rules(path))
    assert result.kind == "app"
    assert result.category == "other"
    assert result.project == "Notes"


def test_classify_unknown_app_falls_back_to_other():
    win = WindowInfo(title="whatever", wm_class="some-random-app")
    result = classify_window(win)
    assert result.kind == "app"
    assert result.category == "other"
    assert result.app == "some-random-app"
    assert result.project == ""
    assert result.detail == "whatever"


def test_classify_typora_and_wordcraft_and_opencode():
    typora = classify_window(WindowInfo("معماری-سامانه.md• - Typora", "typora"))
    assert (typora.kind, typora.category, typora.project, typora.detail, typora.ext) == (
        "editor", "documents", "", "معماری-سامانه.md", "md"
    )
    opencode = classify_window(WindowInfo("OpenCode", "ai.opencode.desktop"))
    assert (opencode.kind, opencode.category, opencode.app, opencode.project) == (
        "app", "ai", "OpenCode", "OpenCode"
    )
    wordcraft = classify_window(WindowInfo("NWMS-1 - WordCraft", "ai.storyteller.wordcraft"))
    assert (wordcraft.kind, wordcraft.category, wordcraft.app, wordcraft.project) == (
        "app", "documents", "WordCraft", "WordCraft"
    )


def test_jira_keys_without_the_word_jira_and_single_gitlab():
    jira = classify_window(WindowInfo("[NWMS-6871] title - Chrome", "google-chrome"))
    assert (jira.kind, jira.category, jira.project) == ("browser", "development", "NWMS")
    leading = classify_window(WindowInfo("NWMS-6821 / title", "google-chrome"))
    assert leading.project == "NWMS"
    gitlab = classify_window(WindowInfo("Vosool Ejra Maliat · GitLab", "google-chrome"))
    assert (gitlab.project, gitlab.category) == ("Vosool Ejra Maliat", "development")


def test_jira_leading_pattern_does_not_claim_ordinary_title_prefixes():
    for title in ("COVID-19 Dashboard - Google Chrome", "ISO-8601 date format - Google Chrome"):
        result = classify_window(WindowInfo(title, "google-chrome"))
        assert result.project == "", title
        assert result.category == "browsing", title


def test_rules_categories_and_sites_object(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({
        "app_categories": {"google-chrome": "documents", "my-app": "learning"},
        "sites": {"my-site.com": {"project": "My Site", "category": "learning"}},
    }), encoding="utf-8")
    rules = load_rules(path)
    assert {"google-chrome", "my-app"} <= rules.app_category_overrides
    assert classify_window(WindowInfo("My Site page", "google-chrome"), rules).category == "documents"
    assert classify_window(WindowInfo("hello", "my-app"), rules).category == "learning"
    assert classify_window(WindowInfo("Something - my-site.com", "google-chrome"), rules).category == "learning"
    dumped = rules_to_json(rules)
    assert dumped["app_categories"]["google-chrome"] == "documents"
    assert dumped["sites"]["my-site.com"] == {"project": "My Site", "category": "learning"}
    roundtrip = tmp_path / "roundtrip.json"
    roundtrip.write_text(json.dumps(dumped), encoding="utf-8")
    assert rules_to_json(load_rules(roundtrip)) == dumped


def test_rules_plain_string_sites_default_to_browsing(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"sites": {"example.com": "Example"}}), encoding="utf-8")
    rules = load_rules(path)
    site = rules.sites["example.com"]
    assert isinstance(site, SiteRule)
    assert (site.project, site.category) == ("Example", "browsing")
    assert rules_to_json(rules)["sites"]["example.com"] == "Example"
    result = classify_window(WindowInfo("Welcome - example.com", "google-chrome"), rules)
    assert (result.project, result.category) == ("Example", "browsing")


def test_rules_builtin_category_value_is_not_an_override(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"app_categories": {"google-chrome": "browsing"}}), encoding="utf-8")
    rules = load_rules(path)
    assert "google-chrome" not in rules.app_category_overrides


@pytest.mark.parametrize("value", ["AI", "", "bad slug", "1bad", "-bad"])
def test_invalid_category_values_raise_rules_error(tmp_path, value):
    path = tmp_path / "rules.json"
    for payload in (
        {"app_categories": {"my-app": value}},
        {"sites": {"my-site.com": {"project": "My Site", "category": value}}},
    ):
        path.write_text(json.dumps(payload), encoding="utf-8")
        with pytest.raises(RulesError):
            load_rules(path)


@pytest.mark.parametrize(
    "value",
    [123, [], {}, {"project": "My Site"}, {"category": "ai"}, {"project": "", "category": "ai"}],
)
def test_invalid_site_shapes_raise_rules_error(tmp_path, value):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"sites": {"my-site.com": value}}), encoding="utf-8")
    with pytest.raises(RulesError):
        load_rules(path)


def test_app_category_override_wins_for_terminal_class(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"app_categories": {"kitty": "system"}}), encoding="utf-8")
    result = classify_window(WindowInfo("opencode @ ~/projects/toolbox", "kitty"), load_rules(path))
    assert (result.kind, result.category, result.app) == ("terminal", "system", "Kitty (OpenCode)")


def test_load_rules_without_override_file_returns_defaults(tmp_path):
    rules = load_rules(tmp_path / "missing.json")
    assert "code" in rules.editor_classes
    assert "chatgpt" in rules.sites
    assert isinstance(rules.sites["chatgpt"], SiteRule)
    assert rules.app_categories["typora"] == "documents"


def test_load_rules_merges_override_file(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(
        json.dumps(
            {
                "editor_classes": ["my-editor"],
                "app_labels": {"my-editor": "My Editor"},
                "sites": {"my-site.com": "My Site"},
            }
        ),
        encoding="utf-8",
    )
    rules = load_rules(path)
    assert "my-editor" in rules.editor_classes
    assert "code" in rules.editor_classes  # defaults still present
    assert rules.app_labels["my-editor"] == "My Editor"
    assert rules.sites["my-site.com"].project == "My Site"
    assert rules.sites["my-site.com"].category == "browsing"
    assert "chatgpt" in rules.sites  # defaults still present

    win = WindowInfo(title="notes.txt — scratch", wm_class="my-editor")
    result = classify_window(win, rules)
    assert result.kind == "editor"
    assert result.category == "development"
    assert result.app == "My Editor"


def test_load_rules_reports_malformed_override_file(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(RulesError, match="Could not read"):
        load_rules(path)


def test_load_rules_reports_bad_regex(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"ignore": {"titles": ["("]}}), encoding="utf-8")
    with pytest.raises(RulesError, match="ignore.titles"):
        load_rules(path)


def test_project_aliases_map_to_canonical_name(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"projects": {"SAMT": ["samt", "samt-backend"]}}), encoding="utf-8")
    rules = load_rules(path)
    editor = classify_window(WindowInfo("samt – main.py", "jetbrains-pycharm-ce"), rules)
    browser = classify_window(WindowInfo("Fix it · Issue #3 · org/samt-backend - Google Chrome", "google-chrome"), rules)
    assert editor.project == "SAMT"
    assert browser.project == "SAMT"
    assert browser.category == "development"


def test_ignore_rules_drop_the_window(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"ignore": {"apps": ["org.keepassxc.KeePassXC"], "titles": ["bank"]}}), encoding="utf-8")
    rules = load_rules(path)
    assert classify_window(WindowInfo("Passwords", "org.keepassxc.KeePassXC"), rules) is None
    assert classify_window(WindowInfo("My Bank - Google Chrome", "google-chrome"), rules) is None
    assert classify_window(WindowInfo("News - Google Chrome", "google-chrome"), rules) is not None


def test_incognito_windows_are_redacted_by_default():
    result = classify_window(WindowInfo("YouTube - Google Chrome (Incognito)", "google-chrome"))
    assert result.kind == "browser"
    assert result.category == "browsing"  # not the title-derived "media"
    assert result.app == "Chrome"
    assert (result.project, result.detail, result.ext) == ("", "", "")


def test_github_titles_give_the_repository():
    cases = {
        "Add auto tracking · Pull Request #7 · mmgghh/toolbox - Google Chrome": "toolbox",
        "toolbox/pytoolbox/pytime.py at main · mmgghh/toolbox - Google Chrome": "toolbox",
        "mmgghh/toolbox: Small CLI tools - Google Chrome": "toolbox",
        "GitHub - mmgghh/toolbox: Small CLI tools - Google Chrome": "toolbox",
    }
    for title, repo in cases.items():
        result = classify_window(WindowInfo(title, "google-chrome"))
        assert result.project == repo, title
        assert result.category == "development", title


def test_gitlab_and_jira_titles():
    gitlab = classify_window(WindowInfo("Issues · group / sub / shop · GitLab - Google Chrome", "google-chrome"))
    jira = classify_window(WindowInfo("[SAMT-42] Fix login - Jira - Google Chrome", "google-chrome"))
    assert gitlab.project == "shop"
    assert gitlab.category == "development"
    assert jira.project == "SAMT"
    assert jira.category == "development"


def test_bare_editor_and_browser_titles_have_blank_project_detail():
    editor = classify_window(WindowInfo("Visual Studio Code", "code"))
    assert (editor.kind, editor.category, editor.project, editor.detail, editor.ext) == (
        "editor", "development", "", "", ""
    )
    browser = classify_window(WindowInfo("Google Chrome", "google-chrome"))
    assert (browser.kind, browser.category, browser.project, browser.detail, browser.ext) == (
        "browser", "browsing", "", "", ""
    )


def test_terminal_shell_init_title_and_claude(tmp_path, monkeypatch):
    repo = tmp_path / "home" / "projects" / "toolbox"
    (repo / ".git").mkdir(parents=True)
    (repo / "pytoolbox" / "core").mkdir(parents=True)
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    result = classify_window(WindowInfo("claude @ ~/projects/toolbox", "org.gnome.Terminal"))
    assert result.kind == "terminal"
    assert result.category == "ai"
    assert result.project == "toolbox"
    assert result.app == "Terminal (Claude Code)"
    assert result.detail == "claude"

    nested = classify_window(WindowInfo("mohammad@mg: ~/projects/toolbox/pytoolbox/core", "org.gnome.Terminal"))
    assert nested.project == "toolbox"  # resolved to the git root, not "core"


def test_terminal_detects_opencode_and_codex():
    assert AI_TERMINAL_LABELS == {"claude": "Claude Code", "opencode": "OpenCode", "codex": "Codex"}
    shell = classify_window(WindowInfo("opencode @ ~/projects/toolbox", "kitty"))
    assert (shell.kind, shell.category, shell.app, shell.project, shell.detail) == (
        "terminal", "ai", "Kitty (OpenCode)", "toolbox", "opencode"
    )
    title = classify_window(WindowInfo("OC | fix login", "kitty"))
    assert (title.kind, title.category, title.app) == ("terminal", "ai", "Kitty (OpenCode)")
    codex = classify_window(WindowInfo("codex @ ~/projects/toolbox", "kitty"))
    assert (codex.kind, codex.category, codex.app) == ("terminal", "ai", "Kitty (Codex)")


def test_terminal_editor_filename_is_not_an_ai_program():
    shell = classify_window(WindowInfo("nvim opencode.py @ ~/projects/toolbox", "kitty"))
    assert (shell.kind, shell.category, shell.app) == ("terminal", "development", "Kitty")
    assert (shell.project, shell.detail, shell.ext) == ("toolbox", "opencode.py", "py")
    bare = classify_window(WindowInfo("nvim opencode.py", "kitty"))
    assert (bare.category, bare.app) == ("development", "Kitty")


def test_terminal_editor_title_gives_file_and_extension():
    result = classify_window(WindowInfo("nvim pytime.py @ ~/projects/toolbox", "kitty"))
    assert result.detail == "pytime.py"
    assert result.ext == "py"
    assert result.project == "toolbox"


def test_terminal_directory_named_claude_is_not_claude_code():
    result = classify_window(WindowInfo("ls @ ~/projects/claude-notes", "kitty"))
    assert "Claude Code" not in result.app
    assert result.category == "development"


def test_terminal_in_home_has_no_project():
    assert classify_window(WindowInfo("mohammad@mg: ~", "org.gnome.Terminal")).project == ""


def test_legacy_activity_category_reconstructs_rich_categories():
    assert legacy_activity_category("editor", "VS Code", "toolbox", "x.py") == "development"
    assert legacy_activity_category("editor", "Typora", "", "x.md") == "documents"
    assert legacy_activity_category("terminal", "Terminal (Claude Code)", "samt", "claude") == "ai"
    assert legacy_activity_category("terminal", "Terminal", "samt", "shell") == "development"
    assert legacy_activity_category("browser", "Chrome", "ChatGPT", "ChatGPT") == "ai"
    assert legacy_activity_category("browser", "Chrome", "", "") == "browsing"
    assert legacy_activity_category("browser", "Chrome", "toolbox",
                                    "Add auto tracking · Pull Request #7 · mmgghh/toolbox") == "development"
    assert legacy_activity_category("browser", "Chrome", "shop",
                                    "Issues · group / sub / shop · GitLab") == "development"
    assert legacy_activity_category("browser", "Chrome", "NWMS", "[NWMS-6871] title") == "development"
    assert legacy_activity_category("browser", "Chrome", "", "YouTube") == "media"
    assert legacy_activity_category("app", "OpenCode", "", "OpenCode") == "ai"
    assert legacy_activity_category("app", "some-random-app", "", "whatever") == "other"


def test_classify_strips_terminal_escapes_from_a_page_title():
    win = WindowInfo(title="\x1b]0;pwned\x07Hello\x9b2J\nWorld - Google Chrome", wm_class="google-chrome")
    result = classify_window(win)
    assert result.detail == "]0;pwnedHello2J World"
    for field in (result.kind, result.category, result.app, result.project, result.detail, result.ext):
        assert not any(ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F for ch in field)
