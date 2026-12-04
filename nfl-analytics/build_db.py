"""Build or refresh the NFL analytics SQLite database from public sources.

Usage: python3 build_db.py --db nfl_analytics.sqlite --season 2026 [--raw-dir raw/]

Every file fetched is recorded in source_snapshot (URL, UTC time, sha256, row count),
and every loaded row carries the snapshot_id it came from. Nothing is typed in by hand.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import urllib.request

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
SLEEPER_PLAYERS = "https://api.sleeper.app/v1/players/nfl"


def sources(season):
    return {
        "nflverse_teams": f"{NFLVERSE}/teams/teams_colors_logos.csv",
        "nflverse_games": f"{NFLVERSE}/schedules/games.csv",
        "nflverse_players": f"{NFLVERSE}/players/players.csv",
        "nflverse_rosters_weekly": f"{NFLVERSE}/weekly_rosters/roster_weekly_{season}.csv",
        "nflverse_depth_charts": f"{NFLVERSE}/depth_charts/depth_charts_{season}.csv",
        "nflverse_injuries": f"{NFLVERSE}/injuries/injuries_{season}.csv",
        "nflverse_team_stats_week": f"{NFLVERSE}/stats_team/stats_team_week_{season}.csv",
        "nflverse_player_stats_week": f"{NFLVERSE}/stats_player/stats_player_week_{season}.csv",
        "sleeper_players": SLEEPER_PLAYERS,
    }


def now_utc():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def fetch(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "nfl-analytics-research/1.0"})
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    with open(dest, "wb") as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest()


def snapshot(con, name, url, sha, rows, fetched_at, note=None):
    cur = con.execute(
        "INSERT INTO source_snapshot(source_name,url,fetched_at,sha256,row_count,note) VALUES(?,?,?,?,?,?)",
        (name, url, fetched_at, sha, rows, note))
    return cur.lastrowid


def replace_rows(con, table, df, where_sql=None, params=()):
    """Delete the rows this load supersedes, then insert only columns the table has."""
    if where_sql:
        con.execute(f"DELETE FROM {table} WHERE {where_sql}", params)
    else:
        con.execute(f"DELETE FROM {table}")
    cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    keep = [c for c in df.columns if c in cols]
    df = df[keep].astype(object).where(pd.notna(df[keep]), None)
    con.executemany(
        f"INSERT OR REPLACE INTO {table}({','.join(keep)}) VALUES({','.join('?' * len(keep))})",
        df.itertuples(index=False, name=None))
    return len(df)


def load_raw_table(con, table, df, season):
    """Tables kept with every published column (schema follows the source)."""
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone()
    if exists:
        con.execute(f"DELETE FROM {table} WHERE season=?", (season,))
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
        for c in df.columns:
            if c not in cols:
                con.execute(f'ALTER TABLE {table} ADD COLUMN "{c}"')
    df.to_sql(table, con, if_exists="append", index=False, chunksize=5000)
    return len(df)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "nfl_analytics.sqlite"))
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--raw-dir", default=os.path.join(HERE, "raw"))
    a = ap.parse_args()
    os.makedirs(a.raw_dir, exist_ok=True)

    con = sqlite3.connect(a.db)
    con.executescript(open(os.path.join(HERE, "schema.sql")).read())
    log = []

    for name, url in sources(a.season).items():
        dest = os.path.join(a.raw_dir, os.path.basename(url.split("?")[0]) or name)
        if name == "sleeper_players":
            dest = os.path.join(a.raw_dir, "sleeper_players.json")
        fetched_at = now_utc()
        try:
            sha = fetch(url, dest)
        except Exception as e:  # record the failure; never fill the gap with guesses
            con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (fetched_at, name, "FETCH_FAILED", str(e)[:500]))
            log.append((name, "FETCH_FAILED", str(e)[:120]))
            continue

        if name == "sleeper_players":
            d = json.load(open(dest))
            rows = []
            for p in d.values():
                if not p.get("team"):
                    continue
                rows.append({
                    "fetched_at": fetched_at, "sleeper_id": p.get("player_id"),
                    "full_name": p.get("full_name"), "team": p.get("team"),
                    "position": p.get("position"), "status": p.get("status"),
                    "injury_status": p.get("injury_status"), "injury_body_part": p.get("injury_body_part"),
                    "injury_start_date": p.get("injury_start_date"),
                    "depth_chart_position": p.get("depth_chart_position"),
                    "depth_chart_order": p.get("depth_chart_order"), "gsis_id": p.get("gsis_id"),
                })
            df = pd.DataFrame(rows)
            sid = snapshot(con, name, url, sha, len(df), fetched_at, "players with a current NFL team")
            df["snapshot_id"] = sid
            n = replace_rows(con, "injury_status_snapshot", df, "fetched_at=?", (fetched_at,))
            log.append((name, "OK", n))
            continue

        df = pd.read_csv(dest, low_memory=False)
        sid = snapshot(con, name, url, sha, len(df), fetched_at)
        df["snapshot_id"] = sid
        if name == "nflverse_teams":
            df = df.rename(columns={"team_conf": "conference", "team_division": "division"})
            n = replace_rows(con, "teams", df)
        elif name == "nflverse_games":
            n = replace_rows(con, "games", df)
        elif name == "nflverse_players":
            n = replace_rows(con, "players", df)
        elif name == "nflverse_rosters_weekly":
            n = replace_rows(con, "rosters_weekly", df, "season=?", (a.season,))
        elif name == "nflverse_injuries":
            n = replace_rows(con, "injuries", df, "season=?", (a.season,))
        elif name == "nflverse_depth_charts":
            df["season"] = a.season
            n = load_raw_table(con, "depth_charts", df, a.season)
        elif name == "nflverse_team_stats_week":
            n = load_raw_table(con, "team_stats_week", df, a.season)
        elif name == "nflverse_player_stats_week":
            n = load_raw_table(con, "player_stats_week", df, a.season)
        log.append((name, "OK", n))
        con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (fetched_at, name, "OK", f"{n} rows, sha256 {sha[:12]}"))

    con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (
        now_utc(), "weather_forecast", "NOT_LOADED",
        "No forecast source configured/reachable; weather_forecast left empty (see README)."))
    con.commit()
    for row in log:
        print(*row, sep="\t")


if __name__ == "__main__":
    main()
