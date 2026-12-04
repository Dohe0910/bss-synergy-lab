#!/usr/bin/env bash
# Rule-set watcher (runs every day, see server/install-rulewatch.sh).
# Pokémon Showdown lists every format in config/formats.ts and hides past regulations with "searchShow: false".
# This script reads Showdown's newest list from GitHub. If the current Champions BSS regulation is newer than the one
# in data/ruleset.json, it then asks the PUBLIC Showdown server (tools/public_formats.py) whether players can search for
# that regulation yet. GitHub gets new formats before the public server does, so it only switches once the public server
# offers the new regulation too; until then it waits and checks again the next night. If the public server cannot be read
# it changes nothing. When both agree, it switches by itself:
#   1. pauses the battle queue
#   2. updates the local Showdown to the newest version and restarts it
#   3. plays a 2-pair trial under the new rules with Bocaj's champion
#   4. runs tools/new_ruleset.sh (new rule set + first batches) and tools/update_sets.sh (fresh sets)
#   5. commits and pushes, then starts the queue again
# If any step fails it puts everything back as it was and sends a phone alert saying what failed.
# Alerts go to the free ntfy app (topic in server/.ntfy_topic, made by install-rulewatch.sh).
#   server/rulewatch.sh           check and switch if needed
#   DRY=1 server/rulewatch.sh     only check and say what it would do
set -uo pipefail
cd "$(dirname "$0")/.."
log() { echo "$(date -Is) $*"; }
notify() {
  log "$*"
  local t; t=$(cat server/.ntfy_topic 2>/dev/null || true)
  [ -n "$t" ] && curl -fsS -m 20 -H "Title: Bocaj rule watcher" -d "$*" "https://ntfy.sh/$t" >/dev/null 2>&1 || true
}

# always run the newest version of the scripts: pull first, and if anything changed start over with the new copy
before=$(git rev-parse HEAD)
git pull -q --rebase --autostash -X theirs >/dev/null 2>&1 || true
[ "$(git rev-parse HEAD)" = "$before" ] || exec "$0" "$@"

[ -d ps/.git ] || { log "ps/ (Showdown) is not installed here"; exit 1; }
ok=0
for i in 1 2 3 4 5 6; do
  git -C ps fetch -q origin master 2>/dev/null && { ok=1; break; }
  log "could not reach GitHub (try $i of 6); waiting 10 minutes"; sleep 600
done
[ "$ok" = 1 ] || { log "no connection for an hour; trying again tomorrow night"; exit 0; }
if ! NEW=$(git -C ps show origin/master:config/formats.ts | python3 tools/current_bss.py); then
  notify "Could not read Showdown's format list (it may have changed shape). Nothing was changed. Ask Claude to look at server/rulewatch.sh."
  exit 1
fi
NEW_ID=${NEW%%$'\t'*}; NEW_SHORT=${NEW#*$'\t'}
CUR_ID=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")
if [ "$NEW_ID" = "$CUR_ID" ]; then log "rules unchanged: $CUR_ID"; exit 0; fi

# GitHub has something newer. Is it live on the public server (where players and the live bot can actually use it)?
PUBPY=foul-play/venv/bin/python; [ -x "$PUBPY" ] || PUBPY=python3
PUB=""
for i in 1 2 3 4; do
  PUB=$("$PUBPY" tools/public_formats.py ${PUBFMT_FILE:+--file "$PUBFMT_FILE"}) && break
  PUB=""; [ "$i" = 4 ] && break
  log "could not read the public Showdown server's format list (try $i of 4); waiting ${PUB_WAIT:-300} seconds"; sleep "${PUB_WAIT:-300}"
done
if [ -z "$PUB" ]; then
  notify "GitHub has $NEW_SHORT but the public Showdown server could not be read (4 tries). Nothing was changed; still playing $CUR_ID. Trying again tomorrow night."
  exit 0
fi
IFS=$'\t' read -r PUB_KIND PUB_ID PUB_SHORT <<<"$PUB"
if [ "$PUB_KIND" != OK ] || [ "$PUB_ID" != "$NEW_ID" ]; then
  case "$PUB_KIND" in
    NONE) WHAT="lists no Champions BSS format for search yet" ;;
    OK)   WHAT="still offers $PUB_ID" ;;
    *)    WHAT="lists several Champions BSS formats ($PUB_ID)" ;;
  esac
  log "WAITING: Showdown's code on GitHub has $NEW_SHORT ($NEW_ID) but the public server $WHAT. Not switching; still playing $CUR_ID."
  exit 0
