# Fantasy forecasts

Forecasts each player's points under The League's scoring, saves every forecast before kickoff, scores it
against what happened, and tests changes to itself each week.

```bash
bash nfl-analytics/fantasy/weekly.sh 2026             # full run: refresh, score, learn, forecast, report
bash nfl-analytics/fantasy/weekly.sh 2026 --no-learn  # forecast only, for shortly before kickoffs (about 2 minutes)
python3 -m pytest nfl-analytics/fantasy/test_fantasy.py
```

## How it works

| File | What it does |
|---|---|
| `load.py` | Sleeper box scores, projections and league settings; ffopportunity expected points; Next Gen Stats; PFR charting. Writes `fantasy.sqlite`, with the accuracy checks in `fantasy_audit` |
| `panel.py` | One row per player per week from 2009, holding only what was knowable before kickoff |
| `forecast_model.py` | Two boosted-tree models (NFL data only; NFL data plus Sleeper's projection), the blend, ranges, and the promotion rule |
| `run.py` | Weekly loop: score the ledger, learn, forecast |
| `league_test.py` | Lineups and winners picked on The League's own 2024+ games |
| `catalog.csv`, `catalog.py` | Every variable: source, status, and coverage measured from the data |
| `report.py`, `page.html` | Markdown, JSON and page |

NFL tables are read from `nfl_analytics.sqlite` (see `../README.md`), attached read-only.

## What "learning" means here

Every full run:
1. scores the last forecast issued before each kickoff (`fantasy_score`);
2. refits both models on all games to date;
3. refits the blend weights and the low-high ranges on past out-of-sample forecasts;
4. tries 16 single changes per model (leave out each of 12 variable groups, or retune the trees). A change is adopted only
   if its weekly gain has t of -2.7 or lower and it helps in two thirds of tested seasons. At most one per model per run.
   Every attempt is kept in `learning_log.csv`, adopted or not. An adopted change counts in the reported accuracy only for
   weeks after its adoption; earlier weeks keep the settings it replaced (`replaced` in `champion.json`).

State lives in `/mnt/project-files/nfl-analytics/fantasy/`: `ledger/` (append-only), `snapshots/`, `champion.json`,
`learning_log.csv`, `cache/`, `reports/`, `fantasy.sqlite.gz`.

## Limits

- **Past Sleeper projections are not the ones shown the day before.** Their stored update times fall after the games,
  and nearly every Questionable player who was inactive on game day (2021-2025) has no positive stored projection. Back-tests therefore
  describe a forecast made at kickoff. Saved pre-kickoff copies (`pregame=1`) are used from 2026 week 16.
- Lines and weather for past games are the recorded values, not the ones available earlier in the week.
- 2012-2023 player points use the current scoring settings: the Yahoo archive has no settings, lineups or player scores.
- Defenses for 1999-2011, and three relocated teams in 2012-2016, are scored from nflverse because Sleeper has no box score.
- Nothing here is wired into the site or its playoff odds.
