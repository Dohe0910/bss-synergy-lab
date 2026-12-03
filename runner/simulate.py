"""Plays Foul Play against itself on the local Showdown server, in batches that survive restarts.

    python3 runner/simulate.py --batch b04 --pairs 2000 --seed 4 [--focus data/focus.txt | --needs needs.json]
                               [--workers 2] [--search-time-ms 500]

Each pair of random teams is played twice with the seats swapped. Pairs are split into chunks of
--chunk pairs; each chunk is one pair of Foul Play processes. A finished chunk writes
runs/<batch>/chunks/<n>.jsonl with one line per battle, so after a power cut or restart the batch
carries on from the first unfinished chunk (at most one chunk per worker is replayed).

Needs: the Showdown server running on --port (server/run_showdown.sh), Foul Play in foul-play/ with
its venv, and Node for the team builder.
"""
import argparse, glob, json, os, random, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "replays"))
from parse_replays import parse  # noqa: E402

FP = os.path.join(ROOT, "foul-play")
RULES = json.load(open(os.path.join(ROOT, "data", "ruleset.json")))   # the rule set being played now
SI = os.path.join(ROOT, "selfimprove")                   # Bocaj's self-improvement loop: champion versions live here
SI_PY = os.path.join(SI, "venv", "bin", "python")
SI_BOT = os.path.join(SI, "runner", "bot.py")             # plays one side of each game for a given version
TEAM_DIR = os.path.join(FP, "fp", "teams", "teams")
LOGS = os.path.join(ROOT, "ps", "logs")


def make_pairs(a, out):
    cmd = ["node", os.path.join(ROOT, "sim", "make_teams.js"), "--pairs", str(a.pairs), "--seed", str(a.seed), "--format", a.format]
    if a.focus:
        cmd += ["--focus", a.focus]
    if a.needs:
        cmd += ["--needs", a.needs]
    with open(out + ".tmp", "w") as f:
        subprocess.run(cmd, stdout=f, check=True)
    os.replace(out + ".tmp", out)


def champion_name():
    """The self-improvement loop's current champion (its name and generation), from its saved state."""
    st = json.load(open(os.path.join(SI, "runs", "evolve", "state.json")))
    return st["champion"], st.get("champion_gen")


def version_paths(name):
    d = os.path.join(SI, "versions", name)
    return {"fp": os.path.join(d, "code", "foul-play"), "site": os.path.join(d, "site")}


def start_champion_bots(a, batch_dir, tag, x, y, lx, ly):
    """Starts the two bots of one chunk with Bocaj's own harness (the same one the self-improvement matches use),
    so the battles are played by the improved version: fixed number of search iterations per decision."""
    vp = version_paths(a.version)
    sync = os.path.join(batch_dir, f"sync_{tag}")
    procs = []
    for name, lst, role, other in ((y, ly, "acceptor", x), (x, lx, "challenger", y)):
        games = os.path.join(batch_dir, f"games_{name}.jsonl")
        with open(games, "w") as f:
            for g, rel in enumerate(lst):
                f.write(json.dumps({"g": g, "team": open(os.path.join(TEAM_DIR, rel)).read()}) + "\n")
        cmd = [SI_PY, SI_BOT, "--name", name, "--role", role, "--opponent", other, "--games", games, "--sync-dir", sync,
               "--iterations", str(a.iterations), "--out", os.path.join(batch_dir, f"out_{name}.jsonl"),
               "--fp-dir", vp["fp"], "--engine-site", vp["site"], "--format", a.format,
               "--uri", f"ws://localhost:{a.port}/showdown/websocket"]
        log = open(os.path.join(batch_dir, "bots.log"), "a")
        procs.append(subprocess.Popen(cmd, stdout=log, stderr=log))
        if role == "acceptor":
            time.sleep(4)
    return procs  # [acceptor, challenger]


def logs_for(names, since):
    """Showdown's saved logs of battles between the two named bots, written after `since`, oldest first."""
    found = []
    for p in glob.glob(os.path.join(LOGS, "**", "*.log.json"), recursive=True):
        if os.path.getmtime(p) < since - 5:
            continue
        try:
            d = json.load(open(p))
        except Exception:
            continue
        if {d.get("p1"), d.get("p2")} == set(names):
            d["_path"] = os.path.relpath(p, ROOT)
            found.append((int(d["roomid"].rsplit("-", 1)[1]), d))
    return [d for _, d in sorted(found, key=lambda x: x[0])]


def play_chunk(a, batch_dir, pairs, c, attempt):
    """Plays one chunk; returns its battle records (or None if it failed)."""
    tag = f"{a.batch}c{c}r{attempt}"[-16:]
    x, y = tag + "x", tag + "y"  # x challenges (seat p1), y accepts (seat p2)
    tdir = os.path.join(TEAM_DIR, "lab", a.batch)
    os.makedirs(tdir, exist_ok=True)
    lx, ly = [], []
    for p in pairs:
        for side in "ab":
            with open(os.path.join(tdir, f"{p['pair']}{side}.txt"), "w") as f:
                f.write(p[side]["export"])
        # game 1: team a sits p1; game 2: seats swapped
        lx += [f"lab/{a.batch}/{p['pair']}a.txt", f"lab/{a.batch}/{p['pair']}b.txt"]
        ly += [f"lab/{a.batch}/{p['pair']}b.txt", f"lab/{a.batch}/{p['pair']}a.txt"]
    for name, lst in ((x, lx), (y, ly)):
        with open(os.path.join(tdir, f"list_{name}.txt"), "w") as f:
            f.write("\n".join(lst) + "\n")
    n = len(lx)
    started = time.time()
    common = ["--websocket-uri", f"ws://localhost:{a.port}/showdown/websocket", "--pokemon-format", a.format,
              "--run-count", str(n), "--search-time-ms", str(a.search_time_ms),
              "--team-preview-search-time-ms", str(a.search_time_ms),
              "--search-parallelism", str(a.parallelism), "--team-preview-search-parallelism", str(a.parallelism),
              "--log-level", "WARNING"]
    if a.version != "gen0":
        acc, ch = start_champion_bots(a, batch_dir, tag, x, y, lx, ly)
    else:
        py = os.path.join(FP, "venv", "bin", "python")
        logf = open(os.path.join(batch_dir, "bots.log"), "a")
        acc = subprocess.Popen([py, "run.py", "--ps-username", y, "--bot-mode", "accept_challenge",
                                "--team-list", f"lab/{a.batch}/list_{y}.txt", *common], cwd=FP, stdout=logf, stderr=logf)
        time.sleep(4)
        ch = subprocess.Popen([py, "run.py", "--ps-username", x, "--bot-mode", "challenge_user", "--user-to-challenge", y,
                               "--team-list", f"lab/{a.batch}/list_{x}.txt", *common], cwd=FP, stdout=logf, stderr=logf)
    # wait until both finish; if one bot stops early (a crash), give the other a minute, then stop it
    t_end = time.time() + a.chunk_timeout
    while time.time() < t_end and ch.poll() is None and acc.poll() is None:
        time.sleep(3)
    t_grace = time.time() + 60
    while time.time() < t_grace and (ch.poll() is None or acc.poll() is None):
        time.sleep(1)
    for proc in (ch, acc):
        if proc.poll() is None:
            proc.kill()
    time.sleep(2)  # let Showdown finish writing the last log
    logs = logs_for([x, y], started)
    if len(logs) != n:
        print(f"  chunk {c}: expected {n} battles, found {len(logs)}; will retry", flush=True)
        return None
    out = []
    for g, d in enumerate(logs):
        p = pairs[g // 2]
        a_seat = "p1" if g % 2 == 0 else "p2"
        b_seat = "p2" if a_seat == "p1" else "p1"
        order = {}
        for line in d.get("inputLog", []):  # e.g. ">p1 team 1, 6, 4": the three brought, lead first
            if line.startswith(">p1 team ") or line.startswith(">p2 team "):
                seat, idx = line[1:3], [int(i) for i in line.split(" team ")[1].replace(" ", "").split(",")]
                order[seat] = [d[f"{seat}team"][i - 1]["species"] for i in idx]
        rec, _ = parse({"id": d["roomid"], "log": "\n".join(d["log"])}, order)
        win_seat = "p1" if d["winner"] == d["p1"] else "p2" if d["winner"] == d["p2"] else None
        side = lambda t, seat: {"team": t["species"], "options": t["options"],
                                "stone": [s for s, o in zip(t["species"], t["options"]) if o != "No Mega Stone"],
                                "brought": rec[seat]["brought"], "mega": rec[seat]["mega"],
                                "hp": rec[seat]["hpLeft"] * 3, "alive": rec[seat]["alive"], "seat": seat}
        out.append({"batch": a.batch, "chunk": c, "pair": p["pair"], "g": 2 * p["pair"] + g % 2, "room": d["roomid"],
                    "turns": d.get("turns"), "log": d["_path"], "winner": {a_seat: "A", b_seat: "B"}.get(win_seat),
                    "A": side(p["a"], a_seat), "B": side(p["b"], b_seat),
                    "search_time_ms": a.search_time_ms, "model": a.version, "model_gen": a.model_gen, "ruleset": a.format,
                    "search_iterations": a.iterations if a.version != "gen0" else None})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--pairs", type=int, default=500)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--focus", help="file with one species per line: every team gets one of them")
    ap.add_argument("--needs", help="json {species: team slots}: balanced top-up")
    ap.add_argument("--format", default=RULES["id"])
    ap.add_argument("--workers", type=int, default=2, help="battles played at the same time")
    ap.add_argument("--parallelism", type=int, default=1, help="Foul Play search processes per decision")
    ap.add_argument("--search-time-ms", type=int, default=500)
    ap.add_argument("--chunk", type=int, default=10, help="pairs per chunk")
    ap.add_argument("--chunk-timeout", type=int, default=3 * 3600)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--version", default="gen0",
                    help="gen0 = the original Foul Play; champion = Bocaj's current champion, fixed when the batch starts; "
                         "or a version name under selfimprove/versions/")
    ap.add_argument("--iterations", type=int, default=20000, help="search iterations per decision (Bocaj versions)")
    a = ap.parse_args()
    batch_dir = os.path.join(ROOT, "runs", a.batch)
    os.makedirs(os.path.join(batch_dir, "chunks"), exist_ok=True)
    # the version that plays is fixed when the batch starts, so a restart carries on with the same one
    vfile = os.path.join(batch_dir, "version.txt")
    if os.path.exists(vfile):
        a.version, _, gen = open(vfile).read().strip().partition(" ")
        a.model_gen = int(gen) if gen not in ("", "None") else None
    else:
        a.model_gen = None
        if a.version == "champion":
            a.version, a.model_gen = champion_name()
        elif a.version != "gen0":
            a.model_gen = None if a.version != champion_name()[0] else champion_name()[1]
        open(vfile, "w").write(f"{a.version} {a.model_gen}\n")
    pairs_file = os.path.join(batch_dir, "pairs.jsonl")
    sfile = os.path.join(batch_dir, "settings.json")
    if os.path.exists(pairs_file) and os.path.exists(sfile):
        # a batch keeps the rules it started with, even if the rule set changed while it was paused
        a.format = json.load(open(sfile)).get("format", a.format)
    if not os.path.exists(pairs_file):
        make_pairs(a, pairs_file)
        json.dump(vars(a), open(os.path.join(batch_dir, "settings.json"), "w"), indent=1)
    pairs = [json.loads(l) for l in open(pairs_file)]
    chunks = [pairs[i:i + a.chunk] for i in range(0, len(pairs), a.chunk)]
    todo = [c for c in range(len(chunks)) if not os.path.exists(os.path.join(batch_dir, "chunks", f"{c}.jsonl"))]
    print(f"[{a.batch}] {len(pairs)} pairs in {len(chunks)} chunks; {len(chunks) - len(todo)} done, {len(todo)} to play", flush=True)
    t0 = time.time()
    done = [0]

    def run(c):
        for attempt in range(1, 4):
            recs = play_chunk(a, batch_dir, chunks[c], c, int(time.time()) % 100000 * 10 + attempt)
            if recs is not None:
                tmp = os.path.join(batch_dir, "chunks", f"{c}.jsonl.tmp")
                with open(tmp, "w") as f:
                    f.writelines(json.dumps(r) + "\n" for r in recs)
                os.replace(tmp, os.path.join(batch_dir, "chunks", f"{c}.jsonl"))
                done[0] += 1
                mins = (time.time() - t0) / 60
                print(f"[{a.batch}] chunk {c} done ({done[0]}/{len(todo)} this run, {mins:.0f} min)", flush=True)
                return
        print(f"[{a.batch}] chunk {c} failed three times; skipping it", flush=True)

    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        list(ex.map(run, todo))
    n = sum(1 for f in glob.glob(os.path.join(batch_dir, "chunks", "*.jsonl")) for _ in open(f))
    print(json.dumps({"batch": a.batch, "battles": n, "minutes": round((time.time() - t0) / 60, 1)}), flush=True)


if __name__ == "__main__":
    main()
