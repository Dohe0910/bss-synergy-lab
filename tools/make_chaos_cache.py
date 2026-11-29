"""Builds a Smogon 'chaos' stats file from pkmn/smogon's processed stats, so Foul Play can run where
smogon.com is unreachable. On the real server Foul Play downloads the chaos file itself.
    python3 make_chaos_cache.py <pkmn stats json> <out chaos json>"""
import json, re, sys
src, out = sys.argv[1], sys.argv[2]
s = json.load(open(src))
tid = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
data = {}
for name, p in s["pokemon"].items():
    n = p["count"]
    data[name] = {
        "Raw count": n,
        "Abilities": {tid(k): v * n for k, v in p["abilities"].items()},
        "Items": {("nothing" if k == "Nothing" else tid(k)): v * n for k, v in p["items"].items()},
        "Moves": {tid(k): v * n for k, v in p["moves"].items()},
        "Spreads": {k: v * n for k, v in p["spreads"].items()},
        "Tera Types": {"nothing": n},
        "Teammates": {k: v * n for k, v in p.get("teammates", {}).items()},
        "Checks and Counters": {k: {"n": v[0], "p": v[1], "d": v[2]} for k, v in p.get("counters", {}).items()},
    }
json.dump(data, open(out, "w"))  # Foul Play caches only the "data" part of the chaos file
print(len(data), "Pokémon written to", out)
