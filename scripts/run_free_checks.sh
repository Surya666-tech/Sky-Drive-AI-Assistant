#!/usr/bin/env bash
# Run every free check and save the raw output in results/ (CLAUDE.md section 6). No API calls.
# Usage, from the repo root:
#   bash scripts/run_free_checks.sh
set -uo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
OUT="results/$(date +%Y-%m-%d_%H%M)_free-checks"
mkdir -p "$OUT"

{
  echo "date: $(date '+%Y-%m-%d %H:%M %Z')"
  echo "git commit: $(git rev-parse --short HEAD 2>/dev/null || echo 'none (not a git repo yet)')"
  echo "python: $($PY --version 2>&1)"
  echo "packages: $($PY -m pip freeze 2>/dev/null | tr '\n' ' ')"
  echo "content hash (FACTS.md + PAGE_PLAN.md + en/*.md): $(cat content/faq/FACTS.md content/faq/PAGE_PLAN.md content/faq/en/*.md | shasum -a 256 | cut -d' ' -f1)"
  echo "model: none (free checks only) · prompt: none"
} > "$OUT/run_info.txt"

# The three checks don't depend on each other, so they run at the same time.
$PY scripts/check_content.py     > "$OUT/check_content.txt"     2>&1 & c_pid=$!
$PY scripts/check_readability.py > "$OUT/check_readability.txt" 2>&1 & r_pid=$!
$PY -m pytest -v                 > "$OUT/pytest.txt"            2>&1 & t_pid=$!
wait "$c_pid"; c=$?
wait "$r_pid"; r=$?
wait "$t_pid"; t=$?

echo "exit codes: content $c · readability $r · pytest $t (0 = pass)" | tee -a "$OUT/run_info.txt"
echo "raw output saved in $OUT/"
[ "$c" -eq 0 ] && [ "$r" -eq 0 ] && [ "$t" -eq 0 ]
