"""Turns a match with decision logs into evidence a code improver can study.

The most informative games are "swing pairs": the same two teams met twice with sides swapped,
and the same team won once and lost once. With identical code on both sides, the team was good
enough to win, so the loss came from decisions. Each report shows both games turn by turn, with
every decision each bot made and the alternatives its search considered.

usage: python runner/diagnose.py <run_dir> <out_dir> [--max-pairs 12]
"""

import collections
import glob
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LOGS = os.path.join(ROOT, "ps", "logs")
sys.path.insert(0, os.path.dirname(__file__))
from arena import load, summarize  # noqa: E402


def battle_log(room):
    rid = room.replace("battle-", "")
    hits = glob.glob(os.path.join(LOGS, "*", "*", "*", rid + ".log.json"))
    return json.load(open(hits[0])) if hits else None


def hp_pct(s):
    m = re.match(r"(\d+)/(\d+)", s)
    if m:
        return f"{round(100 * int(m.group(1)) / max(1, int(m.group(2))))}%"
    return "0%" if s.startswith("0") else s


def replay_turns(log_lines, names):
    """{turn: [event strings]} from a Showdown log. names maps p1/p2 to 'A'/'B' labels."""
    turns, t = collections.defaultdict(list), 0
    who = lambda s: names.get(s[:2], s[:2]) + " " + s.split(": ", 1)[-1] if ": " in s else s
    for line in log_lines:
        p = line.split("|")
        if len(p) < 2:
            continue
        k = p[1]
        if k == "turn":
            t = int(p[2])
        elif k == "switch" or k == "drag":
            turns[t].append(f"{who(p[2])} switched in ({hp_pct(p[4])})")
        elif k == "move":
            tgt = f" -> {who(p[4])}" if len(p) > 4 and p[4] and p[4] != p[2] else ""
            extra = " (missed)" if "[miss]" in line else ""
            turns[t].append(f"{who(p[2])} used {p[3]}{tgt}{extra}")
        elif k in ("-damage", "-heal"):
            src = f" [{p[4].replace('[from] ', '')}]" if len(p) > 4 and p[4] else ""
            turns[t].append(f"   {who(p[2])} {hp_pct(p[3])}{src}")
        elif k == "faint":
            turns[t].append(f"   {who(p[2])} FAINTED")
        elif k == "-mega":
            turns[t].append(f"{who(p[2])} Mega Evolved")
        elif k in ("-boost", "-unboost"):
            sign = "+" if k == "-boost" else "-"
            turns[t].append(f"   {who(p[2])} {p[3]} {sign}{p[4]}")
        elif k == "-status":
            turns[t].append(f"   {who(p[2])} is {p[3]}")
        elif k in ("-supereffective", "-resisted", "-crit", "-immune", "-fail", "-miss"):
            turns[t].append(f"   ({k[1:]})")
        elif k in ("-weather", "-fieldstart", "-sidestart") and len(p) > 2:
            turns[t].append(f"   {k[1:]}: {' '.join(p[2:4])}")
        elif k == "cant":
            turns[t].append(f"   {who(p[2])} can't move ({p[3]})")
        elif k == "win":
            turns[t].append(f"WINNER: {p[2]}")
    return turns


def decisions(path):
    """List of decisions from a Foul Play INFO log: turn, situation, choice, top alternatives."""
    out, cur, in_considered = [], None, False
    if not os.path.exists(path):
        return out
    for line in open(path, errors="replace"):
        line = line.rstrip("\n")
        if "== DECISION" in line:
            m = re.search(r"turn=(\d+) preview=(\d)", line)
            cur = {"turn": int(m.group(1)), "preview": m.group(2) == "1",
                   "situation": line.split("preview=")[1][2:].strip(), "considered": [], "scores": {}}
            out.append(cur)
            in_considered = False
        elif cur is None:
            continue
        elif "Considered Choices:" in line:
            in_considered, cur["considered"] = True, []
        elif in_considered and re.match(r"INFO \t[\d.]+%: ", line):
            pct, mv = line.split("\t", 1)[1].split(": ", 1)
            cur["considered"].append((mv.strip(), pct))
        elif line.startswith("INFO Choice:"):
            cur["choice"] = line.split("Choice:", 1)[1].strip()
            in_considered = False
        elif line.startswith("INFO Policy") and "avg_score=" in line:
            m = re.match(r"INFO Policy \d+: (.*) visited ([\d.]+)% avg_score=([-\d.]+)", line)
            if m:
                cur["scores"].setdefault(m.group(1), []).append(float(m.group(3)))
        else:
            in_considered = False
    return out


def fmt_decision(d, label):
    top = ", ".join(f"{mv} {pct}" for mv, pct in d["considered"][:4])
    ev = d["scores"].get(d.get("choice"), [])
    ev = f" (search's win estimate {sum(ev) / len(ev):.2f})" if ev else ""
    what = "TEAM PREVIEW" if d["preview"] else d["situation"]
    return f"  >> {label} decides [{what}]: {d.get('choice', '?')}{ev}\n     considered: {top}"


