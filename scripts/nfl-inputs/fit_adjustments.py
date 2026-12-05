"""Fit each NFL input on the Sleeper projection residual (actual - projection), one season at a time.

Usage: python3 -I fit_adjustments.py <outDir>   (reads outDir/player_weeks.csv from build_features.py)
For each input and each training season, per fantasy position: OLS residual ~ 1 + features, on
rostered player-weeks with a positive projection. The adjustment applied to a player-week is
(features - training mean) . beta, so only the input's effect is added; the intercept (Sleeper's
average bias for the position) is not. Writes adjustments.json and player_level.json.
"""
import json, os, sys
import numpy as np, pandas as pd

OUT = sys.argv[1]
pw = pd.read_csv(os.path.join(OUT, 'player_weeks.csv'), dtype={'pid': str})
pw['resid'] = pw.actual - pw.proj
OFF = ['QB', 'RB', 'WR', 'TE', 'K']
pw['f_implied'] = np.where(pw.pos == 'DEF', pw.opp_implied, pw.implied)
pw['f_q'] = (pw.report_status == 'Questionable').astype(float)
pw['f_d'] = (pw.report_status == 'Doubtful').astype(float)
pw['f_out'] = (pw.report_status == 'Out').astype(float)
pw['f_dnp'] = (pw.practice_status == 'Did Not Participate In Practice').astype(float)
pw['f_backup'] = (pw.depth_rank >= 2).astype(float)
pw['f_offchart'] = (pw.depth_rank.isna() | (pw.depth_rank == 0)).astype(float)
pw['f_oppallowed'] = pw.opp_allowed.fillna(0.0)
pw['f_wind'] = ((pw.outdoor == True) & (pw.wind >= 15)).astype(float)
pw['f_cold'] = ((pw.outdoor == True) & (pw.temp <= 32)).astype(float)
pw['f_bye'] = pw.bye.astype(float)

INPUTS = {
    'A_implied_points': ({p: ['f_implied'] for p in OFF + ['DEF']}),
    'B_injury_report': ({p: ['f_q', 'f_d', 'f_out', 'f_dnp'] for p in OFF}),
    'C_depth_chart': ({p: ['f_backup', 'f_offchart'] for p in OFF}),
    'D_opp_allowed': ({p: ['f_oppallowed'] for p in ['QB', 'RB', 'WR', 'TE']}),
    'E_weather_observed': ({p: ['f_wind', 'f_cold'] for p in ['QB', 'WR', 'TE', 'K']}),
    'F_bye': ({p: ['f_bye'] for p in OFF + ['DEF']}),
}
INPUTS['ALL_A_to_E'] = {p: sum((INPUTS[k].get(p, []) for k in ['A_implied_points', 'B_injury_report', 'C_depth_chart', 'D_opp_allowed', 'E_weather_observed']), []) for p in OFF + ['DEF']}

fitrows = pw[(pw.proj > 0) & pw.pos.isin(OFF + ['DEF'])]

def fit(train, feats):
    X = train[feats].to_numpy(float); y = train.resid.to_numpy(float)
    keep = X.std(axis=0) > 0  # a feature that never varies in the training season cannot be fitted
    if not keep.any(): return None
    Xc = X[:, keep] - X[:, keep].mean(axis=0)
    A = np.column_stack([np.ones(len(y)), Xc])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    return dict(feats=[f for f, k in zip(feats, keep) if k], mean=X[:, keep].mean(axis=0).tolist(), beta=beta[1:].tolist(), intercept=float(beta[0]), n=len(y))

adjust, coefs, plevel = {}, {}, {}
for name, spec in INPUTS.items():
    adjust[name] = {'oos': {}, 'ins': {}}; coefs[name] = {}
    for train_s in (2024, 2025):
        coefs[name][train_s] = {}
        for pos, feats in spec.items():
            tr = fitrows[(fitrows.season == train_s) & (fitrows.pos == pos)]
            m = fit(tr, feats)
            coefs[name][train_s][pos] = m
            if not m: continue
            for apply_s, mode in ((train_s, 'ins'), (2025 if train_s == 2024 else 2024, 'oos')):
                ap = fitrows[(fitrows.season == apply_s) & (fitrows.pos == pos)]
                adj = (ap[m['feats']].to_numpy(float) - np.array(m['mean'])) @ np.array(m['beta'])
                for (s, w, pid), a in zip(ap[['season', 'week', 'pid']].itertuples(index=False), adj):
                    adjust[name][mode][f'{s}|{w}|{pid}'] = round(float(a), 4)
    # player-level held-out check: residual MSE before vs after (projection clamped at 0)
    plevel[name] = {}
    for s in (2024, 2025):
        ev = fitrows[fitrows.season == s]
        a = ev.apply(lambda r: adjust[name]['oos'].get(f'{r.season}|{r.week}|{r.pid}', 0.0), axis=1)
        newp = np.maximum(0, ev.proj + a)
        plevel[name][s] = dict(n=len(ev), mse_live=float(((ev.actual - ev.proj) ** 2).mean()), mse_adjusted=float(((ev.actual - newp) ** 2).mean()),
                               mean_abs_adjustment=float(np.abs(a).mean()), rows_adjusted=int((a != 0).sum()))

# Control (not an NFL input): add back each position's average miss, fitted on the other season.
adjust['P_position_bias_control'] = {'oos': {}, 'ins': {}}
bias = {s: fitrows[fitrows.season == s].groupby('pos').resid.mean().to_dict() for s in (2024, 2025)}
for _, r in fitrows.iterrows():
    other = 2025 if r.season == 2024 else 2024
    adjust['P_position_bias_control']['oos'][f'{r.season}|{r.week}|{r.pid}'] = round(bias[other][r.pos], 4)
    adjust['P_position_bias_control']['ins'][f'{r.season}|{r.week}|{r.pid}'] = round(bias[r.season][r.pos], 4)
coefs['P_position_bias_control'] = bias
feature_counts = {int(s): {f: float(fitrows[fitrows.season == s][f].sum()) for f in ['f_q', 'f_d', 'f_out', 'f_dnp', 'f_backup', 'f_offchart', 'f_wind', 'f_cold', 'f_bye']} for s in (2024, 2025)}
json.dump(adjust, open(os.path.join(OUT, 'adjustments.json'), 'w'))
json.dump(dict(coefficients=coefs, player_level=plevel, fit_rows={int(s): int((fitrows.season == s).sum()) for s in (2024, 2025)}, feature_counts=feature_counts), open(os.path.join(OUT, 'player_level.json'), 'w'), indent=1, default=str)
for k, v in plevel.items():
    print(k, {s: (round(x['mse_live'], 2), round(x['mse_adjusted'], 2), round(x['mean_abs_adjustment'], 3)) for s, x in v.items()})
print(json.dumps(feature_counts))
