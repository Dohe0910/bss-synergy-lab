#!/usr/bin/env bash
# Shows what the battle server is doing.
cd "$(dirname "$0")/.."
echo "== Services"
systemctl is-active bss-showdown.service bss-battles.service bss-replays.timer | paste -d' ' <(printf 'showdown\nbattles\nreplays-timer\n') -
echo "== Battle queue"
while IFS= read -r line; do
  [[ -z "$line" || "$line" == \#* ]] && continue
  b=$(sed -E 's/.*--batch ([^ ]+).*/\1/' <<<"$line")
  if grep -qxF -- "$line" server/queue.done 2>/dev/null; then s=done; else s=waiting; fi
  if [ -f "runs/$b/pairs.jsonl" ]; then
    total=$(( $(wc -l < "runs/$b/pairs.jsonl") * 2 ))
    played=$(cat runs/$b/chunks/*.jsonl 2>/dev/null | wc -l)
    [ "$s" = waiting ] && s="playing $played/$total battles"
  fi
  echo "$b: $s"
done < server/queue.txt
echo "== Last messages"
tail -n 3 runs/*.out 2>/dev/null | tail -n 8
echo "== Replays collected: $(ls replays/raw 2>/dev/null | wc -l)"
echo "== Rules: $(python3 -c "import json;print(json.load(open('data/ruleset.json'))['short'])")  (watcher: $(tail -1 runs/rulewatch.out 2>/dev/null | cut -c27- || echo not installed))"
echo "== Public Showdown: $(server/publicwatch.sh --show 2>/dev/null)"
echo "== Champions digest: $(python3 tools/champions_digest.py --show 2>/dev/null)"
echo "== Leaderboard games: $(python3 replays/collect_leaderboard.py --show 2>/dev/null)"
echo "== Offline mode: $(server/offline.sh 2>/dev/null | head -1)"
echo "== Last internet outage: $(tail -1 server/outages.log 2>/dev/null | cut -c1-140 || true)"
echo "== Disk: $(df -h . | awk 'NR==2{print $4" free"}')"
