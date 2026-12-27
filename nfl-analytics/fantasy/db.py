"""Open the fantasy database with the NFL database attached.

fantasy.sqlite holds only fantasy_ tables (and its own download log). The NFL tables are read from
nfl_analytics.sqlite, which the NFL odds update owns and this code never writes to.
"""
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
NFL_DB = os.path.join(os.path.dirname(HERE), "nfl_analytics.sqlite")
FANTASY_DB = os.path.join(HERE, "fantasy.sqlite")
STATE = "/mnt/project-files/nfl-analytics/fantasy"      # kept between runs: ledger, snapshots, learning state


def connect(path=FANTASY_DB, nfl=NFL_DB):
    if not os.path.exists(nfl):
        raise FileNotFoundError(f"{nfl} not found: run build_db.py --history first, or unpack the saved copy")
    con = sqlite3.connect(path, uri=True)
    con.execute("ATTACH DATABASE ? AS nfl", (f"file:{nfl}?mode=ro",))
    con.executescript(open(os.path.join(HERE, "schema.sql")).read())
    return con
