#!/usr/bin/env python3
"""
Export the Yahoo archive database to the site.

    python3 yahoo-archive/pipeline/export_site_data.py

Writes two things:

  src/lib/data/yahooArchive.json
      Compact data the app imports (yahooHistoricalData.js): seasons, managers,
      final standings and every game. Only merged (final_*) values go in, and
      Yahoo scoring / roster slots only when the API has captured them; until
      then each season carries settingsVerified: false and the UI says so.

  static/yahoo-archive/v1/
      A read-only JSON API served by Cloudflare as static assets:
        /yahoo-archive/v1/index.json         table list, row counts, release, manifest link
        /yahoo-archive/v1/<table>.json       {"table", "release", "columns", "rows"}
        /yahoo-archive/v1/manifest.json      the agent/data manifest (mapping/manifest.json)
      audit_findings and attested_facts stay out of the public API (they live in the repo and the database).
"""
import datetime
import json
import os
import shutil
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import ARCHIVE, DB_PATH, RELEASE, REPO, SITE_JSON  # noqa: E402

STATIC_DIR = os.path.join(REPO, "static", "yahoo-archive", "v1")
MANIFEST = os.path.join(ARCHIVE, "mapping", "manifest.json")
PUBLIC_TABLES = ["final_seasons", "managers", "final_teams", "final_standings", "final_matchups", "final_draft_picks",
                 "record_book", "league_settings", "scoring_rules", "roster_positions", "transactions",
                 "transaction_players", "weekly_lineups", "coverage", "sources"]

# Yahoo stat names -> the Sleeper-style keys the site's Rules Evolution view labels.
# Unlisted Yahoo stats keep their Yahoo name. Verify against scoring_rules after the API run.
YAHOO_TO_SITE_STAT = {
    "Passing Yards": "pass_yd", "Passing Touchdowns": "pass_td", "Interceptions": "pass_int",
    "Rushing Yards": "rush_yd", "Rushing Touchdowns": "rush_td", "Receptions": "rec",
    "Receiving Yards": "rec_yd", "Receiving Touchdowns": "rec_td", "Fumbles Lost": "fum_lost",
    "2-Point Conversions": "two_pt", "Return Touchdowns": "st_td", "Sack": "sack", "Interception": "int",
    "Fumble Recovery": "fum_rec", "Touchdown": "def_td", "Safety": "safe", "Block Kick": "blk_kick",
}


