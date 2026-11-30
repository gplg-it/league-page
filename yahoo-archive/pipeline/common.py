"""
Shared definitions for The League's Yahoo archive (rel. 1.01).

TABLES is the single source of truth for every CSV file, the SQLite/D1 schema
(schema/schema.sql is generated from it by build_db.py) and the agent manifest
(mapping/manifest.json). Change a table here, then rerun build_db.py.

Every row of every table carries the same five provenance columns:

  source_tier   api      Yahoo Fantasy Sports API v2 (authoritative once captured)
                page     Yahoo league web pages, captured with a signed-in browser
                derived  computed by this pipeline from other rows (formula in source_ref)
                attested a statement by a league member, not yet tied to a document
  supplemental  1 when the data class is NOT available from the API (page-only),
                0 when the API can supply it (a page row is then provisional)
  source_ref    where the value came from: API URI, page file + JSON path, or formula
  captured_at   ISO date the value was captured
  verification  unverified | reconciled | api_confirmed | conflict | rejected
"""
import csv
import os

ARCHIVE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_DIR = os.path.join(ARCHIVE, "data", "csv")
RAW_DIR = os.path.join(ARCHIVE, "data", "raw")
SOURCE_DIR = os.path.join(ARCHIVE, "data", "source")
DB_PATH = os.path.join(ARCHIVE, "data", "yahoo_archive.sqlite")
REPO = os.path.dirname(ARCHIVE)
SITE_JSON = os.path.join(REPO, "src", "lib", "data", "yahooArchive.json")

RELEASE = "rel. 1.01"
FIRST_YAHOO_SEASON = 2012
LAST_YAHOO_SEASON = 2023

TIERS = ("api", "page", "derived", "attested")
VERIFICATION = ("unverified", "reconciled", "api_confirmed", "conflict", "rejected")

PROVENANCE = [
    ("source_tier", "TEXT NOT NULL", "api | page | derived | attested"),
    ("supplemental", "INTEGER NOT NULL", "1 = page-only data class (not obtainable from the Yahoo API)"),
    ("source_ref", "TEXT NOT NULL", "API URI, page file and JSON path, or derivation formula"),
    ("captured_at", "TEXT NOT NULL", "ISO date the value was captured"),
    ("verification", "TEXT NOT NULL", "unverified | reconciled | api_confirmed | conflict | rejected"),
]

