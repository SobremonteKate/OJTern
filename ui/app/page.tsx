"use client";

import { useCallback, useEffect, useState } from "react";

const API = process.env.NEXT_PUBLIC_API ?? "http://127.0.0.1:8000";
const STATUSES = ["saved", "applied", "oa_interview", "offer", "rejected"];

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
type Analysis = {
  skills: Skill[];
  tags: string[];
  role_type?: { label: string; margin: number; method: string };
  ranking?: Ranked[];
  bullet_choices?: Record<string, number[]>;
  summary?: string;
  summary_checks?: { passed: boolean; reasons?: string[]; source?: string };
  coverage?: number;
  must_total?: number;
  must_covered?: number;
  missing_skills?: Missing[];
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
type ApplicationDetail = {
  application: Application;
  analysis: Analysis;
  selection: { projects?: { id: string }[] };
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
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

  const loadApplications = useCallback(async () => {
    try {
      setApplications(await request<Application[]>("/api/applications"));
    } catch {
      /* the health dot already says whether the API is up */
    }
  }, []);

  const loadAttested = useCallback(async () => {
    try {
      const result = await request<{ entries: AttestedEntry[] }>("/api/attest");
      setAttested(result.entries);
    } catch {
      /* the panel stays empty while the API is down */
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    request<{ ok: boolean }>("/api/health")
      .then(() => !cancelled && setOnline(true))
      .catch(() => !cancelled && setOnline(false));
    loadApplications();
    loadAttested();
    return () => {
      cancelled = true;
    };
  }, [loadApplications, loadAttested]);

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

  async function analyzePosting() {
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
        body: JSON.stringify({ text, method }),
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
      }>("/api/attest", { method: "POST", body: JSON.stringify({ skills: skillIds, claims }) });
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
      await loadAttested();
      const names = result.added.map((item) => item.name);
      setNotice(
        names.length
          ? `Added ${names.join(", ")} to your bank with today's date. Rebuild to show them in the PDF; Analyze again to refresh the summary.`
          : "Those skills were already in your bank.",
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
        setSuggestNote("No close dictionary entry — try the standard skill name.");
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
        body: JSON.stringify({ claim: draft }),
      });
      setClaimDrafts((previous) => {
        const next = { ...previous };
        delete next[entry.id];
        return next;
      });
      await loadAttested();
      setNotice(`Updated the wording for ${entry.name}.`);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function removeAttested(entry: AttestedEntry) {
    if (!window.confirm(`Remove ${entry.name} from your bank? Future resumes will stop citing it.`)) {
      return;
    }
    setBusy(`remove-${entry.id}`);
    setError("");
    try {
      await request(`/api/attest/${encodeURIComponent(entry.id)}`, { method: "DELETE" });
      setClaimDrafts((previous) => {
        const next = { ...previous };
        delete next[entry.id];
        return next;
      });
      await loadAttested();
      setNotice(`Removed ${entry.name} from your bank.`);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function build() {
    if (!analysis) return;
    if (!company.trim() || !role.trim()) {
      setError("Company and role are required before building.");
      return;
    }
    if (!selected.length) {
      setError("Pick at least one project.");
      return;
    }
    setBusy("build");
    setError("");
    setNotice("");
    try {
      const body = { projects: selected, bullet_edits: changedEdits(), leave_slack: leaveSlack };
      const result = editing
        ? await request<{ application: Application; pages: number | null; warnings?: string[]; docx?: string; audit?: Audit; keywords?: Keywords }>(
            `/api/applications/${editing}/build`,
            { method: "POST", body: JSON.stringify(body) },
          )
        : await request<{ application: Application; pages: number | null; warnings?: string[]; docx?: string; audit?: Audit; keywords?: Keywords }>(
            "/api/apply",
            {
              method: "POST",
              body: JSON.stringify({ text, method, company, role, url: url || null, ...body }),
            },
          );

      const pageText = result.pages ? ` — ${result.pages} page${result.pages > 1 ? "s" : ""}` : "";
      const fileName = result.docx ? result.docx.split(/[\\/]/).pop() : "";
      setPages(result.pages ?? null);
      setWarnings(result.warnings ?? []);
      setAudit(result.audit ?? null);
      setKeywords(result.keywords ?? null);
      setNotice(
        `Application #${result.application.id} ${editing ? "rebuilt" : "saved"}${pageText}` +
          (fileName ? ` as ${fileName}` : "") +
          ".",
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
              (previous) => `${previous} Logged ${logged.logged} preference pair(s) for tuning.`,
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
      setSelected(
        (detail.selection.projects ?? []).map((project) => project.id).filter(Boolean).length
          ? (detail.selection.projects ?? []).map((project) => project.id)
          : (detail.analysis.ranking ?? [])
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
  const coveragePercent = Math.round((analysis?.coverage ?? 0) * 100);
  const currentApplication = applications.find((item) => item.id === editing) ?? null;

  return (
    <main className="shell">
      <header className="top">
        <div>
          <h1>Resume tailor</h1>
          <div className="tagline">
            Offline · CPU only · every claim traces back to your bank
          </div>
        </div>
        <div className="tagline">
          <span className={`dot ${online ? "on" : ""}`} />
          {online ? "API connected" : "API offline — start uvicorn on port 8000"}
        </div>
      </header>

      <section className="panel">
        <h2>1 · The posting</h2>
        <label className="field" htmlFor="posting">
          Paste the whole posting. Requirements and “preferred” sections are read literally.
        </label>
        <textarea
          id="posting"
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder="Paste the job posting here…"
        />
        <div className="actions">
          <button
            className="primary"
            onClick={analyzePosting}
            disabled={busy !== null || text.trim().length < 60}
          >
            {busy === "analyze" ? "Analyzing…" : "Analyze posting"}
          </button>
          <label className="field" style={{ margin: 0, minWidth: 170 }}>
            Role typing
            <select value={method} onChange={(event) => setMethod(event.target.value)}>
              <option value="blend">lexicon + embedding (blend)</option>
              <option value="lexicon">lexicon only</option>
              <option value="embedding">embedding only</option>
            </select>
          </label>
        </div>
        {error && <div className="error">{error}</div>}
      </section>

      {analysis && (
        <>
          <section className="panel">
            <h2>2 · What the posting asks for</h2>
            <div className="actions" style={{ marginTop: 0, justifyContent: "space-between" }}>
              <div>
                <strong>{analysis.role_type?.label ?? "unknown role"}</strong>{" "}
                <span className="muted small">
                  margin {analysis.role_type?.margin?.toFixed(2)} · {analysis.role_type?.method}
                </span>
              </div>
              <span className="small muted">
                {analysis.must_covered}/{analysis.must_total} must-haves backed by the bank
              </span>
            </div>
            <div className="bar">
              <span style={{ width: `${coveragePercent}%` }} />
            </div>
            <div className="small muted">{coveragePercent}% coverage of must-haves</div>

            <div className="grid two" style={{ marginTop: 16 }}>
              <div>
                <div className="field">Must have</div>
                {musts.map((skill) => (
                  <div key={skill.id} style={{ marginBottom: 8 }}>
                    <span className="chip">{skill.name}</span>{" "}
                    <span className="small muted">{skill.evidence}</span>
                  </div>
                ))}
                {!musts.length && <div className="small muted">none detected</div>}
              </div>
              <div>
                <div className="field">Nice to have</div>
                {nices.map((skill) => (
                  <div key={skill.id} style={{ marginBottom: 8 }}>
                    <span className="chip muted">{skill.name}</span>{" "}
                    <span className="small muted">{skill.evidence}</span>
                  </div>
                ))}
                {!nices.length && <div className="small muted">none detected</div>}
              </div>
            </div>

            <div style={{ marginTop: 18 }}>
              <div className="field">Missing — no bank note can back these up</div>
              {(analysis.missing_skills ?? []).map((skill) => (
                <div
                  key={skill.id}
                  style={{ marginBottom: 8, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}
                >
                  <span className="chip warn">{skill.name}</span>{" "}
                  <span className="small muted" style={{ flex: "1 1 220px" }}>
                    {skill.evidence}
                  </span>
                  <button
                    className="link"
                    onClick={() => attestSkills([skill.id])}
                    disabled={busy !== null || !online}
                  >
                    I have this — add to my bank
                  </button>
                </div>
              ))}
              {(analysis.missing_skills ?? []).length > 0 && (
                <div className="actions">
                  <button
                    onClick={() => attestSkills((analysis.missing_skills ?? []).map((skill) => skill.id))}
                    disabled={busy !== null || !online}
                  >
                    Add all {(analysis.missing_skills ?? []).length} to my bank
                  </button>
                  <span className="small muted">
                    Recorded with today's date as your own claim; every later resume can cite it.
                  </span>
                </div>
              )}
              {!(analysis.missing_skills ?? []).length && (
                <div className="small muted">Nothing missing from the must-haves.</div>
              )}
            </div>

            <div style={{ marginTop: 16, borderTop: "1px solid var(--line)", paddingTop: 14 }}>
              <div className="field">Or add a skill in your own words</div>
              <div className="actions" style={{ marginTop: 0 }}>
                <input
                  value={phrase}
                  onChange={(event) => setPhrase(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") findSkills();
                  }}
                  placeholder="e.g. Linux server administration"
                  style={{ maxWidth: 340 }}
                />
                <button onClick={findSkills} disabled={busy !== null || phrase.trim().length < 2}>
                  Find
                </button>
              </div>
              {suggestions.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  {suggestions.map((suggestion) => (
                    <div
                      key={suggestion.id}
                      style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap", marginBottom: 6 }}
                    >
                      <button
                        className="chip"
                        onClick={() => addSuggested(suggestion)}
                        disabled={busy !== null}
                      >
                        Add {suggestion.name}
                      </button>
                      <span className="small muted">
                        {suggestion.id} · {suggestion.score.toFixed(2)} · {suggestion.reason}
                      </span>
                    </div>
                  ))}
                  <div className="small muted">Nothing is added until you pick one.</div>
                </div>
              )}
              {suggestNote && <div className="small muted">{suggestNote}</div>}
            </div>

            {(analysis.provenance?.skills ?? []).length > 0 && (
              <div style={{ marginTop: 18 }}>
                <div className="field">Skills lines in the PDF</div>
                {(analysis.provenance?.skills ?? []).map((group) => (
                  <div key={group.id} className="small" style={{ marginBottom: 4 }}>
                    <span
                      className="prov"
                      data-source={analysis.provenance?.bank?.[group.id] ?? group.id}
                    >
                      {group.label}
                    </span>
                    <span className="muted"> — {group.items}</span>
                  </div>
                ))}
              </div>
            )}

            {analysis.summary && (
              <div style={{ marginTop: 18 }}>
                <div className="field">
                  Composed summary
                  <span className={`badge ${analysis.summary_checks?.passed ? "" : "fail"}`}>
                    {analysis.summary_checks?.passed ? "verify passed" : "fallback summary"}
                  </span>
                </div>
                <p style={{ margin: "6px 0" }}>
                  {(analysis.provenance?.summary?.length
                    ? analysis.provenance.summary
                    : [{ text: analysis.summary, source: { kind: "summary", label: "summary" } }]
                  ).map((segment, index) => (
                    <span
                      key={`${index}-${segment.text.slice(0, 12)}`}
                      className="prov"
                      data-source={segment.source?.label ?? "unknown source"}
                    >
                      {segment.text}{" "}
                    </span>
                  ))}
                </p>
                {!analysis.summary_checks?.passed &&
                  (analysis.summary_checks?.reasons ?? []).map((reason) => (
                    <div className="small" key={reason} style={{ color: "var(--danger)" }}>
                      {reason}
                    </div>
                  ))}
              </div>
            )}
          </section>

          <section className="panel">
            <h2>3 · The selection</h2>
            <div className="small muted" style={{ marginBottom: 12 }}>
              Checked projects appear in the PDF in the order shown. Bullet text comes from your
              bank; edit it here and the change applies only to this build.
            </div>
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
                    <span className="score">
                      {project.score.toFixed(3)} · skill {(project.features.skill ?? 0).toFixed(2)} ·
                      semantic {(project.features.semantic ?? 0).toFixed(2)}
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
                      <span className="chip muted">no dictionary skills matched</span>
                    )}
                  </div>
                  {project.top_sentence && (
                    <div className="quote">“{project.top_sentence}”</div>
                  )}
                  {isSelected && (
                    <div className="bullets">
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
                              value={bulletValue(project, index)}
                              onChange={(event) => setBullet(project.id, index, event.target.value)}
                            />
                            <div
                              className="small muted"
                              style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 2 }}
                            >
                              {source && (
                                <span className="prov" data-source={source}>
                                  from {source}
                                </span>
                              )}
                              {candidate && (
                                <span className="chip warn" title={candidate.reason}>
                                  worth rephrasing
                                </span>
                              )}
                              {candidate && <span>{candidate.reason}</span>}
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
                        title="Move earlier in the resume"
                      >
                        ↑
                      </button>
                      <button
                        className="icon"
                        onClick={() => move(project.id, 1)}
                        disabled={selected.indexOf(project.id) === selected.length - 1}
                        title="Move later in the resume"
                      >
                        ↓
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </section>

          <section className="panel">
            <h2>4 · Build the resume</h2>
            <div className="grid three">
              <label className="field">
                Company
                <input value={company} onChange={(event) => setCompany(event.target.value)} />
              </label>
              <label className="field">
                Role
                <input value={role} onChange={(event) => setRole(event.target.value)} />
              </label>
              <label className="field">
                Posting URL (optional)
                <input value={url} onChange={(event) => setUrl(event.target.value)} />
              </label>
            </div>
            <div className="actions">
              <button className="primary" onClick={build} disabled={busy !== null}>
                {busy === "build"
                  ? "Building…"
                  : editing
                    ? `Rebuild application #${editing}`
                    : "Build & log application"}
              </button>
              {editing && (
                <button
                  onClick={() => {
                    setEditing(null);
                    setNotice("");
                    setPages(null);
                  }}
                >
                  Start a new application
                </button>
              )}
              {pages !== null && <span className="small muted">{pages} page(s)</span>}
            </div>
            <label className="checkline">
              <input
                type="checkbox"
                checked={logOverride}
                onChange={(event) => setLogOverride(event.target.checked)}
              />
              Log my selection as a correction, so ranking can learn from it
            </label>
            <label className="checkline">
              <input
                type="checkbox"
                checked={leaveSlack}
                onChange={(event) => setLeaveSlack(event.target.checked)}
              />
              Leave slack for Word (trim one more item to avoid a spill)
            </label>
            {warnings.length > 0 && (
              <div className="warnbox">
                <ul>
                  {warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>
            )}
            {keywords && keywords.must_total > 0 && (
              <div style={{ marginTop: 12 }}>
                <div className="field">
                  Must-have keywords in the PDF — {keywords.covered}/{keywords.must_total} (
                  {Math.round(keywords.coverage * 100)}%)
                </div>
                <div className="chips">
                  {keywords.skills.map((row) => (
                    <span
                      key={row.id}
                      className={`chip ${row.status === "missing" ? "warn" : row.status === "renamed" ? "muted" : ""}`}
                      title={
                        row.status === "renamed"
                          ? `Posting said “${row.posting_term}”`
                          : row.status === "missing"
                            ? row.evidence
                            : row.context
                      }
                    >
                      {row.name}
                      {row.status === "renamed" && row.found ? ` → “${row.found}”` : ""}
                      {row.status === "missing" ? " · missing" : ""}
                    </span>
                  ))}
                </div>
                <div className="small muted" style={{ marginTop: 4 }}>
                  Measurement only: this never adds a claim to the resume.
                </div>
              </div>
            )}
            {audit &&
              (audit.ok ? (
                <div className="notice">
                  Document audit passed: every number and skill in the PDF traces to your bank
                  ({audit.checked.numbers ?? 0} numbers, {audit.checked.skills ?? 0} skill
                  mentions checked).
                </div>
              ) : (
                <div className="warnbox">
                  <strong>{audit.violations.length} claim(s) with no bank source:</strong>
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
            {notice && <div className="notice">{notice}</div>}
            {error && <div className="error">{error}</div>}
            {editing && currentApplication && (
              <div className="actions">
                <a href={`${API}${currentApplication.docx_url}`}>
                  <button disabled={!currentApplication.has_docx}>Download .docx</button>
                </a>
                <a href={`${API}${currentApplication.pdf_url}`}>
                  <button disabled={!currentApplication.has_pdf}>Download .pdf</button>
                </a>
              </div>
            )}
          </section>
        </>
      )}

      <section className="panel">
        <h2>Tracker</h2>
        {applications.length === 0 ? (
          <div className="small muted">No applications yet.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Company / role</th>
                <th>Status</th>
                <th>Coverage</th>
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
                    <select
                      value={application.status}
                      onChange={(event) => updateStatus(application, event.target.value)}
                    >
                      {STATUSES.map((status) => (
                        <option key={status} value={status}>
                          {status}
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
                      <a href={`${API}${application.docx_url}`}>docx</a>
                    ) : (
                      <span className="muted">docx</span>
                    )}{" "}
                    ·{" "}
                    {application.has_pdf ? (
                      <a href={`${API}${application.pdf_url}`}>pdf</a>
                    ) : (
                      <span className="muted">pdf</span>
                    )}
                  </td>
                  <td>
                    <button
                      className="icon"
                      onClick={() => startEditing(application)}
                      disabled={busy !== null}
                    >
                      {busy === `edit-${application.id}` ? "…" : "Edit"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="panel">
        <h2>Skills you've claimed</h2>
        <div className="small muted">
          Newest first. Every entry was attested by you; removing one stops future resumes from
          citing it, and the wording can still be corrected.
        </div>
        {attested.length === 0 ? (
          <div className="small muted" style={{ marginTop: 10 }}>
            Nothing attested yet — missing skills can be added from the list above.
          </div>
        ) : (
          <table style={{ marginTop: 10 }}>
            <thead>
              <tr>
                <th>Claimed</th>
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
                      <div className="small muted">{entry.id}</div>
                    </td>
                    <td>
                      <input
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
                    <td className="small" style={{ whiteSpace: "nowrap" }}>
                      <button
                        className="icon"
                        onClick={() => saveClaim(entry)}
                        disabled={busy !== null || draft === entry.claim}
                      >
                        {busy === `claim-${entry.id}` ? "…" : "Save"}
                      </button>{" "}
                      <button
                        className="icon"
                        onClick={() => removeAttested(entry)}
                        disabled={busy !== null}
                      >
                        {busy === `remove-${entry.id}` ? "…" : "Remove"}
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
