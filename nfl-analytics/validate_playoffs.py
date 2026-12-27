"""Check on finished seasons that the simulation keeps playoff results already played.

For every season and every playoff week, results from that week on are hidden and the season is simulated.
Then: teams already eliminated must have no title chance, teams that have won must reach the next round in
every simulation, and chances must add up.
Usage: python3 validate_playoffs.py --db DB [--seasons 2020-2025] [--sims 400]
"""
import argparse

import data
import model
import run_weekly

REACHED = {"WC": "div_round", "DIV": "conf_game", "CON": "super_bowl", "SB": "champion"}
TOTALS = {"playoffs": 14, "div_round": 8, "conf_game": 4, "super_bowl": 2, "champion": 1}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--seasons", default="2020-2025")
    ap.add_argument("--sims", type=int, default=400)
    a = ap.parse_args()
    lo, hi = map(int, a.seasons.split("-"))
    con, p = data.connect(a.db), run_weekly.load_params()
    problems = 0
    for season in range(lo, hi + 1):
        every = data.season_games(con, season, include_post=True)
        reg = [g for g in every if g["game_type"] == "REG"]
        post = [g for g in every if g["game_type"] != "REG"]
        tdf = data.season_teams(con, season, reg)
        s = model.Season(tdf, reg)
        weeks = sorted({g["week"] for g in post})
        for k in range(len(weeks) + 1):
            done = [g for g in post if g["week"] in weeks[:k]]
            # "listed": the next round's pairings are published, without a line; "not listed": they are not yet
            for listed in (True, False):
                nxt = [dict(g, result=None, spread_line=None, use_line=False)
                       for g in post if listed and k < len(weeks) and g["week"] == weeks[k]]
                R = model.build_ratings(reg + done, reg + done, s.teams, p)
                res = model.simulate(s, [data.outcome(g) for g in reg], [], R, p, a.sims, season, post=done + nxt)
                bad = [f"{key} adds to {res[key].sum():.3f}" for key, v in TOTALS.items() if abs(res[key].sum() - v) > 1e-9]
                for g in done:
                    w, l = (g["home_team"], g["away_team"]) if g["result"] > 0 else (g["away_team"], g["home_team"])
                    if res[REACHED[g["game_type"]]][s.idx[w]] != 1:
                        bad.append(f"{w} won {g['game_id']} but does not always advance")
                    if res[REACHED[g["game_type"]]][s.idx[l]] != 0 or res["champion"][s.idx[l]] != 0:
                        bad.append(f"{l} lost {g['game_id']} but still advances")
                problems += len(bad)
                print(season, f"{len(done)} playoff games played, next round {'listed' if nxt else 'not listed'}:", bad or "OK")
    print("problems:", problems)
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
