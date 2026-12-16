"""Measure the composed summary across banks and postings (offline, deterministic).

`eval/run_eval.py` scores skill extraction and role typing. Nothing measured the
summary itself, so every change to the composer was judged by reading a handful
of applications. This runs a small matrix of banks and postings through the real
`compose_summary` and reports what came out:

- composed vs kept saved summary vs nothing,
- whether the skills, proof and certificate sentences are present,
- characters used and how many items were trimmed to fit,
- whether `verify()` passed, and whether each scenario's expectation held.

The banks are synthetic and built in a temporary folder; this is a wiring and
regression check, not a quality score on real resumes.

    python -m eval.summary_report
    python -m eval.summary_report --write      # writes eval/summary_report.md
"""

from __future__ import annotations

import argparse
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from tailor.bank import load_bank
from tailor.compose import compose_summary, load_templates
from tailor.taxonomy import Taxonomy

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "eval" / "summary_report.md"

FACTS = """---
type: facts
id: fact-projects
claim: "Delivered 10+ client web projects since 2020"
tags: [web, fullstack]
---
"""

SKILLS_TOOLS = """---
type: skills
id: core
label: Core
tags: [react, nodejs]
items: "React, Node.js"
---
"""

SKILLS_FOUR = """---
type: skills
id: four
label: Core
tags: [react, nodejs, typescript, php]
items: "React, Node.js, TypeScript, PHP"
---
"""

CERTS_TAGGED = """---
type: certs
id: certs-data
label: Data and Cloud
tags: [cloud, aws]
items: "Data Analytics NC III (TESDA); Introduction to Cloud 101 (AWS Education, Sep 2026)"
---
"""

EXPERIENCE_WEB = """---
type: experience
id: freelance
title: Freelance Web Developer
tags: [fullstack, deployment]
weight: 5
---

- Delivered 10+ client web projects end to end, from requirements and database design to deployment and support.
- Built and shipped 3 React and Next.js dashboards for small businesses, each with its own admin login.
"""

SUMMARY_SAVED = """---
type: summary
id: imported-summary
tags: [communication]
text: "Fourth-year Information Systems student looking for a tech internship (OJT) where I can build, ship, and learn."
---
"""

# What an upload produces: no tags anywhere, and the certificate note is
# `always` so the renderer prints it for every posting.
IMPORTED_CERTS = """---
type: certs
id: certifications
label: Certifications
items: "Data Analytics NC III (TESDA), Introduction to Cloud 101 (AWS Education)"
always: true
---
"""

SKILLS_ELSEWHERE = """---
type: skills
id: elsewhere
label: Elsewhere
tags: [docker]
items: "Docker"
---
"""

CONTENT_EXPERIENCE = """---
type: experience
id: content
title: Content Writer
tags: []
weight: 2
---

- Wrote 40+ weekly content marketing briefs for three regional brands and tracked their performance.
"""

FINANCE_EXPERIENCE = """---
type: experience
id: finance
title: Accounts Assistant
tags: []
weight: 2
---

- Reconciled 300+ accounts payable invoices each month and cleared every aging balance before close.
"""

LONG_CERTS = """---
type: certs
id: certs-long
label: Cloud
tags: [cloud]
items: "Advanced Professional Certificate in Cloud Systems Engineering number 1 (Some Polytechnic Institute); Advanced Professional Certificate in Cloud Systems Engineering number 2 (Some Polytechnic Institute); Advanced Professional Certificate in Cloud Systems Engineering number 3 (Some Polytechnic Institute)"
---
"""

FULLSTACK = {
    "role_type": {"label": "fullstack"},
    "tags": ["react", "nodejs"],
    "skills": [
        {"id": "react", "name": "React", "importance": "must", "category": "frontend"},
        {"id": "nodejs", "name": "Node.js", "importance": "must", "category": "backend"},
    ],
}

CLOUD = {
    "role_type": {"label": "cloud-devops"},
    "tags": ["cloud"],
    "skills": [
        {"id": "aws", "name": "AWS", "importance": "must", "category": "cloud"},
    ],
}

ADMIN = {
    "role_type": {"label": "admin-va"},
    "tags": ["communication"],
    "skills": [
        {"id": "communication", "name": "Communication", "importance": "must", "category": "admin-va"},
    ],
}

FULLSTACK_FOUR = {
    "role_type": {"label": "fullstack"},
    "tags": ["react", "nodejs", "typescript", "php"],
    "skills": [
        {"id": skill_id, "name": name, "importance": "must", "category": "languages"}
        for skill_id, name in (
            ("react", "React"),
            ("nodejs", "Node.js"),
            ("typescript", "TypeScript"),
            ("php", "PHP"),
        )
    ],
}

