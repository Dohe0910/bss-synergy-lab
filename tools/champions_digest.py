#!/usr/bin/env python3
"""Daily Pokémon Champions digest: reads public pages about the current and the next regulation, asks a free AI to turn each
page that changed into structured facts, and reports what is new since the last run.

    tools/champions_digest.py            run now (the daily timer runs it, see server/install-champions-digest.sh)
    tools/champions_digest.py --show     one line: what the last run found

What it does, in order:
  1. Pages (data/champions_sources.json): for the current regulation and the next one (a page for the next regulation
     appearing is an early warning). A page whose text did not change since the last run is skipped, so the AI is only
     used when there is something to read.
  2. The AI (DeepSeek, Gemini or Groq, whichever keys exist in ~/.bss-keys; the first that answers is used) returns the
     regulation's dates, new Pokémon, Megas, items, removals and balance changes as JSON.
  3. Guard: every name the AI reports must literally appear in the page text, otherwise it is dropped. The AI cannot add a
     Pokémon, item or date the page does not contain.
  4. Showdown's own changes to the Champions engine since the last run, read from the local copy in ps/ (git log).
  5. Gap check: new Pokémon that have no sets in our pool (data/sets_*.json) and so will not be played yet.
  6. Writes runs/champions/latest.md (and digest-<date>.md when there is news), and sends a phone alert when there is news.
It never changes the rule set, the sets or the battle queue; it only reports."""
import argparse
import hashlib
import html.parser
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "runs", "champions")
STATE = os.path.join(OUT, "state.json")
UA = "Mozilla/5.0 (X11; Linux x86_64) BSS-Synergy-Lab champions-digest (+https://github.com/Dohe0910/bss-synergy-lab)"
MAX_CHARS = 24000          # of page text sent to the AI (keeps free-tier token limits happy)
LIST_KEYS = ("new_pokemon", "new_megas", "new_items", "removed")


def now_utc():
    return datetime.now(timezone.utc)


def stamp():
    return now_utc().strftime("%Y-%m-%d %H:%M UTC")


def log(msg):
    print(f"{stamp()} {msg}", flush=True)


# ---------------------------------------------------------------- text helpers
def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


