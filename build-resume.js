#!/usr/bin/env node
/**
 * build-resume.js — pick items from the vault bank, fill the Word template,
 * and shrink until it fits the page limit.
 *
 * Usage:
 *   node build-resume.js --tags react,cloud,typescript
 *   node build-resume.js --tags security --only booking-flow,cloud-sync --out out/security-intern.docx
 *   node build-resume.js --max-projects 3 --max-bullets 2
 *
 * Flags:
 *   --tags a,b,c        job keywords; items whose tags overlap score higher
 *   --only id,id        force these project ids (manual selection)
 *   --exclude id,id     never use these ids
 *   --summary id        summary variant id (default: best tag match)
 *   --analysis path     analysis.json from `python -m tailor analyze`
 *   --max-projects N    default 4        --max-bullets N   default 3 per project
 *   --max-pages N       default 1        --out path        default out/resume.docx
 *   --vault dir         default ./vault  --soffice path    or set SOFFICE_BIN
 *   --bank dir          bank folder, default <vault>/bank (imported resumes use their own)
 *   --profile path      contact details, default profile.json
 *   --company name --role title         propose a recruiter-friendly fileBase
 *   --leave-slack                       trim one more item so Word has room
 *
 * Contact details come from profile.json and never leave your machine.
 */
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const PizZip = require('pizzip');
const Docxtemplater = require('docxtemplater');
const matter = require('gray-matter');
const { PDFDocument } = require('pdf-lib');

const ROOT = __dirname;
const args = parseArgs(process.argv.slice(2));
const VAULT = path.resolve(ROOT, args.vault || 'vault');
// A bank imported from an uploaded resume lives outside vault/bank, so the
// folder is explicit instead of always following --vault.
const BANK = path.resolve(ROOT, args.bank || path.join(VAULT, 'bank'));
const TEMPLATE = path.join(ROOT, 'template', 'resume_template.docx');
const OUT = path.resolve(ROOT, args.out || 'out/resume.docx');
const MAX_PAGES = Number(args['max-pages'] || 1);
const MIN_PROJECTS = 2;

function parseArgs(argv) {
  const o = {};
  for (let i = 0; i < argv.length; i++) {
    if (!argv[i].startsWith('--')) continue;
    const k = argv[i].slice(2);
    const v = argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[++i] : true;
    o[k] = v;
  }
  return o;
}
const list = (s) => String(s || '').split(',').map((x) => x.trim()).filter(Boolean);

// "Jane Doe" + "Northstar Cloud" + "Cloud Intern" -> JaneDoe_NorthstarCloud_CloudIntern
function pascal(value) {
  return String(value || '')
    .replace(/[^A-Za-z0-9]+/g, ' ')
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join('');
}
function buildFileBase(profile, options) {
  const parts = [pascal(profile.name), pascal(options.company), pascal(options.role)].filter(Boolean);
  return parts.length ? parts.join('_') : null;
}

// ---------- load the bank ----------
function loadDir(sub) {
  const dir = path.join(BANK, sub);
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir).filter((f) => f.endsWith('.md')).sort().map((f) => {
    const { data, content } = matter(fs.readFileSync(path.join(dir, f), 'utf8'));
    const bullets = content.split('\n').map((l) => l.trim()).filter((l) => l.startsWith('- ')).map((l) => l.slice(2).trim());
    return { ...data, bullets };
  }).sort((a, b) => (a.order ?? 999) - (b.order ?? 999)); // `order` in frontmatter sets the default sequence
}

const want = list(args.tags).map((t) => t.toLowerCase());
const exclude = new Set(list(args.exclude));
const keep = (i) => !exclude.has(i.id);

// --analysis: the Phase 3 analysis.json. Its ranking drives project order,
// bullet choice and skill/cert group order; without the flag everything below
// is the original tag-only behaviour, which the regression checks depend on.
const ANALYSIS = args.analysis
  ? JSON.parse(fs.readFileSync(path.resolve(ROOT, args.analysis), 'utf8'))
  : null;
const rankingById = new Map(((ANALYSIS && ANALYSIS.ranking) || []).map((r) => [r.id, r]));
const rankOf = (i) => (rankingById.has(i.id) ? rankingById.get(i.id).score : 0);
// The posting's skills (analysis.tags) stand in for --tags when an analysis is supplied.
const desired = ANALYSIS ? list(ANALYSIS.tags).map((t) => t.toLowerCase()) : want;
const overlap = (tags) => (tags || []).filter((t) => desired.includes(String(t).toLowerCase())).length;
const score = (i) => (ANALYSIS ? Math.round(rankOf(i) * 1000) : (i.weight || 1) + 3 * overlap(i.tags));

