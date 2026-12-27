"""Weekly update: refresh the database, re-rate teams, simulate the season, write reports.

Usage: python3 run_weekly.py --db DB --season 2026 --out-dir reports/ [--sims 20000] [--skip-fetch]
Outputs (out-dir): odds.json, odds.csv, remaining_games.csv, audit.md (data checks and flags).
"""
import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.request

import numpy as np

import data
import features
import model
import weather

HERE = os.path.dirname(os.path.abspath(__file__))
STANDINGS_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/standings.csv"


def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_params():
    p = dict(model.DEFAULT_PARAMS)
    path = os.path.join(HERE, "params.json")
    if os.path.exists(path):
        p.update(json.load(open(path))["params"])
    return p


def computed_records(teams, played):
    rec = {t: [0, 0, 0] for t in teams}
    for g in played:
        h, a, r = g["home_team"], g["away_team"], g["result"]
        if r > 0:
            rec[h][0] += 1; rec[a][1] += 1
        elif r < 0:
            rec[a][0] += 1; rec[h][1] += 1
        else:
            rec[h][2] += 1; rec[a][2] += 1
    return rec


def cross_check_standings(season, rec, raw_dir):
    """Compare our records with nflverse/nfldata standings.csv; return list of mismatches."""
    dest = os.path.join(raw_dir, "standings.csv")
    try:
        urllib.request.urlretrieve(STANDINGS_URL, dest)
    except Exception as e:
        return None, f"standings.csv not fetched: {e}"
    issues = []
    seen = set()
    for r in csv.DictReader(open(dest)):
        if r["season"] != str(season):
            continue
        t = r["team"]
        seen.add(t)
        theirs = [int(float(r["wins"])), int(float(r["losses"])), int(float(r["ties"]))]
        if t not in rec:
            issues.append(f"{t}: in standings.csv but not in schedule")
        elif rec[t] != theirs:
            issues.append(f"{t}: computed {rec[t]} vs standings.csv {theirs}")
    for t in rec:
        if t not in seen:
            issues.append(f"{t}: missing from standings.csv")
    return issues, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "nfl_analytics.sqlite"))
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--out-dir", default=os.path.join(HERE, "reports"))
    ap.add_argument("--raw-dir", default=os.path.join(HERE, "raw"))
    ap.add_argument("--sims", type=int, default=20000)
    ap.add_argument("--skip-fetch", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    if not a.skip_fetch:
        subprocess.run([sys.executable, os.path.join(HERE, "build_db.py"), "--db", a.db,
                        "--season", str(a.season), "--raw-dir", a.raw_dir, "--history"], check=True)

    con = data.connect(a.db)
    no_forecast = {}
    if not a.skip_fetch:
        try:
            no_forecast = dict(weather.forecast_games(con, a.season)[1])
        except Exception as e:  # odds do not depend on the forecast; record the failure and carry on
            con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (now_utc(), "weather_forecast", "FETCH_FAILED", str(e)[:500]))
    p = load_params()
    every = data.season_games(con, a.season, include_post=True)
    games = [g for g in every if g["game_type"] == "REG"]
    post = [g for g in every if g["game_type"] != "REG"]   # listed once the league sets the pairing
    tdf = data.season_teams(con, a.season, games)
    teams = [t for t, _, _ in tdf]
    played, future = data.split_at(games, lambda g: True)
    post_played, post_future = data.split_at(post, lambda g: True)
    upcoming = future + post_future
    cur_week = min(g["week"] for g in upcoming) if upcoming else None
    for g in upcoming:
        g["use_line"] = g["spread_line"] is not None  # a posted line, for any week, already prices injuries and weather
    # Ratings learn from every game played, playoffs included.
    lined = played + post_played + [g for g in upcoming if g["use_line"] and g["spread_line"] is not None]

    R = model.build_ratings(played + post_played, lined, teams, p)
    season = model.Season(tdf, played + future)
    live = json.load(open(os.path.join(HERE, "availability.json")))
    c = cur_week or max(g["week"] for g in played + post_played)
    last_week = max(g["week"] for g in games)
    H = features.History(con, a.season, a.season)
    # Week c itself is included for its unplayed games that have no posted line.
    R["adj"], avail, snap = features.live_adjustments(
        con, H, a.season, c, teams, range(0, last_week + 5 - c), p["half_life_weeks"], live)
    sim = lambda r: model.simulate(season, [data.outcome(g) for g in played], future, r, p, n_sims=a.sims, seed=a.season, post=post)
    res = sim(R)
    base = sim({k: v for k, v in R.items() if k != "adj"})  # same random draws without the availability adjustment

    rec = computed_records(teams, played)
    run_at = now_utc()
    code_version = subprocess.run(["git", "-C", HERE, "rev-parse", "--short", "HEAD"],
                                  capture_output=True, text=True).stdout.strip() or "uncommitted"
    cur = con.execute("INSERT INTO model_run(run_at,season,through_game_count,n_sims,params_json,code_version) "
                      "VALUES(?,?,?,?,?,?)", (run_at, a.season, len(played), a.sims, json.dumps(p), code_version))
    run_id = cur.lastrowid
    conf = {t: c for t, c, _ in tdf}
    div = {t: d for t, _, d in tdf}
    odds = []
    for i, t in enumerate(teams):
        row = {"team": t, "conference": conf[t], "division": div[t],
               "wins": rec[t][0], "losses": rec[t][1], "ties": rec[t][2],
               "mean_final_wins": round(float(res["wins"][i]), 2),
               "rating_blended": round(R["blended"][t], 2), "rating_market": round(R["market"][t], 2),
               "rating_results": round(R["results"][t], 2)}
        for k, col in (("playoffs", "p_playoffs"), ("division", "p_division"), ("top_seed", "p_top_seed"),
                       ("div_round", "p_div_round"), ("conf_game", "p_conf_champ_game"),
                       ("super_bowl", "p_super_bowl"), ("champion", "p_champion")):
            row[col] = round(float(res[k][i]), 4)
        row["p_playoffs_no_adj"] = round(float(base["playoffs"][i]), 4)
        row["p_champion_no_adj"] = round(float(base["champion"][i]), 4)
        odds.append(row)
        con.execute("INSERT INTO team_rating VALUES(?,?,?,?,?)",
                    (run_id, t, R["market"][t], R["results"][t], R["blended"][t]))
        con.execute("INSERT INTO team_odds VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (run_id, t, conf[t], div[t], rec[t][0], rec[t][1], rec[t][2], row["mean_final_wins"],
                     row["p_playoffs"], row["p_division"], row["p_top_seed"], row["p_div_round"],
                     row["p_conf_champ_game"], row["p_super_bowl"], row["p_champion"]))
    for r in avail:
        con.executemany("INSERT INTO team_adjustment VALUES(?,?,?,?,?,?)",
                        [(run_id, r["team"], wk, v, 0.0, json.dumps({k: r[k] for k in ("expected_starter", "usual_starter", "usual_starter_status")}))
                         for wk, v in r["points_by_week"].items()])
    odds.sort(key=lambda r: (-r["p_champion"], -r["p_playoffs"]))

    fc = {r["game_id"]: dict(r) for r in con.execute(
        "SELECT * FROM weather_forecast WHERE fetched_at=(SELECT MAX(fetched_at) FROM weather_forecast)")}
    venue = {r["game_id"]: (r["stadium"], r["roof"], r["surface"]) for r in con.execute(
        "SELECT game_id, stadium, roof, surface FROM games WHERE season=?", (a.season,))}
    rem = []
    for g in upcoming:
        mu, from_line = model.game_mu(g, R, p)
        ph = model.home_win_prob(mu, p, from_line)
        if g["game_type"] != "REG":
            ph /= 1 - p["p_tie"]   # playoff games cannot end tied
        rem.append({"game_id": g["game_id"], "game_type": g["game_type"], "week": g["week"], "gameday": g["gameday"],
                    "away_team": g["away_team"], "home_team": g["home_team"], "location": g["location"],
                    "spread_line": g["spread_line"], "prob_source": "posted line" if from_line else "model ratings",
                    "predicted_home_margin": round(mu, 1), "home_win_prob": round(ph, 3),
                    "away_win_prob": round(1 - ph - (p["p_tie"] if g["game_type"] == "REG" else 0), 3),
                    "stadium": venue[g["game_id"]][0], "roof": venue[g["game_id"]][1], "surface": venue[g["game_id"]][2],
                    **{k: fc.get(g["game_id"], {}).get(k) for k in ("kickoff_temp_f", "wind_mph", "precip_prob", "conditions", "station", "valid_utc")},
                    "no_forecast_reason": no_forecast.get(g["game_id"])})
        con.execute("INSERT INTO game_probability VALUES(?,?,?,?,?)",
                    (run_id, g["game_id"], ph, mu, g["spread_line"]))
    con.commit()

    # ---- audit checks
    issues, err = cross_check_standings(a.season, rec, a.raw_dir)
    failed = [dict(r) for r in con.execute(
        "SELECT * FROM update_log WHERE status!='OK' AND run_at >= (SELECT MAX(fetched_at) FROM source_snapshot "
        "WHERE source_name='nflverse_teams')")]
    sources = [dict(r) for r in con.execute(
        "SELECT source_name,url,fetched_at,sha256,row_count FROM source_snapshot WHERE snapshot_id IN "
        "(SELECT MAX(snapshot_id) FROM source_snapshot GROUP BY source_name)")]
    season_now = model.Season(tdf, played)
    Wn, T, G = season_now.matrices([data.outcome(g) for g in played])
    st_now = model.Standings(season_now, Wn, T, G, np.random.default_rng(0))
    seeds_now = {c: [season_now.teams[i] for i in st_now.seeds(c)] for c in ("AFC", "NFC")}
    conf_sums = {c: round(sum(r["p_playoffs"] for r in odds if r["conference"] == c), 3) for c in ("AFC", "NFC")}

    out = {"run_id": run_id, "run_at_utc": run_at, "season": a.season, "games_played": len(played),
           "games_remaining": len(future),
           "playoff_games_played": [{k: g[k] for k in ("game_id", "game_type", "week", "gameday", "away_team", "away_score",
                                                       "home_team", "home_score")} for g in post_played],
           "current_week": cur_week, "n_sims": a.sims, "params": p,
           "home_field_points": round(R["hfa"], 2), "code_version": code_version,
           "checks": {"standings_mismatches": issues, "standings_check_error": err,
                      "playoff_prob_sum_by_conference(expect 7)": conf_sums,
                      "champion_prob_sum(expect 1)": round(sum(r["p_champion"] for r in odds), 3),
                      "fetch_failures": failed},
           "seeds_if_season_ended_now": seeds_now,
           "availability": {"sleeper_snapshot_utc": snap, "week": c, "qb_coefficient": live["qb_coefficient"], "teams": avail},
           "input_tests": live["tests"],
           "sources": sources, "teams": odds, "remaining_games": rem}
    json.dump(out, open(os.path.join(a.out_dir, "odds.json"), "w"), indent=1, default=str)
    with open(os.path.join(a.out_dir, "odds.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(odds[0].keys()))
        w.writeheader(); w.writerows(odds)
    with open(os.path.join(a.out_dir, "remaining_games.csv"), "w", newline="") as f:
        if rem:
            w = csv.DictWriter(f, fieldnames=list(rem[0].keys()))
            w.writeheader(); w.writerows(rem)
    print(json.dumps(out["checks"], indent=1, default=str))
    print("run", run_id, "played", len(played), "remaining", len(future), "playoff games played", len(post_played), "hfa", round(R["hfa"], 2))
    for r in odds[:12]:
        print(r["team"], f'{r["wins"]}-{r["losses"]}-{r["ties"]}', r["p_playoffs"], r["p_super_bowl"], r["p_champion"])


if __name__ == "__main__":
    main()
