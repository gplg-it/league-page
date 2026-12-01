# 1. Yahoo data audit: API versus pages (rel. 1.01, 2026-11-30)

**Purpose.** Determine, for every class of league data, (A) what the Yahoo Fantasy Sports API
supplies, (B) what only the league's web pages supply, and (C) what the archive holds today.
The machine-readable form of this matrix is `data/csv/coverage.csv` (row counts refreshed by
`build_db.py` on every run).

**Method and limits.**
- API availability is taken from published API documentation and client-library references
  (cited below). "Documented" means a published reference names the resource. "Expected" means
  the field is widely used but was not confirmed against a live response in this session.
- Page availability is taken from the pages the earlier browser capture actually saved and parsed
  (`pipeline/page_capture/`). The live Yahoo pages could not be reviewed in this session: the
  browser connection was unavailable. Every page-only class not already captured is marked
  **to verify**.
- Nothing in this audit was fetched from the live API. The extractor is built and tested against
  documented response shapes (`pipeline/tests/`); its first live run is the confirmation step.

## A. Coverage matrix

| # | Data class | API resource | API | Page source | Page | Captured now |
|---|---|---|---|---|---|---|
| 1 | League settings (playoffs, waivers, trade deadline) | `league/{key}/settings` | documented | `/settings` | to verify | none |
| 2 | Scoring rules | `league/{key}/settings` (stat_modifiers); `game/{key}/stat_categories` | documented | `/settings` | to verify | none |
| 3 | Roster slots | `league/{key}/settings` (roster_positions) | documented | `/settings` | to verify | none |
| 4 | Teams, nicknames, moves, trades | `league/{key}/teams` | documented | `/teams` | captured | 144 team-seasons (page) |
| 5 | Waiver priority, FAAB, logos | `league/{key}/teams` | documented | team pages | to verify | none |
| 6 | Commissioner per season | `teams` → managers.is_commissioner | expected | `/teams` role label | seen, discarded by parser | none |
| 7 | Final standings | `league/{key}/standings` | documented | `?lhst=stand` | captured | 144 rows (page) |
| 8 | Regular-season weekly scores | `league/{key}/scoreboard;week={w}` | documented | team schedules | captured | 942 games; 2018 wk 10 and 2022 wk 10 missing |
| 9 | Projected points | `scoreboard` team_projected_points | expected | matchup page | to verify | none |
| 10 | Playoff and placement games | `scoreboard` is_playoffs / is_consolation | documented | league home bracket | captured | 84 games (QF, SF, Final, 3rd, 5th) |
| 11 | Draft results | `league/{key}/draftresults` | documented | `/draftresults` | captured | 2,160 picks (names; no player keys) |
| 12 | Weekly lineups with player points | `team/{key}/roster;week={w}/players/stats;type=week;week={w}` | documented | team page by week | to verify | none |
| 13 | Adds, drops, waivers, commissioner moves | `league/{key}/transactions` (add, drop, commish) | documented | `/transactions` | to verify | none |
| 14 | Completed trades | `league/{key}/transactions;types=trade` | documented | `/transactions` trade filter | to verify | none |
| 15 | Trade offers never executed | pending trades of the signed-in team only | not available | none known | to verify | unrecoverable (expected) |
| 16 | Record book | none | not available | `/recordbook` | captured | 322 rows (10 misparsed) |
| 17 | Yahoo-written recaps and previews | none | not available | matchup pages | to verify | none |
| 18 | Message board, league notes | none | not available | league home | to verify | none |
| 19 | Cross-season manager identity | `teams` → managers.guid | expected | `/teams` email | captured (email-matched, not stored) | 14 managers |
| 20 | NFL week dates | `game/{key}/game_weeks` | documented | none | n/a | none |

**Supplemental (page-only) classes:** 15, 16, 17, 18. Rows in these classes carry
`supplemental = 1` in every table. All other classes are API-obtainable; their page rows are
provisional and are confirmed or contradicted by the API run (`verification`).

## B. What the API run adds (counts are estimates for 12 seasons)

| Request family | Requests | Fills |
|---|---|---|
| discover (`users;use_login=1/games;game_codes=nfl/leagues`) | 1 | league keys for every season, matched by league id |
| settings, standings, teams, draftresults | 48 | classes 1–7, 11 (player keys, costs) |
| transactions (paged by 25) | ~100–250 | classes 13, 14 |
| scoreboard per week | ~200 | classes 8–10, the two missing weeks |
| roster + player stats per team per week | ~2,450 | class 12 |

The extractor throttles to one request per second and backs off on Yahoo's throttling responses;
every response is cached, so an interrupted run resumes and a parser fix needs no refetch.

## C. Sources

- Yahoo OAuth 2.0 authorization-code flow, endpoints and the `oob` redirect:
  [<<Yahoo Developer Network, *Authorization Code Flow for Server-side Apps*, https://developer.yahoo.com/oauth2/guide/flows_authcode>>]
- League sub-resources (settings, standings, scoreboard, teams, draft results, transactions) as
  modelled from the official guide:
  [<<famendola1/yfantasy schema (Go), https://beta.pkg.go.dev/github.com/famendola1/yfantasy@v0.1.10/schema>>];
  [<<YFAR reference index (R), https://rdrr.io/github/macraesdirtysocks/YFAR/man>>]
- Transactions filter values `commish`, `add`, `drop`, `trade`:
  [<<YFAR, *y_transactions*, https://rdrr.io/github/macraesdirtysocks/YFAR/man/y_transactions.html>>]
- Team fields `waiver_priority`, `number_of_moves`, `team_logos`:
  [<<steveruckdashel/yahooapi (Go), https://pkg.go.dev/github.com/steveruckdashel/yahooapi>>]
- Player weekly stats URI `player/{key}/stats;type=week;week={w}`:
  [<<edwarddistel, yahoo-fantasy-baseball-reader README (summary of the official guide), https://awesome.ecosyste.ms/projects/github.com%2Fedwarddistel%2Fyahoo-fantasy-baseball-reader>>]
- Game sub-resources `game_weeks` and `stat_categories`; NFL game ids by season:
  [<<Yahoo Fantasy Sports API docs mirror, *Game resource*, https://yahoofantasysportsapidocs.readthedocs.io/guide/game-resource/>>]
- NFL game id 273 for 2012 (two independent tables agree):
  [<<ffanalytics, *yahooBasics.R*, https://rdrr.io/github/dadrivr/ffanalytics/src/R/yahooBasics.R>>];
  [<<YFAR, *Yahoo API Guide*, https://rdrr.io/github/macraesdirtysocks/YFAR/f/vignettes/Yahoo_API_Guide.Rmd>>].
  The extractor does not rely on these tables: `discover` reads each season's game and league key
  from the signed-in account.
- Page capture evidence: `pipeline/page_capture/*.py` and the snapshot
  `data/source/yahooHistory.page-scrape.json` (from gplg-it/the-league@7f4ab11).
