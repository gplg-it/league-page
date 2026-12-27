"""Score box-score lines with the league's own Sleeper settings."""
import numpy as np
import pandas as pd

LEAGUE_ID = "1399924711089033216"   # The League 2.0 on Sleeper, 2026 season


def dot(stats, settings):
    """Sleeper's rule: every stat the league scores, times its value."""
    return sum(v * settings[k] for k, v in (stats or {}).items()
               if k in settings and isinstance(v, (int, float)))


def score_nflverse(d, s):
    """League points for nflverse player_stats_week rows. s: settings dict (missing key = not scored)."""
    g = lambda c: d[c].fillna(0).astype(float) if c in d else pd.Series(0.0, index=d.index)
    p = lambda k: float(s.get(k, 0.0))
    pts = (g("passing_yards") * p("pass_yd") + g("passing_tds") * p("pass_td")
           + g("passing_interceptions") * p("pass_int") + g("sacks_suffered") * p("pass_sack")
           + g("passing_2pt_conversions") * p("pass_2pt")
           + g("rushing_yards") * p("rush_yd") + g("rushing_tds") * p("rush_td")
           + g("rushing_2pt_conversions") * p("rush_2pt")
           + g("receptions") * p("rec") + g("receiving_yards") * p("rec_yd")
           + g("receiving_tds") * p("rec_td") + g("receiving_2pt_conversions") * p("rec_2pt")
           + g("fumbles_total") * p("fum") + g("fumbles_lost_total") * p("fum_lost")
           + g("kickoff_return_yards") * p("kr_yd") + g("punt_return_yards") * p("pr_yd")
           + g("special_teams_tds") * p("st_td") + g("fumble_recovery_tds") * p("fum_rec_td"))
    # Yardage bonuses are bands: a 210-yard game earns the 200 bonus only.
    for col, key in (("rushing_yards", "rush_yd"), ("receiving_yards", "rec_yd")):
        y = g(col)
        pts += np.where(y >= 200, p(f"bonus_{key}_200"), np.where(y >= 100, p(f"bonus_{key}_100"), 0))
    y = g("passing_yards")
    pts += np.where(y >= 400, p("bonus_pass_yd_400"), np.where(y >= 300, p("bonus_pass_yd_300"), 0))
    for band in ("0_19", "20_29", "30_39", "40_49"):
        pts += g(f"fg_made_{band}") * p(f"fgm_{band}") + g(f"fg_missed_{band}") * p(f"fgmiss_{band}")
    pts += (g("fg_made_50_59") + g("fg_made_60_")) * p("fgm_50p")
    pts += (g("fg_missed_50_59") + g("fg_missed_60_")) * p("fgmiss_50p")
    # Sleeper counts a blocked field goal as a miss from its distance; nflverse lists blocks separately.
    if "fg_blocked_list" in d:
        def blocked(v):
            t = 0.0
            for x in str(v).split(";") if isinstance(v, str) else ([v] if pd.notna(v) else []):
                yd = float(x)
                t += p("fgmiss_50p" if yd >= 50 else f"fgmiss_{('0_19', '20_29', '30_39', '40_49')[max(int(yd // 10) - 1, 0)]}")
            return t
        pts += d["fg_blocked_list"].map(blocked)
    pts += g("pat_made") * p("xpm") + g("pat_missed") * p("xpmiss")
    return pts.round(4)


def score_defense(d, s):
    """Team-defense points from nflverse team_stats_week rows plus points_allowed (final score against).

    Close to Sleeper's rule but not identical: Sleeper splits special-teams fumbles out at a lower value
    and leaves some opponent return scores out of points allowed. Used where Sleeper has no box score.
    """
    g = lambda c: d[c].fillna(0).astype(float)
    p = lambda k: float(s.get(k, 0.0))
    pts = (g("def_sacks") * p("sack") + g("def_interceptions") * p("int") + g("fumble_recovery_opp") * p("fum_rec")
           + g("def_fumbles_forced") * p("ff") + (g("def_tds") + g("fumble_recovery_tds")) * p("def_td")
           + g("special_teams_tds") * p("def_st_td") + g("def_safeties") * p("safe")
           + (g("def_punt_blocks") + g("def_pat_blocks") + g("def_fg_blocks")) * p("blk_kick")
           + g("def_interception_yards") * p("int_ret_yd") + g("fumble_recovery_yards_opp") * p("fum_ret_yd"))
    a = d["points_allowed"]
    bands = [(a == 0, "0"), (a.between(1, 6), "1_6"), (a.between(7, 13), "7_13"), (a.between(14, 20), "14_20"),
             (a.between(21, 27), "21_27"), (a.between(28, 34), "28_34"), (a >= 35, "35p")]
    return (pts + np.select([b for b, _ in bands], [p(f"pts_allow_{k}") for _, k in bands], np.nan)).round(4)


def score_expected(d, s):
    """League points for an expected line (ffopportunity). No yardage bonuses, sacks or fumbles."""
    g = lambda c: d[c].fillna(0).astype(float)
    p = lambda k: float(s.get(k, 0.0))
    return (g("exp_pass_yards") * p("pass_yd") + g("exp_pass_td") * p("pass_td") + g("exp_int") * p("pass_int")
            + g("exp_receptions") * p("rec") + g("exp_rec_yards") * p("rec_yd") + g("exp_rec_td") * p("rec_td")
            + g("exp_rush_yards") * p("rush_yd") + g("exp_rush_td") * p("rush_td")).round(4)
