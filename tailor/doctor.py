"""`python -m tailor doctor`: the whole setup, checked and explained in plain words.

Kate shares this folder with people who may never open a terminal, so the useful
thing to send when something fails is a report anyone can read: what is wrong,
and the one action that fixes it. `python -m tailor doctor` prints that report.

It only looks: it writes no files, sends nothing, and never downloads the model.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

OK = "ok"
WARN = "warn"
FAIL = "fail"

MIN_PYTHON = (3, 11)
MIN_NODE = 18
DEFAULT_PORT = 8000

# The runtime packages from requirements.txt. pytest is a developer tool, so a
# missing pytest is not a setup problem for someone who only runs the app.
PACKAGES = {
    "yaml": "PyYAML",
    "numpy": "numpy",
    "sklearn": "scikit-learn",
    "fastembed": "fastembed",
    "yake": "yake",
    "rapidfuzz": "RapidFuzz",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "httpx": "httpx",
    "pypdf": "pypdf",
}

# What build-resume.js requires at runtime (package.json dependencies).
NODE_PACKAGES = ("docxtemplater", "gray-matter", "pdf-lib", "pizzip")

INSTALL_PACKAGES = (
    "Double-click the launcher again (it installs what is missing), or run: "
    "python -m pip install -r requirements.txt"
)
INSTALL_NODE = (
    "Install the LTS version from https://nodejs.org, then double-click the launcher again."
)


@dataclass
class Check:
    name: str
    state: str
    detail: str
    fix: str | None = None


# ---------- the checks ----------

def _module_available(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def check_python() -> Check:
    info = sys.version_info
    text = f"{info.major}.{info.minor}.{info.micro}"
    if (info.major, info.minor) >= MIN_PYTHON:
        return Check("Python", OK, f"{text} (needs 3.11 or newer)")
    return Check(
        "Python",
        FAIL,
        f"{text} is too old (needs 3.11 or newer)",
        "Install Python 3.11 or newer from https://www.python.org/downloads/, "
        'tick "Add Python to PATH" during setup, then double-click the launcher again.',
    )


def check_packages() -> Check:
    missing = [distribution for module, distribution in PACKAGES.items() if not _module_available(module)]
    if not missing:
        return Check("Python packages", OK, f"all {len(PACKAGES)} installed")
    return Check("Python packages", FAIL, "missing: " + ", ".join(missing), INSTALL_PACKAGES)


def check_node() -> Check:
    executable = shutil.which("node")
    if not executable:
        return Check("Node.js", FAIL, "not found", INSTALL_NODE)
    try:
        done = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=20)
        version = (done.stdout or "").strip().lstrip("v")
    except (OSError, subprocess.SubprocessError) as error:
        return Check("Node.js", FAIL, f"could not be run ({error})", INSTALL_NODE)
    try:
        major = int(version.split(".")[0])
    except (ValueError, IndexError):
        return Check("Node.js", FAIL, f"could not read the version ({version!r})", INSTALL_NODE)
    if major < MIN_NODE:
        return Check("Node.js", FAIL, f"{version} is too old (needs 18 or newer)", INSTALL_NODE)
    return Check("Node.js", OK, f"{version} (needs 18 or newer)")


def check_node_modules(root: Path | str = ROOT) -> Check:
    modules = Path(root) / "node_modules"
    missing = [name for name in NODE_PACKAGES if not (modules / name).is_dir()]
    if not missing:
        return Check("Word builder", OK, "node_modules is installed (builds the .docx)")
    return Check(
        "Word builder",
        FAIL,
        "missing: " + ", ".join(missing),
        "Double-click the launcher again (it runs npm install)."
    )


def check_model() -> Check:
    if not _module_available("fastembed"):
        return Check(
            "Language model",
            FAIL,
            "fastembed is not installed, so the model cannot be loaded",
            INSTALL_PACKAGES,
        )
    from .embed import Embedder

    embedder = Embedder()
    try:
        ready = embedder.ensure_ready()
    except Exception as error:  # noqa: BLE001 - any failure here is what the report is for
        return Check("Language model", FAIL, f"could not be loaded ({error})", _download_model())
    if ready:
        return Check("Language model", OK, f"{embedder.model_name} is ready")
    return Check(
        "Language model",
        FAIL,
        f"{embedder.model_name} has not been downloaded yet",
        _download_model(),
    )


def _download_model() -> str:
    return (
        "Run: python -m tailor models --download (one time, needs internet). "
        "The launcher also does this on the first run."
    )


def _soffice_candidates() -> list[Path]:
    candidates: list[Path] = []
    configured = os.environ.get("SOFFICE_BIN")
    if configured:
        candidates.append(Path(configured))
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if base:
            # soffice.bin converts itself; soffice.exe only launches it and can
            # hang on some installs, so report the one that actually works.
            candidates.append(Path(base) / "LibreOffice" / "program" / "soffice.bin")
            candidates.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
    candidates += [
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
        Path("/usr/bin/soffice"),
        Path("/usr/lib/libreoffice/program/soffice"),
        Path("/snap/bin/libreoffice"),
    ]
    return candidates


def check_libreoffice() -> Check:
    for candidate in _soffice_candidates():
        if candidate.exists():
            return Check("LibreOffice", OK, f"found at {candidate} (adds the PDF and the page count)")
    return Check(
        "LibreOffice",
        WARN,
        "not found - the Word file still builds, but no PDF and no page-count check",
        "Optional: install LibreOffice from https://www.libreoffice.org/download/ and run this again.",
    )


def check_ui_out(root: Path | str = ROOT) -> Check:
    index = Path(root) / "ui" / "out" / "index.html"
    if index.is_file() and index.stat().st_size > 0:
        return Check("Web page", OK, "built (ui/out)")
    return Check(
        "Web page",
        FAIL,
        "the built page (ui/out) is missing, so the app has nothing to show",
        "Restore the ui/out folder from the copy you were given, or build it: "
        "cd ui, npm install, npm run build.",
    )


def check_port(start: int = DEFAULT_PORT) -> Check:
    # The same search the app does, so the address printed here is the one that
    # will actually open.
    from .__main__ import _free_port

    chosen = _free_port(start)
    if chosen == start:
        return Check(f"Port {start}", OK, f"free - the app will open at http://127.0.0.1:{start}")
    return Check(
        f"Port {start}",
        OK,
        f"already in use, so the app will use http://127.0.0.1:{chosen} instead "
        "(close the other window if you did not expect it)",
    )


def run_checks(root: Path | str = ROOT) -> list[Check]:
    return [
        check_python(),
        check_packages(),
        check_node(),
        check_node_modules(root),
        check_model(),
        check_libreoffice(),
        check_ui_out(root),
        check_port(),
    ]


# ---------- the report ----------

def print_report(checks: list[Check]) -> int:
    """Print the checks in the order run, with a fix under each failure; 1 if any failed."""
    print("Resume tailor check")
    print("===================")
    print()
    labels = {OK: "OK", WARN: "WARN", FAIL: "FAIL"}
    width = max(len(check.name) for check in checks)
    for check in checks:
        print(f"{labels[check.state]:<4}  {check.name:<{width}}  {check.detail}")
        if check.fix:
            print(
                textwrap.fill(
                    f"Fix: {check.fix}",
                    width=78,
                    initial_indent=" " * 6,
                    subsequent_indent=" " * 6,
                )
            )
    print()

    failures = sum(1 for check in checks if check.state == FAIL)
    warnings = sum(1 for check in checks if check.state == WARN)
    if failures:
        print(
            f"{failures} of {len(checks)} checks need attention. "
            "Fix the FAIL line(s), then run this again."
        )
    elif warnings:
        print("Everything needed is in place; the WARN line above is optional.")
    else:
        print("Everything checks out - nothing to fix.")
    print()
    if failures:
        # The README says the same fixes in longer form, for whoever is reading
        # the pasted report instead of running the command.
        print("Paste everything above when you ask for help, and try the fixes in README.md,")
        print('under "When something is not working".')
    else:
        print("Paste everything above when you ask for help.")
    return 1 if failures else 0
