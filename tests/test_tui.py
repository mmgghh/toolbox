"""Tests for the full-screen ``toolbox tui`` wizard.

Uses Textual's headless run_test()/Pilot harness, driven via asyncio.run()
so no extra test-runner plugin (e.g. pytest-asyncio) is needed. Exercises a
small synthetic command tree, the same way test_core_menu.py exercises
menu.py -- so these stay correct regardless of how the real commands'
options evolve.
"""

from __future__ import annotations

import asyncio

import click
import pytest

pytest.importorskip("textual", reason="TUI is an optional extra")

from pytoolbox.core.options import RsyncTargetType  # noqa: E402
from pytoolbox.tui.app import ToolboxApp, _invoke  # noqa: E402
from pytoolbox.tui.screens import NUMBER_ENTRY_DELAY, BrowseScreen, FormScreen  # noqa: E402


@click.group()
def fake_root() -> None:
    """Fake root."""


@fake_root.command()
def solo() -> None:
    """A leaf directly under the root."""
    click.echo("solo ran")


@fake_root.group()
def tools() -> None:
    """A group of tools."""


@tools.command()
@click.argument("name")
@click.option("--loud", is_flag=True, help="Shout it.")
@click.option("--mode", type=click.Choice(["a", "b"]), default="a", show_default=True)
@click.option("-v", "--verbose", count=True)
@click.option("--label", default="x", show_default=True)
def greet(name, loud, mode, verbose, label) -> None:
    click.echo(f"hi {name} loud={loud} mode={mode} v={verbose} label={label}")


@fake_root.group()
def files() -> None:
    """A group of path-taking commands, for exercising PathInput."""


@files.command()
@click.option("--dir", "directory", type=click.Path(), help="Where to look.")
def locate(directory) -> None:
    click.echo(f"dir={directory}")


@files.command()
@click.option("-s", "--source", multiple=True, type=RsyncTargetType(), help="Where to copy from.")
def transfer(source) -> None:
    click.echo(f"source={list(source)}")


@fake_root.group()
def barren() -> None:
    """A group with no subcommands."""


def run(coro):
    return asyncio.run(coro)


async def _mount_root_browse(pilot) -> None:
    await pilot.pause()


def test_root_lists_top_level_commands():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            screen = app.screen
            assert isinstance(screen, BrowseScreen)
            assert screen._names == ["barren", "files", "solo", "tools"]

    run(scenario())


def test_search_filters_the_list():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await pilot.click("#search")
            for ch in "too":
                await pilot.press(ch)
            await pilot.pause()
            from textual.widgets import OptionList

            option_list = app.screen.query_one("#commands", OptionList)
            assert option_list.option_count == 1

    run(scenario())


def test_selecting_a_group_pushes_a_scoped_browse_screen():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            from textual.widgets import OptionList

            option_list = app.screen.query_one("#commands", OptionList)
            index = app.screen._names.index("tools")
            option_list.highlighted = index
            option_list.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, BrowseScreen)
            assert app.screen.path == ["toolbox", "tools"]
            assert app.screen._names == ["collect", "greet"]

    run(scenario())


def test_numbers_are_shown_and_select_by_position():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            from textual.widgets import OptionList

            option_list = app.screen.query_one("#commands", OptionList)
            # Sorted top-level names are barren, files, solo, tools -> tools is #4.
            assert option_list.get_option_at_index(3).prompt.startswith("4. tools")

            option_list.focus()
            await pilot.press("4")
            await pilot.pause(NUMBER_ENTRY_DELAY + 0.1)
            assert isinstance(app.screen, BrowseScreen)
            assert app.screen.path == ["toolbox", "tools"]

    run(scenario())


def test_multi_digit_number_waits_for_the_second_digit():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            from textual.widgets import OptionList

            option_list = app.screen.query_one("#commands", OptionList)
            option_list.clear_options()
            names = [f"cmd{i}" for i in range(1, 13)]
            app.screen._names = names
            option_list.add_options(app.screen._options(names))

            option_list.focus()
            await pilot.press("1")
            await pilot.pause(0.1)
            # Still on the same screen -- the "1" hasn't fired yet.
            assert app.screen._number_buffer == "1"
            await pilot.press("2")
            await pilot.pause(NUMBER_ENTRY_DELAY + 0.1)
            # "12" selected cmd12 (index 11), not "1" selecting cmd1.
            assert app.screen._number_buffer == ""

    run(scenario())


