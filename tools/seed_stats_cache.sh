#!/usr/bin/env bash
# Foul Play looks up its opponent statistics under the format's name and cannot download them for a brand new format
# (Smogon has none yet), so the new format starts from a copy of the old one's statistics and set data.
#   tools/seed_stats_cache.sh gen9championsbssregmc gen9championsbssregmd
# Safe to run again; it never overwrites an existing copy. Used by server/rulewatch.sh (before its trial battles) and
# tools/new_ruleset.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
OLD=${1:?usage: tools/seed_stats_cache.sh <old format id> <new format id>}
NEW=${2:?usage: tools/seed_stats_cache.sh <old format id> <new format id>}
SD=selfimprove/shared_data
if [ -f "$SD/smogon_stats_cache/$OLD-0.json" ] && [ ! -f "$SD/smogon_stats_cache/$NEW-0.json" ]; then
  cp "$SD/smogon_stats_cache/$OLD-0.json" "$SD/smogon_stats_cache/$NEW-0.json"
fi
if [ -d "$SD/pkmn_sets_cache/$OLD" ] && [ ! -d "$SD/pkmn_sets_cache/$NEW" ]; then
  cp -r "$SD/pkmn_sets_cache/$OLD" "$SD/pkmn_sets_cache/$NEW"
fi
