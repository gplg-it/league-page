# NFL analytics database and playoff odds

A SQLite database of NFL games, teams, coaches, players, rosters, depth charts, injury reports,
injury statuses, weekly stats and betting lines, plus a season simulator that gives each team's
odds of making the playoffs, winning its division, earning the No. 1 seed, reaching and winning
the Super Bowl. This is separate from the fantasy-league site; nothing here is wired into it.

## Run it

```bash
pip install pandas numpy           # Python 3.10+
bash nfl-analytics/weekly.sh 2026  # fetch, build DB, simulate, write reports/
```

Single steps:

| Script | What it does |
|---|---|
| `build_db.py --season 2026` | Downloads every source, records each in `source_snapshot` (URL, time, sha256, rows), loads the tables |
| `run_weekly.py --season 2026` | Runs `build_db.py`, rates teams, simulates the season, writes `reports/odds.json`, `odds.csv`, `remaining_games.csv` and stores the run in the DB |
| `patterns.py` | Descriptive splits (roof, surface, temperature, wind, division, rest) with 95% intervals |
| `validate_seeding.py` | Feeds real final results through the tiebreaker code and compares with the actual seeds |
| `backtest.py` | Chooses the model settings on past seasons and scores the simulation against a standings-only baseline |
| `report.py` | Writes `reports/report.md` |

## Sources

| Table | Source |
|---|---|
| `teams` | nflverse `teams/teams_colors_logos.csv` |
| `games` (1999 to now: scores, rest, lines, roof, surface, temp, wind, QBs, coaches, referee, stadium) | nflverse `schedules/games.csv` |
| `players` | nflverse `players/players.csv` |
| `rosters_weekly` | nflverse `weekly_rosters/roster_weekly_<season>.csv` |
| `depth_charts` | nflverse `depth_charts/depth_charts_<season>.csv` |
| `injuries` (official weekly reports) | nflverse `injuries/injuries_<season>.csv` |
| `injury_status_snapshot` (status at fetch time) | Sleeper `https://api.sleeper.app/v1/players/nfl` |
| `team_stats_week`, `player_stats_week` | nflverse `stats_team`, `stats_player` |
| standings cross-check | nflverse/nfldata `data/standings.csv` |

All nflverse files download from `https://github.com/nflverse/nflverse-data/releases/download/<tag>/<file>`.

## Known gaps

- **Weather forecasts**: `weather_forecast` stays empty. Forecast services (Open-Meteo, weather.gov)
  were not reachable from the cloud environment on 2026-12-04. Past games carry nflverse `temp`/`wind`
  where recorded. Weather is not a model input.
- **Injuries** are stored and flagged but are not model inputs. They reach the odds only through the
  posted spread for the current week.
- **Tiebreakers** follow the NFL procedure through strength of schedule; the points-based steps are not
  simulated (the model simulates winners, not scores), so ties that reach them go to a random draw.
- **Super Bowl** is simulated as a neutral-site game.

## Results so far

- Seeding code reproduces every actual playoff seed 2002-2025 (`validate_seeding.py`).
- Backtest, week-13 snapshot, 2006-2025: game log loss 0.628 on 1,348 games (coin flip 0.693);
  playoff-qualification Brier 0.0969 vs 0.0993 for standings plus coin flips (better in 12 of 20 seasons).
