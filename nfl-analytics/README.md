# NFL analytics database and playoff odds

A SQLite database of NFL games, teams, coaches, players, rosters, depth charts, injury reports,
injury statuses, weekly stats and betting lines, plus a season simulator that gives each team's
odds of making the playoffs, winning its division, earning the No. 1 seed, reaching and winning
the Super Bowl. This is separate from the fantasy-league site; nothing here is wired into it.

## Run it

```bash
pip install pandas numpy scipy     # Python 3.10+; scipy is needed only by backtest_inputs.py
bash nfl-analytics/weekly.sh 2026  # fetch, build DB, simulate, write reports/
```

Single steps:

| Script | What it does |
|---|---|
| `build_db.py --season 2026 --history` | Downloads every source for every season published (finished seasons once), records each in `source_snapshot` (URL, time, sha256, rows), loads the tables |
| `weather.py --season 2026` | NOAA kickoff forecasts for upcoming outdoor games; `--verify 2022-2024` checks the stations |
| `features.py` | Quarterback value, who is out, and how long absences last |
| `backtest_inputs.py` | Tests availability, weather and stadium inputs on held-out seasons; `--live availability.json` writes the settings the weekly run uses |
| `audit_history.py` | Coverage of every table and checks against a second record of the same fact |
| `run_weekly.py --season 2026` | Runs `build_db.py` and the forecasts, rates teams, simulates the season, writes `reports/odds.json`, `odds.csv`, `remaining_games.csv` and stores the run in the DB |
| `patterns.py` | Descriptive splits (roof, surface, temperature, wind, division, rest) with 95% intervals |
| `validate_seeding.py` | Feeds real final results through the tiebreaker code and compares with the actual seeds |
| `validate_playoffs.py` | Replays finished playoffs round by round and checks that results already played are kept |
| `backtest.py` | Chooses the model settings on past seasons and scores the simulation against a standings-only baseline |
| `report.py` | Writes `reports/report.md` |

Fantasy player forecasts built on this database are in [`fantasy/`](fantasy/README.md).

## Sources

| Table | Source |
|---|---|
| `teams` | nflverse `teams/teams_colors_logos.csv` |
| `games` (1999 to now: scores, rest, lines, roof, surface, temp, wind, QBs, coaches, referee, stadium) | nflverse `schedules/games.csv` |
| `players` | nflverse `players/players.csv` |
| `rosters_weekly` (2002 to now) | nflverse `weekly_rosters/roster_weekly_<season>.csv` |
| `depth_charts` (2001 to now) | nflverse `depth_charts/depth_charts_<season>.csv` |
| `snap_counts` (2013 to now) | nflverse `snap_counts/snap_counts_<season>.csv` |
| `game_weather`, `qb_first_dropback` (1999 to now) | nflverse `pbp/play_by_play_<season>.csv.gz` |
| `weather_forecast` | NOAA National Blend of Models text, `https://noaa-nbm-grib2-pds.s3.amazonaws.com` |
| `line_snapshot` | posted lines from `schedules/games.csv` at each fetch |
| `injuries` (official weekly reports, 2009 to now) | nflverse `injuries/injuries_<season>.csv` |
| `injury_status_snapshot` (status at fetch time) | Sleeper `https://api.sleeper.app/v1/players/nfl` |
| `team_stats_week`, `player_stats_week` (1999 to now) | nflverse `stats_team`, `stats_player` |
| standings cross-check | nflverse/nfldata `data/standings.csv` |

All nflverse files download from `https://github.com/nflverse/nflverse-data/releases/download/<tag>/<file>`.

## Where the database is kept

`weekly.sh` restores `/mnt/project-files/nfl-analytics/db/nfl_analytics.sqlite.gz` when there is no local copy and
saves it back at the end, so injury, line and forecast snapshots build up from run to run.

## What moves the odds

- **Betting lines**: any game with a posted spread, in any week, uses it. The line already reflects injuries and weather.
- **Quarterback availability**: games without a line, and the playoffs, add points for the quarterback expected to start
  compared with those who produced the rating. An injured starter returns at the rate seen since 2013 for his status.
- **Listed but not used**: other missing regulars, weather and stadium type. None improved held-out predictions
  (`reports/inputs_backtest.json`; summary in `availability.json`). The quarterback input was better in 10 of 17
  seasons, short of the preset two-standard-error rule, and is used because availability was requested.

- **Playoff results**: once a playoff game is played, its real result is kept in every simulation and feeds the team
  ratings; a scheduled one uses its posted line. If a real result does not fit the simulated bracket, the run stops
  with an error instead of printing odds.

## Known gaps

- **Starting quarterbacks**: the schedule file's starter is wrong in some games, so `qb_first_dropback` is used for
  played games. `audit_history.py` lists every difference.
- **Lines**: history holds one line per game, so the value of early lines for later weeks cannot be backtested.
  Moneylines are mostly missing before 2006.
- **Forecasts** reach 264 hours and cover US stations only.
- **Tiebreakers** follow the NFL procedure through strength of schedule; the points-based steps are not
  simulated (the model simulates winners, not scores), so ties that reach them go to a random draw.
- **Super Bowl** is simulated as a neutral-site game.

## Results so far

- Seeding code reproduces every actual playoff seed 2002-2025 (`validate_seeding.py`).
- Backtest, week-13 snapshot, 2006-2025: game log loss 0.628 on 1,348 games (coin flip 0.693);
  playoff-qualification Brier 0.0969 vs 0.0993 for standings plus coin flips (better in 12 of 20 seasons).
