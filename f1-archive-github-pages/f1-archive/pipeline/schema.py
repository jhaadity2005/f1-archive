"""SQLite schema and index definitions for F1 ARCHIVE 1950-2026."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- Core Reference Tables
CREATE TABLE IF NOT EXISTS eras (
    era_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    start_year INTEGER NOT NULL,
    end_year INTEGER NOT NULL,
    engine_formula TEXT NOT NULL,
    key_rules TEXT NOT NULL,
    is_current_reset INTEGER NOT NULL DEFAULT 0,
    source_url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS constructor_lineages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lineage_id TEXT NOT NULL,
    base_location TEXT NOT NULL,
    canonical_name TEXT NOT NULL,
    constructor_ref TEXT NOT NULL,
    display_name TEXT NOT NULL,
    start_year INTEGER NOT NULL,
    end_year INTEGER NOT NULL,
    notes TEXT,
    source_url TEXT NOT NULL,
    UNIQUE(lineage_id, constructor_ref, start_year)
);

CREATE TABLE IF NOT EXISTS points_systems (
    regime_id TEXT PRIMARY KEY,
    start_year INTEGER NOT NULL,
    end_year INTEGER NOT NULL,
    gp_points_json TEXT NOT NULL,
    fastest_lap_pts REAL NOT NULL DEFAULT 0,
    sprint_points_json TEXT NOT NULL,
    best_n_wdc INTEGER NOT NULL DEFAULT 0,
    notes TEXT,
    source_url TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS engine_suppliers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    constructor_ref TEXT NOT NULL,
    constructor_name TEXT NOT NULL,
    engine_name TEXT NOT NULL,
    manufacturer TEXT NOT NULL,
    is_works INTEGER NOT NULL DEFAULT 0,
    source_url TEXT NOT NULL,
    UNIQUE(year, constructor_ref)
);

-- Core F1 Entities
CREATE TABLE IF NOT EXISTS drivers (
    driver_id TEXT PRIMARY KEY,
    code TEXT,
    number INTEGER,
    forename TEXT NOT NULL,
    surname TEXT NOT NULL,
    dob TEXT,
    nationality TEXT,
    wiki_url TEXT
);

CREATE TABLE IF NOT EXISTS constructors (
    constructor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    nationality TEXT,
    lineage_id TEXT,
    wiki_url TEXT
);

CREATE TABLE IF NOT EXISTS circuits (
    circuit_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    location TEXT,
    country TEXT NOT NULL,
    iso_a3 TEXT,
    lat REAL,
    lng REAL,
    length_km REAL
);

CREATE TABLE IF NOT EXISTS races (
    race_id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    round INTEGER NOT NULL,
    circuit_id TEXT NOT NULL REFERENCES circuits(circuit_id),
    name TEXT NOT NULL,
    date TEXT NOT NULL,
    month INTEGER NOT NULL,
    era_id TEXT REFERENCES eras(era_id),
    is_complete INTEGER NOT NULL DEFAULT 0,
    has_sprint INTEGER NOT NULL DEFAULT 0,
    total_laps INTEGER,
    race_distance_km REAL,
    UNIQUE(year, round)
);

CREATE TABLE IF NOT EXISTS status (
    status_id INTEGER PRIMARY KEY,
    status TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    constructor_id TEXT NOT NULL REFERENCES constructors(constructor_id),
    is_sprint INTEGER NOT NULL DEFAULT 0,
    grid INTEGER,
    position INTEGER,
    position_text TEXT,
    position_order INTEGER NOT NULL,
    points REAL NOT NULL DEFAULT 0,
    normalised_points REAL NOT NULL DEFAULT 0,
    laps INTEGER DEFAULT 0,
    time_ms INTEGER,
    fastest_lap_time_ms INTEGER,
    fastest_lap_speed_kmh REAL,
    derived_avg_speed_kmh REAL,
    status_id INTEGER REFERENCES status(status_id),
    status_text TEXT,
    is_dnf INTEGER NOT NULL DEFAULT 0,
    is_dsq INTEGER NOT NULL DEFAULT 0,
    is_shared_drive INTEGER NOT NULL DEFAULT 0,
    UNIQUE(race_id, driver_id, is_sprint, constructor_id)
);

CREATE TABLE IF NOT EXISTS qualifying (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    constructor_id TEXT NOT NULL REFERENCES constructors(constructor_id),
    position INTEGER,
    q1_ms INTEGER,
    q2_ms INTEGER,
    q3_ms INTEGER,
    PRIMARY KEY (race_id, driver_id)
);

CREATE TABLE IF NOT EXISTS lap_times (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    lap INTEGER NOT NULL,
    position INTEGER,
    milliseconds INTEGER,
    PRIMARY KEY (race_id, driver_id, lap)
);

CREATE TABLE IF NOT EXISTS pit_stops (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    stop INTEGER NOT NULL,
    lap INTEGER NOT NULL,
    duration_ms INTEGER,
    PRIMARY KEY (race_id, driver_id, stop)
);

CREATE TABLE IF NOT EXISTS standings_driver (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    points REAL NOT NULL,
    position INTEGER NOT NULL,
    wins INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (race_id, driver_id)
);

CREATE TABLE IF NOT EXISTS standings_constructor (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    constructor_id TEXT NOT NULL REFERENCES constructors(constructor_id),
    points REAL NOT NULL,
    position INTEGER NOT NULL,
    wins INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (race_id, constructor_id)
);

CREATE TABLE IF NOT EXISTS telemetry_summary (
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    top_speed_kmh REAL,
    min_speed_kmh REAL,
    avg_speed_kmh REAL,
    speed_trace_json TEXT,
    source_type TEXT NOT NULL CHECK (source_type IN ('telemetry', 'derived')),
    PRIMARY KEY (race_id, driver_id)
);

-- 2026 Live Forward-Test Prediction Log (never silently overwritten)
CREATE TABLE IF NOT EXISTS predictions_2026_log (
    prediction_id INTEGER PRIMARY KEY AUTOINCREMENT,
    race_id INTEGER NOT NULL REFERENCES races(race_id),
    driver_id TEXT NOT NULL REFERENCES drivers(driver_id),
    model_version TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    p_win REAL NOT NULL,
    p_podium REAL NOT NULL,
    expected_pos REAL NOT NULL,
    ci_low REAL NOT NULL,
    ci_high REAL NOT NULL,
    actual_pos INTEGER,
    scored_at_utc TEXT,
    UNIQUE(race_id, driver_id, model_version)
);

-- Precomputed Aggregate Tables
CREATE TABLE IF NOT EXISTS agg_season_meta (
    year INTEGER PRIMARY KEY,
    era_id TEXT,
    scheduled_rounds INTEGER NOT NULL,
    completed_rounds INTEGER NOT NULL,
    is_season_complete INTEGER NOT NULL,
    wdc_decided INTEGER NOT NULL DEFAULT 0,
    wcc_decided INTEGER NOT NULL DEFAULT 0,
    champion_driver_id TEXT,
    champion_constructor_id TEXT,
    max_available_driver_pts REAL NOT NULL DEFAULT 0,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agg_driver_career (
    driver_id TEXT PRIMARY KEY,
    first_year INTEGER,
    last_year INTEGER,
    starts INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    poles INTEGER NOT NULL DEFAULT 0,
    podiums INTEGER NOT NULL DEFAULT 0,
    fastest_laps INTEGER NOT NULL DEFAULT 0,
    dnfs INTEGER NOT NULL DEFAULT 0,
    official_points REAL NOT NULL DEFAULT 0,
    normalised_points REAL NOT NULL DEFAULT 0,
    win_rate REAL NOT NULL DEFAULT 0,
    podium_rate REAL NOT NULL DEFAULT 0,
    finish_rate REAL NOT NULL DEFAULT 0,
    avg_finish REAL,
    consistency_score REAL
);

CREATE TABLE IF NOT EXISTS agg_driver_season (
    year INTEGER NOT NULL,
    driver_id TEXT NOT NULL,
    era_id TEXT,
    starts INTEGER NOT NULL,
    wins INTEGER NOT NULL,
    poles INTEGER NOT NULL,
    podiums INTEGER NOT NULL,
    dnfs INTEGER NOT NULL,
    official_points REAL NOT NULL,
    normalised_points REAL NOT NULL,
    points_share REAL NOT NULL,
    win_rate REAL NOT NULL,
    pole_rate REAL NOT NULL,
    consistency_score REAL NOT NULL,
    dominance_index REAL NOT NULL,
    PRIMARY KEY (year, driver_id)
);

CREATE TABLE IF NOT EXISTS agg_driver_grid_stats (
    driver_id TEXT NOT NULL,
    grid_slot INTEGER NOT NULL,
    starts INTEGER NOT NULL,
    wins INTEGER NOT NULL,
    podiums INTEGER NOT NULL,
    win_prob REAL NOT NULL,
    win_ci_low REAL NOT NULL,
    win_ci_high REAL NOT NULL,
    podium_prob REAL NOT NULL,
    podium_ci_low REAL NOT NULL,
    podium_ci_high REAL NOT NULL,
    avg_places_gained REAL NOT NULL,
    PRIMARY KEY (driver_id, grid_slot)
);

CREATE TABLE IF NOT EXISTS agg_constructor_season (
    year INTEGER NOT NULL,
    constructor_id TEXT NOT NULL,
    lineage_id TEXT,
    era_id TEXT,
    starts INTEGER NOT NULL,
    wins INTEGER NOT NULL,
    podiums INTEGER NOT NULL,
    official_points REAL NOT NULL,
    normalised_points REAL NOT NULL,
    points_share REAL NOT NULL,
    PRIMARY KEY (year, constructor_id)
);

CREATE TABLE IF NOT EXISTS agg_race_excitement (
    race_id INTEGER PRIMARY KEY,
    year INTEGER NOT NULL,
    decade INTEGER NOT NULL,
    round INTEGER NOT NULL,
    race_name TEXT NOT NULL,
    position_changes INTEGER NOT NULL DEFAULT 0,
    lead_changes INTEGER NOT NULL DEFAULT 0,
    max_grid_gain INTEGER NOT NULL DEFAULT 0,
    winning_margin_ms INTEGER,
    excitement_score REAL NOT NULL
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_races_year_round ON races(year, round);
CREATE INDEX IF NOT EXISTS idx_races_era ON races(era_id);
CREATE INDEX IF NOT EXISTS idx_results_race_sprint ON results(race_id, is_sprint);
CREATE INDEX IF NOT EXISTS idx_results_driver ON results(driver_id);
CREATE INDEX IF NOT EXISTS idx_results_constructor ON results(constructor_id);
CREATE INDEX IF NOT EXISTS idx_qualifying_driver ON qualifying(driver_id);
CREATE INDEX IF NOT EXISTS idx_laptimes_race_lap ON lap_times(race_id, lap);
CREATE INDEX IF NOT EXISTS idx_pitstops_race ON pit_stops(race_id);
CREATE INDEX IF NOT EXISTS idx_engine_year ON engine_suppliers(year, manufacturer);
CREATE INDEX IF NOT EXISTS idx_agg_driver_season_year ON agg_driver_season(year, dominance_index DESC);
CREATE INDEX IF NOT EXISTS idx_agg_excitement_decade ON agg_race_excitement(decade, excitement_score DESC);
"""


def init_db(db_path: str | Path) -> sqlite3.Connection:
    """Create database file, tables, and indexes."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn
