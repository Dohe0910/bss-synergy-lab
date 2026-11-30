"""The battle simulator: Foul Play plays Foul Play on random Champions BSS teams.

Every team pair is played twice with the seats swapped. Each side gets its own six, sees the
opponent's six at team preview and brings three. Results go to runs/mvp/<batch>/ and are turned
into one record per battle by extract_battles.py.

    venv/bin/python runner/simulate.py --batch b01 --pairs 500 --seed 101
    venv/bin/python runner/simulate.py --batch b02 --pairs 500 --seed 202     # add more later
"""
import argparse, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from arena import play_match  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", required=True)
    ap.add_argument("--pairs", type=int, default=100)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--version", default="cand02", help="Foul Play version under versions/ (cand02 = current champion, gen0 = original)")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--iterations", type=int, default=20000)
    a = ap.parse_args()
    run = os.path.join(ROOT, "runs", "mvp", a.batch)
    res = play_match(run, a.version, a.version, a.pairs, a.seed, workers=a.workers, iterations=a.iterations)
    print(json.dumps({k: res[k] for k in ("games", "void", "pairs", "minutes")}))
