#!/usr/bin/env bash
# Runs the daily Champions digest (tools/champions_digest.py) with the free AI keys saved in ~/.bss-keys.
cd "$(dirname "$0")/.."
if [ -f "$HOME/.bss-keys" ]; then set -a; . "$HOME/.bss-keys"; set +a; fi
exec python3 tools/champions_digest.py "$@"
