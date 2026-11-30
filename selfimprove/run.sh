#!/usr/bin/env bash
# Starts the local Showdown server if needed, then runs the self-improvement loop.
# All arguments go to runner/evolve.py, e.g.:
#   ./run.sh --iterations 20                                   (Gemini CLI, signed in with Google)
#   ./run.sh --iterations 20 --agent aider --agent-model ollama_chat/qwen3-coder:30b
set -euo pipefail
cd "$(dirname "$0")"
up() { venv/bin/python - <<'PY'
import socket, sys
s = socket.socket(); s.settimeout(1)
sys.exit(0 if s.connect_ex(("127.0.0.1", 8000)) == 0 else 1)
PY
}
if ! up; then
  echo "starting the Showdown server on port 8000 (log: showdown.log)"
  (cd ps && nohup node pokemon-showdown start --no-security 8000 > ../showdown.log 2>&1 &)
  for _ in $(seq 60); do sleep 1; up && break; done
  up || { echo "the Showdown server did not start; see showdown.log"; exit 1; }
fi
OUT=${EVOLVE_RUNS:-runs/evolve}
mkdir -p "$OUT"
venv/bin/python -u runner/evolve.py "$@" 2>&1 | tee -a "$OUT/evolve.out"
exit "${PIPESTATUS[0]}"
