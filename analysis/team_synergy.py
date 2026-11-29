"""Team synergy model for the Foul Play battles.

    python3 analysis/team_synergy.py        (after analysis/collect.py and the feature step; see run_all.sh)

Each battle is predicted from three parts for each side, compared between the two sides:
  solo power   one strength number per Pokémon (ridge-shrunk toward zero)
  raw power    average base stat total and average bulk of the six
  team fit     18 features of how the six fit together (sim/feat.js) plus "holds a Mega Stone"
and the seat (player 1 or 2). Penalties are chosen by 5-fold cross-validation, with folds split by team
pair so the same teams are never in both training and test data. Units: win-rate points, 25 x logit.

Writes analysis/team_report.json (for the page) and analysis/model.json (for the in-browser checker).
"""
import json, math, os, zlib
import numpy as np
from scipy.optimize import minimize

A_DIR = os.path.dirname(os.path.abspath(__file__))
PTS = 25.0
LABELS = {
    "weakStackMax": ("Stacked weakness", "Most members weak to one type, minus members that resist it"),
    "nUnresisted": ("Types nobody resists", "Attack types that no member resists or is immune to"),
    "nWeak3": ("Types hitting 3+ members", "Attack types that 3 or more members are weak to"),
    "seCoverage": ("Super-effective reach", "Types the team's damaging moves hit super effectively"),
    "stabTypes": ("STAB types", "Different types of same-type attack bonus moves"),
    "fastCount": ("Fast members", "Members with base Speed 100 or more"),
    "slowCount": ("Slow members", "Members with base Speed 50 or less"),
    "speedControl": ("Speed control moves", "Thunder Wave, Icy Wind, Tailwind, Trick Room and the like"),
    "hazards": ("Hazard moves", "Stealth Rock, Spikes, Toxic Spikes, Sticky Web"),
    "hazardRemoval": ("Hazard removal", "Members with Rapid Spin, Defog and the like"),
    "recovery": ("Recovery users", "Members with a recovery move"),
    "setup": ("Setup users", "Members with a stat-boosting move"),
    "statusers": ("Status users", "Members with a status move such as Will-O-Wisp or Toxic"),
    "pivots": ("Pivot users", "Members with U-turn, Volt Switch, Parting Shot and the like"),
    "priority": ("Priority attackers", "Members with a priority attacking move"),
    "weatherSetter": ("Weather or terrain setter", "A member whose ability sets weather or terrain"),
    "attackBalance": ("Physical/special balance", "1 when half the team is physical, 0 when all one kind"),
    "avgBulk": ("Average bulk", "Typical base HP, Defense and Sp. Def of the six"),
    "avgBST": ("Average base stat total", "Overall raw stats of the six"),
    "hasMega": ("Holds a Mega Stone", "At least one member holds a Mega Stone"),
}
CTRL = ["avgBST", "avgBulk"]


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def fit_logit(X, y, pen):
    """Ridge logistic regression; pen is the penalty per column. Returns (beta, covariance)."""
    def f(b):
        z = X @ b
        ll = np.sum(np.logaddexp(0, z) - y * z) + 0.5 * np.sum(pen * b * b)
        g = X.T @ (sigmoid(z) - y) + pen * b
        return ll, g
    b = minimize(f, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B", options={"maxiter": 2000}).x
    p = sigmoid(X @ b)
    H = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen)
    return b, np.linalg.pinv(H)


