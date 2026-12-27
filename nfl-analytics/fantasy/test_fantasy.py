"""Checks that need no network. The leak test needs the two databases built.

    python3 -m pytest nfl-analytics/fantasy/test_fantasy.py
"""
import os
import sys

import numpy as np
import pandas as pd
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import db  # noqa: E402
import forecast_model as M  # noqa: E402
import panel  # noqa: E402
from run import as_used  # noqa: E402
from league_test import best_lineup  # noqa: E402
from scoring import dot, score_nflverse  # noqa: E402

S = {"rush_yd": 0.1, "bonus_rush_yd_100": 2.5, "bonus_rush_yd_200": 3.0, "fgmiss_40_49": -1.0, "fgmiss_30_39": -2.0, "fgm_50p": 5.0}


def test_yardage_bonus_is_a_band():
    d = pd.DataFrame({"rushing_yards": [99, 100, 206]})
    assert score_nflverse(d, S).tolist() == pytest.approx([9.9, 12.5, 23.6])


def test_blocked_kicks_count_as_misses():
    d = pd.DataFrame({"fg_blocked_list": [np.nan, "36", "46;33"], "fg_made_50_59": [1, 0, 0]})
    assert score_nflverse(d, S).tolist() == pytest.approx([5.0, -2.0, -3.0])


def test_unscored_stats_are_ignored():
    assert dot({"rush_yd": 50, "rush_att": 20}, S) == 5.0


def test_lineup_uses_flex_for_the_best_leftover():
    p = [(10, "RB", "a"), (9, "RB", "b"), (8, "WR", "c"), (7, "WR", "d")]
    assert {x[2] for x in best_lineup(p, ["FLEX", "RB", "WR"])} == {"a", "b", "c"}


def test_blend_weights_sum_to_one_and_find_the_better_forecast():
    rng = np.random.default_rng(0)
    y = rng.normal(10, 5, 5000)
    d = pd.DataFrame({"position": "RB", "y": y, "sleeper": y + rng.normal(0, 1, 5000), "own": y + rng.normal(0, 6, 5000),
                      "hybrid": y + rng.normal(0, 6, 5000)})
    w = M.blend_weights(d)["RB"]
    assert sum(w) == pytest.approx(1, abs=1e-3) and w[0] > 0.8


def test_promotion_needs_a_clear_repeated_gain():
    assert not M.promote({"t": -2.0, "seasons_better": 8, "seasons": 8})
    assert not M.promote({"t": -4.0, "seasons_better": 4, "seasons": 8})
    assert M.promote({"t": -3.0, "seasons_better": 6, "seasons": 8})


def test_adopted_change_counts_only_after_its_adoption():
    t = pd.Series([202601, 202602, 202603, 202604])
    new, mid, old = (pd.Series([float(v)] * 4) for v in (3, 2, 1))
    assert as_used(t, new, [(202601, old), (202603, mid)]).tolist() == [1, 2, 2, 3]
    assert as_used(t, new, []).tolist() == [3, 3, 3, 3]


def test_projection_dropped_from_the_newest_copy_becomes_zero():
    pr = pd.DataFrame({"season": 2026, "week": 16, "team": ["KC", "KC", "BUF", "KC"], "player_id": list("abcd"), "sleeper": [9.0, 8.0, 7.0, 6.0],
                       "fetched_at": ["1", "2", "1", "1"], "pregame": [1, 1, 1, 0]})
    assert panel.withdraw_dropped(pr).sleeper.tolist() == [0, 8, 7, 6]


def test_result_is_unknown_until_the_box_scores_arrive():
    d = pd.DataFrame({"season": 2026, "week": 16, "team": ["KC", "KC", "BUF", "MIA"], "score": [20, 20, 17, np.nan], "y": [5.0, np.nan, np.nan, np.nan]})
    y = panel.outcome_or_zero(d, {(2026, 16, "KC")})
    assert y[:2].tolist() == [5, 0] and np.isnan(y[2:]).all()


@pytest.mark.skipif(not (os.path.exists(db.FANTASY_DB) and os.path.exists(db.NFL_DB)), reason="databases not built")
def test_inputs_do_not_change_when_the_week_and_everything_after_it_is_erased():
    season, week = 2024, 10
    full = panel.build(db.connect(), season, season)
    con = db.connect()
    late = f"(season > {season} OR (season = {season} AND week >= {week}))"
    for t in ("player_stats_week", "team_stats_week", "snap_counts", "fantasy_outcome", "fantasy_expected_week", "fantasy_tracking_week"):
        con.execute(f"CREATE TEMP TABLE {t} AS SELECT * FROM {t} WHERE NOT {late}")
    con.execute(f"CREATE TEMP TABLE qb_first_dropback AS SELECT q.* FROM qb_first_dropback q JOIN games g USING (game_id) WHERE NOT (g.season > {season} OR (g.season = {season} AND g.week >= {week}))")
    con.execute("CREATE TEMP TABLE games AS SELECT * FROM games")
    con.execute(f"UPDATE temp.games SET home_score=NULL, away_score=NULL, result=NULL, total=NULL, home_qb_id=NULL, away_qb_id=NULL WHERE {late}")
    cut = panel.build(con, season, season)
    k = ["season", "week", "player_id"]
    pick = lambda d: d[(d.season == season) & (d.week == week)].set_index(k)[panel.FEATURES].sort_index()
    a, b = pick(full), pick(cut)
    assert len(a) > 300
    pd.testing.assert_frame_equal(a, b)
