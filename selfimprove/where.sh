#!/usr/bin/env bash
# What is the self-improvement loop doing?
cd "$(dirname "$0")"
echo "== service: $(systemctl is-active bss-improve 2>/dev/null)"
echo "== champion and iteration"
python3 -c "import json;s=json.load(open('runs/evolve/state.json'));print(s['champion'],'gen',s['champion_gen'],'next iteration',s['next_iter'])" 2>/dev/null
echo "== last messages"
tail -n 12 runs/evolve/evolve.out 2>/dev/null
journalctl -u bss-improve -n 5 --no-pager 2>/dev/null | cut -c1-160
