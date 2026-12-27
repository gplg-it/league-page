"""Check the stored history: each table's coverage, and values against a second record of the same fact.

Results go to the data_audit table and reports/history_audit.json. A mismatch is reported, never corrected.
Usage: python3 audit_history.py --db DB --standings raw/standings.csv --season 2026 --out reports/history_audit.json
"""
import argparse
import json

import pandas as pd

import build_db
import data
import features as F


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--standings", required=True)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    con = data.connect(a.db)
    q = lambda s, *p: pd.read_sql(s, con, params=p)
    checks = []

    def add(name, what, df, bad, detail=None):
        """df: one row per comparison with a season column; bad: boolean mask of mismatches."""
        g = pd.DataFrame({"season": df.season.to_numpy(), "bad": bad.to_numpy()}).groupby("season")["bad"].agg(["size", "sum"])
        checks.append({"check": name, "what": what, "compared": int(g["size"].sum()), "mismatches": int(g["sum"].sum()),
                       "by_season": {int(s): [int(r["size"]), int(r["sum"])] for s, r in g.iterrows()},
                       "examples": [] if detail is None else df[bad.to_numpy()][detail].astype(object).where(lambda x: x.notna(), None).tail(60).to_dict("records")})

    games = q("SELECT g.*, w.weather_text, w.text_temp_f, w.text_wind_mph, w.pbp_home_score, w.pbp_away_score FROM games g "
              "LEFT JOIN game_weather w USING(game_id) WHERE result IS NOT NULL")
    x = games[games.pbp_home_score.notna()]
    add("final_score", "Schedule-file score vs last score in play-by-play", x,
        (x.home_score != x.pbp_home_score) | (x.away_score != x.pbp_away_score),
        ["game_id", "home_score", "pbp_home_score", "away_score", "pbp_away_score"])

    reg = games[games.game_type == "REG"]
    side = lambda t, k: pd.DataFrame({"season": reg.season, "team": reg[f"{t}_team"], "w": reg.result * k > 0,
                                      "l": reg.result * k < 0, "t": reg.result == 0})
    rec = pd.concat([side("home", 1), side("away", -1)]).groupby(["season", "team"], as_index=False).sum()
    st = pd.read_csv(a.standings)[["season", "team", "wins", "losses", "ties"]]
    m = rec.merge(st, on=["season", "team"])  # standings.csv starts in 2002
    add("team_records", "Win-loss-tie record computed from games vs nflverse/nfldata standings.csv", m,
        (m.w != m.wins) | (m.l != m.losses) | (m.t != m.ties), ["season", "team", "w", "l", "t", "wins", "losses", "ties"])

    x = games[games.temp.notna() & games.text_temp_f.notna()]
    add("temperature", "Schedule-file temperature vs gamebook text (more than 2 F apart)", x, (x.temp - x.text_temp_f).abs() > 2,
        ["game_id", "temp", "text_temp_f"])
    x = games[games.wind.notna() & games.text_wind_mph.notna()]
    add("wind", "Schedule-file wind vs gamebook text (more than 2 mph apart)", x, (x.wind - x.text_wind_mph).abs() > 2,
        ["game_id", "wind", "text_wind_mph", "weather_text"])

    fq = q("SELECT game_id, team, qb_id first_qb, qb_name first_qb_name FROM qb_first_dropback")
    s = pd.concat([games[["game_id", "season", "week", f"{t}_team", f"{t}_qb_id", f"{t}_qb_name"]].set_axis(
        ["game_id", "season", "week", "team0", "qb", "schedule_qb"], axis=1) for t in ("home", "away")])
    s["team"] = s.team0.replace(F.STATS_ALIAS)
    s = s.merge(fq, on=["game_id", "team"])
    add("starting_qb", "Schedule-file starting quarterback vs first quarterback to drop back", s, s.qb != s.first_qb,
        ["game_id", "team", "schedule_qb", "first_qb_name"])

    x = games[games.home_moneyline.notna() & games.away_moneyline.notna() & (games.spread_line.abs() >= 3)]
    add("line_direction", "Spread favorite (3+ points) vs moneyline favorite", x,
        (x.spread_line > 0) != (x.home_moneyline < x.away_moneyline), ["game_id", "spread_line", "home_moneyline", "away_moneyline"])

    t = q("SELECT season, week, team, SUM(passing_yards) p, SUM(rushing_yards) r FROM player_stats_week GROUP BY 1,2,3").merge(
        q("SELECT season, week, team, passing_yards tp, rushing_yards tr FROM team_stats_week"), on=["season", "week", "team"])
    add("player_vs_team_stats", "Players' passing and rushing yards summed vs the team total", t,
        ((t.p - t.tp).abs() > 0.5) | ((t.r - t.tr).abs() > 0.5), ["season", "week", "team", "p", "tp", "r", "tr"])

    sn = q("SELECT season, week, team, pfr_player_id pfr_id, MAX(offense_snaps, defense_snaps) n FROM snap_counts")
    ids = q("SELECT pfr_id, gsis_id FROM players WHERE pfr_id IS NOT NULL").drop_duplicates("pfr_id")
    sn = sn.merge(ids, on="pfr_id")
    out = q("SELECT DISTINCT season, week, team, gsis_id, full_name FROM injuries WHERE report_status='Out' AND season>=2013")
    out = out.merge(sn[["season", "week", "team", "gsis_id", "n"]], on=["season", "week", "team", "gsis_id"], how="left")
    add("out_but_played", "Players listed Out who have offensive or defensive snaps in that game", out, out.n > 0,
        ["season", "week", "team", "full_name", "n"])

    # Coverage: how many of the team-games played have rows.
    tg = pd.concat([games[["game_id", "season", "week", f"{t}_team"]].set_axis(["game_id", "season", "week", "team"], axis=1)
                    for t in ("home", "away")])
    tg["steam"] = tg.team.replace(F.STATS_ALIAS)
    coverage = {}

    def cover(name, df, key, first, team="team"):
        have = set(map(tuple, df[key].itertuples(index=False)))
        d = tg[tg.season >= first]
        cols = ["season", "week", team] if len(key) == 3 else ["game_id"]
        hit = pd.Series([tuple(r) in have for r in d[cols].itertuples(index=False)], index=d.index)
        by = hit.groupby(d.season).agg(["size", "sum"])
        coverage[name] = {"first_season": first, "team_games": int(len(d)), "with_rows": int(hit.sum()),
                          "incomplete_seasons": {int(s): [int(r["sum"]), int(r["size"])] for s, r in by.iterrows() if r["sum"] < r["size"]}}

    k = ["season", "week", "team"]
    ros = q("SELECT DISTINCT season, week, team FROM rosters_weekly")
    ros["team"] = ros.team.replace(F.ROSTER_ALIAS)
    cover("rosters_weekly", ros, k, 2002)
    cover("injuries", q("SELECT DISTINCT season, week, team FROM injuries"), k, 2009)
    cover("snap_counts", q("SELECT DISTINCT season, week, team FROM snap_counts"), k, 2013)
    cover("player_stats_week", q("SELECT DISTINCT season, week, team FROM player_stats_week"), k, 1999, "steam")
    cover("team_stats_week", q("SELECT DISTINCT season, week, team FROM team_stats_week"), k, 1999, "steam")
    cover("game_weather", q("SELECT game_id FROM game_weather WHERE pbp_home_score IS NOT NULL"), ["game_id"], 1999)
    cover("spread_line", games[games.spread_line.notna()], ["game_id"], 1999)
    cover("moneyline", games[games.home_moneyline.notna()], ["game_id"], 1999)
    od = games[~games.roof.isin(["dome", "closed"])]
    no_t = od[od.temp.isna() & od.text_temp_f.isna()]
    coverage["outdoor_weather"] = {"outdoor_games": int(len(od)), "blank_in_schedule_file": int(od.temp.isna().sum()),
                                   "blank_after_gamebook_text": int(len(no_t)), "games": no_t.game_id.tolist()}
    dc = q("SELECT season, COUNT(*) n FROM depth_charts GROUP BY 1")
    coverage["depth_charts"] = {int(r.season): int(r.n) for r in dc.itertuples()}

    run_at = build_db.now_utc()
    con.execute("DELETE FROM data_audit WHERE check_name NOT LIKE 'station %'")
    for c in checks:
        con.executemany("INSERT INTO data_audit VALUES(?,?,?,?,?,?)",
                        [(run_at, c["check"], y, n, b, c["what"]) for y, (n, b) in c["by_season"].items()])
        print(f"{c['check']:22s} {c['compared']:7d} compared {c['mismatches']:6d} mismatches")
    con.commit()
    stations = [dict(r) for r in con.execute("SELECT * FROM data_audit WHERE check_name LIKE 'station %'")]
    tables = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for (t,) in
              con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    json.dump({"run_at": run_at, "checks": checks, "coverage": coverage, "stations": stations, "table_rows": tables},
              open(a.out, "w"), indent=1, default=str)
    for n, c in coverage.items():
        print(n, {k: v for k, v in c.items() if k != "games"})


if __name__ == "__main__":
    main()
