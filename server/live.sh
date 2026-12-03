#!/usr/bin/env bash
# Bocaj on the real Pokémon Showdown: logs in with the bot's own account and plays the current champion, one game at a time.
# Started by the bss-live service (server/install-live.sh). It rereads the rules, the champion and the team pool every time it starts
# (every night, and after a season switch).
#   LIVE_MODE=accept_challenge   (default) plays whoever challenges it, in the current format
#   LIVE_MODE=search_ladder      also searches the ladder: only after Showdown staff have registered the bot
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD
[ -f server/live.env ] || { echo "run server/install-live.sh first"; exit 1; }
# shellcheck disable=SC1091
source server/live.env
# the format to wait for: LIVE_FORMAT in server/live.env if set (server/live-format.sh), else the rule set the page uses
FORMAT=${LIVE_FORMAT:-$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")}
CHAMP=$(python3 -c "import json;print(json.load(open('selfimprove/runs/evolve/state.json'))['champion'])")
V="$ROOT/selfimprove/versions/$CHAMP"
[ -d "$V/code/foul-play" ] && [ -d "$V/site" ] || { echo "the champion $CHAMP has no build under selfimprove/versions"; exit 1; }
TEAMS="$ROOT/selfimprove/live-teams"
tools/make_live_teams.sh "$TEAMS" 20 || echo "could not make new teams; using the old ones"
ls "$TEAMS"/team*.txt >/dev/null
# wait for the connection (the service restarts this script, so a drop only pauses the bot)
until curl -fsS -m 15 -o /dev/null https://play.pokemonshowdown.com/; do echo "$(date -Is) no connection to Showdown; waiting"; sleep 30; done
echo "$(date -Is) Bocaj live: $LIVE_USER plays $FORMAT as $CHAMP ($LIVE_MODE)"
cd "$V/code/foul-play"
export PYTHONPATH="$V/site" FP_MCTS_ITERATIONS=20000 LIVE_LOG_DIR="$ROOT/selfimprove/live-games" LIVE_USER
# live_bot.py is run.py plus a recorder: every live battle is written to selfimprove/live-games (private, see tools/live_report.py)
exec "$ROOT/selfimprove/venv/bin/python" "$ROOT/server/live_bot.py" --websocket-uri ps \
  --ps-username "$LIVE_USER" --ps-password "$LIVE_PASS" \
  --bot-mode "${LIVE_MODE:-accept_challenge}" --pokemon-format "$FORMAT" \
  --team-name "$TEAMS" --search-time-ms 100 --run-count 1000000 --log-level INFO \
  ${LIVE_ROOM:+--room-name "$LIVE_ROOM"}