# name -> {key: primary-key columns, cols: [(name, sqltype, description)], doc, api, page, site}
TABLES = {
    "sources": {
        "doc": "Registry of every source the archive draws on.",
        "key": ["source_id"],
        "cols": [
            ("source_id", "TEXT", "short id used in source_ref prefixes"),
            ("tier", "TEXT", "api | page | derived | attested"),
            ("description", "TEXT", "what the source is"),
            ("location", "TEXT", "repo path, URL pattern or conversation"),
            ("snapshot", "TEXT", "commit, file hash or date of the snapshot used"),
        ],
        "provenance": False,
    },
    "seasons": {
        "doc": "One row per Yahoo season of The League.",
        "key": ["season"],
        "cols": [
            ("season", "INTEGER", "NFL season year"),
            ("yahoo_league_id", "TEXT", "Yahoo league id for that season"),
            ("league_url", "TEXT", "Yahoo league URL"),
            ("game_key", "TEXT", "Yahoo NFL game key for the season (API)"),
            ("league_key", "TEXT", "Yahoo league key game_key.l.league_id (API)"),
            ("league_name", "TEXT", "league name as Yahoo reports it"),
            ("num_teams", "INTEGER", "teams in the league"),
            ("regular_season_weeks", "INTEGER", "regular-season weeks played"),
            ("playoff_start_week", "INTEGER", "first playoff week"),
            ("playoff_teams", "INTEGER", "teams that qualified for the playoffs"),
            ("champion_manager_key", "TEXT", "manager_key of the champion"),
            ("runner_up_manager_key", "TEXT", "manager_key of the runner-up"),
            ("third_place_manager_key", "TEXT", "manager_key of third place"),
            ("commissioner_manager_key", "TEXT", "manager_key of the commissioner (API/page)"),
        ],
    },
    "managers": {
        "doc": "One row per person who managed a team in the Yahoo era. manager_key is stable across seasons.",
        "key": ["manager_key"],
        "cols": [
            ("manager_key", "TEXT", "stable key m01..m15 assigned by the page parser (email-matched, emails never stored)"),
            ("display_name", "TEXT", "latest Yahoo nickname"),
            ("yahoo_nicknames", "TEXT", "every Yahoo nickname seen, pipe-separated"),
            ("sleeper_user_id", "TEXT", "Sleeper user id when the person also plays on Sleeper"),
            ("sleeper_username", "TEXT", "Sleeper username (from src/lib/utils/leagueInfo.js)"),
            ("site_manager_id", "TEXT", "managerID the site uses: Sleeper id, or yahoo_* for former managers"),
            ("first_season", "INTEGER", "first Yahoo season"),
            ("last_season", "INTEGER", "last Yahoo season"),
            ("seasons_played", "INTEGER", "number of Yahoo seasons"),
        ],
    },
    "teams": {
        "doc": "One row per manager per season: the team name and season activity counts.",
        "key": ["season", "manager_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("manager_key", "TEXT", ""),
            ("yahoo_team_id", "INTEGER", "team number within the Yahoo league (API)"),
            ("team_key", "TEXT", "Yahoo team key (API)"),
            ("team_name", "TEXT", "team name that season"),
            ("yahoo_nickname", "TEXT", "manager nickname shown that season"),
            ("moves", "INTEGER", "season add/drop moves"),
            ("trades", "INTEGER", "season trades"),
            ("waiver_priority", "INTEGER", "final waiver priority (API)"),
            ("faab_balance", "REAL", "remaining FAAB, if the league used it (API)"),
            ("logo_url", "TEXT", "team logo URL (API)"),
        ],
    },
    "standings": {
        "doc": "Final season standings. final_rank is Yahoo's final rank (playoff results applied).",
        "key": ["season", "manager_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("manager_key", "TEXT", ""),
            ("team_name", "TEXT", ""),
            ("final_rank", "INTEGER", "Yahoo final rank"),
            ("playoff_seed", "INTEGER", "playoff seed (bracket or API)"),
            ("wins", "INTEGER", "regular-season wins"),
            ("losses", "INTEGER", ""),
            ("ties", "INTEGER", ""),
            ("points_for", "REAL", "regular-season points for"),
            ("points_against", "REAL", "regular-season points against"),
            ("streak", "TEXT", "streak at season end, e.g. W-3"),
            ("made_playoffs", "INTEGER", "1 if in the playoff bracket"),
        ],
    },
    "matchups": {
        "doc": "Every head-to-head game: regular season (from team schedules) and playoffs (from the bracket).",
        "key": ["season", "week", "team_a_manager_key", "team_b_manager_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("week", "INTEGER", ""),
            ("game_type", "TEXT", "regular | playoff | placement"),
            ("round", "TEXT", "Quarterfinal, Semifinal, Final, 3rd Place Game, 5th Place Game; blank for regular season"),
            ("team_a_manager_key", "TEXT", ""),
            ("team_a_name", "TEXT", ""),
            ("team_a_seed", "INTEGER", "playoff seed (playoff games only)"),
            ("team_a_points", "REAL", ""),
            ("team_a_projected", "REAL", "projected points (API)"),
            ("team_b_manager_key", "TEXT", ""),
            ("team_b_name", "TEXT", ""),
            ("team_b_seed", "INTEGER", ""),
            ("team_b_points", "REAL", ""),
            ("team_b_projected", "REAL", "projected points (API)"),
            ("winner_manager_key", "TEXT", "blank on a tie"),
        ],
    },
    "draft_picks": {
        "doc": "Every draft pick.",
        "key": ["season", "overall_pick"],
        "cols": [
            ("season", "INTEGER", ""),
            ("round", "INTEGER", ""),
            ("pick_in_round", "INTEGER", ""),
            ("overall_pick", "INTEGER", "derived: (round-1)*num_teams + pick_in_round"),
            ("manager_key", "TEXT", ""),
            ("team_name", "TEXT", ""),
            ("player_name", "TEXT", ""),
            ("player_key", "TEXT", "Yahoo player key (API)"),
            ("cost", "REAL", "auction cost, if any (API)"),
        ],
    },
    "record_book": {
        "doc": "Yahoo's per-season record book page. Page-only (supplemental).",
        "key": ["season", "row_no"],
        "cols": [
            ("season", "INTEGER", ""),
            ("row_no", "INTEGER", "order on the page"),
            ("category", "TEXT", "section heading as parsed"),
            ("record", "TEXT", "record name"),
            ("holder", "TEXT", "holder text as shown (team or matchup)"),
            ("holder_manager_key", "TEXT", "resolved manager_key when the holder is one team"),
            ("value", "TEXT", "value as shown"),
            ("parse_flag", "TEXT", "blank, or why the row is suspect"),
        ],
    },
    "league_settings": {
        "doc": "Every league setting, as key/value pairs (API league settings).",
        "key": ["season", "setting_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("setting_key", "TEXT", "Yahoo setting name, e.g. trade_end_date, waiver_type, uses_faab"),
            ("setting_value", "TEXT", ""),
        ],
    },
    "scoring_rules": {
        "doc": "Scoring: points per stat category (API league settings stat_modifiers).",
        "key": ["season", "stat_id"],
        "cols": [
            ("season", "INTEGER", ""),
            ("stat_id", "INTEGER", "Yahoo stat id"),
            ("stat_name", "TEXT", ""),
            ("display_name", "TEXT", ""),
            ("points", "REAL", "points per unit"),
            ("bonuses", "TEXT", "JSON list of bonus thresholds, if any"),
        ],
    },
    "roster_positions": {
        "doc": "Lineup slots (API league settings roster_positions).",
        "key": ["season", "position"],
        "cols": [
            ("season", "INTEGER", ""),
            ("position", "TEXT", "QB, RB, WR, TE, W/R/T, K, DEF, BN, IR ..."),
            ("count", "INTEGER", ""),
            ("is_starting", "INTEGER", "1 for a starting slot"),
        ],
    },
    "weekly_lineups": {
        "doc": "Every rostered player per team per week, with the slot used and the points scored (API).",
        "key": ["season", "week", "manager_key", "player_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("week", "INTEGER", ""),
            ("manager_key", "TEXT", ""),
            ("player_key", "TEXT", ""),
            ("player_name", "TEXT", ""),
            ("nfl_team", "TEXT", ""),
            ("eligible_positions", "TEXT", "pipe-separated"),
            ("selected_position", "TEXT", "slot used that week (BN = bench)"),
            ("is_starter", "INTEGER", ""),
            ("points", "REAL", "fantasy points that week under league scoring"),
        ],
    },
    "transactions": {
        "doc": "Completed transactions: add, drop, add/drop, trade, commissioner moves (API).",
        "key": ["season", "transaction_key"],
        "cols": [
            ("season", "INTEGER", ""),
            ("transaction_key", "TEXT", ""),
            ("transaction_id", "INTEGER", ""),
            ("type", "TEXT", "add | drop | add/drop | trade | commish"),
            ("status", "TEXT", "successful, vetoed, ... as Yahoo reports"),
            ("timestamp", "INTEGER", "unix seconds"),
            ("trader_manager_key", "TEXT", "trades only"),
            ("tradee_manager_key", "TEXT", "trades only"),
            ("faab_bid", "REAL", ""),
            ("trade_note", "TEXT", "note attached to the trade, if returned"),
        ],
    },
    "transaction_players": {
        "doc": "Each player movement inside a transaction (API).",
        "key": ["season", "transaction_key", "player_key", "action"],
        "cols": [
            ("season", "INTEGER", ""),
            ("transaction_key", "TEXT", ""),
            ("player_key", "TEXT", ""),
            ("player_name", "TEXT", ""),
            ("action", "TEXT", "add | drop | trade"),
            ("source_type", "TEXT", "freeagents | waivers | team"),
            ("source_manager_key", "TEXT", ""),
            ("destination_type", "TEXT", "team | waivers"),
            ("destination_manager_key", "TEXT", ""),
        ],
    },
    "attested_facts": {
        "doc": "Statements by league members that no captured document yet confirms.",
        "key": ["fact_id"],
        "cols": [
            ("fact_id", "TEXT", ""),
            ("subject", "TEXT", ""),
            ("statement", "TEXT", "the statement, verbatim where possible"),
            ("stated_by", "TEXT", ""),
            ("stated_on", "TEXT", "ISO date"),
            ("corroboration", "TEXT", "supported | contradicted | partly supported | open"),
            ("corroborating_ref", "TEXT", "rows or documents that bear on it"),
        ],
    },
    "coverage": {
        "doc": "Audit matrix: for each data class, what the API offers, what only the pages offer, and what is captured.",
        "key": ["data_class"],
        "cols": [
            ("data_class", "TEXT", ""),
            ("api_resource", "TEXT", "Yahoo API v2 URI pattern"),
            ("api_availability", "TEXT", "documented | expected | not available"),
            ("page_location", "TEXT", "Yahoo page path"),
            ("page_availability", "TEXT", "captured | seen in prior scrape | to verify"),
            ("supplemental", "INTEGER", "1 = page-only"),
            ("captured_rows", "INTEGER", "rows in the archive now"),
            ("captured_tier", "TEXT", ""),
            ("gap", "TEXT", "what is still missing"),
        ],
        "provenance": False,
    },
    "audit_findings": {
        "doc": "Findings from the audit of the archive and of the published site. Agents append here.",
        "key": ["finding_id"],
        "cols": [
            ("finding_id", "TEXT", "F-### (manual) or A-### (automatic checks)"),
            ("severity", "TEXT", "high | medium | low | info"),
            ("area", "TEXT", "data | site | pipeline | content"),
            ("subject", "TEXT", ""),
            ("observed", "TEXT", ""),
            ("evidence", "TEXT", "rows, files or commits"),
            ("recommended_action", "TEXT", ""),
            ("status", "TEXT", "open | fixed | needs_commissioner | wont_fix"),
            ("resolution", "TEXT", ""),
        ],
        "provenance": False,
    },
}


