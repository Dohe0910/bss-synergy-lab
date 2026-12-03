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
  done < server/queue.txt
  if [ -z "$next" ]; then sleep 600; continue; fi
  batch=$(sed -E 's/.*--batch ([^ ]+).*/\1/' <<<"$next")
  echo "$(date -Is) starting: $next"
  # shellcheck disable=SC2086
  if nice -n 10 $PY -u runner/simulate.py $next --workers "$WORKERS" --search-time-ms "$SEARCH_MS" >> "runs/$batch.out" 2>&1; then
    echo "$next" >> server/queue.done
    echo "$(date -Is) finished $batch; rebuilding the analysis"
    analysis/run_all.sh >> runs/analysis.out 2>&1 || echo "analysis failed: see runs/analysis.out"
  else
    echo "$(date -Is) $batch stopped with an error; retrying in 5 minutes"; sleep 300
  fi
done