def test_digits_typed_into_search_box_are_not_treated_as_a_jump():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await pilot.click("#search")
            await pilot.press("3")
            await pilot.pause(NUMBER_ENTRY_DELAY + 0.1)
            assert isinstance(app.screen, BrowseScreen)
            assert app.screen.path == ["toolbox"]
            assert app.screen._number_buffer == ""

    run(scenario())


def test_empty_group_is_navigable_and_reported():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            from textual.widgets import OptionList

            option_list = app.screen.query_one("#commands", OptionList)
            index = app.screen._names.index("barren")
            option_list.highlighted = index
            option_list.focus()
            await pilot.press("enter")
            await pilot.pause()
            assert isinstance(app.screen, BrowseScreen)
            assert app.screen._names == []

    run(scenario())


async def _open_greet_form(pilot, app):
    from textual.widgets import OptionList

    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("tools")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()
    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("greet")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()


def test_form_screen_renders_one_widget_per_parameter_kind():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)

            from textual.widgets import Input, Select, Switch

            screen = app.screen
            assert isinstance(screen, FormScreen)
            kinds = [type(widget) for _, widget in screen.entries]
            # name (Input), --loud (Switch), --mode (Select), --verbose (Input), --label (Input)
            assert kinds == [Input, Switch, Select, Input, Input]

    run(scenario())


def test_form_preview_updates_as_fields_change():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)

            from textual.widgets import Input, Static

            screen = app.screen
            name_input = screen.entries[0][1]
            assert isinstance(name_input, Input)
            name_input.value = "bob"
            await pilot.pause()
            preview = screen.query_one("#preview", Static)
            assert preview.content == "$ toolbox tools greet bob"

    run(scenario())


def test_fields_container_scrolls_when_the_form_overflows_the_screen():
    # Regression test: a form with more fields than fit on screen must be
    # scrollable -- a plain Vertical container clips overflow silently with
    # no scrollbar and no way to reach the hidden fields.
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test(size=(80, 10)) as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)
            await pilot.pause()

            screen = app.screen
            fields = screen.query_one("#fields")
            assert fields.max_scroll_y > 0
            assert fields.allow_vertical_scroll

    run(scenario())


def test_run_action_invokes_app_run_leaf_with_the_built_argv(monkeypatch):
    async def scenario():
        app = ToolboxApp(fake_root)
        seen = {}

        def fake_run_leaf(argv):
            seen["argv"] = argv
            return 0

        monkeypatch.setattr(app, "run_leaf", fake_run_leaf)

        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)

            screen = app.screen
            name_input = screen.entries[0][1]
            name_input.value = "bob"
            await pilot.pause()
            screen.action_run()
            await pilot.pause()

        assert seen["argv"] == ["tools", "greet", "bob"]

    run(scenario())


def test_invoke_runs_a_correct_argv_with_no_leading_toolbox_element(capsys):
    # Regression test for the argv-building bug: root.main(args=...) expects
    # args *after* the prog name, so a leading "toolbox" element would make
    # every real invocation fail with "Error: No such command 'toolbox'".
    code = _invoke(fake_root, ["tools", "greet", "bob"])
    capsys.readouterr()
    assert code == 0


@tools.command()
@click.argument("items", nargs=-1)
@click.option("--tag", multiple=True, help="Repeatable tag.")
def collect(items, tag) -> None:
    click.echo(f"items={list(items)} tag={list(tag)}")


async def _open_collect_form(pilot, app):
    from textual.widgets import OptionList

    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("tools")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()
    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("collect")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()


def test_multi_field_add_and_remove():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_collect_form(pilot, app)

            from pytoolbox.tui.screens import MultiInput

            screen = app.screen
            items_widget = screen.entries[0][1]
            tag_widget = screen.entries[1][1]
            assert isinstance(items_widget, MultiInput)
            assert isinstance(tag_widget, MultiInput)

            entry = items_widget.query_one("#entry")
            entry.value = "a"
            await pilot.pause()
            await entry.action_submit()  # posts Input.Submitted
            await pilot.pause()
            entry.value = "b"
            await pilot.pause()
            await entry.action_submit()
            await pilot.pause()

            assert items_widget.values == ["a", "b"]
            argv = screen._current_argv()
            assert argv == ["tools", "collect", "a", "b"]

            from textual.widgets import Button

            remove_button = items_widget.query_one("#remove-0", Button)
            await pilot.click(remove_button)
            await pilot.pause()

            assert items_widget.values == ["b"]
            argv = screen._current_argv()
            assert argv == ["tools", "collect", "b"]

    run(scenario())