def columns(table):
    t = TABLES[table]
    cols = [c[0] for c in t["cols"]]
    if t.get("provenance", True):
        cols += [c[0] for c in PROVENANCE]
    return cols


def write_csv(table, rows):
    """Write rows (dicts) to data/csv/<table>.csv in the canonical column order."""
    os.makedirs(CSV_DIR, exist_ok=True)
    cols = columns(table)
    path = os.path.join(CSV_DIR, f"{table}.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="raise")
        w.writeheader()
        for r in rows:
            w.writerow({c: ("" if r.get(c) is None else r.get(c)) for c in cols})
    return path


def replace_rows(table, ref_prefix, rows):
    """Replace only the rows this importer owns (source_ref starting with ref_prefix),
    keeping rows from every other source. A table can therefore hold one row per
    key per source: the page row and the API row sit side by side, and the
    database view v_<table> picks the best one (api > page > derived > attested)."""
    kept = [r for r in read_csv(table) if not str(r.get("source_ref", "")).startswith(ref_prefix)]
    return write_csv(table, kept + list(rows))


def primary_key(table):
    t = TABLES[table]
    return t["key"] + (["source_tier"] if t.get("provenance", True) else [])


def read_csv(table):
    path = os.path.join(CSV_DIR, f"{table}.csv")
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def prov(tier, ref, captured, supplemental=0, verification="unverified"):
    assert tier in TIERS and verification in VERIFICATION
    return {"source_tier": tier, "supplemental": supplemental, "source_ref": ref,
            "captured_at": captured, "verification": verification}
