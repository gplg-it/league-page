"""Backtest the rating blend and the season simulation on completed seasons.

Snapshot rule (mirrors the live run of 2026-12-04): games of weeks 1-12 plus the first game date
of week 13 count as played; posted spreads are used for played games and the rest of week 13 only.
Note: nflverse spread_line is the closing line, so week-13 lines in the backtest are slightly later
than the lines available at the live snapshot.

Usage: python3 backtest.py --db DB --seasons 2021-2025 --out backtest_results.json
"""
import argparse
import itertools
import json
import math

import numpy as np

import data
import model


def snapshot(games, week=13):
    first = min(g["gameday"] for g in games if g["week"] == week)
    cut = lambda g: g["week"] < week or (g["week"] == week and g["gameday"] <= first)
    played, future = data.split_at(games, cut)
    for g in future:
        g["use_line"] = g["week"] == week
    lined = played + [g for g in future if g["use_line"] and g["spread_line"] is not None]
    return played, future, lined


def game_metrics(season_sets, p):
    ll, br, n = 0.0, 0.0, 0
    for teams, played, future, lined in season_sets:
        R = model.build_ratings(played, lined, teams, p)
        for g in future:
            if g["use_line"] or g["result"] is None or g["result"] == 0:
                continue  # score only weeks the model itself predicts; skip ties
            mu, from_line = model.game_mu(g, R, p)
            ph = model.home_win_prob(mu, p, from_line) / (1 - p["p_tie"])
            ph = min(max(ph, 1e-6), 1 - 1e-6)
            y = 1 if g["result"] > 0 else 0
            ll -= y * math.log(ph) + (1 - y) * math.log(1 - ph)
            br += (ph - y) ** 2
            n += 1
    return {"games": n, "log_loss": ll / n, "brier": br / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--seasons", default="2021-2025")
    ap.add_argument("--sims", type=int, default=2000)
    ap.add_argument("--sim-seasons", default=None, help="seasons for the playoff simulation check (default: same)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lo, hi = map(int, a.seasons.split("-"))
    con = data.connect(a.db)

    sets, seasons = [], {}
    for season in range(lo, hi + 1):
        games = data.season_games(con, season)
        tdf = data.season_teams(con, season, games)
        played, future, lined = snapshot(games)
        sets.append(([t for t, _, _ in tdf], played, future, lined))
        seasons[season] = (tdf, games, played, future, lined)

    grid = []
    for wm, hl, rg, tau in itertools.product([0, 0.25, 0.5, 0.75, 1.0], [None, 4, 8], [1, 2, 5], [0, 1.5, 3, 4.5, 6]):
        p = dict(model.DEFAULT_PARAMS, market_weight=wm, half_life_weeks=hl, ridge=rg, tau=tau)
        m = game_metrics(sets, p)
        grid.append({"market_weight": wm, "half_life_weeks": hl, "ridge": rg, "tau": tau, **m})
    grid.sort(key=lambda r: r["log_loss"])
    best = grid[0]
    coin = {"games": best["games"], "log_loss": math.log(2), "brier": 0.25}
    print("best", best)
    print("coin", coin)

    # Season simulation check: playoff qualification Brier score, best params vs coin-flip games.
    bp = dict(model.DEFAULT_PARAMS, **{k: best[k] for k in ("market_weight", "half_life_weeks", "ridge", "tau")})
    flat = dict(bp, market_weight=0.0, use_current_lines=False, sigma=1e9, tau=0.0)  # every game 50/50
    sim_rows = []
    slo, shi = map(int, (a.sim_seasons or a.seasons).split("-"))
    for season in range(slo, shi + 1):
        if season not in seasons:
            games = data.season_games(con, season)
            tdf = data.season_teams(con, season, games)
            played, future, lined = snapshot(games)
            seasons[season] = (tdf, games, played, future, lined)
        tdf, games, played, future, lined = seasons[season]
        s = model.Season(tdf, played + future)
        actual = set()
        R = model.build_ratings(played, lined, s.teams, bp)
        Wn, T, G = s.matrices([data.outcome(g) for g in played + future])
        st = model.Standings(s, Wn, T, G, np.random.default_rng(0))
        n_seeds = 7 if season >= 2020 else 6
        for conf in ("AFC", "NFC"):
            actual |= {s.teams[i] for i in st.seeds(conf, n_seeds)}
        row = {"season": season}
        for label, pp in (("model", bp), ("coin_flip", flat)):
            res = model.simulate(s, [data.outcome(g) for g in played], future,
                                 R if label == "model" else model.build_ratings(played, lined, s.teams, flat),
                                 pp, n_sims=a.sims, seed=season, n_seeds=n_seeds)
            y = np.array([1.0 if t in actual else 0.0 for t in s.teams])
            row[f"{label}_playoff_brier"] = float(((res["playoffs"] - y) ** 2).mean())
            if label == "model":
                row["model_playoff_probs"] = {t: round(float(v), 4) for t, v in zip(s.teams, res["playoffs"])}
                row["actual_playoff_teams"] = sorted(actual)
        print(season, row["model_playoff_brier"], row["coin_flip_playoff_brier"])
        sim_rows.append(row)
    summary = {k: float(np.mean([r[k] for r in sim_rows])) for k in ("model_playoff_brier", "coin_flip_playoff_brier")}
    wins = sum(r["model_playoff_brier"] < r["coin_flip_playoff_brier"] for r in sim_rows)
    summary.update(seasons=len(sim_rows), seasons_model_better=wins)
    print("summary", summary)

    json.dump({"snapshot_rule": "weeks 1-12 + first game date of week 13 played; lines for played games "
                                "and the rest of week 13 only",
               "grid_sorted_by_log_loss": grid, "simulation_summary": summary, "best": best, "coin_flip_games": coin,
               "season_simulation": sim_rows}, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
