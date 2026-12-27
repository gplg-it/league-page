"""Build one row per player per week with only what was knowable before kickoff.

Every history feature is an average over games strictly before the forecast week (merge_asof with
exact matches disallowed). Same-week inputs are limited to things published before kickoff: the injury
report, roster status, depth chart, betting line, weather, rest and venue. The expected starting quarterback
is worked out from the depth chart and injury report, never from who actually played. For past games the
line and weather are the recorded ones, so back-tests see them a little later than a live forecast does.

    build(con, first, last) -> DataFrame (players and defenses; `y` is NaN for unplayed games)
"""
import numpy as np
import pandas as pd

ALIAS = {"ARZ": "ARI", "BLT": "BAL", "CLV": "CLE", "HST": "HOU", "SL": "LA", "STL": "LA", "OAK": "LV",
         "SD": "LAC", "JAC": "JAX", "LAR": "LA", "WSH": "WAS"}
SKILL = ["QB", "RB", "WR", "TE", "K"]
FAST, SLOW = 3, 10             # half-lives, in games
RESERVE = {"RES", "PUP", "NFI", "RSN", "RSR", "SUS", "EXE", "NON"}
STATUS = {"Questionable": 1, "Doubtful": 2, "Out": 3}
PRACTICE = {"Full Participation in Practice": 0, "Limited Participation in Practice": 1,
            "Did Not Participate In Practice": 2}
SOFT = "hamstring|groin|calf|quad|achilles"

GROUPS = {      # feature groups; the learning loop tests each one by leaving it out
    "form": ["pts_f", "pts_s", "pts_sd", "games", "pts_last", "season_avg", "season_games"],
    "usage": ["xfp_f", "xfp_s", "tgt_share_f", "tgt_share_s", "air_share_s", "carry_f", "carry_s", "tgt_f",
              "att_f", "snap_f", "snap_last", "fga_s"],
    "tracking": ["sep_s", "cushion_s", "ryoe_s", "cpoe_s"],
    "charting": ["yac_contact_s", "broken_s", "drop_s", "bad_throw_s", "pressured_s", "opp_pressure_s"],
    "role": ["depth_rank", "weeks_since_played", "is_starter_qb", "vac_targets", "vac_carries", "same_team"],
    "injury": ["report", "practice", "on_report", "soft_tissue", "reports_recent"],
    "opponent": ["opp_allowed_s", "opp_allowed_f", "opp_sacks_s", "opp_giveaways_s", "opp_qb_epa"],
    "market": ["implied", "opp_implied", "spread", "total"],
    "venue": ["home", "dome", "temp", "wind", "precip", "rest", "short_week", "turf", "neutral", "division", "kick_hour"],
    "quarterback": ["qb_epa", "qb_changed"],
    "team": ["team_pass_s", "team_rush_s", "team_points_s"],
    "bio": ["age", "experience", "draft_pick", "weight"],
}
FEATURES = [f for g in GROUPS.values() for f in g]


def tkey(d):
    return d.season * 100 + d.week


def past(rows, hist, by, cols):
    """Attach the latest value of cols from hist strictly before each row's week."""
    r = rows[["t", *by]].reset_index().sort_values("t")
    h = hist[["t", *by, *cols]].sort_values("t")
    m = pd.merge_asof(r, h, on="t", by=by, allow_exact_matches=False).set_index("index")
    return m[cols].reindex(rows.index)


def ewm(d, by, col, hl):
    return d.groupby(by)[col].transform(lambda x: x.ewm(halflife=hl, ignore_na=True).mean())


