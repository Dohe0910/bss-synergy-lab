#!/usr/bin/env bash
# Rebuilds every analysis output and the page from the battles played so far.
#   analysis/run_all.sh            all batches (test batches named t... are skipped)
#   analysis/run_all.sh b04,b05    only these batches
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-foul-play/venv/bin/python}
$PY analysis/collect.py ${1:+--batches "$1"}
node sim/site_data.js > analysis/site_data.json
node sim/team_features.js analysis/battles.jsonl analysis/site_data.json 20000 > analysis/features.json
$PY analysis/team_synergy.py
$PY analysis/build_site.py
