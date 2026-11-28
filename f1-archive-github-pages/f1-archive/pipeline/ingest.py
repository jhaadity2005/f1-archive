"""One-command ingestion CLI and Data-Quality Report for F1 ARCHIVE 1950-2026.

Usage:
    python3 -m pipeline.ingest --mode curated
    python3 -m pipeline.ingest --mode kaggle --kaggle-dir data/raw/kaggle
    python3 -m pipeline.ingest --mode live --start-year 2025 --end-year 2026
"""
from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path
from typing import Any

from pipeline.aggregates import rebuild_all_aggregates
from pipeline.jolpica_client import JolpicaClient
from pipeline.schema import init_db
from pipeline.telemetry import build_speed_record, extract_fastf1_race_telemetry

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT_DIR / "data" / "f1_archive.sqlite"
CURATED_DIR = ROOT_DIR / "data" / "curated"


def _era_for_year(conn: sqlite3.Connection, year: int) -> str | None:
    row = conn.execute(
        "SELECT era_id FROM eras WHERE ? BETWEEN start_year AND end_year LIMIT 1",
        (year,),
    ).fetchone()
    return row["era_id"] if row else None


def load_curated_tables(conn: sqlite3.Connection, curated_dir: Path = CURATED_DIR) -> dict[str, int]:
    """Load verified curated reference CSVs (eras, lineages, points systems, engine suppliers)."""
    counts: dict[str, int] = {}

    with (curated_dir / "eras.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT OR REPLACE INTO eras
            (era_id, label, start_year, end_year, engine_formula, key_rules, is_current_reset, source_url)
            VALUES (:era_id, :label, :start_year, :end_year, :engine_formula, :key_rules, :is_current_reset, :source_url)
            """,
            rows,
        )
        counts["eras"] = len(rows)

    with (curated_dir / "constructor_lineages.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT OR REPLACE INTO constructor_lineages
            (lineage_id, base_location, canonical_name, constructor_ref, display_name, start_year, end_year, notes, source_url)
            VALUES (:lineage_id, :base_location, :canonical_name, :constructor_ref, :display_name, :start_year, :end_year, :notes, :source_url)
            """,
            rows,
        )
        counts["constructor_lineages"] = len(rows)

    with (curated_dir / "points_systems.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
        conn.executemany(
            """
            INSERT OR REPLACE INTO points_systems
            (regime_id, start_year, end_year, gp_points_json, fastest_lap_pts, sprint_points_json, best_n_wdc, notes, source_url)
            VALUES (:regime_id, :start_year, :end_year, :gp_points_json, :fastest_lap_pts, :sprint_points_json, :best_n_wdc, :notes, :source_url)
            """,
            rows,
        )
        counts["points_systems"] = len(rows)

    expanded_engines: list[tuple[Any, ...]] = []
    with (curated_dir / "engine_suppliers.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for yr in range(int(row["season_start"]), int(row["season_end"]) + 1):
                expanded_engines.append(
                    (
                        yr,
                        row["constructor_ref"],
                        row["constructor_name"],
                        row["engine_name"],
                        row["manufacturer"],
                        int(row["is_works"]),
                        row["source_url"],
                    )
                )
    conn.executemany(
        """
        INSERT OR REPLACE INTO engine_suppliers
        (year, constructor_ref, constructor_name, engine_name, manufacturer, is_works, source_url)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        expanded_engines,
    )
    counts["engine_suppliers"] = len(expanded_engines)
    conn.commit()
    return counts


def ingest_jolpica_season(
    conn: sqlite3.Connection,
    client: JolpicaClient,
    year: int,
    only_rounds: set[int] | None = None,
    with_telemetry: bool = False,
) -> int:
    """Ingest schedule, results, sprints, qualifying, and pit stops for a season from Jolpica-F1."""
    schedule = client.get_season_schedule(year)
    era_id = _era_for_year(conn, year)
    ingested_rounds = 0

    for race in schedule:
        rnd = int(race["round"])
        if only_rounds is not None and rnd not in only_rounds:
            continue

        circuit = race["Circuit"]
        loc = circuit.get("Location", {})
        conn.execute(
            """
            INSERT OR IGNORE INTO circuits (circuit_id, name, location, country, lat, lng)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                circuit["circuitId"],
                circuit["circuitName"],
                loc.get("locality"),
                loc.get("country", "Unknown"),
                float(loc["lat"]) if loc.get("lat") else None,
                float(loc["long"]) if loc.get("long") else None,
            ),
        )

        race_date = race["date"]
        month = int(race_date.split("-")[1])
        race_id = year * 100 + rnd

        results_races = client.get_round_results(year, rnd)
        gp_results = results_races[0].get("Results", []) if results_races else []
        is_complete = 1 if len(gp_results) > 0 else 0

        sprint_races = client.get_round_sprint(year, rnd) if year >= 2021 else []
        sprint_results = sprint_races[0].get("SprintResults", []) if sprint_races else []
        has_sprint = 1 if len(sprint_results) > 0 or "Sprint" in race else 0

        conn.execute(
            """
            INSERT OR REPLACE INTO races
            (race_id, year, round, circuit_id, name, date, month, era_id, is_complete, has_sprint)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (race_id, year, rnd, circuit["circuitId"], race["raceName"], race_date, month, era_id, is_complete, has_sprint),
        )

        if not is_complete:
            continue

        ingested_rounds += 1
        tel_map = extract_fastf1_race_telemetry(year, rnd) if with_telemetry and year >= 2018 else {}

        for is_sprint, entries in ((0, gp_results), (1, sprint_results)):
            for res in entries:
                drv = res["Driver"]
                con = res["Constructor"]
                conn.execute(
                    """
                    INSERT OR IGNORE INTO drivers (driver_id, code, number, forename, surname, dob, nationality, wiki_url)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        drv["driverId"],
                        drv.get("code"),
                        int(drv["permanentNumber"]) if drv.get("permanentNumber") else None,
                        drv["givenName"],
                        drv["familyName"],
                        drv.get("dateOfBirth"),
                        drv.get("nationality"),
                        drv.get("url"),
                    ),
                )
                lineage = conn.execute(
                    "SELECT lineage_id FROM constructor_lineages WHERE constructor_ref = ? LIMIT 1",
                    (con["constructorId"],),
                ).fetchone()
                conn.execute(
                    """
                    INSERT OR IGNORE INTO constructors (constructor_id, name, nationality, lineage_id, wiki_url)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        con["constructorId"],
                        con["name"],
                        con.get("nationality"),
                        lineage["lineage_id"] if lineage else None,
                        con.get("url"),
                    ),
                )

                pos_text = str(res.get("positionText", ""))
                pos_order = int(res["position"])
                is_dsq = 1 if pos_text.upper() in {"D", "DSQ"} else 0
                status_text = res.get("status", "Finished")
                is_dnf = 0 if (status_text == "Finished" or status_text.startswith("+")) else 1
                pos_val = pos_order if (not is_dsq and pos_text.isdigit()) else None
                time_ms = int(res["Time"]["millis"]) if res.get("Time", {}).get("millis") else None
                fl_speed = (
                    float(res["FastestLap"]["AverageSpeed"]["speed"])
                    if res.get("FastestLap", {}).get("AverageSpeed", {}).get("speed")
                    else None
                )

                conn.execute(
                    """
                    INSERT OR REPLACE INTO results (
                        race_id, driver_id, constructor_id, is_sprint, grid, position,
                        position_text, position_order, points, laps, time_ms,
                        fastest_lap_speed_kmh, status_text, is_dnf, is_dsq
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        race_id,
                        drv["driverId"],
                        con["constructorId"],
                        is_sprint,
                        int(res["grid"]) if res.get("grid") is not None else None,
                        pos_val,
                        pos_text,
                        pos_order,
                        float(res.get("points", 0.0)),
                        int(res.get("laps", 0)),
                        time_ms,
                        fl_speed,
                        status_text,
                        is_dnf,
                        is_dsq,
                    ),
                )

                if is_sprint == 0:
                    code_key = (drv.get("code") or "").lower()
                    speed_rec = build_speed_record(
                        year=year,
                        distance_km=None,
                        time_ms=time_ms,
                        circuit_length_km=None,
                        fastest_lap_ms=None,
                        telemetry_payload=tel_map.get(code_key),
                    )
                    if speed_rec["avg_speed_kmh"] is not None or speed_rec["top_speed_kmh"] is not None:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO telemetry_summary
                            (race_id, driver_id, top_speed_kmh, min_speed_kmh, avg_speed_kmh, speed_trace_json, source_type)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                race_id,
                                drv["driverId"],
                                speed_rec["top_speed_kmh"],
                                speed_rec["min_speed_kmh"],
                                speed_rec["avg_speed_kmh"],
                                speed_rec["speed_trace_json"],
                                speed_rec["source_type"],
                            ),
                        )

    conn.commit()
    return ingested_rounds