MARKETING = {"role_type": {"label": "default"}, "tags": ["content marketing"], "skills": []}
FINANCE = {"role_type": {"label": "default"}, "tags": ["accounts payable", "bookkeeping"], "skills": []}
UNRELATED = {"role_type": {"label": "fullstack"}, "tags": ["react"], "skills": FULLSTACK["skills"]}


@dataclass
class Scenario:
    """One bank, one posting, and what the composer is expected to do with them."""

    name: str
    domain: str
    notes: dict[str, str]
    analysis: dict
    expect_source: str  # "composed", "base-summary" or "none"
    expect: dict = field(default_factory=dict)  # "proof"/"skills"/"certs": bool
    limits: dict = field(default_factory=dict)


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "hand-built tech",
        "technology",
        {"facts/facts.md": FACTS, "skills/core.md": SKILLS_TOOLS, "certs/data.md": CERTS_TAGGED},
        FULLSTACK,
        "composed",
        {"proof": True, "skills": True, "certs": False},
    ),
    Scenario(
        "hand-built cloud",
        "technology",
        {"facts/facts.md": FACTS, "skills/core.md": SKILLS_TOOLS, "certs/data.md": CERTS_TAGGED},
        CLOUD,
        "composed",
        {"proof": True, "certs": True},
    ),
    Scenario(
        "uploaded resume",
        "technology",
        {
            "summary/imported-summary.md": SUMMARY_SAVED,
            "skills/core.md": SKILLS_TOOLS,
            "experience/freelance.md": EXPERIENCE_WEB,
            "certs/certifications.md": IMPORTED_CERTS,
        },
        FULLSTACK,
        "composed",
        {"proof": True, "certs": True},
    ),
    Scenario(
        "uploaded, no evidence",
        "technology",
        {"summary/imported-summary.md": SUMMARY_SAVED, "skills/core.md": SKILLS_TOOLS},
        ADMIN,
        "base-summary",
    ),
    Scenario(
        "uploaded, nothing useful",
        "technology",
        {"skills/elsewhere.md": SKILLS_ELSEWHERE},
        UNRELATED,
        "none",
    ),
    Scenario(
        "long certificate names",
        "technology",
        {"facts/facts.md": FACTS, "certs/long.md": LONG_CERTS},
        CLOUD,
        "composed",
        {"certs": True},
    ),
    Scenario(
        "long skills sentence",
        "technology",
        {"skills/four.md": SKILLS_FOUR},
        FULLSTACK_FOUR,
        "composed",
        {"skills": True},
        {"max_chars": 120},
    ),
    Scenario(
        "marketing resume, marketing posting",
        "marketing",
        {"experience/content.md": CONTENT_EXPERIENCE},
        MARKETING,
        "composed",
        {"proof": True},
    ),
    Scenario(
        "finance resume, finance posting",
        "finance",
        {"experience/finance.md": FINANCE_EXPERIENCE},
        FINANCE,
        "composed",
        {"proof": True},
    ),
    Scenario(
        "finance resume, unrelated posting",
        "finance",
        {"experience/finance.md": FINANCE_EXPERIENCE},
        {"role_type": {"label": "default"}, "tags": ["packaging design"], "skills": []},
        "none",
    ),
)


def _bank_files(scenario: Scenario, root: Path) -> Path:
    """Write this scenario's notes under `root` and return the bank folder."""
    bank = root / re.sub(r"[^a-z0-9]+", "-", scenario.name.lower()).strip("-")
    for relative, text in scenario.notes.items():
        path = bank / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return bank


def measure(scenario: Scenario, taxonomy: Taxonomy, root: Path, templates: dict) -> dict:
    """Compose one scenario and record what came out. Writes only under `root`."""
    notes = load_bank(_bank_files(scenario, root))
    limits = {**templates["limits"], **scenario.limits}
    result = compose_summary(
        scenario.analysis, notes, taxonomy, templates={**templates, "limits": limits}
    )
    slots = {part.get("slot") for part in result.segments if part.get("slot")}
    source = "base-summary" if result.source.startswith("base-summary:") else result.source
    row = {
        "scenario": scenario.name,
        "domain": scenario.domain,
        "source": source,
        "passed": bool(result.checks.get("passed")),
        "proof": "proof" in slots,
        "skills": "skills" in slots,
        "certs": "certs" in slots,
        "chars": len(result.text),
        "dropped": len(result.checks.get("dropped") or []),
        "reasons": list(result.checks.get("reasons") or []),
    }

    mismatches: list[str] = []
    if row["source"] != scenario.expect_source:
        mismatches.append(
            f"{scenario.name}: expected {scenario.expect_source}, got {row['source']}"
        )
    for key, wanted in scenario.expect.items():
        if row[key] != wanted:
            mismatches.append(f"{scenario.name}: expected {key}={wanted}, got {row[key]}")
    if row["source"] != "none" and not row["passed"]:
        mismatches.append(f"{scenario.name}: verify() failed: {'; '.join(row['reasons'])}")
    row["mismatches"] = mismatches
    return row


