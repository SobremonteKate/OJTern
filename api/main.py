"""Local FastAPI backend for the tailor (roadmap Phase 7).

Binds to 127.0.0.1 only. No auth, no telemetry, no outbound network calls: it
is a thin layer over tailor/pipeline.py (the same code the CLI runs) plus the
SQLite application tracker.

Run (one process, serves the page too):
  python -m tailor app

Paths can be redirected for tests or a scratch run with TAILOR_OUT_DIR,
TAILOR_TRACKER_DB and TAILOR_FEEDBACK_DB.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tailor import feedback, tracker
from tailor.attest import DEFAULT_ATTESTED_PATH
from tailor.attest import attest as attest_skills
from tailor.attest import remove_skill, sorted_entries, suggest_skills, update_entry
from tailor.bank import load_bank
from tailor.deadnotes import dead_notes
from tailor.import_resume import import_resume, profile_from
from tailor.pipeline import (
    ROOT,
    BuildError,
    ModelMissing,
    Options,
    build_analysis,
    build_documents,
    plan_cert_groups,
    relative_to_root,
    slugify,
)
from tailor.taxonomy import DEFAULT_SKILLS_PATH, Taxonomy

OUT_DIR = Path(os.environ.get("TAILOR_OUT_DIR", str(ROOT / "out" / "applications")))
TRACKER_DB = Path(os.environ.get("TAILOR_TRACKER_DB", str(tracker.DEFAULT_DB)))
FEEDBACK_DB = Path(os.environ.get("TAILOR_FEEDBACK_DB", str(feedback.DEFAULT_FEEDBACK_DB)))
ATTEST_PATH = Path(os.environ.get("TAILOR_ATTEST_PATH", str(DEFAULT_ATTESTED_PATH)))
IMPORT_DIR = Path(os.environ.get("TAILOR_IMPORT_DIR", str(ROOT / "vault" / "bank-imported")))
PROFILE_PATH = Path(os.environ.get("TAILOR_PROFILE_PATH", str(ROOT / "profile.json")))
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
UI_DIR = Path(os.environ.get("TAILOR_UI_DIR", str(ROOT / "ui" / "out")))
UI_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        "TAILOR_UI_ORIGINS", "http://127.0.0.1:3000,http://localhost:3000"
    ).split(",")
    if origin.strip()
]

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

app = FastAPI(title="Resume tailor (local)", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=UI_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)


# ---------- request bodies ----------

class AnalyzeRequest(BaseModel):
    text: str = Field(min_length=60, description="full posting text")
    method: str = Field(default="blend", pattern="^(lexicon|embedding|blend)$")
    bank: str | None = Field(
        default=None, description="bank folder; omit for vault/bank"
    )


class ApplyRequest(AnalyzeRequest):
    company: str = Field(min_length=1)
    role: str = Field(min_length=1)
    url: str | None = None
    notes: str | None = None
    projects: list[str] | None = Field(default=None, description="explicit project ids, best first")
    bullet_edits: dict[str, dict[str, str]] | None = Field(
        default=None, description="project id -> bullet index -> edited text"
    )
    leave_slack: bool = Field(
        default=False, description="trim one more item so Word keeps the page limit"
    )


class AttestUpdateRequest(BaseModel):
    skill: str | None = Field(default=None, description="correct the mapped dictionary id")
    claim: str | None = Field(default=None, description="replace the stored wording")
    bank: str | None = Field(default=None, description="the bank the page is using")


class SuggestRequest(BaseModel):
    text: str = Field(min_length=2, max_length=160)


class ImportRequest(BaseModel):
    filename: str = Field(min_length=3, max_length=200)
    content_base64: str = Field(min_length=4)


class AttestRequest(BaseModel):
    skills: list[str] = Field(min_length=1, max_length=40)
    claims: dict[str, str] | None = Field(
        default=None, description="skill id -> the phrase the user actually typed"
    )
    bank: str | None = Field(
        default=None, description="the bank the page is using; omit for vault/bank"
    )


class BuildRequest(BaseModel):
    projects: list[str] | None = None
    bullet_edits: dict[str, dict[str, str]] | None = None
    leave_slack: bool = False


class StatusRequest(BaseModel):
    status: str


class OverrideRequest(BaseModel):
    action: str = Field(pattern="^(drop|add|order)$")
    ids: list[str] = Field(min_length=1)


# ---------- helpers ----------

def _load_json(raw: str | None) -> dict:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}


def _connect():
    return tracker.connect(TRACKER_DB)


def _bank_path(raw: str | None) -> Path:
    """A bank folder the app is allowed to read: the vault or an imported bank."""
    bank = Path(raw) if raw else ROOT / "vault" / "bank"
    if not bank.is_absolute():
        bank = ROOT / bank
    bank = bank.resolve()
    allowed = [(ROOT / "vault").resolve(), Path(IMPORT_DIR).resolve()]
    if not any(root == bank or root in bank.parents for root in allowed):
        raise HTTPException(status_code=400, detail="bank must be inside the vault folder")
    if not bank.is_dir():
        raise HTTPException(
            status_code=400,
            detail="that bank folder no longer exists — upload the resume again",
        )
    return bank


def _attest_path(bank: str | None) -> Path:
    """Where a claim is written: the bank in use, or the vault's own note.

    An imported resume is its own bank, so a claim made while using it has to land
    there. Writing it to vault/bank/skills/attested.md instead left the resume
    unchanged, which read as "the skill was not added".
    """
    if not bank:
        return ATTEST_PATH
    return _bank_path(bank) / "skills" / "attested.md"


def _analyze(text: str, method: str, bank: str | None = None) -> dict:
    path = _bank_path(bank)
    try:
        return _with_bullets(build_analysis(text, Options(method=method, bank=path)), path)
    except ModelMissing as error:
        raise HTTPException(status_code=503, detail=str(error)) from error


@lru_cache(maxsize=8)
def _bank_bullets(bank: str) -> dict[str, list[str]]:
    """Bullet text per note, so the UI can show and edit what the renderer will use."""
    return {note.id: list(note.bullets) for note in load_bank(Path(bank))}


def _with_bullets(analysis: dict, bank: Path) -> dict:
    bullets = _bank_bullets(str(bank))
    for entry in analysis.get("ranking") or []:
        if entry.get("type") == "project":
            entry["bullets"] = bullets.get(entry["id"], [])
    # Analyses saved before the certificate list existed get the same list on
    # load, so editing an older application still shows what will print.
    if "certs_plan" not in analysis:
        analysis["certs_plan"] = plan_cert_groups(analysis, load_bank(bank))
    return analysis


def _resume_file(row: Mapping, extension: str) -> Path | None:
    if not row["resume_docx_path"]:
        return None
    path = Path(str(row["resume_docx_path"]))
    if not path.is_absolute():
        path = ROOT / path
    path = path.with_suffix(extension)
    return path if path.is_file() else None


def _application_payload(row: Mapping) -> dict[str, Any]:
    analysis = _load_json(row["extracted_json"])
    return {
        "id": row["id"],
        "company": row["company"],
        "role": row["role"],
        "url": row["url"],
        "status": row["status"],
        "applied_at": row["applied_at"],
        "follow_up_at": row["follow_up_at"],
        "match_score": row["match_score"],
        "coverage": analysis.get("coverage"),
        "missing_skills": [skill["name"] for skill in analysis.get("missing_skills") or []],
        "notes": row["notes"],
        "docx_url": f"/api/applications/{row['id']}/docx",
        "pdf_url": f"/api/applications/{row['id']}/pdf",
        "has_docx": _resume_file(row, ".docx") is not None,
        "has_pdf": _resume_file(row, ".pdf") is not None,
    }


def _require_row(connection, application_id: int):
    row = tracker.get_application(connection, application_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no application #{application_id}")
    return row


# ---------- routes ----------

@app.get("/api/health")
def health() -> dict:
    bank_dir = ROOT / "vault" / "bank"
    return {
        "ok": True,
        "offline": True,
        "bank_notes": len(list(bank_dir.glob("*/*.md"))) if bank_dir.exists() else 0,
        "model": "BAAI/bge-small-en-v1.5",
        "tracker": str(TRACKER_DB),
    }


@app.post("/api/analyze")
def analyze_endpoint(request: AnalyzeRequest) -> dict:
    return _analyze(request.text, request.method, request.bank)


@app.post("/api/import")
def import_endpoint(request: ImportRequest) -> dict:
    """Turn an uploaded resume into notes, so the tool works without a hand-built vault."""
    try:
        data = base64.b64decode(request.content_base64, validate=True)
    except (binascii.Error, ValueError) as error:
        raise HTTPException(status_code=400, detail="the upload could not be read") from error
    if not data:
        raise HTTPException(status_code=400, detail="the uploaded file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="upload a resume under 8 MB")
    try:
        parsed, bank_dir, counts, profile_written = import_resume(
            request.filename,
            data,
            bank_root=IMPORT_DIR,
            profile_path=PROFILE_PATH,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    _bank_bullets.cache_clear()
    return {
        "name": parsed.name,
        "bank": relative_to_root(bank_dir),
        "counts": counts,
        "contact": profile_from(parsed),
        "profile_written": profile_written,
        "warnings": parsed.warnings,
    }


@app.get("/api/bank/deadnotes")
def deadnotes_endpoint(limit: int = 25) -> dict:
    """Bank notes no application has ever selected, for pruning by hand."""
    return dead_notes(ROOT / "vault" / "bank", _connect(), limit=limit)


@app.get("/api/attest")
def attested_endpoint(bank: str | None = None) -> dict:
    """Every attested skill in the bank in use, newest claim first."""
    return {"entries": sorted_entries(_attest_path(bank))}


@app.patch("/api/attest/{skill_id}")
def update_attested_endpoint(skill_id: str, request: AttestUpdateRequest) -> dict:
    if request.skill is None and request.claim is None:
        raise HTTPException(status_code=400, detail="give skill and/or claim to change")
    try:
        result = update_entry(
            skill_id,
            Taxonomy.load(DEFAULT_SKILLS_PATH),
            path=_attest_path(request.bank),
            new_skill_id=request.skill,
            claim=request.claim,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    _bank_bullets.cache_clear()
    return result


@app.delete("/api/attest/{skill_id}")
def remove_attested_endpoint(skill_id: str, bank: str | None = None) -> dict:
    try:
        result = remove_skill(skill_id, path=_attest_path(bank))
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    _bank_bullets.cache_clear()
    return result


@app.post("/api/attest/suggest")
def suggest_endpoint(request: SuggestRequest) -> dict:
    """Closest dictionary entries for a phrase the user typed; writes nothing."""
    return {"suggestions": suggest_skills(request.text, Taxonomy.load(DEFAULT_SKILLS_PATH))}


@app.post("/api/attest")
def attest_endpoint(request: AttestRequest) -> dict:
    """Record skills the user confirms having, so every later output can cite them."""
    try:
        result = attest_skills(
            request.skills,
            Taxonomy.load(DEFAULT_SKILLS_PATH),
            path=_attest_path(request.bank),
            claims=request.claims,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    _bank_bullets.cache_clear()
    return result


@app.post("/api/apply")
def apply_endpoint(request: ApplyRequest) -> dict:
    bank = _bank_path(request.bank)
    analysis = _analyze(request.text, request.method, request.bank)
    stem = slugify(f"{request.company}-{request.role}")
    try:
        built = build_documents(
            analysis,
            out_dir=OUT_DIR,
            stem=stem,
            project_ids=request.projects,
            bullet_edits=request.bullet_edits,
            company=request.company,
            role=request.role,
            leave_slack=request.leave_slack,
            bank_dir=bank,
            profile_path=PROFILE_PATH,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except BuildError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    coverage = float(built["analysis"].get("coverage") or 0.0)
    connection = _connect()
    application_id = tracker.add_application(
        connection,
        company=request.company,
        role=request.role,
        url=request.url,
        posting_text=request.text,
        extracted_json=json.dumps(built["analysis"], ensure_ascii=False),
        match_score=int(round(coverage * 100)),
        resume_docx_path=relative_to_root(built["docx"]),
        selection_json=json.dumps(built["selection"], indent=2, ensure_ascii=False),
        notes=request.notes,
    )
    row = _require_row(connection, application_id)
    return {
        "application": _application_payload(row),
        "analysis": built["analysis"],
        "pages": built["selection"].get("pages"),
        "warnings": built["warnings"],
        "audit": built["audit"],
        "keywords": built["keywords"],
        "docx": str(built["docx"]),
        "pdf": str(built["pdf"]),
    }


@app.get("/api/applications")
def applications_endpoint(status: str | None = None) -> list[dict]:
    connection = _connect()
    try:
        rows = tracker.list_applications(connection, status)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return [_application_payload(row) for row in rows]


@app.get("/api/applications/{application_id}")
def application_endpoint(application_id: int) -> dict:
    row = _require_row(_connect(), application_id)
    analysis = _load_json(row["extracted_json"])
    try:
        bank = _bank_path(analysis.get("bank"))
    except HTTPException:
        bank = _bank_path(None)  # the imported bank was deleted; fall back
    return {
        "application": _application_payload(row),
        "analysis": _with_bullets(analysis, bank),
        "selection": _load_json(row["selection_json"]),
    }


@app.patch("/api/applications/{application_id}/status")
def status_endpoint(application_id: int, request: StatusRequest) -> dict:
    connection = _connect()
    try:
        row = tracker.set_status(connection, application_id, request.status)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if row is None:
        raise HTTPException(status_code=404, detail=f"no application #{application_id}")
    return _application_payload(row)


@app.post("/api/applications/{application_id}/build")
def rebuild_endpoint(application_id: int, request: BuildRequest) -> dict:
    connection = _connect()
    row = _require_row(connection, application_id)
    analysis = _load_json(row["extracted_json"])
    if not analysis:
        raise HTTPException(status_code=400, detail="this application has no stored analysis")
    try:
        bank = _bank_path(analysis.get("bank"))
    except HTTPException:
        bank = _bank_path(None)

    try:
        built = build_documents(
            analysis,
            out_dir=OUT_DIR,
            stem=slugify(f"{row['company']}-{row['role']}"),
            project_ids=request.projects,
            bullet_edits=request.bullet_edits,
            company=row["company"],
            role=row["role"],
            leave_slack=request.leave_slack,
            allow_overwrite=True,
            bank_dir=bank,
            profile_path=PROFILE_PATH,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except BuildError as error:
        raise HTTPException(status_code=500, detail=str(error)) from error

    connection.execute(
        """
        UPDATE applications
        SET extracted_json = ?, selection_json = ?, resume_docx_path = ?, match_score = ?
        WHERE id = ?
        """,
        (
            json.dumps(built["analysis"], ensure_ascii=False),
            json.dumps(built["selection"], indent=2, ensure_ascii=False),
            relative_to_root(built["docx"]),
            int(round(float(built["analysis"].get("coverage") or 0.0) * 100)),
            application_id,
        ),
    )
    connection.commit()
    return {
        "application": _application_payload(_require_row(connection, application_id)),
        "pages": built["selection"].get("pages"),
        "warnings": built["warnings"],
        "audit": built["audit"],
        "keywords": built["keywords"],
        "docx": str(built["docx"]),
        "pdf": str(built["pdf"]),
    }


@app.post("/api/applications/{application_id}/override")
def override_endpoint(application_id: int, request: OverrideRequest) -> dict:
    connection = _connect()
    row = _require_row(connection, application_id)
    analysis = _load_json(row["extracted_json"])
    ranking = analysis.get("ranking") or []

    try:
        if request.action == "order":
            preferences = feedback.pairs_from_selection(ranking, order=request.ids)
        elif request.action == "drop":
            preferences = feedback.pairs_from_selection(ranking, drop=request.ids[0])
        else:
            preferences = feedback.pairs_from_selection(ranking, add=request.ids[0])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    feedback_connection = feedback.connect(FEEDBACK_DB)
    feedback.log_preferences(
        feedback_connection,
        preferences,
        posting_hash=analysis.get("posting_hash"),
        action=request.action,
    )
    total = len(feedback.load_preferences(feedback_connection))
    return {"logged": len(preferences), "total": total, "needed": feedback.MIN_OVERRIDE_PAIRS}


@app.get("/api/applications/{application_id}/docx")
def docx_endpoint(application_id: int):
    row = _require_row(_connect(), application_id)
    path = _resume_file(row, ".docx")
    if path is None:
        raise HTTPException(status_code=404, detail="no docx on disk for this application")
    return FileResponse(
        path,
        media_type=DOCX_MEDIA_TYPE,
        filename=f"{slugify(row['company'])}-{slugify(row['role'])}.docx",
    )


@app.get("/api/applications/{application_id}/pdf")
def pdf_endpoint(application_id: int):
    row = _require_row(_connect(), application_id)
    path = _resume_file(row, ".pdf")
    if path is None:
        raise HTTPException(status_code=404, detail="no PDF on disk for this application")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=f"{slugify(row['company'])}-{slugify(row['role'])}.pdf",
    )


# The built page (ui/out) is served by this same process, so `python -m tailor
# app` runs the whole tool. Mounted last: every /api route above matches first.
if (UI_DIR / "index.html").is_file():
    app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
