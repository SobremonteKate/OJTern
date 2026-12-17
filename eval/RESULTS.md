# Evaluation results

Numbers live here after every phase (roadmap rule 6).

## Certificate notes: one group per kind (2026-12-09)

`vault/bank/certs/dict-cisco.md` listed six certificates under one tag set, so the
certificate sentence named `IT Customer Support Basics` on cloud and security postings.
It is now three notes, each carrying only the tags of the certificates inside it:
`security-and-networking`, `python-and-networking` and `it-support`.

- **Cloud posting** now composes `Certified in Python Essentials 2, Subnetting Mastery and
  Data Analytics NC III (TESDA)` instead of the saved paragraph.
- **Security posting** now composes `Certified in Network Support and Security, Data and
  Tools for Defense Analysts and Ethical Hacker and Introduction to Cybersecurity (Cisco
  Networking Academy)`.
- **Support posting** now composes `Certified in IT Customer Support Basics, Hardware and
  Upgrade Support and Network Support and Security`.
- **Bug found by the split:** `NUMBER_RE` was `\d[\d,]*`, so the comma in `Python Essentials
  2, Subnetting Mastery` became part of the number (`2,`) and failed the number check,
  falling back to the saved paragraph. It is now `\d+(?:,\d{3})*`.

The imported bank had the same problem in a worse form: `vault/bank-imported/example-upload/
certs/certifications-and-awards.md` held every certificate in one `always` note, so nothing
was filtered. It is now split the same way, with `data-and-cloud` and `cybersecurity` kept
`always` so an unrelated posting still keeps the general credentials.

`import_resume.py` now writes one certificate note per certificate line, with the
kinds the line's own wording matches, scanned without the bracketed
issuer and date. A line the dictionary cannot classify is written `always`, so it still
prints; a re-import keeps the split instead of rebuilding one grouped note.

**Shrink order.** `build-resume.js` now trims a bullet from the lowest-scored project
before it drops a project, so a resume one line over keeps its projects instead of losing
the lowest-ranked one. All seven applications were rebuilt with leave-slack on the same
day: each keeps four projects, loses one bullet, and stays on one page. No PDF shows `IT
Customer Support Basics`.

**Cloud coverage.** `vault/bank/skills/networking.md` now reads "TCP/IP and subnetting
(Cisco Subnetting Mastery)", so the cloud posting covers 5 of 9 must-haves instead of 4
and loses one bullet instead of a project. Bash, DNS, Docker and Linux administration are
deliberately not claimed: no bank note shows that work. The `dns` tag on the Subnetting
Mastery certificate was removed for the same reason.

## Summary composer — certificates, budget, saved-paragraph checks (2026-12-08)

Eight follow-ups to the tailored summary, all in `tailor/compose.py` unless noted.
The rule is unchanged: sentences are templates plus bank text copied verbatim.

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Python suite | `python -m pytest -q` | **204 passed** (36 composer tests, 4 new matrix tests) |
| Summary matrix | `python -m eval.summary_report` | 10 scenarios, **10/10 expectations**, 7 composed / 1 saved / 2 nothing, `verify()` 10/10 |
| TypeScript | `npx tsc --noEmit` in `ui/` | clean |
| UI export | `npm run build` in `ui/` | built, `ui/out` regenerated |
| Real banks | `tailor analyze` on 4 sample postings × both the user's bank and the imported one | every summary included the new behaviour; imported bank now composes certificates |

### What changed

- **Uploaded resumes get a certificate sentence.** Relevance used to require a tag
  intersection, and `import_resume.py` writes certificate notes with no tags, so every
  user who uploaded a resume lost the sentence. A note marked `always` (which the importer
  writes, and which the renderer already prints on every resume) now counts.
- **Certificate relevance goes through the dictionary**, the way skills already did. A
  posting saying "Amazon Web Services" now reaches an `aws`-tagged note; the exact tag
  match still works, so `cloud` tags do not stop matching.
- **The budget trims items, not sentences.** Certificates go one at a time (then the
  second proof, then the lowest-ranked skill), so three long certificate names leave one
  certificate instead of none. `checks["dropped"]` names what was left out.
- **A saved summary is checked, not rubber-stamped.** It used to be returned with
  `passed: true` and no checks at all. Its numbers must now appear in a bank note other
  than the summary itself; a dictionary skill no note mentions is reported as a note
  (`checks["notes"]`), because the paragraph is the person's own sentence.
- **Off-domain postings can still get a proof sentence.** When the dictionary names no
  must/nice skill for a posting (marketing, finance), two shared content words are
  enough; one word is not, and technical postings keep the old gate.
- **A credential initialism is not an issuer.** `Certified Public Accountant (CPA)` stays
  one credential; `(Remote)` is not an issuer either.
- **Tidy-ups:** `used["certificates"]` replaces the misnamed `cert_groups`, the second
  proof is deduplicated against every chosen proof (not just the first), and an unused
  variable is gone.
- **UI** (`ui/app/page.tsx`): the badge says which of the three outcomes happened, a
  "where each sentence comes from" list shows every sentence's bank note, dropped items
  and unsupported wording are listed, and the saved-summary explanation is plain language.