// ---------- initial selection ----------
function select() {
  const only = list(args.only);
  const projects = loadDir('projects').filter(keep);
  let picked = only.length
    ? only.map((id) => projects.find((p) => p.id === id)).filter(Boolean)
    : [...projects].sort((a, b) => score(b) - score(a)).slice(0, Number(args['max-projects'] || 4));
  const maxB = Number(args['max-bullets'] || 3);
  // bullet_choices ranks bullets by fit; bullet_variants swaps in the user's wording.
  const chooseBullets = (p) => {
    const order = ANALYSIS && ANALYSIS.bullet_choices && ANALYSIS.bullet_choices[p.id];
    const variants = (ANALYSIS && ANALYSIS.bullet_variants && ANALYSIS.bullet_variants[p.id]) || {};
    const textFor = (i) => (typeof variants[i] === 'string' ? variants[i] : p.bullets[i]);
    const indexes = Array.isArray(order) && order.length
      ? order.filter((i) => Number.isInteger(i) && i >= 0 && i < p.bullets.length)
      : p.bullets.map((_, i) => i);
    return indexes.slice(0, maxB).map(textFor);
  };
  picked = picked.map((p) => ({ ...p, bullets: chooseBullets(p) }));

  const byOverlap = (a, b) => overlap(b.tags) - overlap(a.tags); // stable sort keeps file order on ties
  const byScore = (a, b) => score(b) - score(a) || byOverlap(a, b);
  const ordering = ANALYSIS ? byScore : byOverlap;
  const summaries = loadDir('summary').filter(keep);
  const summary = (args.summary && summaries.find((s) => s.id === args.summary)) ||
    [...summaries].sort((a, b) => overlap(b.tags) - overlap(a.tags))[0];

  const certs = loadDir('certs').filter(keep).filter((c) => c.always || !desired.length || overlap(c.tags) > 0);
  certs.sort((a, b) => (a.always ? 1 : 0) - (b.always ? 1 : 0) || ordering(a, b));

  // A verified composed summary replaces the bank's base summary note.
  const analysisSummary = ANALYSIS && typeof ANALYSIS.summary === 'string' ? ANALYSIS.summary.trim() : '';
  return {
    summary: analysisSummary || (summary ? summary.text : ''),
    skills: loadDir('skills').filter(keep).sort(ordering),
    experience: loadDir('experience').filter(keep).sort((a, b) => (a.order || 0) - (b.order || 0)),
    projects: picked,
    education: loadDir('education').filter(keep),
    certs,
  };
}

// ---------- render ----------
function render(sel, profile) {
  const zip = new PizZip(fs.readFileSync(TEMPLATE));
  const doc = new Docxtemplater(zip, { paragraphLoop: true, linebreaks: true, nullGetter: () => '' });
  doc.render({
    ...profile,
    summary: sel.summary,
    // skills_plan (Phase 3) reorders each group's items for this posting and
    // trims the tail; without a plan the bank string renders unchanged.
    skillGroups: sel.skills.map((s) => {
      const plan = ANALYSIS && ANALYSIS.skills_plan && ANALYSIS.skills_plan[s.id];
      const items = plan && Array.isArray(plan.items) ? plan.items.join(', ') : s.items;
      return { label: s.label, items };
    }),
    experience: sel.experience.map((e) => ({ title: e.title, org: e.org, dates: e.dates, bullets: e.bullets })),
    projects: sel.projects.map((p) => ({ title: p.title, url: p.url || '', tech: p.tech || '', bullets: p.bullets })),
    education: sel.education.map((e) => ({ school: e.school, dates: e.dates, degree: e.degree, bullets: e.bullets })),
    // The certificate heading sits inside a hasCerts block in the template, so
    // it disappears when no certificate note matched the posting.
    certGroups: sel.certs.map((c) => ({ label: c.label, items: c.items })),
    hasCerts: sel.certs.length > 0,
  });
  // Copy file entries only: ZIP folder entries can break cloud co-editing (note: PizZip's remove() on a folder deletes its contents too).
  const out = new PizZip();
  for (const [name, f] of Object.entries(doc.getZip().files)) if (!f.dir) out.file(name, f.asNodeBuffer());
  return out.generate({ type: 'nodebuffer', compression: 'DEFLATE' });
}

// ---------- page check (LibreOffice -> PDF -> count) ----------
// Synchronous pause: spawnSync has already returned, so a busy loop would just
// burn a core while the converter finishes.
function sleepSync(ms) {
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms);
}

// soffice.exe on Windows is a launcher in front of soffice.bin, and here it can
// sit there without ever handing off: spawnSync then waits for minutes and no
// PDF appears. The .bin beside it does the conversion itself and exits, so use
// it when it exists, whatever path was configured.
function converter(p) {
  if (process.platform === 'win32' && /soffice\.exe$/i.test(p)) {
    const bin = p.replace(/soffice\.exe$/i, 'soffice.bin');
    if (fs.existsSync(bin)) return bin;
  }
  return p;
}

