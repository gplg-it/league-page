"""Build or refresh the NFL analytics SQLite database from public sources.

Usage: python3 build_db.py --db nfl_analytics.sqlite --season 2026 [--raw-dir raw/] [--history] [--refresh-history]

--history also loads every earlier season each source publishes (1999 on for games and stats, 2001 depth
charts, 2002 rosters, 2009 injury reports, 2013 snap counts). A finished season already in the database is
not downloaded again unless --refresh-history is given.

Every file fetched is recorded in source_snapshot (URL, UTC time, sha256, row count),
and every loaded row carries the snapshot_id it came from. Nothing is typed in by hand.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
SLEEPER_PLAYERS = "https://api.sleeper.app/v1/players/nfl"


# First season each per-season file is published. snap_counts_2012.csv exists but holds no rows.
SEASON_FILES = {
    "nflverse_rosters_weekly": ("weekly_rosters/roster_weekly_{}.csv", 2002),
    "nflverse_depth_charts": ("depth_charts/depth_charts_{}.csv", 2001),
    "nflverse_injuries": ("injuries/injuries_{}.csv", 2009),
    "nflverse_snap_counts": ("snap_counts/snap_counts_{}.csv", 2013),
    "nflverse_team_stats_week": ("stats_team/stats_team_week_{}.csv", 1999),
    "nflverse_player_stats_week": ("stats_player/stats_player_week_{}.csv", 1999),
    "nflverse_pbp": ("pbp/play_by_play_{}.csv.gz", 1999),
}
PBP_COLS = ["game_id", "season", "weather", "temp", "wind", "home_score", "away_score",
            "posteam", "passer_player_id", "passer_player_name", "qb_dropback"]


def sources(season, history, have):
    """List of (name, season or None, url). `have` holds URLs of finished seasons already loaded."""
    out = [("nflverse_teams", None, f"{NFLVERSE}/teams/teams_colors_logos.csv"),
           ("nflverse_games", None, f"{NFLVERSE}/schedules/games.csv"),
           ("nflverse_players", None, f"{NFLVERSE}/players/players.csv")]
    for name, (path, first) in SEASON_FILES.items():
        for y in range(first if history else season, season + 1):
            url = f"{NFLVERSE}/{path.format(y)}"
            if y == season or url not in have:
                out.append((name, y, url))
    out.append(("sleeper_players", None, SLEEPER_PLAYERS))
    return out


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


def changed_depth_charts(df):
    """Keep a team's timestamped chart only when it differs from the team's previous chart."""
    df = df.sort_values(["team", "dt", "pos_grp_id", "pos_id", "pos_slot", "pos_rank"], kind="stable")
    body = [c for c in df.columns if c not in ("dt", "team")]
    df["_h"] = pd.util.hash_pandas_object(df[body].astype(str), index=False)
    sig = df.groupby(["team", "dt"], sort=True)["_h"].agg(lambda s: hash(tuple(s)))
    new = sig != sig.groupby(level=0).shift()
    keys = new[new].index
    keep = pd.MultiIndex.from_frame(df[["team", "dt"]]).isin(keys)
    return df[keep].drop(columns="_h")


TEXT_TEMP = re.compile(r"Temp:\s*(-?\d+)\s*°")
TEXT_HUM = re.compile(r"Humidity:\s*(\d+)\s*%")
TEXT_WIND = re.compile(r"Wind:[^\d]*?(\d+)\s*(?:mph)", re.I)
PRECIP = re.compile(r"\b(rain|snow|sleet|drizzle|showers?|flurries|thunderstorms?|wintry)\w*", re.I)
NOT_PRECIP = re.compile(r"(chance|possib|no rain|no snow|no precip|% )", re.I)


def parse_weather(text):
    """(temp F, humidity %, wind mph, precipitation 0/1/None). Forecast wording such as 'chance of rain'
    is not counted as precipitation; None means the text describes no sky condition at all."""
    if not isinstance(text, str):
        return None, None, None, None
    num = lambda rx: (lambda m: float(m.group(1)) if m else None)(rx.search(text))
    sky = text.split("Temp:")[0].strip()
    precip = None if not sky else int(bool(PRECIP.search(sky)) and not NOT_PRECIP.search(sky))
    return num(TEXT_TEMP), num(TEXT_HUM), num(TEXT_WIND), precip


def load_frame(con, name, y, df, fetched_at):
    if name == "nflverse_teams":
        return replace_rows(con, "teams", df.rename(columns={"team_conf": "conference", "team_division": "division"}))
    if name == "nflverse_games":
        up = df[df["result"].isna() & df["spread_line"].notna()].assign(fetched_at=fetched_at)
        replace_rows(con, "line_snapshot", up, "fetched_at=?", (fetched_at,))
        return replace_rows(con, "games", df)
    if name == "nflverse_players":
        return replace_rows(con, "players", df)
    if name in ("nflverse_rosters_weekly", "nflverse_injuries", "nflverse_snap_counts"):
        return replace_rows(con, name.replace("nflverse_", ""), df, "season=?", (y,))
    if name == "nflverse_depth_charts":
        df["season"] = y
        if "dt" in df.columns:
            df = changed_depth_charts(df)
        return load_raw_table(con, "depth_charts", df, y)
    if name == "nflverse_pbp":
        d = df[(df["qb_dropback"] == 1) & df["passer_player_id"].notna()].rename(
            columns={"posteam": "team", "passer_player_id": "qb_id", "passer_player_name": "qb_name"})
        qbs = {r[0] for r in con.execute("SELECT gsis_id FROM players WHERE position='QB'")}
        d = d[d["qb_id"].isin(qbs)].groupby(["game_id", "team"], as_index=False).first()
        replace_rows(con, "qb_first_dropback", d, "season=?", (y,))
        w = df.groupby("game_id", as_index=False).first()
        w[["text_temp_f", "text_humidity", "text_wind_mph", "precipitation"]] = [parse_weather(t) for t in w["weather"]]
        w = w.rename(columns={"weather": "weather_text", "temp": "pbp_temp", "wind": "pbp_wind",
                              "home_score": "pbp_home_score", "away_score": "pbp_away_score"})
        return replace_rows(con, "game_weather", w, "season=?", (y,))
    return load_raw_table(con, name.replace("nflverse_", ""), df, y)


def load_sleeper(con, url, sha, dest, fetched_at):
    rows = [{"fetched_at": fetched_at, "sleeper_id": p.get("player_id"),
             **{k: p.get(k) for k in ("full_name", "team", "position", "status", "injury_status", "injury_body_part",
                                      "injury_start_date", "depth_chart_position", "depth_chart_order", "gsis_id")}}
            for p in json.load(open(dest)).values() if p.get("team")]
    df = pd.DataFrame(rows)
    df["snapshot_id"] = snapshot(con, "sleeper_players", url, sha, len(df), fetched_at, "players with a current NFL team")
    return replace_rows(con, "injury_status_snapshot", df, "fetched_at=?", (fetched_at,))


def migrate(con):
    """Bring a database made with an earlier schema up to date. CREATE TABLE IF NOT EXISTS leaves old tables as they were."""
    cols = lambda t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
    if cols("rosters_weekly") and "pfr_id" not in cols("rosters_weekly"):
        # Its primary key had dropped rows, so the table is rebuilt and its files downloaded again.
        con.execute("DROP TABLE rosters_weekly")
        con.execute("UPDATE source_snapshot SET note=NULL WHERE source_name='nflverse_rosters_weekly'")
    if cols("weather_forecast"):
        for c in ("station", "product", "issued_utc", "valid_utc"):
            if c not in cols("weather_forecast"):
                con.execute(f"ALTER TABLE weather_forecast ADD COLUMN {c} TEXT")
    con.commit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "nfl_analytics.sqlite"))
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--raw-dir", default=os.path.join(HERE, "raw"))
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--refresh-history", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.raw_dir, exist_ok=True)

    con = sqlite3.connect(a.db)
    migrate(con)
    con.executescript(open(os.path.join(HERE, "schema.sql")).read())
    have = set() if a.refresh_history else {r[0] for r in con.execute("SELECT url FROM source_snapshot WHERE note='final'")}
    todo = sources(a.season, a.history or a.refresh_history, have)

    def get(item):
        name, y, url = item
        dest = os.path.join(a.raw_dir, "sleeper_players.json" if name == "sleeper_players" else os.path.basename(url))
        at = now_utc()
        try:
            return item, dest, at, fetch(url, dest), None
        except Exception as e:  # record the failure; never fill the gap with guesses
            return item, dest, at, None, str(e)

    with ThreadPoolExecutor(6) as ex:
        for (name, y, url), dest, at, sha, err in ex.map(get, todo):
            label = name if y is None else f"{name}_{y}"
            if err:
                con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (at, label, "FETCH_FAILED", err[:500]))
                print(label, "FETCH_FAILED", err[:120], sep="\t")
                continue
            if name == "sleeper_players":
                n = load_sleeper(con, url, sha, dest, at)
            else:
                df = pd.read_csv(dest, low_memory=False, usecols=PBP_COLS if name == "nflverse_pbp" else None)
                # A season is final once a later season is the current one; only then is the file skipped next time.
                sid = snapshot(con, name, url, sha, len(df), at, "final" if y and y < a.season else None)
                df = pd.concat([df, pd.Series(sid, index=df.index, name="snapshot_id")], axis=1)
                n = load_frame(con, name, y, df, at)
            con.execute("INSERT INTO update_log VALUES(?,?,?,?)", (at, label, "OK", f"{n} rows, sha256 {sha[:12]}"))
            con.commit()
            print(label, "OK", n, sep="\t")
    con.commit()


if __name__ == "__main__":
    main()
