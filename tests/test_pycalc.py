"""Tests for pycalc: evaluation, formatting, refusals and the CLI."""

from __future__ import annotations

import io
import json
import sys

import pytest

from pytoolbox.cli import toolbox
from pytoolbox.pycalc import (
    CalculationError,
    calc_cli,
    evaluate,
    format_result,
    prepare,
)


def value(expression: str, **kwargs):
    return evaluate(expression, **kwargs)


def shown(expression: str, **kwargs) -> str:
    return format_result(evaluate(expression), **kwargs)


def test_json_invalid_comparison_reports_a_cli_error(runner):
    result = runner.invoke(calc_cli, ["--json", "1j < 2"])
    assert result.exit_code == 1
    assert result.stdout == ""
    assert "Error:" in result.stderr


# ── arithmetic ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2**5+56-1", 87),
        ("1 + 2 * 3", 7),
        ("(1 + 2) * 3", 9),
        ("7 // 2", 3),
        ("10 % 3", 1),
        ("-2**2", -4),
        ("2 ** -1", 0.5),
        ("1e3 * 2", 2000.0),
        ("0x1f + 0b101 + 0o7", 43),
        ("1_000_000 / 4", 250000.0),
        ("6 & 3", 2),
        ("6 | 3", 7),
        ("1 << 10", 1024),
        ("~5", -6),
        ("3 < 5", True),
        ("1 < 2 < 3", True),
        ("2 == 3", False),
    ],
)
def test_operators(expression, expected):
    assert value(expression) == expected


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("sqrt(16)", 4),
        ("cbrt(-27)", -3),
        ("abs(-3.5)", 3.5),
        ("round(2.567, 1)", 2.6),
        ("max(1, 7, 3)", 7),
        ("factorial(5)", 120),
        ("gcd(12, 18)", 6),
        ("lcm(4, 6)", 12),
        ("comb(5, 2)", 10),
        ("log10(1000)", 3),
        ("log(8, 2)", 3),
        ("ln(e)", 1),
        ("floor(2.7) + ceil(0.2)", 3),
        ("degrees(pi)", 180),
        ("xor(6, 3)", 5),
    ],
)
def test_functions(expression, expected):
    assert value(expression) == pytest.approx(expected)


def test_caret_is_exponentiation_by_default():
    assert prepare("2^10") == "2**10"
    assert value("2^10") == 1024
    assert value("3^2^2") == 81  # right-associative, as ** is


def test_caret_can_mean_python_xor():
    assert prepare("2^10", caret="xor") == "2^10"
    assert value("2^10", caret="xor") == 8
    # xor() reaches the operation under either meaning.
    assert value("xor(2, 10)") == 8


# ── formatting ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("0.1 + 0.2", "0.3"),
        ("1/3", "0.333333333333"),
        ("6/2", "3"),
        ("2**100", "1267650600228229401496703205376"),
        ("sqrt(2)", "1.41421356237"),
        ("1/8", "0.125"),
        ("3 > 2", "True"),
    ],
)
def test_answers_read_the_way_a_person_would_write_them(expression, expected):
    """Binary floating-point noise is an implementation detail, not an answer."""
    assert shown(expression) == expected


def test_precision_is_adjustable():
    assert shown("1/3", precision=3) == "0.333"
    assert shown("0.1 + 0.2", precision=17) == "0.30000000000000004"


def test_whole_answers_in_another_base():
    assert shown("255", base="hex") == "0xff"
    assert shown("5", base="bin") == "0b101"
    assert shown("8", base="oct") == "0o10"


def test_a_fractional_answer_has_no_other_base():
    with pytest.raises(CalculationError):
        shown("1/3", base="hex")


# ── refusals ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('id')",
        "open('/etc/passwd')",
        "(1).__class__",
        "[1, 2][0]",
        "lambda: 1",
        "print(1)",
        "1 if True else 2",
        "x := 4",
    ],
)
def test_anything_that_is_not_arithmetic_is_refused(expression):
    """The parser is Python's; what may be evaluated is not."""
    with pytest.raises(CalculationError):
        value(expression)


def test_division_by_zero_is_a_message_not_a_traceback():
    with pytest.raises(CalculationError, match="Division by zero"):
        value("1/0")


def test_an_unknown_name_suggests_the_ones_that_exist():
    with pytest.raises(CalculationError, match="factorial"):
        value("fact(3)+1")


def test_a_syntax_error_quotes_what_was_typed():
    with pytest.raises(CalculationError, match="2\\+\\*3"):
        value("2+*3")


def test_an_impossible_power_is_refused_rather_than_attempted():
    """9**9**9 is quick to type and cannot be held in memory."""
    with pytest.raises(CalculationError, match="digits"):
        value("9**9**9")


def test_an_impossible_factorial_is_refused():
    with pytest.raises(CalculationError, match="limited"):
        value("factorial(1000000)")


def test_empty_input_says_so():
    with pytest.raises(CalculationError, match="Nothing to calculate"):
        value("   ")


# ── CLI ─────────────────────────────────────────────────────────────


