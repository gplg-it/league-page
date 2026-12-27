"""Forecast models, out-of-sample testing, blending and the champion/challenger rule.

Three forecasts are made for every player and then blended:
  sleeper  the Sleeper (Rotowire) projection under league scoring
  own      a boosted-tree model on NFL data only, trained on 2009 onward
  hybrid   the same inputs plus the Sleeper projection, trained on 2018 onward (first year projections exist)
"""
import hashlib
import json

import lightgbm as lgb
import numpy as np
import pandas as pd
from joblib import Parallel, delayed
from scipy.optimize import nnls

from panel import FEATURES, GROUPS

EXPERTS = ["sleeper", "own", "hybrid"]
POSITIONS = ["QB", "RB", "WR", "TE", "K", "DEF"]
FIRST_PROJECTION = 2018
BLOCKS = ((1, 9), (10, 18))          # back-tests refit before week 1 and before week 10
BASE = {"drop": [], "leaves": 15, "rate": 0.05, "rounds": 200, "min_leaf": 80, "recency": 0}
PROMOTE_T = -2.7                      # about 1 in 280 by chance per challenger; roughly 15 are tried
PROMOTE_SEASONS = 2 / 3


def config_id(cfg, kind):
    return kind + "-" + hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:8]


def challengers(cfg):
    """One-step changes to the current champion: drop or restore a feature group, or retune the trees."""
    out = {}
    for g in GROUPS:
        drop = sorted(set(cfg["drop"]) ^ {g})
        out[("restore " if g in cfg["drop"] else "drop ") + g] = {**cfg, "drop": drop}
    out["deeper trees"] = {**cfg, "leaves": cfg["leaves"] * 2}
    out["shallower trees"] = {**cfg, "leaves": max(4, cfg["leaves"] // 2)}
    out["slower learning"] = {**cfg, "rate": cfg["rate"] / 2, "rounds": cfg["rounds"] * 2}
    out["favor recent seasons" if not cfg["recency"] else "weight seasons equally"] = {**cfg, "recency": 0 if cfg["recency"] else 5}
    return out


def matrix(p):
    if "pos" not in p:
        p["pos"] = p.position.map({k: i for i, k in enumerate(POSITIONS)}).astype("int8")
    return p


def columns(cfg, kind):
    f = [x for g, xs in GROUPS.items() if g not in cfg["drop"] for x in xs] + ["pos"]
    return f + (["sleeper"] if kind == "hybrid" else [])


def fit(tr, cfg, kind, threads=1):
    if kind == "hybrid":
        tr = tr[tr.sleeper > 0]
    w = None
    if cfg["recency"]:
        w = 0.5 ** ((tr.season.max() - tr.season) / cfg["recency"])
    prm = dict(objective="l2", learning_rate=cfg["rate"], num_leaves=cfg["leaves"], min_data_in_leaf=cfg["min_leaf"],
               feature_fraction=0.5, bagging_fraction=0.5, bagging_freq=1, lambda_l2=5, max_bin=63, force_col_wise=True,
               verbose=-1, num_threads=threads, seed=1, deterministic=True)
    x = columns(cfg, kind)
    return lgb.train(prm, lgb.Dataset(tr[x], tr.y, weight=w, categorical_feature=["pos"]), cfg["rounds"])


def predict(m, d, cfg, kind):
    return m.predict(d[columns(cfg, kind)], num_threads=1)


def oos_block(p, season, block, cfg, kind):
    """Forecast one block of weeks from a model that saw only earlier weeks."""
    a, b = block
    te = p[(p.season == season) & p.week.between(a, b) & p.y.notna()]
    if kind == "hybrid":
        te = te[te.sleeper > 0]
    tr = p[(p.t < season * 100 + a) & p.y.notna()]
    if te.empty or tr.empty or (kind == "hybrid" and tr.season.max() < FIRST_PROJECTION):
        return pd.Series(dtype=float)
    return pd.Series(predict(fit(tr, cfg, kind), te, cfg, kind), te.index)


def oos(p, jobs, seasons, workers=4):
    """jobs: {name: (cfg, kind)} -> DataFrame of out-of-sample forecasts indexed like p."""
    run = [(n, s, b, c, k) for n, (c, k) in jobs.items() for s in seasons for b in BLOCKS]
    res = Parallel(workers, max_nbytes="1M")(delayed(oos_block)(p, s, b, c, k) for _, s, b, c, k in run)
    out = {}
    for (n, *_), r in zip(run, res):
        out.setdefault(n, []).append(r)
    return pd.DataFrame({n: pd.concat([x for x in r if len(x)]) if any(map(len, r)) else pd.Series(dtype=float) for n, r in out.items()})


def blend_weights(d):
    """Per position: non-negative weights that sum to one, fitted on past forecasts and pulled toward equal."""
    out = {}
    for pos in POSITIONS:
        x = d[(d.position == pos)].dropna(subset=[*EXPERTS, "y"])
        k = len(EXPERTS)
        if len(x) < 200:
            out[pos] = [1 / k] * k
            continue
        a, y = x[EXPERTS].to_numpy(float), x.y.to_numpy(float)
        pull, one = np.sqrt(4000.0) * np.eye(k), 1e4 * np.ones((1, k))
        w, _ = nnls(np.vstack([a, pull, one]), np.concatenate([y, np.sqrt(4000.0) * np.ones(k) / k, [1e4]]))
        out[pos] = (w / w.sum()).round(4).tolist()
    return out


def apply_weights(d, w):
    m = np.array([w[p] for p in d.position])
    return (d[EXPERTS].to_numpy(float) * m).sum(axis=1)


def interval_table(d, col="blend"):
    """10th and 90th percentile of past errors by position and forecast size."""
    out = {}
    for pos in POSITIONS:
        x = d[d.position == pos].dropna(subset=[col, "y"])
        if len(x) < 200:
            continue
        edges = np.quantile(x[col], [0.25, 0.5, 0.75, 0.9]) if len(x) >= 1000 else np.quantile(x[col], [0.5])
        b = np.digitize(x[col], edges)
        err = (x.y - x[col]).to_numpy()
        out[pos] = {"edges": edges.tolist(), "q": [np.quantile(err[b == i], [0.1, 0.9]).tolist() for i in range(len(edges) + 1)]}
    return out


def intervals(d, table, col="blend"):
    lo, hi = np.full(len(d), np.nan), np.full(len(d), np.nan)
    for i, (pos, v) in enumerate(zip(d.position, d[col])):
        t = table.get(pos)
        if t and pd.notna(v):
            q = t["q"][int(np.digitize(v, t["edges"]))]
            lo[i], hi[i] = v + q[0], v + q[1]
    lo = np.where((d.position == "QB") | (d.position == "DEF") | (d.position == "K"), lo, np.maximum(lo, 0))
    return lo, hi


def roll_forward(d, window=3):
    """Week by week: weights and intervals learned only from earlier weeks' forecasts, then applied."""
    d = d.sort_values("t").copy()
    d["blend"], d["low10"], d["high90"] = np.nan, np.nan, np.nan
    hist = {}
    for t in sorted(d.t.unique()):
        now, past = d.index[d.t == t], d[(d.t < t) & (d.season >= t // 100 - window)]
        w = blend_weights(past)
        hist[int(t)] = w
        d.loc[now, "blend"] = apply_weights(d.loc[now], w)
        if past.blend.notna().sum() > 2000:
            lo, hi = intervals(d.loc[now], interval_table(past))
            d.loc[now, "low10"], d.loc[now, "high90"] = lo, hi
    return d, hist


def compare(d, new, old):
    """Paired test by week. Negative = `new` has the lower squared error."""
    x = d.dropna(subset=[new, old, "y"])
    diff = (x[new] - x.y) ** 2 - (x[old] - x.y) ** 2
    wk = diff.groupby(x.t).mean()
    by = diff.groupby(x.season).mean()
    se = wk.std() / np.sqrt(len(wk)) if len(wk) > 1 else np.nan
    return {"change_mse": float(wk.mean()), "t": float(wk.mean() / se) if se else 0.0, "weeks": len(wk),
            "seasons_better": int((by < 0).sum()), "seasons": len(by)}


def promote(r):
    return bool(r["t"] <= PROMOTE_T and r["seasons_better"] >= PROMOTE_SEASONS * r["seasons"])