def test_multi_input_does_not_leave_a_large_gap_when_empty():
    # Regression test: MultiInput's "#values" child is a plain Vertical,
    # which defaults to height:1fr -- inside MultiInput's own height:auto,
    # that resolves to a large chunk of free space even with zero rows,
    # leaving a big blank gap before the next field.
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_collect_form(pilot, app)

            from pytoolbox.tui.screens import MultiInput

            screen = app.screen
            items_widget = screen.entries[0][1]
            assert isinstance(items_widget, MultiInput)
            assert not items_widget.values

            values_container = items_widget.query_one("#values")
            assert values_container.size.height == 0

    run(scenario())


def test_multi_input_does_not_leave_a_large_gap_after_adding_a_value():
    # Regression test: each added row is a plain Horizontal, which also
    # defaults to height:1fr -- inside #values' own height:auto, a single
    # row stretched to fill most of the screen instead of hugging its own
    # (bordered-button) content height.
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_collect_form(pilot, app)

            from pytoolbox.tui.screens import MultiInput

            screen = app.screen
            items_widget = screen.entries[0][1]
            assert isinstance(items_widget, MultiInput)

            entry = items_widget.query_one("#entry")
            for value in ["a", "b"]:
                entry.value = value
                await pilot.pause()
                await entry.action_submit()
                await pilot.pause()

            values_container = items_widget.query_one("#values")
            rows = list(values_container.children)
            assert len(rows) == 2
            # Each row's height should come from its own content (the
            # bordered "x" button is 3 rows tall), not stretch to fill
            # whatever free space is left in the screen.
            assert all(row.size.height == 3 for row in rows)
            assert values_container.size.height == 6

    run(scenario())


async def _open_locate_form(pilot, app):
    from textual.widgets import OptionList

    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("files")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()
    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("locate")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()


async def _open_transfer_form(pilot, app):
    from textual.widgets import OptionList

    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("files")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()
    option_list = app.screen.query_one("#commands", OptionList)
    index = app.screen._names.index("transfer")
    option_list.highlighted = index
    option_list.focus()
    await pilot.press("enter")
    await pilot.pause()


def test_rsync_target_multi_field_uses_rsync_target_input():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_transfer_form(pilot, app)

            from pytoolbox.tui.rsync_paths import RsyncTargetInput
            from pytoolbox.tui.screens import MultiInput

            screen = app.screen
            source_widget = screen.entries[0][1]
            assert isinstance(source_widget, MultiInput)
            assert source_widget.query_one(RsyncTargetInput) is not None

    run(scenario())


def test_sync_source_and_destination_fit_at_the_top_of_the_form():
    async def scenario():
        from textual.widgets import Input, Label

        from pytoolbox.pyssh import sync

        app = ToolboxApp(fake_root)
        async with app.run_test(size=(80, 24)) as pilot:
            screen = FormScreen(["toolbox", "ssh"], sync)
            await app.push_screen(screen)
            await pilot.pause()

            source, destination = [
                widget.query_one(Input) for _, widget in screen.entries[:2]
            ]
            viewport = screen.query_one("#fields").region
            assert source.region.y >= viewport.y
            assert destination.region.bottom <= viewport.bottom
            assert destination.region.y - source.region.bottom == 2
            assert [label.content for label in list(screen.query(Label))[:2]] == [
                "Source (required)",
                "Destination (required)",
            ]

    run(scenario())


def test_path_field_uses_path_input(tmp_path, monkeypatch):
    async def scenario():
        monkeypatch.chdir(tmp_path)
        (tmp_path / "alpha").mkdir()
        (tmp_path / "alphabet").mkdir()

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_locate_form(pilot, app)

            from pytoolbox.tui.paths import PathInput

            screen = app.screen
            dir_field = screen.entries[0][1]
            assert isinstance(dir_field, PathInput)

    run(scenario())