- **New harness:** `eval/summary_report.py` (10-scenario matrix, see `eval/summary_report.md`).

### The matrix

```
scenario                           domain      source       proof skills certs chars trim
hand-built tech                    technology  composed       yes    yes     -   161    0
hand-built cloud                   technology  composed       yes    yes   yes   227    0
uploaded resume                    technology  composed       yes    yes   yes   307    0
uploaded, no evidence              technology  base-summary     -      -     -   111    0
uploaded, nothing useful           technology  none             -      -     -     0    0
long certificate names             technology  composed       yes      -   yes   338    1
long skills sentence               technology  composed         -    yes     -   120    1
marketing resume, marketing postin marketing   composed       yes      -     -   165    0
finance resume, finance posting    finance     composed       yes      -     -   165    0
finance resume, unrelated posting  finance     none             -      -     -     0    0
```

### Real banks, before and after this change

| Posting | Bank | Before | After |
| --- | --- | --- | --- |
| cloud | imported | saved paragraph, no certificate sentence (`always` notes ignored) | composed: `Certified in Data Analytics NC III (TESDA), Introduction to Cloud 101 (AWS Education) and Ethical Hacker and Introduction to Cybersecurity (Cisco Networking Academy)` |
| security | hand-built | `Certified in Cybersecurity` (a note label) | `Certified in Network Support and Security, Data and Tools for Defense Analysts and Ethical Hacker and Introduction to Cybersecurity (Cisco Networking Academy)` |
| full-stack | imported | saved paragraph, `passed: true` with nothing checked | saved paragraph, `passed: true`, `checked: ["numbers"]`, plus a note that the notes never use the word "Full Stack" |

### Open issues

- **Certificate relevance is still tag-driven.** Splitting a note is the fix, not a
  filter: a bank that lists several certificates in one note still names them all for
  every posting that matches any of its tags.
- **The matrix banks are synthetic.** It proves the rules fire and stay fired; it is not a
  quality score on real resumes, and the off-domain scenarios are three hand-written
  bullets, not a survey.
- **The saved-summary number check needs the number somewhere else in the bank.** A true
  figure that appears only in the saved paragraph will be reported; the fix is a note or a
  facts note, not a looser check.
- **The UI was typechecked and built, not clicked.** The new badge, source list and notes
  were not looked at in a browser.
- **`out/applications/*` were rebuilt** on 2026-12-09 with leave-slack: every analysis,
  docx, PDF and selection file matches the current composer, and each PDF is one page.

## Phase 7 add-on — per-posting skill group order (2026-11-16)

Each Skills group is a fixed bank string, so a posting asking for REST APIs showed
them seventh. `tailor/skillplan.py` now scores every existing item against the
analysis (must > nice > mentioned, via `Taxonomy.find`) and puts the matches first,
then trims the rest at 7 items per group. Items are only moved or dropped; a
must-have the bank lacks is never added.

| Check | Result |
| --- | --- |
| Skill plan tests | **7 passed** |
| Python suite | **127 passed** |
| Regression (no `--analysis`) | **PASS** — tag-only builds are byte-identical |
| UI typecheck | clean |
| Rendered docx | `Back end: Cloudflare D1, Node.js, PHP, MySQL, SQLite, IndexedDB, REST APIs` (was 9 items, XAMPP and Vercel Functions dropped) |
| Audit on that build | clean (31 numbers, 85 skill mentions) |
| Keyword coverage | unchanged at 4/9 — reordering does not invent Bash, DNS, Docker, Linux or TCP/IP |

### Before/after, cloud DevOps posting

| Group | Before | After |
| --- | --- | --- |
| Back end | Node.js, PHP, MySQL, SQLite, Cloudflare D1, IndexedDB, REST APIs, Vercel Functions, XAMPP | Cloudflare D1, Node.js, PHP, MySQL, SQLite, IndexedDB, REST APIs |
| Cloud and DevOps | Cloudflare Workers, Vercel, Git and GitHub, PWA, Chrome Manifest V3 | Git and GitHub, Cloudflare Workers, Vercel, PWA, Chrome Manifest V3 |
| Front end | React, Next.js, Svelte 5, Tailwind CSS, Bootstrap 5, GSAP, WebGL, Web Audio API | React, Next.js, Svelte 5, Tailwind CSS, Bootstrap 5, GSAP, WebGL |

### Open issues

- The 7-item cap is a constant (`skillplan.MAX_ITEMS`), not per posting; it keeps
the matched items even when they exceed it.
- Matching is literal dictionary matching, so an item the dictionary does not name
(a parenthetical like "graphic design (Photoshop)") ranks as unmatched even if the
posting asks for it in other words.
- Group order (which group comes first) is still ranking-driven; only items inside a
group are reordered.

## Phase 7 add-on — must-have keyword coverage of the PDF (2026-11-16)

Reports which of the posting's must-have skills literally appear in the rendered
docx, including terms the dictionary recognises under a different spelling. It is a
measurement: it writes nothing, edits nothing and needs no new dependency.

