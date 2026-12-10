"""Run with python -m tests.smoke_agent_cli after installing the base wheel."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from tests.docx_fixtures import build_docx, comment, commented, comments, para, run


def main() -> None:
    toolbox = shutil.which("toolbox")
    assert toolbox is not None, "Install the local Toolbox, and put the venv on PATH."

    with tempfile.TemporaryDirectory(prefix="toolbox-agent-smoke-") as directory:
        root = Path(directory)
        env = {**os.environ, "PYTOOLBOX_HOME": str(root / "toolbox-home")}
        fixture = build_docx(
            root / "review.docx",
            para(runs=commented("1", run("Offline mode"))),
            parts={"word/comments.xml": comments(comment("1", "Reviewer", text="Keep this."))},
        )

        def invoke(*args: str, stdin: bytes = b"", status: int = 0) -> tuple[str, str]:
            result = subprocess.run(
                [toolbox, *args], input=stdin, capture_output=True, timeout=30, cwd=root, env=env, check=False,
            )
            stdout = result.stdout.decode("utf-8").replace("\r\n", "\n")
            stderr = result.stderr.decode("utf-8").replace("\r\n", "\n")
            assert result.returncode == status, (args, result.returncode, stdout, stderr)
            if status == 0:
                assert not stderr, (args, stderr)
            return stdout, stderr

        doctor = json.loads(invoke("doctor", "--json")[0])
        assert doctor["python_packages"]["click"]["available"]
        assert not doctor["python_packages"]["fpdf"]["available"], "Use a clean base install with no extras."
        assert ".[pdf]" in doctor["python_packages"]["fpdf"]["install_hint"]

        schema = json.loads(invoke("schema", "data", "count", "--compact")[0])
        assert [c["path"] for c in schema["commands"]] == [["toolbox", "data", "count"]]
        stdout, stderr = invoke("schema", "not-a-command", status=2)
        assert not stdout and "No such command" in stderr
        stdout, stderr = invoke("schema", "md2pdf", "--compact")
        assert json.loads(stdout)["commands"][0]["available"] is False

        stdout, _ = invoke("data", "count", "-", "--from", "json", "--json", stdin=b'[{"id":1},{"id":2}]')
        assert json.loads(stdout) == {"count": 2}
        (root / "records.csv").write_text("id,name\n1,Ali\n", encoding="utf-8")
        assert json.loads(invoke("data", "tree", "./records.csv", "--json")[0])["fields"]
        for flag, date in (("-g", "2026-01-04"), ("-j", "1404-10-14")):
            dates = json.loads(invoke("jdate", "convert", flag, date, "--json")[0])
            assert dates["gregorian"]["date"] == "2026-01-04"
            assert dates["jalali"]["date"] == "1404-10-14"

        md = fixture.with_suffix(".md")
        stdout, _ = invoke("docx2md", "review.docx", "--stdout")
        assert "Offline mode **[1]**" in stdout and "Keep this." in stdout
        assert not md.exists()
        assert not (root / "review.assets").exists()
        md.write_text("original", encoding="utf-8")
        stdout, stderr = invoke("docx2md", "review.docx", status=1)
        assert not stdout and "--overwrite" in stderr
        assert md.read_text(encoding="utf-8") == "original"
        invoke("docx2md", "review.docx", "--overwrite")
        assert "Keep this." in md.read_text(encoding="utf-8")

    print("Installed Toolbox agent workflows passed.")


if __name__ == "__main__":
    main()