def team_games(con, first, last):
    g = pd.read_sql("SELECT * FROM games WHERE game_type='REG' AND season BETWEEN ? AND ?", con, params=(first, last))
    w = pd.read_sql("SELECT game_id, text_temp_f, text_wind_mph, precipitation FROM game_weather", con)
    f = pd.read_sql("SELECT game_id, kickoff_temp_f, wind_mph, precip_prob, fetched_at FROM weather_forecast", con)
    f = f.sort_values("fetched_at").drop_duplicates("game_id", keep="last").drop(columns="fetched_at")
    g = g.merge(w, "left", "game_id").merge(f, "left", "game_id")
    g["dome"] = g.roof.isin(["dome", "closed"]).astype(int)
    g["temp"] = g.text_temp_f.fillna(g.temp).fillna(g.kickoff_temp_f)
    g["wind"] = g.text_wind_mph.fillna(g.wind).fillna(g.wind_mph)
    g["precip"] = g.precipitation.fillna((g.precip_prob >= 50).where(g.precip_prob.notna()).astype(float))
    g.loc[g.dome == 1, ["temp", "wind", "precip"]] = [70.0, 0.0, 0.0]     # conditioned air, not missing
    g["turf"] = (~g.surface.fillna("").str.contains("grass")).astype(float).where(g.surface.fillna("") != "")
    g["neutral"] = (g.location == "Neutral").astype(int)
    g["kick_hour"] = pd.to_numeric(g.gametime.str[:2], errors="coerce")
    qb = pd.read_sql("SELECT game_id, team, qb_id FROM qb_first_dropback", con)
    first_qb = dict(zip(zip(qb.game_id, qb.team.replace(ALIAS)), qb.qb_id))
    out = []
    for me, op, sign in (("home", "away", 1), ("away", "home", -1)):
        x = g[["game_id", "season", "week", "gameday", "gametime", "dome", "temp", "wind", "precip", "turf", "neutral", "kick_hour"]].copy()
        x["team"], x["opponent"] = g[f"{me}_team"].replace(ALIAS), g[f"{op}_team"].replace(ALIAS)
        x["home"] = int(me == "home")
        x["division"], x["total"] = g.div_game, g.total_line
        x["spread"] = sign * g.spread_line                 # positive = favored
        x["implied"], x["opp_implied"] = (g.total_line + x.spread) / 2, (g.total_line - x.spread) / 2
        x["rest"] = g[f"{me}_rest"]
        x["score"], x["opp_score"] = g[f"{me}_score"], g[f"{op}_score"]
        x["qb"] = [first_qb.get(k) or s for k, s in zip(zip(x.game_id, x.team), g[f"{me}_qb_id"])]
        out.append(x)
    x = pd.concat(out, ignore_index=True)
    x["short_week"] = (x.rest <= 5).astype(int)
    x["t"] = tkey(x)
    return x.sort_values(["t", "team"], ignore_index=True)


def player_history(con, first, last):
    """One row per game a player appeared in, with post-game running averages."""
    s = pd.read_sql(
        "SELECT season, week, player_id, team, position, targets, target_share, air_yards_share, carries, attempts, fg_att, "
        "sacks_suffered, passing_epa, rushing_epa FROM player_stats_week WHERE season_type='REG' AND season BETWEEN ? AND ?",
        con, params=(first, last)).drop_duplicates(["season", "week", "player_id"])
    o = pd.read_sql("SELECT season, week, player_id, points FROM fantasy_outcome WHERE position<>'DEF'", con)
    x = pd.read_sql("SELECT season, week, player_id, expected_points AS xfp FROM fantasy_expected_week", con)
    ids = pd.read_sql("SELECT pfr_id, gsis_id FROM players WHERE pfr_id IS NOT NULL AND gsis_id IS NOT NULL", con)
    sn = pd.read_sql("SELECT season, week, pfr_player_id, offense_pct AS snap FROM snap_counts WHERE game_type='REG' AND offense_snaps>0", con)
    sn["player_id"] = sn.pfr_player_id.map(dict(zip(ids.pfr_id, ids.gsis_id)))
    sn = sn.dropna(subset="player_id").drop_duplicates(["season", "week", "player_id"])
    track = ["avg_separation", "avg_cushion", "rush_yards_over_expected_per_att", "completion_percentage_above_expectation",
             "rushing_yards_after_contact_avg", "rushing_broken_tackles", "receiving_broken_tackles", "receiving_drop_pct",
             "passing_bad_throw_pct", "times_pressured_pct"]
    n = pd.read_sql(f"SELECT season, week, player_id, metric, value FROM fantasy_tracking_week WHERE metric IN ({','.join('?' * len(track))})",
                    con, params=track)
    n = n.pivot_table(index=["season", "week", "player_id"], columns="metric", values="value").reset_index()
    n["broken"] = n[["rushing_broken_tackles", "receiving_broken_tackles"]].sum(axis=1, min_count=1)
    k = ["season", "week", "player_id"]
    h = s.merge(o, "inner", k).merge(x, "left", k).merge(sn[[*k, "snap"]], "left", k).merge(n, "left", k)
    h["team"] = h.team.replace(ALIAS)
    h["t"] = tkey(h)
    h = h.sort_values(["player_id", "t"], ignore_index=True)
    by = "player_id"
    for c in ("targets", "target_share", "air_yards_share", "carries", "attempts", "fg_att"):
        h[c] = h[c].fillna(0.0)
    for new, col, hl in (("pts_f", "points", FAST), ("pts_s", "points", SLOW), ("xfp_f", "xfp", FAST), ("xfp_s", "xfp", SLOW),
                         ("tgt_share_f", "target_share", FAST), ("tgt_share_s", "target_share", SLOW),
                         ("air_share_s", "air_yards_share", SLOW), ("carry_f", "carries", FAST), ("carry_s", "carries", SLOW),
                         ("tgt_f", "targets", FAST), ("att_f", "attempts", FAST), ("snap_f", "snap", FAST), ("fga_s", "fg_att", SLOW),
                         ("sep_s", "avg_separation", SLOW), ("cushion_s", "avg_cushion", SLOW),
                         ("ryoe_s", "rush_yards_over_expected_per_att", SLOW),
                         ("yac_contact_s", "rushing_yards_after_contact_avg", SLOW), ("broken_s", "broken", SLOW),
                         ("drop_s", "receiving_drop_pct", SLOW), ("bad_throw_s", "passing_bad_throw_pct", SLOW),
                         ("pressured_s", "times_pressured_pct", SLOW), ("cpoe_s", "completion_percentage_above_expectation", SLOW)):
        h[new] = ewm(h, by, col, hl)
    h["pts_sd"] = h.groupby(by)["points"].transform(lambda v: v.ewm(halflife=SLOW).std())
    h["games"] = h.groupby(by).cumcount() + 1
    h["pts_last"], h["snap_last"] = h.points, h.snap
    gs = h.groupby([by, "season"])["points"]
    h["season_games"] = gs.cumcount() + 1
    h["season_avg"] = gs.cumsum() / h.season_games
    h["last_team"], h["last_t"], h["last_season"] = h.team, h.t, h.season
    return h


