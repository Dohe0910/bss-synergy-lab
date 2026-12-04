#!/usr/bin/env bash
# Installs the public-Showdown watchdog (server/publicwatch.sh): it checks every 30 minutes which Champions BSS regulation the
# public Pokémon Showdown server offers, and sends a phone alert (the ntfy topic from install-rulewatch.sh) when that changes.
# Safe to run again. Needs no password-less sudo rules; it only reads the public server's format list.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
chmod +x "$ROOT/server/publicwatch.sh" "$ROOT/tools/public_formats.py"
mkdir -p "$ROOT/runs"
sudo tee /etc/systemd/system/bss-publicwatch.service >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab: which Champions BSS regulation does the public Showdown server offer?
After=network-online.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$ROOT
ExecStart=/bin/sh -c '$ROOT/server/publicwatch.sh >> $ROOT/runs/publicwatch.out 2>&1'
UNIT
sudo tee /etc/systemd/system/bss-publicwatch.timer >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab public Showdown check every 30 minutes

[Timer]
OnCalendar=*:0/30
RandomizedDelaySec=120
Persistent=true

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-publicwatch.timer
echo "First check (takes a few seconds)..."
sudo systemctl start bss-publicwatch.service
echo
echo "The public Showdown server $("$ROOT/server/publicwatch.sh" --show)"
echo "Alerts go to your ntfy topic: $(cat "$ROOT/server/.ntfy_topic" 2>/dev/null || echo '(not set up: run server/install-rulewatch.sh)')"
