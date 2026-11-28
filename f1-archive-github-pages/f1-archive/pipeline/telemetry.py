"""Telemetry extraction (FastF1 2018+) and derived speed calculations (pre-2018).

Strict data-honesty rule:
- Before 2018, NEVER claim telemetry top speed. Only compute and label
  'derived' speeds (race distance / race time, or circuit length / fastest lap).
- From 2018 onward, use FastF1 (>=3.9.2 with Cache.configure()) when installed
  and authenticated (F1TV Access required since Oct 2026); otherwise fall back
  to derived speeds labelled 'derived'.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

TELEMETRY_START_YEAR = 2018


def compute_derived_avg_speed_kmh(distance_km: float | None, time_ms: int | None) -> float | None:
    """Compute derived average race speed in km/h from distance and total race time."""
    if not distance_km or not time_ms or distance_km <= 0 or time_ms <= 0:
        return None
    hours = time_ms / 3_600_000.0
    return round(distance_km / hours, 3)


def compute_derived_fastest_lap_speed_kmh(circuit_length_km: float | None, lap_time_ms: int | None) -> float | None:
    """Compute derived fastest-lap speed in km/h from circuit length and fastest lap time."""
    if not circuit_length_km or not lap_time_ms or circuit_length_km <= 0 or lap_time_ms <= 0:
        return None
    hours = lap_time_ms / 3_600_000.0
    return round(circuit_length_km / hours, 3)


def build_speed_record(
    year: int,
    distance_km: float | None,
    time_ms: int | None,
    circuit_length_km: float | None,
    fastest_lap_ms: int | None,
    telemetry_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return a strictly labelled speed summary dict ('telemetry' vs 'derived')."""
    if year >= TELEMETRY_START_YEAR and telemetry_payload:
        return {
            "top_speed_kmh": telemetry_payload.get("top_speed_kmh"),
            "min_speed_kmh": telemetry_payload.get("min_speed_kmh"),
            "avg_speed_kmh": telemetry_payload.get("avg_speed_kmh"),
            "speed_trace_json": json.dumps(telemetry_payload.get("speed_trace", [])),
            "source_type": "telemetry",
        }

    # Pre-2018 or unauthenticated fallback: NEVER claim top_speed_kmh from telemetry.
    avg_speed = compute_derived_avg_speed_kmh(distance_km, time_ms)
    fl_speed = compute_derived_fastest_lap_speed_kmh(circuit_length_km, fastest_lap_ms)
    return {
        "top_speed_kmh": None,
        "min_speed_kmh": None,
        "avg_speed_kmh": avg_speed if avg_speed is not None else fl_speed,
        "speed_trace_json": None,
        "source_type": "derived",
    }


def extract_fastf1_race_telemetry(
    year: int,
    round_num: int,
    cache_dir: str | Path = "data/cache/fastf1",
) -> dict[str, dict[str, Any]]:
    """Extract per-driver speed telemetry via FastF1 for year >= 2018.

    Returns an empty dict gracefully if year < 2018, fastf1 is not installed,
    or F1TV authentication is unavailable.
    """
    if year < TELEMETRY_START_YEAR:
        return {}

    try:
        import fastf1  # type: ignore
    except ImportError:
        return {}

    cache_path = Path(cache_dir)
    cache_path.mkdir(parents=True, exist_ok=True)
    if hasattr(fastf1.Cache, "configure"):
        fastf1.Cache.configure(str(cache_path))
    else:
        fastf1.Cache.enable_cache(str(cache_path))

    # FastF1 >= 3.9.0 requires F1TV Access authentication for live timing endpoints.
    if not os.environ.get("F1TV_AUTH") and not os.environ.get("FASTF1_F1TV_TOKEN"):
        return {}

    session = fastf1.get_session(year, round_num, "R")
    session.load(telemetry=True, weather=False, messages=False)

    summaries: dict[str, dict[str, Any]] = {}
    for drv_code in session.drivers:
        drv_laps = session.laps.pick_drivers(drv_code)
        if drv_laps.empty:
            continue
        fastest = drv_laps.pick_fastest()
        if fastest is None:
            continue
        car_data = fastest.get_car_data().add_distance()
        if car_data.empty:
            continue
        speeds = car_data["Speed"].dropna()
        if speeds.empty:
            continue
        step = max(1, len(car_data) // 120)
        trace = [
            {"d": round(float(row["Distance"]), 1), "s": round(float(row["Speed"]), 1)}
            for _, row in car_data.iloc[::step].iterrows()
        ]
        abbr = str(fastest["Driver"]).lower()
        summaries[abbr] = {
            "top_speed_kmh": round(float(speeds.max()), 1),
            "min_speed_kmh": round(float(speeds.min()), 1),
            "avg_speed_kmh": round(float(speeds.mean()), 1),
            "speed_trace": trace,
        }
    return summaries
