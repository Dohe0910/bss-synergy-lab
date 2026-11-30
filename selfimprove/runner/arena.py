"""Matches between two bot versions on the local Showdown server, with a statistical gate.

Fairness rules every match follows:
  * Teams are random from the full Champions roster, and every team pair is played twice with the
    sides swapped, so team strength cancels and only the quality of play is measured.
  * Each bot only receives its own teams (one team file per role); the opponent's six are seen only
    at team preview, exactly as in a real game.
  * Both versions search the same fixed number of MCTS iterations per decision, so a version cannot
    "improve" by thinking longer; their real thinking time is also recorded and gated.
  * Which version challenges alternates between workers, cancelling any player-1/player-2 effect.

Gate: a sequential probability ratio test (SPRT) on per-pair scores, as chess engines use to accept
patches: H0 = no better (Elo <= elo0) vs H1 = better by elo1. The match stops as soon as either is
clearly supported, or at max_pairs.
"""

import json
import math
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from versions import paths  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = os.path.join(ROOT, "venv", "bin", "python")
BOT = os.path.join(ROOT, "runner", "bot.py")
SIM = os.path.join(ROOT, "sim")


# ----------------------------------------------------------------------------- teams
def make_games(run_dir, pairs, seed):
    """games.jsonl (both teams, for analysis only) plus one file per role with only that role's teams."""
    out = subprocess.run(["node", "src/make_teams.js", str(pairs), str(seed)], cwd=SIM, check=True,
                         capture_output=True, text=True).stdout
    full = open(os.path.join(run_dir, "games.jsonl"), "w")
    role_files = {r: open(os.path.join(run_dir, f"teams_{r}.jsonl"), "w") for r in ("challenger", "acceptor")}
    for line in out.splitlines():
        p = json.loads(line)
        k = p["pair"]
        for swap, (c, a) in enumerate(((p["a"], p["b"]), (p["b"], p["a"]))):
            g = 2 * k + swap
            full.write(json.dumps({"g": g, "pair": k, "swap": swap, "challenger": c["export"], "acceptor": a["export"],
                                   "challenger_entries": c["entries"], "acceptor_entries": a["entries"]}) + "\n")
            role_files["challenger"].write(json.dumps({"g": g, "team": c["export"]}) + "\n")
            role_files["acceptor"].write(json.dumps({"g": g, "team": a["export"]}) + "\n")
    full.close()
    for f in role_files.values():
        f.close()


def _base36(n):
    s = ""
    while True:
        n, r = divmod(n, 36)
        s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
        if n == 0:
            return s


def _done(out_file):
    done = set()
    if os.path.exists(out_file):
        with open(out_file) as f:
            for line in f:
                try:
                    done.add(json.loads(line)["g"])
                except Exception:
                    pass
    return done


