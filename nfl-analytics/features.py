"""Player availability inputs: who is out, what that is worth, and how long it is likely to last.

Everything is read from the analytics database. A snapshot is (season, c): games through week c count for
usage, and the injury report, roster status and starting quarterbacks of week c are known. The functions
return, for each team and each later week c+h, the expected quarterback value and expected share of
regular players missing, each relative to what the team's rating already reflects.
"""
from collections import defaultdict

import numpy as np
import pandas as pd

ROSTER_ALIAS = {"ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SL": "STL"}  # roster file -> schedule file
STATS_ALIAS = {"OAK": "LV", "SD": "LAC", "STL": "LA"}                                  # schedule file -> stats file
RESERVE = {"RES", "PUP", "NFI", "RSN", "RSR", "SUS", "EXE", "NON"}
GONE = {"CUT", "TRC", "TRD", "TRT", "UFA", "RFA", "RET", "NWT"}   # roster rows for players no longer with the team
OFFENSE = {"T", "G", "C", "OL", "OT", "OG", "WR", "TE", "RB", "FB", "HB"}
QB_PLAYS = 37.0          # quarterback plays per team game (dropbacks and carries); scales value to points per game
QB_PRIOR_PLAYS = 200.0   # shrinkage toward the replacement level, in plays
QB_HALF_LIFE = 24.0      # weeks
MIN_SHARE = 0.5          # a regular plays at least half of his unit's snaps in the games he appears in
HBUCKETS = ((1, 1), (2, 2), (3, 4), (5, 8), (9, 30))


def bucket(h):
    return next(i for i, (a, b) in enumerate(HBUCKETS) if a <= h <= b)


class History:
    def __init__(self, con, first, last):
        self.games = pd.read_sql("SELECT * FROM games WHERE season BETWEEN ? AND ?", con, params=(first, last))
        g = self.games[self.games.result.notna()]
        side = lambda t: g[["game_id", "season", "week", f"{t}_team", f"{t}_qb_id"]].set_axis(
            ["game_id", "season", "week", "team", "qb"], axis=1)
        long = pd.concat([side("home"), side("away")])
        # Starter = first quarterback to drop back; the schedule file's name only where play-by-play has none.
        first_qb = pd.read_sql("SELECT game_id, team, qb_id FROM qb_first_dropback", con)
        first_qb = dict(zip(zip(first_qb.game_id, first_qb.team), first_qb.qb_id))
        self.starters = {}
        for r in long.itertuples():
            qb = first_qb.get((r.game_id, STATS_ALIAS.get(r.team, r.team)), r.qb)
            if isinstance(qb, str):
                self.starters[(r.season, r.week, r.team)] = qb
        self.team_weeks = long.groupby(["season", "team"])["week"].apply(lambda s: sorted(s)).to_dict()
        st = pd.read_sql("SELECT season, week, player_id, passing_epa, rushing_epa, attempts, sacks_suffered, carries "
                         "FROM player_stats_week WHERE position='QB' AND season BETWEEN ? AND ?", con, params=(first - 3, last))
        st["epa"] = st.passing_epa.fillna(0) + st.rushing_epa.fillna(0)
        st["plays"] = st.attempts.fillna(0) + st.sacks_suffered.fillna(0) + st.carries.fillna(0)
        st["t"] = st.season * 30 + st.week
        self.qb = {k: v[["t", "epa", "plays"]].to_numpy(float) for k, v in st[st.plays > 0].groupby("player_id")}
        # Replacement level: EPA per play of quarterbacks with under 100 plays in a season.
        tot = st.groupby(["player_id", "season"])[["epa", "plays"]].sum()
        low = tot[tot.plays < 100]
        self.replacement = float(low.epa.sum() / low.plays.sum())
        inj = pd.read_sql("SELECT season, week, team, gsis_id, report_status FROM injuries WHERE season BETWEEN ? AND ?",
                          con, params=(first, last))
        ros = pd.read_sql("SELECT season, week, team, gsis_id, status, pfr_id FROM rosters_weekly "
                          "WHERE season BETWEEN ? AND ? AND gsis_id IS NOT NULL", con, params=(first, last))
        ros["team"] = ros.team.replace(ROSTER_ALIAS)
        self.status = defaultdict(dict)   # (season, week, team) -> gsis -> 'reserve' | 'out'
        for r in ros[ros.status.isin(RESERVE)].itertuples():
            self.status[(r.season, r.week, r.team)][r.gsis_id] = "reserve"
        for r in inj[inj.report_status.isin(["Out", "Doubtful"])].itertuples():
            self.status[(r.season, r.week, r.team)].setdefault(r.gsis_id, "out")
        self.on_team = ros[~ros.status.isin(GONE)].groupby(["season", "week", "team"])["gsis_id"].agg(set).to_dict()
        ids = pd.read_sql("SELECT pfr_id, gsis_id FROM players WHERE pfr_id IS NOT NULL AND gsis_id IS NOT NULL", con)
        pfr = dict(zip(ids.pfr_id, ids.gsis_id))
        pfr.update({p: i for p, i in zip(ros.pfr_id, ros.gsis_id) if isinstance(p, str)})
        sn = pd.read_sql("SELECT season, week, team, pfr_player_id, position, offense_pct, defense_pct FROM snap_counts "
                         "WHERE season BETWEEN ? AND ? AND position NOT IN ('QB','K','P','LS')", con, params=(first, last))
        sn["gsis"] = sn.pfr_player_id.map(pfr)
        self.snap_match_rate = float(sn.gsis.notna().mean()) if len(sn) else float("nan")
        sn["share"] = sn[["offense_pct", "defense_pct"]].max(axis=1)
        sn = sn[sn.gsis.notna() & (sn.share > 0)]
        self.snaps = {k: v for k, v in sn.groupby(["season", "team"])[["week", "gsis", "position", "share"]]}

    # ---- quarterbacks
    def qb_value(self, qb, season, c):
        """Points per game relative to a replacement-level quarterback, from plays through week c."""
        a = self.qb.get(qb)
        if a is None:
            return 0.0
        t = season * 30 + c
        a = a[a[:, 0] <= t]
        if not len(a):
            return 0.0
        weeks = t - a[:, 0] - 8 * (season - np.floor(a[:, 0] / 30))   # a season is about 22 weeks, not 30
        w = 0.5 ** (np.maximum(weeks, 0) / QB_HALF_LIFE)
        return float((w * (a[:, 1] - self.replacement * a[:, 2])).sum() / ((w * a[:, 2]).sum() + QB_PRIOR_PLAYS) * QB_PLAYS)

    def qb_state(self, season, c, team, current=None, on_team=None):
        """(current starter, established starter, established starter's status) at week c.
        The established starter has the most starts this season among quarterbacks still with the team."""
        weeks = [w for w in self.team_weeks.get((season, team), []) if w <= c and (season, w, team) in self.starters]
        if not weeks:
            return current, current, "same"
        cur = current or self.starters[(season, weeks[-1], team)]
        counts = defaultdict(int)
        for w in weeks:
            counts[self.starters[(season, w, team)]] += 1
        here = on_team if on_team is not None else self.on_team.get((season, c, team))
        still = [q for q in counts if q == cur or here is None or q in here]
        est = max(still or [cur], key=lambda q: (counts[q], q == cur))
        if est == cur:
            return cur, est, "same"
        return cur, est, self.status.get((season, c, team), {}).get(est, "available")

    def qb_embedded(self, season, c, team, half_life):
        num = den = 0.0
        for w in self.team_weeks.get((season, team), []):
            if w <= c and (season, w, team) in self.starters:
                k = 0.5 ** ((c - w) / half_life)
                num += k * self.qb_value(self.starters[(season, w, team)], season, c)
                den += k
        return num / den if den else 0.0

    # ---- other players
    def shares(self, season, c, team):
        """Regulars (two or more appearances, at least MIN_SHARE of unit snaps when playing): gsis -> (share, unit)."""
        d = self.snaps.get((season, team))
        if d is None:
            return {}
        d = d[d.week <= c]
        a = d.groupby("gsis").agg(share=("share", "mean"), n=("share", "size"), pos=("position", "last"))
        a = a[(a.n >= 2) & (a.share >= MIN_SHARE)]
        return {i: (r.share, "off" if r.pos in OFFENSE else "def") for i, r in a.iterrows()}

    def missing(self, season, w, team):
        return self.status.get((season, w, team), {})


