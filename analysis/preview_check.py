"""Compares Foul Play's team preview choices with real players'.

    python3 analysis/preview_check.py [--min-teams 30]

Reads analysis/battles.jsonl (Foul Play's battles) and replays/data/preview.csv (from Showdown replays,
made by replays/parse_replays.py). For every Pokémon seen often enough in both, compares:
  pick rate  how often it is brought when it is on the six
  lead rate  how often it leads when brought
and writes analysis/preview_check.csv, sorted by the biggest pick-rate gap. Large gaps point at
Pokémon Foul Play undervalues (benches too often) or overvalues at team preview: the places where
changes to its team preview search are most likely to help. Gaps are only signals: real players
choose their six around their three, which random teams don't do.
"""
import argparse, collections, csv, json, math, os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ap = argparse.ArgumentParser()
ap.add_argument("--min-teams", type=int, default=30)
a = ap.parse_args()

fp = collections.defaultdict(lambda: collections.Counter())
for line in open(os.path.join(ROOT, "analysis", "battles.jsonl")):
    b = json.loads(line)
    for s in "AB":
        for sp in b[s]["team"]:
            fp[sp]["team"] += 1
        for i, sp in enumerate(b[s]["brought"]):
            fp[sp]["brought"] += 1
            fp[sp]["lead"] += i == 0

human = {r["pokemon"]: r for r in csv.DictReader(open(os.path.join(ROOT, "replays", "data", "preview.csv")))}
rows = []
for sp, c in fp.items():
    h = human.get(sp)
    if not h or c["team"] < a.min_teams or int(h["teams"]) < a.min_teams:
        continue
    fp_pick, h_pick = c["brought"] / c["team"], int(h["brought"]) / int(h["teams"])
    fp_lead = c["lead"] / c["brought"] if c["brought"] else 0
    h_lead = int(h["led"]) / int(h["brought"]) if int(h["brought"]) else 0
    se = math.sqrt(fp_pick * (1 - fp_pick) / c["team"] + h_pick * (1 - h_pick) / int(h["teams"])) or 1e-9
    rows.append({"pokemon": sp, "foulplay_pick": round(fp_pick, 3), "players_pick": round(h_pick, 3),
                 "pick_gap": round(fp_pick - h_pick, 3), "gap_z": round((fp_pick - h_pick) / se, 1),
                 "foulplay_lead": round(fp_lead, 3), "players_lead": round(h_lead, 3),
                 "foulplay_teams": c["team"], "players_teams": int(h["teams"])})
rows.sort(key=lambda r: r["pick_gap"])
out = os.path.join(ROOT, "analysis", "preview_check.csv")
with open(out, "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["pokemon"])
    w.writeheader()
    w.writerows(rows)
if rows:
    xs, ys = [r["foulplay_pick"] for r in rows], [r["players_pick"] for r in rows]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    corr = cov / math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys) or 1)
    print(f"{len(rows)} Pokémon compared; correlation of pick rates: {corr:.2f}")
    print("Foul Play brings these much less than players do:")
    for r in rows[:10]:
        print(f"  {r['pokemon']:18s} Foul Play {r['foulplay_pick']:.0%}  players {r['players_pick']:.0%}  (z {r['gap_z']})")
    print("...and these much more:")
    for r in rows[-10:][::-1]:
        print(f"  {r['pokemon']:18s} Foul Play {r['foulplay_pick']:.0%}  players {r['players_pick']:.0%}  (z {r['gap_z']})")
else:
    print("Not enough overlap yet: collect more replays or battles.")
print(f"-> {out}")