def qb_values(h):
    """Running EPA per play for quarterbacks, shrunk toward zero with 150 plays."""
    q = h[h.position == "QB"].copy()
    q["epa"] = q.passing_epa.fillna(0) + q.rushing_epa.fillna(0)
    q["plays"] = q.attempts + q.sacks_suffered.fillna(0) + q.carries
    g = q.groupby("player_id")
    dec = lambda c: g[c].transform(lambda v: v.ewm(halflife=16, adjust=True).mean())
    n = g.cumcount() + 1
    q["qb_epa"] = dec("epa") * n.clip(upper=23) / (dec("plays") * n.clip(upper=23) + 150)
    return q[["t", "player_id", "qb_epa"]].rename(columns={"player_id": "qb"})


def depth(con, first, last, tg):
    """Best offensive depth-chart rank per player per week (weekly files to 2024, dated snapshots from 2025)."""
    a = pd.read_sql("SELECT season, week, club_code AS team, gsis_id AS player_id, position, depth_team AS r FROM depth_charts "
                    "WHERE dt IS NULL AND game_type='REG' AND position IN ('QB','RB','HB','FB','WR','TE','K') "
                    "AND season BETWEEN ? AND ?", con, params=(first, last))
    b = pd.read_sql("SELECT season, dt, team, gsis_id AS player_id, pos_abb AS position, pos_rank AS r, pos_slot FROM depth_charts "
                    "WHERE dt IS NOT NULL AND pos_abb IN ('QB','RB','FB','WR','TE','PK') AND season BETWEEN ? AND ?", con, params=(first, last))
    parts = [a[["season", "week", "team", "player_id", "r"]]] if len(a) else []
    if len(b):
        b["dt"], b["team"] = pd.to_datetime(b.dt, utc=True), b.team.replace(ALIAS)
        snaps = b[["season", "team", "dt"]].drop_duplicates().sort_values("dt")
        w = tg[tg.season.isin(b.season.unique())][["season", "week", "team", "gameday"]].copy()
        w["dt"] = pd.to_datetime(w.gameday, utc=True)      # last chart before the day of the game
        snaps["used"] = snaps.dt
        w = pd.merge_asof(w.sort_values("dt"), snaps, on="dt", by=["season", "team"], allow_exact_matches=False)
        parts.append(w[["season", "week", "team", "used"]].merge(b.rename(columns={"dt": "used"}), on=["season", "team", "used"])
                     [["season", "week", "team", "player_id", "r"]])
    d = pd.concat(parts, ignore_index=True).dropna()
    d["r"] = pd.to_numeric(d.r, errors="coerce")
    return d.groupby(["season", "week", "player_id"])["r"].min().rename("depth_rank").reset_index()


