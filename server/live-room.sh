#!/usr/bin/env bash
# Chooses a Showdown chat room for the live bot to sit in while it waits for challenges (it stays silent), then restarts it.
# People can then see "Bocaj AI" in that room's user list and click it to challenge.
#   server/live-room.sh lobby      sit in the Lobby
#   server/live-room.sh none       sit in no room (find it with "Find a user")
#   server/live-room.sh            shows the current choice
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f server/live.env ] || { echo "run server/install-live.sh first"; exit 1; }
case "${1:-}" in
  "") grep '^LIVE_ROOM=' server/live.env || echo "LIVE_ROOM not set: no room"; exit 0 ;;
  none) sed -i '/^LIVE_ROOM=/d' server/live.env ;;
  *) [[ "$1" =~ ^[a-z0-9-]+$ ]] || { echo "room names are lowercase letters, digits and dashes, like lobby"; exit 1; }
     sed -i '/^LIVE_ROOM=/d' server/live.env; echo "LIVE_ROOM=$1" >> server/live.env ;;
esac
sudo -n systemctl restart bss-live 2>/dev/null || sudo systemctl restart bss-live
echo "Live room is now: ${1}"
