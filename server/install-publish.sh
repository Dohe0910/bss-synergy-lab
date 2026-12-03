#!/usr/bin/env bash
# Installs the every-3-days page rebuild (bss-publish.timer). Needs the deploy key with write access first:
# server/deploykey.sh, then server/deploykey.sh finish.
set -e
ROOT=$(cd "$(dirname "$0")/.." && pwd)
chmod +x "$ROOT/server/publish_page.sh"
sudo tee /etc/systemd/system/bss-publish.service >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab: rebuild the page and push it to GitHub
After=network-online.target

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$ROOT
ExecStart=$ROOT/server/publish_page.sh
Nice=10
UNIT
sudo tee /etc/systemd/system/bss-publish.timer >/dev/null <<UNIT
[Unit]
Description=BSS Synergy Lab page rebuild every 3 days

[Timer]
OnCalendar=*-*-01/3 02:00:00 UTC
Persistent=true

[Install]
WantedBy=timers.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-publish.timer
systemctl list-timers bss-publish.timer --no-pager | head -3
