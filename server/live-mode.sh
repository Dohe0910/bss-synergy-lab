#!/usr/bin/env bash
# Switches Bocaj's live bot between challenges only and also searching the ladder, then restarts it.
#   server/live-mode.sh challenges    only plays people who challenge it (the safe default)
#   server/live-mode.sh ladder        also searches the ladder (only for a bot Showdown staff have registered)
#   server/live-mode.sh               shows the current mode
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f server/live.env ] || { echo "run server/install-live.sh first"; exit 1; }
case "${1:-}" in
  challenges) M=accept_challenge ;;
  ladder) M=search_ladder ;;
  "") grep '^LIVE_MODE=' server/live.env; exit 0 ;;
  *) echo "use: challenges or ladder"; exit 1 ;;
esac
sed -i "s/^LIVE_MODE=.*/LIVE_MODE=$M/" server/live.env
sudo -n systemctl restart bss-live 2>/dev/null || sudo systemctl restart bss-live
echo "Live mode is now: $M"
