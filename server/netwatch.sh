#!/usr/bin/env bash
# Keeps the server reachable: if the internet is down for 3 checks in a row it restarts the network,
# and if Tailscale is not running it restarts that. Runs as a service (see install-netwatch.sh).
fails=0
log() { echo "$(date -Is) $*"; }
while true; do
  if ping -c1 -W3 1.1.1.1 >/dev/null 2>&1 || ping -c1 -W3 8.8.8.8 >/dev/null 2>&1; then
    fails=0
    tailscale status >/dev/null 2>&1 || { log "tailscale is down: restarting it"; systemctl restart tailscaled; sleep 20; }
  else
    fails=$((fails + 1))
    if [ "$fails" -ge 3 ]; then
      log "no internet for $fails checks: restarting the network"
      systemctl restart systemd-networkd; sleep 20
      tailscale status >/dev/null 2>&1 || systemctl restart tailscaled
      fails=0
    fi
  fi
  sleep 60
done