| Check | Result |
| --- | --- |
| Keyword tests | **4 passed** |
| Python suite | **120 passed** |
| UI typecheck | clean |
| Regression checks | **PASS** |
| Real build (Cloud Infrastructure Intern) | `4/9 must-haves appear (44%)` — missing Bash, DNS, Docker, Linux, TCP/IP (all unbanked at that build) |
| Renaming case | unit test: posting "REST APIs" vs resume "RESTful APIs" counted, reported as `renamed` |

### How it measures

- Only `importance: must` skills are counted; nice-to-haves are ignored.
- A skill counts as `named` when the wording the posting used appears in the docx,
and `renamed` when the dictionary maps a different surface form to the same skill
(the report shows both spellings). Otherwise it is `missing`, with the posting
sentence as evidence.
- Matching reuses `Taxonomy.find`, so aliases and safer patterns (e.g. Java vs
JavaScript) behave exactly as in analysis and ranking.
- Available as `tailor keywords` and in the build response as `keywords` (UI shows a
chip row plus "this never adds a claim").

### Open issues

- Coverage is literal: a skill demonstrated but not named (a Dockerfile in a
project card with no "Docker" word) reads as missing. That is intentional -- it
reports what an ATS scanning for the word would see -- but it is stricter than a
human reviewer.
- Coverage is measured against the analysis that produced the docx; editing bullets
by hand after the build can change it, so re-run the command on a rebuild.

## Phase 7 add-on — whole-document no-fabrication audit (2026-11-16)

`verify()` only ever guarded the composed summary. This extends the same rule to
the finished docx, including bullets edited by hand in the UI.

| Check | Result |
| --- | --- |
| Python suite | **116 passed** |
| Regression checks | **PASS** (fidelity baseline regenerated, see below) |
| UI typecheck | clean |
| Real fidelity build | `audit: clean (34 numbers, 105 skill mentions traced)` |
| Real analysis build | `audit: clean (29 numbers, 82 skill mentions traced)` |
| Fabricated number | unit test: `99 engineers` → reported as `number '99'` with the sentence |
| Unattested skill | unit test: `Kubernetes` → reported as `skill 'kubernetes'`; `React` in the same sentence is not |

### How it decides

- Every `\d[\d,]*` in the rendered paragraphs must appear in a bank note's prose
(bullets, items, title, org, dates, url) or in a facts `claim`. Metadata fields such
as `order` and `weight` are excluded so they cannot mask a claim.
- Every dictionary skill mentioned must be in `bank_skill_ids` (tags resolved through
the dictionary plus skills found in note text). Attested skills count because the
attested note is an ordinary skills note.
- The summary is skipped: it already passed `verify()`, and re-checking it would
only re-open the role-phrase exemption. Contact-looking lines are skipped because
the contact block comes from `profile.json`, which Python never reads.

### It found real problems immediately

The first run reported four violations, all genuine gaps in the checker rather than
fabrications: the template concatenates the phone number with the name
(`61188603619500Your Name`), and experience/education dates live in a `dates`
frontmatter field that `Note.text()` never included, so `2023` looked untraceable.
Both are fixed by scoping (long digit runs count as contact; `dates` is allowed), not
by widening the allowlist until everything passes.

### Fidelity baseline regenerated

`tests/baseline/fidelity.txt` grew from 52 to 53 lines because the user's attested skills
note (`Additional: Attention to detail, C++, C#, Java, Problem solving, Teamwork`) is
now rendered in the same build. The baseline is generated from the current render;
**the user should confirm that line is wanted in this resume.** Regression passes again.

### Open issues

- Contact detection is a heuristic (email/URL/phone digit runs). A number typed into
a contact line would not be audited.
- The audit checks named skills, not implicit claims ("led a team" has no skill to
check), and it does not verify that a real number is *true* — only that the bank
says it.
- The audit result is not stored in the tracker row yet; it is returned by the build
call and shown in the UI.

## Phase 7 add-on — attested skills (2026-11-15)

the user's report: the resume only changed its summary, not the skills. That was
accurate. Skills came from `vault/bank/skills/*.md`, so a posting asking for
Docker or Linux could never add them: the bank had no note claiming them. The
fix keeps rule 4 intact — a skill is added only when the user says she has it, and
that statement is stored as bank evidence.

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Tests | `python -m pytest -q` | **92 passed** (5 attest/API tests added) |
| TypeScript | `npx tsc --noEmit` in `ui/` | clean |
| Sandboxed end-to-end | copied bank, attested Docker/Bash/Linux, analyzed the cloud sample, rebuilt the docx | coverage **0.44 → 0.78**, summary became *“Hands-on with AWS, Bash, Docker”*, `verify()` passed, still **1 page** |
| Skills section actually rendered | `node tests/check-regression.js dump out/attest-demo/resume.docx` | `Additional: Docker, Bash, Linux` appears above the curated groups |
| Real vault untouched by the demo | `ls vault/bank/skills/` | no `attested.md` — the demo wrote to `out/attest-demo/bank` |

### How it works

