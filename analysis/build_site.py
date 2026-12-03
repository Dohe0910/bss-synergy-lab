"""Builds the BSS Synergy Lab page from the Foul Play battles.

Inputs (analysis/run_all.sh makes them): analysis/battles.jsonl, team_report.json, model.json, site_data.json,
and Showdown's saved battle logs (for the sample battle logs).
Output: site/index.html, the page body ready to publish (the publisher adds the document skeleton),
and site/preview.html, a full document to open in a browser.

    python3 analysis/build_site.py
"""
import json, math, os, random

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
A = os.path.join(ROOT, "analysis")
battles = [json.loads(l) for l in open(os.path.join(A, "battles.jsonl"))]
rep = json.load(open(os.path.join(A, "team_report.json")))
model = json.load(open(os.path.join(A, "model.json")))
sd = json.load(open(os.path.join(A, "site_data.json")))
rules = json.load(open(os.path.join(ROOT, "data", "ruleset.json")))   # the rule set being played now
sets_meta = json.load(open(os.path.join(ROOT, rules["sets"])))


def wilson_lo(w, n, z=1.96):
    if not n:
        return 0.0
    p = w / n
    d = 1 + z * z / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


n = len(battles)
margin = lambda b: b[b["winner"]]["hp"] / 3
margin_hist = [0] * 10
turn_hist = [0] * 30
for b in battles:
    margin_hist[min(9, int(margin(b) * 10))] += 1
    turn_hist[min(29, max(1, b["turns"] or 1) - 1)] += 1

names = sorted(sd["pokemon"])
NEW = lambda: dict(team=0, teamWins=0, brought=0, wins=0, lead=0, marginSum=0.0, close=0, closeWins=0, mega=0, megaWins=0, stone=0)
rec = {e: NEW() for e in names}
mu = {}
for b in battles:
    m = margin(b)
    for s, o in (("A", "B"), ("B", "A")):
        won = b["winner"] == s
        for e in b[s]["team"]:
            r = rec.setdefault(e, NEW())
            r["team"] += 1
            r["teamWins"] += won
        for k, e in enumerate(b[s]["brought"]):
            r = rec.setdefault(e, NEW())
            r["brought"] += 1
            r["wins"] += won
            r["lead"] += k == 0
            r["marginSum"] += (b[s]["hp"] / 3) if won else -(b[o]["hp"] / 3)
            if m < 0.2:
                r["close"] += 1
                r["closeWins"] += won
            r["mega"] += b[s]["mega"] == e
            r["megaWins"] += b[s]["mega"] == e and won
            r["stone"] += e in b[s].get("stone", [])
            for y in b[o]["brought"]:
                v = mu.setdefault((e, y), [0, 0])
                v[0] += 1
                v[1] += won

fitrow = {p["name"]: p for p in rep["pokemon"]}
pokemon = []
for e in names:
    r, info, f = rec[e], sd["pokemon"][e], fitrow.get(e)
    if not r["team"]:
        continue
    br = r["brought"]
    first = info["forms"][0]["sets"][0]
    pokemon.append({
        "name": e, "types": info["types"], "team": r["team"], "brought": br,
        "pickRate": round(br / r["team"], 4), "wins": r["wins"], "losses": br - r["wins"],
        "winRate": round(r["wins"] / br, 4) if br else 0, "winRateLo": round(wilson_lo(r["wins"], br), 4),
        "teamWinRate": round(r["teamWins"] / r["team"], 4), "avgMargin": round(r["marginSum"] / br, 4) if br else 0,
        "leadRate": round(r["lead"] / br, 4) if br else 0, "closeGames": r["close"], "closeWins": r["closeWins"],
        "megaRate": round(r["mega"] / br, 4) if br and info["hasStone"] else 0,
        "stoneRate": round(r["stone"] / br, 4) if br and info["hasStone"] else 0,
        "megaGames": r["mega"], "megaWins": r["megaWins"], "source": first["source"],
        "atk": max(f_["atk"] for f_ in info["forms"]),
        "solo": f["solo"] if f else None, "soloSe": f["soloSe"] if f else None,
        "fit": f["fit"] if f else None, "fitSe": f["fitSe"] if f else None,
        "fitDrivers": f["fitDrivers"] if f else [], "total": f["total"] if f else None,
    })
pidx = {p["name"]: i for i, p in enumerate(pokemon)}
matchups = [[pidx[x], pidx[y], g, w] for (x, y), (g, w) in mu.items() if g >= 3 and x in pidx and y in pidx]

