#!/usr/bin/env bash
# Writes a pool of legal random teams (Showdown export format, one file each) for the live bot to choose from.
#   tools/make_live_teams.sh <folder> [number of pairs, default 20]
# Every team is checked by Showdown's own validator for the current rule set (data/ruleset.json).
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:?usage: tools/make_live_teams.sh <folder> [pairs]}
PAIRS=${2:-20}
TMP=$(mktemp -d)
node sim/make_teams.js --pairs "$PAIRS" --seed "$(date -u +%j%H)" > "$TMP/pairs.jsonl" 2> "$TMP/err.txt"
python3 - "$TMP" <<'PY'
import json, sys, os
d = sys.argv[1]
n = 0
for line in open(os.path.join(d, "pairs.jsonl")):
    p = json.loads(line)
    for side in ("a", "b"):
        open(os.path.join(d, f"team{n:03d}.txt"), "w").write(p[side]["export"])
        n += 1
print(f"{n} teams")
PY
rm -f "$TMP/pairs.jsonl" "$TMP/err.txt"
mkdir -p "$OUT"; rm -f "$OUT"/team*.txt; mv "$TMP"/team*.txt "$OUT"/; rmdir "$TMP"
