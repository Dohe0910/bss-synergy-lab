#!/usr/bin/env bash
# Installs Tailscale so you can reach this server from your own laptop (needs internet and sudo).
set -e
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh --hostname=server0910
echo
echo "Open the address printed above on your main laptop, sign in, and approve this machine."
echo "Then run:  tailscale ip -4"
