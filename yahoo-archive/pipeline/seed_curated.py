#!/usr/bin/env python3
"""
Write the three curated tables of the Yahoo archive: coverage (the API-vs-pages
audit matrix), attested_facts (statements by league members) and the manual
audit findings (F-###) in audit_findings.

    python3 yahoo-archive/pipeline/seed_curated.py          # only creates missing files
    python3 yahoo-archive/pipeline/seed_curated.py --force  # rewrites them from this file

After the first release these CSVs are edited directly (by people or agents);
this script is the rel. 1.01 baseline. build_db.py adds the automatic findings
(A-###) and the captured_rows counts on every run.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CSV_DIR, write_csv  # noqa: E402

TODAY = "2026-11-30"

# data_class, api_resource, api_availability, page_location, page_availability, supplemental, gap
COVERAGE = [
    ("league settings (playoffs, waivers, trade deadline, keepers, FAAB)", "league/{league_key}/settings",
     "documented", "/{season}/f1/{league_id}/settings", "to verify", 0,
     "Not captured for any season. The site showed assumed values; withheld in rel. 1.01 until captured."),
    ("scoring rules (points per stat)", "league/{league_key}/settings -> stat_modifiers; game/{game_key}/stat_categories",
     "documented", "/{season}/f1/{league_id}/settings", "to verify", 0,
     "Not captured. Assumed standard/half-PPR eras on the site have no source."),
    ("roster slots (lineup format)", "league/{league_key}/settings -> roster_positions",
     "documented", "/{season}/f1/{league_id}/settings", "to verify", 0, "Not captured."),
    ("teams and managers (team name, nickname, moves, trades)", "league/{league_key}/teams",
     "documented", "/{season}/f1/{league_id}/teams", "captured", 0,
     "Captured from pages. Waiver priority, FAAB balance, logos and the commissioner flag come only from the API run."),
    ("commissioner of each season", "league/{league_key}/teams -> managers.is_commissioner",
     "expected", "/{season}/f1/{league_id}/teams (role label beside the nickname)", "seen in prior scrape", 0,
     "The page parser stripped the role label, so no season records its commissioner yet."),
    ("final standings (rank, W-L-T, PF, PA, streak)", "league/{league_key}/standings",
     "documented", "/{season}/f1/{league_id}?lhst=stand", "captured", 0,
     "Captured for 2012-2023. Regular-season playoff seed for non-bracket ordering comes from the API."),
    ("regular-season weekly scores", "league/{league_key}/scoreboard;week={w}",
     "documented", "/{season}/f1/{league_id}/{team_id}/schedule", "captured", 0,
     "2018 week 10 and 2022 week 10 are missing from the page capture; projected points are API-only."),
    ("playoff and placement games", "league/{league_key}/scoreboard;week={w} (is_playoffs, is_consolation)",
     "documented", "/{season}/f1/{league_id} (bracket)", "captured", 0,
     "Championship bracket and 3rd/5th place games captured; lower consolation games are not."),
    ("draft results (order, player, auction cost)", "league/{league_key}/draftresults",
     "documented", "/{season}/f1/{league_id}/draftresults", "captured", 0,
     "Player names captured; Yahoo player keys and costs come from the API."),
    ("weekly lineups (starters, bench, slot) with player points", "team/{team_key}/roster;week={w}/players/stats;type=week;week={w}",
     "documented", "/{season}/f1/{league_id}/{team_id}/team?week={w}", "to verify", 0,
     "Not captured. About 2,450 API requests for 12 seasons."),
    ("player weekly stat lines", "player/{player_key}/stats;type=week;week={w}",
     "documented", "player pages", "to verify", 0, "Not captured; included in the lineup requests above."),
    ("adds, drops, waiver claims, FAAB bids, commissioner moves", "league/{league_key}/transactions (types add, drop, commish)",
     "documented", "/{season}/f1/{league_id}/transactions", "to verify", 0, "Not captured."),
    ("completed trades (teams, players, note, status)", "league/{league_key}/transactions;types=trade",
     "documented", "/{season}/f1/{league_id}/transactions?transactionsfilter=trade", "to verify", 0, "Not captured."),
    ("trade offers never executed (proposed, rejected, cancelled)", "team/{team_key}/transactions;types=pending_trade (signed-in team, while pending)",
     "not available", "none known", "to verify", 1,
     "Expected to be unrecoverable for past seasons; confirm on the first API run and in the browser."),
    ("record book", "none", "not available", "/{season}/f1/{league_id}/recordbook", "captured", 1,
     "Captured; 10 rows have a misparsed section heading."),
    ("matchup recaps and previews written by Yahoo", "none", "not available",
     "/{season}/f1/{league_id}/matchup?week={w}&mid1=..", "to verify", 1, "Not captured; availability for archived seasons unknown."),
    ("league message board, notes, smack talk", "none", "not available", "/{season}/f1/{league_id} (league home)", "to verify", 1,
     "Not captured; availability for archived seasons unknown."),
    ("team logos", "league/{league_key}/teams -> team_logos", "documented", "team pages", "to verify", 0, "Not captured."),
    ("cross-season manager identity", "league/{league_key}/teams -> managers.guid", "expected",
     "/{season}/f1/{league_id}/teams (email)", "captured", 0,
     "Pages matched by email (never stored). The API run records a hashed guid to confirm each link."),
    ("NFL week dates", "game/{game_key}/game_weeks", "documented", "none", "to verify", 0, "Not captured; low priority."),
]

ATTESTED = [
    ("AF-001", "commissioner",
     "The commissioner was Ramez Khzam, until the final year I took over.",
     "Armand (commissioner)", TODAY, "open",
     "No season's commissioner is captured yet (see coverage: commissioner of each season). m10 (Ramez) named his team "
     "'The Commish' in 2012 and 2014-2021, which suggests the role but does not document it. The final Yahoo year is 2023 in the captured history."),
    ("AF-002", "seasons",
     "From 2012 until about 2021, The League was played on Yahoo.",
     "Armand (commissioner)", TODAY, "partly supported",
     "seasons.csv: Yahoo seasons 2012-2023 captured (12 seasons, league ids per season). Sleeper league 'The League 2.0' begins 2024 "
     "(src/lib/utils/leagueInfo.js; the-league README). 2022 and 2023 were also on Yahoo."),
    ("AF-003", "league name", "The league was named 'The League'.", "Armand (commissioner)", TODAY, "supported",
     "Every captured season was selected from the Yahoo history list by the name 'The League' (pipeline/page_capture/scrape-yahoo-history.py)."),
    ("AF-004", "membership",
     "Chico (Cicco's brother) played one season and micksitupp (Mickey) took his spot.",
     "commissioner, as recorded in commit 6c77b87 (2026-11-26)", "2026-11-26", "partly supported",
     "managers.csv: Chico (m15) played only 2012. The next newcomer was Mina (m01) in 2013; Michael (m05, micksitupp) first played 2014, "
     "after Adam's last season (2013). 'One season' is supported; 'Mickey took his spot' is not shown by the timing."),
    ("AF-005", "membership", "minafarag (Mina) took Adam Hersh's spot.",
     "commissioner, as recorded in commit 6c77b87 (2026-11-26)", "2026-11-26", "contradicted",
     "managers.csv: Mina (m01) joined in 2013 while Adam (m13) still played (2012-2013). By timing Mina filled Chico's place and Michael filled Adam's."),
    ("AF-006", "membership",
     "Adam Hersh and Chico both played only 2011; Mina took Adam's spot and Mickey took Chico's from 2012.",
     "commit f2f5373 (2026-11-28), described as per the commissioner; the 2011 year was an inference by an earlier session (commit 6c77b87 code comment)",
     "2026-11-28", "contradicted",
     "No 2011 season of The League exists in the Yahoo history captured; Adam played 2012-2013 and Chico 2012 (standings.csv). Corrected in rel. 1.01."),
]

FINDINGS = [
    ("F-001", "high", "site", "Yahoo era years",
     "The site treated the Yahoo era as 2011-2023 (yahooHistoricalData.js, weeklyRoastEngine.js FIRST_SEASON = 2011).",
     "seasons.csv (first season 2012); attested_facts AF-002, AF-006",
     "Start the Yahoo era at the first captured season.", "fixed", "rel. 1.01: seasons come from the archive; FIRST_SEASON derives from it."),
    ("F-002", "high", "site", "Yahoo membership by season",
     "Site listed Adam Hersh and Chico in 2011 only and Mina and Mickey from 2012.",
     "managers.csv, standings.csv; attested_facts AF-004 to AF-006",
     "Use the captured membership: Adam 2012-2013, Chico 2012, Mina 2013-2023, Michael 2014-2023.", "fixed",
     "rel. 1.01: yahooManagersByYear is built from standings.csv. Who 'took whose spot' stays a commissioner question (AF-004, AF-005)."),
    ("F-003", "high", "site", "Yahoo results missing on the site",
     "yahooSeasonStandings and yahooMatchups were empty, and the Roast Report said 'results not imported yet', although 12 seasons of standings and weekly scores existed in gplg-it/the-league.",
     "src/lib/utils/helperFunctions/yahooHistoricalData.js at 636f7fb; the-league src/lib/data/yahooHistory.json",
     "Load standings and regular-season games from the archive.", "fixed", "rel. 1.01: 144 standings rows and 1,026 games feed analytics."),
    ("F-004", "high", "site", "Yahoo scoring and league settings",
     "Rules Evolution showed Yahoo scoring (standard to 2016, half-PPR after), trade deadlines, waiver type and playoff weeks that no document supports.",
     "yahooHistoricalData.js getYahooScoringSettings / getYahooLeagueSettings at 636f7fb",
     "Show only what the archive supports; capture settings with the API run.", "fixed",
     "rel. 1.01: scoring and roster slots are withheld (shown as not yet verified) until scoring_rules and roster_positions have API rows; "
     "playoff week, playoff teams and regular-season weeks now come from the captured brackets and standings."),
    ("F-005", "medium", "data", "Missing regular-season weeks",
     "2018 week 10 and 2022 week 10 games are absent from the page capture; standings for those seasons still come from the standings page.",
     "matchups.csv; automatic check A-series", "Fill from the API scoreboard for those weeks.", "open", ""),
    ("F-006", "medium", "data", "Record book parsing",
     "10 record-book rows carry a team name as their section heading (e.g. 2012 'Current Streak' under 'Big Dog Hersh').",
     "record_book.csv parse_flag", "Re-parse the raw record-book pages, or correct by hand from the browser.", "open", ""),
    ("F-007", "low", "data", "Commissioner per season",
     "The page parser removed the 'Commissioner' label beside a nickname, so no season records who was commissioner.",
     "pipeline/page_capture/parse-yahoo-pages.py clean_manager()", "Take is_commissioner from the API teams call (or re-parse the raw Teams pages).",
     "open", "Bears on AF-001."),
    ("F-008", "info", "content", "Offensive team names",
     "Some historical team names contain slurs or profanity (e.g. Daniel's 2012-2015 team name). They now appear on the public site's history views.",
     "teams.csv, standings.csv", "Commissioner to decide: show verbatim, mask on the site only, or keep in the archive and hide.",
     "needs_commissioner", ""),
    ("F-009", "medium", "pipeline", "Two site repositories",
     "gplg-it/the-league (private; History page, login wall, group chat, Yahoo pipeline) and gplg-it/league-page (public; active since September) "
     "both deploy a worker named 'sleeper-league'. Which one Cloudflare builds could not be checked in this session.",
     "both wrangler.jsonc files", "Confirm the live build source in Cloudflare; retire or merge the other repository.", "needs_commissioner", ""),
    ("F-010", "medium", "content", "Public repository",
     "gplg-it/league-page is public. The archive adds managers' first names, Yahoo nicknames (one includes a surname) and Sleeper user ids.",
     "managers.csv, teams.csv", "Commissioner to confirm this is acceptable or make the repository private.", "needs_commissioner", ""),
    ("F-011", "info", "data", "Unexecuted trade offers",
     "Rejected, expired and withdrawn offers are expected to be unrecoverable: the API returns pending trades only for the signed-in team.",
     "coverage.csv", "Confirm on the first API run; check the group chat archive (the-league) for offers discussed there.", "open", ""),
]


def main():
    force = "--force" in sys.argv
    wrote = []
    if force or not os.path.exists(os.path.join(CSV_DIR, "coverage.csv")):
        write_csv("coverage", [dict(zip(("data_class", "api_resource", "api_availability", "page_location", "page_availability",
                                          "supplemental", "gap"), c)) for c in COVERAGE])
        wrote.append("coverage")
    if force or not os.path.exists(os.path.join(CSV_DIR, "attested_facts.csv")):
        rows = []
        for f in ATTESTED:
            r = dict(zip(("fact_id", "subject", "statement", "stated_by", "stated_on", "corroboration", "corroborating_ref"), f))
            r.update({"source_tier": "attested", "supplemental": 1, "source_ref": f"attested:{f[3]}", "captured_at": TODAY,
                      "verification": "conflict" if f[5] == "contradicted" else "reconciled" if f[5] == "supported" else "unverified"})
            rows.append(r)
        write_csv("attested_facts", rows)
        wrote.append("attested_facts")
    if force or not os.path.exists(os.path.join(CSV_DIR, "audit_findings.csv")):
        write_csv("audit_findings", [dict(zip(("finding_id", "severity", "area", "subject", "observed", "evidence",
                                                "recommended_action", "status", "resolution"), f)) for f in FINDINGS])
        wrote.append("audit_findings")
    print("wrote:", wrote or "nothing (files exist; use --force)")


if __name__ == "__main__":
    main()
