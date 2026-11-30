"""Team synergy analysis for the Foul Play battle simulator.

Pair synergy (how two Pokémon do together) is gone. This asks one question of the whole team:
does the way six Pokémon fit together change how often the team wins, beyond how strong its
members are on their own?

Model (logistic, one row per battle, team A against team B, seat advantage as the intercept):
    logit P(A wins) = seat + sum(solo[i] for i in A) - sum(solo[j] for j in B)
                           + c . (raw(A) - raw(B)) + w . (fit(A) - fit(B))
  * solo[i]  what Pokémon i adds on its own (ridge-shrunk, one number per Pokémon)
  * raw()    average base stat total and bulk of the six: how strong they are, not how they fit
  * fit()    18 team-composition features: shared weaknesses, coverage, speed, hazards and removal,
             recovery, setup, status, pivots, attack balance, ... (sim/src/team_features.js)
  * w        how much each fit feature matters. The team synergy score of a team is w . fit.
Pokémon "team fit" = how much its presence changes the synergy score of the team around it,
averaged over 20,000 random teams. Everything is checked out of sample (5-fold CV by team pair).

    venv/bin/python analysis/team_synergy.py
"""
import glob, json, math, os, subprocess, sys, zlib
import numpy as np
from scipy.optimize import minimize

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "analysis")
LABELS = {
    "weakStackMax": ("Stacked weakness", "Most members weak to one type, minus members that resist it"),
    "nUnresisted": ("Types nobody resists", "Attack types that no member resists or is immune to"),
    "nWeak3": ("Types hitting 3+ members", "Attack types that 3 or more members are weak to"),
    "seCoverage": ("Super-effective reach", "Types the team's damaging moves hit super effectively"),
    "stabTypes": ("STAB types", "Different types of same-type attack bonus moves"),
    "fastCount": ("Fast members", "Members with base Speed 100 or more"),
    "slowCount": ("Slow members", "Members with base Speed 50 or less"),
    "speedControl": ("Speed control moves", "Thunder Wave, Icy Wind, Tailwind, Trick Room and similar"),
    "hazards": ("Hazard moves", "Stealth Rock, Spikes, Toxic Spikes, Sticky Web"),
    "hazardRemoval": ("Hazard removal", "Members with Rapid Spin, Defog, Mortal Spin, Tidy Up"),
    "recovery": ("Recovery users", "Members with a healing move"),
    "setup": ("Setup users", "Members with a stat-boosting setup move"),
    "statusers": ("Status users", "Members that can burn, paralyse, poison or put to sleep"),
    "pivots": ("Pivot users", "U-turn, Volt Switch, Flip Turn, Parting Shot and similar"),
    "priority": ("Priority attackers", "Members with a damaging priority move"),
    "weatherSetter": ("Weather or terrain setter", "A member whose ability sets weather or terrain"),
    "attackBalance": ("Physical/special balance", "1 = even mix of physical and special, 0 = all one kind"),
    "avgBulk": ("Average bulk", "Typical base HP, Defense and Sp. Def of the six"),
    "avgBST": ("Average base stat total", "Overall raw stats of the six"),
    "hasMega": ("Has a Mega Evolution", "At least one member holds a Mega Stone"),
}


def node(*args, stdout):
    subprocess.run(["node", *args], cwd=os.path.join(ROOT, "sim"), check=True, stdout=stdout)


def load_battles():
    runs = sorted(glob.glob(os.path.join(ROOT, "runs", "mvp", "b*")))
    runs = [r for r in runs if os.path.isdir(r)]
    path = os.path.join(OUT, "battles.jsonl")
    with open(path, "w") as f:
        node("src/extract_battles.js", *runs, stdout=f)
    return [json.loads(l) for l in open(path)]


def load_random_teams(n=20000, seed=99):
    path = os.path.join(OUT, "random_teams.jsonl")
    if not os.path.exists(path):
        with open(path, "w") as f:
            node("src/random_team_features.js", str(n), str(seed), stdout=f)
    rows = [json.loads(l) for l in open(path)]
    return rows


def sigmoid(x):
    return 1 / (1 + np.exp(-np.clip(x, -30, 30)))


