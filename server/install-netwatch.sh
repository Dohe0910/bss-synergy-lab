#!/usr/bin/env bash
# Installs the network watchdog as a service that starts at boot and restarts itself.
set -e
ROOT=$(cd "$(dirname "$0")" && pwd)
chmod +x "$ROOT/netwatch.sh"
sudo tee /etc/systemd/system/bss-netwatch.service >/dev/null <<UNIT
[Unit]
Description=BSS server network watchdog
After=network.target

[Service]
ExecStart=$ROOT/netwatch.sh
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now bss-netwatch
echo "netwatch: $(systemctl is-active bss-netwatch)"
