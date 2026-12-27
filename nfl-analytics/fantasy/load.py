"""Load the fantasy-side data into fantasy.sqlite.

Usage: python3 fantasy/load.py --season 2026
Run after build_db.py --history. Every download is recorded in source_snapshot; finished seasons are kept in
the raw folder and not downloaded again. A failed download is logged, never filled in.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import glob
import gzip
import json
import os
import sys

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from build_db import fetch, now_utc, snapshot  # noqa: E402
import db  # noqa: E402
from scoring import LEAGUE_ID, dot, score_defense, score_expected, score_nflverse  # noqa: E402

SLEEPER = "https://api.sleeper.app"
POS = ["QB", "RB", "WR", "TE", "K", "DEF"]
QUERY = "season_type=regular&" + "&".join(f"position[]={p}" for p in POS)
XFP = "https://github.com/ffverse/ffopportunity/releases/download/latest-data/ep_weekly_{}.csv"
NGS = "https://github.com/nflverse/nflverse-data/releases/download/nextgen_stats/ngs_{}.csv.gz"
IDS = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
PFR = "https://github.com/nflverse/nflverse-data/releases/download/pfr_advstats/advstats_week_{}_{}.csv"
PFR_KEEP = {"rec": ["receiving_drop_pct", "receiving_broken_tackles", "receiving_rat"],
            "rush": ["rushing_yards_after_contact_avg", "rushing_yards_before_contact_avg", "rushing_broken_tackles"],
            "pass": ["passing_bad_throw_pct", "times_pressured_pct", "times_blitzed"]}
FIRST = {"pfr": 2018, "stats": 2012, "projections": 2018, "xfp": 2006}
SLEEPER_TEAM = {"LAR": "LA", "OAK": "LV", "SD": "LAC", "STL": "LA", "JAC": "JAX", "WSH": "WAS"}
NGS_KEEP = {"receiving": ["avg_cushion", "avg_separation", "avg_intended_air_yards", "percent_share_of_intended_air_yards",
                          "avg_yac_above_expectation"],
            "rushing": ["efficiency", "percent_attempts_gte_eight_defenders", "avg_time_to_los",
                        "rush_yards_over_expected_per_att"],
            "passing": ["avg_time_to_throw", "aggressiveness", "completion_percentage_above_expectation",
                        "avg_air_yards_to_sticks"]}


def weeks_in(season):
    return 18 if season >= 2021 else 17


def get_all(con, jobs, raw_dir, current):
    """jobs: (name, url, filename, season). Returns {name: path}; records each new download."""
    out, todo = {}, []
    for name, url, fn, season in jobs:
        path = os.path.join(raw_dir, fn)
        if os.path.exists(path) and os.path.getsize(path) and season is not None and season < current:
            out[name] = path
        else:
            todo.append((name, url, path))

    def one(j):
        at = now_utc()
        for attempt in range(3):
            try:
                return j, at, fetch(j[1], j[2]), None
            except Exception as e:
                err = str(e)[:300]
        return j, at, None, err

    with cf.ThreadPoolExecutor(6) as ex:
        for (name, url, path), at, sha, err in ex.map(one, todo):
            if err:
                con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (at, name, "FETCH_FAILED", err))
                print("FETCH_FAILED", name, err)
                continue
            snapshot(con, name, url, sha, None, at)
            out[name] = path
    return out


def kickoffs(con):
    """(season, week, team) -> kickoff in UTC. Schedule times are US Eastern."""
    g = pd.read_sql("SELECT season, week, gameday, gametime, home_team, away_team FROM games WHERE game_type='REG'", con)
    t = pd.to_datetime(g.gameday + " " + g.gametime.fillna("13:00")).dt.tz_localize(
        "America/New_York", ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    k = {}
    for side in ("home_team", "away_team"):
        k.update(zip(zip(g.season, g.week, g[side].replace(SLEEPER_TEAM)), t))
    return k


def load_scoring(con, files, seasons):
    settings = {}
    for y in seasons:
        lg = json.load(open(files[f"sleeper_league_{y}"]))
        if int(lg["season"]) != y:
            raise ValueError(f"league record for {y} says season {lg['season']}")
        settings[y] = lg["scoring_settings"]
        con.executemany("INSERT INTO fantasy_scoring VALUES(?,?,?,?,NULL)",
                        [(y, k, v, lg["league_id"]) for k, v in settings[y].items()])
    return settings


def load_ids(con, files):
    """Sleeper's own gsis id first, then dynastyprocess, then nflverse's player table."""
    d = json.load(open(files["sleeper_players"]))
    valid = lambda x: isinstance(x, str) and x.strip().startswith("00-")
    dp = pd.read_csv(files["dynastyprocess_ids"], dtype=str)
    dp = {str(s): g.strip() for s, g in zip(dp.sleeper_id, dp.gsis_id) if valid(g) and isinstance(s, str)}
    nv = {str(s).split(".")[0]: g for s, g in con.execute("SELECT sleeper_id, gsis_id FROM players WHERE sleeper_id IS NOT NULL")}
    known = {g for (g,) in con.execute("SELECT DISTINCT player_id FROM player_stats_week")}
    rows, disagree = [], 0
    for sid, p in d.items():
        if p.get("position") not in POS + ["FB"]:
            continue
        if p["position"] == "DEF":
            rows.append((sid, SLEEPER_TEAM.get(sid, sid), None, "DEF", "team"))
            continue
        a, b, c = p.get("gsis_id"), dp.get(sid), nv.get(sid)
        a = a.strip() if valid(a) else None
        disagree += bool(a and b and a != b)
        for g, src in ((a, "sleeper"), (b, "dynastyprocess"), (c, "nflverse")):
            if valid(g):
                rows.append((sid, g, p.get("full_name"), p["position"], src))
                break
    con.executemany("INSERT INTO fantasy_player_id VALUES(?,?,?,?,?)", rows)
    audit(con, "sleeper_vs_dynastyprocess_id", None, len(rows), disagree, "Sleeper's id used where they differ")
    return {r[0]: r[1] for r in rows}, known


def audit(con, name, season, compared, bad, detail=""):
    con.execute("INSERT INTO fantasy_audit VALUES(?,?,?,?,?,?)", (now_utc(), name, season, int(compared), int(bad), detail))


def read_json(path):
    raw = open(path, "rb").read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=db.FANTASY_DB)
    ap.add_argument("--state", default=db.STATE)
    ap.add_argument("--raw-dir", default=os.path.join(os.path.dirname(HERE), "raw"))
    ap.add_argument("--season", type=int, required=True)
    a = ap.parse_args()
    raw = os.path.join(a.raw_dir, "fantasy")
    os.makedirs(raw, exist_ok=True)
    con = db.connect(a.db)
    for t in ("scoring", "player_id", "outcome", "expected_week", "tracking_week", "audit"):
        con.execute(f"DELETE FROM fantasy_{t}")      # rebuilt from source each run; ledger tables are not
    con.execute("DELETE FROM fantasy_projection")

    # league chain: current league, then each previous season Sleeper links to it
    league, seasons, files = LEAGUE_ID, [], {}
    while league and league != "0":
        url = f"{SLEEPER}/v1/league/{league}"
        path = os.path.join(raw, f"league_{league}.json")
        at = now_utc()
        snapshot(con, "sleeper_league", url, fetch(url, path), 1, at)
        d = json.load(open(path))
        files[f"sleeper_league_{d['season']}"] = path
        seasons.append(int(d["season"]))
        league = d.get("previous_league_id")

    jobs = [("sleeper_players", f"{SLEEPER}/v1/players/nfl", "players.json", None), ("dynastyprocess_ids", IDS, "ids.csv", None)]
    for kind in ("stats", "projections"):
        for y in range(FIRST[kind], a.season + 1):
            jobs += [(f"sleeper_{kind}_{y}_{w}", f"{SLEEPER}/{kind}/nfl/{y}/{w}?{QUERY}", f"{kind}_{y}_{w}.json", y)
                     for w in range(1, weeks_in(y) + 1)]
    jobs += [(f"ffopportunity_{y}", XFP.format(y), f"ep_weekly_{y}.csv", y) for y in range(FIRST["xfp"], a.season + 1)]
    jobs += [(f"pfr_{k}_{y}", PFR.format(k, y), f"pfr_{k}_{y}.csv", y) for k in PFR_KEEP for y in range(FIRST["pfr"], a.season + 1)]
    jobs += [(f"ngs_{k}", NGS.format(k), f"ngs_{k}.csv.gz", None) for k in NGS_KEEP]
    files.update(get_all(con, jobs, raw, a.season))
    fetched = now_utc()

    settings = load_scoring(con, files, seasons)
    s = settings[a.season]
    for y in seasons:
        diff = {k for k in set(s) | set(settings[y]) if s.get(k, 0) != settings[y].get(k, 0)}
        audit(con, "scoring_changed_vs_current", y, len(s), len(diff), ", ".join(sorted(diff)))
    ids, _ = load_ids(con, files)
    kick = kickoffs(con)

    # ---- outcomes from nflverse box scores
    st = pd.read_sql("SELECT * FROM player_stats_week WHERE season_type='REG' AND position IN ('QB','RB','FB','HB','WR','TE','K')", con)
    st["points"] = score_nflverse(st, s)
    st["position"] = st.position.replace({"FB": "RB", "HB": "RB"})
    st = st.drop_duplicates(["season", "week", "player_id"])
    out = {(r.season, r.week, r.player_id): [r.position, r.team, r.opponent_team, r.game_id, r.points, None]
           for r in st[["season", "week", "player_id", "position", "team", "opponent_team", "game_id", "points"]].itertuples()}
    games = {}
    for r in con.execute("SELECT game_id, season, week, home_team, away_team FROM games WHERE game_type='REG'"):
        h, w = SLEEPER_TEAM.get(r[3], r[3]), SLEEPER_TEAM.get(r[4], r[4])
        games[(r[1], r[2], h)], games[(r[1], r[2], w)] = (r[0], w), (r[0], h)

    ts = pd.read_sql("SELECT * FROM team_stats_week WHERE season_type='REG'", con)
    final = {}
    for r in con.execute("SELECT season, week, home_team, away_team, home_score, away_score FROM games WHERE game_type='REG'"):
        final[(r[0], r[1], SLEEPER_TEAM.get(r[2], r[2]))], final[(r[0], r[1], SLEEPER_TEAM.get(r[3], r[3]))] = r[5], r[4]
    ts["points_allowed"] = [final.get(k) for k in zip(ts.season, ts.week, ts.team)]
    ts["points"] = score_defense(ts, s)
    ts = ts[ts.points.notna()]
    out.update({(r.season, r.week, r.team): ["DEF", r.team, r.opponent_team, r.game_id, r.points, None] for r in
                ts[["season", "week", "team", "opponent_team", "game_id", "points"]].itertuples()})

    # ---- Sleeper box scores: second source for players, primary for defenses
    unmatched = 0
    for y in range(FIRST["stats"], a.season + 1):
        n = 0
        for w in range(1, weeks_in(y) + 1):
            f = files.get(f"sleeper_stats_{y}_{w}")
            for x in read_json(f) if f else []:
                stats = x.get("stats") or {}
                if not stats.get("gp"):
                    continue
                pos = x["player"]["position"]
                pid = SLEEPER_TEAM.get(x["player_id"], x["player_id"]) if pos == "DEF" else ids.get(x["player_id"])
                if pid is None:
                    n += 1
                    continue
                pts = round(dot(stats, s), 4)
                key = (y, w, pid)
                if key in out:
                    out[key][5] = pts
                elif pos == "DEF" and key in games:
                    out[key] = ["DEF", pid, games[key][1], games[key][0], None, pts]
        audit(con, "sleeper_box_score_without_nfl_id", y, n, n, "player-weeks not linked, left out of the comparison")
    con.executemany("INSERT INTO fantasy_outcome VALUES(?,?,?,?,?,?,?,?,?,?)",
                    [(*k, *v[:4], v[4], v[5], v[5] if v[4] is None or (v[0] == "DEF" and v[5] is not None) else v[4]) for k, v in out.items()])

    # ---- projections: Sleeper's current copy, plus every copy this system saved before a kickoff
    def projection_rows(data, y, w, at):
        for x in data:
            stats = x.get("stats") or {}
            if not any(k.startswith("pts_") and v for k, v in stats.items()):
                continue
            team = SLEEPER_TEAM.get(x.get("team"), x.get("team"))
            k = kick.get((y, w, team))
            u = x.get("updated_at") or x.get("last_modified")
            pid = team if x["player"]["position"] == "DEF" else ids.get(x["player_id"])
            yield (y, w, pid, x["player_id"], team, round(dot(stats, s), 4),
                   dt.datetime.fromtimestamp(u / 1000, dt.timezone.utc).isoformat(timespec="seconds") if u else None,
                   at, int(k is not None and pd.Timestamp(at) < k))
    rows = []
    for y in range(FIRST["projections"], a.season + 1):
        for w in range(1, weeks_in(y) + 1):
            f = files.get(f"sleeper_projections_{y}_{w}")
            if f:
                rows += projection_rows(read_json(f), y, w, fetched)
    snaps = os.path.join(a.state, "snapshots")
    if os.path.isdir(a.state):
        # keep this week's pre-kickoff copy: Sleeper rewrites its stored projections after the games
        up = [w for (y, w, _), k in kick.items() if y == a.season and pd.notna(k) and k > pd.Timestamp(fetched)]
        if up:
            w, stamp = min(up), fetched.replace("-", "").replace(":", "").replace("+0000", "Z")
            os.makedirs(snaps, exist_ok=True)
            with open(files[f"sleeper_projections_{a.season}_{w}"], "rb") as src, \
                    gzip.open(os.path.join(snaps, f"proj_{a.season}_{w}_{stamp}.json.gz"), "wb") as dst:
                dst.write(src.read())
        for f in sorted(glob.glob(os.path.join(snaps, "**", "proj_*.json.gz"), recursive=True)):
            _, y, w, stamp = os.path.basename(f).split(".")[0].split("_")
            at = dt.datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc).isoformat()
            rows += [r for r in projection_rows(read_json(f), int(y), int(w), at) if r[-1]]
    con.executemany("INSERT OR REPLACE INTO fantasy_projection VALUES(?,?,?,?,?,?,?,?,?)", rows)
    late = con.execute("SELECT season, COUNT(*), SUM(changed) FROM (SELECT a.season, ABS(a.projected - b.projected) > 0.05 AS changed "
                       "FROM fantasy_projection a JOIN fantasy_projection b USING (season, week, sleeper_id) WHERE a.pregame=1 AND b.pregame=0 "
                       "AND a.fetched_at = (SELECT MAX(fetched_at) FROM fantasy_projection c WHERE c.season=a.season AND c.week=a.week "
                       "AND c.sleeper_id=a.sleeper_id AND c.pregame=1)) GROUP BY season").fetchall()
    for y, n, bad in late:
        audit(con, "projection_changed_after_our_last_pregame_copy", y, n, bad, "shows whether Sleeper's stored past projections are the pre-kickoff ones")

    # ---- expected points from usage
    for y in range(FIRST["xfp"], a.season + 1):
        if f"ffopportunity_{y}" not in files:
            continue
        e = pd.read_csv(files[f"ffopportunity_{y}"], low_memory=False)
        e = e[e.player_id.notna()].copy().rename(columns={
            "posteam": "team", "pass_yards_gained_exp": "exp_pass_yards", "rec_yards_gained_exp": "exp_rec_yards",
            "rush_yards_gained_exp": "exp_rush_yards", "pass_touchdown_exp": "exp_pass_td", "rec_touchdown_exp": "exp_rec_td",
            "rush_touchdown_exp": "exp_rush_td", "receptions_exp": "exp_receptions", "pass_interception_exp": "exp_int"})
        e["expected_points"] = score_expected(e, s)
        cols = [r[1] for r in con.execute("PRAGMA table_info(fantasy_expected_week)")]
        e[cols].drop_duplicates(["season", "week", "player_id"]).to_sql("fantasy_expected_week", con, if_exists="append", index=False)

    # ---- tracking
    for kind, metrics in NGS_KEEP.items():
        if f"ngs_{kind}" not in files:
            continue
        n = pd.read_csv(files[f"ngs_{kind}"])
        n = n[(n.season_type == "REG") & (n.week > 0)]     # week 0 is the season total
        m = n.melt(["season", "week", "player_gsis_id"], metrics, "metric", "value").dropna()
        m = m.rename(columns={"player_gsis_id": "player_id"}).assign(kind=kind)
        m.drop_duplicates(["season", "week", "player_id", "metric"]).to_sql("fantasy_tracking_week", con, if_exists="append", index=False)

    # ---- accuracy checks: two box-score sources, then the league's own recorded player points
    o = pd.read_sql("SELECT season, week, player_id, position, points, points_nflverse n, points_sleeper p FROM fantasy_outcome", con)
    b = o[o.n.notna() & o.p.notna() & (o.position != "DEF")]
    df = o[(o.position == "DEF") & o.p.notna() & o.n.notna()]
    audit(con, "defense_nflverse_vs_sleeper_within_2", None, len(df), ((df.n - df.p).abs() > 2).sum(),
          f"correlation {df.n.corr(df.p):.3f}; nflverse used only where Sleeper has no box score (1999-2011 and 3 relocated teams 2012-2016)")
    for y, g in b.groupby("season"):
        audit(con, "nflverse_vs_sleeper_points", int(y), len(g), ((g.n - g.p).abs() > 0.05).sum(), "same player-week, both scored with league settings; differs by more than 0.05")
    lookup = {k: v for k, v in zip(zip(o.season, o.week, o.player_id), o.points)}
    for y in seasons:
        lid = json.load(open(files[f"sleeper_league_{y}"]))["league_id"]
        n = bad = missing = 0
        for w in range(1, weeks_in(y) + 1):
            path = os.path.join(raw, f"matchups_{y}_{w}.json")
            if not (os.path.exists(path) and y < a.season):
                url = f"{SLEEPER}/v1/league/{lid}/matchups/{w}"
                snapshot(con, f"sleeper_matchups_{y}_{w}", url, fetch(url, path), None, now_utc())
            for m in read_json(path) or []:
                for sid, v in (m.get("players_points") or {}).items():
                    pid = SLEEPER_TEAM.get(sid, sid) if not sid.isdigit() else ids.get(sid)
                    mine = lookup.get((y, w, pid))
                    if mine is None:
                        missing += bool(v)
                        continue
                    n += 1
                    bad += abs(mine - v) > 0.05
        audit(con, "league_recorded_points_vs_database", y, n, bad, f"rostered player-weeks; {missing} more scored points with no database row")

    # ---- Pro Football Reference charting (through nflverse): contact, drops, pressure
    pfr = dict(con.execute("SELECT pfr_id, gsis_id FROM players WHERE pfr_id IS NOT NULL AND gsis_id IS NOT NULL"))
    for kind, metrics in PFR_KEEP.items():
        for y in range(FIRST["pfr"], a.season + 1):
            if f"pfr_{kind}_{y}" not in files:
                continue
            n = pd.read_csv(files[f"pfr_{kind}_{y}"])
            n = n[n.game_type == "REG"].assign(player_id=lambda d: d.pfr_player_id.map(pfr), kind="pfr_" + kind)
            audit(con, f"pfr_{kind}_without_nfl_id", y, len(n), n.player_id.isna().sum(), "left out")
            m = n.dropna(subset="player_id").melt(["season", "week", "player_id", "kind"], metrics, "metric", "value").dropna()
            m.drop_duplicates(["season", "week", "player_id", "metric"]).to_sql("fantasy_tracking_week", con, if_exists="append", index=False)

    con.execute("CREATE INDEX IF NOT EXISTS ix_fproj ON fantasy_projection(season, week, player_id)")
    con.commit()
    for t in ("scoring", "player_id", "outcome", "projection", "expected_week", "tracking_week"):
        print(f"fantasy_{t}", con.execute(f"SELECT COUNT(*) FROM fantasy_{t}").fetchone()[0], sep="\t")


if __name__ == "__main__":
    main()