def fit(X, y, lam):
    """Ridge logistic regression: sum of log loss + 0.5 * lam . beta^2 (lam 0 = unpenalised)."""
    def f(b):
        eta = X @ b
        p = sigmoid(eta)
        loss = np.sum(np.logaddexp(0, eta) - y * eta) + 0.5 * np.sum(lam * b * b)
        return loss, X.T @ (p - y) + lam * b
    r = minimize(f, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B", options={"maxiter": 500})
    return r.x


def covariance(X, b, lam):
    p = sigmoid(X @ b)
    H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(lam)
    return np.linalg.inv(H)


def logloss(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def wilson(w, n, z=1.96):
    if n == 0:
        return 0.0, 1.0
    p = w / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def main():
    battles = load_battles()
    rand = load_random_teams()
    names = sorted({e for b in battles for s in "AB" for e in b[s]["team"]} | {e for r in rand for e in r["entries"]})
    idx = {n: i for i, n in enumerate(names)}
    P = len(names)
    fn = json.load(open(os.path.join(ROOT, "sim", "src", "feature_names.json")))
    F = len(fn)
    # raw power is a control, not synergy: average base stats and bulk say how strong the six are, not how they fit
    CTRL = [fn.index(k) for k in ("avgBST", "avgBulk")]
    FIT = [j for j in range(F) if j not in CTRL]

    # standardise features by the spread of random teams
    RF = np.array([r["f"] for r in rand], float)
    mu, sd = RF.mean(0), RF.std(0) + 1e-9
    RZ = (RF - mu) / sd

    n = len(battles)
    y = np.array([b["winner"] == "A" for b in battles], float)
    ind = np.zeros((n, P))
    zf = np.zeros((n, F))
    for k, b in enumerate(battles):
        for e in b["A"]["team"]:
            ind[k, idx[e]] += 1
        for e in b["B"]["team"]:
            ind[k, idx[e]] -= 1
        zf[k] = (np.array(b["A"]["f"]) - np.array(b["B"]["f"])) / sd
    seat = np.ones((n, 1))
    groups = np.array([zlib.crc32(f'{b["batch"]}:{b["pair"]}'.encode()) % 5 for b in battles])

    BLOCKS = {"solo": ("ind",), "raw": ("ctrl",), "fit": ("fit",), "rawfit": ("ctrl", "fit"), "all": ("ind", "ctrl", "fit")}

    def design(kind):
        cols = [seat]
        for b in BLOCKS[kind]:
            cols.append(ind if b == "ind" else zf[:, CTRL] if b == "ctrl" else zf[:, FIT])
        return np.hstack(cols)

    def lam_vec(kind, lam_solo, lam_struct):
        v = [np.zeros(1)]
        for b in BLOCKS[kind]:
            v.append(np.full(P, lam_solo) if b == "ind" else np.full(len(CTRL), 1.0) if b == "ctrl" else np.full(len(FIT), lam_struct))
        return np.concatenate(v)

    def cv(kind, lam_solo, lam_struct):
        X = design(kind)
        lam = lam_vec(kind, lam_solo, lam_struct)
        oof = np.zeros(n)
        for k in range(5):
            tr, te = groups != k, groups == k
            b = fit(X[tr], y[tr], lam)
            oof[te] = X[te] @ b
        return oof

    # seat-only baseline
    oof_seat = np.zeros(n)
    for k in range(5):
        tr, te = groups != k, groups == k
        oof_seat[te] = fit(seat[tr], y[tr], np.zeros(1)) @ np.ones(1)
    ll_seat = logloss(y, sigmoid(oof_seat))

    # pick the shrinkage by cross-validation
    best = {}
    for kind, grid in (("solo", [(l, 0) for l in (5, 15, 40, 120, 400)]),
                       ("raw", [(0, 0)]),
                       ("fit", [(0, l) for l in (5, 20, 80, 300, 1000)]),
                       ("rawfit", [(0, l) for l in (5, 20, 80, 300, 1000)]),
                       ("all", [(a, b) for a in (15, 40, 120, 400) for b in (5, 20, 80, 300)])):
        res = []
        for ls, lf in grid:
            oof = cv(kind, ls, lf)
            res.append((logloss(y, sigmoid(oof)).mean(), ls, lf, oof))
        res.sort(key=lambda r: r[0])
        best[kind] = res[0]
    models = []
    for kind, label in (("seat", "Seat only (who is player 1)"), ("solo", "Pokémon strength"),
                        ("raw", "Raw stats (base stats, bulk)"), ("fit", "Team fit (composition)"),
                        ("rawfit", "Raw stats + team fit"), ("all", "Everything together")):
        if kind == "seat":
            ll, extra = ll_seat, {}
        else:
            ll = logloss(y, sigmoid(best[kind][3]))
            extra = {"lamSolo": best[kind][1], "lamStruct": best[kind][2]}
        d = ll_seat - ll
        models.append({"model": kind, "label": label, "logLoss": round(float(ll.mean()), 5),
                       "gain": round(float(d.mean()), 5), "gainSe": round(float(d.std(ddof=1) / math.sqrt(n)), 5), **extra})

    # does team fit predict anything beyond raw stats? (paired, out of sample)
    d_fit = logloss(y, sigmoid(best["raw"][3])) - logloss(y, sigmoid(best["rawfit"][3]))
    fit_over_raw = {"gain": round(float(d_fit.mean()), 5), "se": round(float(d_fit.std(ddof=1) / math.sqrt(n)), 5)}
    d_all = logloss(y, sigmoid(best["solo"][3])) - logloss(y, sigmoid(best["all"][3]))
    fit_over_solo = {"gain": round(float(d_all.mean()), 5), "se": round(float(d_all.std(ddof=1) / math.sqrt(n)), 5)}

    # final fit of the combined model on all battles: seat | Pokémon strength | raw stats | team fit
    _, ls, lf, _ = best["all"]
    X = design("all")
    lam = lam_vec("all", ls, lf)
    beta = fit(X, y, lam)
    cov = covariance(X, beta, lam)
    nc, nf = len(CTRL), len(FIT)
    solo, solo_se = beta[1:1 + P], np.sqrt(np.diag(cov)[1:1 + P])
    w, w_se = beta[1 + P + nc:], np.sqrt(np.diag(cov)[1 + P + nc:])
    Cww = cov[1 + P + nc:, 1 + P + nc:]
    RZf = RZ[:, FIT]

    # team-fit-only model, for the plain "how much does each feature matter" table (no Pokémon identity)
    Xs = design("rawfit")
    ls_ = lam_vec("rawfit", 0, best["rawfit"][2])
    bs = fit(Xs, y, ls_)
    ws, ws_se = bs[1 + nc:], np.sqrt(np.diag(covariance(Xs, bs, ls_))[1 + nc:])

    feats = []
    for k2, j in enumerate(FIT):
        name = fn[j]
        lab, desc = LABELS[name]
        feats.append({"key": name, "label": lab, "desc": desc, "mean": round(float(mu[j]), 3), "sd": round(float(sd[j]), 3),
                      "effect": round(float(25 * w[k2]), 2), "se": round(float(25 * w_se[k2]), 2),
                      "effectAlone": round(float(25 * ws[k2]), 2), "seAlone": round(float(25 * ws_se[k2]), 2)})
    controls = []
    for k2, j in enumerate(CTRL):
        name = fn[j]
        lab, desc = LABELS[name]
        controls.append({"key": name, "label": lab, "desc": desc, "effect": round(float(25 * bs[1 + k2]), 2),
                         "se": round(float(25 * np.sqrt(np.diag(covariance(Xs, bs, ls_))[1 + k2])), 2)})

    # per-Pokémon team fit: change in the synergy score of the team around it (random teams)
    S = RZf @ w
    pokes = {}
    inc = np.zeros((len(rand), P), bool)
    for k, r in enumerate(rand):
        for e in r["entries"]:
            inc[k, idx[e]] = True
    overall_mean = S.mean()
    for e, i in idx.items():
        m = inc[:, i]
        if m.sum() < 30:
            continue
        mz = RZf[m].mean(0) - RZf.mean(0)
        fit_pp = 25 * float(mz @ w)
        fit_se = 25 * float(math.sqrt(max(mz @ Cww @ mz, 0)))
        top = np.argsort(-np.abs(mz * w))[:3]
        pokes[e] = {"name": e, "fit": round(fit_pp, 2), "fitSe": round(fit_se, 2),
                    "solo": round(float(25 * solo[i]), 2), "soloSe": round(float(25 * solo_se[i]), 2),
                    "fitDrivers": [{"key": fn[FIT[j]], "label": LABELS[fn[FIT[j]]][0], "pp": round(float(25 * mz[j] * w[j]), 2)} for j in top]}
    # raw battle record per Pokémon (descriptive; "brought" is chosen by the AI, so it is not a clean strength measure)
    raw = {}
    for b in battles:
        for s, t in (("A", "B"), ("B", "A")):
            won = b["winner"] == s
            for e in b[s]["team"]:
                r = raw.setdefault(e, {"team": 0, "teamWins": 0, "brought": 0, "wins": 0, "lead": 0, "hpWon": 0.0, "nWon": 0})
                r["team"] += 1
                r["teamWins"] += won
            for k2, e in enumerate(b[s]["brought"]):
                r = raw[e]
                r["brought"] += 1
                r["wins"] += won
                r["lead"] += k2 == 0
    rows = []
    for e, p in pokes.items():
        r = raw.get(e, {"team": 0, "teamWins": 0, "brought": 0, "wins": 0, "lead": 0})
        lo, hi = wilson(r["wins"], r["brought"])
        p.update({"team": r["team"], "teamWinRate": round(r["teamWins"] / r["team"], 4) if r["team"] else None,
                  "brought": r["brought"], "winRate": round(r["wins"] / r["brought"], 4) if r["brought"] else None,
                  "ciLo": round(lo, 4), "ciHi": round(hi, 4),
                  "pickRate": round(r["brought"] / r["team"], 4) if r["team"] else None,
                  "leadRate": round(r["lead"] / r["brought"], 4) if r["brought"] else None,
                  "total": round(p["solo"] + p["fit"], 2)})
        rows.append(p)
    rows.sort(key=lambda r: -r["total"])

    # out-of-sample check: do teams with a higher synergy score win more?
    def quint(oof, label):
        # compare in the fold-honest way: bin battles by the out-of-fold predicted advantage
        q = np.quantile(oof, [0.2, 0.4, 0.6, 0.8])
        b = np.searchsorted(q, oof)
        out = []
        for k in range(5):
            m = b == k
            lo, hi = wilson(int(y[m].sum()), int(m.sum()))
            out.append({"bin": k + 1, "n": int(m.sum()), "meanScore": round(float(oof[m].mean() * 25), 2),
                        "winRate": round(float(y[m].mean()), 4), "ciLo": round(lo, 4), "ciHi": round(hi, 4)})
        return {"label": label, "bins": out}
    calib = [quint(best["fit"][3] - best["fit"][3].mean(), "Team fit score (out of sample)"),
             quint(best["raw"][3] - best["raw"][3].mean(), "Raw stats score (out of sample)"),
             quint(best["solo"][3] - best["solo"][3].mean(), "Pokémon strength score (out of sample)")]

    # example teams: highest and lowest synergy among 20,000 random teams
    order = np.argsort(-S)
    show = lambda k: {"team": rand[k]["entries"], "score": round(float(25 * (S[k] - overall_mean)), 2)}
    best_teams = [show(k) for k in order[:10]]
    worst_teams = [show(k) for k in order[-5:][::-1]]

    # closeness
    margins = np.array([b[b["winner"]]["hp"] / 3 for b in battles])
    alive = np.array([b[b["winner"]]["alive"] for b in battles])
    turns = np.array([b["turns"] for b in battles])
    overview = {
        "battles": n, "pairs": len({(b["batch"], b["pair"]) for b in battles}),
        "avgTurns": round(float(turns.mean()), 2), "medianTurns": float(np.median(turns)),
        "seatAWin": round(float(y.mean()), 4),
        "closeShare": round(float((margins < 0.2).mean()), 4), "avgWinnerHp": round(float(margins.mean()), 3),
        "winnerOneLeft": round(float((alive == 1).mean()), 4),
        "pairsSplit": None, "pokemonSeen": len(raw),
        "megaShare": round(float(np.mean([bool(b[s]["mega"]) for b in battles for s in "AB"])), 4),
        "closeDefinition": "winner kept under 20% of its brought team's total HP",
    }
    # how often the same team pair gave one win each (play decided it) vs the same team won twice
    byp = {}
    for b in battles:
        byp.setdefault((b["batch"], b["pair"]), []).append(b["winner"] == "A" if b["swap"] == 0 else b["winner"] == "B")
    full = [v for v in byp.values() if len(v) == 2]
    overview["pairsSplit"] = round(sum(1 for v in full if v[0] != v[1]) / len(full), 4) if full else None
    overview["sameTeamWonBoth"] = round(sum(1 for v in full if v[0] and v[1] or (not v[0] and not v[1])) / len(full), 4) if full else None

    # does the structure score predict closeness? (bigger predicted gaps should give lopsided wins)
    report = {"overview": overview, "models": models, "fitOverRaw": fit_over_raw, "fitOverSolo": fit_over_solo, "controls": controls, "features": feats, "pokemon": rows, "calibration": calib,
              "bestTeams": best_teams, "worstTeams": worst_teams, "randomTeams": len(rand)}
    json.dump(report, open(os.path.join(OUT, "team_report.json"), "w"), indent=1)
    print(json.dumps({"overview": overview, "models": models}, indent=1))
    print("\nFeature effects (pp vs average opponent per +1 SD, combined model):")
    for f in sorted(feats, key=lambda f: -abs(f["effect"])):
        print(f"  {f['label']:28s} {f['effect']:+6.2f} ± {f['se']:.2f}")
    print("\nTop team fit:", [(r["name"], r["fit"]) for r in sorted(rows, key=lambda r: -r["fit"])[:8]])
    print("Bottom team fit:", [(r["name"], r["fit"]) for r in sorted(rows, key=lambda r: r["fit"])[:8]])


if __name__ == "__main__":
    main()