mi = {e: i for i, e in enumerate(model["names"])}
checker = {
    "featureNames": model["featureNames"], "ctrl": model["ctrl"], "fitIdx": model["fitIdx"], "mu": model["mu"], "sd": model["sd"],
    "w": model["w"], "c": model["c"], "meanTeamSolo": model["meanTeamSolo"],
    "solo": [model["solo"][mi[p["name"]]] if p["name"] in mi else 0 for p in pokemon],
}
labels = {f["key"]: [f["label"], f["desc"]] for f in rep["features"] + rep["controls"]}

# sample battle logs, as Foul Play played them: half close games
rng = random.Random(7)
pool = [b for b in battles if b.get("log") and os.path.exists(os.path.join(ROOT, b["log"]))]
close = [b for b in pool if margin(b) < 0.2]
rest = [b for b in pool if margin(b) >= 0.2]
pick = rng.sample(close, min(30, len(close))) + rng.sample(rest, min(30, len(rest)))
pick.sort(key=lambda b: (b["batch"], b["g"]))
KEEP = ("turn", "move", "switch", "drag", "faint", "-damage", "-heal", "-supereffective", "-crit", "-mega", "-boost",
        "-unboost", "-status", "win", "-weather", "-fieldstart", "-sidestart", "cant", "-miss", "-immune", "-resisted")
samples = []
for b in pick:
    d = json.load(open(os.path.join(ROOT, b["log"])))
    log = [l for l in d["log"] if l.split("|")[1:2] and l.split("|")[1] in KEEP]
    samples.append({"seed": f'{b["batch"]}-{b["g"]}', "winner": b["winner"], "turns": b["turns"], "log": log,
                    **{s: {"team": b[s]["team"], "brought": b[s]["brought"], "alive": b[s]["alive"], "hp": b[s]["hp"],
                           "mega": b[s]["mega"], "stone": b[s].get("stone", [])} for s in "AB"}})

src = {p["name"]: p["source"] for p in pokemon}
D = {
    "battles": n, "pairs": rep["overview"]["pairs"], "pokemonCount": len(pokemon),
    "format": rules["name"], "rulesShort": rules["short"],
    "setsFrom": f"Smogon's ladder statistics for {sets_meta.get('statsMonth', '')}",
    "botVersions": [{"model": m, "gen": next((b.get("model_gen") for b in battles if b.get("model", "gen0") == m and b.get("model_gen") is not None), 0 if m == "gen0" else None),
                "battles": sum(b.get("model", "gen0") == m for b in battles)}
               for m in sorted(set(b.get("model", "gen0") for b in battles), key=lambda m: (m != "gen0", m))],
    "searchIter": next((b.get("search_iterations") for b in battles if b.get("search_iterations")), None),
    "searchMs": max(set(b.get("search_time_ms", 500) for b in battles), key=lambda v: sum(b.get("search_time_ms") == v for b in battles)),
    "avgTurns": round(sum((b["turns"] or 0) for b in battles) / n, 2),
    "closeShare": round(sum(margin(b) < 0.2 for b in battles) / n, 4),
    "sweepShare": round(sum(b[b["winner"]]["hp"] >= 2.999 for b in battles) / n, 4),
    "pairsSplit": rep["overview"]["pairsSplit"], "megaShare": rep["overview"]["megaShare"],
    "marginHist": margin_hist, "turnHist": turn_hist,
    "pokemon": pokemon, "matchups": matchups,
    "sets": {p["name"]: sd["pokemon"][p["name"]] for p in pokemon}, "chart": sd["chart"], "types": sd["types"],
    "sourceCounts": {k: sum(1 for v in src.values() if v == k) for k in set(src.values())},
    "checker": checker, "labels": labels,
    "features": rep["features"], "controls": rep["controls"], "models": rep["models"], "fitOverRaw": rep["fitOverRaw"],
    "calibration": rep["calibration"], "bestTeams": rep["bestTeams"], "worstTeams": rep["worstTeams"],
    "randomTeams": rep["randomTeams"], "samples": samples,
}
tpl = open(os.path.join(ROOT, "site", "template.html")).read()
feat = open(os.path.join(ROOT, "sim", "feat.js")).read().replace("if (typeof module !== 'undefined') module.exports = {teamFeatures};", "")
html = tpl.replace("/*FEAT*/", feat).replace("/*DATA*/null", json.dumps(D, ensure_ascii=False, separators=(",", ":")))
open(os.path.join(ROOT, "site", "index.html"), "w").write(html)
open(os.path.join(ROOT, "site", "preview.html"), "w").write(
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    '<style>body{margin:0}[hidden]{display:none!important}</style></head><body>' + html + "</body></html>")
print(f"site/index.html: {len(html) / 1e6:.2f} MB, {n} battles, {len(pokemon)} Pokémon, {len(matchups)} matchups, {len(samples)} logs")
