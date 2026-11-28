"""FastAPI backend for F1 ARCHIVE 1950-2026 (Phase 1 core endpoints)."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = Path(os.environ.get("F1_ARCHIVE_DB", ROOT_DIR / "data" / "f1_archive.sqlite"))

app = FastAPI(
    title="F1 ARCHIVE 1950-2026 API",
    version="0.1.0",
    description="Analytics and ML API covering Formula 1 World Championship data (1950-2026).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _get_conn() -> sqlite3.Connection:
    db_path = Path(os.environ.get("F1_ARCHIVE_DB", str(DEFAULT_DB)))
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _season_2026_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM agg_season_meta WHERE year = 2026").fetchone()
    if not row:
        return {
            "year": 2026,
            "completed_rounds": 0,
            "scheduled_rounds": 0,
            "is_season_complete": False,
            "wdc_decided": False,
            "wcc_decided": False,
            "champion_driver_id": None,
            "champion_constructor_id": None,
            "badge": "2026 awaiting live ingestion",
        }
    comp = row["completed_rounds"]
    sched = row["scheduled_rounds"]
    return {
        "year": 2026,
        "completed_rounds": comp,
        "scheduled_rounds": sched,
        "is_season_complete": bool(row["is_season_complete"]),
        "wdc_decided": bool(row["wdc_decided"]),
        "wcc_decided": bool(row["wcc_decided"]),
        "champion_driver_id": row["champion_driver_id"] if row["wdc_decided"] else None,
        "champion_constructor_id": row["champion_constructor_id"] if row["wcc_decided"] else None,
        "badge": f"2026 in progress: {comp} of {sched} rounds" if comp < sched else f"2026 complete: {comp} rounds",
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    conn = _get_conn()
    try:
        eras_cnt = conn.execute("SELECT COUNT(*) FROM eras").fetchone()[0]
        races_cnt = conn.execute("SELECT COUNT(*) FROM races").fetchone()[0]
        return {"status": "ok", "eras": eras_cnt, "races": races_cnt, "season_2026": _season_2026_meta(conn)}
    finally:
        conn.close()


@app.get("/api/overview")
def overview() -> dict[str, Any]:
    conn = _get_conn()
    try:
        seasons = conn.execute("SELECT COUNT(DISTINCT year) FROM races WHERE is_complete = 1").fetchone()[0]
        races = conn.execute("SELECT COUNT(*) FROM races WHERE is_complete = 1").fetchone()[0]
        drivers = conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0]
        constructors = conn.execute("SELECT COUNT(*) FROM constructors").fetchone()[0]
        eras = [dict(r) for r in conn.execute("SELECT * FROM eras ORDER BY start_year ASC").fetchall()]
        return {
            "meta": {
                "season_2026_status": _season_2026_meta(conn),
                "data_availability": {
                    "qualifying": "1994+",
                    "lap_times": "1996+",
                    "pit_stops": "2011+",
                    "telemetry_speed": "2018+",
                    "sprints": "2021+",
                },
            },
            "hero_stats": {
                "seasons": seasons,
                "races": races,
                "drivers": drivers,
                "constructors": constructors,
            },
            "eras": eras,
        }
    finally:
        conn.close()


@app.get("/api/eras")
def get_eras() -> dict[str, Any]:
    conn = _get_conn()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM eras ORDER BY start_year ASC").fetchall()]
        return {"eras": rows}
    finally:
        conn.close()


@app.get("/api/lineages")
def get_lineages() -> dict[str, Any]:
    conn = _get_conn()
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM constructor_lineages ORDER BY lineage_id, start_year ASC"
            ).fetchall()
        ]
        return {"lineages": rows}
    finally:
        conn.close()


@app.get("/api/engine-suppliers")
def get_engine_suppliers(year: int | None = Query(default=None)) -> dict[str, Any]:
    conn = _get_conn()
    try:
        if year is not None:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM engine_suppliers WHERE year = ? ORDER BY manufacturer, constructor_name",
                    (year,),
                ).fetchall()
            ]
        else:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM engine_suppliers ORDER BY year DESC, manufacturer, constructor_name"
                ).fetchall()
            ]
        return {"engine_suppliers": rows}
    finally:
        conn.close()


@app.get("/api/search")
def global_search(q: str = Query(min_length=1, max_length=64)) -> dict[str, Any]:
    conn = _get_conn()
    pattern = f"%{q.strip()}%"
    try:
        drivers = [
            dict(r)
            for r in conn.execute(
                "SELECT driver_id, forename, surname, code, nationality FROM drivers "
                "WHERE forename LIKE ? OR surname LIKE ? OR code LIKE ? LIMIT 8",
                (pattern, pattern, pattern),
            ).fetchall()
        ]
        constructors = [
            dict(r)
            for r in conn.execute(
                "SELECT constructor_id, name, nationality, lineage_id FROM constructors "
                "WHERE name LIKE ? LIMIT 8",
                (pattern,),
            ).fetchall()
        ]
        circuits = [
            dict(r)
            for r in conn.execute(
                "SELECT circuit_id, name, location, country FROM circuits "
                "WHERE name LIKE ? OR country LIKE ? OR location LIKE ? LIMIT 8",
                (pattern, pattern, pattern),
            ).fetchall()
        ]
        races = [
            dict(r)
            for r in conn.execute(
                "SELECT race_id, year, round, name, date, is_complete FROM races "
                "WHERE name LIKE ? OR CAST(year AS TEXT) LIKE ? ORDER BY year DESC, round DESC LIMIT 8",
                (pattern, pattern),
            ).fetchall()
        ]
        return {"query": q, "drivers": drivers, "constructors": constructors, "circuits": circuits, "races": races}
    finally:
        conn.close()
