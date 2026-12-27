-- Fantasy forecasting tables, in their own file (fantasy.sqlite). NFL inputs (games, lines, weather, injuries,
-- snaps, rosters, depth charts, stats) are read from nfl_analytics.sqlite, attached read-only; nothing is stored twice.

CREATE TABLE IF NOT EXISTS main.source_snapshot (   -- one row per file this system fetched
  snapshot_id INTEGER PRIMARY KEY, source_name TEXT NOT NULL, url TEXT NOT NULL, fetched_at TEXT NOT NULL,
  sha256 TEXT NOT NULL, row_count INTEGER, note TEXT
);
CREATE TABLE IF NOT EXISTS main.update_log (run_at TEXT, step TEXT, status TEXT, detail TEXT);

CREATE TABLE IF NOT EXISTS main.fantasy_scoring (        -- the league's own scoring settings, from the Sleeper API
  season INTEGER, stat TEXT, points REAL, league_id TEXT, snapshot_id INTEGER, PRIMARY KEY (season, stat)
);

CREATE TABLE IF NOT EXISTS main.fantasy_player_id (      -- Sleeper id -> NFL gsis id, with where the link came from
  sleeper_id TEXT PRIMARY KEY, gsis_id TEXT, full_name TEXT, position TEXT, link_source TEXT
);

CREATE TABLE IF NOT EXISTS main.fantasy_outcome (        -- actual points under the current league scoring
  season INTEGER, week INTEGER, player_id TEXT,     -- gsis id, or team abbreviation for a defense
  position TEXT, team TEXT, opponent TEXT, game_id TEXT,
  points_nflverse REAL,                             -- scored from nflverse box scores (1999-present)
  points_sleeper REAL,                              -- scored from Sleeper box scores (2012-present)
  points REAL,                                      -- value used: nflverse for players, Sleeper for defenses
  PRIMARY KEY (season, week, player_id)
);

CREATE TABLE IF NOT EXISTS main.fantasy_projection (     -- Sleeper/Rotowire weekly projection under league scoring
  season INTEGER, week INTEGER, player_id TEXT, sleeper_id TEXT, team TEXT, projected REAL,
  updated_at TEXT,                                  -- Sleeper's own last-modified time
  fetched_at TEXT,                                  -- when this system read it
  pregame INTEGER,                                  -- 1 only when fetched before that team's kickoff
  PRIMARY KEY (season, week, sleeper_id, fetched_at)
);

CREATE TABLE IF NOT EXISTS main.fantasy_expected_week (  -- ffopportunity: points an average player scores on that usage
  season INTEGER, week INTEGER, player_id TEXT, position TEXT, team TEXT,
  pass_attempt REAL, rec_attempt REAL, rush_attempt REAL, rec_air_yards REAL,
  exp_pass_yards REAL, exp_rec_yards REAL, exp_rush_yards REAL,
  exp_pass_td REAL, exp_rec_td REAL, exp_rush_td REAL, exp_receptions REAL, exp_int REAL,
  expected_points REAL,                             -- the expected line, under league scoring
  PRIMARY KEY (season, week, player_id)
);

CREATE TABLE IF NOT EXISTS main.fantasy_tracking_week (  -- NFL Next Gen Stats tracking (2016-) and PFR charting (2018-)
  season INTEGER, week INTEGER, player_id TEXT, kind TEXT, metric TEXT, value REAL,
  PRIMARY KEY (season, week, player_id, kind, metric)
);

CREATE TABLE IF NOT EXISTS main.fantasy_variable (       -- the variable catalog, with measured coverage
  variable TEXT PRIMARY KEY, category TEXT, description TEXT, status TEXT, source TEXT,
  first_season INTEGER, last_season INTEGER, pct_filled REAL, note TEXT
);

CREATE TABLE IF NOT EXISTS main.fantasy_model (     -- every live model version
  model_id TEXT PRIMARY KEY, created_at TEXT, season INTEGER, week INTEGER, config_json TEXT, train_rows INTEGER
);

CREATE TABLE IF NOT EXISTS main.fantasy_forecast (       -- append-only ledger; loaded from the saved ledger files
  issued_at TEXT, season INTEGER, week INTEGER, player_id TEXT, player_name TEXT, position TEXT,
  team TEXT, opponent TEXT, kickoff_utc TEXT, model_id TEXT,
  forecast REAL, low10 REAL, high90 REAL, sleeper_projection REAL, own_model REAL, hybrid_model REAL, inputs_json TEXT,
  PRIMARY KEY (issued_at, season, week, player_id, model_id)
);

CREATE TABLE IF NOT EXISTS main.fantasy_learning (  -- every challenger tried, and the decision
  run_at TEXT, through_season INTEGER, through_week INTEGER, kind TEXT, champion TEXT, challenger TEXT, change TEXT,
  change_mse REAL, t REAL, weeks INTEGER, seasons_better INTEGER, seasons INTEGER, promoted INTEGER
);

CREATE TABLE IF NOT EXISTS main.fantasy_backtest (  -- out-of-sample forecasts for past weeks, rebuilt each run
  season INTEGER, week INTEGER, player_id TEXT, position TEXT, actual REAL, recent_average REAL, sleeper REAL,
  own REAL, hybrid REAL, blend REAL, low10 REAL, high90 REAL, PRIMARY KEY (season, week, player_id)
);

CREATE TABLE IF NOT EXISTS main.fantasy_score (     -- live forecasts scored against actual points
  season INTEGER, week INTEGER, position TEXT, n INTEGER, rmse REAL, rmse_sleeper REAL, mae REAL, mae_sleeper REAL,
  bias REAL, inside_range REAL, PRIMARY KEY (season, week, position)
);

CREATE TABLE IF NOT EXISTS main.fantasy_audit (          -- accuracy and coverage checks
  run_at TEXT, check_name TEXT, season INTEGER, compared INTEGER, mismatches INTEGER, detail TEXT
);
