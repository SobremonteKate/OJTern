"""Print precision/recall, role accuracy and a confusion matrix for labelled postings.

    python -m eval.run_eval
    python -m eval.run_eval --postings tests/samples/postings --labels tests/samples/labels
    python -m eval.run_eval --method lexicon|embedding|blend

Methods compare the role-typing variants from roadmap Phase 2. `lexicon` needs
no model; `embedding` and `blend` require `python -m tailor models --download`
once. Labels come from Kate by hand; the tool never invents them.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from eval.metrics import score_posting, totals
from tailor.extract import analyze
from tailor.roletype import RoleTyper
from tailor.taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent


class RuleExtractor:
    """Phase 1 extraction plus the Phase 2 role typer."""

    name = "tailor rules + role typing"

    def __init__(self, taxonomy: Taxonomy, role_typer: RoleTyper | None, method: str):
        self.taxonomy = taxonomy
        self.role_typer = role_typer
        self.method = method

    def extract(self, text: str) -> dict:
        return analyze(text, self.taxonomy, role_typer=self.role_typer, method=self.method)


def load_labelled(postings_dir: Path, labels_dir: Path, warn=print) -> list[tuple[str, dict, str]]:
    """Pair every posting .txt with labels/<stem>.json; skip and warn on anything missing."""
    pairs: list[tuple[str, dict, str]] = []
    postings = sorted(postings_dir.glob("*.txt"))
    if not postings:
        return pairs

    for path in postings:
        label_path = labels_dir / f"{path.stem}.json"
        if not label_path.exists():
            warn(f"skip {path.name}: no label at {label_path.relative_to(ROOT)}")
            continue
        try:
            label = json.loads(label_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            warn(f"skip {path.name}: {label_path.name} is not valid JSON ({exc})")
            continue
        pairs.append((path.name, label, path.read_text(encoding="utf-8")))

    labelled_stems = {name.rsplit(".", 1)[0] for name, _, _ in pairs}
    for label_path in sorted(labels_dir.glob("*.json")):
        if label_path.stem.startswith("_"):
            continue  # _template.json and friends are not postings
        if label_path.stem not in labelled_stems:
            warn(f"note: {label_path.name} has no matching posting in {postings_dir}")
    return pairs


def format_table(rows: list[tuple[str, dict]]) -> str:
    header = f"{'posting':<28} {'must P':>7} {'must R':>7} {'nice P':>7} {'nice R':>7} {'role':>6}"
    lines = [header, "-" * len(header)]
    for name, score in rows:
        predicted = score["role"]["predicted"]
        expected = score["role"]["expected"]
        role = "ok" if score["role"]["correct"] else ("-" if not expected else (predicted or "miss"))
        lines.append(
            f"{name[:28]:<28} "
            f"{score['must']['precision']:>7.3f} {score['must']['recall']:>7.3f} "
            f"{score['nice']['precision']:>7.3f} {score['nice']['recall']:>7.3f} {role:>6}"
        )
    return "\n".join(lines)


def format_confusion(rows: list[tuple[str, dict]]) -> str | None:
    """Confusion matrix over postings that carry a hand-written role label."""
    expected_labels = sorted({s["role"]["expected"] for _, s in rows if s["role"]["expected"]})
    if not expected_labels:
        return None
    predicted_labels = sorted(
        {str(s["role"]["predicted"]) for _, s in rows if s["role"]["predicted"]} | {"mixed"}
    )
    matrix = {expected: {predicted: 0 for predicted in predicted_labels} for expected in expected_labels}
    for _, score in rows:
        expected = score["role"]["expected"]
        predicted = str(score["role"]["predicted"])
        if expected and predicted in matrix[expected]:
            matrix[expected][predicted] += 1

    width = max(12, max(len(label) for label in predicted_labels + expected_labels) + 2)
    header = " " * 18 + "".join(f"{label[: width - 1]:>{width}}" for label in predicted_labels)
    lines = ["confusion matrix (rows = hand label, columns = predicted)", header]
    for expected in expected_labels:
        cells = "".join(f"{matrix[expected][predicted]:>{width}}" for predicted in predicted_labels)
        lines.append(f"{expected[:17]:<18}{cells}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate skill extraction and role typing.")
    parser.add_argument("--postings", default=str(ROOT / "tests" / "postings"))
    parser.add_argument("--labels", default=str(ROOT / "tests" / "labels"))
    parser.add_argument("--skills", default=None, help="skills dictionary (default: data/skills.yaml)")
    parser.add_argument(
        "--method", choices=["lexicon", "embedding", "blend"], default="blend",
        help="role-type scoring method",
    )
    args = parser.parse_args(argv)

    postings_dir, labels_dir = Path(args.postings), Path(args.labels)
    taxonomy = Taxonomy.load(args.skills) if args.skills else Taxonomy.load()
    role_typer = RoleTyper.load()
    if args.method in {"embedding", "blend"} and not role_typer.embedder_ready():
        print(
            "error: the embedding model is not available offline. "
            "Run once: python -m tailor models --download (or use --method lexicon)",
            file=sys.stderr,
        )
        return 2
    extractor = RuleExtractor(taxonomy, role_typer, args.method)

    print(f"extractor: {extractor.name}, dictionary: {len(taxonomy)} skills, role method: {args.method}")
    pairs = load_labelled(postings_dir, labels_dir)

    if not pairs:
        print("\nno labelled postings yet -- nothing to score.")
        print("Add real postings as tests/postings/*.txt and hand-write tests/labels/*.json.")
        print("The synthetic smoke set lives in tests/samples/ and is not a real score.")
        return 0

    rows = []
    for name, label, text in pairs:
        rows.append((name, score_posting(extractor.extract(text), label)))

    print()
    print(format_table(rows))

    summary = totals([score for _, score in rows])
    print()
    print(f"postings scored: {len(rows)}")
    print(f"macro precision  must {summary['must_precision']:.3f}   nice {summary['nice_precision']:.3f}")
    print(f"macro recall     must {summary['must_recall']:.3f}   nice {summary['nice_recall']:.3f}")
    if summary["role_labelled"]:
        print(
            f"role accuracy    {summary['role_accuracy']:.3f} over "
            f"{summary['role_labelled']} labelled postings"
        )
    else:
        print("role accuracy    n/a (no posting has a role_type label)")

    matrix = format_confusion(rows)
    if matrix:
        print()
        print(matrix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
