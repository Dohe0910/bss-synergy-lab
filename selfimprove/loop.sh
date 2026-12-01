#!/usr/bin/env bash
# Shift-free launcher: Rust on the path, then the self-improvement loop (arguments go to run.sh).
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH"
exec ./run.sh "$@"
