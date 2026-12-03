#!/usr/bin/env bash
# Daily: fetch new public Champions BSS replays from Showdown and rebuild the training data from them.
cd "$(dirname "$0")/.."
mkdir -p replays/raw replays/data
python3 replays/collect_replays.py --format "$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")" --max 2000 --out replays/raw
python3 replays/parse_replays.py replays/raw --out replays/data