class _Text(html.parser.HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head", "template"}
    BLOCK = {"p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(raw):
    p = _Text()
    p.feed(raw)
    text = "".join(p.parts)
    lines = [re.sub(r"[ \t\r\f\v]+", " ", l).strip() for l in text.split("\n")]
    return "\n".join(l for l in lines if l)


# ---------------------------------------------------------------- fetching
def fetch(url, timeout=30):
    """(status, text). Raises OSError when the site cannot be reached at all."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, TimeoutError) as e:
        raise OSError(str(e)) from e


# ---------------------------------------------------------------- the AI
SYSTEM = """You read one web page about a Pokémon Champions regulation (the rules for ranked battles) and report only facts that the page states.
Reply with JSON only, no other text, in exactly this shape:
{"regulation": "M-D" or null, "starts": "YYYY-MM-DD" or null, "ends": "YYYY-MM-DD" or null,
 "new_pokemon": [Pokémon newly allowed in this regulation], "new_megas": [new Mega Evolutions], "new_items": [new held items and Mega Stones],
 "removed": [anything the page says is no longer allowed],
 "changes": [{"what": "the ability, move or Pokémon that changed", "detail": "what changed, in one short sentence"}]}
Rules: copy every name exactly as the page spells it. If the page does not say something, use null or []. Never guess and never add anything from memory.
If the page is not about a Champions regulation at all, return every field empty."""


class AIError(Exception):
    pass


def _post(url, headers, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA, **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        raise AIError(f"HTTP {e.code}") from e
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
        raise AIError(f"{type(e).__name__}") from e


def _openai_style(base, key, model, system, user):
    r = _post(base.rstrip("/") + "/chat/completions", {"Authorization": "Bearer " + key},
              {"model": model, "temperature": 0, "response_format": {"type": "json_object"},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    return r["choices"][0]["message"]["content"]


def _gemini(base, key, model, system, user):
    r = _post(f"{base.rstrip('/')}/v1beta/models/{model}:generateContent", {"x-goog-api-key": key},
              {"systemInstruction": {"parts": [{"text": system}]},
               "contents": [{"role": "user", "parts": [{"text": user}]}],
               "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
    return r["candidates"][0]["content"]["parts"][0]["text"]


def providers():
    """[(name, call)] for every provider that has a key, in the order DIGEST_PROVIDERS says (default: deepseek, gemini, groq).
    DeepSeek goes first because its balance is separate from the Gemini/Groq free quotas that Bocaj's self-improvement
    loop uses up during the day."""
    env = os.environ
    table = {
        "deepseek": ("DEEPSEEK_API_KEY", lambda k, s, u: _openai_style(
            env.get("DIGEST_DEEPSEEK_BASE", "https://api.deepseek.com"), k, env.get("DEEPSEEK_MODEL", "deepseek-chat"), s, u)),
        "gemini": ("GEMINI_API_KEY", lambda k, s, u: _gemini(
            env.get("DIGEST_GEMINI_BASE", "https://generativelanguage.googleapis.com"), k, env.get("GEMINI_MODEL", "gemini-flash-latest"), s, u)),
        "groq": ("GROQ_API_KEY", lambda k, s, u: _openai_style(
            env.get("DIGEST_GROQ_BASE", "https://api.groq.com/openai/v1"), k, env.get("GROQ_MODEL", "llama-3.3-70b-versatile"), s, u)),
    }
    order = [x.strip() for x in env.get("DIGEST_PROVIDERS", "deepseek,gemini,groq").split(",") if x.strip()]
    return [(n, (lambda k, f: (lambda s, u: f(k, s, u)))(env[table[n][0]], table[n][1]))
            for n in order if n in table and env.get(table[n][0])]


def parse_json(text):
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        m = re.search(r"\{.*\}", text or "", re.S)
        if m:
            return json.loads(m.group(0))
        raise


def ask_ai(user):
    """Asks the first provider that answers. Returns (provider name, parsed JSON). Raises AIError when none does."""
    provs = providers()
    if not provs:
        raise AIError("no AI key found (run selfimprove/setkeys.sh to add a DeepSeek, Gemini or Groq key)")
    errors = []
    for name, call in provs:
        for attempt in (1, 2):
            try:
                return name, parse_json(call(SYSTEM, user))
            except AIError as e:
                errors.append(f"{name}: {e}")
                if "429" in str(e) or "401" in str(e) or "403" in str(e) or "402" in str(e):
                    break                       # out of quota or a bad key: no point retrying, go to the next provider
                time.sleep(2 if os.environ.get("DIGEST_FAST") else 8)
            except (json.JSONDecodeError, KeyError, IndexError, TypeError):
                errors.append(f"{name}: answer was not the JSON asked for")
                break
    raise AIError("; ".join(errors))


# ---------------------------------------------------------------- the guard
def clean_facts(raw, text):
    """Keeps only what the page itself contains. Returns (facts, number of items dropped)."""
    hay = " " + norm(text) + " "
    present = lambda s: bool(norm(s)) and (" " + norm(s) + " ") in hay
    dropped = 0
    facts = {}
    raw = raw if isinstance(raw, dict) else {}
    reg = raw.get("regulation")
    facts["regulation"] = reg if isinstance(reg, str) and re.fullmatch(r"[A-Z]-[A-Z]", reg) else None
    for k in ("starts", "ends"):
        d = raw.get(k)
        ok = isinstance(d, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)
        if ok:
            y, _, dd = d.split("-")
            ok = y in text and re.search(r"(?<!\d)0?%d(?!\d)" % int(dd), text) is not None
        facts[k] = d if ok else None
        dropped += 1 if (d and not ok) else 0
    for k in LIST_KEYS:
        keep = []
        for item in raw.get(k) or []:
            if isinstance(item, str) and present(item):
                if item.strip() not in keep:
                    keep.append(item.strip())
            else:
                dropped += 1
        facts[k] = keep[:120]
    ch = []
    for item in raw.get("changes") or []:
        if isinstance(item, dict) and isinstance(item.get("what"), str) and present(item["what"]):
            ch.append({"what": item["what"].strip(), "detail": str(item.get("detail") or "")[:300].strip()})
        else:
            dropped += 1
    facts["changes"] = ch[:120]
    return facts, dropped


def diff_facts(old, new):
    """What is in `new` that was not in `old` (everything, when there is no `old`)."""
    old = old or {}
    d = {}
    for k in ("regulation", "starts", "ends"):
        if new.get(k) and new.get(k) != old.get(k):
            d[k] = (old.get(k), new[k])
    for k in LIST_KEYS:
        seen = {norm(x) for x in old.get(k, [])}
        add = [x for x in new.get(k, []) if norm(x) not in seen]
        if add:
            d[k] = add
    seen = {norm(c["what"]) + "|" + norm(c["detail"]) for c in old.get("changes", [])}
    add = [c for c in new.get("changes", []) if norm(c["what"]) + "|" + norm(c["detail"]) not in seen]
    if add:
        d["changes"] = add
    return d


# ---------------------------------------------------------------- the rest
def current_rules():
    r = json.load(open(os.path.join(ROOT, "data", "ruleset.json")))
    m = re.search(r"Regulation\s+([A-Z])-([A-Z])", r.get("short", ""))
    return r, (m.group(1), m.group(2)) if m else (None, None)


def page_list(cfg, series, letter):
    """[(key, url, role)] with the {series}/{letter} placeholders filled for the current and the next regulation."""
    out = []
    for p in cfg.get("pages", []):
        url = p["url"]
        if "{letter}" in url or "{Letter}" in url:
            if not letter:
                continue
            for role, l in (("current", letter), ("next", chr(ord(letter) + 1))):
                if l > "Z":
                    continue
                u = url.format(series=series.lower(), Series=series, letter=l.lower(), Letter=l)
                out.append((f"{p['name']}:{series}-{l}", u, role))
        else:
            out.append((p["name"], url, "other"))
    return out


def showdown_changes(since, fetch_first):
    """Commits to Showdown's Champions engine (and Champions lines of the format list) since `since`, from ps/."""
    ps = os.path.join(ROOT, "ps")
    if not os.path.isdir(os.path.join(ps, ".git")):
        return [], "ps/ (Showdown) is not installed here"
    note = ""
    ref = "origin/master"
    if fetch_first:
        try:
            subprocess.run(["git", "-C", ps, "fetch", "-q", "origin", "master"], check=True, timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (subprocess.SubprocessError, OSError):
            note = "could not fetch Showdown from GitHub; used the copy already here"
    if subprocess.run(["git", "-C", ps, "rev-parse", "-q", "--verify", ref], capture_output=True).returncode != 0:
        ref = "HEAD"
    out = []
    for paths, only in ((["data/mods/champions"], None), (["config/formats.ts"], re.compile(r"champions|\breg(ulation)?\b.*\bm-|\bm-[a-z]\b", re.I))):
        r = subprocess.run(["git", "-C", ps, "log", ref, f"--since={since}", "--format=%cs|%h|%s", "--"] + paths,
                           capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if only is None or only.search(line.split("|", 2)[2]):
                if line not in out:
                    out.append(line)
    return sorted(out, reverse=True)[:40], note


def pool_species(rules):
    try:
        pool = json.load(open(os.path.join(ROOT, rules["sets"])))["pokemon"]
    except (OSError, KeyError, ValueError):
        return None
    return {norm(k) for k in pool}


def base_species(name):
    n = re.sub(r"\(.*?\)", "", name)
    n = re.sub(r"^\s*mega\s+", "", n, flags=re.I)
    n = re.sub(r"\s+(mega|x|y)\s*$", "", n, flags=re.I)
    return norm(n)


def gap(new_names, pool):
    """New Pokémon (base species) that have no entry in our set pool."""
    if pool is None:
        return []
    seen, out = set(), []
    for name in new_names:
        b = base_species(name)
        if b and b not in seen:
            seen.add(b)
            if not any(b == p or b.startswith(p + " ") for p in pool):
                out.append(name if "(" not in name and not name.lower().startswith("mega ") else b.title())
    return out


def notify(msg):
    topic = ""
    try:
        topic = open(os.path.join(ROOT, "server", ".ntfy_topic")).read().strip()
    except OSError:
        pass
    log("ALERT: " + msg.replace("\n", " / "))
    if topic and not os.environ.get("DIGEST_NO_NOTIFY"):
        try:
            req = urllib.request.Request("https://ntfy.sh/" + topic, data=msg.encode(), method="POST",
                                         headers={"Title": "Bocaj Champions digest"})
            urllib.request.urlopen(req, timeout=20).read()
        except OSError:
            pass


def show():
    try:
        s = json.load(open(STATE))
    except (OSError, ValueError):
        print("never run")
        return
    pages = s.get("pages", {})
    ok = sum(1 for p in pages.values() if p.get("status") == 200)
    nf = sum(1 for p in pages.values() if p.get("status") in (404, 410))
    print(f"last run {s.get('last_run_text', '?')}: {ok} page(s) read, {nf} not published yet, {s.get('last_news', 0)} news item(s), "
          f"{s.get('last_gap', 0)} new Pokémon without sets (details: runs/champions/latest.md)")


def bullet_changes(d):
    lines = []
    for k, label in (("new_pokemon", "New Pokémon"), ("new_megas", "New Megas"), ("new_items", "New items"), ("removed", "Removed")):
        if d.get(k):
            lines.append(f"{label} ({len(d[k])}): " + ", ".join(d[k]))
    for c in d.get("changes", []):
        lines.append(f"Change: {c['what']}: {c['detail']}")
    return lines


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--sources", default=os.path.join(ROOT, "data", "champions_sources.json"))
    ap.add_argument("--no-fetch-showdown", action="store_true", help="do not run git fetch in ps/ first")
    a = ap.parse_args()
    if a.show:
        show()
        return 0
    os.makedirs(OUT, exist_ok=True)
    try:
        state = json.load(open(STATE))
    except (OSError, ValueError):
        state = {}
    pages_state = state.setdefault("pages", {})
    rules, (series, letter) = current_rules()
    cfg = json.load(open(a.sources))
    news, alerts, problems, summaries = [], [], [], []

    def add(msg, alert=True):
        news.append(msg)
        if alert:
            alerts.append(msg)

    current_new_pokemon = []
    any_failed_ai = False

    for key, url, role in page_list(cfg, series, letter):
        prev = pages_state.get(key, {})
        try:
            status, raw = fetch(url)
        except OSError as e:
            problems.append(f"{key}: could not reach {url} ({e})")
            continue
        if status != 200:
            if prev.get("status") == 200:
                problems.append(f"{key}: the page now answers HTTP {status} ({url})")
            pages_state[key] = {**prev, "status": status, "checked": stamp(), "url": url, "role": role}
            continue
        text = html_to_text(raw)
        if len(text) < 200:
            problems.append(f"{key}: the page has almost no readable text (it may need JavaScript): {url}")
            pages_state[key] = {**prev, "status": 200, "checked": stamp(), "url": url, "role": role}
            continue
        h = hashlib.sha256(norm(text).encode()).hexdigest()
        first_ok = prev.get("status") != 200
        if prev.get("hash") == h and prev.get("facts") is not None:
            pages_state[key] = {**prev, "status": 200, "checked": stamp()}
            facts = prev["facts"]
            log(f"{key}: page unchanged, the AI was not used")
        else:
            body = text[:MAX_CHARS]
            try:
                who, rawfacts = ask_ai(f"Page: {url}\n\nText of the page:\n{body}")
            except AIError as e:
                problems.append(f"{key}: the page changed but no AI could read it ({e}); trying again tomorrow")
                any_failed_ai = True
                continue
            facts, dropped = clean_facts(rawfacts, body)
            log(f"{key}: read by {who}; {sum(len(facts[k]) for k in LIST_KEYS)} names, {len(facts['changes'])} changes, {dropped} dropped by the guard")
            d = diff_facts(prev.get("facts"), facts)
            if role == "next" and first_ok:
                add(f"A page for the NEXT regulation appeared: {url}")
            if d:
                head = f"{key}: " + ("first look" if not prev.get("facts") else "changed")
                if facts.get("regulation") or facts.get("starts"):
                    head += f" (Regulation {facts.get('regulation') or '?'}, {facts.get('starts') or '?'} to {facts.get('ends') or '?'})"
                add(head)
                news.extend("    " + l for l in bullet_changes(d))
            if dropped:
                summaries.append(f"{key}: the guard dropped {dropped} item(s) the AI reported that are not on the page")
            pages_state[key] = {"status": 200, "hash": h, "facts": facts, "checked": stamp(), "url": url, "role": role,
                                "read_by": who}

    # what the current regulation's pages say, from the stored facts (so a page the AI could not read today still counts)
    ends_seen = set()
    for key, p in pages_state.items():
        f = p.get("facts")
        if p.get("role") != "current" or p.get("status") != 200 or not f:
            continue
        current_new_pokemon += f.get("new_pokemon", []) + f.get("new_megas", [])
        ends = f.get("ends")
        if ends and ends not in ends_seen:
            ends_seen.add(ends)
            try:
                left = (date.fromisoformat(ends) - now_utc().date()).days
                if 0 <= left <= 7:
                    add(f"Regulation {f.get('regulation') or letter} ends in {left} day(s), on {ends}.")
            except ValueError:
                pass

    since = state.get("last_run_iso") or (now_utc() - timedelta(days=14)).strftime("%Y-%m-%d")
    commits, cnote = showdown_changes(since, not a.no_fetch_showdown)
    if cnote:
        problems.append(cnote)
    new_commits = [c for c in commits if c not in state.get("seen_commits", [])]
    if new_commits:
        add(f"Showdown changed its Champions engine ({len(new_commits)} commit(s)):", alert=False)
        news.extend("    " + c.replace("|", "  ", 1).replace("|", "  ", 1) for c in new_commits[:12])
        # commits that mention a regulation are worth one phone alert line; the rest stay in the digest file
        regs = [c.split("|", 2)[2] for c in new_commits if re.search(r"regulation|\breg\s+m-|\bm-[a-z]\b", c.split("|", 2)[2], re.I)]
        if regs:
            alerts.append(f"Showdown: {len(regs)} commit(s) mention a regulation, newest: {regs[0]}")
    state["seen_commits"] = (commits + state.get("seen_commits", []))[:200]

    missing = gap(current_new_pokemon, pool_species(rules))
    gap_changed = sorted(missing) != sorted(state.get("gap", []))
    if missing and gap_changed:
        add(f"{len(missing)} new Pokémon have no sets in our pool, so they are not played yet: " + ", ".join(missing))
    state["gap"] = missing

    # the files
    lines = [f"# Champions digest, {stamp()}", "", f"Our rules: {rules.get('short')} ({rules.get('id')})", ""]
    lines += ["## News since the last run", ""] + ([f"- {n}" if not n.startswith("    ") else n for n in news] or ["- nothing new"]) + [""]
    if problems or summaries:
        lines += ["## Problems", ""] + [f"- {p}" for p in problems + summaries] + [""]
    lines += ["## What the pages say now", ""]
    for key, p in pages_state.items():
        f = p.get("facts")
        if p.get("status") == 200 and f:
            lines.append(f"### {key} ({p.get('url')}), read by {p.get('read_by', '?')}, checked {p.get('checked')}")
            lines.append(f"Regulation {f.get('regulation') or '?'}: {f.get('starts') or '?'} to {f.get('ends') or '?'}")
            lines += bullet_changes(f)
            lines.append("")
        elif p.get("status") not in (None, 200):
            lines.append(f"### {key}: HTTP {p.get('status')} (not published yet), checked {p.get('checked')}\n")
    if missing:
        lines += ["## New Pokémon without sets in our pool", "", ", ".join(missing), ""]
    if commits:
        lines += ["## Showdown's recent Champions changes", ""] + ["- " + c.replace("|", "  ", 1).replace("|", "  ", 1) for c in commits[:25]] + [""]
    text = "\n".join(lines)
    open(os.path.join(OUT, "latest.md"), "w").write(text)
    if news:
        open(os.path.join(OUT, f"digest-{now_utc().strftime('%Y-%m-%d')}.md"), "w").write(text)

    state["last_run_text"] = stamp()
    if not any_failed_ai:
        state["last_run_iso"] = now_utc().strftime("%Y-%m-%d")
    state["last_news"] = sum(1 for n in news if not n.startswith("    "))
    state["last_gap"] = len(missing)
    json.dump(state, open(STATE + ".tmp", "w"), indent=1, ensure_ascii=False)
    os.replace(STATE + ".tmp", STATE)

    if alerts or problems:
        msg = "\n".join((alerts + [f"Problem: {p}" for p in problems])[:8])
        notify(msg[:900] + "\nDetails: runs/champions/latest.md on the server")
    else:
        log("nothing new today")
    return 1 if any_failed_ai else 0


if __name__ == "__main__":
    sys.exit(main())