def test_cli_prints_the_answer(runner):
    result = runner.invoke(calc_cli, ["2**5+56-1"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "87"


def test_cli_joins_arguments_the_shell_split(runner):
    assert runner.invoke(calc_cli, ["2", "+", "3"]).stdout.strip() == "5"


def test_cli_accepts_a_leading_minus(runner):
    """`pycalc -2**2` is a calculation, not a mistyped option."""
    result = runner.invoke(calc_cli, ["-2**2"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "-4"


def test_cli_options(runner):
    assert runner.invoke(calc_cli, ["255", "--base", "hex"]).stdout.strip() == "0xff"
    assert runner.invoke(calc_cli, ["1/3", "-p", "3"]).stdout.strip() == "0.333"
    assert runner.invoke(calc_cli, ["2^10", "--caret", "xor"]).stdout.strip() == "8"


def test_cli_reads_expressions_from_stdin(runner):
    result = runner.invoke(calc_cli, input="2+2\nans*10\n\n# a note\nquit\n99\n")
    assert result.exit_code == 0, result.output
    # `ans` carries the previous answer; blanks, comments and `quit` are not
    # calculations, and nothing after `quit` is read.
    assert result.stdout.split() == ["4", "40"]


def test_cli_reports_a_bad_line_from_a_pipe(runner):
    result = runner.invoke(calc_cli, input="2+2\nbad+\n")
    assert result.exit_code != 0
    assert result.stdout.startswith("4")


@pytest.mark.parametrize(("command", "prefix"), [(toolbox, ["calc"]), (calc_cli, [])])
def test_cli_json_accepts_negative_arguments(command, prefix, runner):
    result = runner.invoke(command, [*prefix, "-2**2", "--json"])
    assert result.exit_code == 0, result.output
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "results": [{"expression": "-2**2", "type": "int", "value": -4, "formatted": "-4"}]
    }


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["255", "--base", "hex"], {"type": "int", "value": 255, "formatted": "0xff"}),
        (["2^10", "--caret", "xor"], {"type": "int", "value": 8, "formatted": "8"}),
        (["1/3", "-p", "3"], {"type": "float", "value": 0.3333333333333333, "formatted": "0.333"}),
    ],
)
def test_cli_json_uses_calculator_options(args, expected, runner):
    result = runner.invoke(calc_cli, ["--json", *args])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"results": [{"expression": args[0], **expected}]}


def test_cli_json_preserves_ans_and_native_booleans(runner):
    result = runner.invoke(toolbox, ["calc", "--json"], input="2+2\n\n# skip\nans == 4\nquit\n99\n")
    assert result.exit_code == 0, result.output
    payload = json.loads(result.stdout)
    assert payload == {
        "results": [
            {"expression": "2+2", "type": "int", "value": 4, "formatted": "4"},
            {"expression": "ans == 4", "type": "bool", "value": True, "formatted": "True"},
        ]
    }
    assert payload["results"][1]["value"] is True


@pytest.mark.parametrize(
    ("expression", "value_type", "expected", "formatted"),
    [
        ("2+3j", "complex", {"real": 2.0, "imag": 3.0}, "(2+3j)"),
        ("1e309j", "complex", {"real": 0.0, "imag": "inf"}, "infj"),
        ("inf", "float", "inf", "inf"),
        ("-inf", "float", "-inf", "-inf"),
        ("nan", "float", "nan", "nan"),
    ],
)
def test_cli_json_represents_special_numbers(expression, value_type, expected, formatted, runner):
    result = runner.invoke(calc_cli, ["--json", expression])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {
        "results": [{"expression": expression, "type": value_type, "value": expected, "formatted": formatted}]
    }


@pytest.mark.parametrize("base", ["bin", "dec"])
def test_cli_json_handles_integers_beyond_decimal_conversion_limit(base, runner):
    if not hasattr(sys, "set_int_max_str_digits"):
        pytest.skip("Python has no decimal integer conversion limit")
    previous_limit = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(640)
        result = runner.invoke(calc_cli, ["--json", "--base", base, "2**2200"])
    finally:
        sys.set_int_max_str_digits(previous_limit)

    if base == "bin":
        assert result.exit_code == 0, result.output
        row = json.loads(result.stdout)["results"][0]
        assert row["type"] == "int"
        assert row["value"] == "0x1" + "0" * 550
        assert row["formatted"] == "0b1" + "0" * 2200
    else:
        assert result.exit_code == 1
        assert result.stdout == ""
        assert "integer string conversion" in result.stderr


def test_cli_json_empty_pipe_has_no_results(runner):
    result = runner.invoke(calc_cli, ["--json"], input="")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {"results": []}


@pytest.mark.parametrize(
    ("args", "input_text", "error"),
    [
        (["1/0"], None, "Division by zero"),
        ([], "2+2\nbad+\n", "Could not read"),
        (["--base", "hex"], "2+2\n1/3\n", "needs a whole number"),
    ],
)
def test_cli_json_errors_leave_stdout_empty(args, input_text, error, runner):
    result = runner.invoke(calc_cli, ["--json", *args], input=input_text)
    assert result.exit_code == 1
    assert result.stdout == ""
    assert error in result.stderr


def test_cli_json_requires_a_pipe_or_expression(monkeypatch, capsys):
    class TerminalInput(io.StringIO):
        def isatty(self):
            return True

    monkeypatch.setattr("sys.stdin", TerminalInput())
    with pytest.raises(SystemExit) as exc:
        calc_cli.main(["--json"], prog_name="pycalc")

    assert exc.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "expression or piped input" in output.err
