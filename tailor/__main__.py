"""CLI: python -m tailor <analyze|apply|status|list|due|export|override|tune|outcome|outcomes|models|doctor|app>

The only network use in the whole tool is `models --download`, run once.

`analyze` writes one analysis.json: skills with importance and evidence, role
type, ranked selection with explanations, composed summary and gap analysis.
`apply` runs the same pipeline, builds the docx (and PDF via LibreOffice), and
logs the application in SQLite. `override` records manual selection edits as
preference pairs; `tune` learns weights from them once there are at least 30,
and only writes data/config.local.yaml on top of a clear cross-validated win
(ranking ignores that file unless --local-weights is passed).

The pipeline itself lives in tailor/pipeline.py so the local API (api/main.py)
runs exactly the same code.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from . import tracker

ROOT = Path(__file__).resolve().parent.parent

# Everything else is imported where it is used. Nothing at module scope may pull
# a third-party package in: `doctor` has to run on a computer where those
# packages are missing, which is exactly what it reports.


def _add_analysis_args(parser: argparse.ArgumentParser, skills: str) -> None:
    parser.add_argument("--skills", default=skills, help="skills dictionary")
    parser.add_argument("--bank", default=str(ROOT / "vault" / "bank"), help="bank directory")
    parser.add_argument(
        "--method", choices=["lexicon", "embedding", "blend"], default="blend",
        help="role-type scoring method",
    )
    parser.add_argument("--no-role", action="store_true", help="skip role typing")
    parser.add_argument("--no-rank", action="store_true", help="skip ranking, summary and gaps")
    parser.add_argument(
        "--local-weights", action="store_true",
        help="use data/config.local.yaml from `tailor tune --write` instead of the defaults",
    )


def build_parser() -> argparse.ArgumentParser:
    # Both hold defaults used below, and importing either one needs a third-party
    # package; `main` reaches `doctor` without ever building this parser.
    from . import feedback
    from .taxonomy import DEFAULT_SKILLS_PATH

    skills = str(DEFAULT_SKILLS_PATH)
    parser = argparse.ArgumentParser(prog="python -m tailor", description="Local resume tailor.")
    sub = parser.add_subparsers(dest="command", required=True)

    analyze_cmd = sub.add_parser("analyze", help="skills, role, ranking, summary and gaps")
    analyze_cmd.add_argument("posting")
    analyze_cmd.add_argument("--out", help="write analysis JSON here (default: stdout)")
    analyze_cmd.add_argument("--candidates", default=str(ROOT / "out" / "candidate_skills.txt"))
    analyze_cmd.add_argument("--no-candidates", action="store_true")
    analyze_cmd.add_argument("--limit", type=int, default=25)
    _add_analysis_args(analyze_cmd, skills)

    apply_cmd = sub.add_parser("apply", help="build the resume and log the application")
    apply_cmd.add_argument("posting")
    apply_cmd.add_argument("--company", required=True)
    apply_cmd.add_argument("--role", required=True)
    apply_cmd.add_argument("--url")
    apply_cmd.add_argument("--notes")
    apply_cmd.add_argument("--out-dir", default=str(ROOT / "out" / "applications"))
    apply_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))
    apply_cmd.add_argument(
        "--leave-slack", action="store_true",
        help="trim one more item so Word's pagination keeps the page limit",
    )
    _add_analysis_args(apply_cmd, skills)

    status_cmd = sub.add_parser("status", help="update an application's status")
    status_cmd.add_argument("application_id", type=int)
    status_cmd.add_argument("status", choices=tracker.STATUSES)
    status_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))

    list_cmd = sub.add_parser("list", help="list applications")
    list_cmd.add_argument("--status", choices=tracker.STATUSES)
    list_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))

    due_cmd = sub.add_parser("due", help="applications whose follow-up date has arrived")
    due_cmd.add_argument("--today", help="override today's date (YYYY-MM-DD)")
    due_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))

    export_cmd = sub.add_parser("export", help="export applications to CSV")
    export_cmd.add_argument("path")
    export_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))

    override_cmd = sub.add_parser("override", help="record a manual selection change")
    override_cmd.add_argument("--analysis", required=True, help="the analysis.json that was edited")
    choice = override_cmd.add_mutually_exclusive_group(required=True)
    choice.add_argument("--drop", metavar="ID", help="project Kate removed")
    choice.add_argument("--add", metavar="ID", help="project Kate pulled in")
    choice.add_argument("--order", metavar="ID,ID,...", help="projects in Kate's preferred order")
    override_cmd.add_argument("--db", default=str(feedback.DEFAULT_FEEDBACK_DB))

    tune_cmd = sub.add_parser("tune", help="learn weights from override history")
    tune_cmd.add_argument("--write", action="store_true", help="save data/config.local.yaml when clearly better")
    tune_cmd.add_argument("--db", default=str(feedback.DEFAULT_FEEDBACK_DB))

    outcome_cmd = sub.add_parser("outcome", help="record what happened after applying")
    outcome_cmd.add_argument("application_id", type=int)
    outcome_cmd.add_argument("outcome", choices=feedback.OUTCOMES)
    outcome_cmd.add_argument("--notes")
    outcome_cmd.add_argument("--db", default=str(feedback.DEFAULT_FEEDBACK_DB))
    outcome_cmd.add_argument("--app-db", default=str(tracker.DEFAULT_DB))

    outcomes_cmd = sub.add_parser("outcomes", help="descriptive outcome counts")
    outcomes_cmd.add_argument("--db", default=str(feedback.DEFAULT_FEEDBACK_DB))

    attest_cmd = sub.add_parser("attest", help="record skills you have in your bank")
    attest_cmd.add_argument("items", nargs="*", help="skill ids or names")
    attest_cmd.add_argument("--from-analysis", help="add every missing must-have from this analysis.json")
    attest_cmd.add_argument("--list", action="store_true", help="show what is already attested")
    attest_cmd.add_argument("--date", help="override today (YYYY-MM-DD)")
    attest_cmd.add_argument(
        "--confirm-id", help="record one free-text phrase as this dictionary id (after reviewing the suggestions)"
    )
    attest_cmd.add_argument("--remove", metavar="ID", help="remove an attested skill")
    attest_cmd.add_argument("--correct", metavar="ID", help="correct an attested entry")
    attest_cmd.add_argument("--to", metavar="ID", help="with --correct: the right dictionary id")
    attest_cmd.add_argument("--claim", help="with --correct: replace the stored wording (empty clears it)")
    attest_cmd.add_argument("--skills", default=skills, help="skills dictionary")

    skills_cmd = sub.add_parser("skills", help="before/after of the skills groups for one posting")
    skills_cmd.add_argument("posting", help="posting text file (ignored with --analysis)")
    skills_cmd.add_argument("--analysis", help="reuse an existing analysis.json instead of recomputing")
    _add_analysis_args(skills_cmd, skills)

    keywords_cmd = sub.add_parser("keywords", help="must-have coverage of a built docx")
    keywords_cmd.add_argument("docx")
    keywords_cmd.add_argument("--analysis", required=True, help="the analysis.json the docx was built from")
    keywords_cmd.add_argument("--skills", default=skills)

    audit_cmd = sub.add_parser("audit", help="check a built docx against the bank")
    audit_cmd.add_argument("docx")
    audit_cmd.add_argument("--bank", default=str(ROOT / "vault" / "bank"))
    audit_cmd.add_argument("--skills", default=skills)

    deadnotes_cmd = sub.add_parser("deadnotes", help="bank notes no application has selected")
    deadnotes_cmd.add_argument("--db", default=str(tracker.DEFAULT_DB))
    deadnotes_cmd.add_argument("--bank", default=str(ROOT / "vault" / "bank"))
    deadnotes_cmd.add_argument("--limit", type=int, default=25)

    models_cmd = sub.add_parser("models", help="check or download the embedding model")
    models_cmd.add_argument("--download", action="store_true")

    sub.add_parser("doctor", help="check this computer and print what to fix")

    app_cmd = sub.add_parser("app", help="run the local web app and open it in the browser")
    app_cmd.add_argument(
        "--port", type=int, default=8000,
        help="first port to try; a taken port moves to the next free one",
    )
    app_cmd.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    return parser


def models_command(args: argparse.Namespace) -> int:
    from .embed import Embedder

    embedder = Embedder()
    if args.download:
        print(f"downloading {embedder.model_name} into {embedder.model_dir} (one-time, network allowed)")
        dimension = embedder.download()
        print(f"ready: {embedder.model_name}, {dimension} dimensions")
        return 0
    if embedder.ensure_ready():
        print(f"ready: {embedder.model_name} ({embedder.model_dir})")
        return 0
    print(f"missing: {embedder.model_name}. Run: python -m tailor models --download")
    return 1


def doctor_command(args: argparse.Namespace | None = None) -> int:
    # Imported on demand: `main` calls this on computers where much else is
    # missing.
    from .doctor import print_report, run_checks

    return print_report(run_checks())


def _free_port(start: int) -> int:
    """The first port at or after `start` that can be bound.

    A copy that is already open holds its port; a non-technical user must never
    meet a traceback because of that, so the next free port is used instead.
    """
    import socket

    for candidate in range(start, 65536):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", candidate))
            except OSError:
                continue
            return candidate
    # `start` was above the port range: let the system hand out any free port.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def app_command(args: argparse.Namespace) -> int:
    """Serve the API and the built page from one process, then open a browser."""
    import threading
    import time
    import urllib.request
    import webbrowser

    import uvicorn

    from .embed import Embedder

    index = ROOT / "ui" / "out" / "index.html"
    if not index.is_file():
        print("The web page has not been built yet.")
        print("Run: cd ui && npm install && npm run build")
        return 1

    embedder = Embedder()
    if not embedder.ensure_ready():
        print("First run: downloading the local language model (one time, needs internet)...")
        try:
            embedder.download()
        except Exception as error:  # noqa: BLE001 - show whatever the download failed with
            print(f"Could not download the model: {error}")
            print("Check the internet connection and start the app again.")
            return 1
        print("Model ready.")

    port = _free_port(args.port)
    if port != args.port:
        print(f"Port {args.port} is already in use, so this run used {port} instead.")
        print("That is fine: one window runs one copy, and this one has its own address.")
        print()

    url = f"http://127.0.0.1:{port}"
    if not args.no_browser:

        def open_when_ready() -> None:
            # Open only once the server actually answers, so a failed start does
            # not leave a browser tab on an error page.
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen(f"{url}/api/health", timeout=1):
                        webbrowser.open(url)
                        return
                except Exception:  # noqa: BLE001 - the server is still starting
                    time.sleep(0.3)

        threading.Thread(target=open_when_ready, daemon=True).start()

    print()
    print(f"Resume tailor is running at {url}")
    print("Leave this window open. Press Ctrl+C when you are done.")
    print()
    try:
        uvicorn.run("api.main:app", host="127.0.0.1", port=port, log_level="warning")
    except OSError as error:
        detail = str(error)
    except SystemExit as error:  # uvicorn calls sys.exit(1) when it cannot bind
        if error.code in (None, 0):
            return 0
        detail = "another copy may have taken it"
    else:
        return 0
    print()
    print(f"The app could not start on port {port}: {detail}")
    print("Close the other copy of the resume tailor, then start this again.")
    return 1


def _print_summary_block(analysis: dict) -> None:
    by_rank: dict[str, list[str]] = {"must": [], "nice": [], "mentioned": []}
    for skill in analysis["skills"]:
        by_rank[skill["importance"]].append(skill["id"])
    print(
        f"{len(analysis['skills'])} skills: "
        f"{len(by_rank['must'])} must, {len(by_rank['nice'])} nice, "
        f"{len(by_rank['mentioned'])} mentioned",
        file=sys.stderr,
    )
    for level in ("must", "nice"):
        if by_rank[level]:
            print(f"  {level}: {', '.join(by_rank[level])}", file=sys.stderr)

    if "role_type" in analysis:
        role = analysis["role_type"]
        print(f"role: {role['label']} (margin {role['margin']:.2f}, method {role['method']})", file=sys.stderr)

    if "summary_checks" in analysis:
        checks = analysis["summary_checks"]
        verdict = "passed" if checks.get("passed") else "FALLBACK: " + "; ".join(checks.get("reasons") or [])
        print(f"summary ({checks.get('source')}): {analysis['summary']}", file=sys.stderr)
        print(f"  verify: {verdict}", file=sys.stderr)

    if "coverage" in analysis:
        missing = ", ".join(skill["name"] for skill in analysis.get("missing_skills") or []) or "none"
        print(
            f"coverage: {analysis['coverage']:.2f} of must-haves "
            f"({analysis['must_covered']}/{analysis['must_total']}); missing: {missing}",
            file=sys.stderr,
        )


def analyze_command(args: argparse.Namespace) -> int:
    from .candidates import discover, write_candidate_file
    from .pipeline import ModelMissing, bank_tags, build_analysis, options_from_namespace
    from .taxonomy import Taxonomy

    posting_path = Path(args.posting)
    if not posting_path.is_file():
        print(f"error: no such posting: {posting_path}", file=sys.stderr)
        return 1
    try:
        analysis = build_analysis(posting_path.read_text(encoding="utf-8"), options_from_namespace(args))
    except ModelMissing as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    payload = json.dumps(analysis, indent=2, ensure_ascii=False)
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(payload + "\n", encoding="utf-8")
        print(f"wrote {target}")
    else:
        print(payload)

    _print_summary_block(analysis)

    if analysis.get("ranking"):
        projects = [entry for entry in analysis["ranking"] if entry["type"] == "project"]
        print(f"ranking: {len(analysis['ranking'])} bank items", file=sys.stderr)
        for entry in projects[:3]:
            features = entry["features"]
            print(
                f"  {entry['id']:<20} {entry['score']:.3f}  "
                f"(skill {features['skill']:.2f}, tfidf {features['tfidf']:.2f}, "
                f"semantic {features['semantic']:.2f}, prior {features['prior']:.2f})",
                file=sys.stderr,
            )

    if not args.no_candidates:
        taxonomy = Taxonomy.load(args.skills)
        terms = discover(
            posting_path.read_text(encoding="utf-8"), taxonomy, bank_tags(Path(args.bank)), args.limit
        )
        written = write_candidate_file(args.candidates, terms, posting_path.name)
        print(f"candidates: {written} ({len(terms)} new terms)", file=sys.stderr)
    return 0


def apply_command(args: argparse.Namespace) -> int:
    from .pipeline import (
        BuildError,
        ModelMissing,
        build_analysis,
        build_documents,
        options_from_namespace,
        relative_to_root,
        slugify,
    )

    posting_path = Path(args.posting)
    if not posting_path.is_file():
        print(f"error: no such posting: {posting_path}", file=sys.stderr)
        return 1
    posting_text = posting_path.read_text(encoding="utf-8")
    try:
        analysis = build_analysis(posting_text, options_from_namespace(args))
    except ModelMissing as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    stem = slugify(f"{args.company}-{args.role}")
    try:
        built = build_documents(
            analysis,
            out_dir=Path(args.out_dir),
            stem=stem,
            company=args.company,
            role=args.role,
            leave_slack=args.leave_slack,
            bank_dir=Path(args.bank),
        )
    except (BuildError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    coverage = float(analysis.get("coverage") or 0.0)
    connection = tracker.connect(args.db)
    application_id = tracker.add_application(
        connection,
        company=args.company,
        role=args.role,
        url=args.url,
        posting_text=posting_text,
        extracted_json=json.dumps(built["analysis"], ensure_ascii=False),
        match_score=int(round(coverage * 100)),
        resume_docx_path=relative_to_root(built["docx"]),
        selection_json=json.dumps(built["selection"], indent=2, ensure_ascii=False),
        notes=args.notes,
    )

    print(f"logged application #{application_id}: {args.company} / {args.role} (status saved)")
    print(f"docx: {built['docx']}")
    print(f"pdf:  {built['pdf']}{'' if built['pdf'].is_file() else ' (missing - is LibreOffice installed?)'}")
    for warning in built["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    _print_audit(built["audit"])
    _print_keywords(built["keywords"])
    _print_summary_block(analysis)
    return 0


def _print_rows(rows: list) -> None:
    if not rows:
        print("no applications matched")
        return
    columns = ("id", "company", "role", "status", "applied_at", "follow_up_at")
    widths = {name: max(len(name), *(len(str(row[name] or "-")) for row in rows)) for name in columns}
    print("  ".join(name.ljust(widths[name]) for name in columns))
    for row in rows:
        print("  ".join(str(row[name] or "-").ljust(widths[name]) for name in columns))


def status_command(args: argparse.Namespace) -> int:
    connection = tracker.connect(args.db)
    row = tracker.set_status(connection, args.application_id, args.status)
    if row is None:
        print(f"error: no application #{args.application_id}", file=sys.stderr)
        return 1
    print(
        f"#{row['id']} {row['company']} / {row['role']} -> {row['status']}"
        f" (applied {row['applied_at'] or '-'}, follow-up {row['follow_up_at'] or '-'})"
    )
    return 0


def list_command(args: argparse.Namespace) -> int:
    _print_rows(tracker.list_applications(tracker.connect(args.db), args.status))
    return 0


def due_command(args: argparse.Namespace) -> int:
    today = date.fromisoformat(args.today) if args.today else None
    rows = tracker.due_followups(tracker.connect(args.db), today)
    _print_rows(rows)
    return 0


def export_command(args: argparse.Namespace) -> int:
    target = tracker.export_csv(tracker.connect(args.db), args.path)
    print(f"wrote {target}")
    return 0


def override_command(args: argparse.Namespace) -> int:
    from . import feedback

    path = Path(args.analysis)
    if not path.is_file():
        print(f"error: no such analysis file: {path}", file=sys.stderr)
        return 1
    analysis = json.loads(path.read_text(encoding="utf-8"))
    ranking = analysis.get("ranking") or []
    try:
        if args.drop:
            preferences, action = feedback.pairs_from_selection(ranking, drop=args.drop), "drop"
        elif args.add:
            preferences, action = feedback.pairs_from_selection(ranking, add=args.add), "add"
        else:
            order = [item.strip() for item in args.order.split(",") if item.strip()]
            preferences, action = feedback.pairs_from_selection(ranking, order=order), "reorder"
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    connection = feedback.connect(args.db)
    feedback.log_preferences(
        connection, preferences, posting_hash=analysis.get("posting_hash"), action=action
    )
    total = len(feedback.load_preferences(connection))
    print(
        f"logged {len(preferences)} preference pair(s); {total} recorded "
        f"(tuning unlocks at {feedback.MIN_OVERRIDE_PAIRS})"
    )
    return 0


def tune_command(args: argparse.Namespace) -> int:
    from . import feedback
    from .rank import load_rank_config

    connection = feedback.connect(args.db)
    default = load_rank_config()["weights"]
    try:
        proposal = feedback.suggest_weights(connection, default)
    except feedback.NotEnoughData as error:
        print(f"not yet: {error}")
        return 1

    comparison = proposal["comparison"]
    print(f"pairs: {comparison['pairs']}, folds: {comparison['folds']}")
    print("weights   default -> tuned")
    for name in feedback.FEATURES:
        print(f"  {name:<8} {default[name]:.3f} -> {proposal['weights'][name]:.3f}")
    print(
        f"held-out pair accuracy: default {comparison['default_accuracy']:.3f}, "
        f"tuned {comparison['tuned_accuracy']:.3f}"
    )
    if not proposal["clearly_better"]:
        print(f"kept the defaults (a win of {feedback.IMPROVEMENT_MARGIN:.2f} is required)")
        return 0

    print("tuned weights are clearly better")
    if args.write:
        target = feedback.save_local_weights(
            proposal["weights"],
            meta={"pairs": comparison["pairs"], "comparison": comparison},
        )
        print(f"wrote {target}; ranking uses it only with --local-weights")
    else:
        print("re-run with --write to save them; nothing is applied automatically")
    return 0


def outcome_command(args: argparse.Namespace) -> int:
    from . import feedback

    applications = tracker.connect(args.app_db)
    row = tracker.get_application(applications, args.application_id)
    if row is None:
        print(f"error: no application #{args.application_id}", file=sys.stderr)
        return 1
    try:
        extracted = json.loads(row["extracted_json"] or "{}")
    except json.JSONDecodeError:
        extracted = {}

    connection = feedback.connect(args.db)
    feedback.log_outcome(
        connection,
        outcome=args.outcome,
        application_id=args.application_id,
        posting_hash=extracted.get("posting_hash"),
        features={"coverage": extracted.get("coverage"), "match_score": row["match_score"]},
        notes=args.notes,
    )
    print(f"logged {args.outcome!r} for application #{args.application_id}")
    return 0


def outcomes_command(args: argparse.Namespace) -> int:
    from . import feedback

    summary = feedback.outcome_summary(feedback.connect(args.db))
    print(f"{summary['total']} outcome(s) recorded")
    for outcome, count in summary["counts"].items():
        if count:
            print(f"  {outcome:<12} {count}")
    if summary["descriptive_only"]:
        print(f"  descriptive only: {summary['total']}/{feedback.MIN_OUTCOMES} needed before any rate is shown")
    else:
        for name, bucket in summary["buckets"].items():
            print(f"  coverage {name:<9} applications {bucket['applications']:>3}  interviews {bucket['interviews']:>3}")
    print(summary["note"])
    return 0


def _print_attest_result(result: dict) -> int:
    added = ", ".join(item["name"] for item in result["added"]) or "nothing new"
    already = ", ".join(item["name"] for item in result["already"])
    print(f"bank note: {result['path']}")
    print(f"added: {added}")
    if already:
        print(f"already there: {already}")
    if result["added"]:
        print("re-run analyze or rebuild to cite them")
    return 0


def attest_command(args: argparse.Namespace) -> int:
    from .attest import attest as attest_skills
    from .attest import remove_skill, resolve, sorted_entries, suggest_skills, update_entry
    from .taxonomy import Taxonomy

    taxonomy = Taxonomy.load(args.skills)

    if args.list:
        entries = sorted_entries()
        if not entries:
            print("nothing attested yet")
            return 0
        for entry in entries:
            claim = f'  (as "{entry["claim"]}")' if entry.get("claim") else ""
            print(f"  {entry['on'] or 'undated':<12} {entry['id']:<18} {entry['name']}{claim}")
        return 0

    if args.remove:
        try:
            result = remove_skill(args.remove)
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(f"removed {result['removed']['name']} ({result['removed']['on'] or 'undated'})")
        if result["remaining"] == 0:
            print("no attested skills left; the bank note was deleted")
        return 0

    if args.correct:
        try:
            result = update_entry(
                args.correct, taxonomy, new_skill_id=args.to, claim=args.claim
            )
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        entry = result["entry"]
        claim = f', as "{entry["claim"]}"' if entry.get("claim") else ""
        print(f"updated: {entry['name']} ({entry['id']}), claimed {entry['on'] or 'undated'}{claim}")
        return 0

    today = date.fromisoformat(args.date) if args.date else None

    # Free text in Kate's own words: show the closest entries, add nothing.
    if args.confirm_id:
        if len(args.items) != 1 or not args.items[0].strip():
            print("error: --confirm-id needs exactly one phrase to record", file=sys.stderr)
            return 1
        phrase = args.items[0].strip()
        try:
            result = attest_skills(
                [args.confirm_id], taxonomy, today=today, claims={args.confirm_id: phrase}
            )
        except ValueError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        return _print_attest_result(result)

    wanted = list(args.items)
    if args.from_analysis:
        path = Path(args.from_analysis)
        if not path.is_file():
            print(f"error: no such analysis file: {path}", file=sys.stderr)
            return 1
        analysis = json.loads(path.read_text(encoding="utf-8"))
        missing = [skill["id"] for skill in analysis.get("missing_skills") or []]
        if not missing and not wanted:
            print("nothing missing from that analysis")
            return 0
        wanted += missing

    if not wanted:
        print("error: name a skill, or pass --from-analysis", file=sys.stderr)
        return 1

    exact: list[str] = []
    unresolved: list[str] = []
    for item in wanted:
        resolved = resolve(item, taxonomy)
        (exact if resolved else unresolved).append(resolved or item)

    if unresolved:
        for phrase in unresolved:
            suggestions = suggest_skills(phrase, taxonomy)
            if not suggestions:
                print(f"{phrase!r} - no close dictionary entry; try the standard skill name")
                continue
            print(f"{phrase!r} - closest entries (nothing added yet):")
            for suggestion in suggestions:
                print(
                    f"  {suggestion['id']:<18} {suggestion['name']:<18} "
                    f"{suggestion['score']:.2f}  {suggestion['reason']}"
                )
            print(f"  confirm with: python -m tailor attest \"{phrase}\" --confirm-id {suggestions[0]['id']}")
        if not exact:
            return 2
        print("adding only the exact matches; nothing was guessed")

    try:
        result = attest_skills(exact, taxonomy, today=today)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return _print_attest_result(result)


def _print_audit(report: dict) -> None:
    if report["ok"]:
        checked = report["checked"]
        print(
            f"audit: clean ({checked.get('numbers', 0)} number(s), "
            f"{checked.get('skills', 0)} skill mention(s) traced to the bank)",
            file=sys.stderr,
        )
        return
    print(f"audit: {len(report['violations'])} untraceable claim(s)", file=sys.stderr)
    for violation in report["violations"]:
        label = violation.get("name") or violation["value"]
        context = f" in: {violation['context']}" if violation.get("context") else ""
        print(f"  {violation['kind']} {label!r}{context}", file=sys.stderr)


def _print_keywords(report: dict) -> None:
    total = report.get("must_total") or 0
    if not total:
        print("keywords: no must-haves in this posting", file=sys.stderr)
        return
    print(
        f"keywords: {report['covered']}/{total} must-haves appear in the PDF "
        f"({report['coverage']:.0%})",
        file=sys.stderr,
    )
    for row in report["skills"]:
        if row["status"] == "named":
            print(f"  ok       {row['name']}", file=sys.stderr)
        elif row["status"] == "renamed":
            print(
                f"  renamed  {row['name']} as \"{row['found']}\" "
                f"(posting said \"{row['posting_term']}\")",
                file=sys.stderr,
            )
        else:
            print(f"  MISSING  {row['name']} - posting: {row['evidence']}", file=sys.stderr)


def keywords_command(args: argparse.Namespace) -> int:
    from .audit import AuditError
    from .keywords import keyword_coverage
    from .taxonomy import Taxonomy

    path = Path(args.analysis)
    if not path.is_file():
        print(f"error: no such analysis file: {path}", file=sys.stderr)
        return 1
    analysis = json.loads(path.read_text(encoding="utf-8"))
    try:
        report = keyword_coverage(Path(args.docx), analysis, Taxonomy.load(args.skills))
    except AuditError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    _print_keywords(report)
    return 0


def skills_command(args: argparse.Namespace) -> int:
    from .pipeline import build_analysis, options_from_namespace

    if args.analysis:
        path = Path(args.analysis)
        if not path.is_file():
            print(f"error: no such analysis file: {path}", file=sys.stderr)
            return 1
        analysis = json.loads(path.read_text(encoding="utf-8"))
    else:
        posting = Path(args.posting)
        if not posting.is_file():
            print(f"error: no such posting file: {posting}", file=sys.stderr)
            return 1
        analysis = build_analysis(
            posting.read_text(encoding="utf-8"), options_from_namespace(args)
        )

    plan = analysis.get("skills_plan") or {}
    if not plan:
        print("no skills plan in that analysis; rebuild it with the current version")
        return 1

    role = analysis.get("role") or "this posting"
    print(f"skills plan for {role}")
    for entry in plan.values():
        if entry["items"] == entry["before"]:
            continue
        print(f"{entry['label']}:")
        print("  before: " + ", ".join(entry["before"]))
        print("  after:  " + ", ".join(entry["items"]))
        if entry["dropped"]:
            print("  dropped: " + ", ".join(entry["dropped"]))
        if entry["matched"]:
            print("  posting asked for: " + ", ".join(entry["matched"]))

    unchanged = [entry["label"] for entry in plan.values() if entry["items"] == entry["before"]]
    if unchanged:
        print("unchanged: " + ", ".join(unchanged))

    missing = [str(skill.get("name") or skill.get("id")) for skill in analysis.get("missing_skills") or []]
    if missing:
        print("still missing from the bank (not added): " + ", ".join(missing))
    print("items only move or drop; nothing new is written")
    return 0


def audit_command(args: argparse.Namespace) -> int:
    import json

    from .audit import AuditError, audit_document
    from .bank import load_bank
    from .taxonomy import Taxonomy

    # A build writes the lines it took from profile.json into its selection
    # file; skipping them keeps the person's own headline out of the verdict.
    exempt: tuple = ()
    selection_path = Path(args.docx).with_suffix(".selection.json")
    if selection_path.is_file():
        try:
            exempt = tuple(json.loads(selection_path.read_text(encoding="utf-8")).get("profileLines") or ())
        except (OSError, json.JSONDecodeError):
            exempt = ()

    try:
        report = audit_document(
            Path(args.docx), load_bank(args.bank), Taxonomy.load(args.skills), exempt_lines=exempt
        )
    except AuditError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    _print_audit(report)
    return 0 if report["ok"] else 1


def deadnotes_command(args: argparse.Namespace) -> int:
    from .deadnotes import dead_notes

    report = dead_notes(args.bank, tracker.connect(args.db), limit=args.limit)
    if report["applications"] == 0:
        print(report["message"])
        return 0

    print(
        f"{report['applications']} application(s) reviewed; "
        f"{report['unused']} of {report['total_notes']} notes never selected"
    )
    if not report["rows"]:
        print("every note has been used at least once")
        return 0
    print(f"{'id':<22} {'type':<10} {'top10':>5}  title")
    for row in report["rows"]:
        print(f"{row['id']:<22} {row['type']:<10} {row['top_ten']:>5}  {row['title']}")
    print("nothing was deleted; prune the bank by hand if a note no longer serves you")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["doctor"]:
        # Before the parser: building it needs the packages whose absence is
        # exactly what `doctor` reports.
        return doctor_command()
    args = build_parser().parse_args(argv)
    handlers = {
        "analyze": analyze_command,
        "apply": apply_command,
        "status": status_command,
        "list": list_command,
        "due": due_command,
        "export": export_command,
        "override": override_command,
        "tune": tune_command,
        "outcome": outcome_command,
        "outcomes": outcomes_command,
        "attest": attest_command,
        "audit": audit_command,
        "skills": skills_command,
        "keywords": keywords_command,
        "deadnotes": deadnotes_command,
        "models": models_command,
        # Also reached above, before the parser, when the packages are missing;
        # it is listed here so `--help` shows the command.
        "doctor": doctor_command,
        "app": app_command,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
