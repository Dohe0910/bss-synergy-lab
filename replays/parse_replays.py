"""Turns saved Showdown replays into training data for Foul Play.

    python3 parse_replays.py replays/ --out data/

Writes:
  battles.jsonl     one line per battle: rating, winner, both sixes, the three each side brought (lead
                    first), Mega Evolution, turns, and every revealed move, item and ability
  decisions.jsonl   one line per choice a player made: turn, side, what was active on both sides,
                    HP left, and the choice (a move or a switch). This is what a model that learns
                    decisions trains on.
  preview.csv       per Pokémon: teams it was on, times brought, times led, wins when brought
  revealed_sets.csv per Pokémon: how often each move, item and ability was revealed in battle
Uses only the Python standard library.
"""
import argparse, collections, csv, json, os, re


def species_of(details):
    return details.split(",")[0].strip()


def hp_fraction(token):
    """Share of full HP in a log's HP text. Understood: '37/100', '4/48y', '100g' (a percent with a colour letter: g, y or r),
    '0 fnt' and '37/100 par'. Raises ValueError for anything else, so a strange log is reported and skipped, not guessed."""
    if "fnt" in str(token):
        return 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?:/(\d+(?:\.\d+)?))?[a-z]?", str(token).strip().split(" ")[0])
    if not m:
        raise ValueError("unreadable HP '%s'" % token)
    full = float(m.group(2) or 100)
    return float(m.group(1)) / full if full else 0.0


