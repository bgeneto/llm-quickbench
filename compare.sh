#!/usr/bin/env bash
# Usage: ./compare.sh results/a.json results/b.json [...]   -> results/compare.html (+ markdown on stdout)
#        ./compare.sh --pool [NAME] FILE... [--pool [NAME] FILE...]   -> one model per --pool, one file per seed
# Optional: OUT=my-report.html ./compare.sh ...
set -euo pipefail
cd "$(dirname "$0")"
OUT=${OUT:-results/compare.html}
python3 -m quickbench.html "$@" -o "$OUT"
python3 -m quickbench.report "$@"
