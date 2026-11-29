"""Gathers every finished battle from runs/*/chunks/*.jsonl into analysis/battles.jsonl.
Battles with no winner (a draw or a crash) are left out.
    python3 analysis/collect.py [--batches b04,b05]"""
import argparse, glob, json, os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ap = argparse.ArgumentParser()
ap.add_argument("--batches", help="comma-separated batch names (default: all, except test batches starting with t)")
a = ap.parse_args()
want = set(a.batches.split(",")) if a.batches else None
n = skipped = 0
with open(os.path.join(ROOT, "analysis", "battles.jsonl"), "w") as out:
    for f in sorted(glob.glob(os.path.join(ROOT, "runs", "*", "chunks", "*.jsonl"))):
        batch = f.split(os.sep)[-3]
        if (want and batch not in want) or (not want and batch.startswith("t")):
            continue
        for line in open(f):
            b = json.loads(line)
            if b.get("winner") not in ("A", "B"):
                skipped += 1
                continue
            out.write(line if line.endswith("\n") else line + "\n")
            n += 1
print(f"{n} battles collected ({skipped} without a winner left out)")
