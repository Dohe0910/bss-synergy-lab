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
while true; do
  if [ -n "${GEMINI_API_KEY:-}" ] && [ -n "${GEMINI_MODEL:-}" ] && [ -x agents/aider-venv/bin/aider ]; then
    echo "$(date -Is) agent: aider gemini/$GEMINI_MODEL"
    $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 --agent aider --agent-model "gemini/$GEMINI_MODEL" --aider-edit-format whole; rc=$?
    [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
  fi
  if [ -n "${GEMINI_API_KEY:-}" ]; then
    echo "$(date -Is) agent: gemini ${GEMINI_MODEL:-default}"
    $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 "${GM[@]}"; rc=$?
    [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
  fi
  if [ -n "${GROQ_API_KEY:-}" ] && [ -x agents/aider-venv/bin/aider ]; then
    echo "$(date -Is) agent: groq $GROQ_MODEL"
    $RUN --iterations 1000 --workers "$W" --wait-on-quota 0 --agent aider --agent-model "$GROQ_MODEL" --aider-edit-format whole; rc=$?
    [ "$rc" -eq 0 ] && { echo "$(date -Is) all iterations finished"; exit 0; }
  fi
  echo "$(date -Is) every free quota is used up or unreachable: waiting one hour"
  sleep "${WAIT_SECONDS:-3600}"
done
