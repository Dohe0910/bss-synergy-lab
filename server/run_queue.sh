#!/usr/bin/env bash
# Plays the batches listed in server/queue.txt, one after another, then rebuilds the analysis.
# Each line of queue.txt is the options for runner/simulate.py, e.g.
#   --batch b01 --pairs 300 --seed 1 --focus data/focus.txt
# A batch that finishes is recorded in server/queue.done. After a restart or power cut this script
# starts again and simulate.py carries on from the first unfinished chunk, so nothing is lost.
# Add a batch any time by adding a line to queue.txt.
cd "$(dirname "$0")/.."
PY=foul-play/venv/bin/python
WORKERS=${WORKERS:-3}   # gentle on the laptop: it runs hot with more
SEARCH_MS=${SEARCH_MS:-500}
touch server/queue.done
while true; do
  next=""
  while IFS= read -r line; do
    [[ -z "$line" || "$line" == \#* ]] && continue
    grep -qxF -- "$line" server/queue.done || { next="$line"; break; }
  done < <(cat server/queue.txt server/queue.auto 2>/dev/null)
  if [ -z "$next" ]; then
    # nothing left to play: queue another batch for the rules being played now, with whoever is champion at this moment,
    # so the page keeps growing and the newest champion plays it (queue.auto is this machine's own list, not in git)
    n=$(( $(wc -l < server/queue.auto 2>/dev/null || echo 0) + 1 ))
    rules=$(python3 -c "import json;print(json.load(open('data/ruleset.json'))['id'])")
    echo "--batch auto-$(date -u +%m%d)-$n --pairs 500 --seed $((100 + n)) --version champion --workers 2" >> server/queue.auto
    echo "$(date -Is) queue empty: added batch auto-$(date -u +%m%d)-$n (champion at this moment)"
    continue
  fi
  batch=$(sed -E 's/.*--batch ([^ ]+).*/\1/' <<<"$next")
  echo "$(date -Is) starting: $next"
  # shellcheck disable=SC2086
  if nice -n 10 $PY -u runner/simulate.py --workers "$WORKERS" --search-time-ms "$SEARCH_MS" $next >> "runs/$batch.out" 2>&1; then
    echo "$next" >> server/queue.done
    echo "$(date -Is) finished $batch; rebuilding the analysis"
    analysis/run_all.sh >> runs/analysis.out 2>&1 || echo "analysis failed: see runs/analysis.out"
  else
    echo "$(date -Is) $batch stopped with an error; retrying in 5 minutes"; sleep 300
  fi
done
