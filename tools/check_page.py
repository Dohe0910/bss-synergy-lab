"""Checks site/index.html before it is republished: it must be exactly site/template.html with sim/feat.js and one
JSON data blob filled in (nothing else changed), the data must parse, and no string in it may carry markup, scripts
or links. Prints a short summary; exits 1 on any problem.
    python3 tools/check_page.py"""
import json, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
page = open(os.path.join(ROOT, "site", "index.html"), encoding="utf-8").read()
tpl = open(os.path.join(ROOT, "site", "template.html"), encoding="utf-8").read()
feat = open(os.path.join(ROOT, "sim", "feat.js"), encoding="utf-8").read().replace(
    "if (typeof module !== 'undefined') module.exports = {teamFeatures};", "")
problems = []

head, sep, tail = tpl.replace("/*FEAT*/", feat).partition("/*DATA*/null")
if not sep:
    sys.exit("template has no /*DATA*/null marker")
if not (page.startswith(head) and page.endswith(tail)):
    problems.append("the page differs from the template outside the data blob")
blob = page[len(head):len(page) - len(tail)] if not problems else ""
try:
    data = json.loads(blob) if blob else None
except ValueError as e:
    problems.append(f"the data blob is not valid JSON: {e}")
    data = None

BAD = re.compile(r"<\s*/?\s*[a-z!]|javascript:|https?://|data:text|on\w+\s*=", re.I)
n_str = 0
def walk(x, path="$"):
    global n_str
    if isinstance(x, dict):
        for k, v in x.items():
            if BAD.search(str(k)):
                problems.append(f"suspicious key at {path}: {str(k)[:80]}")
            walk(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            walk(v, f"{path}[{i}]")
    elif isinstance(x, str):
        n_str += 1
        if BAD.search(x) and len(problems) < 20:
            problems.append(f"suspicious text at {path}: {x[:120]}")
if data is not None:
    walk(data)
if len(page.encode()) > 15_000_000:
    problems.append("page is larger than 15 MB")
if "<title>BSS Synergy Lab</title>" not in page[:8000]:
    problems.append("title missing")

if problems:
    print("PROBLEMS:"); [print(" -", p) for p in problems]; sys.exit(1)
print(f"OK: {len(page.encode())//1024} KB, template unchanged, {data.get('battles')} battles, "
      f"{n_str} data strings checked, no markup or links in the data")
