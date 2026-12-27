"""Would better player forecasts have won more in The League? Sleeper seasons (2024 on), from saved box scores.

For every team and week: pick the best legal lineup from that week's recorded roster under each forecast and
add up what those players actually scored; then ask how often the higher-forecast team won its real game.
The Yahoo seasons (2012-2023) cannot be tested this way: the archive holds no player-level rosters or scores.
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import db  # noqa: E402
from load import SLEEPER_TEAM  # noqa: E402

FLEX = {"RB", "WR", "TE"}


def best_lineup(players, slots):
    """players: [(forecast, position, id)]. One flex, so filling fixed slots first is optimal."""
    left, out = sorted(players, reverse=True), []
    for s in sorted(slots, key=lambda x: x == "FLEX"):
        for q in left:
            if q[1] == s or (s == "FLEX" and q[1] in FLEX):
                out.append(q)
                left.remove(q)
                break
    return out


def run(con, raw, kinds=("recent_average", "sleeper", "own", "hybrid", "blend")):
    b = pd.read_sql("SELECT * FROM fantasy_backtest WHERE season>=2024", con).set_index(["season", "week", "player_id"])
    ids = {s: (g, "RB" if p == "FB" else p) for s, g, p in con.execute("SELECT sleeper_id, gsis_id, position FROM fantasy_player_id")}
    act = {(s, w, p): v for s, w, p, v in con.execute("SELECT season, week, player_id, points FROM fantasy_outcome WHERE season>=2024")}
    fc = {k: b[k].dropna().to_dict() for k in kinds}
    rows = []
    for season, lid in con.execute("SELECT DISTINCT season, league_id FROM fantasy_scoring ORDER BY season").fetchall():
        lg = json.load(open(os.path.join(raw, f"league_{lid}.json")))
        slots = [x for x in lg["roster_positions"] if x != "BN"]
        if set(slots) - {"QB", "RB", "WR", "TE", "K", "DEF", "FLEX"}:
            raise ValueError(f"unhandled lineup slot in {season}: {slots}")
        for w in range(1, int(lg["settings"]["playoff_week_start"])):
            path = os.path.join(raw, f"matchups_{season}_{w}.json")
            ms = json.load(open(path)) if os.path.exists(path) else []
            for m in ms or []:
                if not m.get("points") or m.get("matchup_id") is None:
                    continue
                r = {"season": season, "week": w, "game": m["matchup_id"], "team": m["roster_id"], "actual": m["points"]}
                pl = [(SLEEPER_TEAM.get(s, s), "DEF") if not s.isdigit() else ids.get(s, (None, None)) for s in m["players"]]
                for k in kinds:
                    line = best_lineup([(fc[k].get((season, w, g), 0.0), p, g) for g, p in pl if g], slots)
                    r["f_" + k] = sum(x[0] for x in line)
                    r["a_" + k] = sum(act.get((season, w, x[2]), 0.0) for x in line)
                rows.append(r)
    t = pd.DataFrame(rows)
    g = t.merge(t, on=["season", "week", "game"], suffixes=("", "_o"))
    g = g[g.team < g.team_o]
    won = np.where(g.actual > g.actual_o, 1.0, np.where(g.actual < g.actual_o, 0.0, 0.5))
    out = []
    for k in kinds:
        gap = (g["f_" + k] - g[f"f_{k}_o"]).to_numpy()
        dec = won != 0.5
        # chance of winning from the gap; spread fitted on the other seasons
        br = np.full(len(g), np.nan)
        for s in g.season.unique():
            te = (g.season == s).to_numpy()
            err = (g.actual - g.actual_o).to_numpy()[~te] - gap[~te]
            z = gap[te] / err.std()
            pwin = 0.5 * (1 + np.vectorize(__import__("math").erf)(z / np.sqrt(2)))
            br[te] = (pwin - won[te]) ** 2
        out.append({"forecast": k, "team_weeks": len(t), "lineup_points": t["a_" + k].mean(), "games": len(g),
                    "winner_picked": ((gap > 0) == (won == 1))[dec].mean(), "brier": br.mean()})
    d = t.a_blend - t.a_sleeper
    wk = d.groupby([t.season, t.week]).mean()
    return pd.DataFrame(out), {"lineup_gain_blend_vs_sleeper": float(d.mean()), "t_by_week": float(wk.mean() / (wk.std() / len(wk) ** .5)),
                               "by_season": d.groupby(t.season).mean().round(2).to_dict()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=db.FANTASY_DB)
    ap.add_argument("--raw-dir", default=os.path.join(os.path.dirname(HERE), "raw", "fantasy"))
    a = ap.parse_args()
    tab, gain = run(db.connect(a.db), a.raw_dir)
    print(tab.round(4).to_string(index=False))
    print(json.dumps(gain))
