"""Gathers finished battles from runs/*/chunks/*.jsonl into analysis/battles.jsonl.
Battles with no winner (a draw or a crash) are left out.

The page holds every battle played under the CURRENT RULE SET (data/ruleset.json), from every day and every bot
version, and keeps adding to them. A battle belongs to the rule set its batch was played under (runs/<batch>/settings.json).
When the rules change (tools/new_ruleset.sh), older batches stay in runs/ but are no longer counted, so the page starts
again from zero. Until the new rules have PAGE_MIN_BATTLES (default 500) finished battles this stops with an error, so the
nightly update leaves the last good page up instead of building a nearly empty one.

    python3 analysis/collect.py [--batches b04,b05] [--model cand31]"""
import argparse, glob, json, os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RULES = json.load(open(os.path.join(ROOT, "data", "ruleset.json")))
MIN_BATTLES = int(os.environ.get("PAGE_MIN_BATTLES", "500"))
ap = argparse.ArgumentParser()
ap.add_argument("--batches", help="comma-separated batch names (default: all, except test batches starting with t)")
ap.add_argument("--model", help="count only battles played by this bot version (default: every version)")
a = ap.parse_args()
want = set(a.batches.split(",")) if a.batches else None


def batch_rules(batch):
    try:
        return json.load(open(os.path.join(ROOT, "runs", batch, "settings.json"))).get("format", "gen9championsbssregmc")
    except Exception:
        return "gen9championsbssregmc"   # the first batches, before settings were saved


# forms shown as one Pokémon on the page (data/form_groups.json), e.g. Squawkabilly Yellow and White
GROUP = {f: g for g, fs in json.load(open(os.path.join(ROOT, "data", "form_groups.json"))).items() if not g.startswith("_") for f in fs}
n = skipped = other = 0
by_model = {}
tmp = os.path.join(ROOT, "analysis", "battles.jsonl.tmp")
with open(tmp, "w") as out:
    for f in sorted(glob.glob(os.path.join(ROOT, "runs", "*", "chunks", "*.jsonl"))):
        batch = f.split(os.sep)[-3]
        if (want and batch not in want) or (not want and batch.startswith("t")):
            continue
        if batch_rules(batch) != RULES["id"]:
            other += sum(1 for _ in open(f))
            continue
        for line in open(f):
            b = json.loads(line)
            if b.get("winner") not in ("A", "B"):
                skipped += 1
                continue
            m = b.get("model", "gen0")
            if a.model and m != a.model:
                continue
            by_model[m] = by_model.get(m, 0) + 1
            for side in ("A", "B"):
                for k in ("team", "brought"):
                    b[side][k] = [GROUP.get(x, x) for x in b[side].get(k, [])]
            out.write(json.dumps(b) + "\n")
            n += 1
who = ", ".join(f"{m}: {c}" for m, c in by_model.items())
print(f"{n} battles collected under {RULES['id']} ({who}); {skipped} without a winner left out"
      + (f"; {other} from earlier rule sets not counted" if other else ""))
if n < MIN_BATTLES:
    os.remove(tmp)
    sys.exit(f"only {n} battles under the current rules so far (need {MIN_BATTLES}); the page keeps its last version")
os.replace(tmp, os.path.join(ROOT, "analysis", "battles.jsonl"))
