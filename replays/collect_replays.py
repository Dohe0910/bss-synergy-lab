"""Downloads public Pokémon Showdown replays for one format, politely and resumably.

    python3 collect_replays.py --format gen9championsbssregmc --max 5000 --out replays/

Each replay is saved as <out>/<id>.json (Showdown's own replay JSON: id, format, players, rating,
uploadtime and the full battle log). Re-running skips replays already saved, so it can run every day
and only fetch new ones. Uses only the Python standard library.
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request

BASE = "https://replay.pokemonshowdown.com"
UA = "BSS-Synergy-Lab replay collector (research; one request per second)"


def get(url, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # network blip or rate limit: back off and retry
            wait = 5 * 2 ** k
            print(f"  {url}: {e}; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"giving up on {url}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--format", default="gen9championsbssregmc")
    ap.add_argument("--max", type=int, default=1000, help="stop after this many new replays")
    ap.add_argument("--out", default="replays")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    ap.add_argument("--min-rating", type=int, default=0, help="skip replays below this ladder rating (0 = keep all)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    have = {f[:-5] for f in os.listdir(a.out) if f.endswith(".json")}
    new = 0
    before = None
    while new < a.max:
        q = {"format": a.format}
        if before:
            q["before"] = before
        page = get(f"{BASE}/search.json?{urllib.parse.urlencode(q)}")
        time.sleep(a.delay)
        if not page:
            break
        page_old = 0
        for r in page[:50]:  # the search returns 51 rows when there is another page
            if r["id"] in have:
                page_old += 1
                continue
            if a.min_rating and (r.get("rating") or 0) < a.min_rating:
                continue
            rep = get(f"{BASE}/{r['id']}.json")
            time.sleep(a.delay)
            with open(os.path.join(a.out, r["id"] + ".json"), "w") as f:
                json.dump(rep, f)
            have.add(r["id"])
            new += 1
            if new % 50 == 0:
                print(f"{new} new replays saved")
            if new >= a.max:
                break
        if len(page) <= 50:
            break  # no more pages
        before = page[49]["uploadtime"]
        if page_old == min(len(page), 50):
            break  # a whole page we already have: caught up with earlier runs
    print(f"done: {new} new replays, {len(have)} in {a.out}")


if __name__ == "__main__":
    main()