fi
if [ "${DRY:-0}" = 1 ]; then log "DRY RUN: GitHub and the public Showdown server both offer $NEW_ID ($NEW_SHORT); we play $CUR_ID. A real run would switch."; exit 0; fi

notify "New season: the public Showdown server now offers $NEW_SHORT ($NEW_ID), we play $CUR_ID. Switching now."
OLD_PS=$(git -C ps rev-parse HEAD)
STEP=""
restore() {
  notify "Switch to $NEW_SHORT FAILED at: $STEP. Put everything back; still playing $CUR_ID. Ask Claude to look at runs/rulewatch.out."
  git checkout -q -- data/ruleset.json server/queue.txt server/setup.sh 2>/dev/null
  [ -f "data/sets_${NEW_ID#gen9championsbss}.json" ] && ! git ls-files --error-unmatch "data/sets_${NEW_ID#gen9championsbss}.json" >/dev/null 2>&1 && rm -f "data/sets_${NEW_ID#gen9championsbss}.json"
  if [ "$(git -C ps rev-parse HEAD)" != "$OLD_PS" ]; then
    git -C ps checkout -q -f "$OLD_PS" && (cd ps && npm install --no-audit --no-fund --loglevel=error && node build) >/dev/null 2>&1
    sudo -n systemctl restart bss-showdown
  fi
  rm -rf runs/trules "selfimprove/shared_data/pkmn_sets_cache/$NEW_ID" "selfimprove/shared_data/smogon_stats_cache/$NEW_ID-0.json"
  sleep 15; sudo -n systemctl start bss-battles
  exit 1
}

STEP="pausing the battle queue"
sudo -n systemctl stop bss-battles || restore
STEP="updating Showdown"
git -C ps checkout -q -f origin/master && (cd ps && npm install --no-audit --no-fund --loglevel=error && node build) >/dev/null 2>&1 || restore
node -e "const {Dex}=require('./ps/dist/sim'); process.exit(Dex.formats.get('$NEW_ID').exists?0:1)" || { STEP="Showdown does not know $NEW_ID"; restore; }
STEP="restarting Showdown"
sudo -n systemctl restart bss-showdown || restore
sleep 20
STEP="the trial battles under $NEW_ID"
tools/seed_stats_cache.sh "$CUR_ID" "$NEW_ID" || restore   # Foul Play cannot download statistics for a format Smogon has none for yet
rm -rf runs/trules
foul-play/venv/bin/python -u runner/simulate.py --batch trules --pairs 2 --seed 1 --format "$NEW_ID" \
  --version champion --workers 1 --chunk 2 --chunk-timeout 1800 || restore
N=$(cat runs/trules/chunks/*.jsonl 2>/dev/null | wc -l)
[ "$N" -ge 2 ] || { STEP="the trial battles under $NEW_ID ($N of 4 played)"; restore; }
rm -rf runs/trules
STEP="tools/new_ruleset.sh"
tools/new_ruleset.sh "$NEW_ID" "$NEW_SHORT" || restore
tools/update_sets.sh || log "set refresh failed (Smogon statistics not reachable?); starting from the previous sets"
sed -i -E "s/^PS_COMMIT=[0-9a-f]+/PS_COMMIT=$(git -C ps rev-parse HEAD)/" server/setup.sh
STEP="committing and pushing"
git add -A data server/queue.txt server/setup.sh selfimprove/shared_data   # whole folders: a pattern that matches nothing would add nothing
git commit -qm "New rule set $NEW_SHORT ($NEW_ID), switched by server/rulewatch.sh" || restore
git pull -q --rebase --autostash -X theirs && git push -q || log "push failed; the switch is done here and will be pushed by the next page rebuild"
sudo -n systemctl start bss-battles
sudo -n systemctl try-restart bss-live 2>/dev/null || true   # the live bot plays the new format from now on
notify "Switched to $NEW_SHORT. Bocaj's champion is playing the first batches; the page keeps the $CUR_ID data until 500 new battles exist, then starts again."