- `python -m tailor attest docker bash` (or `attest --from-analysis out/analysis.json` for
every missing must-have, `attest --list` to review) writes
`vault/bank/skills/attested.md`: an ordinary skills note with `label: Additional`,
the ids as tags, the display names as `items`, a dated history bullet, and
`source: "attested by you"`.
- The UI shows the same thing as a one-click **I have this** button per missing skill, plus
**Add all N to my bank**. The API route is `POST /api/attest`.
- Because it is a normal note, nothing downstream needed special cases: the renderer lists
it, ranking can score it, the summary composer may cite it, and gap coverage counts it.
- **Own words, with a confirmation step.** `suggest_skills()` returns the closest dictionary
entries: a real mention in the phrase scores 1.00, otherwise RapidFuzz(`token_set_ratio`)
ranks names and ids above 0.60. `attest "Linux server administration"` prints them and
**exits 2 without writing**; `--confirm-id linux-admin` then records the skill plus the exact
phrase (`claim`) beside it. `POST /api/attest/suggest` has the same job and writes nothing;
the UI is a Find → Add step that says *“Nothing is added until you pick one.”*

### Free-text check

| Check | Result |
| --- | --- |
| Full suite after the add-on | **97 passed** |
| `tailor attest "Linux server administration"` | `linux-admin 1.00 matches "Linux"`, `sqlserver 0.75`, exit 2, `vault/bank/skills/` still has no `attested.md` |
| Live `POST /api/attest/suggest` | same two suggestions, no file written |
| Confirm step in the sandbox note | `claim: Linux server administration` and `- 2026-11-16 — Linux (as "Linux server administration")` |
| Resolver refuses to guess | `resolve("Linux server administration")` is `None`; only exact ids/names/single-word tags resolve |

### Reviewing and correcting claims

| Check | Result |
| --- | --- |
| Full suite | **102 passed** |
| Order | newest claim first; within a day, last added first (stable, deterministic) |
| `tailor attest --list` on the real vault | six entries the user added through the UI, all dated 2026-11-16, newest first |
| Remove | one entry drops, the rest stay; removing the last deletes the note so no empty group renders |
| Correct | wording can be replaced or cleared; the mapped id can be retargeted with `--correct OLD --to NEW` while keeping the original claim date |
| API | `GET /api/attest`, `PATCH /api/attest/{id}` ({skill, claim}), `DELETE /api/attest/{id}`; 400 for unknown/empty edits, 404 for unknown removal |
| UI | **Skills you've claimed** panel: date, skill, editable wording with Save, Remove with confirmation |

### Open issues

- **An attestation is a claim, not a check.** The tool records what the user says; it cannot
verify it. Entries keep their date and source so the trail is explicit.
- **The skill must exist in `data/skills.yaml`.** Unknown phrases are rejected rather than
guessed (400 from the API, a clear message from the CLI).
- **The UI buttons were typechecked and their endpoints tested, not clicked.**
- **Fuzzy neighbours can be wrong** ("Linux server administration" also offered SQL Server at
0.75). That is why nothing is written until an entry is picked, and why the phrase is stored
alongside the skill.
- **The phrase must map to an existing dictionary entry;** a genuinely new technology still
needs a `data/skills.yaml` addition first.

## Phase 7 — local API and UI (2026-11-14)

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Python tests | `python -m pytest -q` | **87 passed** (5 new API tests) |
| TypeScript | `npx tsc --noEmit` in `ui/` | clean |
| API is up | `curl http://127.0.0.1:8000/api/health` | `{"ok":true,"offline":true,"bank_notes":23,…}` |
| UI answers | `curl http://127.0.0.1:3000` | 200, Next compiled `/` in 17.8 s |
| CLI unaffected by the pipeline refactor | `bash tests/regression.sh`, `tailor analyze`, `tailor apply` | **REGRESSION PASS**; both CLI paths still produce a verified summary and a 1-page docx |

### What the API tests cover

`tests/test_api.py` drives the real ASGI app with temporary databases and output
directory:

- analyze is deterministic (same posting → same summary and project order) and
  returns bullets for the UI, a passing `verify()`, role type and gap list;
- apply writes the docx, applies an edited bullet (the edited sentence is found
  in `word/document.xml`), respects an explicit project list, and logs row 1;
- tracker status transitions, invalid status → 400, filtered listing, docx
  download (zip magic bytes), stored analysis round trip;
- override logging produces preference pairs in the feedback DB;
- rebuild with a different project selection and a new bullet edit updates the
  stored selection, and an unknown project id → 400.

### Files

- `tailor/pipeline.py` — the steps the CLI and API share (analysis, document
  build, bullet-edit merge); `__main__.py` now delegates to it, which is why the
  regression checks were rerun.
- `api/main.py` — FastAPI app, CORS limited to the local UI origins, loopback
  operation, tracker and feedback databases, docx/PDF downloads.
- `ui/` — Next.js 15 app (its own `package.json`; Next/React are the Node deps
  this phase needs): posting box, must/nice/missing skills with evidence,
  selection with scores and explanations, editable bullets, build/rebuild,
  tracker table with status changes and downloads.
