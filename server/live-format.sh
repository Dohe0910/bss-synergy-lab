#!/usr/bin/env bash
# Chooses which Showdown format the live bot waits for challenges in, then restarts it.
#   server/live-format.sh gen9championsrandombattle   [Gen 9 Champions] Random Battle (experimental, untested with Bocaj)
#   server/live-format.sh auto                         back to the page's format (BSS, from data/ruleset.json)
#   server/live-format.sh                              shows the current choice
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f server/live.env ] || { echo "run server/install-live.sh first"; exit 1; }
case "${1:-}" in
  "") grep '^LIVE_FORMAT=' server/live.env || echo "LIVE_FORMAT not set: using the page's format"; exit 0 ;;
  auto) sed -i '/^LIVE_FORMAT=/d' server/live.env ;;
  gen9*) sed -i '/^LIVE_FORMAT=/d' server/live.env; echo "LIVE_FORMAT=$1" >> server/live.env ;;
  *) echo "use: a format id like gen9championsrandombattle, or auto"; exit 1 ;;
esac
sudo -n systemctl restart bss-live 2>/dev/null || sudo systemctl restart bss-live
echo "Live format is now: ${1}"
echo "Reminder: the texts Bocaj sends in private messages name a format. Check that server/live-greeting.txt and server/live-back.txt still say the right one."
