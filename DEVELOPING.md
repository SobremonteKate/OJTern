# Developing

The tool is one engine (`tailor/`), a renderer (`build-resume.js`) and two thin front ends: the
page in `ui/` and the local API in `api/main.py`. This file is for changing any of them —
[README.md](README.md) is the guide for using the app.

## Set it up by hand

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt      # macOS / Linux: .venv/bin/pip
npm install                                        # builds the Word file
.venv/Scripts/python -m tailor models --download   # one time, needs internet
.venv/Scripts/python -m tailor app
```

`python -m tailor doctor` checks all of that in one pass and prints what is missing.

## Two servers, with hot reload

For changing the page, run it with hot reload instead. Open two terminals in this folder.

Terminal 1 — the engine:

```bash
.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — the page:

```bash
cd ui && npm install && npm run dev
```

Then open <http://127.0.0.1:3000>; `ui/.env.development` points it at port 8000. Both bind to
loopback only and talk to nothing but each other. On macOS or Linux use `.venv/bin/python` and
`.venv/bin/pip` instead of the `Scripts` paths.

`ui/.env.development` hardcodes port 8000, so if the engine comes up on a fallback port (8000 busy)
or you pass `--port N`, edit that file to match or the page cannot find the API.

After changing the page, run `cd ui && npm run build`. That refreshes the committed `ui/out` folder
that the normal app serves, and it is what makes Node unnecessary for users. `python -m tailor app`
serves `ui/out` from disk, so a rebuild shows up on the next page load; restart it if the folder was
missing when it started (the mount is set up at import).

## Command line (same engine, no browser)

```bash
node build-resume.js --tags react,cloud,typescript
```

Output: out/resume.docx, out/resume.pdf, out/resume.selection.json.

If LibreOffice is not on your PATH, set `SOFFICE_BIN`, e.g.
- Windows: `C:\Program Files\LibreOffice\program\soffice.exe`
- macOS: `/Applications/LibreOffice.app/Contents/MacOS/soffice`

Other flags: `--only booking-flow,cloud-sync` (force projects), `--exclude id`, `--max-projects N`,
`--max-bullets N`, `--summary id`, `--out path`. See the top of build-resume.js.

### `python -m tailor`

| Command | What it does |
| --- | --- |
| `analyze <posting>` | skills with importance and evidence, role type, ranking with explanations, composed summary, gap analysis → one `analysis.json` |
| `apply <posting> --company C --role R` | the same pipeline, then the docx (+ PDF), the audit and the keyword check, logged in SQLite |
| `status`, `list`, `due`, `export` | the application tracker: change status, list, follow-ups that have arrived, CSV export |
| `override`, `tune`, `outcome`, `outcomes` | record manual selection edits, learn weights from them once there are 30 pairs, record what happened after applying |
| `attest` | record skills you have in your bank (details below) |
| `audit <docx>` | every number and skill mention in the file traced back to a bank note |
| `keywords <docx> --analysis <json>` | must-have coverage of the built file |
| `skills <posting>` | before/after of the skills groups for one posting |
| `deadnotes` | bank notes no application has ever selected |
| `models [--download]` | check or fetch the embedding model |
| `doctor` | the setup check the README uses |
| `app [--port N]` | serve the API and the built page from one process and open a browser |

## Skills, audit and coverage

Each posting's **Missing** skills have an *I have this* button that writes the skill into
`vault/bank/skills/attested.md` with today's date and the source `attested by you` — after that the
Skills section, the summary and gap coverage can all cite it. CLI equivalent:
`python -m tailor attest docker bash` or `python -m tailor attest --from-analysis out/analysis.json`.
Nothing is ever added without that explicit step: the tool will not invent a claim, and you remain
the source of every skill it lists.

Every build is audited before you see it: `tailor apply` reads the finished docx and reports any
number or skill in it that no bank note or facts note can back. `python -m tailor audit
out/resume.docx` runs the same check on any file, and the UI shows the verdict next to the build
button. Contact lines (phone, email, links) are skipped because they come from `profile.json`, which
Python never reads.

Each build also measures the posting's must-have skills in the PDF:
`tailor keywords out/resume.docx --analysis out/analysis.json` prints what appears as posted, what
appears under a different name the dictionary knows (posting says “REST APIs”, resume says “RESTful
APIs”), and what is missing. It only measures — it never adds a skill or a claim.

Skill groups are reordered per posting: `tailor skills out/posting.txt` shows the before/after, with
the posting's skills first and the unused tail trimmed (at most 7 items per group). Items are only
moved or dropped — the bank is never edited, and a must-have the bank does not have stays missing.

