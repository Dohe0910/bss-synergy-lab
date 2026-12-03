#!/usr/bin/env bash
# Runs the self-improvement loop for ever: Aider with Gemini first (a few big requests per try, which
# suits a free key); then the Gemini CLI; then Aider with Groq. When all are used up it waits an hour.
# Keys are read from ~/.bss-keys (made by setkeys.sh). The loop is resumable, so nothing is lost.
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH"
KEYS=${KEYS_FILE:-$HOME/.bss-keys}
[ -f "$KEYS" ] && . "$KEYS"
export GEMINI_API_KEY GROQ_API_KEY
RUN=${RUN:-./run.sh}
W=${WORKERS:-2}
GM=(); [ -n "${GEMINI_MODEL:-}" ] && GM=(--agent-model "$GEMINI_MODEL")
GROQ_MODEL=${GROQ_MODEL:-groq/openai/gpt-oss-120b}
STALL_MIN=${STALL_MIN:-45}
# Runs a command; if runs/evolve/evolve.out has not changed for STALL_MIN minutes the whole step is killed
# (a hung network call, a stuck game) so the loop carries on with the next agent instead of waiting for ever.
run_guarded() {
  setsid "$@" & pid=$!
  ( while kill -0 "$pid" 2>/dev/null; do
      sleep 60
      f=runs/evolve/evolve.out; [ -f "$f" ] || continue
      if [ $(( $(date +%s) - $(stat -c %Y "$f") )) -gt $(( STALL_MIN * 60 )) ]; then
        echo "$(date -Is) no progress for $STALL_MIN min: stopping this step"
        kill -- "-$pid" 2>/dev/null; sleep 5; kill -9 -- "-$pid" 2>/dev/null; break
      fi
    done ) & mon=$!
  wait "$pid"; rc=$?; kill "$mon" 2>/dev/null; return $rc
}
# Free-tier quota is per model per day, so rotate: when one model is used up, the next carries on.
DEFAULT_MODELS="${GEMINI_MODEL:-gemini-3.6-flash} gemini-3.5-flash gemini-3.5-flash-lite gemini-3.1-flash-lite gemini-3.6-flash"
MODELS=$(printf '%s\n' ${GEMINI_MODELS:-$DEFAULT_MODELS} | awk '!seen[$0]++')
while true; do
  if [ -n "${GEMINI_API_KEY:-}" ] && [ -x agents/aider-venv/bin/aider ]; then
    for m in $MODELS; do
      # quick check first: a busy or used-up model is skipped at once instead of being retried for minutes
      code=$(curl -s -o /dev/null --max-time 30 -w "%{http_code}" -H "x-goog-api-key: $GEMINI_API_KEY" \
        -H "Content-Type: application/json" -d '{"contents":[{"parts":[{"text":"hi"}]}]}' \
        "https://generativelanguage.googleapis.com/v1beta/models/$m:generateContent")
      if [ "$code" != "200" ]; then echo "$(date -Is) skipping gemini/$m (status $code)"; continue; fi
      echo "$(date -Is) agent: aider gemini/$m"
      run_guarded $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 --agent aider --agent-model "gemini/$m"; rc=$?
      [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
    done
  fi
  if [ -n "${GEMINI_API_KEY:-}" ] && [ -n "${USE_GEMINI_CLI:-}" ]; then
    echo "$(date -Is) agent: gemini CLI ${GEMINI_MODEL:-default}"
    run_guarded $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 "${GM[@]}"; rc=$?
    [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
  fi
  if [ -n "${GROQ_API_KEY:-}" ] && [ -x agents/aider-venv/bin/aider ]; then
    echo "$(date -Is) agent: groq $GROQ_MODEL"
    run_guarded $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 --agent aider --agent-model "$GROQ_MODEL"; rc=$?
    [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
  fi
  echo "$(date -Is) every free quota is used up or unreachable: waiting 10 minutes, then checking every model again"
  sleep "${WAIT_SECONDS:-600}"
done