def run(root: Path | None = None) -> dict:
    """Measure every scenario; returns rows, totals and expectation mismatches."""
    taxonomy = Taxonomy.load()
    templates = load_templates()
    if root is None:
        with tempfile.TemporaryDirectory(prefix="summary-report-") as temporary:
            rows = [measure(scenario, taxonomy, Path(temporary), templates) for scenario in SCENARIOS]
    else:
        rows = [measure(scenario, taxonomy, Path(root), templates) for scenario in SCENARIOS]

    totals = {
        "scenarios": len(rows),
        "composed": sum(1 for row in rows if row["source"] == "composed"),
        "saved_summary": sum(1 for row in rows if row["source"] == "base-summary"),
        "nothing": sum(1 for row in rows if row["source"] == "none"),
        "verified": sum(1 for row in rows if row["passed"]),
        "with_certificates": sum(1 for row in rows if row["certs"]),
        "trimmed": sum(1 for row in rows if row["dropped"]),
        "longest_chars": max(row["chars"] for row in rows),
    }
    mismatches = [message for row in rows for message in row["mismatches"]]
    return {"rows": rows, "totals": totals, "mismatches": mismatches}


HEADERS = ("scenario", "domain", "source", "proof", "skills", "certs", "chars", "trim")


def _cells(row: dict) -> list[str]:
    return [
        row["scenario"],
        row["domain"],
        row["source"],
        "yes" if row["proof"] else "-",
        "yes" if row["skills"] else "-",
        "yes" if row["certs"] else "-",
        str(row["chars"]),
        str(row["dropped"]),
    ]


def format_table(rows: list[dict]) -> str:
    widths = [max(len(header), *(len(_cells(row)[index]) for row in rows)) for index, header in enumerate(HEADERS)]
    lines = [
        " ".join(header.ljust(width) for header, width in zip(HEADERS, widths)),
        "-" * (sum(widths) + len(widths) - 1),
    ]
    lines += [" ".join(cell.ljust(width) for cell, width in zip(_cells(row), widths)) for row in rows]
    return "\n".join(lines)


def markdown(data: dict) -> str:
    totals = data["totals"]
    lines = [
        "# Summary composition report",
        "",
        "Generated by `python -m eval.summary_report --write`. The banks are synthetic",
        "and built in a temporary folder, so this measures the wiring and the rules,",
        "not the quality of a real resume.",
        "",
        "| " + " | ".join(header.capitalize() for header in HEADERS) + " |",
        "| " + " | ".join("---" for _ in HEADERS) + " |",
    ]
    lines += ["| " + " | ".join(_cells(row)) + " |" for row in data["rows"]]
    lines += [
        "",
        f"- {totals['scenarios']} scenarios: **{totals['composed']} composed**, "
        f"{totals['saved_summary']} kept the saved summary, {totals['nothing']} had nothing to say.",
        f"- `verify()` passed in **{totals['verified']}/{totals['scenarios']}**.",
        f"- A certificate sentence in **{totals['with_certificates']}** scenarios; "
        f"{totals['trimmed']} answers dropped an item to fit the limits.",
        f"- Longest answer: **{totals['longest_chars']} characters** (limit 420 unless a scenario lowers it).",
        "",
    ]
    if data["mismatches"]:
        lines.append("## Expectations that did not hold")
        lines.append("")
        lines += [f"- {message}" for message in data["mismatches"]]
        lines.append("")
    else:
        lines += ["Every scenario matched its expectation.", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the composed summary matrix.")
    parser.add_argument("--write", action="store_true", help=f"write {REPORT_PATH.relative_to(ROOT)}")
    args = parser.parse_args(argv)

    data = run()
    print(format_table(data["rows"]))
    totals = data["totals"]
    print()
    print(
        f"scenarios {totals['scenarios']}: composed {totals['composed']}, "
        f"saved summary {totals['saved_summary']}, nothing {totals['nothing']}"
    )
    print(
        f"verified {totals['verified']}/{totals['scenarios']}; "
        f"certificate sentence {totals['with_certificates']}; "
        f"trimmed {totals['trimmed']}; "
        f"longest {totals['longest_chars']} characters"
    )

    if data["mismatches"]:
        print()
        print("expectations that did not hold:")
        for message in data["mismatches"]:
            print(f"  {message}")
        return 1

    if args.write:
        REPORT_PATH.write_text(markdown(data) + "\n", encoding="utf-8")
        print(f"\nwrote {REPORT_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
