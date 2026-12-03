#!/usr/bin/env bash
# Rebuilds the current rule set's set pool (data/ruleset.json says which file) from the newest Smogon ladder statistics (published monthly).
# The previous file supplies the roster and the fallback sets. Writes data/set_changes.csv too.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d smogon/.git ] || { git clone -q --filter=blob:none --no-checkout https://github.com/pkmn/smogon.git smogon
  git -C smogon sparse-checkout set data/stats data/sets; }
git -C smogon pull -q origin main 2>/dev/null || git -C smogon checkout -q main
MONTH=$(git -C smogon log -1 --format=%s -- data/stats/gen9championsbattlestadiumsingles.json | grep -oE '[0-9]{4}-[0-9]{2}' || echo latest)
SETS=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['sets'])")
cp "$SETS" "${SETS%.json}.previous.json"
STATS_MONTH=$MONTH node tools/build_sets.js "${SETS%.json}.previous.json" \
  smogon/data/stats/gen9championsbattlestadiumsingles.json smogon/data/sets/championsbattlestadiumsingles.json data/
mv data/set_changes.csv data/set_changes_$MONTH.csv
echo "Sets rebuilt from Smogon statistics for $MONTH"