def test_ctrl_space_opens_a_dropdown_of_every_match_and_picking_one_fills_the_field(tmp_path, monkeypatch):
    async def scenario():
        monkeypatch.chdir(tmp_path)
        (tmp_path / "alpha").mkdir()
        (tmp_path / "alphabet").mkdir()

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_locate_form(pilot, app)

            from textual.widgets import Input, OptionList

            screen = app.screen
            dir_field = screen.entries[0][1]
            dir_field.value = "al"
            await pilot.pause()
            dir_field.focus()
            await pilot.pause()

            await pilot.press("ctrl+space")
            await pilot.pause()
            options = dir_field.query_one(OptionList)
            assert options.display is True
            assert [options.get_option_at_index(i).prompt for i in range(options.option_count)] == [
                "alpha/",
                "alphabet/",
            ]

            await pilot.press("down")
            await pilot.press("enter")
            await pilot.pause()

            assert dir_field.value == "alphabet/"
            assert options.display is False
            assert app.focused is dir_field.query_one(Input)

    run(scenario())


def test_ctrl_at_also_opens_the_dropdown(tmp_path, monkeypatch):
    # A real terminal's Ctrl+Space keystroke decodes to Textual's "ctrl+@" key,
    # not the "ctrl+space" name -- Pilot.press("ctrl+space") only exercises the
    # literal string, which a real terminal never sends, so this pins down the
    # binding actually used outside of tests. Regression test for a bug caught
    # by driving a real Textual driver (not Pilot) over a pty with a raw NUL byte.
    async def scenario():
        monkeypatch.chdir(tmp_path)
        (tmp_path / "alpha").mkdir()

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_locate_form(pilot, app)

            from textual.widgets import OptionList

            screen = app.screen
            dir_field = screen.entries[0][1]
            dir_field.value = "al"
            await pilot.pause()
            dir_field.focus()
            await pilot.pause()

            await pilot.press("ctrl+@")
            await pilot.pause()
            options = dir_field.query_one(OptionList)
            assert options.display is True

    run(scenario())


def test_escape_closes_the_dropdown_without_leaving_the_form(tmp_path, monkeypatch):
    async def scenario():
        monkeypatch.chdir(tmp_path)
        (tmp_path / "alpha").mkdir()

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_locate_form(pilot, app)

            from textual.widgets import OptionList

            screen = app.screen
            dir_field = screen.entries[0][1]
            dir_field.value = "al"
            await pilot.pause()
            dir_field.focus()
            await pilot.pause()
            await pilot.press("ctrl+space")
            await pilot.pause()

            options = dir_field.query_one(OptionList)
            assert options.display is True

            await pilot.press("escape")
            await pilot.pause()
            assert options.display is False
            assert isinstance(app.screen, FormScreen)  # dropdown-close, not "back"

            # With the dropdown closed, escape falls through to "back" as usual.
            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, BrowseScreen)

    run(scenario())


def test_ctrl_b_is_a_focus_previous_fallback_for_shift_tab():
    async def scenario():
        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)

            screen = app.screen
            name_input = screen.entries[0][1]
            name_input.focus()
            await pilot.pause()
            await pilot.press("tab")
            await pilot.pause()
            assert app.focused is not name_input

            await pilot.press("ctrl+b")
            await pilot.pause()
            assert app.focused is name_input

    run(scenario())


def test_f1_opens_and_closes_the_help_screen():
    async def scenario():
        from pytoolbox.tui.screens import HelpScreen

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)

            await pilot.press("f1")
            await pilot.pause()
            assert isinstance(app.screen, HelpScreen)

            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, BrowseScreen)

            # F1 toggles rather than stacking a second help screen.
            stack_depth = len(app.screen_stack)
            await pilot.press("f1")
            await pilot.pause()
            await pilot.press("f1")
            await pilot.pause()
            assert isinstance(app.screen, BrowseScreen)
            assert len(app.screen_stack) == stack_depth

    run(scenario())


def test_f1_works_from_inside_a_form_without_eating_typed_text():
    async def scenario():
        from pytoolbox.tui.screens import HelpScreen

        app = ToolboxApp(fake_root)
        async with app.run_test() as pilot:
            await _mount_root_browse(pilot)
            await _open_greet_form(pilot, app)

            await pilot.press("f1")
            await pilot.pause()
            assert isinstance(app.screen, HelpScreen)

            await pilot.press("escape")
            await pilot.pause()
            assert isinstance(app.screen, FormScreen)

    run(scenario())
