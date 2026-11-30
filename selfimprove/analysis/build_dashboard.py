"""Fills dashboard/template.html with analysis/team_report.json and the latest battles -> dashboard/index.html"""
import json, os
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
rep = json.load(open(os.path.join(ROOT, "analysis", "team_report.json")))
battles = [json.loads(l) for l in open(os.path.join(ROOT, "analysis", "battles.jsonl"))]
sample = []
for b in battles[-120:][::-1]:
    w = b["winner"]
    sample.append({"g": b["g"], "turns": b["turns"], "w": w, "kept": b[w]["hp"] / 3,
                   "A": {"team": b["A"]["team"], "brought": b["A"]["brought"]},
                   "B": {"team": b["B"]["team"], "brought": b["B"]["brought"]}})
rep["sample"] = sample
rep["format"] = "Pokémon Champions BSS, Regulation M-C"
tpl = open(os.path.join(ROOT, "dashboard", "template.html")).read()
open(os.path.join(ROOT, "dashboard", "index.html"), "w").write(tpl.replace("/*DATA*/null", json.dumps(rep, ensure_ascii=False)))
print("dashboard written", len(tpl) + len(json.dumps(rep)))
