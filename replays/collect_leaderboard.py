#!/usr/bin/env python3
"""Collects public Showdown replays of the players on a format's ladder LEADERBOARD (the best players), anonymised.

    python3 replays/collect_leaderboard.py --format gen9championsbssregmd [--format ...] --top 100 --out replays/raw
    python3 replays/collect_leaderboard.py --show

For each format: reads the ladder's top list (pokemonshowdown.com/ladder/<format>.json), then for each of the first --top players
asks the replay site for that player's newest public replays in the format (--pages pages of 50), keeps only games that player
really played, and saves each new one to <out>/<id>.json with the names removed (replays/anonymise.py: both players become
"Player 1" / "Player 2", chat and spectator lines are dropped). Each saved game is tagged "source": "leaderboard" and
"rank_bucket": 10, 25, 50, 100 ... (the best rank of the players in it), never a name. Player names are used only to ask the
replay site and are never written to disk, logs or the state file. Re-running skips games already saved, so it runs daily.
The saved files go in the same folder as replays/collect_replays.py, so replays/parse_replays.py turns them into training data.
Polite: one request per second. Uses only the Python standard library."""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from anonymise import anonymise_replay  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STATE = os.path.join(ROOT, "runs", "leaderboard", "state.json")
LADDER = os.environ.get("LB_LADDER_BASE", "https://pokemonshowdown.com")
REPLAYS = os.environ.get("LB_REPLAY_BASE", "https://replay.pokemonshowdown.com")
UA = "BSS-Synergy-Lab leaderboard collector (research; one request per second)"
BUCKETS = (10, 25, 50, 100, 250, 500, 1000)


class NotJSON(Exception):
    pass


def toid(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def safe(url):
    """The URL for logs: a player's id is never printed."""
    return re.sub(r"([?&]user=)[^&]*", r"\1<hidden>", url)


def get_json(url, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8", "replace")
            try:
                return json.loads(body)
            except json.JSONDecodeError as e:
                raise NotJSON(safe(url)) from e
        except NotJSON:
            raise
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise NotJSON(f"{safe(url)}: HTTP {e.code}") from e
            err = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            err = type(e).__name__
        wait = 0.1 if os.environ.get("LB_FAST") else 5 * 2 ** k
        print(f"  {safe(url)}: {err}; retrying in {wait}s", file=sys.stderr)
        time.sleep(wait)
    raise RuntimeError(f"giving up on {safe(url)}")


def toplist(fmt):
    """[user id, ...] best first. Empty when the format has no leaderboard (yet)."""
    for url in (f"{LADDER}/ladder/{fmt}.json", f"{LADDER}/ladder/?format={fmt}&json"):
        try:
            data = get_json(url)
        except NotJSON:
            continue
        except RuntimeError as e:  # the site could not be reached: skip this format today, try again tomorrow
            print(f"{fmt}: could not read the leaderboard ({e}); trying again on the next run", file=sys.stderr)
            return []
        rows = data.get("toplist") if isinstance(data, dict) else None
        if rows:
            if all(isinstance(r.get("elo"), (int, float)) for r in rows):
                rows = sorted(rows, key=lambda r: -r["elo"])
            return [r.get("userid") or toid(r.get("username", "")) for r in rows if r.get("userid") or r.get("username")]
    return []


def bucket(rank):
    return next((b for b in BUCKETS if rank <= b), BUCKETS[-1])


def players_of(row):
    p = row.get("players") or []
    if isinstance(p, str):
        p = p.split(",")
    return {toid(x) for x in p}


def load_state():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def show():
    s = load_state()
    if not s:
        print("never run")
        return
    print(f"last run {s.get('last_run_text')}: {s.get('new_last_run', 0)} new, {s.get('total', 0)} leaderboard games collected "
          f"(formats: {', '.join(s.get('formats', []))}; best-rank buckets: " +
          ", ".join(f"top {b}: {n}" for b, n in sorted(s.get('by_bucket', {}).items(), key=lambda x: int(x[0]))) + ")")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", action="append", help="Showdown format id; repeat for several")
    ap.add_argument("--top", type=int, default=100, help="how many leaderboard players to follow")
    ap.add_argument("--pages", type=int, default=1, help="pages of 50 newest replays per player")
    ap.add_argument("--max", type=int, default=600, help="stop after this many new games in one run")
    ap.add_argument("--out", default=os.path.join(ROOT, "replays", "raw"))
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        show()
        return 0
    if not a.format:
        ap.error("give at least one --format")
    os.makedirs(a.out, exist_ok=True)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    have = {f[:-5] for f in os.listdir(a.out) if f.endswith(".json")}
    state = load_state()
    state.setdefault("by_bucket", {})
    new = 0
    checked_users = unmatched_users = 0
    for fmt in a.format:
        users = toplist(fmt)[: a.top]
        if not users:
            print(f"{fmt}: no leaderboard available (the format may have no ladder yet)")
            continue
        print(f"{fmt}: following the top {len(users)} players")
        for rank, uid in enumerate(users, 1):
            if new >= a.max:
                break
            got = 0
            rows_seen = rows_mine = 0
            for page in range(1, a.pages + 1):
                q = urllib.parse.urlencode({"user": uid, "format": fmt, "page": page})
                try:
                    rows = get_json(f"{REPLAYS}/search.json?{q}")
                except (NotJSON, RuntimeError):
                    break
                time.sleep(a.delay)
                if not isinstance(rows, list) or not rows:
                    break
                for r in rows[:50]:
                    rows_seen += 1
                    if uid not in players_of(r):
                        continue                      # the filter must only give this player's games
                    rows_mine += 1
                    rid = r.get("id")
                    if not rid or rid in have or r.get("private") not in (0, None) or new >= a.max:
                        continue
                    try:
                        rep = get_json(f"{REPLAYS}/{rid}.json")
                    except (NotJSON, RuntimeError):
                        continue
                    time.sleep(a.delay)
                    clean = anonymise_replay(rep)
                    clean["source"] = "leaderboard"
                    clean["rank_bucket"] = bucket(rank)
                    tmp = os.path.join(a.out, rid + ".json.tmp")
                    with open(tmp, "w") as f:
                        json.dump(clean, f)
                    os.replace(tmp, os.path.join(a.out, rid + ".json"))
                    have.add(rid)
                    new += 1
                    got += 1
                    state["by_bucket"][str(bucket(rank))] = state["by_bucket"].get(str(bucket(rank)), 0) + 1
                if len(rows) <= 50:
                    break
            checked_users += 1
            if rows_seen and not rows_mine:
                unmatched_users += 1
            if checked_users >= 5 and unmatched_users == checked_users:
                print("STOP: the replay search returned games but never this player's: the user filter seems to be ignored "
                      "(the replay API may have changed). Nothing more was saved.", file=sys.stderr)
                state["problem"] = "user filter ignored"
                state["last_run_text"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
                json.dump(state, open(STATE, "w"), indent=1)
                return 2
            if got:
                print(f"  #{rank}: {got} new game(s)")
    state.pop("problem", None)
    state["new_last_run"] = new
    state["total"] = state.get("total", 0) + new
    state["formats"] = a.format
    state["last_run_text"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    json.dump(state, open(STATE + ".tmp", "w"), indent=1)
    os.replace(STATE + ".tmp", STATE)
    print(f"done: {new} new leaderboard game(s) saved to {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
