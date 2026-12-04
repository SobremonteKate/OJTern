#!/usr/bin/env node
/**
 * check-regression.js — the assertions behind tests/regression.sh.
 *
 * Uses only the packages the starter already has (pizzip, pdf-lib), so the
 * regression checks add no dependencies.
 *
 *   node tests/check-regression.js dump  <docx>
 *   node tests/check-regression.js text  <docx> <baseline.txt>
 *   node tests/check-regression.js pages <docx> <selection.json> [expected=1]
 *   node tests/check-regression.js first <selection.json> <expectedProjectId>
 *
 * Exits non-zero on any mismatch; prints what differed.
 */
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const PizZip = require('pizzip');
const { PDFDocument } = require('pdf-lib');

// ---------- text ----------
const ENTITIES = { '&lt;': '<', '&gt;': '>', '&quot;': '"', '&apos;': "'", '&amp;': '&' };
const decode = (s) => s.replace(/&(lt|gt|quot|apos|amp);/g, (m) => ENTITIES[m]);

// Compare words, not layout: collapse runs of spaces, drop blank lines.
const normalize = (s) =>
  s.split('\n').map((l) => l.replace(/[ \t\u00a0]+/g, ' ').trim()).filter(Boolean).join('\n');

// Read only <w:t> text runs, in document order. Stripping tags instead would
// leak attribute values (drawing extents like cx="6118860" show up as text).
function docxText(file) {
  const zip = new PizZip(fs.readFileSync(file));
  const entry = zip.file('word/document.xml');
  if (!entry) throw new Error(`${file}: no word/document.xml inside the docx`);
  const xml = entry.asText();
  const run = /<w:t(?:\s[^>]*)?>([\s\S]*?)<\/w:t>|<w:(?:tab|br|cr)\/>/g;
  const paragraphs = xml.split('</w:p>').map((paragraph) =>
    [...paragraph.matchAll(run)]
      .map((m) => (m[1] !== undefined ? decode(m[1]) : ' '))
      .join('')
  );
  return normalize(paragraphs.join('\n'));
}

// ---------- pages ----------
async function pdfPageCount(pdfPath) {
  return (await PDFDocument.load(fs.readFileSync(pdfPath))).getPageCount();
}

// LibreOffice is the documented converter; Word is the fallback on machines
// (like this one) without it. Same docx, same page count expectation.
// CHECK_REGRESSION_NO_WORD=1 (set by regression.sh when a converter was found)
// skips the Word attempt: it takes minutes to fail and only repeats "unverified".
function wordToPdf(docxPath, pdfPath) {
  const script = path.join(__dirname, 'word-to-pdf.ps1');
  const result = spawnSync(
    'powershell.exe',
    ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', script,
      '-Docx', path.resolve(docxPath), '-Out', path.resolve(pdfPath)],
    { encoding: 'utf8' }
  );
  if (result.error) throw new Error(`could not start powershell: ${result.error.message}`);
  if (result.status !== 0) {
    throw new Error(`Word export failed (exit ${result.status}): ${(result.stderr || result.stdout || '').trim()}`);
  }
  if (!fs.existsSync(pdfPath)) throw new Error(`Word export produced no PDF at ${pdfPath}`);
}

async function pageCount(docxPath, selectionPath) {
  const selection = JSON.parse(fs.readFileSync(selectionPath, 'utf8'));
  if (Number.isInteger(selection.pages)) return { pages: selection.pages, source: 'build-resume.js' };
  if (process.env.CHECK_REGRESSION_NO_WORD) {
    throw new Error('build-resume.js recorded no page count and the Word fallback was skipped');
  }
  const pdf = docxPath.replace(/\.docx$/i, '.pdf');
  if (fs.existsSync(pdf)) fs.unlinkSync(pdf); // never trust an earlier conversion
  wordToPdf(docxPath, pdf);
  return { pages: await pdfPageCount(pdf), source: 'Word export (LibreOffice not installed)' };
}

// ---------- commands ----------
function compareText(docxPath, baselinePath) {
  const actual = docxText(docxPath).split('\n');
  const expected = normalize(fs.readFileSync(baselinePath, 'utf8')).split('\n');
  if (actual.join('\n') === expected.join('\n')) {
    console.log(`OK  text matches ${path.relative(process.cwd(), baselinePath)} (${expected.length} lines)`);
    return true;
  }
  const firstDiff = expected.findIndex((line, i) => line !== actual[i]);
  const at = firstDiff === -1 ? Math.min(expected.length, actual.length) : firstDiff;
  console.error(`MISMATCH  ${path.basename(docxPath)} vs ${path.basename(baselinePath)}`);
  console.error(`  baseline lines: ${expected.length}, actual lines: ${actual.length}`);
  console.error(`  first difference at line ${at + 1}`);
  console.error(`    baseline: ${JSON.stringify(expected[at] ?? '(missing)')}`);
  console.error(`    actual  : ${JSON.stringify(actual[at] ?? '(missing)')}`);
  return false;
}

(async () => {
  const [command, ...args] = process.argv.slice(2);
  switch (command) {
    case 'dump': {
      console.log(docxText(args[0]));
      break;
    }
    case 'text': {
      if (!compareText(args[0], args[1])) process.exitCode = 1;
      break;
    }
    case 'pages': {
      const expectedPages = Number(args[2] ?? 1);
      let counted;
      try {
        counted = await pageCount(args[0], args[1]);
      } catch (error) {
        // Exit 3 means "could not count", which is not the same as "too many pages".
        console.error(`UNAVAILABLE  page count not verified: ${error.message.split('\n')[0]}`);
        console.error(
          process.env.CHECK_REGRESSION_NO_WORD
            ? '  A converter was found, so Word was not tried; fix its path (SOFFICE_BIN) and rerun.'
            : '  build-resume.js needs LibreOffice; install it, or make Word automation available, then rerun.'
        );
        process.exitCode = 3;
        break;
      }
      const { pages, source } = counted;
      console.log(`OK  ${pages} page(s) from ${source} (expected ${expectedPages})`);
      if (pages !== expectedPages) {
        console.error(`MISMATCH  expected ${expectedPages} page(s), got ${pages}`);
        process.exitCode = 1;
      }
      break;
    }
    case 'first': {
      const selection = JSON.parse(fs.readFileSync(args[0], 'utf8'));
      const first = selection.projects?.[0]?.id;
      if (first === args[1]) {
        console.log(`OK  first project is "${first}"`);
      } else {
        console.error(`MISMATCH  expected "${args[1]}" first, got "${first}"`);
        console.error(`  order: ${(selection.projects || []).map((p) => p.id).join(', ')}`);
        process.exitCode = 1;
      }
      break;
    }
    default:
      console.error('usage: check-regression.js dump|text|pages|first ...');
      process.exitCode = 2;
  }
})();
