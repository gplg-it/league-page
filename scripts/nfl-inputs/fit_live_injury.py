"""Fit the live injury-report adjustment (input B of report 05) on 2024 and 2025 together.

Usage: python3 -I scripts/nfl-inputs/fit_live_injury.py <player_weeks.csv> [min_cases]
player_weeks.csv is the output of build_features.py (the 05 backtest). Same model as
fit_adjustments.py: per position, OLS of (actual - Sleeper projection) on the injury flags, on rostered
player-weeks with a positive projection. A flag seen fewer than min_cases times (default 10) for a
position is dropped and the position is refitted without it. Prints the JSON used in
src/lib/utils/helperFunctions/injuryAdjustment.js.
"""
import json, sys
import numpy as np, pandas as pd

pw = pd.read_csv(sys.argv[1], dtype={'pid': str})
MIN = int(sys.argv[2]) if len(sys.argv) > 2 else 10
pw['resid'] = pw.actual - pw.proj
FLAGS = {'q': ('report_status', 'Questionable'), 'd': ('report_status', 'Doubtful'),
         'out': ('report_status', 'Out'), 'dnp': ('practice_status', 'Did Not Participate In Practice')}
for f, (col, val) in FLAGS.items():
    pw[f] = (pw[col] == val).astype(float)
rows = pw[(pw.proj > 0)]
out = {}
for pos in ['QB', 'RB', 'WR', 'TE', 'K']:
    tr = rows[rows.pos == pos]
    feats = [f for f in FLAGS if tr[f].sum() >= MIN]
    if not feats:
        continue
    X = tr[feats].to_numpy(float)
    mean = X.mean(axis=0)
    A = np.column_stack([np.ones(len(tr)), X - mean])
    beta, *_ = np.linalg.lstsq(A, tr.resid.to_numpy(float), rcond=None)
    out[pos] = {f: {'mean': round(float(m), 6), 'beta': round(float(b), 4), 'cases': int(tr[f].sum())}
                for f, m, b in zip(feats, mean, beta[1:])}
    out[pos]['_n'] = len(tr)
print(json.dumps(out, indent=1))
