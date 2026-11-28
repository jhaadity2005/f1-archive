"""Phase 1 unit and integration tests for F1 ARCHIVE 1950-2026."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.main import app
from pipeline.aggregates import (
    compute_dominance_index,
    compute_excitement_score,
    normalise_points,
    rebuild_all_aggregates,
    wilson_ci,
)
from pipeline.ingest import load_curated_tables, print_data_quality_report
from pipeline.refresh_latest import refresh_latest
from pipeline.schema import init_db
from pipeline.telemetry import build_speed_record, compute_derived_avg_speed_kmh


class MockJolpicaClient:
    """Offline mock of JolpicaClient simulating a partial 2026 season (1 of 2 rounds complete)."""

    def get_season_schedule(self, year: int) -> list[dict]:
        return [
            {
                "round": "1",
                "raceName": "Australian Grand Prix",
                "date": "2026-03-08",
                "Circuit": {
                    "circuitId": "albert_park",
                    "circuitName": "Albert Park Grand Prix Circuit",
                    "Location": {"locality": "Melbourne", "country": "Australia", "lat": "-37.8497", "long": "144.968"},
                },
            },
            {
                "round": "2",
                "raceName": "Chinese Grand Prix",
                "date": "2026-03-15",
                "Circuit": {
                    "circuitId": "shanghai",
                    "circuitName": "Shanghai International Circuit",
                    "Location": {"locality": "Shanghai", "country": "China", "lat": "31.3389", "long": "121.22"},
                },
            },
        ]

    def get_round_results(self, year: int, round_num: int) -> list[dict]:
        if round_num == 1:
            return [
                {
                    "Results": [
                        {
                            "position": "1",
                            "positionText": "1",
                            "points": "25",
                            "grid": "1",
                            "laps": "58",
                            "status": "Finished",
                            "Time": {"millis": "5100000"},
                            "Driver": {
                                "driverId": "antonelli",
                                "code": "ANT",
                                "permanentNumber": "12",
                                "givenName": "Kimi",
                                "familyName": "Antonelli",
                                "dateOfBirth": "2006-08-25",
                                "nationality": "Italian",
                            },
                            "Constructor": {"constructorId": "mercedes", "name": "Mercedes", "nationality": "German"},
                        },
                        {
                            "position": "2",
                            "positionText": "2",
                            "points": "18",
                            "grid": "5",
                            "laps": "58",
                            "status": "Finished",
                            "Time": {"millis": "5102500"},
                            "Driver": {
                                "driverId": "max_verstappen",
                                "code": "VER",
                                "permanentNumber": "1",
                                "givenName": "Max",
                                "familyName": "Verstappen",
                                "dateOfBirth": "1997-09-30",
                                "nationality": "Dutch",
                            },
                            "Constructor": {"constructorId": "red_bull", "name": "Red Bull", "nationality": "Austrian"},
                        },
                    ]
                }
            ]
        # Round 2 not completed yet
        return []

    def get_round_sprint(self, year: int, round_num: int) -> list[dict]:
        return []


class TestPhase1Pipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "test_f1.sqlite"
        self.conn = init_db(self.db_path)
        load_curated_tables(self.conn)

    def tearDown(self) -> None:
        self.conn.close()
        self.tmp.cleanup()

    def test_curated_reference_tables_loaded(self) -> None:
        eras = self.conn.execute("SELECT COUNT(*) FROM eras").fetchone()[0]
        self.assertEqual(eras, 10)
        reset = self.conn.execute("SELECT * FROM eras WHERE era_id = '2026_power_unit_reset'").fetchone()
        self.assertIsNotNone(reset)
        self.assertEqual(reset["is_current_reset"], 1)

        teams_2026 = self.conn.execute("SELECT COUNT(*) FROM engine_suppliers WHERE year = 2026").fetchone()[0]
        self.assertEqual(teams_2026, 11)
        suppliers_2026 = {
            r["manufacturer"]
            for r in self.conn.execute("SELECT DISTINCT manufacturer FROM engine_suppliers WHERE year = 2026").fetchall()
        }
        self.assertEqual(suppliers_2026, {"Mercedes", "Ferrari", "Red Bull Ford Powertrains", "Honda", "Audi"})

        lineages = {
            r["lineage_id"]
            for r in self.conn.execute("SELECT DISTINCT lineage_id FROM constructor_lineages").fetchall()
        }
        self.assertEqual(lineages, {"enstone", "brackley", "hinwil", "milton_keynes", "faenza"})

    def test_normalised_points_and_dsq(self) -> None:
        self.assertEqual(normalise_points(1, is_sprint=False), 25.0)
        self.assertEqual(normalise_points(10, is_sprint=False), 1.0)
        self.assertEqual(normalise_points(11, is_sprint=False), 0.0)
        self.assertEqual(normalise_points(1, is_sprint=True), 8.0)
        self.assertEqual(normalise_points(1, is_sprint=False, is_dsq=True), 0.0)

    def test_dominance_and_excitement_and_wilson_ci(self) -> None:
        dom = compute_dominance_index(points_share=0.80, win_rate=0.70, pole_rate=0.60, consistency_score=0.90)
        self.assertAlmostEqual(dom, 75.5, places=1)

        exc = compute_excitement_score(position_changes=60, lead_changes=5, max_grid_gain=7, winning_margin_ms=1200)
        self.assertGreater(exc, 50.0)
        self.assertLessEqual(exc, 100.0)

        p, lo, hi = wilson_ci(7, 10)
        self.assertAlmostEqual(p, 0.7, places=3)
        self.assertLess(lo, p)
        self.assertGreater(hi, p)

    def test_pre_2018_speed_never_claims_telemetry(self) -> None:
        avg = compute_derived_avg_speed_kmh(distance_km=305.0, time_ms=5_400_000)
        self.assertAlmostEqual(avg, 203.333, places=2)
        rec = build_speed_record(
            year=2004,
            distance_km=305.0,
            time_ms=5_400_000,
            circuit_length_km=5.793,
            fastest_lap_ms=81_046,
            telemetry_payload={"top_speed_kmh": 360.0},
        )
        self.assertEqual(rec["source_type"], "derived")
        self.assertIsNone(rec["top_speed_kmh"])

    def test_partial_2026_refresh_and_prediction_scoring(self) -> None:
        # Insert a timestamped prediction for Round 1 before refresh
        self.conn.execute(
            "INSERT INTO circuits (circuit_id, name, country) VALUES ('albert_park', 'Albert Park', 'Australia')"
        )
        self.conn.execute(
            "INSERT INTO drivers (driver_id, forename, surname) VALUES ('antonelli', 'Kimi', 'Antonelli')"
        )
        self.conn.execute(
            """
            INSERT INTO races (race_id, year, round, circuit_id, name, date, month, era_id, is_complete)
            VALUES (202601, 2026, 1, 'albert_park', 'Australian Grand Prix', '2026-03-08', 3, '2026_power_unit_reset', 0)
            """
        )
        self.conn.execute(
            """
            INSERT INTO predictions_2026_log
            (race_id, driver_id, model_version, created_at_utc, p_win, p_podium, expected_pos, ci_low, ci_high)
            VALUES (202601, 'antonelli', 'mlp_v1', '2026-03-07T12:00:00Z', 0.42, 0.78, 2.1, 1.0, 4.0)
            """
        )
        self.conn.commit()
        self.conn.close()

        summary = refresh_latest(db_path=self.db_path, season=2026, client=MockJolpicaClient())
        self.assertEqual(summary["new_rounds_ingested"], 1)
        self.assertEqual(summary["predictions_scored"], 1)

        self.conn = init_db(self.db_path)
        meta = self.conn.execute("SELECT * FROM agg_season_meta WHERE year = 2026").fetchone()
        # 1 of 2 rounds completed; title NOT yet decided because lead (7 pts) <= max remaining (25 pts)
        self.assertEqual(meta["scheduled_rounds"], 2)
        self.assertEqual(meta["completed_rounds"], 1)
        self.assertEqual(meta["is_season_complete"], 0)
        self.assertEqual(meta["wdc_decided"], 0)
        self.assertIsNone(meta["champion_driver_id"])

        # Excitement table must only include completed round 1, never incomplete round 2
        exc_rows = self.conn.execute("SELECT * FROM agg_race_excitement").fetchall()
        self.assertEqual(len(exc_rows), 1)
        self.assertEqual(exc_rows[0]["round"], 1)

        # Prediction scored
        pred = self.conn.execute("SELECT * FROM predictions_2026_log WHERE race_id = 202601").fetchone()
        self.assertEqual(pred["actual_pos"], 1)
        self.assertIsNotNone(pred["scored_at_utc"])

        # Re-running refresh_latest is idempotent (0 new rounds)
        summary2 = refresh_latest(db_path=self.db_path, season=2026, client=MockJolpicaClient())
        self.assertEqual(summary2["new_rounds_ingested"], 0)
        self.assertEqual(summary2["predictions_scored"], 0)

        report = print_data_quality_report(self.conn)
        self.assertIn("2026 Status", report)

    def test_fastapi_endpoints(self) -> None:
        os.environ["F1_ARCHIVE_DB"] = str(self.db_path)
        client = TestClient(app)
        r_health = client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["eras"], 10)

        r_eng = client.get("/api/engine-suppliers?year=2026")
        self.assertEqual(r_eng.status_code, 200)
        self.assertEqual(len(r_eng.json()["engine_suppliers"]), 11)

        r_lin = client.get("/api/lineages")
        self.assertEqual(r_lin.status_code, 200)
        self.assertGreaterEqual(len(r_lin.json()["lineages"]), 20)


if __name__ == "__main__":
    unittest.main()
