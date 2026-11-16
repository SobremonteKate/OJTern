# Postings

Drop real job postings here as plain `.txt` (UTF-8), one file each. Use the
posting's own wording: cleaning is Phase 1's job, not yours.

- Name files so they sort: `001-cloud-intern.txt`, `002-soc-analyst.txt`, ...
- Aim for 8 to 15 postings mixed across cloud/devops, full stack, security,
  data/AI, IT support and admin/VA.
- Every posting needs a matching `tests/labels/<same-stem>.json`. Copy
  `tests/labels/_template.json` and fill it in by hand.
- Labels are yours: role type, `must` skill ids, `nice` skill ids. The tool
  must never invent labels. Missing labels show up as a warning, not a guess.
- `sample_cloud-devops-intern.pdf` in the project root is a candidate; paste
  its text into `001-cloud-devops-intern.txt` (PDF text extraction is not part
  of the dependency allowlist).
