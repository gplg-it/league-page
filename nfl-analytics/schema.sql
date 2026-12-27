-- NFL analytics database (SQLite). Every row traces to a source_snapshot row.
-- Tables marked "loaded" are filled by build_db.py; "derived" by model/patterns code.

CREATE TABLE IF NOT EXISTS source_snapshot (      -- loaded: one row per file fetched
  snapshot_id   INTEGER PRIMARY KEY,
  source_name   TEXT NOT NULL,                     -- e.g. nflverse_games
  url           TEXT NOT NULL,
  fetched_at    TEXT NOT NULL,                     -- UTC ISO-8601
  sha256        TEXT NOT NULL,
  row_count     INTEGER,
  note          TEXT
);

CREATE TABLE IF NOT EXISTS teams (                 -- loaded: nflverse teams_colors_logos.csv
  team_abbr TEXT PRIMARY KEY, team_name TEXT, team_nick TEXT,
  conference TEXT, division TEXT, snapshot_id INTEGER
);

CREATE TABLE IF NOT EXISTS games (                 -- loaded: nflverse games.csv (1999-present)
  game_id TEXT PRIMARY KEY, season INTEGER, game_type TEXT, week INTEGER,
  gameday TEXT, weekday TEXT, gametime TEXT,
  away_team TEXT, away_score INTEGER, home_team TEXT, home_score INTEGER,
  location TEXT, result INTEGER, total INTEGER, overtime INTEGER,
  away_rest INTEGER, home_rest INTEGER,
  away_moneyline INTEGER, home_moneyline INTEGER,
  spread_line REAL, away_spread_odds INTEGER, home_spread_odds INTEGER,
  total_line REAL, under_odds INTEGER, over_odds INTEGER,
  div_game INTEGER, roof TEXT, surface TEXT, temp REAL, wind REAL,
  away_qb_id TEXT, home_qb_id TEXT, away_qb_name TEXT, home_qb_name TEXT,
  away_coach TEXT, home_coach TEXT, referee TEXT, stadium_id TEXT, stadium TEXT,
  espn TEXT, pfr TEXT, snapshot_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_games_season_week ON games(season, week);

-- Coaches per game (one row per team per game), derived from games.
CREATE VIEW IF NOT EXISTS coach_games AS
  SELECT game_id, season, week, home_team AS team, home_coach AS coach, 1 AS is_home,
         result AS team_margin FROM games
  UNION ALL
  SELECT game_id, season, week, away_team, away_coach, 0, -result FROM games;

CREATE TABLE IF NOT EXISTS players (               -- loaded: nflverse players.csv
  gsis_id TEXT PRIMARY KEY, display_name TEXT, position TEXT, birth_date TEXT,
  height REAL, weight REAL, college_name TEXT, rookie_season INTEGER,
  draft_year INTEGER, draft_round INTEGER, draft_pick INTEGER, draft_team TEXT,
  latest_team TEXT, status TEXT, sleeper_id TEXT, espn_id TEXT, pfr_id TEXT,
  snapshot_id INTEGER
);

CREATE TABLE IF NOT EXISTS rosters_weekly (        -- loaded: nflverse roster_weekly_<season>.csv
  season INTEGER, week INTEGER, game_type TEXT, team TEXT, gsis_id TEXT,
  full_name TEXT, position TEXT, depth_chart_position TEXT, jersey_number TEXT,
  status TEXT, status_description_abbr TEXT, years_exp INTEGER, sleeper_id TEXT,
  pfr_id TEXT, snapshot_id INTEGER
);  -- no primary key: before 2016 a player can have several rows in one week; every published row is kept
CREATE INDEX IF NOT EXISTS ix_rost ON rosters_weekly(season, week, team);

CREATE TABLE IF NOT EXISTS snap_counts (           -- loaded: nflverse snap_counts_<season>.csv (2013-present)
  game_id TEXT, season INTEGER, game_type TEXT, week INTEGER, player TEXT, pfr_player_id TEXT,
  position TEXT, team TEXT, opponent TEXT, offense_snaps REAL, offense_pct REAL,
  defense_snaps REAL, defense_pct REAL, st_snaps REAL, st_pct REAL, snapshot_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_snap ON snap_counts(season, week, team);

CREATE TABLE IF NOT EXISTS game_weather (          -- loaded: gamebook weather text carried in nflverse play-by-play
  game_id TEXT PRIMARY KEY, season INTEGER, weather_text TEXT,
  text_temp_f REAL, text_humidity REAL, text_wind_mph REAL,  -- parsed from weather_text, NULL if absent
  precipitation INTEGER,                           -- 1 if the text names rain/snow/sleet/drizzle/showers (see weather.py)
  pbp_temp REAL, pbp_wind REAL, pbp_home_score INTEGER, pbp_away_score INTEGER,
  snapshot_id INTEGER
);

CREATE TABLE IF NOT EXISTS injuries (              -- loaded: nflverse injuries_<season>.csv (official weekly reports)
  season INTEGER, game_type TEXT, team TEXT, week INTEGER, gsis_id TEXT,
  position TEXT, full_name TEXT, report_primary_injury TEXT, report_secondary_injury TEXT,
  report_status TEXT, practice_primary_injury TEXT, practice_secondary_injury TEXT,
  practice_status TEXT, snapshot_id INTEGER
);
CREATE INDEX IF NOT EXISTS ix_inj ON injuries(season, week, team);

CREATE TABLE IF NOT EXISTS injury_status_snapshot ( -- loaded: Sleeper /v1/players/nfl, current status at fetch time
  fetched_at TEXT, sleeper_id TEXT, full_name TEXT, team TEXT, position TEXT,
  status TEXT, injury_status TEXT, injury_body_part TEXT, injury_start_date TEXT,
  depth_chart_position TEXT, depth_chart_order INTEGER, gsis_id TEXT, snapshot_id INTEGER
);

-- depth_charts, team_stats_week, player_stats_week: loaded by build_db.py with every column
-- exactly as nflverse publishes it, plus snapshot_id. From 2025 depth charts are timestamped; a team's chart
-- is stored only when it differs from that team's previous one, so no change is lost.

-- First quarterback to drop back for each team, from play-by-play. The schedule file's starter columns are
-- wrong in some games (see data_audit), so the model takes the starter from here once a game is played.
CREATE TABLE IF NOT EXISTS qb_first_dropback (     -- loaded: nflverse play_by_play_<season>.csv.gz
  game_id TEXT, season INTEGER, team TEXT, qb_id TEXT, qb_name TEXT, snapshot_id INTEGER,
  PRIMARY KEY (game_id, team)
);

CREATE TABLE IF NOT EXISTS weather_forecast (      -- loaded when a forecast source is reachable; empty otherwise
  game_id TEXT, fetched_at TEXT, source_url TEXT, kickoff_temp_f REAL,
  wind_mph REAL, precip_prob REAL, conditions TEXT, snapshot_id INTEGER,
  station TEXT, product TEXT, issued_utc TEXT, valid_utc TEXT
);

-- Betting lines as they stood at each fetch, so line movement is kept (games.spread_line holds only the latest).
CREATE TABLE IF NOT EXISTS line_snapshot (
  fetched_at TEXT, game_id TEXT, spread_line REAL, total_line REAL,
  home_moneyline REAL, away_moneyline REAL, snapshot_id INTEGER, PRIMARY KEY (fetched_at, game_id)
);

CREATE TABLE IF NOT EXISTS data_audit (            -- derived: accuracy and coverage checks (audit_history.py)
  run_at TEXT, check_name TEXT, season INTEGER, compared INTEGER, mismatches INTEGER, detail TEXT
);

CREATE TABLE IF NOT EXISTS team_adjustment (       -- derived: availability adjustment applied per team and week
  run_id INTEGER, team TEXT, week INTEGER, qb_points REAL, injury_points REAL, detail TEXT
);

CREATE TABLE IF NOT EXISTS model_run (             -- derived: one row per simulation run
  run_id INTEGER PRIMARY KEY, run_at TEXT, season INTEGER, through_game_count INTEGER,
  n_sims INTEGER, params_json TEXT, code_version TEXT
);

CREATE TABLE IF NOT EXISTS team_rating (           -- derived
  run_id INTEGER, team TEXT, market_rating REAL, results_rating REAL, blended_rating REAL
);

CREATE TABLE IF NOT EXISTS game_probability (      -- derived: pre-game probabilities for unplayed games
  run_id INTEGER, game_id TEXT, home_win_prob REAL, predicted_home_margin REAL, spread_line REAL
);

CREATE TABLE IF NOT EXISTS team_odds (             -- derived: simulation output
  run_id INTEGER, team TEXT, conference TEXT, division TEXT, wins REAL, losses REAL, ties REAL,
  mean_final_wins REAL, p_playoffs REAL, p_division REAL, p_top_seed REAL,
  p_div_round REAL, p_conf_champ_game REAL, p_super_bowl REAL, p_champion REAL
);

CREATE TABLE IF NOT EXISTS update_log (            -- one row per weekly update
  run_at TEXT, step TEXT, status TEXT, detail TEXT
);