def candidates(con, first, last, tg):
    r = pd.read_sql("SELECT season, week, team, gsis_id AS player_id, full_name AS name, position, status FROM rosters_weekly "
                    "WHERE game_type='REG' AND gsis_id IS NOT NULL AND position IN ('QB','RB','HB','FB','WR','TE','K','PK') "
                    "AND season BETWEEN ? AND ?", con, params=(first, last))
    r["team"] = r.team.replace(ALIAS)
    # a week whose roster file is not out yet uses the latest published one
    for s, w in tg[["season", "week"]].drop_duplicates().itertuples(index=False):
        if s == last and not ((r.season == s) & (r.week == w)).any():
            have = r[(r.season == s) & (r.week < w)]
            if len(have):
                r = pd.concat([r, have[have.week == have.week.max()].assign(week=w)], ignore_index=True)
    r["position"] = r.position.replace({"HB": "RB", "FB": "RB", "PK": "K"})
    r["reserve"] = r.status.isin(RESERVE)
    r = r[r.status.isin(["ACT", "INA"]) | r.reserve]
    r = r.sort_values("reserve").drop_duplicates(["season", "week", "player_id"])
    return r.merge(tg, "inner", ["season", "week", "team"])


def injuries(con):
    i = pd.read_sql("SELECT season, week, gsis_id AS player_id, report_status, practice_status, report_primary_injury AS a, "
                    "practice_primary_injury AS b FROM injuries WHERE game_type='REG' AND gsis_id IS NOT NULL", con)
    i["report"] = i.report_status.map(STATUS).fillna(0)
    i["practice"] = i.practice_status.str.strip().map(PRACTICE)
    i["soft_tissue"] = i.a.fillna(i.b).fillna("").str.lower().str.contains(SOFT).astype(int)
    i["on_report"] = 1
    i = i.sort_values("report").drop_duplicates(["season", "week", "player_id"], keep="last")
    i["n"] = i.season * 18 + i.week
    i = i.sort_values(["player_id", "n"])
    i["reports_recent"] = sum((i.groupby("player_id")["n"].shift(k) >= i.n - 4).astype(int) for k in (1, 2, 3, 4))
    return i[["season", "week", "player_id", "report", "practice", "soft_tissue", "on_report", "reports_recent"]]


def team_history(con, tg):
    """Post-game running averages for each team: own tendencies and what its defense and offense give up."""
    t = pd.read_sql("SELECT season, week, team, attempts, carries, sacks_suffered, passing_interceptions, fumbles_lost_total "
                    "FROM team_stats_week WHERE season_type='REG'", con)
    t["team"] = t.team.replace(ALIAS)
    t = t.merge(tg[["season", "week", "team", "score", "t"]], "inner", ["season", "week", "team"]).sort_values(["team", "t"])
    t["give"] = t.passing_interceptions.fillna(0) + t.fumbles_lost_total.fillna(0)
    for new, c in (("team_pass_s", "attempts"), ("team_rush_s", "carries"), ("team_points_s", "score"),
                   ("opp_sacks_s", "sacks_suffered"), ("opp_giveaways_s", "give")):
        t[new] = ewm(t, "team", c, 8)
    return t


def pass_rush(con, first):
    """How often each defense has pressured the quarterback (share of dropbacks, PFR charting, 2018 on)."""
    r = pd.read_sql("SELECT s.season, s.week, s.opponent_team AS opponent, s.attempts AS n, t.value AS v FROM player_stats_week s "
                    "JOIN fantasy_tracking_week t ON t.season=s.season AND t.week=s.week AND t.player_id=s.player_id "
                    "AND t.metric='times_pressured_pct' WHERE s.season_type='REG' AND s.attempts > 0", con)
    r["opponent"], r["nv"] = r.opponent.replace(ALIAS), r.n * r.v
    g = r.groupby(["season", "week", "opponent"])[["n", "nv"]].sum().reset_index()
    g["rate"], g["t"] = g.nv / g.n, tkey(g)
    g = g.sort_values(["opponent", "t"])
    g["opp_pressure_s"] = ewm(g, "opponent", "rate", 8)
    return g


