"""Build the player-week table for the NFL-inputs backtest (Sleeper seasons 2024-2025).

Usage: python3 -I build_features.py <sleeperCacheDir> <nflverseDir> <outDir>
Inputs (nothing typed in by hand):
  Sleeper cache written by scripts/backtest-projection-blend.mjs: league_*.json, m_*.json (matchups), p_*.json
  (stored projections), plus players_nfl.json (https://api.sleeper.app/v1/players/nfl, for gsis_id).
  nflverse release files: games.csv, injuries_<y>.csv, depth_charts_<y>.csv, stats_player_week_<y>.csv.
  dynastyprocess db_playerids.csv (fallback sleeper_id -> gsis_id).
Output: player_weeks.csv (one row per rostered player-week) and join_report.json.
"""
import json, os, sys
import pandas as pd
import numpy as np

SC, NV, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(OUT, exist_ok=True)
CHAIN = {'2024': '1136336720108298240', '2025': '1252791424479416320'}
TEAM_MAP = {'LAR': 'LA'}  # Sleeper -> nflverse team code; all other codes are identical (checked below)
J = lambda f: json.load(open(os.path.join(SC, f)))

def score(stats, sc):
    s = sum(v * sc.get(k, 0) for k, v in stats.items() if isinstance(v, (int, float)))
    return round(s + 1e-12, 2)

sl_players = J('players_nfl.json')
dp = pd.read_csv(os.path.join(NV, 'db_playerids.csv'), dtype=str)
dp_map = dict(zip(dp.sleeper_id.dropna(), dp.loc[dp.sleeper_id.notna(), 'gsis_id']))

rows = []
for season, lid in CHAIN.items():
    L = J(f'league_{lid}.json'); sc = L['scoring_settings']
    reg = L['settings']['playoff_week_start'] - 1
    proj = {}
    for w in range(1, reg + 1):
        for r in J(f'p_{season}_{w}.json'):
            proj[(w, r['player_id'])] = r
    # team per player-week: projection row team, else nearest week's team in the same season
    team_by = {}
    for (w, pid), r in proj.items():
        if r.get('team'): team_by.setdefault(pid, {})[w] = r['team']
    for w in range(1, reg + 1):
        for m in J(f'm_{lid}_{w}.json'):
            for pid in m.get('players') or []:
                r = proj.get((w, pid))
                pos = (r or {}).get('player', {}).get('position') or sl_players.get(pid, {}).get('position')
                tw = team_by.get(pid, {})
                team = tw.get(w)
                team_src = 'projection row' if team else None
                if not team and tw:
                    near = min(tw, key=lambda x: (abs(x - w), x)); team = tw[near]; team_src = f'week {near} projection row'
                if not team and pos == 'DEF': team, team_src = pid, 'DEF id'
                gsis = (sl_players.get(pid, {}).get('gsis_id') or '').strip() or None
                gsrc = 'sleeper' if gsis else None
                if not gsis and pid in dp_map and isinstance(dp_map[pid], str) and dp_map[pid] not in ('', 'NA'):
                    gsis, gsrc = dp_map[pid], 'dynastyprocess'
                rows.append(dict(season=int(season), week=w, roster_id=m['roster_id'], pid=pid, pos=pos,
                                 starter=pid in (m.get('starters') or []),
                                 has_proj=r is not None, proj=score(r['stats'], sc) if r else 0.0,
                                 actual=float((m.get('players_points') or {}).get(pid, 0.0)),
                                 team=team, team_src=team_src, opp_sleeper=(r or {}).get('opponent'),
                                 gsis=gsis, gsis_src=gsrc))
pw = pd.DataFrame(rows)
pw['nfl_team'] = pw.team.map(lambda t: TEAM_MAP.get(t, t) if isinstance(t, str) else None)

# ---------- games: lines, weather, byes ----------
g = pd.read_csv(os.path.join(NV, 'games.csv'))
g = g[g.season.isin([2024, 2025]) & (g.game_type == 'REG')]
assert set(pw.nfl_team.dropna()) - {'FA'} <= set(g.home_team) | set(g.away_team), set(pw.nfl_team.dropna()) - set(g.home_team)
side = []
for _, x in g.iterrows():
    for t, o, sgn in ((x.home_team, x.away_team, 1), (x.away_team, x.home_team, -1)):
        side.append(dict(season=x.season, week=x.week, nfl_team=t, opp=o, gameday=x.gameday,
                         implied=(x.total_line + sgn * x.spread_line) / 2, opp_implied=(x.total_line - sgn * x.spread_line) / 2,
                         outdoor=x.roof in ('outdoors', 'open'), wind=x.wind, temp=x.temp, game_id=x.game_id))
side = pd.DataFrame(side)
pw = pw.merge(side, on=['season', 'week', 'nfl_team'], how='left')
pw['bye'] = pw.nfl_team.notna() & pw.game_id.isna()

# ---------- injuries (final weekly report) ----------
inj = pd.concat([pd.read_csv(os.path.join(NV, f'injuries_{y}.csv')) for y in (2024, 2025)])
inj = inj[inj.game_type == 'REG'][['season', 'week', 'gsis_id', 'report_status', 'practice_status']]
inj = inj.drop_duplicates(['season', 'week', 'gsis_id'], keep='last').rename(columns={'gsis_id': 'gsis'})
pw = pw.merge(inj, on=['season', 'week', 'gsis'], how='left')

