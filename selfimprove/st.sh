#!/usr/bin/env bash
# Shift-free launcher: Rust on the path, then the self-test.
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH"
command -v cargo >/dev/null || { echo "cargo not found"; exit 1; }
./selftest.sh "$@"
rc=$?
echo "---- last lines of the self-test log ----"
tail -n 25 runs/selftest/evolve.out 2>/dev/null
exit $rc
