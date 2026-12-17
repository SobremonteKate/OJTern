"""API tests: the real ASGI app, temporary databases and a temporary output dir.

Building a resume shells out to node (and LibreOffice for the PDF), so the tests
that apply are slower than the rest of the suite; everything else is fast.
"""

import base64
import json
import shutil
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import main as api_main
from tests.pdf_fixture import blank_pdf, text_pdf

ROOT = Path(__file__).resolve().parents[1]
POSTING = (ROOT / "tests" / "samples" / "postings" / "01-cloud-devops.txt").read_text(encoding="utf-8")
FIXTURE_BANK = ROOT / "tests" / "fixture-bank"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # A small fictional vault, so the tests do not need the user's real bank.
    shutil.copytree(FIXTURE_BANK, tmp_path / "vault" / "bank")
    monkeypatch.setattr(api_main, "ROOT", tmp_path)
    monkeypatch.setattr(api_main, "OUT_DIR", tmp_path / "apps")
    monkeypatch.setattr(api_main, "TRACKER_DB", tmp_path / "tracker.db")
    monkeypatch.setattr(api_main, "FEEDBACK_DB", tmp_path / "feedback.db")
    monkeypatch.setattr(api_main, "ATTEST_PATH", tmp_path / "attested.md")
    monkeypatch.setattr(api_main, "IMPORT_DIR", tmp_path / "imports")
    monkeypatch.setattr(api_main, "PROFILE_PATH", tmp_path / "profile.json")
    return TestClient(api_main.app)


