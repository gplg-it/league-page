"""End-to-end smoke test of `parse` on a synthetic cache (no network, no writes to data/csv).
Run: python3 yahoo-archive/pipeline/tests/test_parse_smoke.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yahoo_api_extract as X

tmp = tempfile.mkdtemp()
X.CACHE = tmp
X.LEAGUES_FILE = os.path.join(tmp, "leagues.json")
json.dump({"2012": {"season": 2012, "game_key": "273", "league_key": "273.l.102402", "league_id": "102402"}}, open(X.LEAGUES_FILE, "w"))
lk = "273.l.102402"
def put(name, path, data):
    p = X.cache_path(2012, name); os.makedirs(os.path.dirname(p), exist_ok=True)
    json.dump({"_path": path, "_fetched": "2026-12-01", "data": data}, open(p, "w"))
put("league_settings", f"league/{lk}/settings", {"fantasy_content": {"league": [
    {"league_key": lk, "league_id": "102402", "name": "The League", "num_teams": 12, "start_week": "1", "end_week": "16", "url": "u"},
    {"settings": [{"playoff_start_week": "14", "num_playoff_teams": "6", "trade_end_date": "2012-11-16", "uses_faab": "0",
                   "roster_positions": [{"roster_position": {"position": "QB", "count": 1, "is_starting_position": 1}}],
                   "stat_categories": {"stats": [{"stat": {"stat_id": 4, "name": "Passing Yards", "display_name": "Pass Yds"}}]},
                   "stat_modifiers": {"stats": [{"stat": {"stat_id": 4, "value": "0.04"}}]}}]}]}})
put("league_teams", f"league/{lk}/teams", {"fantasy_content": {"league": [{"league_key": lk}, {"teams": {
    "0": {"team": [[{"team_key": lk + ".t.1"}, {"team_id": "1"}, {"name": "The Commish"}, {"number_of_moves": "25"}, {"number_of_trades": 5},
                    {"managers": [{"manager": {"nickname": "ramez", "guid": "ABC", "is_commissioner": "1"}}]}]]},
    "1": {"team": [[{"team_key": lk + ".t.2"}, {"team_id": "2"}, {"name": "CRAIG"}, {"managers": [{"manager": {"nickname": "Greg"}}]}]]},
    "count": 2}}]}})
put("scoreboard_week=1", f"league/{lk}/scoreboard;week=1", {"fantasy_content": {"league": [{"league_key": lk}, {"scoreboard": {"0": {"matchups": {
    "0": {"matchup": {"week": "1", "is_playoffs": "0", "is_consolation": "0", "winner_team_key": lk + ".t.2",
                      "0": {"teams": {"0": {"team": [[{"team_key": lk + ".t.1"}, {"name": "The Commish"}], {"team_points": {"total": "90.2"}}]},
                                      "1": {"team": [[{"team_key": lk + ".t.2"}, {"name": "CRAIG"}], {"team_points": {"total": "125.75"}}]}, "count": 2}}}}, "count": 1}}, "week": "1"}}]}})
put(f"roster_{lk}.t.1_week=1", f"team/{lk}.t.1/roster;week=1/players/stats;type=week;week=1", {"fantasy_content": {"team": [[{"team_key": lk + ".t.1"}], {"roster": {"0": {"players": {
    "0": {"player": [[{"player_key": "273.p.5479"}, {"name": {"full": "Philip Rivers"}}, {"eligible_positions": [{"position": "QB"}]}],
                     {"selected_position": [{"coverage_type": "week"}, {"position": "QB"}]}, {"player_points": {"total": "17.1"}}]}, "count": 1}}}}]}})
put("league_draftresults", f"league/{lk}/draftresults", {"fantasy_content": {"league": [{"league_key": lk}, {"draft_results": {
    "0": {"draft_result": {"pick": 1, "round": 1, "team_key": lk + ".t.1", "player_key": "273.p.5479"}},
    "1": {"draft_result": {"pick": 13, "round": 2, "team_key": lk + ".t.2", "player_key": "273.p.1"}}, "count": 2}}]}})

captured = {}
X.replace_rows = lambda table, ref, rows: captured.__setitem__(table, list(rows))
X.cmd_parse({})
assert captured["seasons"][0]["commissioner_manager_key"] == "m10", captured["seasons"]
assert captured["seasons"][0]["regular_season_weeks"] == 13
assert {r["manager_key"] for r in captured["teams"]} == {"m10", "m06"}
m = captured["matchups"][0]
assert (m["team_a_manager_key"], m["team_b_manager_key"], m["winner_manager_key"], m["game_type"]) == ("m10", "m06", "m06", "regular")
assert captured["weekly_lineups"][0]["selected_position"] == "QB" and captured["weekly_lineups"][0]["points"] == 17.1
assert [(p["round"], p["pick_in_round"], p["overall_pick"]) for p in captured["draft_picks"]] == [(1, 1, 1), (2, 1, 13)]
assert captured["scoring_rules"][0]["points"] == 0.04 and captured["scoring_rules"][0]["stat_name"] == "Passing Yards"
assert all(r["source_tier"] == "api" and r["source_ref"].startswith("yahoo_api:") for t in captured.values() for r in t)
print("parse smoke test passed:", {k: len(v) for k, v in captured.items() if v})
