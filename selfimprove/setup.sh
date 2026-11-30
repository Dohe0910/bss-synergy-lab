#!/usr/bin/env bash
# One-time setup for Foul Play self-improvement. Free and open source throughout.
# Needs: git, Node.js 20+, Python 3.11+, Rust (https://rustup.rs). Linux, macOS, or Windows via WSL.
# Options: --with-aider   also install Aider (for local models through Ollama, or other free APIs)
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$PWD
PS_COMMIT=1ce9b34f971867b1c63689b167641d9ec552a985      # Pokémon Showdown with the Champions engine
SMOGON_COMMIT=a31eaf5297498bceff7a50f6b189f36432e64f4b  # Smogon sets and usage statistics
GEMINI_CLI_VERSION=0.62.0
WITH_AIDER=0
for a in "$@"; do [ "$a" = "--with-aider" ] && WITH_AIDER=1; done

say() { printf '\n== %s\n' "$*"; }
need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing: $1. $2"; exit 1; }; }
need git "Install git."
need node "Install Node.js 20 or newer from https://nodejs.org"
need npm "It comes with Node.js."
need cargo "Install Rust from https://rustup.rs, then open a new terminal."
NODE_MAJOR=$(node -p 'process.versions.node.split(".")[0]')
[ "$NODE_MAJOR" -ge 20 ] || { echo "Node.js 20 or newer is needed (found $(node -v))."; exit 1; }

pick_python() {  # first interpreter in the list with a version in [min, max]
  local min=$1 max=$2; shift 2
  for c in "$@"; do
    if command -v "$c" >/dev/null 2>&1; then
      v=$("$c" -c 'import sys; print(sys.version_info[1])' 2>/dev/null || echo 0)
      if [ "$v" -ge "$min" ] && [ "$v" -le "$max" ]; then echo "$c"; return; fi
    fi
  done
}
PY=$(pick_python 11 14 python3.13 python3.12 python3.11 python3 python)
[ -n "$PY" ] || { echo "Python 3.11 or newer is needed."; exit 1; }

say "Pokémon Showdown (the referee)"
if [ ! -d ps/.git ]; then
  git clone --filter=blob:none https://github.com/smogon/pokemon-showdown.git ps
fi
git -C ps checkout -q "$PS_COMMIT"
(cd ps && npm install --no-audit --no-fund --loglevel=error && node build)

say "Smogon set and usage data"
if [ ! -d smogon/.git ]; then
  git clone --filter=blob:none --no-checkout https://github.com/pkmn/smogon.git smogon
  git -C smogon sparse-checkout set data/sets data/stats
fi
git -C smogon checkout -q "$SMOGON_COMMIT"

say "Team generator"
ln -sfn ../ps sim/pokemon-showdown
ln -sfn ../smogon sim/smogon
(cd sim && npm install --no-audit --no-fund --loglevel=error)

say "Python environment ($($PY --version))"
[ -x venv/bin/python ] || "$PY" -m venv venv
venv/bin/pip install -q --upgrade pip
venv/bin/pip install -q -r requirements.txt

say "Foul Play's code and its improvement history"
if [ ! -d bot/.git ]; then
  git clone -q bot.bundle bot
  for b in $(git -C bot for-each-ref --format='%(refname:strip=3)' refs/remotes/origin | grep -v '^HEAD$'); do
    [ "$b" = main ] || git -C bot branch -q "$b" "origin/$b"
  done
  git -C bot remote remove origin
fi
printf '.aider*\n.gemini/\nevidence_digest.md\n' >> bot/.git/info/exclude
git -C bot config user.name >/dev/null || git -C bot config user.name "Foul Play self-improvement"
git -C bot config user.email >/dev/null || git -C bot config user.email "selfplay@localhost"

say "Gemini CLI (free code-writing agent)"
mkdir -p agents
(cd agents && [ -f package.json ] || npm init -y >/dev/null)
(cd agents && npm install --no-audit --no-fund --loglevel=error "@google/gemini-cli@$GEMINI_CLI_VERSION")

if [ "$WITH_AIDER" = 1 ]; then
  say "Aider (for local models through Ollama, or other free APIs)"
  APY=$(pick_python 10 12 python3.12 python3.11 python3.10 python3)
  if [ -z "$APY" ]; then
    echo "Aider needs Python 3.10 to 3.12; skipping it."
  else
    [ -x agents/aider-venv/bin/aider ] || { "$APY" -m venv agents/aider-venv && agents/aider-venv/bin/pip install -q aider-chat; }
  fi
fi

say "Done"
cat <<'EOF'
Next:
  1. Sign in to Gemini CLI once (free with a Google account):  agents/node_modules/.bin/gemini
     (choose "Sign in with Google", finish in the browser, then type /quit)
  2. Check everything works without using any quota:            ./selftest.sh
  3. Start improving:                                             ./run.sh --iterations 20
See README.md for running with a local model instead.
EOF
