#!/usr/bin/env bash
# Starts a new rule set (for example a new Regulation). The page keeps every battle played under the current rules,
# day after day, and starts again from zero only when you run this. Older battles stay in runs/ and are simply no longer
# counted (each batch remembers the rules it was played under), so nothing is lost.
#
#   tools/new_ruleset.sh gen9championsbssregmd "Regulation M-D"
#   tools/new_ruleset.sh <showdown format id> "<short name>" ["<full name for the page header>"]
#
# What it does: writes data/ruleset.json, starts the new set pool from the current one (tools/update_sets.sh then refreshes it
# from Smogon's statistics; Showdown's validator rejects anything illegal in the new rules), and queues the first batches
# for the new rules, played by Bocaj's champion. The page keeps showing its last version until 500 battles exist under the
# new rules, so it never shows an almost empty page.
# Needs Showdown (ps/) to know the format: if it does not, update Showdown first (see server/setup.sh, PS_COMMIT).
set -euo pipefail
cd "$(dirname "$0")/.."
ID=${1:?usage: tools/new_ruleset.sh <showdown format id, e.g. gen9championsbssregmd> "<short name, e.g. Regulation M-D>"}
SHORT=${2:?give the short name, e.g. "Regulation M-D"}
NAME=${3:-"Pokémon Champions Battle Stadium Singles, $SHORT"}
[[ "$ID" =~ ^gen9[a-z0-9]+$ ]] || { echo "the format id looks wrong: $ID (expected something like gen9championsbssregmd)"; exit 1; }
CUR=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")
[ "$ID" != "$CUR" ] || { echo "$ID is already the current rule set"; exit 1; }
if [ -d ps/dist ]; then
  node -e "const {Dex}=require('./ps/dist/sim'); process.exit(Dex.formats.get('$ID').exists?0:1)" || {
    echo "Showdown does not know the format $ID. Update Showdown to a version that has it first."; exit 1; }
else
  echo "(ps/ is not installed here, so the format name was not checked)"
fi
SUFFIX=${ID#gen9championsbss}; SUFFIX=${SUFFIX#gen9}
SETS="data/sets_${SUFFIX}.json"
CURSETS=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['sets'])")
[ -f "$SETS" ] || cp "$CURSETS" "$SETS"
ID="$ID" SHORT="$SHORT" NAME="$NAME" SETS="$SETS" python3 - <<'PY'
import json, os
json.dump({"id": os.environ["ID"], "name": os.environ["NAME"], "short": os.environ["SHORT"], "sets": os.environ["SETS"]},
          open("data/ruleset.json", "w"), indent=1, ensure_ascii=False)
PY
# Foul Play looks up its opponent statistics under the format's name and cannot download them for a brand new format
# (Smogon has none yet), so the new format starts from a copy of the old one's statistics and set data
SD=selfimprove/shared_data
if [ -f "$SD/smogon_stats_cache/$CUR-0.json" ] && [ ! -f "$SD/smogon_stats_cache/$ID-0.json" ]; then
  cp "$SD/smogon_stats_cache/$CUR-0.json" "$SD/smogon_stats_cache/$ID-0.json"
fi
if [ -d "$SD/pkmn_sets_cache/$CUR" ] && [ ! -d "$SD/pkmn_sets_cache/$ID" ]; then
  cp -r "$SD/pkmn_sets_cache/$CUR" "$SD/pkmn_sets_cache/$ID"
fi
# the bot that plays the new rules is the champion at this moment, written down by name so that both batches use the SAME
# bot even if the self-improvement loop crowns a new champion in between (change the name by hand to switch bots)
CHAMP=$(python3 -c "import json;print(json.load(open('selfimprove/runs/evolve/state.json'))['champion'])" 2>/dev/null || echo champion)
[ -d "selfimprove/versions/$CHAMP" ] || CHAMP=champion
{ echo; echo "# New rule set $SHORT ($ID): the page starts again from these batches"
  echo "--batch ${SUFFIX}-a01 --pairs 300 --seed 1 --focus data/focus.txt --version $CHAMP --workers 2"
  echo "--batch ${SUFFIX}-a02 --pairs 4000 --seed 2 --version $CHAMP --workers 2"; } >> server/queue.txt
echo "Rule set is now $ID ($SHORT). Set pool starts from $SETS. Bot for the new rules: $CHAMP."
echo "Next: tools/update_sets.sh (refresh the sets), commit and push, then on the server: git pull && sudo systemctl restart bss-battles"