class Worker:
    """One challenger/acceptor process pair working through a block of games."""

    def __init__(self, run_dir, idx, games, versions, iterations, decision_logs):
        self.run_dir, self.idx, self.games = run_dir, idx, games
        self.challenger_is_a = idx % 2 == 0
        self.versions = versions  # {"a": name, "b": name}
        self.iterations, self.decision_logs = iterations, decision_logs
        self.restarts, self.procs = 0, []
        self.last_progress, self.last_count = time.time(), 0
        self.out = {k: os.path.join(run_dir, f"w{idx}_{k}.jsonl") for k in ("a", "b")}

    def remaining(self):
        done = _done(self.out["a"]) & _done(self.out["b"])
        return [g for g in self.games if g not in done]

    def team_file(self, role):
        """This worker's own games only, so two workers never play the same game."""
        path = os.path.join(self.run_dir, f"teams_{role}_w{self.idx}.jsonl")
        if not os.path.exists(path):
            mine = set(self.games)
            with open(os.path.join(self.run_dir, f"teams_{role}.jsonl")) as src, open(path, "w") as dst:
                for line in src:
                    if json.loads(line)["g"] in mine:
                        dst.write(line)
        return path

    def start(self):
        rem = self.remaining()
        if not rem:
            return False
        tag = f"{_base36(int(time.time() * 10) % 36 ** 5)}w{self.idx}r{self.restarts}"
        names = {"a": f"sp{tag}a", "b": f"sp{tag}b"}  # never reuse a name (server keeps sessions)
        chal = "a" if self.challenger_is_a else "b"
        acc = "b" if chal == "a" else "a"
        sync = os.path.join(self.run_dir, f"sync_w{self.idx}_r{self.restarts}")
        for side, role in ((acc, "acceptor"), (chal, "challenger")):
            other = acc if side == chal else chal
            vp = paths(self.versions[side])
            cmd = [PY, BOT, "--name", names[side], "--role", role, "--opponent", names[other],
                   "--games", self.team_file(role), "--sync-dir", sync,
                   "--iterations", str(self.iterations), "--out", self.out[side],
                   "--fp-dir", vp["fp"], "--engine-site", vp["site"]]
            if self.decision_logs:
                cmd += ["--decision-logs", os.path.join(self.run_dir, "decisions")]
            if role == "challenger":
                cmd += ["--start", str(rem[0])]
            log = open(os.path.join(self.run_dir, f"w{self.idx}_{side}.log"), "a")
            self.procs.append(subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT))
            if role == "acceptor":
                time.sleep(2)
        self.last_progress = time.time()
        self.last_count = len(self.games) - len(rem)
        return True

    def stop(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
        for p in self.procs:
            try:
                p.wait(timeout=10)
            except Exception:
                pass
        self.procs = []

    def poll(self, stall_seconds):
        n_done = len(self.games) - len(self.remaining())
        if n_done > self.last_count:
            self.last_count, self.last_progress = n_done, time.time()
        if n_done == len(self.games):
            self.stop()
            return False
        alive = any(p.poll() is None for p in self.procs)
        if not alive or time.time() - self.last_progress > stall_seconds:
            self.stop()
            self.restarts += 1
            if self.restarts > 25:
                return False
            rem = self.remaining()
            if rem and self.restarts % 3 == 0:  # a game that keeps hanging is skipped
                for k in ("a", "b"):
                    with open(self.out[k], "a") as f:
                        f.write(json.dumps({"g": rem[0], "skipped": True, "won": None}) + "\n")
            return self.start()
        return True


# ----------------------------------------------------------------------------- statistics
def void_games(run_dir):
    out = set()
    p = os.path.join(run_dir, "void.txt")
    if os.path.exists(p):
        with open(p) as f:
            for line in f:
                try:
                    out.add(json.loads(line)["g"])
                except Exception:
                    pass
    return out


def load(run_dir, side):
    """Per-game records for one side, excluding skipped and voided games."""
    void, recs = void_games(run_dir), {}
    for name in os.listdir(run_dir):
        if name.endswith(f"_{side}.jsonl"):
            with open(os.path.join(run_dir, name)) as f:
                for line in f:
                    r = json.loads(line)
                    if r.get("won") is not None and r["g"] not in void:
                        recs[r["g"]] = r
    return recs


def elo_to_score(e):
    return 1 / (1 + 10 ** (-e / 400))


def summarize(run_dir, elo0=0.0, elo1=20.0, alpha=0.05, beta=0.10):
    A, B = load(run_dir, "a"), load(run_dir, "b")
    pairs = {}
    for g, r in A.items():
        pairs.setdefault(g // 2, []).append(r["won"])
    scores = [sum(v) / 2 for v in pairs.values() if len(v) == 2]
    n = len(scores)
    m = sum(scores) / n if n else 0.5
    var = sum((s - m) ** 2 for s in scores) / max(1, n - 1) if n > 1 else 0.25
    var = max(var, 1e-4)
    se = math.sqrt(var / n) if n else 0.5
    s0, s1 = elo_to_score(elo0), elo_to_score(elo1)
    llr = n * (s1 - s0) * (2 * m - s0 - s1) / (2 * var) if n else 0.0  # GSPRT, normal approximation
    lower, upper = math.log(beta / (1 - alpha)), math.log((1 - beta) / alpha)

    def think(recs):
        s = sum(r.get("think_s", 0) for r in recs.values())
        k = sum(r.get("picks", 0) for r in recs.values())
        return round(s / k, 4) if k else None

    clamp = min(max(m, 1e-3), 1 - 1e-3)
    return {
        "games": len(A), "void": len(void_games(run_dir)), "pairs": n,
        "score_a": round(sum(r["won"] for r in A.values()) / len(A), 4) if A else 0.5,
        "pair_score_a": round(m, 4), "se": round(se, 4), "z": round((m - 0.5) / se, 2) if se else 0,
        "elo_a": round(-400 * math.log10(1 / clamp - 1), 1),
        "elo_ci95": [round(-400 * math.log10(1 / min(max(m - 1.96 * se, 1e-3), 1 - 1e-3) - 1), 1),
                     round(-400 * math.log10(1 / min(max(m + 1.96 * se, 1e-3), 1 - 1e-3) - 1), 1)],
        "pairs_decided_by_team": sum(1 for s in scores if s == 0.5),
        "llr": round(llr, 3), "llr_bounds": [round(lower, 3), round(upper, 3)], "sprt": [elo0, elo1],
        "think_s_per_decision": {"a": think(A), "b": think(B)},
    }


# ----------------------------------------------------------------------------- match
def play_match(run_dir, version_a, version_b, max_pairs, seed, workers=2, iterations=20000, sprt=None,
               min_pairs=60, decision_logs=False, stall_seconds=240, verbose=True):
    """Play version_a vs version_b. With sprt=(elo0, elo1, alpha, beta) the match stops at a verdict."""
    os.makedirs(run_dir, exist_ok=True)
    if not os.path.exists(os.path.join(run_dir, "games.jsonl")):
        make_games(run_dir, max_pairs, seed)
    with open(os.path.join(run_dir, "config.json"), "w") as f:
        json.dump({"a": version_a, "b": version_b, "max_pairs": max_pairs, "seed": seed, "sprt": sprt,
                   "iterations": iterations, "workers": workers}, f, indent=1)
    n_games = 2 * max_pairs
    # interleave blocks of 20 pairs across workers so an early stop leaves an unbiased sample
    block = 40
    chunks = [list(range(i, min(i + block, n_games))) for i in range(0, n_games, block)]
    per_worker = [[g for j, c in enumerate(chunks) if j % workers == w for g in c] for w in range(workers)]
    ws = [Worker(run_dir, i, gs, {"a": version_a, "b": version_b}, iterations, decision_logs)
          for i, gs in enumerate(per_worker) if gs]
    active = [w for w in ws if w.start()]
    t0, last_report, verdict = time.time(), 0, None
    stats_kw = dict(zip(("elo0", "elo1", "alpha", "beta"), sprt)) if sprt else {}
    while active:
        time.sleep(5)
        active = [w for w in active if w.poll(stall_seconds)]
        r = summarize(run_dir, **stats_kw)
        if sprt and r["pairs"] >= min_pairs:
            if r["llr"] >= r["llr_bounds"][1]:
                verdict = "H1"
            elif r["llr"] <= r["llr_bounds"][0]:
                verdict = "H0"
            if verdict:
                break
        if verbose and time.time() - last_report > 300:
            last_report = time.time()
            print(f"  [{os.path.basename(run_dir)}] {r['games']} games, {r['pairs']} pairs, "
                  f"A elo {r['elo_a']:+.0f} (z {r['z']}), LLR {r['llr']} ({(time.time()-t0)/60:.0f} min)", flush=True)
    for w in ws:
        w.stop()
    res = summarize(run_dir, **stats_kw)
    res["verdict"] = verdict or ("max_pairs" if sprt else None)
    res["minutes"] = round((time.time() - t0) / 60, 1)
    with open(os.path.join(run_dir, "result.json"), "w") as f:
        json.dump(res, f, indent=1)
    return res


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", required=True)
    ap.add_argument("--pairs", type=int, default=10)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--iterations", type=int, default=20000)
    ap.add_argument("--decision-logs", action="store_true")
    a = ap.parse_args()
    print(json.dumps(play_match(a.run_dir, a.a, a.b, a.pairs, a.seed, a.workers, a.iterations,
                                decision_logs=a.decision_logs), indent=1))