def game_report(run_dir, g, games, A, B, labels):
    """Text report of one game. labels: {'a': 'champion', 'b': ...} for the two bot versions."""
    ra, rb = A.get(g), B.get(g)
    if not ra:
        return f"game {g}: no record\n"
    room = ra.get("room") or (rb or {}).get("room")
    bl = battle_log(room) if room else None
    if not bl:
        return f"game {g}: battle log missing\n"
    chal_side = "a" if ra["role"] == "challenger" else "b"
    # p1 is the challenger on Showdown
    names = {"p1": f"[{chal_side.upper()}]", "p2": f"[{'B' if chal_side == 'a' else 'A'}]"}
    gm = games[g]
    teams = {chal_side: gm["challenger_entries"], ("b" if chal_side == "a" else "a"): gm["acceptor_entries"]}
    winner = "A" if ra["won"] else "B"
    lines = [f"### Game {g}  ({room})",
             f"[A] = {labels['a']} with {', '.join(teams['a'])}",
             f"[B] = {labels['b']} with {', '.join(teams['b'])}",
             f"Winner: [{winner}] in {bl.get('turns')} turns", ""]
    dec = {s: decisions(os.path.join(run_dir, "decisions", f"g{g}_{s}.log")) for s in ("a", "b")}
    by_turn = collections.defaultdict(list)
    for s in ("a", "b"):
        for d in dec[s]:
            by_turn[d["turn"]].append(fmt_decision(d, f"[{s.upper()}]"))
    turns = replay_turns(bl["log"], names)
    for t in sorted(set(turns) | set(by_turn)):
        lines.append(f"Turn {t}:" if t else "Team preview / lead:")
        lines.extend(by_turn.get(t, []))
        lines.extend("  " + e for e in turns.get(t, []))
    return "\n".join(lines) + "\n"


def write_evidence(run_dir, out_dir, labels=None, max_pairs=12):
    labels = labels or {"a": "bot A", "b": "bot B"}
    os.makedirs(out_dir, exist_ok=True)
    games = {}
    for line in open(os.path.join(run_dir, "games.jsonl")):
        r = json.loads(line)
        games[r["g"]] = r
    A, B = load(run_dir, "a"), load(run_dir, "b")
    pairs = collections.defaultdict(dict)
    for g, r in A.items():
        pairs[g // 2][g] = r["won"]
    swing = [k for k, v in pairs.items() if len(v) == 2 and sum(v.values()) != 1]
    team_decided = [k for k, v in pairs.items() if len(v) == 2 and sum(v.values()) == 1]
    # prefer shorter games first: easier to read, and the mistake is usually visible
    swing.sort(key=lambda k: sum(A[g].get("decisions", 0) for g in pairs[k]))
    chosen = swing[:max_pairs]
    for k in chosen:
        with open(os.path.join(out_dir, f"pair{k:03d}.md"), "w") as f:
            f.write(f"# Pair {k}: same two teams, sides swapped, different results\n\n")
            f.write("The team that won one of these games lost the other, so at least one decision in the lost "
                    "game was worse than the winning side's play with the same team.\n\n")
            for g in sorted(pairs[k]):
                f.write(game_report(run_dir, g, games, A, B, labels) + "\n")
    s = summarize(run_dir)
    with open(os.path.join(out_dir, "README.md"), "w") as f:
        f.write(f"# Evidence from {os.path.basename(run_dir)}\n\n")
        f.write(f"{labels['a']} [A] vs {labels['b']} [B]: {s['games']} games, {s['pairs']} team pairs, "
                f"A Elo {s['elo_a']:+.0f} (95% CI {s['elo_ci95'][0]:+.0f} to {s['elo_ci95'][1]:+.0f}).\n")
        f.write(f"{len(team_decided)} pairs were decided by the teams (same team won both games); "
                f"{len(swing)} were swing pairs where play decided the result.\n\n")
        f.write("Files: one pairNNN.md per swing pair (shortest first). Raw Foul Play decision logs, including "
                f"the opponent sets it sampled each turn, are in {os.path.join(run_dir, 'decisions')}/g<game>_<a|b>.log.\n\n")
        f.write("How to read a report: '>> [A] decides' lines are the bot's choice before that turn's events, with "
                "the share of search visits each option received and the search's own win estimate (0 to 1) "
                "for the chosen option. Then the turn's events follow.\n")
    return {"swing_pairs": len(swing), "team_decided": len(team_decided), "written": len(chosen)}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("out_dir")
    ap.add_argument("--max-pairs", type=int, default=12)
    a = ap.parse_args()
    print(write_evidence(a.run_dir, a.out_dir, max_pairs=a.max_pairs))
