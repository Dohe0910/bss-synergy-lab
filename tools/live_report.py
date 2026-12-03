#!/usr/bin/env python3
"""Turns the live battle recordings (selfimprove/live-games/*.log, written by server/live_bot.py) into a report.
    python3 tools/live_report.py --bot "Bocaj AI"
Writes selfimprove/live-games/summary.jsonl (one line per battle; the recordings hold no opponent names) and
selfimprove/live-games/REPORT.md. Raw logs and names stay on this server."""
import argparse
import glob
import json
import os
import re
from collections import Counter

ap = argparse.ArgumentParser()
ap.add_argument("--bot", default=None, help="the bot's Showdown name (default: LIVE_USER from server/live.env)")
ap.add_argument("--dir", default=None)
a = ap.parse_args()
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
D = a.dir or os.path.join(ROOT, "selfimprove", "live-games")
bot = a.bot
if not bot:
    for line in open(os.path.join(ROOT, "server", "live.env")):
        if line.startswith("LIVE_USER="):
            bot = line.split("=", 1)[1].strip().strip("'\"").replace("\\ ", " ")
uid = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())

def species(s):
    return s.split(",")[0].strip()

rows = []
for f in sorted(glob.glob(os.path.join(D, "battle-*.log"))):
    room = os.path.basename(f)[:-4]
    players, winner, turns, tier = {}, None, 0, ""
    seen = {"p1": [], "p2": []}
    moves_by_bot, first_ts, last_ts = 0, None, None
    for line in open(f, errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("BOT "):
            _, ts, msg = line.split(" ", 2)
            ts = float(ts); first_ts = first_ts or ts; last_ts = ts
            if msg.startswith("/choose"):
                moves_by_bot += 1
            continue
        p = line.split("|")
        if len(p) < 2:
            continue
        if p[1] == "player" and len(p) > 3 and p[3]:
            players[p[2]] = p[3]
        elif p[1] == "tier" and len(p) > 2:
            tier = p[2]
        elif p[1] == "turn" and len(p) > 2 and p[2].isdigit():
            turns = max(turns, int(p[2]))
        elif p[1] == "win" and len(p) > 2:
            winner = p[2]
        elif p[1] in ("switch", "drag") and len(p) > 3:
            side = p[2][:2]
            sp = species(p[3])
            if side in seen and sp not in seen[side]:
                seen[side].append(sp)
    me = next((s for s, n in players.items() if uid(n) == uid(bot)), None)
    if not me or not winner:
        continue
    opp = "p2" if me == "p1" else "p1"
    opp_name = players.get(opp, "?")
    rows.append({"room": room, "format": tier, "turns": turns, "won": uid(winner) == uid(bot),
                                  "bot_used": seen[me], "opponent_used": seen[opp], "bot_choices": moves_by_bot,
                 "seconds": round(last_ts - first_ts) if first_ts else None})

with open(os.path.join(D, "summary.jsonl"), "w") as out:
    out.writelines(json.dumps(r) + "\n" for r in rows)
n, w = len(rows), sum(r["won"] for r in rows)
lines = [f"# Bocaj live games", "", f"{n} finished games, {w} won, {n - w} lost" + (f" ({100 * w / n:.0f}% won)" if n else ""), ""]
if rows:
    lines += ["| room | format | turns | result |", "|---|---|---|---|"]
    lines += [f"| {r['room']} | {r['format']} | {r['turns']} | {'won' if r['won'] else 'lost'} |" for r in rows[-30:]]
    lost = Counter(sp for r in rows if not r["won"] for sp in r["opponent_used"])
    if lost:
        lines += ["", "Opponent Pokémon seen most often in lost games: " + ", ".join(f"{k} ({v})" for k, v in lost.most_common(8))]
open(os.path.join(D, "REPORT.md"), "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
