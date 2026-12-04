#!/usr/bin/env bash
# Daily: fetch new public Champions BSS replays from Showdown and rebuild the training data from them.
#  1. every public replay of our current rule set (replays/collect_replays.py)
#  2. games of the best players on the ladder LEADERBOARD, names removed (replays/collect_leaderboard.py).
#     It follows the leaderboard of our rule set and, when it is different, of the format the PUBLIC server has open right now.
#     A problem there never stops the rest (|| true).
#  3. everything saved is turned into training data (replays/parse_replays.py)
cd "$(dirname "$0")/.."
mkdir -p replays/raw replays/data runs/leaderboard
OURS="$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")"
python3 replays/collect_replays.py --format "$OURS" --max 2000 --out replays/raw

PUBPY=python3; [ -x foul-play/venv/bin/python ] && PUBPY=foul-play/venv/bin/python
PUBLIC="$("$PUBPY" tools/public_formats.py 2>/dev/null | awk -F'\t' '$1=="OK"{print $2}')"
FORMATS=(--format "$OURS")
[ -n "$PUBLIC" ] && [ "$PUBLIC" != "$OURS" ] && FORMATS+=(--format "$PUBLIC")
python3 replays/collect_leaderboard.py "${FORMATS[@]}" --top 100 --pages "${LB_PAGES:-1}" --max 600 --out replays/raw \
    >> runs/leaderboard/run.out 2>&1 || echo "leaderboard collector: see runs/leaderboard/run.out (the rest carries on)"
tail -3 runs/leaderboard/run.out

python3 replays/parse_replays.py replays/raw --out replays/data
