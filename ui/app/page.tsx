"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

// Empty means "same origin": the built UI is served by the local Python app,
// so its requests go to /api/... on the same port. `npm run dev` sets
// NEXT_PUBLIC_API in .env.development so it can talk to uvicorn on 8000.
const API = process.env.NEXT_PUBLIC_API ?? "";
const STATUSES = ["saved", "applied", "oa_interview", "offer", "rejected"];
const STATUS_LABELS: Record<string, string> = {
  saved: "Saved",
  applied: "Applied",
  oa_interview: "Interview / test",
  offer: "Offer",
  rejected: "Rejected",
};
const ROLE_LABELS: Record<string, string> = {
  "cloud-devops": "Cloud & DevOps",
  fullstack: "Full-stack development",
  security: "Cybersecurity",
  "data-ai": "Data / AI",
  "it-support": "IT support",
  "admin-va": "Admin / virtual assistance",
  qa: "Software QA",
  mixed: "Mixed / unclear",
  default: "General technology",
};

type Skill = { id: string; name: string; importance: string; evidence: string };
type Missing = { id: string; name: string; evidence: string };
type Ranked = {
  id: string;
  type: string;
  title: string;
  score: number;
  features: Record<string, number>;
  matched_skills: string[];
  top_sentence: string;
  bullet_order?: number[];
  bullet_variants?: Record<string, string>;
  bullets?: string[];
};
type SkillPlan = {
  label: string;
  before: string[];
  items: string[];
  matched: string[];
  dropped: string[];
  cap: number;
};
type CertPlan = { id: string; label: string; items: string };
// The badge used to read "using your saved summary" for any failed check, which
// hid the difference between keeping the person's paragraph and falling back to
// it because a composed one could not be verified.
function summaryVerdict(checks: Analysis["summary_checks"]): string {
  const saved = (checks?.source ?? "").startsWith("base-summary");
  if (checks?.mode === "summary-note") {
    return checks.passed ? "your own paragraph, checked" : "your own paragraph, needs a look";
  }
  if (checks?.mode === "nothing") return "nothing to quote yet";
  if (checks && !checks.passed) {
    return saved ? "your own paragraph, needs a look" : "using your saved summary";
  }
  if (saved) return "from your saved summary";
  return "checked for this posting";
}

type Analysis = {
  skills: Skill[];
  tags: string[];
  role_type?: { label: string; margin: number; method: string };
  ranking?: Ranked[];
  bullet_choices?: Record<string, number[]>;
  summary?: string;
  summary_checks?: {
    passed: boolean;
    reasons?: string[];
    source?: string;
    mode?: string;
    dropped?: string[];
    notes?: string[];
  };
  coverage?: number;
  must_total?: number;
  must_covered?: number;
  missing_skills?: Missing[];
  skills_plan?: Record<string, SkillPlan>;
  certs_plan?: CertPlan[];
  provenance?: {
    summary: { text: string; source: Provenance }[];
    bank: Record<string, string>;
    skills: { id: string; label: string; items: string }[];
  };
  rephrase_candidates?: RephraseCandidate[];
};
type Application = {
  id: number;
  company: string;
  role: string;
  url: string | null;
  status: string;
  applied_at: string | null;
  follow_up_at: string | null;
  match_score: number | null;
  coverage: number | null;
  missing_skills: string[];
  has_docx: boolean;
  has_pdf: boolean;
  docx_url: string;
  pdf_url: string;
};
type Provenance = { kind: string; id?: string; ids?: string[]; label: string; note?: string };
type RephraseCandidate = {
  project_id: string;
  title: string;
  index: number;
  reason: string;
  similarity: number;
};
type AuditViolation = { kind: string; value: string; name?: string; context: string };
type Audit = {
  ok: boolean;
  violations: AuditViolation[];
  checked: { paragraphs?: number; numbers?: number; skills?: number };
};
type KeywordRow = {
  id: string;
  name: string;
  status: string;
  found: string | null;
  posting_term: string;
  evidence?: string;
  context?: string;
};
type Keywords = {
  coverage: number;
  covered: number;
  must_total: number;
  missing: string[];
  skills: KeywordRow[];
};
type AttestedEntry = { id: string; name: string; on: string; claim: string };
type ImportResult = {
  name: string;
  bank: string;
  counts: Record<string, number>;
  contact: Record<string, string>;
  profile_written: boolean;
  warnings: string[];
};
type ApplicationDetail = {
  application: Application;
  analysis: Analysis;
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new Error(
      "Can't reach the local app. Make sure the backend is running (see the “Not connected” note at the top), then try again.",
    );
  }
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) {
        detail = body.detail
          .map((item: { msg?: string; loc?: unknown[] }) =>
            item?.msg ? `${item.msg}` : JSON.stringify(item),
          )
          .join("; ");
      } else if (body.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

function matchPercent(score: number): number {
  return Math.max(0, Math.min(100, Math.round(score * 100)));
}

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? "");
      resolve(result.includes(",") ? result.slice(result.indexOf(",") + 1) : result);
    };
    reader.onerror = () => reject(new Error("That file could not be read."));
    reader.readAsDataURL(file);
  });
}

function describeCounts(counts: Record<string, number>): string {
  const parts: string[] = [];
  const add = (value: number | undefined, one: string, many: string) => {
    if (value) parts.push(`${value} ${value === 1 ? one : many}`);
  };
  add(counts.experience, "job", "jobs");
  add(counts.projects, "project", "projects");
  add(counts.education, "education entry", "education entries");
  add(counts.skills, "skill group", "skill groups");
  add(counts.certs, "certificate", "certificates");
  return parts.length ? `Found ${parts.join(" · ")}.` : "No sections were found.";
}

