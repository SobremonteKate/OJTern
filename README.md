# Resume tailor

Paste a job posting, get a one-page resume aimed at it — built only from notes you wrote yourself.

It runs entirely on your computer: no account, no cloud service, no AI API. Every number and skill
in the finished Word file is checked against your notes, and anything the posting asks for that your
notes cannot back up is listed as **missing** instead of being invented.

![Step 1: upload your resume, or start with the notes you already have. Step 2: paste the job posting.](docs/screenshots/1-start.png)

## What it does for you

- **Tailors your resume to one job ad.** It reads the posting, picks your best-matching projects
  and skills, and writes a one-page resume for that job.
- **Keeps you honest.** Every number and skill in the resume comes from your own notes. If the job
  asks for something your notes do not show, the app lists it as missing — it does not add it.
- **Gives you Word and PDF files.** Download them and send them with your application.
- **Tracks your applications.** Every resume you build is saved in one list. Change the status as
  you hear back: Saved, Applied, Interview / test, Offer or Rejected.
- **Stays private.** Your notes, your resume and your contact details never leave your computer.

## What you need

You need two free programs. Install them once:

1. **Python 3.11 or newer** from <https://www.python.org/downloads/>.
   On Windows, tick **“Add Python to PATH”** during setup.
2. **Node.js 18 or newer** from <https://nodejs.org>. Choose the **LTS** version.

LibreOffice is optional. Install it from <https://www.libreoffice.org/download/> if you want a PDF
copy and an exact page count. Without it, the app still builds the Word file, but it cannot count
the pages.

The first time you start the app, it installs its packages and downloads a language model (about
67 MB). That first start needs internet and takes a few minutes. After that, the app works offline.

## Start the app

- **Windows:** double-click **`Start Resume Tailor.bat`**.
- **macOS:** double-click **`Start Resume Tailor.command`**. The first time, right-click it and
  choose **Open**.
- **Linux:** run `bash start.sh`.

A small window stays open while you use the app — leave it there. Your browser opens at
<http://127.0.0.1:8000>. When you are done, close the window (or press Ctrl+C in it).

## How to use it

The page has five numbered steps. Do them from top to bottom.

### 1. Upload your resume

Click **Upload my resume** and pick your current resume. It can be a PDF with selectable text, a
Word `.docx` file, or a plain `.txt` / `.md` file. The app reads it once, on your computer, and turns
each section into notes: summary, jobs, projects, education, skills and certificates.

The import screen tells you what it found. The text is copied exactly as written — it is never
paraphrased. Uploading the same resume again replaces only its imported notes.

If you already have notes from an earlier use, you can skip this step and paste the posting
instead.

A scanned or photographed PDF is a picture, not text, so it cannot be read. Open it in Word or
Google Docs, type the text in, save it as `.docx`, and upload that.

### 2. Paste the job posting

Open the job ad. Select everything (Ctrl+A), copy it (Ctrl+C), and paste it into the box
(Ctrl+V). Click **Find my best projects**. This takes a few seconds.

![What this job asks for: skills you can back up, nice-to-have skills, skills missing from your notes, the summary paragraph and the skills lines.](docs/screenshots/2-analysis.png)

### 3. Check what the job asks for

The app shows three groups:

- **You can back these up** — skills the job requires that your notes already prove.
- **Nice to have** — extra skills from the posting, shown as optional.
- **Not in your notes yet** — skills the job requires that your notes do not show. These stay off
  your resume. If you really have one, click **I have this — add it**. The app records it as your
  own claim, with today's date. You can also type a skill in your own words and click **Find it**.

You can also read the **Summary paragraph** the app prepared for this posting. Each phrase is
checked against your notes.

### 4. Choose what goes on the resume

The app ticks your best projects for you. Each project shows a match score, the skills it matches
and a sentence from your notes. You can:

- tick or untick projects;
- change the order with **Up** and **Down**;
- edit the wording of any bullet. Your edits change this resume only — your notes stay the same.

![Choose what goes on the resume: ticked projects with match scores, skills and editable bullets.](docs/screenshots/3-choose.png)

### 5. Build the resume

Type the **Company** and **Job title** so you can find this resume in your list later. The posting
link is optional. Then click **Build my resume**.

When the resume is ready, click **Download Word file** or **Download PDF**. The files are also
saved in the `out/applications` folder inside the project.

![Build the resume: company and job title, download buttons, the skill check and the audit result.](docs/screenshots/4-build.png)

Every build is checked before it reaches you. **Checked and clean** means every number and skill in
the file traces back to one of your notes. If a line cannot be traced, the app shows it so you can
fix it.

