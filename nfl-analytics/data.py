"""Read season data from the analytics database into the shapes model.py uses."""
import math
import sqlite3

GAME_COLS = ["game_id", "season", "week", "gameday", "home_team", "away_team", "home_score",
             "away_score", "result", "spread_line", "location", "game_type"]


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


def season_games(con, season, include_post=False):
    only = "" if include_post else " AND game_type='REG'"
    q = f"SELECT {','.join(GAME_COLS)} FROM games WHERE season=?{only} ORDER BY gameday, game_id"
    out = []
    for r in con.execute(q, (season,)):
        d = dict(r)
        for k in ("spread_line", "result"):
            if d[k] is not None and isinstance(d[k], float) and math.isnan(d[k]):
                d[k] = None
        out.append(d)
    return out


def season_teams(con, season, games):
    clubs = sorted({g["home_team"] for g in games} | {g["away_team"] for g in games})
    rows = {r["team_abbr"]: (r["conference"], r["division"])
            for r in con.execute("SELECT team_abbr, conference, division FROM teams")}
    missing = [t for t in clubs if t not in rows]
    if missing:
        raise ValueError(f"teams table has no conference/division for {missing}")
    return [(t, rows[t][0], rows[t][1]) for t in clubs]


def outcome(g):
    r = g["result"]
    return 1 if r > 0 else (0 if r < 0 else 0.5)


def split_at(games, cutoff):
    """cutoff(g) -> True if the game counts as played at the snapshot."""
    played = [g for g in games if g["result"] is not None and cutoff(g)]
    future = [g for g in games if not (g["result"] is not None and cutoff(g))]
    return played, future
