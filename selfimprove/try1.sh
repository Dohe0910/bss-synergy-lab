#!/usr/bin/env bash
# One foreground test iteration with Aider + Gemini, to see that it really edits code. Stop the service first.
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH"
. "$HOME/.bss-keys"; export GEMINI_API_KEY GROQ_API_KEY
exec ./run.sh --iterations 1 --workers 3 --wait-on-quota 0 --agent aider --agent-model "gemini/${1:-gemini-3.5-flash-lite}"
