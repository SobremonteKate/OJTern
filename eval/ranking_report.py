"""Write eval/ranking_report.md: top projects per labelled posting, with explanations.

    python -m eval.ranking_report
    python -m eval.ranking_report --postings tests/samples/postings --labels tests/samples/labels

This is the Phase 3 review artefact: each row shows the score, the four feature
values, the matched skills, and the posting sentence the item answers, so the
choice can be argued with instead of trusted.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from eval.run_eval import ROOT, load_labelled
from tailor.bank import load_bank
from tailor.clean import clean
from tailor.embed import Embedder
from tailor.extract import analyze
from tailor.rank import load_rank_config, rank_items
from tailor.roletype import RoleTyper
from tailor.taxonomy import Taxonomy


def _cell(value: str) -> str:
    return str(value).replace("|", "\\|").strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the ranking review report.")
    parser.add_argument("--postings", default=str(ROOT / "tests" / "postings"))
    parser.add_argument("--labels", default=str(ROOT / "tests" / "labels"))
    parser.add_argument("--bank", default=str(ROOT / "vault" / "bank"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "ranking_report.md"))
    parser.add_argument("--top", type=int, default=3, help="projects per posting")
    args = parser.parse_args(argv)

    pairs = load_labelled(Path(args.postings), Path(args.labels))
    target = Path(args.out)

    if not pairs:
        target.write_text(
            "# Ranking report\n\nNo labelled postings yet, so there is nothing to rank.\n"
            "Add real postings and labels, or run against the synthetic set:\n\n"
            "```\npython -m eval.ranking_report --postings tests/samples/postings "
            "--labels tests/samples/labels\n```\n",
            encoding="utf-8",
        )
        print(f"wrote {target} (no labelled postings)")
        return 0

    notes = load_bank(args.bank)
    if not notes:
        print(f"error: no bank notes under {args.bank}", flush=True)
        return 1

    taxonomy = Taxonomy.load()
    embedder = Embedder()
    if not embedder.ensure_ready():
        print("error: run once: python -m tailor models --download")
        return 2
    role_typer = RoleTyper.load(embedder=embedder)
    config = load_rank_config()

    lines = [
        "# Ranking report",
        "",
        f"Bank: `{args.bank}` ({len(notes)} notes). Scores are "
        + " + ".join(
            f"{weight:g}x{name}" for name, weight in config["weights"].items()
        )
        + ".",
        "",
    ]

    for name, label, text in pairs:
        posting = clean(text)
        analysis = analyze(text, taxonomy, role_typer=role_typer)
        ranking = rank_items(
            notes, posting, analysis, taxonomy, embedder,
            weights=config["weights"], top_bullets=config["top_bullets"],
        )
        projects = [entry for entry in ranking if entry["type"] == "project"][: args.top]

        must = ", ".join(label.get("must") or []) or "-"
        role = analysis["role_type"]
        lines += [
            f"## {name}",
            "",
            f"- hand label role: **{label.get('role_type') or '-'}**, predicted "
            f"**{role['label']}** (margin {role['margin']:.2f})",
            f"- must-have skills: {must}",
            "",
            "| # | project | score | skill | tfidf | semantic | prior | matched skills | best-matching sentence |",
            "| - | ------- | ----- | ----- | ----- | -------- | ----- | -------------- | ---------------------- |",
        ]
        for position, entry in enumerate(projects, start=1):
            features = entry["features"]
            lines.append(
                f"| {position} | {_cell(entry['id'])} | {entry['score']:.3f} | "
                f"{features['skill']:.2f} | {features['tfidf']:.2f} | "
                f"{features['semantic']:.2f} | {features['prior']:.2f} | "
                f"{_cell(', '.join(entry['matched_skills']) or '-')} | "
                f"{_cell(entry['top_sentence'] or '-')} |"
            )
        lines.append("")

    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {target} ({len(pairs)} postings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
