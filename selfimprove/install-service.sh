#!/usr/bin/env bash
# Makes the loop start by itself at boot and restart after a power cut (needs sudo).
set -e
cd "$(dirname "$0")"; ROOT=$PWD
sudo tee /etc/systemd/system/bss-improve.service >/dev/null <<UNIT
[Unit]
Description=Foul Play self-improvement loop
After=network-online.target
Wants=network-online.target
[Service]
User=$(id -un)
WorkingDirectory=$ROOT
ExecStart=$ROOT/auto.sh
Restart=always
RestartSec=60
Nice=10
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-improve
echo "bss-improve is running. Check it with: ./where.sh"