def persistence(H, seasons, cmin=4, cmax=17):
    """Observed frequencies, by how many weeks ahead:
    qb[(status, bucket)]  -> share of times the established starter is back starting
    out[(status, bucket)] -> share of times a missing regular is still missing."""
    q, o = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for (s, team), weeks in H.team_weeks.items():
        if s not in seasons:
            continue
        for c in range(cmin, cmax + 1):
            later = [w for w in weeks if w > c and (s, w, team) in H.starters]
            cur, est, stt = H.qb_state(s, c, team)
            for w in later:
                k = (stt, bucket(w - c))
                q[k][0] += H.starters[(s, w, team)] == est
                q[k][1] += 1
            sh = H.shares(s, c, team)
            if not sh:
                continue
            now = H.missing(s, c, team)
            for i in sh:
                if i in now:
                    for w in later:
                        k = (now[i], bucket(w - c))
                        o[k][0] += i in H.missing(s, w, team)
                        o[k][1] += 1
    rate = lambda d: {k: (a / n, n) for k, (a, n) in d.items() if n}
    return rate(q), rate(o)


def team_features(H, season, c, team, horizons, qrate, orate, half_life, current_qb=None, status_now=None,
                  on_team=None):
    """{h: (qb_delta, off_delta, def_delta)}. Positive qb_delta: better quarterback than the rating reflects.
    Positive off/def_delta: more regular snaps missing than the rating reflects."""
    cur, est, stt = H.qb_state(season, c, team, current_qb, on_team)
    if status_now is not None and est != cur:
        stt = status_now.get(est, "available")
    vc, ve = H.qb_value(cur, season, c), H.qb_value(est, season, c)
    emb = H.qb_embedded(season, c, team, half_life)
    sh = H.shares(season, c, team)
    now = status_now if status_now is not None else H.missing(season, c, team)
    past = {"off": [0.0, 0.0], "def": [0.0, 0.0]}
    for w in H.team_weeks.get((season, team), []):
        if w > c:
            continue
        k, m = 0.5 ** ((c - w) / half_life), H.missing(season, w, team)
        for u in past:
            past[u][0] += k * sum(s for i, (s, uu) in sh.items() if uu == u and i in m)
            past[u][1] += k
    out = {}
    for h in horizons:
        b = bucket(h)
        if est == cur:
            q = vc
        else:
            r = qrate.get((stt, b), (0.0, 0))[0]
            q = r * ve + (1 - r) * vc
        miss = {u: sum(s * orate.get((now[i], b), (0.0, 0))[0] for i, (s, uu) in sh.items() if uu == u and i in now)
                for u in past}
        out[h] = (q - emb, *(miss[u] - (past[u][0] / past[u][1] if past[u][1] else 0.0) for u in ("off", "def")))
    return out