function toPdf(docxPath) {
  const soffice = converter(process.env.SOFFICE_BIN || args.soffice || 'soffice');
  const pdf = docxPath.replace(/\.docx$/i, '.pdf');
  if (fs.existsSync(pdf)) fs.unlinkSync(pdf); // never trust a stale PDF from an earlier run

  // On Windows soffice.exe is a launcher: it can exit before the PDF is written,
  // so wait for the file instead of assuming the conversion already finished.
  // The very first run also builds a LibreOffice user profile, which can take a
  // minute on a cold machine; the retry is short because that profile exists by
  // then. Giving the first attempt 15 seconds made a first build report
  // "LibreOffice was not available" on a machine that has it installed.
  for (const waitMs of [90000, 30000]) {
    const r = spawnSync(soffice, ['--headless', '--convert-to', 'pdf', '--outdir', path.dirname(docxPath), docxPath], { encoding: 'utf8' });
    if (r.error) return null; // LibreOffice not found
    const deadline = Date.now() + waitMs;
    while (!fs.existsSync(pdf) && Date.now() < deadline) sleepSync(200);
    if (fs.existsSync(pdf)) return pdf;
  }
  return null;
}
async function pageCount(pdfPath) {
  return (await PDFDocument.load(fs.readFileSync(pdfPath))).getPageCount();
}

// ---------- shrink until it fits ----------
// A bullet costs a line or two; a whole project costs its heading and every
// bullet under it. Give up the cheapest item first, so a resume that is one line
// over keeps its projects instead of losing the lowest-ranked one.
function shrink(sel) {
  const trimmable = sel.projects.filter((p) => p.bullets.length > 1).sort((a, b) => score(a) - score(b))[0];
  if (trimmable) {
    trimmable.bullets.pop();
    return `trimmed a bullet from "${trimmable.title}"`;
  }
  if (sel.projects.length > MIN_PROJECTS) {
    const low = [...sel.projects].sort((a, b) => score(a) - score(b))[0];
    sel.projects = sel.projects.filter((p) => p !== low);
    return `dropped project "${low.title}"`;
  }
  const idx = [...sel.certs].map((c, i) => [c, i]).reverse().find(([c]) => !c.always);
  if (idx) {
    sel.certs.splice(idx[1], 1);
    return `dropped cert group "${idx[0].label}"`;
  }
  return null;
}

(async () => {
  const profilePath = path.resolve(ROOT, args.profile || 'profile.json');
  if (!fs.existsSync(profilePath)) {
    console.error('Missing profile.json — copy profile.example.json and fill in your contact details, or pass --profile.');
    process.exit(1);
  }
  const profile = JSON.parse(fs.readFileSync(profilePath, 'utf8'));
  fs.mkdirSync(path.dirname(OUT), { recursive: true });

  const sel = select();
  const log = [];
  const slackLog = [];
  let pages = null;
  for (let guard = 0; guard < 40; guard++) {
    try {
      fs.writeFileSync(OUT, render(sel, profile));
    } catch (e) {
      console.error('Template error:', (e.properties && e.properties.errors || [e]).map((x) => x.message).join('\n'));
      process.exit(1);
    }
    const pdf = toPdf(OUT);
    if (!pdf) { console.warn('LibreOffice (soffice) could not produce a PDF — skipped the page-fit check. Set SOFFICE_BIN to its path.'); break; }
    pages = await pageCount(pdf);
    if (pages <= MAX_PAGES) break;
    const step = shrink(sel);
    if (!step) { console.warn(`Still ${pages} pages and nothing left to trim automatically.`); break; }
    log.push(step);
    console.log(`  ${pages} pages -> ${step}`);
  }

  // Word and LibreOffice paginate differently, so an explicitly requested slack
  // build gives up one item even though the current render already fits.
  if (args['leave-slack'] && pages !== null && pages >= MAX_PAGES) {
    const step = shrink(sel);
    if (step) {
      fs.writeFileSync(OUT, render(sel, profile));
      const pdf = toPdf(OUT);
      if (pdf) pages = await pageCount(pdf);
      slackLog.push(step);
      console.log(`  slack: ${step}`);
    }
  }

  const snapshot = {
    builtFrom: desired, pages, trimmed: log, slackTrimmed: slackLog,
    maxPages: MAX_PAGES,
    fileBase: buildFileBase(profile, args),
    // Everything here came from profile.json, which Python never reads: the
    // audit skips these lines instead of judging the person's own headline.
    profileLines: Object.values(profile).filter((value) => typeof value === 'string' && value.trim()),
    analysisHash: ANALYSIS ? ANALYSIS.posting_hash || null : null,
    projects: sel.projects.map((p) => ({ id: p.id, score: score(p), bullets: p.bullets.length })),
    certGroups: sel.certs.map((c) => c.id),
  };
  fs.writeFileSync(OUT.replace(/\.docx$/i, '.selection.json'), JSON.stringify(snapshot, null, 2));
  console.log(`\nWrote ${path.relative(ROOT, OUT)}${pages ? ` (${pages} page${pages > 1 ? 's' : ''})` : ''}`);
  console.log('Projects:', sel.projects.map((p) => `${p.id}[${score(p)}]`).join(', '));
})();