function Step({
  number,
  title,
  lead,
}: {
  number: string;
  title: string;
  lead?: string;
}) {
  return (
    <div className="step-head">
      <span className="step-num" aria-hidden="true">
        {number}
      </span>
      <div>
        <h2>{title}</h2>
        {lead && <p className="lead">{lead}</p>}
      </div>
    </div>
  );
}

export default function Home() {
  const [text, setText] = useState("");
  const [method, setMethod] = useState("blend");
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [edits, setEdits] = useState<Record<string, Record<string, string>>>({});
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pages, setPages] = useState<number | null>(null);
  const [applications, setApplications] = useState<Application[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [logOverride, setLogOverride] = useState(false);
  const [leaveSlack, setLeaveSlack] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [audit, setAudit] = useState<Audit | null>(null);
  const [keywords, setKeywords] = useState<Keywords | null>(null);
  const [online, setOnline] = useState(false);
  const [attested, setAttested] = useState<AttestedEntry[]>([]);
  const [claimDrafts, setClaimDrafts] = useState<Record<string, string>>({});
  const [phrase, setPhrase] = useState("");
  const [suggestions, setSuggestions] = useState<
    { id: string; name: string; score: number; reason: string }[]
  >([]);
  const [suggestNote, setSuggestNote] = useState("");
  const [imported, setImported] = useState<ImportResult | null>(null);
  const [importBusy, setImportBusy] = useState(false);
  const [importError, setImportError] = useState("");
  const [bankNotes, setBankNotes] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const resultsRef = useRef<HTMLElement | null>(null);
  const selectionRef = useRef<HTMLElement | null>(null);
  const buildRef = useRef<HTMLElement | null>(null);
  const postingRef = useRef<HTMLElement | null>(null);

  const loadApplications = useCallback(async () => {
    try {
      setApplications(await request<Application[]>("/api/applications"));
    } catch {
      /* the status pill already says whether the backend is up */
    }
  }, []);

  const loadAttested = useCallback(async (bank?: string) => {
    try {
      const query = bank ? `?bank=${encodeURIComponent(bank)}` : "";
      const result = await request<{ entries: AttestedEntry[] }>(`/api/attest${query}`);
      setAttested(result.entries);
    } catch {
      /* the panel stays empty while the backend is down */
    }
  }, []);

  useEffect(() => {
    try {
      const raw = window.localStorage.getItem("tailor.imported");
      if (raw) setImported(JSON.parse(raw) as ImportResult);
    } catch {
      /* a corrupt saved source is ignored; upload again */
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const check = () =>
      request<{ ok: boolean; bank_notes?: number }>("/api/health")
        .then((health) => {
          if (!cancelled) {
            setOnline(true);
            setBankNotes(health.bank_notes ?? null);
            loadApplications();
            loadAttested(imported?.bank);
          }
        })
        .catch(() => !cancelled && setOnline(false));
    check();
    const timer = window.setInterval(check, 5000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
    }, [loadApplications, loadAttested, imported?.bank]);

  const projects = (analysis?.ranking ?? []).filter((entry) => entry.type === "project");

  function bulletIndexes(project: Ranked): number[] {
    const ordered = analysis?.bullet_choices?.[project.id] ?? project.bullet_order ?? [];
    const usable = ordered.filter((index) => index >= 0 && index < (project.bullets?.length ?? 0));
    const fallback = (project.bullets ?? []).map((_, index) => index);
    return (usable.length ? usable : fallback).slice(0, 3);
  }

  function bulletValue(project: Ranked, index: number): string {
    return edits[project.id]?.[String(index)] ?? project.bullets?.[index] ?? "";
  }

  function setBullet(projectId: string, index: number, value: string) {
    setEdits((previous) => ({
      ...previous,
      [projectId]: { ...(previous[projectId] ?? {}), [String(index)]: value },
    }));
  }

  function toggle(projectId: string) {
    setSelected((previous) =>
      previous.includes(projectId)
        ? previous.filter((id) => id !== projectId)
        : [...previous, projectId],
    );
  }

  function move(projectId: string, direction: -1 | 1) {
    setSelected((previous) => {
      const index = previous.indexOf(projectId);
      const target = index + direction;
      if (index < 0 || target < 0 || target >= previous.length) return previous;
      const next = [...previous];
      [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  function changedEdits(): Record<string, Record<string, string>> {
    const payload: Record<string, Record<string, string>> = {};
    for (const [projectId, map] of Object.entries(edits)) {
      const project = projects.find((entry) => entry.id === projectId);
      for (const [index, value] of Object.entries(map)) {
        const original = project?.bullets?.[Number(index)] ?? "";
        const trimmed = value.trim();
        if (trimmed && trimmed !== original.trim()) {
          payload[projectId] = { ...(payload[projectId] ?? {}), [index]: trimmed };
        }
      }
    }
    return payload;
  }

  function scrollTo(ref: RefObject<HTMLElement | null>) {
    window.requestAnimationFrame(() =>
      ref.current?.scrollIntoView({ behavior: "smooth", block: "start" }),
    );
  }

  function startOver() {
    setText("");
    setAnalysis(null);
    setSelected([]);
    setEdits({});
    setCompany("");
    setRole("");
    setUrl("");
    setEditing(null);
    setPages(null);
    setWarnings([]);
    setAudit(null);
    setKeywords(null);
    setError("");
    setNotice("");
    setPhrase("");
    setSuggestions([]);
    setSuggestNote("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function importFile(file: File) {
    setImportBusy(true);
    setImportError("");
    setError("");
    setNotice("");
    try {
      const content_base64 = await fileToBase64(file);
      const result = await request<ImportResult>("/api/import", {
        method: "POST",
        body: JSON.stringify({ filename: file.name, content_base64 }),
      });
      setImported(result);
      window.localStorage.setItem("tailor.imported", JSON.stringify(result));
      setAnalysis(null);
      setSelected([]);
      setEdits({});
      setEditing(null);
      setAudit(null);
      setKeywords(null);
      setPages(null);
      setNotice("");
      scrollTo(postingRef);
    } catch (caught) {
      setImportError((caught as Error).message);
    } finally {
      setImportBusy(false);
    }
  }

  function useVaultNotes() {
    setImported(null);
    window.localStorage.removeItem("tailor.imported");
    setAnalysis(null);
    setSelected([]);
    setEdits({});
    setEditing(null);
    setAudit(null);
    setKeywords(null);
    setPages(null);
    setNotice("Switched to the notes in your vault. Analyze a posting to start again.");
  }

  async function analyzePosting() {
    const trimmed = text.trim();
    if (trimmed.length < 60) {
      setError("That posting looks very short. Paste the whole job ad — duties plus requirements.");
      return;
    }
    setBusy("analyze");
    setError("");
    setNotice("");
    setWarnings([]);
    setAudit(null);
    setKeywords(null);
    setPages(null);
    try {
      const result = await request<Analysis>("/api/analyze", {
        method: "POST",
        body: JSON.stringify({ text, method, bank: imported?.bank }),
      });
      setAnalysis(result);
      setSelected(
        (result.ranking ?? [])
          .filter((entry) => entry.type === "project")
          .slice(0, 4)
          .map((entry) => entry.id),
      );
      setEdits({});
      setEditing(null);
      scrollTo(resultsRef);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function attestSkills(skillIds: string[], claims?: Record<string, string>) {
    if (!skillIds.length) return;
    setBusy("attest");
    setError("");
    try {
      const result = await request<{
        added: { id: string; name: string }[];
        already: { id: string; name: string }[];
      }>("/api/attest", {
        method: "POST",
        body: JSON.stringify({ skills: skillIds, claims, bank: imported?.bank }),
      });
      const addedIds = new Set(result.added.map((item) => item.id));
      setAnalysis((previous) => {
        if (!previous) return previous;
        const total = previous.must_total ?? 0;
        const covered = Math.min(total, (previous.must_covered ?? 0) + addedIds.size);
        return {
          ...previous,
          missing_skills: (previous.missing_skills ?? []).filter(
            (skill) => !addedIds.has(skill.id),
          ),
          must_covered: covered,
          coverage: total ? covered / total : previous.coverage,
        };
      });
      await loadAttested(imported?.bank);
      const names = result.added.map((item) => item.name);
      setNotice(
        names.length
          ? `Added ${names.join(", ")} to your skills with today's date. Build the resume to include it, then press “Find my best projects” again to refresh the summary.`
          : "You had already added that skill.",
      );
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function findSkills() {
    const query = phrase.trim();
    if (query.length < 2) return;
    setBusy("suggest");
    setError("");
    setSuggestNote("");
    setSuggestions([]);
    try {
      const result = await request<{
        suggestions: { id: string; name: string; score: number; reason: string }[];
      }>("/api/attest/suggest", { method: "POST", body: JSON.stringify({ text: query }) });
      setSuggestions(result.suggestions);
      if (!result.suggestions.length) {
        setSuggestNote("No close match — try the usual name for the skill.");
      }
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function addSuggested(suggestion: { id: string; name: string }) {
    const wording = phrase.trim();
    await attestSkills([suggestion.id], { [suggestion.id]: wording });
    setSuggestions([]);
    setSuggestNote("");
    setPhrase("");
  }

  async function saveClaim(entry: AttestedEntry) {
    const draft = claimDrafts[entry.id] ?? entry.claim;
    setBusy(`claim-${entry.id}`);
    setError("");
    try {
      await request(`/api/attest/${encodeURIComponent(entry.id)}`, {
        method: "PATCH",
        body: JSON.stringify({ claim: draft, bank: imported?.bank }),
      });
      setClaimDrafts((previous) => {
        const next = { ...previous };
        delete next[entry.id];
        return next;
      });
      await loadAttested();
      setNotice(`Saved new wording for ${entry.name}.`);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function removeAttested(entry: AttestedEntry) {
    if (
      !window.confirm(
        `Remove ${entry.name}? Future resumes will stop mentioning it. This cannot be undone.`,
      )
    ) {
      return;
    }
    setBusy(`remove-${entry.id}`);
    setError("");
    try {
      const query = imported?.bank ? `?bank=${encodeURIComponent(imported.bank)}` : "";
      await request(`/api/attest/${encodeURIComponent(entry.id)}${query}`, { method: "DELETE" });
      setClaimDrafts((previous) => {
        const next = { ...previous };
        delete next[entry.id];
        return next;
      });
      await loadAttested();
      setNotice(`Removed ${entry.name}.`);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function build() {
    if (!analysis) return;
    if (!company.trim() || !role.trim()) {
      setError("Add the company and the job title first — they name the file and the application.");
      return;
    }
    if (!selected.length) {
      setError("Tick at least one project for the resume.");
      return;
    }
    setBusy("build");
    setError("");
    setNotice("");
    try {
      const body = { projects: selected, bullet_edits: changedEdits(), leave_slack: leaveSlack };
      const result = editing
        ? await request<{
            application: Application;
            pages: number | null;
            warnings?: string[];
            docx?: string;
            audit?: Audit;
            keywords?: Keywords;
          }>(`/api/applications/${editing}/build`, {
            method: "POST",
            body: JSON.stringify(body),
          })
        : await request<{
            application: Application;
            pages: number | null;
            warnings?: string[];
            docx?: string;
            audit?: Audit;
            keywords?: Keywords;
          }>("/api/apply", {
            method: "POST",
            body: JSON.stringify({
            text,
            method,
            bank: imported?.bank,
            company,
            role,
            url: url || null,
            ...body,
          }),
          });

      const fileName = result.docx ? result.docx.split(/[\\/]/).pop() : "";
      setPages(result.pages ?? null);
      setWarnings(result.warnings ?? []);
      setAudit(result.audit ?? null);
      setKeywords(result.keywords ?? null);
      setNotice(
        `${editing ? "Resume rebuilt" : "Resume built"}${
          result.pages ? ` — ${result.pages} page${result.pages > 1 ? "s" : ""}` : ""
        }${fileName ? `, saved as ${fileName}` : ""}.`,
      );

      if (logOverride) {
        const defaults = projects.slice(0, 4).map((entry) => entry.id);
        if (selected.join(",") !== defaults.join(",")) {
          try {
            const logged = await request<{ logged: number }>(
              `/api/applications/${result.application.id}/override`,
              { method: "POST", body: JSON.stringify({ action: "order", ids: selected }) },
            );
            setNotice(
              (previous) => `${previous} Noted ${logged.logged} preference(s) for ranking.`,
            );
          } catch {
            /* logging a preference is optional */
          }
        }
      }

      setEditing(result.application.id);
      await loadApplications();
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function startEditing(application: Application) {
    setBusy(`edit-${application.id}`);
    setError("");
    setNotice("");
    try {
      const detail = await request<ApplicationDetail>(`/api/applications/${application.id}`);
      setAnalysis(detail.analysis);
      setCompany(detail.application.company);
      setRole(detail.application.role);
      setUrl(detail.application.url ?? "");
      // Start from the ranked projects, not the last build's selection: that
      // selection is already trimmed, and starting from it trims it again.
      setSelected(
        (detail.analysis.ranking ?? [])
          .filter((entry) => entry.type === "project")
          .slice(0, 4)
          .map((entry) => entry.id),
      );
      const nextEdits: Record<string, Record<string, string>> = {};
      for (const entry of detail.analysis.ranking ?? []) {
        if (entry.bullet_variants) nextEdits[entry.id] = { ...entry.bullet_variants };
      }
      setEdits(nextEdits);
      setEditing(application.id);
      setPages(null);
      setAudit(null);
      setKeywords(null);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function updateStatus(application: Application, status: string) {
    setError("");
    try {
      const updated = await request<Application>(`/api/applications/${application.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setApplications((previous) =>
        previous.map((item) => (item.id === updated.id ? updated : item)),
      );
    } catch (caught) {
      setError((caught as Error).message);
    }
  }

  const musts = (analysis?.skills ?? []).filter((skill) => skill.importance === "must");
  const nices = (analysis?.skills ?? []).filter((skill) => skill.importance === "nice");
  const missingIds = new Set((analysis?.missing_skills ?? []).map((skill) => skill.id));
  const backedMusts = musts.filter((skill) => !missingIds.has(skill.id));
  const roleLabel = analysis?.role_type?.label
    ? (ROLE_LABELS[analysis.role_type.label] ?? analysis.role_type.label)
    : "unknown";
  const coveragePercent = Math.round((analysis?.coverage ?? 0) * 100);
  const currentApplication = applications.find((item) => item.id === editing) ?? null;
  const planEntries = Object.values(analysis?.skills_plan ?? {});

  return (
    <main className="shell">
      <header className="top">
        <div>
          <h1>Resume tailor</h1>
          <p className="tagline">
            One page, aimed at the job you want — built only from your own notes, on this computer.
          </p>
        </div>
        <span className={`status ${online ? "ok" : "off"}`} role="status">
          <span className="dot" />
          {online ? "Ready" : "Not connected"}
        </span>
      </header>

      {!online && (
        <section className="panel offline" aria-live="polite">
          <h2>Starting the app</h2>
          <p className="lead">
            The page is open, but the part that does the work is not running. Open two terminals
            in the <code>resume-tailor-starter</code> folder.
          </p>
          <p className="field">Terminal 1 — the engine</p>
          <pre>.venv/Scripts/python -m uvicorn api.main:app --host 127.0.0.1 --port 8000</pre>
          <p className="field">Terminal 2 — this page</p>
          <pre>cd ui &amp;&amp; npm run dev</pre>
          <p className="small muted">
            Then open <strong>http://127.0.0.1:3000</strong>. On macOS or Linux use{" "}
            <code>.venv/bin/python</code> instead. This page checks again every few seconds.
          </p>
        </section>
      )}

      <section className="panel">
        <Step
          number="1"
          title="Start with your resume"
          lead="Upload the resume you use today. It is read once, on this computer, and turned into notes the tailor can work from."
        />
        <div className="upload-row">
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt,.md"
            className="sr-only"
            tabIndex={-1}
            aria-hidden="true"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) importFile(file);
              event.target.value = "";
            }}
          />
          <button
            className="primary big"
            onClick={() => fileInputRef.current?.click()}
            disabled={importBusy || !online}
          >
            {importBusy
              ? "Reading your resume…"
              : imported
                ? "Upload a different resume"
                : "Upload my resume"}
          </button>
          <span className="small muted">
            PDF, Word .docx, .txt or .md · stays on this computer
          </span>
        </div>

        {importError && <div className="error">{importError}</div>}
        {notice && !analysis && <div className="success">{notice}</div>}

        {!imported && bankNotes === 0 && (
          <p className="small hint-text">
            There are no notes in the vault yet, so upload a resume before analyzing a posting.
          </p>
        )}
        {!imported && bankNotes !== null && bankNotes > 0 && (
          <p className="small muted">
            You already have {bankNotes} notes in your vault, so this step is optional — paste the
            posting below to start.
          </p>
        )}

        {imported && (
          <div className="success" aria-live="polite">
            <strong>Using {imported.name || "your uploaded resume"}.</strong>{" "}
            {describeCounts(imported.counts)}
            <div className="small" style={{ marginTop: 6 }}>
              {imported.profile_written
                ? "Contact details were saved to profile.json from the resume header."
                : "Your existing contact details in profile.json were kept."}
            </div>
            {imported.warnings.map((warning) => (
              <div className="small" key={warning}>
                {warning}
              </div>
            ))}
            <div className="actions" style={{ marginTop: 10 }}>
              <button onClick={() => scrollTo(postingRef)}>Continue to the posting</button>
              {bankNotes !== 0 && (
                <button className="link" onClick={useVaultNotes}>
                  Use the notes already in my vault instead
                </button>
              )}
            </div>
          </div>
        )}

        <details className="more">
          <summary>Where does my resume go?</summary>
          <p className="small muted">
            Each upload becomes its own folder under <code>vault/bank-imported/</code>. Your
            hand-written <code>vault/bank</code> is never changed, and nothing is sent anywhere.
            A PDF is read directly when it contains text. A scanned or photographed resume is a
            picture, so there is nothing to read: open it in Word or Google Docs, type the text
            in, and save it as .docx.
          </p>
        </details>
      </section>

      <section className="panel" ref={postingRef}>
        <Step
          number="2"
          title="Paste the job posting"
          lead="Open the job ad, select everything (Ctrl+A), copy it, and paste it here."
        />
        <label className="sr-only" htmlFor="posting">
          The job posting
        </label>
        <textarea
          id="posting"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Paste the whole posting here — the duties and the requirements."
        />
        <div className="actions">
          <button
            className="primary big"
            onClick={analyzePosting}
            disabled={busy !== null || !text.trim()}
          >
            {busy === "analyze" ? "Reading the posting…" : "Find my best projects"}
          </button>
          <span className="small muted">
            Takes a few seconds. No internet, no account, nothing leaves this computer.
          </span>
        </div>
        {analysis && (
          <button className="link" onClick={startOver}>
            Start over with a different posting
          </button>
        )}
        <details className="more">
          <summary>Advanced: how the job type is detected</summary>
          <p className="small muted">
            The default uses both the skill dictionary and the local language model. Switch it
            only if the detected role looks wrong.
          </p>
          <label className="field" htmlFor="method">
            Detection method
          </label>
          <select
            id="method"
            value={method}
            onChange={(event) => setMethod(event.target.value)}
            style={{ maxWidth: 320 }}
          >
            <option value="blend">Dictionary + language model (recommended)</option>
            <option value="lexicon">Dictionary only</option>
            <option value="embedding">Language model only</option>
          </select>
        </details>
        {error && !analysis && <div className="error">{error}</div>}
      </section>

      {analysis && (
        <>
          <section className="panel" ref={resultsRef}>
            <Step
              number="3"
              title="What this job asks for"
              lead="We compare the posting with your project notes. Nothing is invented — every skill below is either backed by a note or listed as missing."
            />
            <div className="scorecard">
              <div className="stat">
                <span className="stat-value">
                  {analysis.must_covered ?? 0}
                  <span className="stat-of"> / {analysis.must_total ?? 0}</span>
                </span>
                <span className="stat-label">required skills your notes back up</span>
              </div>
              <div className="stat">
                <span className="stat-value">{coveragePercent}%</span>
                <span className="stat-label">of the must-haves covered</span>
              </div>
              <div className="stat">
                <span className="stat-value small-value">{roleLabel}</span>
                <span className="stat-label">job type detected</span>
              </div>
            </div>
            <div className="bar" aria-hidden="true">
              <span style={{ width: `${coveragePercent}%` }} />
            </div>

            <div className="grid two" style={{ marginTop: 18 }}>
              <div>
                <div className="field">You can back these up</div>
                {backedMusts.map((skill) => (
                  <div key={skill.id} className="skill-row">
                    <span className="chip">{skill.name}</span>{" "}
                    <span className="small muted">{skill.evidence}</span>
                  </div>
                ))}
                {!backedMusts.length && (
                  <div className="small muted">
                    {musts.length
                      ? "None of the must-haves yet — add the ones you really have below."
                      : "none detected"}
                  </div>
                )}
              </div>
              <div>
                <div className="field">Nice to have</div>
                {nices.map((skill) => (
                  <div key={skill.id} className="skill-row">
                    <span className="chip muted">{skill.name}</span>{" "}
                    <span className="small muted">{skill.evidence}</span>
                  </div>
                ))}
                {!nices.length && <div className="small muted">none detected</div>}
              </div>
            </div>

            <div className="subsection">
              <div className="field">Not in your notes yet</div>
              <p className="small muted" style={{ marginTop: 0 }}>
                These stay off the resume until you add them. Adding one records it with today's
                date as your own claim, so every later resume can cite it.
              </p>
              {(analysis.missing_skills ?? []).map((skill) => (
                <div key={skill.id} className="missing-row">
                  <span className="chip warn">{skill.name}</span>
                  <span className="small muted missing-why">{skill.evidence}</span>
                  <button
                    className="link"
                    onClick={() => attestSkills([skill.id])}
                    disabled={busy !== null || !online}
                  >
                    I have this — add it
                  </button>
                </div>
              ))}
              {(analysis.missing_skills ?? []).length > 0 ? (
                <div className="actions">
                  <button
                    onClick={() =>
                      attestSkills((analysis.missing_skills ?? []).map((skill) => skill.id))
                    }
                    disabled={busy !== null || !online}
                  >
                    Add all {(analysis.missing_skills ?? []).length} — I have them
                  </button>
                </div>
              ) : (
                <div className="small muted">Nothing missing from the must-haves. </div>
              )}
            </div>

            <div className="subsection">
              <div className="field">A skill in your own words</div>
              <div className="actions" style={{ marginTop: 0 }}>
                <label className="sr-only" htmlFor="phrase">
                  Skill in your own words
                </label>
                <input
                  id="phrase"
                  value={phrase}
                  onChange={(event) => setPhrase(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") findSkills();
                  }}
                  placeholder="e.g. Linux server administration"
                  style={{ maxWidth: 340 }}
                />
                <button onClick={findSkills} disabled={busy !== null || phrase.trim().length < 2}>
                  Find it
                </button>
              </div>
              {suggestions.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <div className="small muted" style={{ marginBottom: 6 }}>
                    Closest matches — pick one to add it. Nothing is added until you do.
                  </div>
                  {suggestions.map((suggestion) => (
                    <div key={suggestion.id} className="suggestion-row">
                      <button
                        className="chip"
                        onClick={() => addSuggested(suggestion)}
                        disabled={busy !== null}
                      >
                        Add {suggestion.name}
                      </button>
                      <span className="small muted">{suggestion.reason}</span>
                    </div>
                  ))}
                </div>
              )}
              {suggestNote && <div className="small muted">{suggestNote}</div>}
            </div>

            {analysis.summary && (
              <div className="subsection">
                <div className="field">
                  Summary paragraph
                  <span className={`badge ${analysis.summary_checks?.passed ? "" : "fail"}`}>
                    {summaryVerdict(analysis.summary_checks)}
                  </span>
                </div>
                <p className="summary-text">
                  {(analysis.provenance?.summary?.length
                    ? analysis.provenance.summary
                    : [
                        {
                          text: analysis.summary,
                          source: { kind: "summary", label: "summary" } as Provenance,
                        },
                      ]
                  ).map((segment, index) => (
                    <span
                      key={`${index}-${segment.text.slice(0, 12)}`}
                      className="prov"
                      data-source={segment.source?.label ?? "unknown source"}
                      title={segment.source?.label ?? "unknown source"}
                    >
                      {segment.text}{" "}
                    </span>
                  ))}
                </p>
                {analysis.summary_checks?.mode === "summary-note" ? (
                  <p className="small muted">
                    This is your own paragraph, kept as written. The tool only replaces a summary
                    when one of your notes proves a fit for this posting; here it could not, and a
                    list of skill names would read worse than what you already wrote.
                  </p>
                ) : (analysis.summary_checks?.source ?? "").startsWith("base-summary") ? (
                  <p className="small muted">
                    This is the summary from your own notes. The tool only rewrites a summary when
                    it can prove each sentence from a facts note.
                  </p>
                ) : (
                  <p className="small muted">
                    This is put together fresh for each posting: your target role, one true
                    sentence from your notes, and the skills this job asks for that you can back
                    up. Hover a dotted phrase to see where it came from.
                  </p>
                )}
                {(analysis.summary_checks?.dropped ?? []).length > 0 && (
                  <p className="small muted">
                    Left out to keep the paragraph short:{" "}
                    {(analysis.summary_checks?.dropped ?? []).join(", ")}.
                  </p>
                )}
                {!analysis.summary_checks?.passed &&
                  (analysis.summary_checks?.reasons ?? []).length > 0 && (
                    <div className="small muted">
                      This paragraph says something your notes do not back up:
                    </div>
                  )}
                {!analysis.summary_checks?.passed &&
                  (analysis.summary_checks?.reasons ?? []).map((reason) => (
                    <div className="small" key={reason} style={{ color: "var(--danger)" }}>
                      {reason}
                    </div>
                  ))}
                {(analysis.summary_checks?.notes ?? []).map((note) => (
                  <div className="small muted" key={note}>
                    Note: {note}.
                  </div>
                ))}
                {(analysis.provenance?.summary ?? []).length > 1 && (
                  <details className="more">
                    <summary>Where each sentence comes from</summary>
                    <ul className="small muted" style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                      {(analysis.provenance?.summary ?? []).map((segment, index) => (
                        <li key={`source-${index}`}>
                          “{segment.text.trim().slice(0, 90)}
                          {segment.text.trim().length > 90 ? "…" : ""}” —{" "}
                          {segment.source?.label ?? "unknown source"}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            )}

            {planEntries.length > 0 && (
              <div className="subsection">
                <div className="field">Skills lines in your resume</div>
                {planEntries.map((group) => (
                  <div key={group.label} className="small" style={{ marginBottom: 6 }}>
                    <strong>{group.label}:</strong>{" "}
                    <span className="muted">{group.items.join(", ")}</span>
                  </div>
                ))}
                <p className="small muted" style={{ marginBottom: 0 }}>
                  Ordered for this posting, at most {planEntries[0]?.cap ?? 7} per line. Items are
                  only moved or dropped — your notes are never edited.
                </p>
              </div>
            )}

            {analysis.certs_plan && (
              <div className="subsection">
                <div className="field">Certificates in your resume</div>
                {analysis.certs_plan.length > 0 ? (
                  analysis.certs_plan.map((group) => (
                    <div key={group.id} className="small" style={{ marginBottom: 6 }}>
                      <strong>{group.label}</strong>
                      {group.items && (
                        <>
                          : <span className="muted">{group.items}</span>
                        </>
                      )}
                    </div>
                  ))
                ) : (
                  <div className="small muted">
                    No certificate note matches this posting, so the section will not print.
                  </div>
                )}
                {analysis.certs_plan.length > 0 && (
                  <p className="small muted" style={{ marginBottom: 0 }}>
                    In the order they will print. A build that fills the page can drop the last
                    certificate group to fit.
                  </p>
                )}
              </div>
            )}

            <details className="more">
              <summary>Advanced: how the posting was read</summary>
              <p className="small muted">
                Job type <strong>{roleLabel}</strong> (machine label {" "}
                {analysis.role_type?.label ?? "unknown"}), confidence margin{" "}
                {(analysis.role_type?.margin ?? 0).toFixed(2)}, method{" "}
                {analysis.role_type?.method ?? "n/a"}.
              </p>
              <p className="small muted">
                Tags found: {analysis.tags.length ? analysis.tags.join(", ") : "none"}.
              </p>
              {analysis.provenance?.bank && (
                <p className="small muted">
                  Notes used: {Object.keys(analysis.provenance.bank).length}.
                </p>
              )}
            </details>
          </section>

          <section className="panel" ref={selectionRef}>
            <Step
              number="4"
              title="Choose what goes on the resume"
              lead="The top four are ticked for you. Use the arrows to change the order — the resume follows it."
            />
            {projects.map((project) => {
              const isSelected = selected.includes(project.id);
              return (
                <div className={`project ${isSelected ? "" : "off"}`} key={project.id}>
                  <div className="project-head">
                    <label className="checkline" style={{ margin: 0 }}>
                      <input
                        type="checkbox"
                        checked={isSelected}
                        onChange={() => toggle(project.id)}
                      />
                      <strong>{project.title}</strong>
                    </label>
                    <span className={`match ${matchPercent(project.score) >= 60 ? "strong" : ""}`}>
                      {matchPercent(project.score)}% match
                    </span>
                  </div>
                  <div className="chips" style={{ marginTop: 8 }}>
                    {project.matched_skills.length ? (
                      project.matched_skills.map((skill) => (
                        <span className="chip" key={skill}>
                          {skill}
                        </span>
                      ))
                    ) : (
                      <span className="chip muted">no matching dictionary skills</span>
                    )}
                  </div>
                  {project.top_sentence && (
                    <div className="quote">“{project.top_sentence}”</div>
                  )}
                  {isSelected && (
                    <div className="bullets">
                      <div className="field">Wording — edit anything (this copy only)</div>
                      {bulletIndexes(project).map((index) => {
                        const candidate = (analysis.rephrase_candidates ?? []).find(
                          (item) => item.project_id === project.id && item.index === index,
                        );
                        const source = analysis.provenance?.bank?.[project.id];
                        return (
                          <div key={index}>
                            <textarea
                              className="bullet"
                              rows={2}
                              aria-label={`${project.title} bullet ${index + 1}`}
                              value={bulletValue(project, index)}
                              onChange={(event) => setBullet(project.id, index, event.target.value)}
                            />
                            <div className="bullet-meta">
                              {source && (
                                <span className="prov" data-source={source} title={source}>
                                  from your note
                                </span>
                              )}
                              {candidate && (
                                <span className="small hint-text" title={candidate.reason}>
                                  Worth a look: {candidate.reason}
                                </span>
                              )}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                  {isSelected && (
                    <div className="actions" style={{ marginTop: 8 }}>
                      <button
                        className="icon"
                        onClick={() => move(project.id, -1)}
                        disabled={selected.indexOf(project.id) <= 0}
                        title="Move up in the resume"
                        aria-label={`Move ${project.title} up`}
                      >
                        ↑ Up
                      </button>
                      <button
                        className="icon"
                        onClick={() => move(project.id, 1)}
                        disabled={selected.indexOf(project.id) === selected.length - 1}
                        title="Move down in the resume"
                        aria-label={`Move ${project.title} down`}
                      >
                        ↓ Down
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </section>

          <section className="panel" ref={buildRef}>
            <Step
              number="5"
              title="Build the resume"
              lead="Name it, then build. You get a Word file and a PDF, checked line by line against your notes."
            />
            <div className="grid three">
              <label className="field">
                Company
                <input
                  value={company}
                  onChange={(event) => setCompany(event.target.value)}
                  placeholder="e.g. Northstar"
                />
              </label>
              <label className="field">
                Job title
                <input
                  value={role}
                  onChange={(event) => setRole(event.target.value)}
                  placeholder="e.g. IT Support Intern"
                />
              </label>
              <label className="field">
                Posting link (optional)
                <input
                  value={url}
                  onChange={(event) => setUrl(event.target.value)}
                  placeholder="https://…"
                />
              </label>
            </div>
            <div className="actions">
              <button className="primary big" onClick={build} disabled={busy !== null}>
                {busy === "build"
                  ? "Building…"
                  : editing
                    ? "Save changes and rebuild"
                    : "Build my resume"}
              </button>
              {editing && (
                <button
                  onClick={() => {
                    setEditing(null);
                    setNotice("");
                    setPages(null);
                    setAudit(null);
                    setKeywords(null);
                    setWarnings([]);
                  }}
                >
                  Start a new one
                </button>
              )}
            </div>

            <label className="checkline">
              <input
                type="checkbox"
                checked={leaveSlack}
                onChange={(event) => setLeaveSlack(event.target.checked)}
              />
              Leave a little space at the bottom (safer if Word adds a line)
            </label>

            {notice && (
              <div className="success" aria-live="polite">
                <strong>{notice}</strong>
                {editing && currentApplication && (
                  <div className="downloads">
                    {currentApplication.has_docx ? (
                      <a
                        className="button primary"
                        href={`${API}${currentApplication.docx_url}`}
                        download
                      >
                        Download Word file
                      </a>
                    ) : (
                      <span className="button disabled">Word file not found</span>
                    )}
                    {currentApplication.has_pdf ? (
                      <a className="button" href={`${API}${currentApplication.pdf_url}`} download>
                        Download PDF
                      </a>
                    ) : (
                      <span className="button disabled">No PDF (LibreOffice not installed)</span>
                    )}
                  </div>
                )}
                {editing && (
                  <p className="small muted" style={{ marginBottom: 0 }}>
                    Files are also in <code>out/applications</code> inside the project folder.
                  </p>
                )}
              </div>
            )}

            {warnings.length > 0 && (
              <div className="warnbox">
                <strong>Worth checking:</strong>
                <ul>
                  {warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>
            )}

            {keywords && keywords.must_total > 0 && (
              <div className="subsection">
                <div className="field">
                  Required skills that reached the resume — {keywords.covered}/
                  {keywords.must_total} ({Math.round(keywords.coverage * 100)}%)
                </div>
                <div className="chips">
                  {keywords.skills.map((row) => (
                    <span
                      key={row.id}
                      className={`chip ${row.status === "missing" ? "warn" : row.status === "renamed" ? "muted" : ""}`}
                      title={
                        row.status === "renamed"
                          ? `The posting says “${row.posting_term}”; your resume says “${row.found}”`
                          : row.status === "missing"
                            ? row.evidence
                            : row.context
                      }
                    >
                      {row.name}
                      {row.status === "renamed" && row.found ? ` (as “${row.found}”)` : ""}
                      {row.status === "missing" ? " · missing" : ""}
                    </span>
                  ))}
                </div>
                <p className="small muted">
                  A check only — this never adds a skill to your resume.
                </p>
              </div>
            )}

            {audit &&
              (audit.ok ? (
                <div className="success">
                  <strong>Checked and clean.</strong> Every number and skill in the file traces
                  back to one of your notes ({audit.checked.numbers ?? 0} numbers,{" "}
                  {audit.checked.skills ?? 0} skill mentions).
                </div>
              ) : (
                <div className="warnbox">
                  <strong>
                    {audit.violations.length} line(s) could not be traced to your notes:
                  </strong>
                  <ul>
                    {audit.violations.map((violation) => (
                      <li key={`${violation.kind}-${violation.value}-${violation.context}`}>
                        {violation.kind} “{violation.name ?? violation.value}”
                        {violation.context ? ` — “${violation.context}”` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              ))}

            <details className="more">
              <summary>Advanced: help the ranking learn</summary>
              <label className="checkline">
                <input
                  type="checkbox"
                  checked={logOverride}
                  onChange={(event) => setLogOverride(event.target.checked)}
                />
                Save my project choices as a correction, so ranking improves over time
              </label>
            </details>

            {error && <div className="error">{error}</div>}
          </section>
        </>
      )}

      <section className="panel">
        <h2>Your applications</h2>
        <p className="lead">
          Every build is saved here. Change the status as you hear back; the dates are for you.
        </p>
        {applications.length === 0 ? (
          <div className="empty">
            Nothing yet. Build a resume above and it will appear here with its files.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>Company / role</th>
                  <th>Status</th>
                  <th>Score</th>
                  <th>Applied</th>
                  <th>Follow up</th>
                  <th>Files</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {applications.map((application) => (
                  <tr key={application.id}>
                    <td className="score">{application.id}</td>
                    <td>
                      <strong>{application.company}</strong>
                      <div className="small muted">{application.role}</div>
                    </td>
                    <td>
                      <label className="sr-only" htmlFor={`status-${application.id}`}>
                        Status for {application.company}
                      </label>
                      <select
                        id={`status-${application.id}`}
                        value={application.status}
                        onChange={(event) => updateStatus(application, event.target.value)}
                      >
                        {STATUSES.map((status) => (
                          <option key={status} value={status}>
                            {STATUS_LABELS[status]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="score">
                      {application.coverage !== null
                        ? `${Math.round(application.coverage * 100)}%`
                        : "—"}
                    </td>
                    <td className="score">{application.applied_at ?? "—"}</td>
                    <td className="score">{application.follow_up_at ?? "—"}</td>
                    <td className="small">
                      {application.has_docx ? (
                        <a href={`${API}${application.docx_url}`}>Word</a>
                      ) : (
                        <span className="muted">—</span>
                      )}{" "}
                      ·{" "}
                      {application.has_pdf ? (
                        <a href={`${API}${application.pdf_url}`}>PDF</a>
                      ) : (
                        <span className="muted">—</span>
                      )}
                    </td>
                    <td>
                      <button
                        onClick={() => startEditing(application)}
                        disabled={busy !== null}
                      >
                        {busy === `edit-${application.id}` ? "Opening…" : "Open"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="panel">
        <h2>Skills you've added yourself</h2>
        <p className="lead">
          Anything you told the tool you have, newest first. Fix the wording, or remove it and no
          future resume will mention it.
        </p>
        {attested.length === 0 ? (
          <div className="empty">
            Nothing yet. Missing skills can be added from step 2 whenever you actually have them.
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Added</th>
                  <th>Skill</th>
                  <th>Your wording</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {attested.map((entry) => {
                  const draft = claimDrafts[entry.id] ?? entry.claim;
                  return (
                    <tr key={entry.id}>
                      <td className="score">{entry.on || "—"}</td>
                      <td>
                        <strong>{entry.name}</strong>
                      </td>
                      <td>
                        <label className="sr-only" htmlFor={`claim-${entry.id}`}>
                          Wording for {entry.name}
                        </label>
                        <input
                          id={`claim-${entry.id}`}
                          value={draft}
                          placeholder="(no wording saved)"
                          onChange={(event) =>
                            setClaimDrafts((previous) => ({
                              ...previous,
                              [entry.id]: event.target.value,
                            }))
                          }
                        />
                      </td>
                      <td className="row-actions">
                        <button
                          onClick={() => saveClaim(entry)}
                          disabled={busy !== null || draft === entry.claim}
                        >
                          {busy === `claim-${entry.id}` ? "Saving…" : "Save"}
                        </button>{" "}
                        <button
                          onClick={() => removeAttested(entry)}
                          disabled={busy !== null}
                        >
                          {busy === `remove-${entry.id}` ? "Removing…" : "Remove"}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <footer className="foot">
        Everything runs on this computer. No account, no cloud, no internet needed.
      </footer>
    </main>
  );
}