# ---- live use

SLEEPER_TEAM = {"LAR": "LA"}
SLEEPER_RESERVE = {"IR", "PUP", "NFI", "Sus", "DNR", "COV"}


def live_status(con, H, season, c):
    """Current status from the newest Sleeper snapshot plus this week's official report.
    Returns ({team: {gsis: 'reserve'|'out'}}, {team: [(gsis, name, injury_status, body part)] QBs in depth order},
    {team: gsis ids with the team}, snapshot time)."""
    snap = con.execute("SELECT MAX(fetched_at) FROM injury_status_snapshot").fetchone()[0]
    ids = dict(con.execute("SELECT sleeper_id, gsis_id FROM rosters_weekly WHERE season=? AND sleeper_id IS NOT NULL "
                           "AND gsis_id IS NOT NULL ORDER BY week", (season,)).fetchall())
    ids = {str(k).split(".")[0]: v for k, v in ids.items()}
    status, qbs, members = defaultdict(dict), defaultdict(list), defaultdict(set)
    for r in con.execute("SELECT * FROM injury_status_snapshot WHERE fetched_at=? ORDER BY depth_chart_order", (snap,)):
        team = SLEEPER_TEAM.get(r["team"], r["team"])
        gsis = (r["gsis_id"] or "").strip() or ids.get(str(r["sleeper_id"]))
        s = r["injury_status"]
        if gsis:
            members[team].add(gsis)
        # Sleeper also shows "Out" for healthy players a coach left inactive; that is not an injury absence.
        if gsis and s in SLEEPER_RESERVE:
            status[team][gsis] = "reserve"
        elif gsis and s in ("Out", "Doubtful") and r["injury_body_part"] != "Coach's Decision":
            status[team][gsis] = "out"
        if r["position"] == "QB" and r["depth_chart_order"] is not None:
            qbs[team].append((gsis, r["full_name"], s, r["injury_body_part"]))
    for (s, w, team), d in list(H.status.items()):
        if (s, w) == (season, c):
            for i, v in d.items():
                status[team].setdefault(i, v)
    return status, qbs, members, snap


def live_adjustments(con, H, season, c, teams, horizons, half_life, live):
    """Points per (team, week) from quarterback availability, and a row per team explaining them.
    Missing regulars are listed but carry no points: the backtest found no gain from them."""
    rates = {(r["status"], HBUCKETS.index(tuple(r["weeks_ahead"]))): (r["rate"], r["n"]) for r in live["qb_return_rates"]}
    status, qbs, members, snap = live_status(con, H, season, c)
    names = dict(con.execute("SELECT gsis_id, display_name FROM players").fetchall())
    adj, rows = {}, []
    for t in teams:
        cur = H.starters.get((season, c, t))
        if cur is None or cur in status[t]:      # this week's game not played, or its starter is now out
            cur = next((g for g, *_ in qbs[t] if g and g not in status[t]), cur)
        cur, est, _ = H.qb_state(season, c, t, cur, members[t])
        tf = team_features(H, season, c, t, horizons, rates, {}, half_life, current_qb=cur, status_now=status[t],
                           on_team=members[t])
        for h in horizons:
            adj[(t, c + h)] = live["qb_coefficient"] * tf[h][0]
        flag = next(((s, b) for g, _, s, b in qbs[t] if g == cur and s), (None, None))
        miss = sorted(((sh, u, i) for i, (sh, u) in H.shares(season, c, t).items() if i in status[t]), reverse=True)
        rows.append({"team": t, "expected_starter": names.get(cur, cur), "starter_designation": flag[0], "starter_body_part": flag[1],
                     "usual_starter": names.get(est, est), "usual_starter_status": "same" if est == cur else status[t].get(est, "available"),
                     "points_by_week": {c + h: round(adj[(t, c + h)], 2) for h in horizons},
                     "missing_regulars": [{"player": names.get(i, i), "unit": u, "usual_snap_share": round(sh, 2), "status": status[t][i]}
                                          for sh, u, i in miss]})
    return adj, rows, snap