def docx_text(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def apply_one(client: TestClient, projects=None, edits=None):
    # A fresh clone has no profile.json; the app creates it on upload.
    if not api_main.PROFILE_PATH.is_file():
        shutil.copy(ROOT / "profile.example.json", api_main.PROFILE_PATH)
    response = client.post(
        "/api/apply",
        json={
            "text": POSTING,
            "company": "Northstar Cloud",
            "role": "Cloud Infrastructure Intern",
            "projects": projects,
            "bullet_edits": edits,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def top_projects(analysis: dict, count: int = 2) -> list[str]:
    return [entry["id"] for entry in analysis["ranking"] if entry["type"] == "project"][:count]


def test_health(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True and body["offline"] is True
    # The test fixture vault has notes; a fresh clone with no vault reports 0 and
    # the page asks the user to upload a resume.
    assert body["bank_notes"] > 0


RESUME_TEXT = """Jane Dela Cruz
jane@example.com | github.com/janedc

SUMMARY
Information Systems student building web apps.

PROJECTS
Booking App | React, Node.js
- Built a booking flow with role-based access control.
- Deployed on Cloudflare Workers.

SKILLS
Languages: JavaScript, TypeScript
Cloud: Cloudflare Workers
"""

PDF_LINES = [
    "Jane Dela Cruz",
    "jane@example.com | github.com/janedc",
    "",
    "SUMMARY",
    "Information Systems student building web apps.",
    "",
    "PROJECTS",
    "Booking App | React, Node.js",
    "- Built a booking flow with role-based access control.",
    "",
    "SKILLS",
    "Languages: JavaScript, TypeScript",
]


def test_import_then_analyze_with_the_imported_bank(client):
    imported = client.post(
        "/api/import",
        json={
            "filename": "jane.txt",
            "content_base64": base64.b64encode(RESUME_TEXT.encode("utf-8")).decode("ascii"),
        },
    )
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["counts"]["projects"] == 1
    assert body["profile_written"] is True
    assert body["contact"]["email"] == "jane@example.com"

    analyzed = client.post(
        "/api/analyze",
        json={"text": POSTING, "method": "lexicon", "bank": body["bank"]},
    )
    assert analyzed.status_code == 200, analyzed.text
    analysis = analyzed.json()
    assert analysis["bank"] == body["bank"]
    projects = [entry for entry in analysis["ranking"] if entry["type"] == "project"]
    assert [entry["id"] for entry in projects] == ["booking-app"]
    assert projects[0]["bullets"]


def test_import_reads_a_pdf(client):
    response = client.post(
        "/api/import",
        json={
            "filename": "resume.pdf",
            "content_base64": base64.b64encode(text_pdf(PDF_LINES)).decode("ascii"),
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["counts"]["projects"] == 1
    assert body["contact"]["email"] == "jane@example.com"


def test_import_explains_a_scanned_pdf(client):
    response = client.post(
        "/api/import",
        json={
            "filename": "scan.pdf",
            "content_base64": base64.b64encode(blank_pdf()).decode("ascii"),
        },
    )
    assert response.status_code == 400
    assert "scanned" in response.json()["detail"]


def test_analyze_refuses_a_bank_outside_the_vault(client):
    response = client.post(
        "/api/analyze",
        json={"text": POSTING, "method": "lexicon", "bank": "C:/Windows"},
    )
    assert response.status_code == 400


def test_analyze_returns_reviewable_selection(client):
    first = client.post("/api/analyze", json={"text": POSTING})
    second = client.post("/api/analyze", json={"text": POSTING})
    assert first.status_code == 200, first.text
    analysis = first.json()

    assert analysis["summary_checks"]["passed"] is True
    assert analysis["role_type"]["label"] == "cloud-devops"
    assert 0.0 <= analysis["coverage"] <= 1.0
    assert analysis["missing_skills"]
    assert all({"id", "name", "evidence"} <= set(skill) for skill in analysis["missing_skills"])

    projects = [entry for entry in analysis["ranking"] if entry["type"] == "project"]
    assert len(projects) >= 3
    assert [entry["score"] for entry in projects] == sorted(
        (entry["score"] for entry in projects), reverse=True
    )
    assert analysis["bullet_choices"][projects[0]["id"]]
    # The UI needs the bullet text itself to show and edit it.
    assert projects[0]["bullets"] and len(projects[0]["bullets"]) == len(
        [bullet for bullet in projects[0]["bullets"] if bullet.strip()]
    )

    # Same text in, same selection out (roadmap rule 5).
    assert second.json()["summary"] == analysis["summary"]
    assert top_projects(second.json()) == top_projects(analysis)


def test_attest_records_the_claim_in_a_bank_note(client, tmp_path):
    response = client.post("/api/attest", json={"skills": ["docker", "bash"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert [item["id"] for item in body["added"]] == ["docker", "bash"]

    note = (tmp_path / "attested.md").read_text(encoding="utf-8")
    assert "attested by you" in note
    assert "Docker, Bash" in note

    again = client.post("/api/attest", json={"skills": ["docker"]})
    assert again.json()["added"] == []

    junk = client.post("/api/attest", json={"skills": ["quantum basket weaving"]})
    assert junk.status_code == 400


def test_attest_while_using_an_imported_resume_writes_to_that_bank(client, tmp_path):
    imported = client.post(
        "/api/import",
        json={
            "filename": "jane.txt",
            "content_base64": base64.b64encode(RESUME_TEXT.encode("utf-8")).decode("ascii"),
        },
    ).json()

    added = client.post("/api/attest", json={"skills": ["docker"], "bank": imported["bank"]})
    assert added.status_code == 200, added.text
    note = Path(added.json()["path"])
    assert note.is_file()
    assert "imports" in note.parts  # the bank the resume is using, not vault/bank
    assert not (tmp_path / "attested.md").exists()  # the vault's own note is untouched

    listed = client.get("/api/attest", params={"bank": imported["bank"]})
    assert [entry["id"] for entry in listed.json()["entries"]] == ["docker"]
    assert client.get("/api/attest").json()["entries"] == []


def test_suggest_in_own_words_then_confirm(client, tmp_path):
    suggest = client.post("/api/attest/suggest", json={"text": "Linux server administration"})
    assert suggest.status_code == 200, suggest.text
    suggestions = suggest.json()["suggestions"]
    assert suggestions and suggestions[0]["id"] == "linux-admin"
    assert not (tmp_path / "attested.md").exists()  # suggesting writes nothing

    confirm = client.post(
        "/api/attest",
        json={"skills": ["linux-admin"], "claims": {"linux-admin": "Linux server administration"}},
    )
    assert confirm.status_code == 200, confirm.text
    assert confirm.json()["added"][0]["id"] == "linux-admin"
    note = (tmp_path / "attested.md").read_text(encoding="utf-8")
    assert "Linux server administration" in note
    assert "linux-admin" in note


def test_review_update_and_remove_attested(client):
    client.post(
        "/api/attest",
        json={"skills": ["docker", "bash"], "claims": {"docker": "containers"}},
    )
    listing = client.get("/api/attest")
    assert listing.status_code == 200
    assert [entry["id"] for entry in listing.json()["entries"]] == ["bash", "docker"]

    patched = client.patch("/api/attest/docker", json={"claim": "container tooling"})
    assert patched.status_code == 200, patched.text
    assert patched.json()["entry"]["claim"] == "container tooling"

    assert client.patch("/api/attest/nope", json={"claim": "x"}).status_code == 400
    assert client.patch("/api/attest/docker", json={}).status_code == 400
    assert client.delete("/api/attest/nope").status_code == 404

    removed = client.delete("/api/attest/docker")
    assert removed.status_code == 200
    assert [entry["id"] for entry in client.get("/api/attest").json()["entries"]] == ["bash"]


def test_apply_builds_docx_with_edited_bullet_and_logs(client):
    analysis = client.post("/api/analyze", json={"text": POSTING}).json()
    projects = top_projects(analysis)
    first = projects[0]
    bullet_index = analysis["bullet_choices"][first][0]
    edited = "Shipped an internal dashboard used by two clients."

    body = apply_one(client, projects=projects, edits={first: {str(bullet_index): edited}})
    application = body["application"]

    assert application["id"] == 1
    assert application["status"] == "saved"
    assert application["match_score"] == round(analysis["coverage"] * 100)
    assert application["has_docx"] is True

    docx_path = Path(body["docx"])
    assert docx_path.is_file()
    assert edited in docx_text(docx_path)

    # The renderer proposes a recruiter-friendly name; no duplicated slug words.
    assert "NorthstarCloud" in docx_path.stem
    assert "CloudInfrastructureIntern" in docx_path.stem
    assert "-cloud-" not in docx_path.stem

    # Claim ledger + rephrase hints travel with the stored analysis.
    analysis = body["analysis"]
    assert analysis["provenance"]["summary"]
    assert analysis["provenance"]["bank"]
    assert isinstance(analysis["rephrase_candidates"], list)
    assert body["warnings"]
    assert body["audit"]["ok"] is True, body["audit"]["violations"]
    assert body["audit"]["checked"]["numbers"] > 0

    keywords = body["keywords"]
    assert keywords["must_total"] > 0
    assert 0.0 <= keywords["coverage"] <= 1.0
    assert len(keywords["skills"]) == keywords["must_total"]
    assert all(row["status"] in {"named", "renamed", "missing"} for row in keywords["skills"])

    selection = json.loads(
        (docx_path.parent / f"{docx_path.stem}.selection.json").read_text(encoding="utf-8")
    )
    assert [project["id"] for project in selection["projects"]] == projects

    tracker_rows = client.get("/api/applications").json()
    assert [row["id"] for row in tracker_rows] == [1]
    assert tracker_rows[0]["company"] == "Northstar Cloud"


def test_tracker_status_download_and_override(client):
    body = apply_one(client, projects=top_projects(client.post("/api/analyze", json={"text": POSTING}).json()))
    application_id = body["application"]["id"]

    applied = client.patch(
        f"/api/applications/{application_id}/status", json={"status": "applied"}
    )
    assert applied.status_code == 200
    assert applied.json()["status"] == "applied"
    assert applied.json()["applied_at"] and applied.json()["follow_up_at"]

    rejected_status = client.patch(
        f"/api/applications/{application_id}/status", json={"status": "ghosted"}
    )
    assert rejected_status.status_code == 400

    filtered = client.get("/api/applications", params={"status": "applied"}).json()
    assert [row["id"] for row in filtered] == [application_id]

    download = client.get(f"/api/applications/{application_id}/docx")
    assert download.status_code == 200
    assert download.content[:2] == b"PK"  # docx is a zip

    stored = client.get(f"/api/applications/{application_id}").json()
    assert stored["analysis"]["summary"] == body["analysis"]["summary"]

    second_project = top_projects(stored["analysis"])[1]
    override = client.post(
        f"/api/applications/{application_id}/override",
        json={"action": "drop", "ids": [second_project]},
    )
    assert override.status_code == 200, override.text
    assert override.json()["logged"] >= 1
    assert override.json()["total"] >= 1

    missing = client.get("/api/applications/999").json()
    assert "no application" in missing["detail"]


def test_rebuild_applies_new_selection(client):
    analysis = client.post("/api/analyze", json={"text": POSTING}).json()
    body = apply_one(client, projects=top_projects(analysis, 2))
    application_id = body["application"]["id"]

    third = [entry["id"] for entry in analysis["ranking"] if entry["type"] == "project"][2]
    rebuild = client.post(
        f"/api/applications/{application_id}/build",
        json={"projects": [third], "bullet_edits": {third: {"0": "Built the project's public site."}}},
    )
    assert rebuild.status_code == 200, rebuild.text
    assert rebuild.json()["application"]["id"] == application_id
    assert isinstance(rebuild.json()["warnings"], list)

    stored = client.get(f"/api/applications/{application_id}").json()
    assert [project["id"] for project in stored["selection"]["projects"]] == [third]

    unknown = client.post(
        f"/api/applications/{application_id}/build", json={"projects": ["not-a-project"]}
    )
    assert unknown.status_code == 400
