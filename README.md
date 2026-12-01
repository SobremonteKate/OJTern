# Resume tailor

Paste a job posting, get a one-page resume aimed at it — built only from notes you wrote yourself.

It runs entirely on your computer: no account, no cloud service, no AI API. Every number and skill
in the finished Word file is checked against your notes, and anything the posting asks for that your
notes cannot back up is listed as **missing** instead of being invented.

## First-time setup

Run everything from this folder (`resume-tailor-starter`).

1. Install **Node 18+**, **Python 3.11+** and **LibreOffice** (LibreOffice is only used to count pages).
2. Install the pieces:

   ```bash
   npm install
   python -m venv .venv
   .venv/Scripts/pip install -r requirements.txt      # Windows
   # .venv/bin/pip install -r requirements.txt        # macOS / Linux
   ```

3. Contact details: the app fills `profile.json` from your uploaded resume the first time, when that file does not exist yet. To set them by hand instead, copy `profile.example.json` to `profile.json`. It is git-ignored and Python never reads it.
4. Download the local language model once — this is the only step that needs internet:

   ```bash
   .venv/Scripts/python -m tailor models --download
   ```

## Start the web app

Open two terminals in this folder.

Terminal 1 — the engine:

```bash
.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 — the page:

```bash
cd ui && npm install && npm run dev
```

Then open <http://127.0.0.1:3000>.

The page walks through five steps: upload your resume, paste the posting, review what it asks for,
tick the projects, build. It also keeps a simple application tracker and a list of skills you have
added yourself. On macOS or Linux use `.venv/bin/python` instead of `.venv/Scripts/python`.

### Uploading the resume you already have

The first step reads a `.docx` (or `.txt` / `.md`) and writes one note per section into
`vault/bank-imported/<your-name>/`: the summary, jobs, projects, education, skill groups and
certifications. Text is copied exactly as written, never paraphrased. That folder is separate from
`vault/bank`, so hand-written notes are never touched, and uploading the same resume again replaces
only its imported folder. PDFs are not read directly — save the PDF as `.docx` in Word first, or
paste its text into a `.txt` file. Uploading is local: the file goes to the app on `127.0.0.1` and
nowhere else.

## Command line (same engine, no browser)

```bash
node build-resume.js --tags react,cloud,typescript
```

Output: out/resume.docx, out/resume.pdf, out/resume.selection.json.

If LibreOffice is not on your PATH, set SOFFICE_BIN, e.g.
- Windows: C:\Program Files\LibreOffice\program\soffice.exe
- macOS: /Applications/LibreOffice.app/Contents/MacOS/soffice

Other flags: --only marle-hotel,yomi (force projects), --exclude id, --max-projects N, --max-bullets N, --summary id, --out path. See the top of build-resume.js.

## Web UI and local API (optional)

The CLI does everything on its own; the UI is a thin local front end over the same pipeline.

1. Backend: `.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000`
2. Front end: `cd ui && npm install && npm run dev`, then open http://127.0.0.1:3000

Both bind to loopback only and talk to nothing but each other. The UI pastes a posting,
shows matched and missing skills with the sentence that justifies each one, lets you tick
and reorder projects, edit bullet text for that build, build the docx (plus PDF when
LibreOffice is installed) and move applications through the tracker.

Skills the posting wants that your bank cannot back show up under **Missing**. Each has an
*I have this* button that writes the skill into `vault/bank/skills/attested.md` with today's
date and the source `attested by Kate` — after that the Skills section, the summary and gap
coverage can all cite it. CLI equivalent:
`python -m tailor attest docker bash` or `python -m tailor attest --from-analysis out/analysis.json`.
Nothing is ever added without that explicit step: the tool will not invent a claim, and you
remain the source of every skill it lists.

Every build is audited before you see it: `tailor apply` reads the finished docx and reports any
number or skill in it that no bank note or facts note can back. `python -m tailor audit
out/resume.docx` runs the same check on any file, and the UI shows the verdict next to the
build button. Contact lines (phone, email, links) are skipped because they come from
`profile.json`, which Python never reads.

Each build also measures the posting's must-have skills in the PDF:
`tailor keywords out/resume.docx --analysis out/analysis.json` prints what appears
as posted, what appears under a different name the dictionary knows (posting says
"REST APIs", resume says "RESTful APIs"), and what is missing. It only measures --
it never adds a skill or a claim.

Skill groups are also reordered per posting: `tailor skills out/posting.txt` shows the
before/after, with the posting's skills first and the unused tail trimmed (at most 7
items per group). Items are only moved or dropped -- the bank is never edited, and a
must-have the bank does not have stays missing.

Your own wording works too. `python -m tailor attest "Linux server administration"` prints the
closest dictionary entries (a real mention scores 1.00, otherwise fuzzy matching ranks them)
and adds nothing; repeating it with `--confirm-id linux-admin` records the skill *and* the
phrase you used. The UI has the same step: type the phrase, press Find, pick an entry.
Entries added this way keep their date and original wording in `attested.md`.

Reviewing what you've claimed:

```
python -m tailor attest --list                        # newest first, with your wording
python -m tailor attest --remove linux-admin          # stop citing it
python -m tailor attest --correct linux-admin --claim "Linux server administration"
python -m tailor attest --correct linux-admin --claim ""   # clear the wording
```

The UI shows the same list in **Skills you've claimed**: newest first, each row with editable
wording (Save) and Remove. Removing the last entry deletes `attested.md`, so an empty
"Additional" group can never appear in the resume.

Endpoints: `POST /api/import` (a resume upload, base64 JSON), `POST /api/analyze`, `POST /api/apply`, `POST /api/attest`, `POST /api/attest/suggest`,
`GET /api/applications`,
`GET /api/applications/{id}`, `PATCH /api/applications/{id}/status`,
`POST /api/applications/{id}/build` (rebuild with a new selection or edited bullets) and
`POST /api/applications/{id}/override` (record a correction for `tailor tune`).
`http://127.0.0.1:8000/docs` has the generated schema.

## Where things live
- vault/bank-imported/ — notes generated from a resume you uploaded in the app (git-ignored, replaced on re-upload).
- template/resume_template.docx — your resume layout with {tags}. Edit the look in Word; keep the tags intact. Lines like {#projects} and {/projects} are loop markers and disappear on render.
- vault/bank/ — one note per project, job, certificate group, skill group, and summary variant. Tags and weight drive selection. Open vault/ in Obsidian. Your notes and attestations stay private: `vault/` is git-ignored, as are `profile.json`, `out/` and the model files, so a clone of this repo contains the tool but none of your personal data.
- vault/project/ — spec, schema, decisions, backlog (context for you and your AI).
- profile.json — contact details. Git-ignored. Never send it to an LLM.

## Notes
- Page counts come from LibreOffice and can differ from Word by a line or two; leave a little slack at the bottom.
- The tags and weights in the bank are first guesses. Tune them.
