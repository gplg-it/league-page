"""Weekly fantasy forecast run: score what was forecast, learn from it, forecast the next games.

Usage: python3 fantasy/run.py --season 2026 [--state DIR] [--no-learn] [--workers 4]
Run after build_db.py --history, weather.py and fantasy/load.py (fantasy/weekly.sh does all of it).

State kept between runs in --state (the project folder):
  ledger/forecast_<season>_w<week>_<issued>.csv   every forecast as issued; never edited afterward
  snapshots/                                       Sleeper projections saved before kickoff
  champion.json, learning_log.csv                  current model settings, and every challenger tried
  cache/                                           out-of-sample forecasts for finished seasons
"""
import argparse
import glob
import hashlib
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import db  # noqa: E402
import forecast_model as M  # noqa: E402
import panel  # noqa: E402
from build_db import now_utc  # noqa: E402
from load import kickoffs  # noqa: E402

FIRST = 2009                                   # injury reports begin
OWN_FROM, HYBRID_FROM = 2012, 2019             # first season each model is tested on
KEY = ["season", "week", "player_id"]


def relevant(p):
    """Players a league would consider: a Sleeper projection, or before 2018 a recent average of 2+ points."""
    return (p.sleeper > 0) | ((p.season < M.FIRST_PROJECTION) & (p.pts_f >= 2))


def oos_cached(p, jobs, season, cache, workers):
    """Out-of-sample forecasts; finished seasons come from the cache when the code and settings match."""
    code = hashlib.sha256(b"".join(open(os.path.join(HERE, f), "rb").read() for f in ("forecast_model.py", "panel.py", "scoring.py"))).hexdigest()[:8]
    os.makedirs(cache, exist_ok=True)
    got, todo = {}, {}
    for name, (cfg, kind) in jobs.items():
        path = os.path.join(cache, f"{M.config_id(cfg, kind)}_{code}_{season - 1}.csv.gz")
        if os.path.exists(path):
            got[name] = pd.read_csv(path, dtype={"player_id": str})
        else:
            todo[name] = (cfg, kind, path)
    k = p[KEY]
    parts = {n: [k.reset_index().merge(d, "inner", KEY).set_index("index")["f"]] for n, d in got.items()}
    for kind, first in (("own", OWN_FROM), ("hybrid", HYBRID_FROM)):
        old = {n: (c, kd) for n, (c, kd, _) in todo.items() if kd == kind}
        if old:
            r = M.oos(p, old, range(first, season), workers)
            for n in old:
                f = r[n].dropna()
                k.loc[f.index].assign(f=f.round(4)).to_csv(todo[n][2], index=False)
                parts[n] = [f]
    now = M.oos(p, jobs, [season], workers)
    return pd.DataFrame({n: pd.concat([*parts[n], now[n].dropna()]) for n in jobs}).reindex(p.index)


def as_used(t, current, past):
    """Each week's forecast from the settings in force that week.

    current: forecasts of today's settings; past: [(last week they were in force, their forecasts)], oldest first.
    A change is chosen by looking at every week up to its adoption, so those weeks keep the settings it replaced."""
    f = current.copy()
    for until, old in reversed(past):
        f = f.where(t > until, old)
    return f


def learn(con, p, champ, season, week, cache, workers, log_path):
    """Test one-step changes to each model on held-out weeks; promote only a clear, repeated gain."""
    test = p[relevant(p) & p.y.notna()]
    rows = []
    for kind in ("own", "hybrid"):
        old = champ[kind]
        tries = M.challengers(old)
        jobs = {"champion": (old, kind), **{n: (c, kind) for n, c in tries.items()}}
        r = oos_cached(p, jobs, season, cache, workers).loc[test.index]
        d = test[["season", "week", "t", "y"]].join(r)
        best = None
        for n in tries:
            s = M.compare(d, n, "champion")
            s["ok"] = M.promote(s)
            rows.append([now_utc(), season, week, kind, M.config_id(old, kind), M.config_id(tries[n], kind), n, round(s["change_mse"], 5),
                         round(s["t"], 2), s["weeks"], s["seasons_better"], s["seasons"], 0])
            if s["ok"] and (best is None or s["change_mse"] < best[0]):
                best = (s["change_mse"], n, len(rows) - 1)
        if best:                                 # one change per run, so each is judged against the last
            champ.setdefault("replaced", []).append({"kind": kind, "until": season * 100 + week, "settings": old})
            champ[kind] = tries[best[1]]
            rows[best[2]][-1] = 1
    cols = [r[1] for r in con.execute("PRAGMA table_info(fantasy_learning)")]
    log = pd.DataFrame(rows, columns=cols)
    if os.path.exists(log_path):
        log = pd.concat([pd.read_csv(log_path), log], ignore_index=True)
    log.to_csv(log_path, index=False)
    return champ, log


