#!/usr/bin/env bash
# Checks the whole loop on your machine without using any free quota: a stand-in agent (tests/mock_gemini.py)
# makes a change that breaks the engine build, repairs it when told, and the change then goes through the
# real checks, build, tests, a smoke match and a short gate. Takes about 10 minutes the first time
# (the engine is compiled once). Nothing in runs/evolve is touched.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
T=$ROOT/runs/selftest
rm -rf "$T"; mkdir -p "$T/gemini-home/.gemini"
[ -f runs/evolve/state.json ] && cp runs/evolve/state.json "$T/state.json"
echo '{"security":{"auth":{"selectedType":"gemini-api-key"}},"general":{"disableAutoUpdate":true},"privacy":{"usageStatisticsEnabled":false}}' \
  > "$T/gemini-home/.gemini/settings.json"

CAND=$(venv/bin/python - "$T" <<'PY'
import json, os, sys
p = os.path.join(sys.argv[1], "state.json")
n = json.load(open(p))["next_iter"] if os.path.exists(p) else 1
print(f"cand{n:02d}")
PY
)
E="$ROOT/versions/$CAND/code/poke-engine/src/genx/evaluate.rs"
cat > "$T/script.json" <<EOF
[
 {"call": {"name": "replace", "args": {"file_path": "$E", "old_string": "DEFAULT_SIGMOID_SCALE: f32 = 0.0125;", "new_string": "DEFAULT_SIGMOID_SCALE: f32 = 0.0125", "instruction": "self-test: break the build"}}},
 {"call": {"name": "write_file", "args": {"file_path": "$ROOT/versions/$CAND/code/CANDIDATE.md", "content": "# Self-test change\n\n## Weakness\nself-test\n\n## Change\nself-test\n\n## Why it should generalise\nself-test\n\n## Risks\nnone\n"}}},
 {"text": "Self-test change"},
 {"call": {"name": "replace", "args": {"file_path": "$E", "old_string": "DEFAULT_SIGMOID_SCALE: f32 = 0.0125\n", "new_string": "DEFAULT_SIGMOID_SCALE: f32 = 0.0125; // self-test\n", "instruction": "self-test: repair"}}},
 {"text": "Self-test change"}
]
EOF

PORT=18990
venv/bin/python tests/mock_gemini.py $PORT "$T/script.json" > "$T/mock.log" 2>&1 &
MOCK=$!
trap 'kill $MOCK 2>/dev/null || true' EXIT
sleep 1

set +e
EVOLVE_RUNS=$T GEMINI_CLI_HOME=$T/gemini-home GEMINI_API_KEY=selftest GOOGLE_GEMINI_BASE_URL=http://127.0.0.1:$PORT \
  ./run.sh --iterations 1 --agent gemini --agent-model selftest --study-pairs 4 --smoke-pairs 2 \
  --min-pairs 5 --max-pairs 8 --wait-on-quota 0 --no-promote > "$T/run.out" 2>&1
STATUS=$?
set -e
cat "$T/evolve.out"

# remove the test candidate so the real loop starts clean
venv/bin/python - "$CAND" <<'PY'
import sys
sys.path.insert(0, "runner")
import versions as V
V.remove(sys.argv[1]); V.git("branch", "-D", sys.argv[1], check=False)
PY

if [ $STATUS -eq 0 ] && grep -q "asking proposer to repair" "$T/evolve.out" && grep -q "gate:" "$T/evolve.out"; then
  echo; echo "SELF-TEST PASSED: agent edits, repair, build, tests, smoke match and gate all work."
else
  echo; echo "SELF-TEST FAILED (exit $STATUS). See $T/evolve.out"; exit 1
fi