### Your own wording

`python -m tailor attest "Linux server administration"` prints the closest dictionary entries (a
real mention scores 1.00, otherwise fuzzy matching ranks them) and adds nothing; repeating it with
`--confirm-id linux-admin` records the skill *and* the phrase you used. The UI has the same step:
type the phrase, press Find, pick an entry. Entries added this way keep their date and original
wording in `attested.md`.

Reviewing what has been claimed:

```bash
python -m tailor attest --list                        # newest first, with your wording
python -m tailor attest --remove linux-admin          # stop citing it
python -m tailor attest --correct linux-admin --claim "Linux server administration"
python -m tailor attest --correct linux-admin --claim ""   # clear the wording
```

The UI shows the same list in **Skills you've claimed**: newest first, each row with editable
wording (Save) and Remove. Removing the last entry deletes `attested.md`, so an empty “Additional”
group can never appear in the resume.

## Local API

Endpoints: `POST /api/import` (a resume upload, base64 JSON), `GET /api/health`, `POST /api/analyze`,
`POST /api/apply`, `GET|POST|PATCH|DELETE /api/attest*`, `GET /api/applications`,
`GET /api/applications/{id}`, `PATCH /api/applications/{id}/status`,
`POST /api/applications/{id}/build` (rebuild with a new selection or edited bullets),
`POST /api/applications/{id}/override` (record a correction for `tailor tune`),
`GET /api/applications/{id}/docx|pdf` and `GET /api/bank/deadnotes`.
<http://127.0.0.1:8000/docs> has the generated schema.

Paths can be redirected for a scratch run or a test:

| Variable | Default |
| --- | --- |
| `TAILOR_OUT_DIR` | `out/applications` |
| `TAILOR_TRACKER_DB` | `data/tracker.db` |
| `TAILOR_FEEDBACK_DB` | `data/feedback.db` (used by `override`, `tune` and `outcome`) |
| `TAILOR_ATTEST_PATH` | `vault/bank/skills/attested.md` |
| `TAILOR_IMPORT_DIR` | `vault/bank-imported` |
| `TAILOR_PROFILE_PATH` | `profile.json` |
| `TAILOR_UI_DIR` | `ui/out` |
| `TAILOR_UI_ORIGINS` | `http://127.0.0.1:3000,http://localhost:3000` |

The page may only name a bank inside `vault/` or the import folder; anything else is rejected, as
are uploads over 8 MB.

## Tests

```bash
.venv/Scripts/python -m pytest -q        # unit and API tests
bash tests/regression.sh                 # fidelity, ranking and the one-page budget
cd ui && npx tsc --noEmit                # UI typecheck
```

The regression script needs `node_modules` and LibreOffice; when it cannot count pages at all it
exits 3 (reported as UNVERIFIED) rather than pretending the layout check passed.

## Eval notes

Labelled postings live in `tests/samples/` (postings, hand-written labels). The tool never invents a
label.

```bash
python -m eval.run_eval                 # precision/recall, role accuracy, confusion matrix
python -m eval.run_eval --method lexicon|embedding|blend
python -m eval.ranking_report           # writes eval/ranking_report.md: top projects per posting,
                                        # with scores, the four features and the sentence each answers
```

`lexicon` needs no model; `embedding` and `blend` need `python -m tailor models --download` once.
Results are recorded in `eval/RESULTS.md` after every change (roadmap rule 6 — numbers, not
impressions), and ranking_report.md is the artefact to argue with when a selection looks wrong.

## Where things live

- `template/resume_template.docx` — the resume layout with `{tags}`. Edit the look in Word; keep the
  tags intact. Lines like `{#projects}` and `{/projects}` are loop markers and disappear on render.
- `vault/bank/` — one note per project, job, certificate group, skill group and summary variant.
  Tags and weight drive selection. `vault/` is git-ignored, as are `profile.json`, `out/`, `.models`
  and `.cache`, so a clone of this repo contains the tool but none of the personal data.
- `vault/bank-imported/` — notes generated from a resume uploaded in the app (git-ignored, replaced
  on re-upload).
- `vault/project/` — spec, schema, decisions, backlog (context for you and your AI).
- `profile.json` — contact details. Git-ignored. Never send it to an LLM.

## Notes

- Page counts come from LibreOffice and can differ from Word by a line or two; leave a little slack
  at the bottom of the page.
- The tags and weights in the bank are first guesses. Tune them.