def allowed(con, first):
    """Points each defense gives up to a position, relative to that week's league average."""
    o = pd.read_sql("SELECT season, week, position, team, opponent, points FROM fantasy_outcome WHERE season>=?", con, params=(first,))
    o["opponent"] = o.opponent.replace(ALIAS)
    a = o.groupby(["season", "week", "opponent", "position"])["points"].sum().reset_index()
    a["rel"] = a.points - a.groupby(["season", "week", "position"])["points"].transform("mean")
    a["t"] = tkey(a)
    a = a.sort_values(["opponent", "position", "t"])
    by = ["opponent", "position"]
    a["opp_allowed_s"], a["opp_allowed_f"] = ewm(a, by, "rel", 10), ewm(a, by, "rel", 4)
    return a


def withdraw_dropped(pr):
    """A saved copy lists only positive projections, so a player missing from the team's newest pre-kickoff copy is now at zero."""
    newest = pr[pr.pregame == 1].groupby(["season", "week", "team"])["fetched_at"].max().rename("newest").reset_index()
    pr = pr.merge(newest, "left", ["season", "week", "team"])
    pr.loc[(pr.pregame == 1) & (pr.fetched_at < pr.newest), "sleeper"] = 0.0
    return pr.drop(columns=["team", "newest"])


def outcome_or_zero(d, boxed):
    """No box-score row means zero points, but only once the team's box scores have arrived; until then the result is unknown."""
    known = d.score.notna() & np.array([k in boxed for k in zip(d.season, d.week, d.team)], bool)
    return np.where(known, d.y.fillna(0.0), np.nan)


