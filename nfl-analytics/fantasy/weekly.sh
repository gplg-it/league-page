#!/usr/bin/env bash
# Weekly fantasy run: refresh data, score last forecasts, learn, forecast the next games, report.
# Usage: bash nfl-analytics/fantasy/weekly.sh [season] [--no-learn]
#   --no-learn  forecast only (use shortly before kickoffs); the Tuesday run learns.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; NFL="$(dirname "$HERE")"
SEASON="${1:-2026}"; shift || true
STATE=/mnt/project-files/nfl-analytics/fantasy
STAMP="$(date -u +%Y-%m-%dT%H%MZ)"
cd "$NFL"
python3 -c "import lightgbm, scipy, joblib, pandas" 2>/dev/null || pip install -q pandas scipy joblib lightgbm
python3 build_db.py --season "$SEASON" --history
python3 weather.py --db nfl_analytics.sqlite --season "$SEASON"
python3 fantasy/load.py --season "$SEASON"
python3 -W ignore fantasy/run.py --season "$SEASON" "$@"
python3 -W ignore fantasy/report.py --out "$STATE/reports/$STAMP"
gzip -c fantasy/fantasy.sqlite > "$STATE/fantasy.sqlite.gz.new" && mv "$STATE/fantasy.sqlite.gz.new" "$STATE/fantasy.sqlite.gz"
echo "report: $STATE/reports/$STAMP"
