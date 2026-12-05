# The League: Yahoo archive. Instructions for agents (rel. 1.01)

Read this whole file before you touch `yahoo-archive/`, `src/lib/data/yahooArchive.json`,
`src/lib/utils/helperFunctions/yahooHistoricalData.js` or `static/yahoo-archive/`.
The machine-readable version of the map is `yahoo-archive/mapping/manifest.json`.

## 1. What this is

The League is a 12-team redraft fantasy football league. It played on **Yahoo from 2012 to 2023**
and moved to **Sleeper in 2024** as "The League 2.0" (Sleeper league `1399924711089033216`).
This site (gplg-it/league-page, SvelteKit on Cloudflare Workers) reads the Sleeper years live
from the Sleeper API. The Yahoo years cannot be read live, so they are preserved here.

The archive stores every Yahoo fact once, with its source, and the site reads the Yahoo years
from the archive only:

```
Yahoo pages (browser)  ──► data/source/yahooHistory.page-scrape.json ──► import_page_scrape.py ─┐
Yahoo Fantasy API v2   ──► data/raw/api/ (git-ignored cache) ──────────► yahoo_api_extract.py parse ─┤
League members' statements ──────────────────────────────────────────► attested_facts.csv ─────┤
                                                                                                  ▼
                                    data/csv/*.csv  (one file per table, every tier side by side)
                                                  │ build_db.py  (reconcile, check, merge)
                                                  ▼
             data/yahoo_archive.sqlite  ·  data/d1/seed.sql (Cloudflare D1)  ·  audit_findings.csv
                                                  │ export_site_data.py
                                                  ▼
     src/lib/data/yahooArchive.json ──► yahooHistoricalData.js ──► analytics, roast, managers
     static/yahoo-archive/v1/*.json  (read-only JSON API at /yahoo-archive/v1/)
```

## 2. Ground rules

1. **No fact without a document.** Do not enter a season, score, name, setting or date that no
   captured source supports. If a value is unknown, leave it empty and say so in the UI
   ("not yet verified"). Never fill a gap with a typical or assumed value.
2. **Every row keeps its provenance**: `source_tier`, `supplemental`, `source_ref`, `captured_at`,
   `verification` (meanings in `pipeline/common.py` and the manifest).
   - `api` Yahoo Fantasy Sports API v2. Authoritative once captured.
   - `page` Yahoo league pages captured in a signed-in browser.
   - `derived` computed by the pipeline; the formula is in `source_ref`.
   - `attested` a statement by a league member that no document confirms yet.
   - `supplemental = 1` marks page-only data (the API cannot supply it: record book, recaps,
     message board). `supplemental = 0` page rows are provisional until an API row confirms them.
3. **Tiers sit side by side; nothing is overwritten.** A table may hold a page row and an API row
   for the same key. `final_<table>` in the database takes, per field, the first non-empty value
   in the order api > page > derived > attested. Conflicts are recorded, never hidden.
4. **Do not hand-edit facts in site code.** Correct the archive (CSV or importer), then run
   `build_db.py` and `export_site_data.py`. `yahooHistoricalData.js` only reshapes the export.
5. **Commissioner questions stay open.** Findings with status `needs_commissioner` (content
   choices, who "took whose spot", repository visibility) are reported, not decided.
6. **Privacy.** Never store emails or Yahoo account guids in clear text (the API parser hashes
   guids). `data/raw/` holds the OAuth token and raw responses; it is git-ignored and must stay so.
   This repository is public (finding F-010).

## 3. Files

| Path | What it is |
|---|---|
| `pipeline/common.py` | Table definitions (single source of truth), provenance helpers |
| `pipeline/import_page_scrape.py` | Page snapshot → CSV, `source_tier=page` |
| `pipeline/yahoo_api_extract.py` | Yahoo API: `auth`, `discover`, `fetch` (cached), `parse` → CSV, `source_tier=api` |
| `pipeline/page_capture/` | Browser capture scripts (Playwright) that produced the page snapshot |
| `pipeline/seed_curated.py` | Baseline for coverage, attested_facts and manual findings (rel. 1.01) |
| `pipeline/derive_missing_weeks.py` | Rebuilds a fully missing regular-season week from final standings (derived rows; only when every pairing is unique) |
| `pipeline/build_db.py` | Schema, reconciliation, automatic checks (A-###), SQLite + D1 seed, manifest |
| `pipeline/export_site_data.py` | Database → app JSON and the static JSON API |
| `pipeline/tests/` | Normalizer, parser and reconciliation tests (no network) |
| `data/csv/` | The archive tables (commit these) |
| `data/yahoo_archive.sqlite` | The database of record (rebuilt from the CSVs) |
| `audit/01_api_vs_pages_coverage.md` | What the API offers vs what only the pages offer |
| `audit/02_site_audit_rel1.01.md` | Audit of the published site against the archive |
| `mapping/manifest.json` | Tables, columns, keys, site consumers, public API paths |

Key tables: `seasons`, `managers`, `teams`, `standings`, `matchups`, `draft_picks`, `record_book`,
`league_settings`, `scoring_rules`, `roster_positions`, `weekly_lineups`, `transactions`,
`transaction_players`, `attested_facts`, `coverage`, `audit_findings`, `sources`.
Identity: `manager_key` (m01…m15) is the same person in every season; `site_manager_id` is the
id the site uses (Sleeper user id, or `yahoo_adam_hersh` / `yahoo_chico` for former managers).

## 4. Fitting in new data

### 4a. Yahoo API run (fills settings, scoring, lineups, transactions, trades, missing weeks)

Run on the commissioner's computer (the API needs his Yahoo sign-in; Claude's cloud workspace
cannot reach Yahoo):