def rows(db, sql, *args):
    cur = db.execute(sql, args)
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def main():
    db = sqlite3.connect(DB_PATH)
    managers = rows(db, "SELECT * FROM managers ORDER BY manager_key")
    site_id = {m["manager_key"]: m["site_manager_id"] for m in managers}
    seasons = rows(db, "SELECT * FROM final_seasons ORDER BY season")

    out_seasons = []
    for s in seasons:
        y = s["season"]
        scoring = rows(db, "SELECT stat_name, points FROM scoring_rules WHERE season = ? AND source_tier = 'api'", y)
        slots = rows(db, "SELECT position, count FROM roster_positions WHERE season = ? AND source_tier = 'api'", y)
        api_settings = {r["setting_key"]: r["setting_value"] for r in
                        rows(db, "SELECT setting_key, setting_value FROM league_settings WHERE season = ? AND source_tier = 'api'", y)}
        league_settings = {"num_teams": s["num_teams"], "playoff_week_start": s["playoff_start_week"],
                           "playoff_teams": s["playoff_teams"], "regular_season_weeks": s["regular_season_weeks"],
                           "platform": "yahoo"}
        if api_settings.get("trade_end_date"):
            league_settings["trade_deadline_date"] = api_settings["trade_end_date"]
        if api_settings.get("uses_faab") is not None:
            league_settings["waiver_type"] = 2 if str(api_settings.get("uses_faab")) == "1" else 1
        out_seasons.append({
            "year": y, "leagueId": s["yahoo_league_id"], "numTeams": s["num_teams"],
            "regularSeasonWeeks": s["regular_season_weeks"], "playoffStartWeek": s["playoff_start_week"],
            "playoffTeams": s["playoff_teams"],
            "champion": site_id.get(s["champion_manager_key"]), "runnerUp": site_id.get(s["runner_up_manager_key"]),
            "third": site_id.get(s["third_place_manager_key"]),
            "commissioner": site_id.get(s["commissioner_manager_key"]),
            "settingsVerified": bool(scoring),
            "leagueSettings": league_settings,
            "scoringSettings": {YAHOO_TO_SITE_STAT.get(r["stat_name"], r["stat_name"]): r["points"] for r in scoring if r["stat_name"]},
            "rosterPositions": [r["position"] for r in slots for _ in range(int(r["count"] or 0))],
            "sourceTiers": s["source_tiers"],
        })

    standings = {}
    for r in rows(db, "SELECT * FROM final_standings ORDER BY season, final_rank"):
        standings.setdefault(str(r["season"]), []).append({
            "managerID": site_id[r["manager_key"]], "managerKey": r["manager_key"], "teamName": r["team_name"],
            "wins": r["wins"], "losses": r["losses"], "ties": r["ties"], "fpts": r["points_for"],
            "fptsAgainst": r["points_against"], "finish": r["final_rank"], "playoffSeed": r["playoff_seed"],
            "madePlayoffs": bool(r["made_playoffs"]), "verification": r["verification"],
        })

    games = [[g["season"], g["week"], g["game_type"], site_id.get(g["team_a_manager_key"]), g["team_a_points"],
              site_id.get(g["team_b_manager_key"]), g["team_b_points"], g["round"] or None]
             for g in rows(db, "SELECT * FROM final_matchups ORDER BY season, week, team_a_manager_key")]

    app = {
        "release": RELEASE,
        "generated": datetime.date.today().isoformat(),
        "source": "yahoo-archive/data/yahoo_archive.sqlite (see yahoo-archive/AGENT.md)",
        "firstSeason": seasons[0]["season"], "lastSeason": seasons[-1]["season"],
        "managers": {m["manager_key"]: {"siteId": m["site_manager_id"], "name": m["display_name"],
                                        "sleeperUsername": m["sleeper_username"], "first": m["first_season"],
                                        "last": m["last_season"]} for m in managers},
        "seasons": out_seasons,
        "standings": standings,
        "gameColumns": ["season", "week", "type", "managerA", "pointsA", "managerB", "pointsB", "round"],
        "games": games,
    }
    os.makedirs(os.path.dirname(SITE_JSON), exist_ok=True)
    with open(SITE_JSON, "w", encoding="utf-8") as fh:
        json.dump(app, fh, ensure_ascii=False, separators=(",", ":"))

    if os.path.isdir(STATIC_DIR):
        shutil.rmtree(STATIC_DIR)
    os.makedirs(STATIC_DIR)
    index = {"release": RELEASE, "generated": app["generated"], "manifest": "/yahoo-archive/v1/manifest.json", "tables": {}}
    for t in PUBLIC_TABLES:
        data = rows(db, f"SELECT * FROM {t}")
        cols = [c[1] for c in db.execute(f"PRAGMA table_info({t})")]
        with open(os.path.join(STATIC_DIR, f"{t}.json"), "w", encoding="utf-8") as fh:
            json.dump({"table": t, "release": RELEASE, "columns": cols, "rows": [[r[c] for c in cols] for r in data]},
                      fh, ensure_ascii=False, separators=(",", ":"))
        index["tables"][t] = {"rows": len(data), "url": f"/yahoo-archive/v1/{t}.json"}
    if os.path.exists(MANIFEST):
        shutil.copy(MANIFEST, os.path.join(STATIC_DIR, "manifest.json"))
    with open(os.path.join(STATIC_DIR, "index.json"), "w") as fh:
        json.dump(index, fh, indent=1)
    size = os.path.getsize(SITE_JSON)
    print(f"app data {SITE_JSON} ({size / 1024:.0f} KB): {len(out_seasons)} seasons, "
          f"{sum(len(v) for v in standings.values())} standings rows, {len(games)} games")
    print(f"static API {STATIC_DIR}: {len(PUBLIC_TABLES)} tables")


if __name__ == "__main__":
    main()
