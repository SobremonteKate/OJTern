# Resume tailor

Paste a job posting, get a one-page resume aimed at it — built only from notes you wrote yourself.

It runs entirely on your computer: no account, no cloud service, no AI API. Every number and skill
in the finished Word file is checked against your notes, and anything the posting asks for that your
notes cannot back up is listed as **missing** instead of being invented.

## Run it

- **Windows:** double-click **`Start Resume Tailor.bat`**.
- **macOS:** double-click **`Start Resume Tailor.command`** (the first time, right-click it and choose Open).
- **Linux:** run `bash start.sh`.

The first run installs what the app needs and downloads the language model once, so it needs
internet and takes a few minutes. After that it runs offline. A small window stays open while you
use the app — leave it there — and your browser opens at <http://127.0.0.1:8000>. Close the window
(or press Ctrl+C) when you are done.

You need two free programs: **Python 3.11 or newer** from <https://www.python.org/downloads/> and
**Node.js 18 or newer** from <https://nodejs.org> (choose the LTS version). On Windows, tick
**“Add Python to PATH”** during setup. The launcher installs the packages both need on first run.
LibreOffice is optional: it only adds the PDF copy and an exact page count (without it the resume is
still built, with a note that the page count is unchecked).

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