def build(con, first, last):
    start = first - 3                                     # history warm-up
    tg = team_games(con, start, last)
    h = player_history(con, start, last)
    c = candidates(con, first, last, tg)
    k = ["season", "week", "player_id"]
    hist = [f for g in ("form", "usage", "tracking", "charting") for f in GROUPS[g] if not f.startswith("opp_")] + ["last_team", "last_t", "last_season"]
    c = pd.concat([c, past(c, h, ["player_id"], hist)], axis=1)
    stale = c.last_season < c.season                      # season-to-date resets each year
    c.loc[stale, ["season_games"]] = 0
    c.loc[stale, "season_avg"] = np.nan
    order = {t: i for i, t in enumerate(sorted(tg.t.unique()))}
    c["weeks_since_played"] = (c.t.map(order) - c.last_t.map(order)).clip(upper=20)
    c["same_team"] = (c.last_team == c.team).astype(float).where(c.last_team.notna())
    c = c.merge(depth(con, first, last, tg), "left", k).merge(injuries(con), "left", k)
    c["report"], c["on_report"] = c.report.fillna(0), c.on_report.fillna(0)
    c["reports_recent"] = c.reports_recent.fillna(0)
    c["out"] = c.reserve | (c.report >= 2)

    # share of the offense left open by teammates who are out this week and played in the last six
    v = c[c.out & (c.weeks_since_played <= 6) & (c.same_team == 1)].groupby(["season", "week", "team"]).agg(
        vac_targets=("tgt_share_s", "sum"), vac_carries=("carry_s", "sum")).reset_index()
    c = c.merge(v, "left", ["season", "week", "team"])
    c[["vac_targets", "vac_carries"]] = c[["vac_targets", "vac_carries"]].fillna(0)

    # expected starter: the highest quarterback on the depth chart who is not out; last week's starter breaks ties
    q = c[(c.position == "QB") & ~c.out].copy()
    prev = past(q, tg[tg.score.notna()][["t", "team", "qb"]].rename(columns={"qb": "prev"}), ["team"], ["prev"])["prev"]
    q["is_prev"] = (q.player_id == prev).astype(int)
    q = q.sort_values(["depth_rank", "is_prev", "att_f"], ascending=[True, False, False], na_position="last")
    exp_qb = q.drop_duplicates(["season", "week", "team"]).set_index(["season", "week", "team"])["player_id"].to_dict()
    tg["actual_qb"], tg["qb"] = tg.qb, [exp_qb.get(k) for k in zip(tg.season, tg.week, tg.team)]
    c["qb"] = [exp_qb.get(k) for k in zip(c.season, c.week, c.team)]
    c["is_starter_qb"] = np.where(c.position == "QB", (c.player_id == c.qb).astype(float), np.nan)
    c = c[~c.out]                                         # ruled out or on reserve: forecast is zero, not modelled
    c = c[(c.weeks_since_played <= 6) | (c.depth_rank <= 2) | (c.is_starter_qb == 1)]
    b = pd.read_sql("SELECT gsis_id AS player_id, birth_date, rookie_season, draft_pick, weight, display_name FROM players", con)
    c = c.merge(b, "left", "player_id")
    c["age"] = (pd.to_datetime(c.gameday) - pd.to_datetime(c.birth_date, errors="coerce")).dt.days / 365.25
    c["experience"] = c.season - c.rookie_season
    c["name"] = c.display_name.fillna(c.name)
    y = pd.read_sql("SELECT season, week, player_id, points AS y FROM fantasy_outcome", con)
    c = c.merge(y, "left", k)
    boxed = set(con.execute("SELECT DISTINCT season, week, team FROM fantasy_outcome WHERE position<>'DEF'"))
    c["y"] = outcome_or_zero(c, {(s, w, ALIAS.get(t, t)) for s, w, t in boxed})

    # defenses
    d = tg[tg.season >= first].copy()
    d["player_id"], d["name"], d["position"] = d.team, d.team + " defense", "DEF"
    d = d.merge(y, "left", k)
    dh = pd.read_sql("SELECT season, week, player_id, points FROM fantasy_outcome WHERE position='DEF'", con)
    dh["t"] = tkey(dh)
    dh = dh.sort_values(["player_id", "t"])
    dh["pts_f"], dh["pts_s"] = ewm(dh, "player_id", "points", FAST), ewm(dh, "player_id", "points", SLOW)
    dh["pts_last"] = dh.points
    d = d.reset_index(drop=True)
    d = pd.concat([d, past(d, dh, ["player_id"], ["pts_f", "pts_s", "pts_last"])], axis=1)
    p = pd.concat([c, d], ignore_index=True)

    # team, opponent and quarterback history
    th = team_history(con, tg)
    p = pd.concat([p, past(p, th, ["team"], ["team_pass_s", "team_rush_s", "team_points_s"])], axis=1)
    p = pd.concat([p, past(p, th.drop(columns=["team"]).assign(opponent=th.team), ["opponent"], ["opp_sacks_s", "opp_giveaways_s"])], axis=1)
    p = pd.concat([p, past(p, pass_rush(con, start), ["opponent"], ["opp_pressure_s"])], axis=1)
    p = pd.concat([p, past(p, allowed(con, start), ["opponent", "position"], ["opp_allowed_s", "opp_allowed_f"])], axis=1)
    qv = qb_values(h)
    p["qb"] = p.qb.fillna("none")
    p["qb_epa"] = past(p, qv, ["qb"], ["qb_epa"])["qb_epa"]
    opp = tg[["game_id", "team", "qb"]].rename(columns={"team": "opponent", "qb": "oqb"})
    p = p.merge(opp, "left", ["game_id", "opponent"])
    p["oqb"] = p.oqb.fillna("none")
    p["opp_qb_epa"] = past(p, qv.rename(columns={"qb": "oqb"}), ["oqb"], ["qb_epa"])["qb_epa"].to_numpy()
    lastqb = tg[tg.score.notna()][["t", "team", "actual_qb"]].rename(columns={"actual_qb": "prev_qb"})
    p["prev_qb"] = past(p, lastqb, ["team"], ["prev_qb"])["prev_qb"]
    p["qb_changed"] = (p.prev_qb != p.qb).astype(float)

    pr = pd.read_sql("SELECT season, week, player_id, team, projected AS sleeper, updated_at, fetched_at, pregame FROM fantasy_projection "
                     "WHERE player_id IS NOT NULL", con)
    pr = pr.sort_values(["pregame", "fetched_at"]).drop_duplicates(k, keep="last")     # a pre-kickoff copy wins
    pr = withdraw_dropped(pr)
    p = p.merge(pr, "left", k)
    for f in FEATURES:
        p[f] = pd.to_numeric(p[f], errors="coerce").astype("float32")
    return p.sort_values(["t", "team", "player_id"], ignore_index=True)