```sh
export YAHOO_CLIENT_ID=...  YAHOO_CLIENT_SECRET=...     # Yahoo app: Fantasy Sports, Read; redirect oob
python3 yahoo-archive/pipeline/yahoo_api_extract.py auth
python3 yahoo-archive/pipeline/yahoo_api_extract.py discover
python3 yahoo-archive/pipeline/yahoo_api_extract.py fetch          # resumable, ~2,700 requests
python3 yahoo-archive/pipeline/yahoo_api_extract.py parse
python3 yahoo-archive/pipeline/derive_missing_weeks.py   # no-op once the API supplies the missing weeks
python3 yahoo-archive/pipeline/build_db.py
python3 yahoo-archive/pipeline/export_site_data.py
```

Then, as the agent:
1. Read the `build_db.py` output and every new `A-###` row in `audit_findings.csv`.
2. For each `conflict`: open both `source_ref`s, decide which is right **only from the documents**,
   and record the resolution in the finding. API values win in `final_*` automatically; if the
   page was right, the parser is wrong: fix the parser, not the data.
3. If `parse` printed unmatched team names, map them (season + team name → manager_key) by
   extending the page team names, never by guessing.
4. Check `scoring_rules`: the stat-name → site-key map in `export_site_data.py`
   (`YAHOO_TO_SITE_STAT`) is unconfirmed until real stat names are seen. Fix it to match.
5. Update `coverage.csv` gaps that the run closed; update `attested_facts.csv` corroboration
   (for example AF-001 once `seasons.commissioner_manager_key` is filled).

### 4b. Browser capture (page-only data)

`pipeline/page_capture/` holds the Playwright scripts that produced the page snapshot. They need
the commissioner's Yahoo session and the private email→key file in `data/raw/league-data/`
(kept outside git). Page-only targets still open are listed in `coverage.csv`
(`page_availability = to verify`). New page parsers must write `source_tier=page`,
`supplemental=1` for page-only classes, and a `source_ref` naming the page and field.

### 4c. Statements by league members

A member's statement goes to `attested_facts.csv` verbatim with who said it and when. It reaches
the site only after a document corroborates it (`corroboration = supported`).

## 5. Audit of the published site (run after every data change)

Goal: every Yahoo-era fact the site shows must match `final_*` in the database, and nothing
unsupported may be shown as fact. Use `/yahoo-archive-audit` in Claude Code, or follow:

1. **Build the inventory of claims.** Search the code for every place Yahoo-era or all-time
   history reaches the page: `grep -rn "yahoo\|Yahoo\|2011\|2012\|allSeasons\|careers" src`.
   At rel. 1.01 the consumers are listed in `mapping/manifest.json` (`site_consumers`), plus:
   home page text (`leagueInfo.js` homepageText), manager bios (`leagueInfo.js` managers),
   Analytics tabs (All-Time, Manager Profiles, Rules Evolution, Luck, H2H, Streaks, Close Games,
   Power Index, Scoring Trends), Roast Report history grid, Records, Rivalry, Awards, footer.
2. **Check each claim** against the database (queries below). Typical checks: season range,
   members per season, champions, W-L-T and points, title counts, playoff appearances, records
   that span eras, any year or name in hard-coded text.
3. **Adjust.** Data errors → fix the archive; display errors → fix the component; unsupported
   statements → remove them or label them "not yet verified".
4. **Log** each finding in `audit_findings.csv` (next `F-###`), with evidence and status
   (`fixed`, `open`, `needs_commissioner`, `wont_fix`).
5. **Verify**: `python3 yahoo-archive/pipeline/tests/test_normalizer.py`,
   `tests/test_parse_smoke.py`, `tests/test_reconcile.py`, `npm run build`, and look at the
   changed pages in a browser (`npm run dev`).

Useful queries (`sqlite3 yahoo-archive/data/yahoo_archive.sqlite` or Python `sqlite3`):

```sql
SELECT * FROM v_champions;                          -- champion per season
SELECT * FROM v_careers ORDER BY titles DESC;       -- Yahoo-era career totals
SELECT * FROM v_manager_seasons WHERE season = 2018;
SELECT * FROM v_open_gaps;                          -- what is still missing
SELECT * FROM audit_findings WHERE status <> 'fixed';
SELECT season, week, COUNT(*) FROM final_matchups WHERE game_type = 'regular' GROUP BY 1, 2;
```

## 6. State at rel. 1.01 (2026-11-30)

- Captured from pages: 12 seasons, 14 managers, 144 standings rows, 1,026 games (942 regular,
  84 playoff/placement), 2,160 draft picks, 322 record-book rows.
- Not captured yet (API run needed): league settings, scoring, roster slots, weekly lineups,
  transactions, trades, logos, commissioner per season, 2018 week 10, 2022 week 10.
- Open findings and commissioner questions: `audit_findings.csv` (status ≠ fixed).