def parse(rep, brought_order=None):
    """brought_order: {side: [species, ...]} when the team choice is known (Showdown's own logs)."""
    log = rep["log"].split("\n")
    names, six, brought, nick, hp = {}, {"p1": [], "p2": []}, {"p1": [], "p2": []}, {}, {}
    active = {"p1": None, "p2": None}
    revealed = collections.defaultdict(lambda: {"moves": set(), "item": None, "ability": None})
    mega, decisions = {}, []
    turn, winner = 0, None
    fainted = set()  # sides whose active Pokémon fainted: their next switch is a forced replacement
    for line in log:
        p = line.split("|")
        if len(p) < 2:
            continue
        t = p[1]
        if t == "player" and len(p) > 3 and p[3]:
            names[p[2]] = p[3]
        elif t == "poke":
            six[p[2]].append(species_of(p[3]))
        elif t in ("switch", "drag", "replace"):
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            sp = species_of(p[3])
            base = re.sub(r"-Mega(-[XYZ])?$", "", sp)
            nick[(side, nk)] = base
            if base not in brought[side]:
                brought[side].append(base)
            if t == "switch" and turn > 0:
                decisions.append({"turn": turn, "side": side, "choice": "switch", "target": base,
                                  "forced": side in fainted})
            fainted.discard(side)
            active[side] = base
            hp[(side, base)] = p[4] if len(p) > 4 else "100/100"
        elif t == "move":
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            sp = nick.get((side, nk), nk)
            revealed[sp]["moves"].add(p[3])
            if "[from]" not in line:  # not a called move (e.g. from Sleep Talk or Copycat)
                opp = "p2" if side == "p1" else "p1"
                decisions.append({"turn": turn, "side": side, "choice": "move", "target": p[3], "user": sp,
                                  "foe": active[opp], "userHP": hp.get((side, sp)), "foeHP": hp.get((opp, active[opp]))})
        elif t in ("-damage", "-heal") and len(p) > 3:
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            sp = nick.get((side, nk))
            if sp:
                hp[(side, sp)] = p[3]
        elif t in ("-item", "-enditem") and len(p) > 3:
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            sp = nick.get((side, nk))
            if sp and not revealed[sp]["item"] and "[from] move:" not in line:
                revealed[sp]["item"] = p[3]
        elif t == "-ability" and len(p) > 3:
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            sp = nick.get((side, nk))
            if sp and "[from]" not in line:
                revealed[sp]["ability"] = p[3]
        elif t == "-mega" and len(p) > 3:
            side, nk = p[2][:2], p[2].split(": ", 1)[1]
            mega[side] = nick.get((side, nk))
            if mega[side] and len(p) > 4:
                revealed[mega[side]]["item"] = p[4]
        elif t == "faint":
            fainted.add(p[2][:2])
        elif t == "turn":
            turn = int(p[2])
        elif t == "win":
            winner = next((s for s, n in names.items() if n == p[2]), None)
    if brought_order:
        for side, lst in brought_order.items():
            brought[side] = list(lst)
    def left(side):  # share of the side's total HP still standing at the end, over the Pokémon it brought
        tot = sum(hp_fraction(hp.get((side, sp), "100/100")) for sp in brought[side])
        return round(tot / 3, 4)
    sides = {s: {"player": names.get(s), "six": six[s], "brought": brought[s], "mega": mega.get(s),
                 "hpLeft": left(s), "alive": sum(1 for sp in brought[s] if hp_fraction(hp.get((s, sp), "100/100")) > 0)}
             for s in ("p1", "p2")}
    return {
        "id": rep["id"], "format": rep.get("format"), "rating": rep.get("rating"), "uploadtime": rep.get("uploadtime"),
        "source": rep.get("source"), "rank_bucket": rep.get("rank_bucket"),   # set by collect_leaderboard.py
        "winner": winner, "turns": turn, **sides,
        "revealed": {k: {"moves": sorted(v["moves"]), "item": v["item"], "ability": v["ability"]} for k, v in revealed.items()},
    }, decisions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("replays")
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    prev = collections.defaultdict(lambda: collections.Counter())
    sets = collections.defaultdict(lambda: {"n": 0, "moves": collections.Counter(), "items": collections.Counter(), "abilities": collections.Counter()})
    n = bad = 0
    with open(os.path.join(a.out, "battles.jsonl"), "w") as fb, open(os.path.join(a.out, "decisions.jsonl"), "w") as fd:
        for f in sorted(os.listdir(a.replays)):
            if not f.endswith(".json"):
                continue
            try:
                b, dec = parse(json.load(open(os.path.join(a.replays, f))))
            except Exception as e:
                bad += 1
                print(f"skipped {f}: {e}")
                continue
            if not b["winner"] or len(b["p1"]["six"]) != 6 or len(b["p2"]["six"]) != 6:
                bad += 1  # forfeits before team preview, or unfinished logs
                continue
            n += 1
            fb.write(json.dumps(b) + "\n")
            for d in dec:
                d["battle"] = b["id"]
                d["won"] = d["side"] == b["winner"]
                fd.write(json.dumps(d) + "\n")
            for s in ("p1", "p2"):
                won = b["winner"] == s
                for sp in b[s]["six"]:
                    prev[re.sub(r"-Mega(-[XYZ])?$", "", sp)]["team"] += 1
                for i, sp in enumerate(b[s]["brought"]):
                    c = prev[sp]
                    c["brought"] += 1
                    c["lead"] += i == 0
                    c["wins"] += won
            for sp, r in b["revealed"].items():
                s = sets[sp]
                s["n"] += 1
                s["moves"].update(r["moves"])
                if r["item"]:
                    s["items"][r["item"]] += 1
                if r["ability"]:
                    s["abilities"][r["ability"]] += 1
    with open(os.path.join(a.out, "preview.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pokemon", "teams", "brought", "pick_rate", "led", "wins_when_brought", "win_rate_when_brought"])
        for sp, c in sorted(prev.items(), key=lambda x: -x[1]["team"]):
            w.writerow([sp, c["team"], c["brought"], round(c["brought"] / c["team"], 3) if c["team"] else "",
                        c["lead"], c["wins"], round(c["wins"] / c["brought"], 3) if c["brought"] else ""])
    with open(os.path.join(a.out, "revealed_sets.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["pokemon", "battles_seen", "kind", "name", "share"])
        for sp, s in sorted(sets.items(), key=lambda x: -x[1]["n"]):
            for kind in ("moves", "items", "abilities"):
                for name, k in s[kind].most_common():
                    w.writerow([sp, s["n"], kind[:-1] if kind != "abilities" else "ability", name, round(k / s["n"], 3)])
    print(f"{n} battles parsed, {bad} skipped -> {a.out}/")


if __name__ == "__main__":
    main()
