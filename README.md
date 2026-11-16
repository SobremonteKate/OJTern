# resume-tailor-starter

Pick items from your bank (Markdown notes), fill your own Word template, and keep it on one page.

## Run it
1. Install Node 18+ and LibreOffice (used to count pages).
2. npm install
3. node build-resume.js --tags react,cloud,typescript
   Output: out/resume.docx, out/resume.pdf, out/resume.selection.json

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

Endpoints: `POST /api/analyze`, `POST /api/apply`, `POST /api/attest`, `POST /api/attest/suggest`,
`GET /api/applications`,
`GET /api/applications/{id}`, `PATCH /api/applications/{id}/status`,
`POST /api/applications/{id}/build` (rebuild with a new selection or edited bullets) and
`POST /api/applications/{id}/override` (record a correction for `tailor tune`).
`http://127.0.0.1:8000/docs` has the generated schema.

## Where things live
- template/resume_template.docx — your resume layout with {tags}. Edit the look in Word; keep the tags intact. Lines like {#projects} and {/projects} are loop markers and disappear on render.
- vault/bank/ — one note per project, job, certificate group, skill group, and summary variant. Tags and weight drive selection. Open vault/ in Obsidian.
- vault/project/ — spec, schema, decisions, backlog (context for you and your AI).
- profile.json — contact details. Git-ignored. Never send it to an LLM.

## Notes
- Page counts come from LibreOffice and can differ from Word by a line or two; leave a little slack at the bottom.
- The tags and weights in the bank are first guesses. Tune them.