- `requirements.txt` — adds `fastapi==0.163.1`, `uvicorn==0.54.0` (allowlisted)
  and pins the already-installed `httpx==0.28.1` for `TestClient`.

### Open issues

- **The UI was not clicked through in the browser.** It compiled, served 200 and
  is registered in the preview panel, but the analyze → edit → build flow was
  exercised through the API tests, not by hand. That is the first thing to try.
- **Loopback only, no auth.** That is deliberate for a local tool; do not expose
  port 8000 or 3000 to a network without adding auth.
- **Rebuilds reuse the stored analysis.** Editing selection or bullets never
  re-runs ranking, so the posting is not re-analyzed; a fresh analysis means a
  new application row.
- **PDF needs LibreOffice.** Without it the docx is still produced and
  `has_pdf` is false; the UI disables the PDF link.
- **Next warns about two lockfiles** (the root one and `ui/package-lock.json`).
  Harmless for dev; if file tracing ever misbehaves, set the Turbopack root.
- **Not built this phase:** the roadmap's optional Dockerfile, GitHub Actions CI
  and architecture diagram. The README covers running it, not shipping it.

## Phase 6 — learning from overrides, gated (2026-11-14)

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **82 passed** |
| Recovers known weights | `tests/test_feedback.py`, synthetic pairs from known weights | learned 0.502 / 0.238 / 0.231 / 0.029 vs true 0.5 / 0.2 / 0.2 / 0.1 — every weight within 0.08 |
| 30-pair gate | `tailor tune` on the real demo run (4 pairs) | refused: *"only 4 override pairs recorded; at least 30 are needed"*, exit 1 |
| Cross-validated comparison | `tailor tune` on 44 pairs | default 0.931, tuned 0.975 held-out pair accuracy — **defaults kept**, the 0.05 margin was not met |
| Override logging | `tailor override --analysis … --drop booking-flow` | 4 preference pairs stored with their feature vectors |
| Outcome logging | `tailor outcome 1 oa_interview` then `tailor outcomes` | 1/50 records → *"descriptive only"*, no rates printed |
| Local weights are opt-in | `analyze --local-weights` with and without `data/config.local.yaml` | missing file → clear error, exit 1; present → ranking changes (`cloud-sync` 0.304, `booking-flow` drops to third) |
| Regression checks | `bash tests/regression.sh` | **PASS** |

The 44-pair comparison used 4 real overrides plus 40 synthetic ones to exercise
the path; the `data/config.local.yaml` it produced was deleted afterwards, so no
synthetic weights are left in the project.

### What the numbers mean

- With 44 pairs the tuned weights differed from the defaults (skill 0.35 → 0.50,
  prior 0.20 → 0.03) but only beat them by 0.044 accuracy, so the tool kept the
  defaults. That is the guardrail working: a plausible-looking weight change was
  not adopted on thin evidence.
- Training only happens at all with 30+ pairs, so a fresh install cannot silently
  drift. `suggest_weights()` returns a proposal and writes nothing;
  `tune --write` saves `data/config.local.yaml`, and even then ranking ignores it
  unless `--local-weights` is passed.
- Outcomes never become a rate until 50 records, and the summary always carries
  *"Descriptive counts only; they do not show that a resume caused any outcome."*

### Commands added

```
python -m tailor override --analysis out/analysis.json --drop booking-flow
python -m tailor override --analysis out/analysis.json --add portfolio-site
python -m tailor override --analysis out/analysis.json --order cloud-sync,portfolio-site,booking-flow
python -m tailor tune [--write]
python -m tailor outcome <application_id> <none|rejected|oa_interview|offer>
python -m tailor outcomes
python -m tailor analyze <posting> --local-weights
```

Data lives in `data/feedback.db` (overrides + outcomes), separate from the
application tracker.

### Open issues

- **Overrides are recorded as a batch after the fact.** There is no click-to-edit
  yet (that arrives with the Phase 7 UI), so the user runs `tailor override` after
  changing a selection by hand.
- **The margin is hard to clear with little data.** Accuracy moves in coarse
  steps at ~40 pairs, so "clearly better" may take well over the 30-pair
  minimum. The tool says so rather than lowering the bar.
- **Outcome records carry coverage only.** Company, timing and role difficulty
  are not modelled, which is why the output stays descriptive.
- **One action produces several pairs** (dropping one project against three
  kept ones), so 30 pairs is reachable in ~10 deliberate edits, not 30.

## Phase 5 — gap analysis and application tracker (2026-11-14)

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **72 passed** |
| Schema matches the vault spec | `tests/test_tracker.py` | columns identical to `vault/project/schema.md` |
| One command, end to end | `python -m tailor apply tests/samples/postings/01-cloud-devops.txt --company "Northstar Cloud" --role "Cloud Infrastructure Intern"` | docx **and** PDF written, **1 page**, `analysisHash` recorded, DB row `#1` with status `saved` |
| Status pipeline | `tailor status 1 applied` | `applied 2026-11-16`, follow-up `2026-11-23` |
| Listing | `tailor list`, `tailor list --status applied` | both return row `#1` |
| Follow-ups due | `tailor due --today 2026-12-01` | row `#1` listed (closed statuses excluded by test) |
| CSV export | `tailor export out/demo-applications.csv` | 13 columns, posting text and analysis carried through |
| Regression checks | `bash tests/regression.sh` | **PASS** |

