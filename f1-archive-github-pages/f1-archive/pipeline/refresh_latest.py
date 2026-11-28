"""Incremental refresh_latest command for the active F1 season (2026).

Fetches only newly completed rounds from Jolpica-F1, rebuilds aggregates,
and scores any pending timestamped predictions in predictions_2026_log
without ever silently retraining models.
"""
from __future__ import annotations

import argparse
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from pipeline.aggregates import rebuild_all_aggregates
from pipeline.ingest import DEFAULT_DB, ingest_jolpica_season, print_data_quality_report
from pipeline.jolpica_client import JolpicaClient
from pipeline.schema import init_db


def score_pending_predictions(conn: sqlite3.Connection) -> int:
    """Match unscored rows in predictions_2026_log against completed race results."""
    now_utc = datetime.now(timezone.utc).isoformat()
    pending = conn.execute(
        """
        SELECT p.prediction_id, r.position_order
        FROM predictions_2026_log p
        JOIN races ra ON ra.race_id = p.race_id
        JOIN results r ON r.race_id = p.race_id AND r.driver_id = p.driver_id AND r.is_sprint = 0
        WHERE p.actual_pos IS NULL AND ra.is_complete = 1
        """
    ).fetchall()

    for row in pending:
        conn.execute(
            "UPDATE predictions_2026_log SET actual_pos = ?, scored_at_utc = ? WHERE prediction_id = ?",
            (row["position_order"], now_utc, row["prediction_id"]),
        )
    conn.commit()
    return len(pending)


def refresh_latest(
    db_path: Path = DEFAULT_DB,
    season: int = 2026,
    client: JolpicaClient | None = None,
    with_telemetry: bool = False,
) -> dict[str, int]:
    """Incrementally fetch newly completed rounds for `season`, update aggregates, and score predictions."""
    conn = init_db(db_path)
    api = client or JolpicaClient()

    already_complete = {
        row["round"]
        for row in conn.execute(
            "SELECT round FROM races WHERE year = ? AND is_complete = 1",
            (season,),
        ).fetchall()
    }
    schedule = api.get_season_schedule(season)
    target_rounds = {int(r["round"]) for r in schedule} - already_complete

    new_rounds = ingest_jolpica_season(
        conn, api, season, only_rounds=target_rounds, with_telemetry=with_telemetry
    )
    agg_counts = rebuild_all_aggregates(conn)
    scored = score_pending_predictions(conn)
    print_data_quality_report(conn)
    conn.close()
    return {"new_rounds_ingested": new_rounds, "predictions_scored": scored, **agg_counts}


def main() -> None:
    parser = argparse.ArgumentParser(description="Incrementally refresh latest completed F1 rounds")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--season", type=int, default=2026)
    parser.add_argument("--with-telemetry", action="store_true")
    args = parser.parse_args()
    summary = refresh_latest(db_path=args.db, season=args.season, with_telemetry=args.with_telemetry)
    print("Refresh summary:", summary)


if __name__ == "__main__":
    main()
