"""Test whether player availability, weather and stadium type improve the rating-based game probabilities.

For every season and every snapshot week c (6-16) teams are rated with the live model's settings on games
through week c. Games of week c+1 and later (playoffs included) are then predicted from the ratings, first
alone (baseline) and then with each candidate input. Coefficients and return rates for a season are fitted only
on the other seasons. The same game is predicted from several snapshots, so comparisons are made season by season.

Rule, fixed before the results were seen: an input is adopted when its held-out log loss is lower than the
baseline's over all seasons pooled, lower in more than half of the seasons, and the mean seasonal gain is at
least twice its standard error.

Weather here is what was observed at the game, the best case for a forecast.
Usage: python3 backtest_inputs.py --db DB --out reports/inputs_backtest.json
"""
import argparse
import json
import math
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd
from scipy.special import log_ndtr
from scipy.optimize import minimize

import data
import features as F
import model
import run_weekly

SNAPSHOTS = range(6, 17)
INDOOR = {"dome", "closed"}
QB_STATUS = ("available", "out", "reserve")
MISS_STATUS = ("out", "reserve")
# candidate -> columns added to the baseline
CANDIDATES = {
    "Starting quarterback": ["qb"],
    "Other missing regulars": ["off", "def"],
    "Quarterback and missing regulars": ["qb", "off", "def"],
    "Wind 15+ mph (favorite's edge)": ["wind_fav"],
    "Rain or snow (favorite's edge)": ["precip_fav"],
    "Cold game, visitor from a dome or warm city": ["cold_visitor"],
    "Temperature unlike the visitor's home": ["temp_gap"],
    "Stadium type (indoor home field)": ["indoor_home"],
    "Indoor team playing outdoors": ["dome_team_out"],
    "All weather and stadium inputs": ["wind_fav", "precip_fav", "cold_visitor", "temp_gap", "indoor_home", "dome_team_out"],
}


def weather_table(con):
    """Observed weather per game: schedule-file value first, gamebook text where that is blank; NaN if neither."""
    w = pd.read_sql("SELECT g.game_id, g.season, g.home_team, g.roof, g.location, g.gameday, COALESCE(g.temp, w.text_temp_f) temp, "
                    "COALESCE(g.wind, w.text_wind_mph) wind, w.precipitation precip FROM games g LEFT JOIN game_weather w "
                    "USING(game_id)", con)
    w["outdoor"] = ~w.roof.isin(INDOOR)
    w["month"] = pd.to_datetime(w.gameday).dt.month
    home = w[w.location == "Home"]
    # A team is an indoor team in a season when most of its home games were under a roof.
    indoor_team = (home.groupby(["season", "home_team"])["outdoor"].mean() < 0.5).to_dict()
    # Usual home temperature in that month over all seasons; an indoor team counts as 70 F.
    month_temp = home[home.outdoor].groupby(["home_team", "month"])["temp"].mean().to_dict()
    return w.set_index("game_id"), indoor_team, month_temp


def weather_features(g, W, mu):
    w, indoor_team, month_temp = W
    r = w.loc[g["game_id"]]
    s, h, a = g["season"], g["home_team"], g["away_team"]
    out, neutral = bool(r.outdoor), g["location"] == "Neutral"
    usual = lambda t: 70.0 if indoor_team.get((s, t)) else month_temp.get((t, r.month), np.nan)
    temp = r.temp if out else 70.0
    gap = abs(usual(a) - temp) - abs(usual(h) - temp)
    warm = indoor_team.get((s, a), False) or usual(a) >= 60
    f = {"wind_fav": mu * float(out and r.wind >= 15), "precip_fav": mu * float(out and r.precip == 1),
         "cold_visitor": float(out and temp <= 32 and warm and not neutral),
         "temp_gap": 0.0 if neutral or math.isnan(gap) else gap / 10.0,
         "indoor_home": float(not out and not neutral),
         "dome_team_out": float(out) * (float(indoor_team.get((s, a), False)) - float(indoor_team.get((s, h), False)))}
    return f


def season_rows(args):
    db, season = args
    con = data.connect(db)
    H = F.History(con, max(season, 2002), season)
    W = weather_table(con)
    p = run_weekly.load_params()
    games = data.season_games(con, season, include_post=True)
    reg = [g for g in games if g["game_type"] == "REG"]
    teams = [t for t, _, _ in data.season_teams(con, season, reg)]
    rows = []
    for c in SNAPSHOTS:
        played = [g for g in reg if g["week"] <= c and g["result"] is not None]
        R = model.build_ratings(played, played, teams, p)
        fut = [g for g in games if g["week"] > c and g["result"] is not None]
        tc = {t: F.team_components(H, season, c, t, p["half_life_weeks"]) for t in teams}
        for g in fut:
            mu, _ = model.game_mu(dict(g, use_line=False), R, p)
            h, a = tc[g["home_team"]], tc[g["away_team"]]
            back = lambda s: sum(k * x["qb_return"][1] for k, x in ((1, h), (-1, a)) if x["qb_return"] and x["qb_return"][0] == s)
            rows.append({"season": season, "c": c, "game_id": g["game_id"], "h": g["week"] - c, "mu": mu,
                         "y": g["result"], "bucket": F.bucket(g["week"] - c), "qb_now": h["qb_now"] - a["qb_now"],
                         **{f"qb_{s}": back(s) for s in QB_STATUS},
                         **{f"{u}_past": h["past"][u] - a["past"][u] for u in ("off", "def")},
                         **{f"{u}_{s}": h["miss"][u][s] - a["miss"][u][s] for u in ("off", "def") for s in MISS_STATUS},
                         **weather_features(g, W, mu)})
    # Injury reports start in 2009 and snap counts in 2013; return rates are counted from 2013.
    return rows, (F.persistence(H, {season}) if season >= 2013 else None)


