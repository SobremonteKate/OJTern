"""Shared pipeline: the CLI and the local API run the exact same steps.

Content decisions all live in the other modules (extract, rank, compose, gaps);
this one only orders them and shells out to the renderer. Keeping it here means
`python -m tailor analyze` and `POST /api/analyze` cannot drift apart.
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from . import feedback
from .audit import AuditError, audit_document
from .bank import load_bank
from .clean import clean
from .compose import compose_summary
from .embed import Embedder
from .extract import analyze as analyze_posting
from .gaps import find_gaps
from .keywords import keyword_coverage
from .rank import bullet_choices, load_rank_config, posting_hash, rank_items
from .roletype import RoleTyper
from .skillplan import plan_skill_groups
from .taxonomy import DEFAULT_SKILLS_PATH, Taxonomy

ROOT = Path(__file__).resolve().parent.parent
BUILD_SCRIPT = ROOT / "build-resume.js"


class ModelMissing(RuntimeError):
    """The embedding model is absent; `models --download` has not been run."""


class BuildError(RuntimeError):
    """build-resume.js failed; the message carries its stderr."""


@dataclass
class Options:
    skills: Path = DEFAULT_SKILLS_PATH
    bank: Path = ROOT / "vault" / "bank"
    method: str = "blend"
    no_role: bool = False
    no_rank: bool = False
    local_weights: bool = False


def options_from_namespace(args) -> Options:
    """Adapt an argparse namespace (the CLI) to Options."""
    return Options(
        skills=Path(args.skills),
        bank=Path(args.bank),
        method=args.method,
        no_role=bool(getattr(args, "no_role", False)),
        no_rank=bool(getattr(args, "no_rank", False)),
        local_weights=bool(getattr(args, "local_weights", False)),
    )


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "application"


def bank_tags(bank_dir: Path) -> set[str]:
    """Tags already used by the bank notes, so the candidate report skips them."""
    tags: set[str] = set()
    for note in load_bank(bank_dir):
        tags.update(str(tag) for tag in (note.data.get("tags") or []))
    return tags


def build_analysis(posting_text: str, options: Options | None = None) -> dict:
    """Whole analysis for one posting: skills, role, ranking, summary, gaps."""
    options = options or Options()
    taxonomy = Taxonomy.load(options.skills)
    cleaned = clean(posting_text)
    notes = load_bank(options.bank) if not options.no_rank else []

    embedder = Embedder()
    needs_embedding = bool(notes) or (
        not options.no_role and options.method in {"embedding", "blend"}
    )
    if needs_embedding and not embedder.ensure_ready():
        raise ModelMissing(
            "the embedding model is not available offline. Run once: "
            "python -m tailor models --download (or pass --method lexicon / --no-role / --no-rank)"
        )

    role_typer = None if options.no_role else RoleTyper.load(embedder=embedder)
    analysis = analyze_posting(posting_text, taxonomy, role_typer=role_typer, method=options.method)
    # Record which bank produced this analysis: rebuilding an application later
    # needs the same notes, including a bank imported from an uploaded resume.
    analysis["bank"] = relative_to_root(Path(options.bank))

    if notes:
        config = load_rank_config()
        weights = config["weights"]
        if options.local_weights:
            local = feedback.load_local_weights()
            if local is None:
                raise ModelMissing(
                    "no data/config.local.yaml with usable weights; run `python -m tailor tune --write` first"
                )
            weights = local

        ranking = rank_items(
            notes, cleaned, analysis, taxonomy, embedder,
            weights=weights, top_bullets=config["top_bullets"],
        )
        analysis["ranking"] = ranking
        analysis["bullet_choices"] = bullet_choices(ranking)
        analysis["posting_hash"] = posting_hash(cleaned)
        analysis["model_versions"] = {
            "embedding": embedder.model_name,
            "dictionary_entries": len(taxonomy),
        }

        summary = compose_summary(analysis, notes, taxonomy)
        analysis["summary"] = summary.text
        analysis["summary_checks"] = {**summary.checks, "source": summary.source}
        analysis.update(find_gaps(analysis, notes, taxonomy))

        # Claim ledger: every summary sentence, skill line and bullet keeps the
        # bank note it came from, so the UI can show the source on hover.
        analysis["provenance"] = {
            "summary": list(summary.segments),
            "bank": {note.id: relative_to_root(note.path) for note in notes},
            "skills": [
                {
                    "id": note.id,
                    "label": note.title,
                    "items": str(note.data.get("items") or ""),
                }
                for note in notes
                if note.type == "skills"
            ],
        }
        analysis["rephrase_candidates"] = rephrase_candidates(analysis, notes)
        # Skills groups: posting-relevant items first, tail trimmed. The renderer
        # applies this plan; the bank itself is never edited.
        analysis["skills_plan"] = plan_skill_groups(analysis, notes, taxonomy)
        # Certificate groups: the same notes, in the same order, that the
        # renderer will print. The UI lists them before a build.
        analysis["certs_plan"] = plan_cert_groups(analysis, notes)

    return analysis


def plan_cert_groups(analysis: Mapping, notes: Sequence) -> list[dict]:
    """Certificate notes the renderer will print, in print order.

    Mirrors build-resume.js: a note prints when it is marked `always` or one of
    its tags is one of the posting's tags (and with no tags, every note prints).
    Notes that match the posting print first, sorted by their ranking score and
    then by how many tags they share; `always` notes come after them. Ties keep
    the bank's file order (`order` first, then file name).
    """
    wanted = {
        part.strip().lower()
        for tag in analysis.get("tags") or []
        for part in str(tag).split(",")
        if part.strip()
    }
    scores = {
        str(entry.get("id")): int(float(entry.get("score") or 0) * 1000 + 0.5)
        for entry in analysis.get("ranking") or []
    }

    def overlap(note) -> int:
        tags = {str(tag).lower() for tag in note.data.get("tags") or []}
        return len(tags & wanted)

    def order(note) -> float:
        value = note.data.get("order")
        return 999 if value is None else float(value)

    certs = [note for note in notes if note.path.parent.name == "certs"]
    certs.sort(key=order)
    kept = [
        note
        for note in certs
        if note.data.get("always") or not wanted or overlap(note) > 0
    ]
    kept.sort(
        key=lambda note: (
            1 if note.data.get("always") else 0,
            -scores.get(note.id, 0),
            -overlap(note),
        )
    )
    return [
        {
            "id": note.id,
            "label": str(note.data.get("label") or note.title),
            "items": str(note.data.get("items") or ""),
        }
        for note in kept
    ]


MAX_REPHRASE_CANDIDATES = 6


def rephrase_candidates(analysis: Mapping, notes: Sequence = ()) -> list[dict]:
    """Bullets worth rewriting for this posting -- no generated wording.

    A bullet is surfaced when it is one of the three shown for a selected project
    and either matches the posting much worse than its sibling bullets or never
    names a must-have skill the project itself is credited with. The wording
    stays the user's; the reason explains why it is worth a look.
    """
    must_names = {
        skill["id"]: skill["name"]
        for skill in analysis.get("skills") or []
        if skill.get("importance") == "must"
    }
    bullets = {note.id: list(note.bullets) for note in notes}
    choices = analysis.get("bullet_choices") or {}
    projects = [entry for entry in analysis.get("ranking") or [] if entry.get("type") == "project"][:4]

    candidates: list[dict] = []
    for entry in projects:
        texts = bullets.get(entry["id"]) or []
        similarity = entry.get("bullet_similarity") or []
        indices = [
            index
            for index in (choices.get(entry["id"]) or [])[:3]
            if 0 <= index < len(texts) and index < len(similarity)
        ]
        if len(indices) < 2:
            continue

        best = max(similarity[index] for index in indices)
        matched_must = [skill_id for skill_id in entry.get("matched_skills") or [] if skill_id in must_names]
        for index in indices:
            text = texts[index]
            missing = [
                must_names[skill_id]
                for skill_id in matched_must
                if must_names[skill_id].lower() not in text.lower()
            ]
            weak = best > 0 and similarity[index] <= 0.6 * best
            if not weak and not missing:
                continue

            reasons: list[str] = []
            if weak:
                reasons.append(
                    f"matches this posting at {similarity[index]:.2f} against {best:.2f} for its best bullet"
                )
            if missing:
                reasons.append("never names " + ", ".join(missing[:3]))
            candidates.append(
                {
                    "project_id": entry["id"],
                    "title": entry["title"],
                    "index": index,
                    "text": text,
                    "similarity": round(float(similarity[index]), 3),
                    "missing_terms": missing,
                    "reason": "; ".join(reasons),
                }
            )

    return candidates[:MAX_REPHRASE_CANDIDATES]


def layout_warnings(selection: Mapping, max_pages: int = 1) -> list[str]:
    """Warn about the page limit, because Word paginates differently from LibreOffice."""
    pages = selection.get("pages")
    limit = int(selection.get("maxPages") or max_pages)
    if pages is None:
        return ["LibreOffice was not available, so the page count is unverified"]
    if int(pages) > limit:
        return [f"the build is {pages} pages, over the {limit}-page limit"]
    if int(pages) == limit and not selection.get("slackTrimmed"):
        return [
            "the build fills the page limit; Word can paginate a line differently - "
            "rebuild with --leave-slack (or leave-slack in the UI) to trim one more item"
        ]
    return []


def merge_bullet_edits(analysis: Mapping, bullet_edits: Mapping[str, Mapping[str, str]] | None) -> dict:
    """Copy the analysis and put the edited bullet text in the variants slot.

    The renderer treats any entry in bullet_variants as chosen wording, so an
    explicit edit wins over the ranked default without touching the bank.
    """
    payload = copy.deepcopy(dict(analysis))
    if bullet_edits:
        variants = payload.setdefault("bullet_variants", {})
        for project_id, edits in bullet_edits.items():
            slot = variants.setdefault(str(project_id), {})
            for index, text in edits.items():
                cleaned = str(text).strip()
                if cleaned:
                    slot[str(index)] = cleaned
    return payload


def ranked_project_ids(analysis: Mapping) -> list[str]:
    return [entry["id"] for entry in analysis.get("ranking") or [] if entry.get("type") == "project"]


def build_documents(
    analysis: Mapping,
    *,
    out_dir: Path,
    stem: str,
    project_ids: Sequence[str] | None = None,
    bullet_edits: Mapping[str, Mapping[str, str]] | None = None,
    company: str | None = None,
    role: str | None = None,
    leave_slack: bool = False,
    allow_overwrite: bool = False,
    bank_dir: Path | None = None,
    profile_path: Path | None = None,
) -> dict:
    """Write analysis.json, render the docx (and PDF), and read back the selection."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = merge_bullet_edits(analysis, bullet_edits)

    if project_ids:
        known = set(ranked_project_ids(payload))
        unknown = [project_id for project_id in project_ids if project_id not in known]
        if unknown:
            raise ValueError(f"unknown project id(s): {', '.join(unknown)}")

    stem = unique_stem(out_dir, stem)
    analysis_path = out_dir / f"{stem}.analysis.json"
    analysis_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    docx_path = out_dir / f"{stem}.docx"
    # The renderer must read the same notes the analysis ranked, including a
    # bank imported from an uploaded resume.
    bank_path = Path(bank_dir) if bank_dir else ROOT / "vault" / "bank"
    command = [
        "node",
        str(BUILD_SCRIPT),
        "--analysis",
        str(analysis_path),
        "--out",
        str(docx_path),
        "--bank",
        str(bank_path),
    ]
    if project_ids:
        command += ["--only", ",".join(project_ids)]
    if company and role:
        command += ["--company", company, "--role", role]
    if leave_slack:
        command.append("--leave-slack")
    if profile_path:
        command += ["--profile", str(profile_path)]

    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise BuildError((result.stderr or result.stdout or "build-resume.js failed").strip())

    selection_path = docx_path.with_suffix(".selection.json")
    selection = json.loads(selection_path.read_text(encoding="utf-8")) if selection_path.is_file() else {}

    # The renderer is the only component allowed to read profile.json, so it also
    # proposes the recruiter-friendly file name (JaneDoe_Northstar_Role).
    file_base = str(selection.get("fileBase") or "").strip()
    if file_base and file_base != stem:
        target_stem = file_base if allow_overwrite else unique_stem(out_dir, file_base)
        friendly_docx = out_dir / f"{target_stem}.docx"
        old_pdf = docx_path.with_suffix(".pdf")
        if docx_path.is_file():
            docx_path.replace(friendly_docx)
        if old_pdf.is_file():
            old_pdf.replace(friendly_docx.with_suffix(".pdf"))
        if selection_path.is_file():
            selection_path.replace(friendly_docx.with_suffix(".selection.json"))
        docx_path = friendly_docx
        selection_path = docx_path.with_suffix(".selection.json")

    # Whole-document audit: the summary has verify(); this checks everything
    # else that actually reached the file, including hand-edited bullets.
    notes = load_bank(bank_path)
    segments = (payload.get("provenance") or {}).get("summary") or []
    taxonomy = Taxonomy.load(DEFAULT_SKILLS_PATH)
    try:
        audit = audit_document(
            docx_path,
            notes,
            taxonomy,
            verified_summary=str(payload.get("summary") or ""),
            verified_sentences=[str(segment.get("text") or "") for segment in segments],
            exempt_lines=selection.get("profileLines") or (),
        )
    except AuditError as error:
        audit = {
            "ok": False,
            "violations": [{"kind": "file", "value": str(error), "context": ""}],
            "checked": {"paragraphs": 0, "numbers": 0, "skills": 0},
        }

    # Pure measurement: which must-haves literally reached the PDF, including
    # the ones the dictionary recognises under a different name.
    try:
        keywords = keyword_coverage(docx_path, payload, taxonomy)
    except AuditError as error:
        keywords = {
            "coverage": 0.0,
            "covered": 0,
            "must_total": 0,
            "missing": [],
            "skills": [],
            "error": str(error),
        }

    return {
        "analysis": payload,
        "analysis_path": analysis_path,
        "docx": docx_path,
        "pdf": docx_path.with_suffix(".pdf"),
        "selection": selection,
        "warnings": layout_warnings(selection),
        "audit": audit,
        "keywords": keywords,
    }


def unique_stem(out_dir: Path, stem: str) -> str:
    """Never overwrite an earlier application's files."""
    candidate = stem
    suffix = 2
    while (Path(out_dir) / f"{candidate}.docx").exists():
        candidate = f"{stem}-{suffix}"
        suffix += 1
    return candidate


def relative_to_root(path: Path) -> str:
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)
