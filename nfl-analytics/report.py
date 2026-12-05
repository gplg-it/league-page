"""Write reports/report.md from odds.json, patterns.json and backtest_results.json.

Usage: python3 report.py --reports reports/
"""
import argparse
import json
import os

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
      f"{o['games_remaining']} remaining (current week {o['current_week']}). {o['n_sims']:,} simulated seasons. "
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
    w("## Seeds if the season ended today (computed with the NFL tiebreakers)")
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
    w("Tie probability per game is fixed at "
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
    w("## Flags for review (not applied to the odds)")
    w("")
    q = o["starting_qb_injury_flags"]
    w(f"Starting quarterbacks (Sleeper depth chart order 1) with an injury designation in the Sleeper snapshot "
      f"of {q['sleeper_snapshot_utc']} UTC ([source]({src['sleeper_players']['url']})):")
    w("")
    for r in q["rows"] or [{"team": "none", "qb": "", "sleeper_status": "", "body_part": ""}]:
        w(f"- {r['team']}: {r['qb']} {r['sleeper_status']} ({r['body_part']})")
    w("")
    w("These designations reach the odds only through the posted line for the current week. "
      "Later weeks use team ratings, which do not adjust for injuries.")
    w("")
    gaps = o["lookahead_lines_vs_model (lines posted but NOT used by the model)"]
    if gaps:
        w("Posted lines for later weeks that differ most from the model's margin (the model does not use these lines):")
        w("")
        w("| Game | Posted home spread | Model home margin | Gap (points) |")
        w("|---|---|---|---|")
        for x in gaps[:8]:
            w(f"| {x['game_id']} | {x['posted_line']} | {x['model_margin']} | {x['gap_points']} |")
        w("")
    w("## Method")
    w("")
    p = o["params"]
    w(f"1. Team ratings: two ridge regressions over this season's games, one on final margins and one on posted "
      f"point spreads (played games and the current week). The blend is {p['market_weight']:.0%} spreads, "
      f"recency half-life {p['half_life_weeks']} weeks, shrinkage {p['ridge']}. Home field from the same fit: "
      f"{o['home_field_points']} points.")
    w(f"2. Game probabilities: current-week games use the posted spread itself; later games use the rating difference. "
      f"Margin error sd {p['sigma']} points (sd of margin minus closing spread, 2017-2025); each simulated season "
      f"also draws a team-strength error with sd {p['tau']} points.")
    w(f"3. Standings and seeds follow the [NFL tiebreaking procedures]({NFL_TB}) through strength of schedule; "
      "the points-based steps are not simulated, so ties that reach them are decided by a random draw.")
    w("4. Playoffs: seven teams per conference, division winners seeded 1-4, the No. 1 seed has a bye, reseeding after "
      "the wild-card round, the higher seed hosts, the Super Bowl is treated as neutral.")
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
