"""Shape tests for the Yahoo JSON normalizer, using fixtures modelled on Yahoo API v2 responses.
Run: python3 yahoo-archive/pipeline/tests/test_normalizer.py"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from yahoo_api_extract import y, as_list

standings = {"fantasy_content": {"league": [
    {"league_key": "273.l.102402", "league_id": "102402", "name": "The League", "num_teams": 12},
    {"standings": [{"teams": {
        "0": {"team": [[{"team_key": "273.l.102402.t.1"}, {"team_id": "1"}, {"name": "The Commish"}, [], {"managers": [{"manager": {"manager_id": "1", "nickname": "ramez", "is_commissioner": "1"}}]}],
                       {"team_points": {"coverage_type": "season", "season": "2012", "total": "1532.8"}},
                       {"team_standings": {"rank": "1", "playoff_seed": "6", "outcome_totals": {"wins": "7", "losses": "6", "ties": 0, "percentage": ".538"},
                                           "streak": {"type": "win", "value": "3"}, "points_for": "1532.8", "points_against": 1547.3}}]},
        "1": {"team": [[{"team_key": "273.l.102402.t.2"}, {"name": "CRAIG"}, {"managers": [{"manager": {"nickname": "Greg"}}, {"manager": {"nickname": "Co"}}]}],
                       {"team_standings": {"rank": "2"}}]},
        "count": 2}}]}]}}
d = y(standings)["fantasy_content"]["league"]
assert d["league_key"] == "273.l.102402"
teams = as_list(d["standings"]["teams"], "team")
assert len(teams) == 2, teams
t0 = teams[0]
assert t0["name"] == "The Commish" and t0["team_standings"]["outcome_totals"]["wins"] == "7"
assert as_list(t0["managers"], "manager")[0]["nickname"] == "ramez"
assert [m["nickname"] for m in as_list(teams[1]["managers"], "manager")] == ["Greg", "Co"]

scoreboard = {"fantasy_content": {"league": [{"league_key": "x"}, {"scoreboard": {"0": {"matchups": {
    "0": {"matchup": {"week": "10", "is_playoffs": "0", "is_consolation": "0", "winner_team_key": "x.t.1",
                      "0": {"teams": {"0": {"team": [[{"team_key": "x.t.1"}, {"name": "A"}], {"team_points": {"total": "101.5"}}, {"team_projected_points": {"total": "99"}}]},
                                      "1": {"team": [[{"team_key": "x.t.2"}, {"name": "B"}], {"team_points": {"total": "88"}}]}, "count": 2}}}},
    "count": 1}}, "week": "10"}}]}}
sb = y(scoreboard)["fantasy_content"]["league"]["scoreboard"]
ms = as_list(sb["matchups"], "matchup")
assert len(ms) == 1 and ms[0]["week"] == "10"
sides = as_list(ms[0]["teams"], "team")
assert [s["name"] for s in sides] == ["A", "B"] and sides[0]["team_points"]["total"] == "101.5"

settings = {"fantasy_content": {"league": [{"league_key": "x", "start_week": "1", "end_week": "16"}, {"settings": [{
    "playoff_start_week": "14", "num_playoff_teams": "6",
    "roster_positions": [{"roster_position": {"position": "QB", "count": 1, "is_starting_position": 1}}, {"roster_position": {"position": "BN", "count": 6, "is_starting_position": 0}}],
    "stat_categories": {"stats": [{"stat": {"stat_id": 4, "name": "Passing Yards", "display_name": "Pass Yds"}}, {"stat": {"stat_id": 5, "name": "Passing Touchdowns"}}]},
    "stat_modifiers": {"stats": [{"stat": {"stat_id": 4, "value": "0.04"}}, {"stat": {"stat_id": 5, "value": "4"}}]}}]}]}}
st = y(settings)["fantasy_content"]["league"]["settings"]
assert st["playoff_start_week"] == "14"
assert [r["position"] for r in as_list(st["roster_positions"], "roster_position")] == ["QB", "BN"]
assert [s["value"] for s in as_list(st["stat_modifiers"]["stats"], "stat")] == ["0.04", "4"]

one_pos = {"fantasy_content": {"league": [{"league_key": "x"}, {"settings": [{"roster_positions": [{"roster_position": {"position": "QB", "count": 1}}]}]}]}}
assert as_list(y(one_pos)["fantasy_content"]["league"]["settings"]["roster_positions"], "roster_position")[0]["position"] == "QB"

roster = {"fantasy_content": {"team": [[{"team_key": "x.t.1"}, {"name": "A"}], {"roster": {"coverage_type": "week", "week": "3", "0": {"players": {
    "0": {"player": [[{"player_key": "273.p.1"}, {"name": {"full": "Drew Brees"}}, {"editorial_team_abbr": "NO"}, {"eligible_positions": [{"position": "QB"}]}],
                     {"selected_position": [{"coverage_type": "week"}, {"week": "3"}, {"position": "QB"}]},
                     {"player_stats": {"coverage_type": "week", "week": "3", "stats": [{"stat": {"stat_id": "4", "value": "250"}}]}},
                     {"player_points": {"coverage_type": "week", "week": "3", "total": "18.5"}}]},
    "1": {"player": [[{"player_key": "273.p.2"}, {"name": {"full": "X"}}, {"eligible_positions": [{"position": "RB"}, {"position": "W/R/T"}]}],
                     {"selected_position": [{"coverage_type": "week"}, {"position": "BN"}]}, {"player_points": {"total": "2"}}]},
    "count": 2}}}}]}}
tm = y(roster)["fantasy_content"]["team"]
pls = as_list(tm["roster"]["players"], "player")
assert pls[0]["selected_position"]["position"] == "QB" and pls[0]["player_points"]["total"] == "18.5"
assert as_list(pls[0]["eligible_positions"], "position") == ["QB"]
assert as_list(pls[1]["eligible_positions"], "position") == ["RB", "W/R/T"]
assert pls[1]["selected_position"]["position"] == "BN"

tx = {"fantasy_content": {"league": [{"league_key": "x"}, {"transactions": {
    "0": {"transaction": [{"transaction_key": "x.tr.5", "type": "trade", "status": "successful", "trader_team_key": "x.t.1", "tradee_team_key": "x.t.2"},
                          {"players": {"0": {"player": [[{"player_key": "p1"}, {"name": {"full": "P1"}}], {"transaction_data": [{"type": "trade", "source_type": "team", "source_team_key": "x.t.1", "destination_type": "team", "destination_team_key": "x.t.2"}]}]},
                                       "1": {"player": [[{"player_key": "p2"}, {"name": {"full": "P2"}}], {"transaction_data": {"type": "trade", "source_team_key": "x.t.2", "destination_team_key": "x.t.1"}}]},
                                       "count": 2}}]},
    "count": 1}}]}}
t = as_list(y(tx)["fantasy_content"]["league"]["transactions"], "transaction")
assert len(t) == 1 and t[0]["type"] == "trade"
ps = as_list(t[0]["players"], "player")
assert [as_list(p["transaction_data"])[0]["destination_team_key"] for p in ps] == ["x.t.2", "x.t.1"]
print("normalizer shape tests passed")
