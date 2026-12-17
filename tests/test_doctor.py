"""`python -m tailor doctor` has to name the problem and the fix, not just fail.

The output is what a user pastes when asking for help, so the tests pin the parts
that matter: a missing piece is a FAIL with a fix, a taken port is not an
error, and the report always ends by saying what to send.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import textwrap
from pathlib import Path

from tailor import doctor

ROOT = Path(__file__).resolve().parents[1]


def _hold_a_free_port() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(1)
    return sock


def test_python_is_new_enough():
    assert doctor.check_python().state == doctor.OK


def test_missing_packages_are_named(monkeypatch):
    monkeypatch.setattr(doctor, "_module_available", lambda module: module != "pypdf")
    check = doctor.check_packages()
    assert check.state == doctor.FAIL
    assert "pypdf" in check.detail
    assert "pip install" in check.fix


def test_a_built_page_passes(tmp_path):
    index = tmp_path / "ui" / "out" / "index.html"
    index.parent.mkdir(parents=True)
    index.write_text("<!doctype html>", encoding="utf-8")

    assert doctor.check_ui_out(tmp_path).state == doctor.OK


def test_a_missing_page_says_how_to_build_it(tmp_path):
    check = doctor.check_ui_out(tmp_path)

    assert check.state == doctor.FAIL
    assert "npm run build" in check.fix


def test_a_missing_word_builder_says_what_is_missing(tmp_path):
    check = doctor.check_node_modules(tmp_path)

    assert check.state == doctor.FAIL
    assert "docxtemplater" in check.detail
    assert "npm install" in check.fix


def test_a_taken_port_is_reported_with_the_address_it_will_get():
    busy = _hold_a_free_port()
    try:
        taken = int(busy.getsockname()[1])
        check = doctor.check_port(taken)
    finally:
        busy.close()

    assert check.state == doctor.OK  # a second open window is not a setup failure
    assert "already in use" in check.detail
    assert "127.0.0.1:" in check.detail


def test_the_report_names_each_failure_and_what_to_send(capsys):
    code = doctor.print_report(
        [
            doctor.Check("Python", doctor.OK, "3.13.5 (needs 3.11 or newer)"),
            doctor.Check("Web page", doctor.FAIL, "the built page is missing", "build it: npm run build"),
        ]
    )

    out = capsys.readouterr().out
    assert code == 1
    assert "OK    Python" in out
    assert "FAIL  Web page" in out
    assert "Fix: build it: npm run build" in out
    assert "1 of 2 checks need attention" in out
    assert "Paste everything above when you ask for help" in out
    # The pasted report has to point at the fixes a non-terminal reader can follow.
    assert "README.md" in out
    assert 'under "When something is not working"' in out


def test_a_clean_report_exits_zero(capsys):
    code = doctor.print_report([doctor.Check("Python", doctor.OK, "3.13.5")])

    out = capsys.readouterr().out
    assert code == 0
    assert "nothing to fix" in out
    assert "Paste everything above when you ask for help." in out
    assert "README.md" not in out


def test_a_warning_alone_still_ends_plainly(capsys):
    code = doctor.print_report(
        [doctor.Check("LibreOffice", doctor.WARN, "not found - no PDF", "Optional: install it.")]
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "README.md" not in out


def test_the_command_runs_when_the_packages_it_checks_are_missing():
    """The report has to work on the computer it describes.

    Loading the CLI must not need numpy, PyYAML and the rest, or the doctor dies
    with their traceback instead of naming them as missing.
    """
    script = textwrap.dedent(
        """
        import sys

        blocked = {"yaml", "numpy", "sklearn", "fastembed", "yake",
                   "rapidfuzz", "fastapi", "uvicorn", "httpx", "pypdf"}

        class Blocker:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in blocked:
                    raise ImportError(f"blocked for this test: {name}")
                return None

        sys.meta_path.insert(0, Blocker())

        from tailor import __main__

        raise SystemExit(__main__.main(["doctor"]))
        """
    )
    done = subprocess.run(
        [sys.executable, "-c", script], cwd=ROOT, capture_output=True, text=True, timeout=120
    )

    assert "ModuleNotFoundError" not in done.stderr
    assert "Traceback" not in done.stderr
    assert "Resume tailor check" in done.stdout
    assert "FAIL  Python packages" in done.stdout
    assert done.returncode == 1
