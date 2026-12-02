#!/usr/bin/env bash
# Make normal SSH work over Tailscale: turn off Tailscale's own SSH, make sure openssh-server runs.
set -e
sudo tailscale set --ssh=false
if ! systemctl list-unit-files ssh.service | grep -q ssh.service; then
  sudo apt-get install -y openssh-server
fi
sudo systemctl enable --now ssh
echo
echo "ssh service: $(systemctl is-active ssh)"
echo "tailscale address: $(tailscale ip -4)"
echo "Now on the laptop run:  ssh $USER@server0910"