The demo run used `out/demo-tracker.db` so the real `data/tracker.db` stays
empty until the user logs a genuine application. Tests always use temporary
databases.

### Gap analysis on the cloud sample

```
coverage: 0.44 of must-haves (4/9); missing: Bash, DNS, Docker, Linux, TCP/IP
```

This is the honest output of the bank as it stands: it has AWS, Git, Python and
Networking, and no note claims Bash, DNS, Docker, Linux or TCP/IP. The first
three are dictionary skills the bank cannot back up; whether the user actually wants
to claim Docker or Linux is her call, which is exactly why the gap list is shown
instead of filled in.

### Commands added

```
python -m tailor apply <posting.txt> --company X --role Y [--url U] [--notes N]
python -m tailor status <id> <saved|applied|oa_interview|offer|rejected>
python -m tailor list [--status applied]
python -m tailor due [--today YYYY-MM-DD]
python -m tailor export <path.csv>
```

`apply` runs the full pipeline (skills, role, ranking, summary, gaps), writes the
analysis next to the resume, builds the docx, and records posting text, analysis,
selection, file path and `match_score` (must-have coverage × 100).

### Open issues

- **A missing skill may be a bank gap, not a real gap.** "Docker" is absent from
the bank, so it reads as missing even though the user has used containers through
Cloudflare and Cloudflare D1; adding a note (or deliberately not claiming it) is
her decision.
- **The follow-up window is fixed at 7 days** (`FOLLOW_UP_DAYS`). No reminder
scheduling beyond `tailor due`.
- **PDF output needs LibreOffice**; `apply` warns when the PDF is missing rather
than failing, because the docx is still usable.
- **No UI yet** — the tracker is CLI-only until Phase 7.

## Phase 4 — variants, summary templates, no-fabrication guardrails (2026-11-14)

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **60 passed** |
| Summaries passing `verify()` | `python -m tailor analyze` on the 6 sample postings | **6 / 6 passed**, all within 4 sentences / 420 characters |
| Property tests | `tests/test_compose.py` | fabricated number → fallback; skill outside the bank → fallback; role-phrase skill is not a claim; cert labels with dates or awards skipped; deterministic |
| Variant selection | `tests/test_rank.py` | emphasis-matching variant chosen, non-matching variant loses to its base bullet |
| End-to-end build | `analyze` → `node build-resume.js --analysis` | **1 page**, `cloud-sync[449]` first, `analysisHash` recorded |
| Regression checks | `bash tests/regression.sh` | **PASS** (fidelity text + 1 page, Cloud Sync Notes first + 1 page) |

### The six composed summaries (the user has not read these yet)

```
01 cloud     Information Systems student seeking a cloud and DevOps internship (OJT).
             Delivered 10+ client web projects since 2020. Hands-on with AWS, Git,
             Networking. Certified in Data and Cloud.
02 fullstack Information Systems student seeking a full-stack web development internship (OJT).
             Delivered 10+ client web projects since 2020. Hands-on with Git, Node.js, React.
03 security  Information Systems student seeking a cybersecurity internship (OJT).
             Delivered 10+ client web projects since 2020. Hands-on with Cybersecurity,
             Python, Cisco.
04 data      Information Systems student seeking a data analysis internship (OJT).
             Delivered 10+ client web projects since 2020. Hands-on with Python, SQL.
05 it-support Information Systems student seeking an IT support internship (OJT).
             Processed and verified 100+ student applications as an Admissions Office Intern.
             Hands-on with Communication, Customer support, Networking. Certified in Cybersecurity.
06 admin-va  Information Systems student seeking an administrative and virtual assistance
             internship (OJT). Delivered 10+ client web projects since 2020.
             Hands-on with Communication.
```

Every sentence comes from a template slot, a facts note (verbatim), a bank skill
name, or a bank certificate label. Nothing is generated.

### Guardrail catches made during the phase

The first version failed `verify()` for reasons worth recording, because each was
a real fabrication risk rather than a test artefact:

1. **A year from a certificate label** ("Cisco Academy (Sep – Nov 2026)") appeared
   in the summary; labels carrying digits are now excluded.
2. **The role phrase was read as a skill claim** ("an IT support internship"
   matched the `help-desk` skill, which the bank cannot claim); `verify()` now
   exempts the template's role sentence.
3. **The proof sentence duplicated the certificate sentence**; certification
   claims are skipped as proof when a certificate sentence is present, and proof
   claims repeating a skill name are skipped in favour of another fact.

### New bank content

Four facts notes were added under `vault/bank/facts/`, each transcribed from text
that already existed in the bank (`source:` points at the note):
`client-projects`, `business-systems`, `admissions-volume`, `certifications`.
**the user should review them** — they are evidence the composer quotes verbatim.