Below the steps, **Your applications** lists every resume you built, with its status and files.
**Skills you've added yourself** lists the skills you confirmed. You can fix the wording or remove
any entry there; a removed skill will not appear in future resumes.

## When something is not working

Start with the setup check. It looks at Python, the installed packages, Node and its packages, the
language model, LibreOffice, the built page and the port, and prints a plain-language fix under
anything that needs attention:

```bash
.venv/Scripts/python -m tailor doctor      # macOS / Linux: .venv/bin/python -m tailor doctor
```

Run that from this folder, after the launcher has run once — it creates `.venv`. If the command
stops with `ModuleNotFoundError`, the setup did not finish: double-click the launcher again and let
it install, then retry. When something must be fixed the report says how many checks need attention
and points you at this section; paste everything it prints when you ask for help.

### The window says Python was not found

Python is missing or was not added to PATH. Install Python 3.11 or newer from
<https://www.python.org/downloads/>, tick **“Add Python to PATH”** during setup, then double-click
the launcher again.

### The window says Node.js was not found

Building the Word file needs Node. Install the LTS version from <https://nodejs.org>, then
double-click the launcher again. The app then installs its packages by itself (that step needs
internet).

### The port is already in use

A second copy is probably still open. This is not an error: the app picks the next free port and
says so in the window, e.g. `Port 8000 is already in use, so this run used 8001 instead` followed by
`Resume tailor is running at http://127.0.0.1:8001`. Use the address it prints — the app works the
same there. If you did not expect another copy, close that window (or its browser tab) and start
again to get the usual <http://127.0.0.1:8000>.

### The browser did not open

The window still says `Resume tailor is running at http://127.0.0.1:8000` (or another port). Open
that address in any browser yourself. Leave the window open while you use the app; closing it, or
pressing Ctrl+C there, stops the app.

### Setup failed, or the model did not download

Those steps need internet. Check the connection and double-click the launcher again: it re-runs only
what is missing. The language model is a one-time download of about 67 MB; after that everything
works offline.

### The Word file has no PDF, or the page count is unchecked

LibreOffice is what converts the resume to PDF and counts its pages. Install it from
<https://www.libreoffice.org/download/> and build again. On Windows the app finds it automatically;
if it is installed somewhere else, set `SOFFICE_BIN` to its path (for example
`C:\Program Files\LibreOffice\program\soffice.exe`) before starting the app.

### The page is blank, or still looks like an old version

The app serves the built page in `ui/out`, which is part of the repository. If that folder is
missing, clone the repository again. If you changed the page yourself, rebuild it — see
[DEVELOPING.md](DEVELOPING.md).

## Uploading the resume you already have

The first step reads a `.docx`, a `.pdf` (with selectable text) or a `.txt` / `.md` and writes one
note per section into `vault/bank-imported/<your-name>/`: the summary, jobs, projects, education,
skill groups and certifications. Text is copied exactly as written, never paraphrased. That folder
is separate from `vault/bank`, so hand-written notes are never touched, and uploading the same
resume again replaces only its imported folder — the skills you attested there are kept. A scanned
or photographed PDF is a picture, not text, so it cannot be read — open it in Word or Google Docs,
type the text in, and save it as
`.docx`. Uploading is local: the file goes to the app on `127.0.0.1` and nowhere else.

Resume templates name their sections differently — Workday writes “Work Experience”, LinkedIn
“Experience”, Canva “Technical Proficiencies” — and the app reads those variants, along with PDF line
wraps and the usual bullet characters. The import screen always tells you what it found (how many
jobs, projects, schools, skill groups and certificates). If a section comes out wrong, save your
resume as a `.txt` file with the headings *Summary, Experience, Projects, Education, Skills,
Certifications*, keep the text under each one, and upload that: a plain text file cannot be misread
the way a two-column PDF layout can.

## Where your notes live

Your notes are Markdown, one file per project, job, certificate group, skill group and summary
variant, in `vault/bank/`. Tags and weights decide what gets picked; open the folder in Obsidian if
you like.

Contact details come from `profile.json`; the app creates it from your uploaded resume when the
file does not exist. To set it yourself, copy `profile.example.json` to `profile.json`.

Nothing here leaves the computer. `vault/` (your notes), `profile.json`, `out/` and the downloaded
model are git-ignored, so a clone of the repository has none of your personal data. A copy of the
folder itself is different: leave out `vault/`, `profile.json` and `out/` to keep your details out
of it, and `.venv/`, `node_modules/`, `ui/.next/` and `.models/` to keep the copy small — the
launcher rebuilds those on the next machine.

## Changing how it works

[DEVELOPING.md](DEVELOPING.md) covers the command line, the local API, the evaluation notes and
running the page with hot reload. You do not need any of it to use the app.
