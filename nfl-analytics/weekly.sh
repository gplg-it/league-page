#!/usr/bin/env bash
# Weekly NFL update: refresh data, simulate, audit, report. Copies results to the project folder when it exists.
# The database itself is kept in the project folder, so injury, line and forecast snapshots build up over time.
# Usage: bash nfl-analytics/weekly.sh [season] [sims]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SEASON="${1:-2026}"
SIMS="${2:-20000}"
PROJECT=/mnt/project-files
STORE="$PROJECT/nfl-analytics/db/nfl_analytics.sqlite.gz"
cd "$HERE"
mkdir -p reports raw
if [ ! -f nfl_analytics.sqlite ] && [ -f "$STORE" ]; then
  gunzip -c "$STORE" > nfl_analytics.sqlite.part && mv nfl_analytics.sqlite.part nfl_analytics.sqlite
  echo "restored the stored database"
fi
python3 run_weekly.py --season "$SEASON" --sims "$SIMS"
python3 audit_history.py --db nfl_analytics.sqlite --standings raw/standings.csv --season "$SEASON" --out reports/history_audit.json
python3 patterns.py --db nfl_analytics.sqlite --current "$SEASON" --out reports/patterns.json
python3 validate_seeding.py --db nfl_analytics.sqlite --standings raw/standings.csv --seasons 2020-$((SEASON-1)) --out reports/seeding_validation.json
[ -f reports/backtest_results.json ] || python3 backtest.py --db nfl_analytics.sqlite --seasons 2006-$((SEASON-1)) --sims 2000 --out reports/backtest_results.json
python3 report.py --reports reports
STAMP="$(date -u +%Y-%m-%d)"
DEST="$PROJECT/nfl-analytics/weekly/$STAMP"
if [ -d "$PROJECT/" ]; then
  mkdir -p "$DEST" "$(dirname "$STORE")"
  cp reports/*.json reports/*.csv reports/report.md "$DEST/"
  echo "copied reports to $DEST"
  gzip -c nfl_analytics.sqlite > /tmp/nfl_analytics.sqlite.gz
  gzip -t /tmp/nfl_analytics.sqlite.gz
  cp /tmp/nfl_analytics.sqlite.gz "$STORE.part" && mv "$STORE.part" "$STORE"
  echo "stored the database at $STORE"
fi
