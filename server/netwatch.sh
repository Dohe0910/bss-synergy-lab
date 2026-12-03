#!/usr/bin/env bash
# Keeps the server reachable: if the internet is down for 3 checks in a row it restarts the network,
# and if Tailscale is not running it restarts that. Runs as a service (see install-netwatch.sh).
fails=0
down_since=0
ROOT=$(cd "$(dirname "$0")/.." && pwd)
log() { echo "$(date -Is) $*"; }
# an alert cannot be sent while the internet is down, so it goes out when the connection comes back, saying how long it was gone.
# Every outage is also written to server/outages.log (server/status.sh shows the last one).
announce_outage() {
  local mins=$(( ($(date +%s) - down_since) / 60 ))
  [ "$mins" -ge 2 ] || return 0
  local msg="Internet was down for $mins min (from $(date -d "@$down_since" '+%H:%M')); it is back now. Battles carry on; a live game in progress would have been lost."
  echo "$(date -Is) $msg" >> "$ROOT/server/outages.log"
  local t; t=$(cat "$ROOT/server/.ntfy_topic" 2>/dev/null || true)
  [ -n "$t" ] && curl -fsS -m 20 -H "Title: Bocaj server connection" -d "$msg" "https://ntfy.sh/$t" >/dev/null 2>&1 || true
}
while true; do
  if ping -c1 -W3 1.1.1.1 >/dev/null 2>&1 || ping -c1 -W3 8.8.8.8 >/dev/null 2>&1; then
    fails=0
    if [ "$down_since" -ne 0 ]; then announce_outage; down_since=0; fi
    tailscale status >/dev/null 2>&1 || { log "tailscale is down: restarting it"; systemctl restart tailscaled; sleep 20; }
  else
    [ "$down_since" -ne 0 ] || down_since=$(date +%s)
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
