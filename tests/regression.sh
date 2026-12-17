#!/usr/bin/env bash
# Roadmap section 4 regression checks. Run from anywhere:
#   bash tests/regression.sh
#
# 1. Forced item selection renders 1 page and the docx text is identical to
#    tests/baseline/fidelity.txt (the known-good resume content).
# 2. A cloud/devops tag build ranks cloud-sync first and stays at 1 page.
#
# Both builds use the small fictional bank in tests/fixture-bank and the
# placeholder contact details in profile.example.json, so they do not need a
# personal vault or a profile.json.
#
# Content and ordering failures exit non-zero. A page check fails loudly too;
# if neither LibreOffice nor Word is available the script says so and fails,
# rather than pretending the page budget was verified. The slow Word automation
# is only tried when no converter was found: with LibreOffice present, a
# missing PDF is a conversion problem, and Word would just take minutes to say
# the same thing.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

status=0
step() { printf '\n== %s ==\n' "$1"; }
fail() { printf 'FAIL: %s\n' "$1"; status=1; }

# check-regression.js exits 3 when it cannot count pages at all (no LibreOffice
# and no working Word automation). Report that as a blocker, not as a pass.
page_check() {  # <docx> <selection.json> <check name>
  node tests/check-regression.js pages "$1" "$2" 1
  local code=$?
  if [ "$code" -eq 3 ] && [ -n "${SOFFICE_BIN:-}" ]; then
    fail "$3: page count UNVERIFIED - LibreOffice (\"$SOFFICE_BIN\") produced no PDF; check that path, then rerun"
  elif [ "$code" -eq 3 ]; then
    fail "$3: page count UNVERIFIED - install LibreOffice (it also drives the auto-shrink loop)"
  elif [ "$code" -ne 0 ]; then
    fail "$3 is not exactly 1 page"
  fi
  return 0
}

if [ ! -d node_modules ]; then
  echo "FAIL: node_modules is missing - run: npm install"
  exit 1
fi

# build-resume.js shells out to soffice; on Windows it is not on PATH, so find
# the usual install locations instead of making SOFFICE_BIN mandatory.
# soffice.exe is only a launcher in front of soffice.bin, and on some Windows
# installs it never hands off: the build sat for minutes and reported the page
# count as unverified. soffice.bin converts itself and exits, so try it first.
if [ -z "${SOFFICE_BIN:-}" ]; then
  for candidate in \
    "/c/Program Files/LibreOffice/program/soffice.bin" \
    "/c/Program Files (x86)/LibreOffice/program/soffice.bin" \
    "/c/Program Files/LibreOffice/program/soffice.exe" \
    "/c/Program Files (x86)/LibreOffice/program/soffice.exe" \
    "/Applications/LibreOffice.app/Contents/MacOS/soffice" \
    "$(command -v soffice 2>/dev/null || true)"; do
    if [ -n "$candidate" ] && [ -e "$candidate" ]; then
      export SOFFICE_BIN="$candidate"
      break
    fi
  done
fi

# Node spawns this value itself, so a Git Bash path has to become a Windows one.
# "/c/Program Files/LibreOffice/program/soffice.exe" is not a path Windows can
# run: every conversion failed, the page count came back unverified, and the
# check dropped into the slow Word fallback on a machine that has LibreOffice.
if [ -n "${SOFFICE_BIN:-}" ] && command -v cygpath >/dev/null 2>&1; then
  case "$SOFFICE_BIN" in
    /*) SOFFICE_BIN="$(cygpath -w "$SOFFICE_BIN")"; export SOFFICE_BIN ;;
  esac
fi

if [ -n "${SOFFICE_BIN:-}" ]; then
  # A converter exists, so do not spend minutes on Word automation when it
  # fails: check-regression.js then reports UNVERIFIED straight away.
  export CHECK_REGRESSION_NO_WORD=1
fi
echo "converter: ${SOFFICE_BIN:-not found - page counts will be unverified}"

FIXTURE="--bank tests/fixture-bank --profile profile.example.json"

step "1/2  fidelity: forced items, 1 page, text matches baseline"
if node build-resume.js $FIXTURE --only cloud-sync,booking-flow,music-cards \
    --max-bullets 9 --out out/fidelity-test.docx; then
  node tests/check-regression.js text out/fidelity-test.docx tests/baseline/fidelity.txt \
    || fail "docx text no longer matches tests/baseline/fidelity.txt"
  page_check out/fidelity-test.docx out/fidelity-test.selection.json "fidelity build"
else
  fail "build-resume.js failed for the fidelity selection"
fi

step "2/2  ranking: cloud/devops tags put cloud-sync first, 1 page"
if node build-resume.js $FIXTURE --tags cloud,devops,typescript,cloudflare --out out/tags-test.docx; then
  node tests/check-regression.js first out/tags-test.selection.json cloud-sync \
    || fail "a cloud/devops posting no longer ranks cloud-sync first"
  page_check out/tags-test.docx out/tags-test.selection.json "tag build"
else
  fail "build-resume.js failed for the tag selection"
fi

printf '\n'
if [ "$status" -eq 0 ]; then
  echo "REGRESSION PASS"
else
  echo "REGRESSION FAIL"
fi
exit "$status"
