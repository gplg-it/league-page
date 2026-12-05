#!/usr/bin/env bash
# Weekly NFL update: refresh data, simulate, report. Copies results to the project folder when it exists.
# Usage: bash nfl-analytics/weekly.sh [season] [sims]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SEASON="${1:-2026}"
SIMS="${2:-20000}"
cd "$HERE"
python3 run_weekly.py --season "$SEASON" --sims "$SIMS"
python3 patterns.py --db nfl_analytics.sqlite --current "$SEASON" --out reports/patterns.json
python3 validate_seeding.py --db nfl_analytics.sqlite --standings raw/standings.csv --seasons 2020-$((SEASON-1)) --out reports/seeding_validation.json
[ -f reports/backtest_results.json ] || python3 backtest.py --db nfl_analytics.sqlite --seasons 2006-$((SEASON-1)) --sims 2000 --out reports/backtest_results.json
python3 report.py --reports reports
STAMP="$(date -u +%Y-%m-%d)"
DEST="/mnt/project-files/nfl-analytics/weekly/$STAMP"
if [ -d /mnt/project-files/ ]; then
  mkdir -p "$DEST"
  cp reports/*.json reports/*.csv reports/report.md "$DEST/"
  echo "copied reports to $DEST"
fi
