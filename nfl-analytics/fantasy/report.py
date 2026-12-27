"""Write the weekly report (Markdown, JSON) and the results page from fantasy.sqlite.

Usage: python3 fantasy/report.py --out DIR
Every number is computed here from the database; nothing is typed in.
"""
import argparse
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import db  # noqa: E402
import league_test  # noqa: E402
import catalog  # noqa: E402
import forecast_model as M  # noqa: E402
import panel  # noqa: E402

GROUP_NAMES = {"form": "Recent scoring", "usage": "Usage (targets, carries, snaps)", "tracking": "Player tracking",
               "charting": "Charting (contact, drops, pressure)", "role": "Role and absent teammates", "injury": "Injury report",
               "opponent": "Opponent", "market": "Betting lines", "venue": "Weather, stadium and rest", "quarterback": "Quarterback quality",
               "team": "Team pass and run volume", "bio": "Age, experience and draft"}


def rmse(d, c):
    return float(((d[c] - d.actual) ** 2).mean() ** 0.5)


def collect(con, raw):
    b = pd.read_sql("SELECT * FROM fantasy_backtest", con)
    b["recent_average"] = b.recent_average.fillna(0.0)
    m = b.dropna(subset=["blend"]).copy()
    m["t"], m["y"] = m.season * 100 + m.week, m.actual
    f = pd.read_sql("SELECT * FROM fantasy_forecast WHERE issued_at=(SELECT MAX(issued_at) FROM fantasy_forecast)", con)
    led = pd.read_sql("SELECT * FROM fantasy_learning WHERE run_at>=(SELECT MAX(substr(run_at,1,10)) FROM fantasy_learning)", con)
    led = led.drop_duplicates(["kind", "champion", "change"], keep="last")
    aud = pd.read_sql("SELECT check_name, season, compared, mismatches, detail FROM fantasy_audit", con)
    own = b[b.own.notna()]
    lt, gain = league_test.run(con, raw)
    r = {
        "built_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "backtest": {
            "player_weeks": len(m), "seasons": [int(m.season.min()), int(m.season.max())],
            "rmse": {k: rmse(m, k) for k in ("recent_average", "sleeper", "own", "hybrid", "blend")},
            "mae": {k: float((m[k] - m.actual).abs().mean()) for k in ("recent_average", "sleeper", "own", "hybrid", "blend")},
            "by_season": [{"season": int(s), "n": len(d), "sleeper": rmse(d, "sleeper"), "blend": rmse(d, "blend")} for s, d in m.groupby("season")],
            "by_position": [{"position": p, "n": len(d), "sleeper": rmse(d, "sleeper"), "blend": rmse(d, "blend")}
                            for p, d in sorted(m.groupby("position"), key=lambda x: M.POSITIONS.index(x[0]))],
            "vs_sleeper": M.compare(m, "blend", "sleeper"),
            "inside_range": float(m[m.low10.notna()].eval("low10 <= actual <= high90").mean())},
        "own_vs_recent_average": [{"season": int(s), "n": len(d), "recent_average": rmse(d, "recent_average"), "own": rmse(d, "own")}
                                  for s, d in own.groupby("season")],
        "learning": led.to_dict("records"),
        "league": {"table": lt.to_dict("records"), **gain},
        "live_scores": pd.read_sql("SELECT * FROM fantasy_score", con).to_dict("records"),
        "variables": pd.read_sql("SELECT * FROM fantasy_variable", con).astype(object).where(lambda x: x.notna(), None).to_dict("records"),
        "audit": aud.astype(object).where(aud.notna(), None).to_dict("records"),
        "forecasts": [] if f.empty else f.drop(columns=["inputs_json"]).to_dict("records"),
    }
    return r


def points_check(r):
    a = pd.DataFrame(r["audit"])
    out = {}
    for k in ("nflverse_vs_sleeper_points", "league_recorded_points_vs_database"):
        d = a[a.check_name == k]
        out[k] = (int(d.compared.sum()), int(d.mismatches.sum()))
    return out


