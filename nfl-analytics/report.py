"""Write reports/report.md from odds.json, patterns.json and backtest_results.json.

Usage: python3 report.py --reports reports/
"""
import argparse
import json
import os

ROUND = {"WC": "Wild card", "DIV": "Divisional round", "CON": "Conference championship", "SB": "Super Bowl"}
NFL_TB = "https://operations.nfl.com/the-rules/nfl-tiebreaking-procedures"


def pct(x):
    if x >= 0.9995:
        return ">99.9%"
    if x == 0:
        return "0%"
    if x < 0.001:
        return "<0.1%"
    return f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reports", required=True)
    a = ap.parse_args()
    o = json.load(open(os.path.join(a.reports, "odds.json")))
    pat = json.load(open(os.path.join(a.reports, "patterns.json")))
    bt_path = os.path.join(a.reports, "backtest_results.json")
    bt = json.load(open(bt_path)) if os.path.exists(bt_path) else None
    src = {s["source_name"]: s for s in o["sources"]}
    L = []
    w = L.append
    w(f"# NFL {o['season']} playoff and championship odds")
    w("")
    w(f"Run {o['run_id']} at {o['run_at_utc']} UTC. {o['games_played']} regular-season games played, "
      f"{o['games_remaining']} remaining, {len(o['playoff_games_played'])} playoff games played{'' if o['current_week'] is None else f" (current week {o['current_week']})"}. {o['n_sims']:,} simulated seasons. "
      f"Code version {o['code_version']}.")
    w("")
    w("Every record, schedule entry and line below comes from the sources listed at the end; "
      "probabilities are model output, not fact.")
    w("")
    w("## Odds by team")
    w("")
    w("| Team | Conf | Division | W-L-T | Avg final wins | Playoffs | Win division | No. 1 seed | Reach Super Bowl | Win Super Bowl |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for t in o["teams"]:
        w(f"| {t['team']} | {t['conference']} | {t['division']} | {t['wins']}-{t['losses']}-{t['ties']} | "
          f"{t['mean_final_wins']} | {pct(t['p_playoffs'])} | {pct(t['p_division'])} | {pct(t['p_top_seed'])} | "
          f"{pct(t['p_super_bowl'])} | {pct(t['p_champion'])} |")
    w("")
    if o["playoff_games_played"]:
        w("## Playoff results so far")
        w("")
        w("The simulation keeps these results.")
        w("")
        for g in o["playoff_games_played"]:
            w(f"- {ROUND[g['game_type']]}, {g['gameday']}: {g['away_team']} {g['away_score']} at {g['home_team']} {g['home_score']}")
        w("")
    w("## Final seeds (computed with the NFL tiebreakers)" if not o["games_remaining"] else
      "## Seeds if the season ended today (computed with the NFL tiebreakers)")
    w("")
    for c, s in o["seeds_if_season_ended_now"].items():
        w(f"- {c}: " + ", ".join(f"{i + 1}. {t}" for i, t in enumerate(s)))
    w("")
    w("## Remaining games")
    w("")
    w("| Week | Date | Away | Home | Posted spread (home) | Source of probability | Home win | Away win |")
    w("|---|---|---|---|---|---|---|---|")
    for g in o["remaining_games"]:
        sl = "" if g["spread_line"] is None else g["spread_line"]
        w(f"| {g['week']} | {g['gameday']} | {g['away_team']} | {g['home_team']} | {sl} | {g['prob_source']} | "
          f"{pct(g['home_win_prob'])} | {pct(g['away_win_prob'])} |")
    w("")
    w("Tie probability per regular-season game is fixed at "
      f"{o['params']['p_tie']:.2%} (share of regular-season games that ended tied, 2017-2025).")
    w("")
    w("## Checks run on this data")
    w("")
    ch = o["checks"]
    w(f"- Records computed from the schedule vs nflverse standings.csv: "
      f"{'no mismatches' if ch['standings_mismatches'] == [] else ch['standings_mismatches']}"
      f"{'' if not ch['standings_check_error'] else ' (' + ch['standings_check_error'] + ')'}.")
    w(f"- Playoff probabilities sum per conference (should be 7): {ch['playoff_prob_sum_by_conference(expect 7)']}.")
    w(f"- Championship probabilities sum (should be 1): {ch['champion_prob_sum(expect 1)']}.")
    w(f"- Fetch steps not completed: {[f['step'] + ': ' + f['status'] for f in ch['fetch_failures']] or 'none'}.")
    w("")
    av = o["availability"]
    w("## Quarterback availability (applied to games without a posted line, and to the playoffs)")
    w("")
    w(f"Status: Sleeper snapshot of {av['sleeper_snapshot_utc']} UTC ([source]({src['sleeper_players']['url']})) and the official "
      f"week {av['week']} injury report. Points are added to the team's rating. A quarterback's value is his expected points added per play, "
      "through this week, above a replacement-level quarterback. Teams whose largest adjustment is under half a point are left out.")
    w("")
    w("| Team | Expected starter | Designation | Usual starter, if different | Next week (points) | Super Bowl week (points) |")
    w("|---|---|---|---|---|---|")
    for r in av["teams"]:
        v = list(r["points_by_week"].values())
        if not v or (max(map(abs, v)) < 0.5 and not r["starter_designation"]):
            continue
        des = f"{r['starter_designation']} ({r['starter_body_part']})" if r["starter_designation"] else ""
        usual = "" if r["usual_starter_status"] == "same" else f"{r['usual_starter']} ({r['usual_starter_status']})"
        w(f"| {r['team']} | {r['expected_starter']} | {des} | {usual} | {v[min(1, len(v) - 1)]:+.1f} | {v[-1]:+.1f} |")
    w("")
    w("Effect on the odds (same simulated seasons with and without the adjustment):")
    w("")
    w("| Team | Playoffs without | Playoffs with | Title without | Title with |")
    w("|---|---|---|---|---|")
    for x in sorted(o["teams"], key=lambda x: -max(abs(x["p_playoffs"] - x["p_playoffs_no_adj"]), abs(x["p_champion"] - x["p_champion_no_adj"])))[:8]:
        w(f"| {x['team']} | {pct(x['p_playoffs_no_adj'])} | {pct(x['p_playoffs'])} | {pct(x['p_champion_no_adj'])} | {pct(x['p_champion'])} |")
    w("")
    w("## Regular players missing (listed only)")
    w("")
    w("Players out or on a reserve list who play at least half of their unit's snaps when active, for teams still in the race.")
    w("")
    for x in o["teams"]:
        r = next(r for r in av["teams"] if r["team"] == x["team"])
        if x["p_playoffs"] > 0 and r["missing_regulars"]:
            w(f"- {x['team']}: " + ", ".join(f"{q['player']} ({q['status']})" for q in r["missing_regulars"]))
    w("")
    w("## Stadium and kickoff weather (listed only)")
    w("")
    w("Forecast: NOAA National Blend of Models, at the station and forecast hour shown. Precipitation is the chance over the 6- or 12-hour period that covers kickoff.")
    w("")
    w("| Week | Game | Stadium | Roof | Temp (F) | Wind (mph) | Precipitation | Station, forecast hour (UTC) |")
    w("|---|---|---|---|---|---|---|---|")
    for g in o["remaining_games"]:
        if g["kickoff_temp_f"] is None:
            cells = f"{g['no_forecast_reason'] or 'not loaded'} | | |"
        else:
            pp = "" if g["precip_prob"] is None else f"{g['precip_prob']:.0f}%"
            cells = f"{g['kickoff_temp_f']:.0f} | {g['wind_mph']:.0f} | {pp} | {g['station']}, {g['valid_utc'][:16]}"
        w(f"| {g['week']} | {g['away_team']} at {g['home_team']} | {g['stadium']} | {g['roof'] or 'retractable, not announced'} | {cells} |")
    w("")
    w("## How each input was tested")
    w("")
    w("Held-out test on past seasons: each season is predicted with settings fitted on the others. Lower log loss is better.")
    w("")
    w("| Input | Seasons | Log loss without | Log loss with | Seasons better | Gain ÷ its standard error | Used |")
    w("|---|---|---|---|---|---|---|")
    for n, r in o["input_tests"].items():
        w(f"| {n} | {r['first']}-{r['last']} | {r['log_loss_base']:.4f} | {r['log_loss_new']:.4f} | {r['seasons_better']} of {r['seasons']} | "
          f"{r['z']:+.1f} | {'Yes' if n == 'Starting quarterback' else 'No'} |")
    w("")
    w("The standard set in advance was a gain in most seasons of at least twice its standard error. The quarterback input falls short of it "
      "and is used because player availability was requested as an input. Betting lines are used directly for every game that has one.")
    w("")
    w("## Method")
    w("")
    p = o["params"]
    w(f"1. Team ratings: two ridge regressions over this season's games (playoffs included once played), one on final margins and one on posted "
      f"point spreads (played games and posted upcoming games). The blend is {p['market_weight']:.0%} spreads, "
      f"recency half-life {p['half_life_weeks']} weeks, shrinkage {p['ridge']}. Home field from the same fit: "
      f"{o['home_field_points']} points.")
    w(f"2. Game probabilities: a game with a posted spread uses it; other games use the rating difference plus the quarterback adjustment. "
      f"Margin error sd {p['sigma']} points (sd of margin minus closing spread, 2017-2025); each simulated season "
      f"also draws a team-strength error with sd {p['tau']} points.")
    w(f"3. Standings and seeds follow the [NFL tiebreaking procedures]({NFL_TB}) through strength of schedule; "
      "the points-based steps are not simulated, so ties that reach them are decided by a random draw.")
    w("4. Playoffs: seven teams per conference, division winners seeded 1-4, the No. 1 seed has a bye, reseeding after "
      "the wild-card round, the higher seed hosts, the Super Bowl is treated as neutral. Playoff games already played keep their real result; "
      "a scheduled one uses its posted spread when it has one.")
    if bt:
        b = bt["best"]
        s = bt.get("simulation_summary", {})
        w(f"5. Backtest (week-13 snapshot, regular seasons {bt['season_simulation'][0]['season']}-"
          f"{bt['season_simulation'][-1]['season']}): game log loss {b['log_loss']:.3f} on {b['games']} games vs "
          f"0.693 for a coin flip. Playoff-qualification Brier score {s.get('model_playoff_brier', float('nan')):.4f} "
          f"vs {s.get('coin_flip_playoff_brier', float('nan')):.4f} for current standings plus coin-flip games "
          f"(model better in {s.get('seasons_model_better')} of {s.get('seasons')} seasons).")
    w("")
    w("## Patterns (descriptive, not model inputs)")
    w("")
    w(f"Home regular-season games {pat['seasons']} ({pat['games']} games, neutral sites excluded). "
      "Rates with 95% Wilson intervals; an interval that includes 50% is not evidence of an edge.")
    w("")
    w("| Split | Group | Home win | Home cover | Over |")
    w("|---|---|---|---|---|")
    for split, groups in pat["splits"].items():
        for gname, m in groups.items():
            cell = lambda x: f"{x['rate']:.1%} (n={x['n']}, {x['ci95'][0]:.1%}-{x['ci95'][1]:.1%})" if x["n"] else "n/a"
            w(f"| {split} | {gname} | {cell(m['home_win'])} | {cell(m['home_cover'])} | {cell(m['over'])} |")
    w("")
    w("Head coaches this season (from the schedule file's coach columns):")
    w("")
    w(", ".join(f"{c['team']} {c['coach']} ({c['wins']}-{c['losses']}-{c['ties']})"
                for c in pat["current_season_coach_records"]) + ".")
    w("")
    w("## Sources")
    w("")
    for s in o["sources"]:
        w(f"- {s['source_name']}: [{s['url']}]({s['url']}), fetched {s['fetched_at']} UTC, "
          f"{s['row_count']} rows, sha256 {s['sha256'][:16]}")
    w(f"- NFL tiebreaking procedures: [{NFL_TB}]({NFL_TB})")
    open(os.path.join(a.reports, "report.md"), "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