def apply_rates(d, qrate, orate):
    """Fill the availability columns using the given return rates."""
    rate = lambda R, s: d["bucket"].map(lambda b: R.get((s, b), (0.0, 0))[0])
    d = d.copy()
    d["qb"] = d.qb_now + sum(rate(qrate, s) * d[f"qb_{s}"] for s in QB_STATUS)
    for u in ("off", "def"):
        d[u] = sum(rate(orate, s) * d[f"{u}_{s}"] for s in MISS_STATUS) - d[f"{u}_past"]
    return d


def fit(X, mu, y, s):
    """Probit maximum likelihood for win/loss with the baseline margin as offset, light ridge."""
    sg = np.sign(y)
    f = lambda b: -log_ndtr(sg * (mu + X @ b) / s).sum() + 0.5 * (b @ b) * 1e-3
    return minimize(f, np.zeros(X.shape[1]), method="BFGS").x


def loso(folds, first, cols, s):
    """folds[z] holds every row with return rates counted without season z; folds[None] uses all seasons."""
    keep = lambda d: d[(d.y != 0) & (d.season >= first)]
    d = keep(folds[None])
    seasons = sorted(d.season.unique())
    rows, coefs = [], []
    for z in seasons:
        dz = keep(folds[z])
        tr, te = dz[dz.season != z], dz[dz.season == z]
        b = fit(tr[cols].to_numpy(float), tr.mu.to_numpy(), tr.y.to_numpy(), s)
        sg = np.sign(te.y.to_numpy())
        base = -log_ndtr(sg * te.mu.to_numpy() / s)
        new = -log_ndtr(sg * (te.mu.to_numpy() + te[cols].to_numpy(float) @ b) / s)
        rows.append((z, len(te), base.mean(), new.mean()))
        coefs.append(b)
    r = pd.DataFrame(rows, columns=["season", "n", "base", "new"])
    gain = r.base - r.new
    se = gain.std(ddof=1) / math.sqrt(len(r))
    full = fit(d[cols].to_numpy(float), d.mu.to_numpy(), d.y.to_numpy(), s)
    pooled = lambda c: float((r[c] * r.n).sum() / r.n.sum())
    res = {"seasons": len(r), "first": int(r.season.min()), "last": int(r.season.max()),
           "games": int(d.game_id.nunique()), "predictions": int(len(d)),
           "log_loss_base": pooled("base"), "log_loss_new": pooled("new"), "seasons_better": int((gain > 0).sum()),
           "mean_gain": float(gain.mean()), "se_gain": float(se), "z": float(gain.mean() / se),
           "coef": dict(zip(cols, map(float, full))),
           "coef_range": {c: [float(min(b[i] for b in coefs)), float(max(b[i] for b in coefs))] for i, c in enumerate(cols)}}
    res["adopted"] = bool(res["log_loss_new"] < res["log_loss_base"] and res["seasons_better"] > len(r) / 2 and res["z"] >= 2)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--last", type=int, default=2025)
    ap.add_argument("--live", help="write the settings the weekly run uses (availability.json)")
    ap.add_argument("--rows", help="also save the prediction rows (CSV)")
    a = ap.parse_args()
    seasons = range(2002, a.last + 1)
    with ProcessPoolExecutor(4) as ex:
        parts = dict(zip(seasons, ex.map(season_rows, [(a.db, s) for s in seasons])))
    raw = pd.DataFrame([r for rows, _ in parts.values() for r in rows])
    rates_without = lambda z: [F.rates([p[i] for y, (_, p) in parts.items() if p and y != z]) for i in (0, 1)]
    folds = {z: apply_rates(raw, *rates_without(z)) for z in [None, *seasons]}
    qrate, orate = rates_without(None)   # all seasons: for the live settings only
    if a.rows:
        folds[None].to_csv(a.rows, index=False)
    p = run_weekly.load_params()
    s = math.sqrt(p["sigma"] ** 2 + 2 * p["tau"] ** 2)
    results = {}
    for name, cols in CANDIDATES.items():
        first = 2013 if {"off", "def"} & set(cols) else 2009 if "qb" in cols else 2002
        results[name] = loso(folds, first, cols, s)
        r = results[name]
        print(f"{name:46s} {r['first']}-{r['last']} {r['log_loss_base']:.4f} -> {r['log_loss_new']:.4f} "
              f"better {r['seasons_better']}/{r['seasons']} z {r['z']:+.2f} {'ADOPT' if r['adopted'] else '-'} "
              + " ".join(f"{k}={v:+.3f}" for k, v in r["coef"].items()))
    fmt = lambda R: [{"status": k[0], "weeks_ahead": list(F.HBUCKETS[k[1]]), "rate": v[0], "n": v[1]} for k, v in sorted(R.items())]
    json.dump({"rule": __doc__.split("Rule, ")[1].split("\n\n")[0], "results": results,
               "qb_return_rates": fmt(qrate), "still_missing_rates": fmt(orate)}, open(a.out, "w"), indent=1)

    if a.live:
        json.dump({"note": "Written by backtest_inputs.py. qb_coefficient: points of margin per point of quarterback value. "
                           "Return rates: share of times a team's usual starter started again, by status and weeks ahead.",
                   "qb_coefficient": round(results["Starting quarterback"]["coef"]["qb"], 3), "qb_return_rates": fmt(qrate),
                   "tests": results}, open(a.live, "w"), indent=1)


if __name__ == "__main__":
    main()
