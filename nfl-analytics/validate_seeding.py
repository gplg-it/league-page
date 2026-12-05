"""Check the tiebreaker/seeding code against actual NFL seeds for completed seasons.

Runs the real final results through model.Standings.seeds() and compares with the seed column
of nflverse/nfldata standings.csv. Usage: python3 validate_seeding.py --db DB --standings standings.csv
"""
import argparse
import csv
import json

import numpy as np

import data
import model


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--standings", required=True)
    ap.add_argument("--seasons", default="2020-2025")
    ap.add_argument("--out")
    a = ap.parse_args()
    lo, hi = map(int, a.seasons.split("-"))
    truth = {}
    for r in csv.DictReader(open(a.standings)):
        if r["seed"]:
            truth.setdefault(int(r["season"]), {})[r["team"]] = int(float(r["seed"]))
    con = data.connect(a.db)
    report = []
    for season in range(lo, hi + 1):
        games = data.season_games(con, season)
        s = model.Season(data.season_teams(con, season, games), games)
        Wn, T, G = s.matrices([data.outcome(g) for g in games])
        mismatches = []
        coin_flips = 0
        for trial in range(5):  # rerun with different coin tosses: a stable answer means no coin toss decided it
            st = model.Standings(s, Wn, T, G, np.random.default_rng(trial))
            got = {}
            for conf in ("AFC", "NFC"):
                for k, i in enumerate(st.seeds(conf)):
                    got[s.teams[i]] = k + 1
            if trial == 0:
                first = got
            elif got != first:
                coin_flips += 1
        for t in set(first) | set(truth.get(season, {})):
            if first.get(t) != truth.get(season, {}).get(t):
                mismatches.append({"team": t, "model_seed": first.get(t), "actual_seed": truth[season].get(t)})
        report.append({"season": season, "seeds_checked": len(truth.get(season, {})),
                       "mismatches": mismatches, "runs_differing_by_coin_toss": coin_flips})
        print(season, "seeds", len(truth.get(season, {})), "mismatches", mismatches, "coin-toss variation", coin_flips)
    if a.out:
        json.dump(report, open(a.out, "w"), indent=2)


if __name__ == "__main__":
    main()