def load_ledger(con, state):
    files = sorted(glob.glob(os.path.join(state, "ledger", "forecast_*.csv")))
    con.execute("DELETE FROM fantasy_forecast")
    if not files:
        return pd.DataFrame()
    led = pd.concat([pd.read_csv(f, dtype={"player_id": str}) for f in files], ignore_index=True)
    led.to_sql("fantasy_forecast", con, if_exists="append", index=False)
    return led


def score_ledger(con, led):
    """The last forecast issued before each kickoff, against the points actually scored."""
    con.execute("DELETE FROM fantasy_score")
    if led.empty:
        return pd.DataFrame()
    led = led[pd.to_datetime(led.issued_at) < pd.to_datetime(led.kickoff_utc)]
    led = led.sort_values("issued_at").drop_duplicates(KEY, keep="last")
    o = pd.read_sql("SELECT season, week, player_id, points FROM fantasy_outcome", con)
    g = pd.read_sql("SELECT season, week, home_team, away_team FROM games WHERE game_type='REG' AND result IS NOT NULL", con)
    done = {(r.season, r.week, panel.ALIAS.get(t, t)) for r in g.itertuples() for t in (r.home_team, r.away_team)}
    # box scores can arrive after the final score; a team counts only once some player of it has one
    boxed = set(con.execute("SELECT DISTINCT season, week, team FROM fantasy_outcome WHERE position<>'DEF'"))
    led = led[[k in done and k in boxed for k in zip(led.season, led.week, led.team)]].merge(o, "left", KEY)
    if led.empty:
        return led
    led["points"] = led.points.fillna(0.0)
    rows = []
    for (s, w), wk in led.groupby(["season", "week"]):
        for pos, d in [("ALL", wk), *wk.groupby("position")]:
            e, es = d.forecast - d.points, d.sleeper_projection - d.points
            rows.append((int(s), int(w), pos, len(d), (e ** 2).mean() ** .5, (es ** 2).mean() ** .5, e.abs().mean(), es.abs().mean(),
                         e.mean(), d.points.between(d.low10, d.high90).mean()))
    con.executemany("INSERT INTO fantasy_score VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return pd.read_sql("SELECT * FROM fantasy_score", con)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--db", default=db.FANTASY_DB)
    ap.add_argument("--state", default=db.STATE)
    ap.add_argument("--no-learn", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    os.makedirs(os.path.join(a.state, "ledger"), exist_ok=True)
    con = db.connect(a.db)
    p = M.matrix(panel.build(con, FIRST, a.season))
    done = p[(p.season == a.season) & p.y.notna()]
    week = int(done.week.max()) if len(done) else 0

    # 1. score the forecasts already issued
    live = score_ledger(con, load_ledger(con, a.state))

    # 2. learn
    cpath = os.path.join(a.state, "champion.json")
    champ = json.load(open(cpath)) if os.path.exists(cpath) else {"own": dict(M.BASE), "hybrid": dict(M.BASE)}
    cache = os.path.join(a.state, "cache")
    if not a.no_learn:
        champ, log = learn(con, p, champ, a.season, week, cache, a.workers, os.path.join(a.state, "learning_log.csv"))
        con.execute("DELETE FROM fantasy_learning")
        log.to_sql("fantasy_learning", con, if_exists="append", index=False)
        json.dump(champ, open(cpath, "w"), indent=1)

    # 3. blend weights and error ranges from past out-of-sample forecasts
    replaced = champ.get("replaced", [])
    jobs = {**{k: (champ[k], k) for k in ("own", "hybrid")}, **{f"replaced{i}": (x["settings"], x["kind"]) for i, x in enumerate(replaced)}}
    r = oos_cached(p, jobs, a.season, cache, a.workers)
    used = pd.DataFrame({k: as_used(p.t, r[k], [(x["until"], r[f"replaced{i}"]) for i, x in enumerate(replaced) if x["kind"] == k])
                         for k in ("own", "hybrid")})
    base = p[["season", "week", "t", "player_id", "position", "y", "sleeper", "pts_s"]]
    blendable = lambda x: x[(x.season >= HYBRID_FROM) & (x.sleeper > 0)].dropna(subset=["own", "hybrid", "y"])
    d = base.join(used)                         # reported accuracy: the settings in force each week
    b, _ = M.roll_forward(blendable(d))
    con.execute("DELETE FROM fantasy_backtest")
    full = d[(d.season >= OWN_FROM) & relevant(p) & d.y.notna()].join(b[["blend", "low10", "high90"]])
    full.rename(columns={"y": "actual", "pts_s": "recent_average"})[
        ["season", "week", "player_id", "position", "actual", "recent_average", "sleeper", "own", "hybrid", "blend", "low10", "high90"]
    ].to_sql("fantasy_backtest", con, if_exists="append", index=False)
    now = blendable(base.join(r[["own", "hybrid"]]))      # live weights and ranges: today's settings
    now = M.roll_forward(now)[0] if replaced else b
    recent = now[now.season >= a.season - 3]
    weights, ranges = M.blend_weights(recent), M.interval_table(recent)

    # 4. forecast every game not yet kicked off in the next unfinished week
    kick = kickoffs(con)
    p["kick"] = pd.to_datetime([kick.get(k) for k in zip(p.season, p.week, p.team)], utc=True)
    up = p[(p.season == a.season) & (p.kick > pd.Timestamp(now_utc())) & (p.sleeper > 0) & (p.pregame == 1)]
    f = up[up.week == up.week.min()].copy()
    if len(f):
        tr = p[p.y.notna()]
        for kind in ("own", "hybrid"):
            f[kind] = M.predict(M.fit(tr, champ[kind], kind, threads=a.workers), f, champ[kind], kind)
        f["blend"] = M.apply_weights(f, weights)
        f["low10"], f["high90"] = M.intervals(f, ranges)
        issued = now_utc()                      # stamped once the forecasts exist; a game that began meanwhile is dropped
        f = f[f.kick > pd.Timestamp(issued)]
    if len(f):
        cfg = {"champion": {k: champ[k] for k in ("own", "hybrid")}, "weights": weights}
        mid = "m-" + hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:8]
        con.execute("INSERT OR REPLACE INTO fantasy_model VALUES(?,?,?,?,?,?)",
                    (mid, issued, a.season, int(f.week.iloc[0]), json.dumps({**cfg, "ranges": ranges}), len(tr)))
        num = lambda v: None if pd.isna(v) else round(float(v), 3)
        led = pd.DataFrame({
            "issued_at": issued, "season": f.season, "week": f.week, "player_id": f.player_id, "player_name": f.name,
            "position": f.position, "team": f.team, "opponent": f.opponent, "kickoff_utc": f.kick.map(lambda t: t.isoformat()),
            "model_id": mid, "forecast": f.blend.round(2), "low10": f.low10.round(2), "high90": f.high90.round(2),
            "sleeper_projection": f.sleeper.round(2), "own_model": f.own.round(2), "hybrid_model": f.hybrid.round(2),
            "inputs_json": [json.dumps({c: num(v) for c, v in zip(panel.FEATURES, row)}) for row in f[panel.FEATURES].to_numpy()]})
        led = led.sort_values(["position", "forecast"], ascending=[True, False])
        stamp = issued.replace("-", "").replace(":", "").replace("+0000", "Z")
        path = os.path.join(a.state, "ledger", f"forecast_{a.season}_w{int(f.week.iloc[0]):02d}_{stamp}.csv")
        led.to_csv(path, index=False)
        led.to_sql("fantasy_forecast", con, if_exists="append", index=False)
        print(f"{len(led)} forecasts for week {int(f.week.iloc[0])} written to {path} (model {mid})")
    else:
        print("no game left to forecast")
    con.commit()
    print("weights", json.dumps(weights))
    if len(live):
        print(live.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