### Open issues

- **the user has not read these summaries yet.** The roadmap's acceptance step (read
  five, adjust templates until they read naturally) is still open, and the
  templates are my wording, not hers.
- **No real bullet variants exist in the bank.** Selection is implemented and
  unit-tested with a synthetic note; until the user writes `variants:` frontmatter,
  the renderer keeps the base bullets.
- **The summaries repeat one fact across postings** ("10+ client web projects")
  because that is the only broadly tagged fact. More facts notes would let the
  proof sentence vary by role.
- **Grammar is template-bound.** "a cloud and DevOps internship" reads acceptably;
  role phrases with unusual wording still depend on the template text.

## Phase 3 — hybrid ranking and renderer integration (2026-11-14)

**Score** = 0.35 × skill + 0.15 × tfidf + 0.30 × semantic + 0.20 × prior, weights
in `data/config.yaml`. Every ranked item carries `matched_skills`, `top_sentence`
and a `bullet_order`, so a selection can be reviewed line by line.

### Verification

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **48 passed** |
| Regression checks | `bash tests/regression.sh` | **PASS** (both, text + 1 page each) |
| End-to-end build | `python -m tailor analyze <posting> --out out/analysis.json` then `node build-resume.js --analysis out/analysis.json` | **1 page**, Cloud Sync Notes first (`cloud-sync[420]`) |
| Selection provenance | `out/analysis-resume.selection.json` | `analysisHash: 9312472…` recorded |
| Ranking report | `python -m eval.ranking_report --postings tests/samples/postings --labels tests/samples/labels` | `eval/ranking_report.md`, 6 postings |

The tag-only path is untouched: regression check 1 still matches the 52-line
fidelity baseline, and check 2 still ranks `cloud-sync[16]` first.

### Ranking behaviour on the labelled set

| Posting | Top project | Score | Why |
| --- | --- | --- | --- |
| cloud-devops | **cloud-sync** | 0.420 | skill 0.17, semantic 0.66, prior 0.80; matched `cloudflare` |
| security | **booking-flow** | 0.519 | skill 0.40 (resolved `security`, `rbac`, `llm` tags), prior 1.00 |
| fullstack | **cloud-sync** | 0.491 | skill 0.40 (`typescript`), semantic 0.63 — `portfolio-site` second at 0.416 |

These match the roadmap's expected sanity cases (cloud → Cloud Sync Notes, security → Booking
Flow). The other three postings rank sensibly in `eval/ranking_report.md`, with
the matched skills and quoted posting sentence next to each choice.

### Two design changes made during this phase

- **Skill feature is max-normalized across items**, not divided by the posting's
  total skill weight. The first version produced values around 0.04, which made
  the skill signal invisible next to semantic similarity (~0.6) and let the
  prior decide everything.
- **Bank tags resolve through the dictionary's aliases** (`security` →
  `cybersecurity`, `frontend` → `frontend`). Before this, Booking Flow won the
  security posting on prior alone (0.379, skill 0.00); after it, skill 0.40 and
  0.519. Four coarse tags (`frontend`, `backend`, `fullstack`, `devops`) became
  dictionary entries for the same reason, so the dictionary is now **296**
  entries.

### Open issues

- **Still only synthetic postings.** All ranking evidence above is a sanity
  check on six hand-written cases, not proof of ranking quality. the user's
  real postings are needed, and her judgement on the top-3 picks is the actual
  acceptance test.
- **Semantic similarity dominates.** With the current weights, a project with no
  matching skills can still rank second on semantic + prior alone (Booking Flow
  on the cloud posting). Whether that is right is a taste question for Phase 6,
  not something six samples can settle.
- **Bullet ordering is semantic-only.** `bullet_choices` orders existing bullets
  by fit; variants and template summaries arrive in Phase 4.
- **Bank skill groups rank alongside projects.** Ordering is applied per type, so
  this is harmless today, but a single global ranking list would be misleading
  if read across types.

## Phase 2 — embeddings and role-type classification (2026-11-14)

**Model:** `BAAI/bge-small-en-v1.5` (384 dims, ONNX/CPU), downloaded once into
`.models/fastembed` by `python -m tailor models --download`. After that every
command loads it with `local_files_only=True`; nothing downloads silently, and
the fallback (`all-MiniLM-L6-v2`) is only used if the primary download fails.

### Role-type variants on the labelled set (6 synthetic postings)

| Method | Role accuracy | must P / R | nice P / R |
| --- | --- | --- | --- |
| lexicon only | **1.000** | 1.000 / 1.000 | 1.000 / 1.000 |
| embedding only (zero-shot) | 0.667 | 1.000 / 1.000 | 1.000 / 1.000 |
| **blend (default)** | **1.000** | 1.000 / 1.000 | 1.000 / 1.000 |

Embedding-only misses were `cloud-devops → security` and `admin-va → mixed`
(it abstains rather than answering). The blend keeps the lexicon's precision
and uses embeddings only to break ties, which is why it is the default.

