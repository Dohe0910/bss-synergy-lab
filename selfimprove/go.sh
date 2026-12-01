#!/usr/bin/env bash
# Shift-free launcher: puts Rust on the path, then runs the one-time setup.
cd "$(dirname "$0")"
export PATH="$HOME/.cargo/bin:$PATH"
sudo rm -f /usr/local/bin/cargo /usr/local/bin/rustc /usr/local/bin/rustup
command -v cargo >/dev/null || { echo "cargo not found in $HOME/.cargo/bin"; exit 1; }
cargo --version
exec ./setup.sh "$@"
