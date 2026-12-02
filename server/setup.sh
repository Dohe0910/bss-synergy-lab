#!/usr/bin/env bash
# One-time setup of the BSS Synergy Lab battle server on Ubuntu Server (24.04 or newer).
# Run from the repository folder:   sudo -v && server/setup.sh
# Installs: Pokémon Showdown (Champions engine), Foul Play and its search engine, the team builder,
# the analysis tools, and the background services that keep battles and replay collection running
# through reboots and power cuts. Safe to run again: it skips what is already done.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
mkdir -p "$ROOT/runs"
PS_COMMIT=1ce9b34f971867b1c63689b167641d9ec552a985          # Pokémon Showdown with the Champions engine
FOULPLAY_COMMIT=8f541f8                                       # Foul Play with Champions and BSS support
ENGINE_COMMIT=f7b147f13637ceecc1b0d1e9172ec232af4d45d0        # poke-engine with the BSS feature
say() { printf '\n== %s\n' "$*"; }

say "System packages"
sudo apt-get update -q
sudo apt-get install -y -q git curl build-essential pkg-config python3 python3-venv python3-dev ca-certificates
if ! command -v node >/dev/null || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 20 ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
  sudo apt-get install -y -q nodejs
fi
if ! command -v cargo >/dev/null; then
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
fi
# shellcheck disable=SC1091
source "$HOME/.cargo/env"

say "Pokémon Showdown (the referee)"
[ -d ps/.git ] || git clone --filter=blob:none https://github.com/smogon/pokemon-showdown.git ps
git -C ps checkout -q "$PS_COMMIT"
(cd ps && npm install --no-audit --no-fund --loglevel=error && node build)
[ -f ps/config/config.js ] || cp ps/config/config-example.js ps/config/config.js
# keep a log of every challenge battle: the runner reads results from these logs
sed -i 's/^exports.logchallenges = false;/exports.logchallenges = true;/' ps/config/config.js

say "Foul Play (the battle AI)"
[ -d foul-play/.git ] || git clone https://github.com/pmariglia/foul-play.git foul-play
git -C foul-play checkout -q -- . && git -C foul-play checkout -q "$FOULPLAY_COMMIT"
git -C foul-play apply "$ROOT/server/foulplay_local.patch"   # log in to the local server directly
[ -x foul-play/venv/bin/python ] || python3 -m venv foul-play/venv
foul-play/venv/bin/pip install -q --upgrade pip
foul-play/venv/bin/pip install -q requests==2.33.0 websockets==14.1 python-dateutil==2.8.0 numpy scipy

say "poke-engine (Foul Play's search engine), built for Champions BSS"
[ -d poke-engine/.git ] || git clone https://github.com/pmariglia/poke-engine.git poke-engine
git -C poke-engine checkout -q "$ENGINE_COMMIT"
foul-play/venv/bin/pip uninstall -y -q poke-engine 2>/dev/null || true
foul-play/venv/bin/pip install -q --no-cache-dir ./poke-engine/poke-engine-py \
  --config-settings="build-args=--features poke-engine/bss --no-default-features"

say "Background services"
USER_NAME=$(id -un)
for unit in server/systemd/*; do
  sed -e "s#@ROOT@#$ROOT#g" -e "s#@USER@#$USER_NAME#g" "$unit" | sudo tee "/etc/systemd/system/$(basename "$unit")" >/dev/null
done
sudo systemctl daemon-reload
sudo systemctl enable --now bss-showdown.service bss-battles.service bss-replays.timer

say "Keep running with the lid closed"
sudo mkdir -p /etc/systemd/logind.conf.d
printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\n' | \
  sudo tee /etc/systemd/logind.conf.d/bss-lid.conf >/dev/null
sudo systemctl restart systemd-logind || true

say "Done"
echo "Battles run from server/queue.txt. Check progress with:  server/status.sh"