```
confusion matrix (blend; rows = hand label, columns = predicted)
                        admin-va  cloud-devops  data-ai  fullstack  it-support  mixed  security
admin-va                       1             0        0          0           0      0         0
cloud-devops                   0             1        0          0           0      0         0
data-ai                        0             0        1          0           0      0         0
fullstack                      0             0        0          1           0      0         0
it-support                     0             0        0          0           1      0         0
security                       0             0        0          0           0      0         1
```

**Treat 1.000 as a wiring result, not a quality score.** Six synthetic postings
cannot support a real accuracy claim, and the roadmap's ≥ 0.75 target is only
meaningful on the user's 8–15 hand-labelled real postings. The blend also returns
`mixed` below a 0.08 margin, so an uncertain posting is never counted as a wild
guess.

### Performance (CPU, no GPU)

| Measure | Result | Budget |
| --- | --- | --- |
| Warm analyze, blend, all caches warm | **36 ms** per posting (6 × 5 reps) | < 1 s |
| Embedding a posting (11 sentences, cold) | **264 ms** | < 1.5 s |
| Same posting, in-process memo hit | **7.6 ms** | "near instant" |
| Same posting, fresh process reading the cache index | **44 ms** | "near instant" |
| Model load + first inference (once per process) | 2.7 s | — |
| Fresh CLI wall time, model load included | 7.9 s | — |
| Peak working set | **356 MB** | < 1 GB |

CLI wall time is dominated by imports and the one-time ONNX session; the
per-posting cost after that is 36 ms.

### Unit tests

`python -m pytest -q` → **38 passed** at the end of this phase
(`tests/test_embed.py`, `tests/test_roletype.py` added).

### Open issues

- **Still no real labelled postings.** All role numbers come from the synthetic
  smoke set; the ≥ 0.75 target is unverified.
- **`mixed_margin` (0.08) and the 0.6/0.4 blend are untuned** — six postings are
  far too few to fit two weights. Revisit once the real set exists.
- **Embedding-only is weaker than the lexicon** on this corpus. That is expected
  for a generic sentence model against a skills-specific lexicon, and it is why
  the default is a blend rather than zero-shot alone.
- **The candidate review file still needs a human.** YAKE surfaces proper nouns
  (cities, company names) alongside genuine missing skills.

## Phase 1 — skills dictionary and rule-based extraction (2026-11-14)

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **28 passed** |
| Ambiguity tests | `tests/test_matcher.py` | **pass** (Go to market, R&D, C/C++/C#, .NET, Node.js, CI/CD) |
| Dictionary self-check | `tests/test_matcher.py` | **pass** — every entry matches its own name (296 after Phase 3) |
| Extraction on the smoke set | `python -m eval.run_eval --postings tests/samples/postings ...` | macro must P/R **1.000**, nice P/R **1.000** |
| Real labelled eval | `python -m eval.run_eval` | no labelled postings yet — exits 0 with a notice |
| Analysis latency (skills only) | 6 postings × 20 reps | **29 ms** mean per posting |

`tests/samples/` is synthetic, so these numbers prove the wiring, not real-world
quality. Two label corrections I made during that run are recorded in
`tests/samples/labels/` (postgresql moved out of `must` in the data-analyst
posting; `css` added to the full-stack posting), and one genuine matcher bug was
fixed in the dictionary: bare `js` matched inside `Node.js` / `Next.js`.

### Open issues

- No real labelled postings yet — the Phase 1 gates (recall ≥ 0.85, precision
  ≥ 0.80) cannot be reported.
- Dictionary breadth is the ceiling; review `out/candidate_skills.txt` every ~10
  postings and add entries by hand. Nothing is auto-added.

## Phase 0 — baseline and evaluation harness (2026-11-14)

| Check | Command | Result |
| --- | --- | --- |
| Unit tests | `python -m pytest -q` | **9 passed** |
| Eval runner | `python -m eval.run_eval` | ran end to end with the stub extractor |
| Regression 1 (fidelity) | `bash tests/regression.sh` | **PASS** — text matches baseline (52 lines), 1 page |
| Regression 2 (ranking) | `bash tests/regression.sh` | **PASS** — Cloud Sync Notes first (`cloud-sync[16]`), 1 page |

### Environment deviations from the roadmap

- **Python 3.13.5 instead of 3.11.** Only 3.13 is installed; every pinned
  dependency installs as a 3.13 wheel.
- **LibreOffice 26.8.3 installed** (winget). It is the converter
  `build-resume.js` needs for the one-page auto-shrink loop.
- **Word automation is unusable here** (`CO_E_SERVER_EXEC_FAILURE`), so
  `tests/word-to-pdf.ps1` is an untested fallback. When no page count can be
  taken, `check-regression.js` exits 3 and the script reports UNVERIFIED.

### Open issues carried forward

- `tests/baseline/fidelity.txt` is a **self-baseline** generated from today's
  render; the user should confirm once that it matches her original resume.
- `vault/project/decisions.md` still proposes Next.js + Drizzle + Gemini; the
  roadmap supersedes it (Python + Node, SQLite, offline, no LLM).