def main():
    battles = [json.loads(l) for l in open(os.path.join(A_DIR, "battles.jsonl"))]
    F = json.load(open(os.path.join(A_DIR, "features.json")))
    fn = F["featureNames"]
    fit_keys = [k for k in fn if k not in CTRL]
    ctrl_idx, fit_idx = [fn.index(k) for k in CTRL], [fn.index(k) for k in fit_keys]
    sides = np.array([[f[s][k] for k in fn] for f in F["battles"] for s in "AB"], dtype=float)
    mu, sd = sides.mean(0), sides.std(0) + 1e-9
    ZA = (np.array([[f["A"][k] for k in fn] for f in F["battles"]]) - mu) / sd
    ZB = (np.array([[f["B"][k] for k in fn] for f in F["battles"]]) - mu) / sd
    names = sorted({s for b in battles for side in "AB" for s in b[side]["team"]})
    ni = {s: i for i, s in enumerate(names)}
    n, P = len(battles), len(names)
    M = np.zeros((n, P))
    for r, b in enumerate(battles):
        for s in b["A"]["team"]:
            M[r, ni[s]] += 1
        for s in b["B"]["team"]:
            M[r, ni[s]] -= 1
    seat = np.array([1.0 if b["A"]["seat"] == "p1" else -1.0 for b in battles])[:, None]
    D = ZA - ZB
    y = np.array([1.0 if b["winner"] == "A" else 0.0 for b in battles])
    fold = np.array([zlib.crc32(f'{b["batch"]}-{b["pair"]}'.encode()) % 5 for b in battles])

    blocks = {"seat": seat, "solo": M, "ctrl": D[:, ctrl_idx], "fit": D[:, fit_idx]}
    specs = {"seat": [], "solo": ["solo"], "raw": ["ctrl"], "fit": ["fit"], "rawfit": ["ctrl", "fit"], "all": ["solo", "ctrl", "fit"]}
    labels = {"seat": "Seat only (who is player 1)", "solo": "Pokémon strength", "raw": "Raw stats (base stats, bulk)",
              "fit": "Team fit (composition)", "rawfit": "Raw stats + team fit", "all": "Everything together"}

    def design(parts):
        cols = [seat] + [blocks[p] for p in parts]
        return np.hstack(cols)

    def penalties(parts, ls, lf):
        pen = [1e-3]
        for p in parts:
            k = blocks[p].shape[1]
            pen += [ls] * k if p == "solo" else [lf] * k if p == "fit" else [1.0] * k
        return np.array(pen)

    def cv(parts, ls, lf):
        X = design(parts)
        pen = penalties(parts, ls, lf)
        pred = np.zeros(n)
        for k in range(5):
            tr, te = fold != k, fold == k
            b, _ = fit_logit(X[tr], y[tr], pen)
            pred[te] = X[te] @ b
        ll = np.logaddexp(0, pred) - y * pred
        return ll, pred

    base_ll = np.full(n, math.log(2))
    models, best = [], {}
    for m, parts in specs.items():
        grid_s = [10, 40, 120, 400] if "solo" in parts else [0]
        grid_f = [30, 100, 300, 1000] if "fit" in parts else [0]
        res = min(((cv(parts, ls, lf), ls, lf) for ls in grid_s for lf in grid_f), key=lambda r: r[0][0].mean())
        (ll, pred), ls, lf = res
        best[m] = (ls, lf, ll, pred)
        d = base_ll - ll
        models.append({"model": m, "label": labels[m], "logLoss": round(float(ll.mean()), 5), "gain": round(float(d.mean()), 5),
                       "gainSe": round(float(d.std() / math.sqrt(n)), 5), "lamSolo": ls, "lamStruct": lf})
    dfo = best["raw"][2] - best["rawfit"][2]
    fit_over_raw = {"gain": round(float(dfo.mean()), 5), "se": round(float(dfo.std() / math.sqrt(n)), 5)}

    # final model on all battles
    ls, lf = best["all"][0], best["all"][1]
    parts = specs["all"]
    X = design(parts)
    beta, cov = fit_logit(X, y, penalties(parts, ls, lf))
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    o = 1
    solo, solo_se = beta[o:o + P], se[o:o + P]
    o += P
    c, c_se = beta[o:o + 2], se[o:o + 2]
    o += 2
    w, w_se = beta[o:], se[o:]
    w_cov = cov[o:, o:]

    # out-of-sample component scores for the calibration charts
    cal = []
    Xs = {"Team fit score (out of sample)": "fit", "Raw stats score (out of sample)": "ctrl", "Pokémon strength (out of sample)": "solo"}
    comp = {k: np.zeros(n) for k in Xs.values()}
    for k in range(5):
        tr, te = fold != k, fold == k
        b, _ = fit_logit(X[tr], y[tr], penalties(parts, ls, lf))
        o = 1
        comp["solo"][te] = M[te] @ b[o:o + P]
        o += P
        comp["ctrl"][te] = D[te][:, ctrl_idx] @ b[o:o + 2]
        o += 2
        comp["fit"][te] = D[te][:, fit_idx] @ b[o:]
    for label, key in Xs.items():
        s = PTS * comp[key]
        qs = np.quantile(s, [0.2, 0.4, 0.6, 0.8])
        binno = np.searchsorted(qs, s)
        bins = []
        for q in range(5):
            m = binno == q
            k_, nn = y[m].sum(), m.sum()
            p = k_ / nn if nn else 0
            z = 1.96
            den = 1 + z * z / nn
            ctr = (p + z * z / (2 * nn)) / den
            half = z * math.sqrt(p * (1 - p) / nn + z * z / (4 * nn * nn)) / den
            bins.append({"bin": q + 1, "n": int(nn), "meanScore": round(float(s[m].mean()), 2), "winRate": round(float(p), 4),
                         "ciLo": round(ctr - half, 4), "ciHi": round(ctr + half, 4)})
        cal.append({"label": label, "bins": bins})

    # team fit for each Pokémon, from random teams of the same builder
    R = F["random"]
    RZ = (np.array([[t["f"][k] for k in fn] for t in R]) - mu) / sd
    rfit = RZ[:, fit_idx] @ w
    draws = np.random.default_rng(1).multivariate_normal(w, w_cov, size=200)
    rfit_draws = RZ[:, fit_idx] @ draws.T
    pokemon = []
    allz = RZ[:, fit_idx].mean(0)
    for s in names:
        has = np.array([s in t["team"] for t in R])
        if not has.any():
            continue
        fitp = PTS * (rfit[has].mean() - rfit.mean())
        fitd = PTS * (rfit_draws[has].mean(0) - rfit_draws.mean(0))
        contrib = PTS * w * (RZ[has][:, fit_idx].mean(0) - allz)
        drivers = sorted(range(len(fit_keys)), key=lambda j: -abs(contrib[j]))[:3]
        i = ni[s]
        pokemon.append({"name": s, "solo": round(float(PTS * solo[i]), 2), "soloSe": round(float(PTS * solo_se[i]), 2),
                        "fit": round(float(fitp), 2), "fitSe": round(float(fitd.std()), 2),
                        "fitDrivers": [{"key": fit_keys[j], "label": LABELS[fit_keys[j]][0], "pp": round(float(contrib[j]), 2)} for j in drivers],
                        "total": round(float(PTS * solo[i] + fitp), 2)})

    site = json.load(open(os.path.join(A_DIR, "site_data.json")))["pokemon"]
    entry = lambda sp, label: next((f["entry"] for f in site[sp]["forms"] if f["label"] == label), sp)
    order = np.argsort(-rfit)
    team_out = lambda i: {"team": R[i]["team"], "forms": [entry(sp, o) for sp, o in zip(R[i]["team"], R[i]["options"])],
                          "score": round(float(PTS * (rfit[i] - rfit.mean())), 2)}

    # single-feature effects (with raw power and seat held fixed)
    features = []
    for k, key in enumerate(fit_keys):
        j = fn.index(key)
        Xa = np.hstack([seat, D[:, ctrl_idx], D[:, [j]]])
        ba, ca = fit_logit(Xa, y, np.array([1e-3, 1, 1, 1]))
        features.append({"key": key, "label": LABELS[key][0], "desc": LABELS[key][1], "mean": round(float(mu[j]), 3),
                         "sd": round(float(sd[j]), 3), "effect": round(float(PTS * w[k]), 2), "se": round(float(PTS * w_se[k]), 2),
                         "effectAlone": round(float(PTS * ba[-1]), 2), "seAlone": round(float(PTS * math.sqrt(ca[-1, -1])), 2)})
    controls = [{"key": key, "label": LABELS[key][0], "desc": LABELS[key][1], "effect": round(float(PTS * c[k]), 2),
                 "se": round(float(PTS * c_se[k]), 2)} for k, key in enumerate(CTRL)]

    pairs = {}
    for b in battles:
        pairs.setdefault((b["batch"], b["pair"]), []).append(b["winner"])
    full = [v for v in pairs.values() if len(v) == 2]
    report = {
        "overview": {"battles": n, "pairs": len(pairs), "pairsSplit": round(sum(v[0] != v[1] for v in full) / max(1, len(full)), 4),
                     "megaShare": round(sum(bool(b[s]["mega"]) for b in battles for s in "AB") / (2 * n), 4)},
        "models": models, "fitOverRaw": fit_over_raw, "calibration": cal, "features": features, "controls": controls,
        "pokemon": pokemon, "bestTeams": [team_out(i) for i in order[:20]], "worstTeams": [team_out(i) for i in order[-20:][::-1]],
        "randomTeams": len(R),
    }
    json.dump(report, open(os.path.join(A_DIR, "team_report.json"), "w"), ensure_ascii=False)
    rsolo = np.array([sum(solo[ni[s]] for s in t["team"] if s in ni) for t in R])
    model = {"names": names, "featureNames": fn, "ctrl": ctrl_idx, "fitIdx": fit_idx, "mu": mu.tolist(), "sd": sd.tolist(),
             "seat": float(beta[0]), "solo": solo.tolist(), "soloSe": solo_se.tolist(), "c": c.tolist(), "w": w.tolist(),
             "meanTeamSolo": float(rsolo.mean()), "lamSolo": ls, "lamStruct": lf}
    json.dump(model, open(os.path.join(A_DIR, "model.json"), "w"))
    print(f"{n} battles, {P} Pokémon. Cross-validated gain over a coin flip (thousandths of log-loss):")
    for m in models:
        print(f"  {m['label']:32s} {1000 * m['gain']:6.1f} ± {1000 * m['gainSe']:.1f}")
    print(f"  Team fit on top of raw stats      {1000 * fit_over_raw['gain']:6.1f} ± {1000 * fit_over_raw['se']:.1f}")


if __name__ == "__main__":
    main()