def print_data_quality_report(conn: sqlite3.Connection) -> str:
    """Print and return a structured Data-Quality Report after ingestion."""
    tables = [
        "eras", "constructor_lineages", "points_systems", "engine_suppliers",
        "drivers", "constructors", "circuits", "races", "results",
        "qualifying", "lap_times", "pit_stops", "telemetry_summary",
        "agg_season_meta", "agg_driver_season", "agg_race_excitement",
    ]
    lines = ["=== F1 ARCHIVE 1950-2026 DATA-QUALITY REPORT ==="]
    for tbl in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        lines.append(f"  {tbl:<24}: {cnt:>8} rows")

    null_grid = conn.execute("SELECT COUNT(*) FROM results WHERE grid IS NULL").fetchone()[0]
    dsq_cnt = conn.execute("SELECT COUNT(*) FROM results WHERE is_dsq = 1").fetchone()[0]
    shared_cnt = conn.execute("SELECT COUNT(*) FROM results WHERE is_shared_drive = 1").fetchone()[0]
    lines.append(f"  Missing grid values     : {null_grid:>8}")
    lines.append(f"  Disqualifications (DSQ) : {dsq_cnt:>8}")
    lines.append(f"  Shared drives (1950s)   : {shared_cnt:>8}")

    s2026 = conn.execute("SELECT * FROM agg_season_meta WHERE year = 2026").fetchone()
    if s2026:
        lines.append(
            f"  2026 Status             : {s2026['completed_rounds']} of {s2026['scheduled_rounds']} rounds "
            f"(WDC decided={bool(s2026['wdc_decided'])}, WCC decided={bool(s2026['wcc_decided'])})"
        )
    else:
        lines.append("  2026 Status             : No 2026 race rows ingested yet (curated metadata ready)")

    report = "\n".join(lines)
    print(report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest F1 Archive 1950-2026 database")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--mode", choices=["curated", "live"], default="curated")
    parser.add_argument("--start-year", type=int, default=1950)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument("--with-telemetry", action="store_true")
    args = parser.parse_args()

    conn = init_db(args.db)
    load_curated_tables(conn)

    if args.mode == "live":
        client = JolpicaClient()
        for yr in range(args.start_year, args.end_year + 1):
            ingest_jolpica_season(conn, client, yr, with_telemetry=args.with_telemetry)

    rebuild_all_aggregates(conn)
    print_data_quality_report(conn)
    conn.close()


if __name__ == "__main__":
    main()