def markdown(r):
    bt, chk = r["backtest"], points_check(r)
    when = lambda t: dt.datetime.fromisoformat(t).astimezone(ZoneInfo("America/Los_Angeles")).strftime("%B %-d, %Y, %-I:%M %p Pacific")
    L = [f"# Fantasy forecast report [{when(r['built_at'])}]", ""]
    if r["forecasts"]:
        f = r["forecasts"][0]
        L += [f"Week {f['week']} forecasts: {len(r['forecasts'])} players, issued {when(f['issued_at'])}.", ""]
    L += ["## Accuracy on past seasons", "",
          f"Each forecast was made by a model that had seen only earlier weeks ({bt['player_weeks']:,} player-weeks, {bt['seasons'][0]} to {bt['seasons'][1]}). "
          "Typical error is the root-mean-square miss in league points; lower is better.", "",
          "| Forecast | Typical error | Average miss |", "|---|---|---|"]
    for k, n in (("recent_average", "Recent average"), ("own", "NFL data only"), ("sleeper", "Sleeper projection"), ("hybrid", "NFL data plus Sleeper"), ("blend", "Blend (used)")):
        L.append(f"| {n} | {bt['rmse'][k]:.3f} | {bt['mae'][k]:.3f} |")
    L += ["", "| Season | Sleeper | Blend |", "|---|---|---|"] + [f"| {x['season']} | {x['sleeper']:.3f} | {x['blend']:.3f} |" for x in bt["by_season"]]
    L += ["", f"Actual scores landed inside the forecast's low-high range {bt['inside_range']:.1%} of the time (target 80%).", "",
          "## NFL-data-only model against a recent average, 2012 on", "", "| Season | Recent average | NFL data only |", "|---|---|---|"]
    L += [f"| {x['season']} | {x['recent_average']:.3f} | {x['own']:.3f} |" for x in r["own_vs_recent_average"]]
    L += ["", "## What the learning loop tried", "", "Change in squared error against the current model; positive means the change made it worse.", "",
          "| Model | Change tried | Change in squared error | t | Seasons better | Adopted |", "|---|---|---|---|---|---|"]
    for x in sorted(r["learning"], key=lambda x: (x["kind"], -x["change_mse"])):
        L.append(f"| {x['kind']} | {x['change']} | {x['change_mse']:+.4f} | {x['t']:.2f} | {x['seasons_better']} of {x['seasons']} | {'yes' if x['promoted'] else 'no'} |")
    L += ["", "## On The League's own lineups (2024 on)", "", "| Forecast | Points scored by the lineup it picks | Winner picked | Brier score |", "|---|---|---|---|"]
    L += [f"| {x['forecast']} | {x['lineup_points']:.2f} | {x['winner_picked']:.1%} of {x['games']} | {x['brier']:.4f} |" for x in r["league"]["table"]]
    g = r["league"]
    L += ["", f"Lineups picked by the blend scored {g['lineup_gain_blend_vs_sleeper']:+.2f} points per team-week against Sleeper's (t = {g['t_by_week']:.2f}).", ""]
    if r["live_scores"]:
        L += ["## Live forecasts scored so far", "", "| Season | Week | Position | Players | Blend error | Sleeper error |", "|---|---|---|---|---|---|"]
        L += [f"| {x['season']} | {x['week']} | {x['position']} | {x['n']} | {x['rmse']:.3f} | {x['rmse_sleeper']:.3f} |" for x in r["live_scores"]] + [""]
    a, b = chk["nflverse_vs_sleeper_points"], chk["league_recorded_points_vs_database"]
    L += ["## Data checks", "", f"- Player points scored from two separate box-score sources agree in {a[0] - a[1]:,} of {a[0]:,} player-weeks since 2012.",
          f"- Points recorded by The League on Sleeper match this database in {b[0] - b[1]:,} of {b[0]:,} rostered player-weeks since 2024.", ""]
    return "\n".join(L)


def page(r):
    keep = {k: r[k] for k in ("built_at", "backtest", "own_vs_recent_average", "learning", "league", "live_scores", "variables", "forecasts")}
    keep["checks"], keep["groups"] = points_check(r), GROUP_NAMES
    data = json.dumps(keep, allow_nan=False, default=lambda v: v.item() if isinstance(v, np.generic) else str(v)).replace("</", "<\\/")
    return open(os.path.join(HERE, "page.html")).read().replace("/*DATA*/null", data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=db.FANTASY_DB)
    ap.add_argument("--raw-dir", default=os.path.join(os.path.dirname(HERE), "raw", "fantasy"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    con = db.connect(a.db)
    catalog.load(con, panel.build(con, 2009, con.execute("SELECT MAX(season) FROM fantasy_backtest").fetchone()[0]))
    con.commit()
    r = collect(con, a.raw_dir)
    clean = lambda v: None if isinstance(v, float) and not np.isfinite(v) else v
    for k in ("forecasts", "learning", "live_scores"):
        r[k] = [{x: clean(y) for x, y in d.items()} for d in r[k]]
    json.dump(r, open(os.path.join(a.out, "report.json"), "w"), indent=1, default=lambda v: v.item() if isinstance(v, np.generic) else str(v))
    open(os.path.join(a.out, "report.md"), "w").write(markdown(r))
    open(os.path.join(a.out, "page.html"), "w").write(page(r))
    print("report written to", a.out)
