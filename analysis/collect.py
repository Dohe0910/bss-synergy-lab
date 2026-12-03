"""Gathers finished battles from runs/*/chunks/*.jsonl into analysis/battles.jsonl.
Battles with no winner (a draw or a crash) are left out.

Which bot's battles go on the page: every record names the bot version that played it ("model": gen0 is the original
Foul Play, anything else is one of Bocaj's improved champions). Versions are never mixed. The page uses the newest
version that has at least PAGE_MIN_BATTLES (default 1000) finished battles, and falls back to the original otherwise.

    python3 analysis/collect.py [--batches b04,b05] [--model gen0]"""
import argparse, glob, json, os

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MIN_BATTLES = int(os.environ.get("PAGE_MIN_BATTLES", "1000"))
ap = argparse.ArgumentParser()
ap.add_argument("--batches", help="comma-separated batch names (default: all, except test batches starting with t)")
ap.add_argument("--model", help="use only this bot version (default: the newest version with enough battles)")
a = ap.parse_args()
want = set(a.batches.split(",")) if a.batches else None

by_model, newest = {}, {}   # model -> [raw lines], model -> time of its latest chunk
skipped = 0
for f in sorted(glob.glob(os.path.join(ROOT, "runs", "*", "chunks", "*.jsonl"))):
    batch = f.split(os.sep)[-3]
    if (want and batch not in want) or (not want and batch.startswith("t")):
        continue
    for line in open(f):
        b = json.loads(line)
        if b.get("winner") not in ("A", "B"):
            skipped += 1
            continue
        m = b.get("model", "gen0")
        by_model.setdefault(m, []).append(line if line.endswith("\n") else line + "\n")
        newest[m] = max(newest.get(m, 0), os.path.getmtime(f))

if a.model:
    use = a.model
else:
    ready = sorted((m for m in by_model if len(by_model[m]) >= MIN_BATTLES), key=lambda m: newest[m], reverse=True)
    use = ready[0] if ready else ("gen0" if "gen0" in by_model else next(iter(by_model), "gen0"))
lines = by_model.get(use, [])
with open(os.path.join(ROOT, "analysis", "battles.jsonl"), "w") as out:
    out.writelines(lines)
others = ", ".join(f"{m}: {len(v)}" for m, v in sorted(by_model.items()) if m != use)
print(f"{len(lines)} battles collected, played by {use} ({skipped} without a winner left out)" + (f"; not used: {others}" if others else ""))