# ---------- depth chart rank ----------
POSMAP = {'QB': {'QB'}, 'RB': {'RB', 'HB'}, 'WR': {'WR'}, 'TE': {'TE'}, 'K': {'PK', 'K'}}
d4 = pd.read_csv(os.path.join(NV, 'depth_charts_2024.csv'))
d4 = d4[d4.game_type == 'REG']
dep = {}
for (wk, gs, dpos), sub in d4.groupby(['week', 'gsis_id', 'depth_position']):
    dep.setdefault((2024, int(wk), gs), {})[dpos.strip()] = int(sub.depth_team.min())
d5 = pd.read_csv(os.path.join(NV, 'depth_charts_2025.csv'), usecols=['dt', 'team', 'gsis_id', 'pos_abb', 'pos_rank'])
d5['dt'] = pd.to_datetime(d5.dt, utc=True)
snaps = d5.groupby('team').dt.unique().to_dict()
s25 = side[side.season == 2025]
dep_snapshot_used = {}
for _, x in s25.iterrows():
    cut = pd.Timestamp(x.gameday, tz='UTC')  # latest snapshot strictly before 00:00 UTC on game day
    cands = [t for t in snaps.get(x.nfl_team, []) if t < cut]
    if not cands: continue
    t = max(cands); dep_snapshot_used[(x.week, x.nfl_team)] = str(t)
    sub = d5[(d5.team == x.nfl_team) & (d5.dt == t)]
    for _, y in sub.iterrows():
        k = (2025, int(x.week), y.gsis_id); dep.setdefault(k, {})
        dep[k][y.pos_abb] = min(dep[k].get(y.pos_abb, 99), int(y.pos_rank))
def depth_rank(r):
    if r.pos not in POSMAP or not isinstance(r.gsis, str): return np.nan
    d = dep.get((r.season, r.week, r.gsis))
    if d is None: return np.nan
    v = [d[p] for p in POSMAP[r.pos] if p in d]
    return min(v) if v else 0  # 0 = listed on the chart but not at his fantasy position
pw['depth_rank'] = pw.apply(depth_rank, axis=1)
teams_with_chart = {(s, w, t) for (s, w, gs) in dep for t in []}

# ---------- opponent points allowed to position (prior weeks only) ----------
sp = pd.concat([pd.read_csv(os.path.join(NV, f'stats_player_week_{y}.csv'), usecols=['season', 'week', 'season_type', 'position', 'opponent_team', 'fantasy_points_ppr']) for y in (2024, 2025)])
sp = sp[(sp.season_type == 'REG') & sp.position.isin(['QB', 'RB', 'WR', 'TE'])]
allowed = sp.groupby(['season', 'week', 'opponent_team', 'position']).fantasy_points_ppr.sum().reset_index()
oa = []
for (s, pos), sub in allowed.groupby(['season', 'position']):
    for w in range(1, 19):
        prior = sub[sub.week < w]
        if prior.empty: continue
        per = prior.groupby('opponent_team').fantasy_points_ppr.mean()
        for t, v in per.items(): oa.append(dict(season=s, week=w, opp=t, pos=pos, opp_allowed=v - per.mean()))
pw = pw.merge(pd.DataFrame(oa), on=['season', 'week', 'opp', 'pos'], how='left')

pw.to_csv(os.path.join(OUT, 'player_weeks.csv'), index=False)

# ---------- join report ----------
rep = {}
for s in (2024, 2025):
    x = pw[pw.season == s]; nd = x[x.pos != 'DEF']
    rep[s] = dict(
        player_weeks=len(x), def_weeks=int((x.pos == 'DEF').sum()),
        non_def_player_weeks=len(nd),
        gsis_from_sleeper=int((nd.gsis_src == 'sleeper').sum()), gsis_from_dynastyprocess=int((nd.gsis_src == 'dynastyprocess').sum()),
        gsis_missing=int(nd.gsis.isna().sum()), gsis_missing_pids=sorted(nd[nd.gsis.isna()].pid.unique().tolist()),
        team_found=int(x.nfl_team.notna().sum()), team_from_other_week=int(x.team_src.fillna('').str.startswith('week').sum()),
        game_found=int(x.game_id.notna().sum()), bye_weeks=int(x.bye.sum()),
        bye_weeks_with_positive_projection=int((x.bye & (x.proj > 0)).sum()),
        opponent_mismatch_vs_sleeper=int(((x.opp_sleeper.notna()) & x.opp.notna() & (x.opp_sleeper.map(lambda t: TEAM_MAP.get(t, t)) != x.opp)).sum()),
        injury_report_listed=int(nd.report_status.notna().sum()),
        depth_chart_found=int(nd[nd.pos.isin(list(POSMAP))].depth_rank.notna().sum()), depth_chart_eligible=int(nd.pos.isin(list(POSMAP)).sum()),
        outdoor_games_missing_weather=int((x.outdoor == True).sum() - x[(x.outdoor == True)].wind.notna().sum()),
        missing_projection_rows=int((~x.has_proj).sum()),
    )
rep['depth_2025_snapshots_used'] = len(dep_snapshot_used)
json.dump(rep, open(os.path.join(OUT, 'join_report.json'), 'w'), indent=1, default=str)
print(json.dumps(rep, indent=1, default=str))
