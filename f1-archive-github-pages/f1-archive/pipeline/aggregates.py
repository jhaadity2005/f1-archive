"""Precomputed aggregate builders, normalisation formulas, and Dominance/Excitement metrics."""
from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timezone

MODERN_GP_POINTS = {1: 25, 2: 18, 3: 15, 4: 12, 5: 10, 6: 8, 7: 6, 8: 4, 9: 2, 10: 1}
SPRINT_POINTS = {1: 8, 2: 7, 3: 6, 4: 5, 5: 4, 6: 3, 7: 2, 8: 1}


def normalise_points(position: int | None, is_sprint: bool = False, is_dsq: bool = False) -> float:
    """Convert any historical finish position to the modern 25-18-15 (or Sprint 8-1) scale."""
    if is_dsq or position is None or position <= 0:
        return 0.0
    table = SPRINT_POINTS if is_sprint else MODERN_GP_POINTS
    return float(table.get(int(position), 0.0))


def wilson_ci(successes: int, trials: int, z: float = 1.959964) -> tuple[float, float, float]:
    """Return (proportion, ci_low, ci_high) using the Wilson score 95% confidence interval."""
    if trials <= 0:
        return (0.0, 0.0, 0.0)
    p = successes / trials
    denom = 1.0 + (z * z) / trials
    center = (p + (z * z) / (2.0 * trials)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * trials)) / trials)) / denom
    return (round(p, 4), round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def compute_dominance_index(
    points_share: float,
    win_rate: float,
    pole_rate: float,
    consistency_score: float,
    weights: tuple[float, float, float, float] = (0.40, 0.30, 0.15, 0.15),
) -> float:
    """Compute 0-100 Dominance Index from normalised per-season metrics.

    Args:
        points_share: Fraction of available season points won (0..1).
        win_rate: Fraction of completed starts won (0..1).
        pole_rate: Fraction of completed starts from pole (0..1).
        consistency_score: Finish consistency normalised to 0..1.
        weights: (w_points_share, w_win_rate, w_pole_rate, w_consistency).
    """
    w_pts, w_win, w_pole, w_cons = weights
    raw = (
        w_pts * max(0.0, min(1.0, points_share))
        + w_win * max(0.0, min(1.0, win_rate))
        + w_pole * max(0.0, min(1.0, pole_rate))
        + w_cons * max(0.0, min(1.0, consistency_score))
    )
    return round(raw * 100.0, 2)


def compute_excitement_score(
    position_changes: int,
    lead_changes: int,
    max_grid_gain: int,
    winning_margin_ms: int | None,
) -> float:
    """Documented 0-100 Excitement Score for ranking best races per year/decade."""
    pos_component = min(35.0, (position_changes / 120.0) * 35.0)
    lead_component = min(25.0, (lead_changes / 10.0) * 25.0)
    gain_component = min(20.0, (max(0, max_grid_gain) / 14.0) * 20.0)
    if winning_margin_ms is None or winning_margin_ms <= 0:
        margin_component = 8.0
    else:
        margin_s = winning_margin_ms / 1000.0
        margin_component = max(0.0, 20.0 * math.exp(-margin_s / 6.0))
    return round(pos_component + lead_component + gain_component + margin_component, 2)


def rebuild_all_aggregates(conn: sqlite3.Connection) -> dict[str, int]:
    """Rebuild all precomputed aggregate tables strictly from completed races."""
    now_utc = datetime.now(timezone.utc).isoformat()
    cur = conn.cursor()

    # 1. Refresh normalised_points on results
    rows = cur.execute("SELECT result_id, position, is_sprint, is_dsq FROM results").fetchall()
    cur.executemany(
        "UPDATE results SET normalised_points = ? WHERE result_id = ?",
        [(normalise_points(r["position"], bool(r["is_sprint"]), bool(r["is_dsq"])), r["result_id"]) for r in rows],
    )

    # 2. agg_season_meta (dynamic round detection & mathematical title check)
    cur.execute("DELETE FROM agg_season_meta")
    seasons = cur.execute(
        """
        SELECT
            year,
            MAX(era_id) AS era_id,
            COUNT(*) AS scheduled_rounds,
            SUM(CASE WHEN is_complete = 1 THEN 1 ELSE 0 END) AS completed_rounds,
            SUM(CASE WHEN is_complete = 1 AND has_sprint = 1 THEN 1 ELSE 0 END) AS completed_sprints,
            SUM(CASE WHEN is_complete = 0 AND has_sprint = 1 THEN 1 ELSE 0 END) AS remaining_sprints
        FROM races
        GROUP BY year
        ORDER BY year
        """
    ).fetchall()

    for s in seasons:
        year = s["year"]
        sched = s["scheduled_rounds"]
        comp = s["completed_rounds"]
        rem_gp = max(0, sched - comp)
        rem_sp = s["remaining_sprints"] or 0
        is_season_complete = 1 if (sched > 0 and comp >= sched) else 0

        # Max available driver points across completed rounds (modern 25-pt baseline + 8-pt sprints)
        max_avail = comp * 25.0 + (s["completed_sprints"] or 0) * 8.0
        # Max remaining points a single driver / constructor could still score
        max_rem_driver = rem_gp * 25.0 + rem_sp * 8.0
        max_rem_constructor = rem_gp * 43.0 + rem_sp * 15.0

        # Check WDC leader & gap from completed races only
        drv_standings = cur.execute(
            """
            SELECT r.driver_id, SUM(r.points) AS pts
            FROM results r
            JOIN races ra ON ra.race_id = r.race_id
            WHERE ra.year = ? AND ra.is_complete = 1
            GROUP BY r.driver_id
            ORDER BY pts DESC
            LIMIT 2
            """,
            (year,),
        ).fetchall()

        wdc_decided = 0
        champ_drv = None
        if drv_standings:
            leader_pts = drv_standings[0]["pts"]
            second_pts = drv_standings[1]["pts"] if len(drv_standings) > 1 else 0.0
            if is_season_complete or (leader_pts - second_pts) > max_rem_driver:
                wdc_decided = 1
                champ_drv = drv_standings[0]["driver_id"]

        con_standings = cur.execute(
            """
            SELECT r.constructor_id, SUM(r.points) AS pts
            FROM results r
            JOIN races ra ON ra.race_id = r.race_id
            WHERE ra.year = ? AND ra.is_complete = 1
            GROUP BY r.constructor_id
            ORDER BY pts DESC
            LIMIT 2
            """,
            (year,),
        ).fetchall()

        wcc_decided = 0
        champ_con = None
        if con_standings:
            leader_pts = con_standings[0]["pts"]
            second_pts = con_standings[1]["pts"] if len(con_standings) > 1 else 0.0
            if is_season_complete or (leader_pts - second_pts) > max_rem_constructor:
                wcc_decided = 1
                champ_con = con_standings[0]["constructor_id"]

        cur.execute(
            """
            INSERT INTO agg_season_meta (
                year, era_id, scheduled_rounds, completed_rounds, is_season_complete,
                wdc_decided, wcc_decided, champion_driver_id, champion_constructor_id,
                max_available_driver_pts, updated_at_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (year, s["era_id"], sched, comp, is_season_complete, wdc_decided, wcc_decided, champ_drv, champ_con, max_avail, now_utc),
        )

    # 3. agg_driver_season (GP starts only for rates; points include sprints)
    cur.execute("DELETE FROM agg_driver_season")
    drv_seasons = cur.execute(
        """
        SELECT
            ra.year,
            r.driver_id,
            MAX(ra.era_id) AS era_id,
            SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END) AS starts,
            SUM(CASE WHEN r.is_sprint = 0 AND r.position = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN r.is_sprint = 0 AND r.grid = 1 THEN 1 ELSE 0 END) AS poles,
            SUM(CASE WHEN r.is_sprint = 0 AND r.position IN (1, 2, 3) THEN 1 ELSE 0 END) AS podiums,
            SUM(CASE WHEN r.is_sprint = 0 AND r.is_dnf = 1 THEN 1 ELSE 0 END) AS dnfs,
            SUM(r.points) AS official_points,
            SUM(r.normalised_points) AS normalised_points,
            AVG(CASE WHEN r.is_sprint = 0 AND r.position IS NOT NULL THEN r.position_order END) AS avg_pos,
            MAX(m.max_available_driver_pts) AS max_avail
        FROM results r
        JOIN races ra ON ra.race_id = r.race_id
        JOIN agg_season_meta m ON m.year = ra.year
        WHERE ra.is_complete = 1
        GROUP BY ra.year, r.driver_id
        """
    ).fetchall()

    for row in drv_seasons:
        starts = max(1, row["starts"])
        max_avail = row["max_avail"] if row["max_avail"] and row["max_avail"] > 0 else starts * 25.0
        pts_share = min(1.0, row["normalised_points"] / max_avail)
        win_rate = row["wins"] / starts
        pole_rate = row["poles"] / starts
        finish_rate = max(0.0, (starts - row["dnfs"]) / starts)
        avg_pos = row["avg_pos"] if row["avg_pos"] is not None else 20.0
        consistency = max(0.0, min(1.0, finish_rate * (1.0 - (avg_pos - 1.0) / 20.0)))
        dom = compute_dominance_index(pts_share, win_rate, pole_rate, consistency)

        cur.execute(
            """
            INSERT INTO agg_driver_season (
                year, driver_id, era_id, starts, wins, poles, podiums, dnfs,
                official_points, normalised_points, points_share, win_rate, pole_rate,
                consistency_score, dominance_index
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["year"], row["driver_id"], row["era_id"], row["starts"],
                row["wins"], row["poles"], row["podiums"], row["dnfs"],
                round(row["official_points"], 2), round(row["normalised_points"], 2),
                round(pts_share, 4), round(win_rate, 4), round(pole_rate, 4),
                round(consistency, 4), dom,
            ),
        )

    # 4. agg_driver_career
    cur.execute("DELETE FROM agg_driver_career")
    cur.execute(
        """
        INSERT INTO agg_driver_career (
            driver_id, first_year, last_year, starts, wins, poles, podiums,
            fastest_laps, dnfs, official_points, normalised_points,
            win_rate, podium_rate, finish_rate, avg_finish, consistency_score
        )
        SELECT
            r.driver_id,
            MIN(ra.year),
            MAX(ra.year),
            SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END) AS starts,
            SUM(CASE WHEN r.is_sprint = 0 AND r.position = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN r.is_sprint = 0 AND r.grid = 1 THEN 1 ELSE 0 END) AS poles,
            SUM(CASE WHEN r.is_sprint = 0 AND r.position IN (1, 2, 3) THEN 1 ELSE 0 END) AS podiums,
            SUM(CASE WHEN r.fastest_lap_time_ms IS NOT NULL THEN 1 ELSE 0 END) AS fastest_laps,
            SUM(CASE WHEN r.is_sprint = 0 AND r.is_dnf = 1 THEN 1 ELSE 0 END) AS dnfs,
            ROUND(SUM(r.points), 2),
            ROUND(SUM(r.normalised_points), 2),
            ROUND(CAST(SUM(CASE WHEN r.is_sprint = 0 AND r.position = 1 THEN 1 ELSE 0 END) AS REAL) /
                  MAX(1, SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END)), 4),
            ROUND(CAST(SUM(CASE WHEN r.is_sprint = 0 AND r.position IN (1, 2, 3) THEN 1 ELSE 0 END) AS REAL) /
                  MAX(1, SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END)), 4),
            ROUND(CAST(SUM(CASE WHEN r.is_sprint = 0 AND r.is_dnf = 0 THEN 1 ELSE 0 END) AS REAL) /
                  MAX(1, SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END)), 4),
            ROUND(AVG(CASE WHEN r.is_sprint = 0 THEN r.position_order END), 2),
            ROUND(AVG(ds.consistency_score), 4)
        FROM results r
        JOIN races ra ON ra.race_id = r.race_id
        LEFT JOIN agg_driver_season ds ON ds.year = ra.year AND ds.driver_id = r.driver_id
        WHERE ra.is_complete = 1
        GROUP BY r.driver_id
        """
    )

    # 5. agg_driver_grid_stats (Wilson 95% CIs)
    cur.execute("DELETE FROM agg_driver_grid_stats")
    grid_rows = cur.execute(
        """
        SELECT
            r.driver_id,
            r.grid AS grid_slot,
            COUNT(*) AS starts,
            SUM(CASE WHEN r.position = 1 THEN 1 ELSE 0 END) AS wins,
            SUM(CASE WHEN r.position IN (1, 2, 3) THEN 1 ELSE 0 END) AS podiums,
            AVG(r.grid - r.position_order) AS avg_gain
        FROM results r
        JOIN races ra ON ra.race_id = r.race_id
        WHERE ra.is_complete = 1 AND r.is_sprint = 0 AND r.grid IS NOT NULL AND r.grid > 0
        GROUP BY r.driver_id, r.grid
        """
    ).fetchall()

    for gr in grid_rows:
        wp, wl, wh = wilson_ci(gr["wins"], gr["starts"])
        pp, pl, ph = wilson_ci(gr["podiums"], gr["starts"])
        cur.execute(
            """
            INSERT INTO agg_driver_grid_stats (
                driver_id, grid_slot, starts, wins, podiums,
                win_prob, win_ci_low, win_ci_high,
                podium_prob, podium_ci_low, podium_ci_high, avg_places_gained
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                gr["driver_id"], gr["grid_slot"], gr["starts"], gr["wins"], gr["podiums"],
                wp, wl, wh, pp, pl, ph, round(gr["avg_gain"] or 0.0, 2),
            ),
        )

    # 6. agg_constructor_season
    cur.execute("DELETE FROM agg_constructor_season")
    cur.execute(
        """
        INSERT INTO agg_constructor_season (
            year, constructor_id, lineage_id, era_id, starts, wins, podiums,
            official_points, normalised_points, points_share
        )
        SELECT
            ra.year,
            r.constructor_id,
            c.lineage_id,
            MAX(ra.era_id),
            SUM(CASE WHEN r.is_sprint = 0 THEN 1 ELSE 0 END),
            SUM(CASE WHEN r.is_sprint = 0 AND r.position = 1 THEN 1 ELSE 0 END),
            SUM(CASE WHEN r.is_sprint = 0 AND r.position IN (1, 2, 3) THEN 1 ELSE 0 END),
            ROUND(SUM(r.points), 2),
            ROUND(SUM(r.normalised_points), 2),
            ROUND(SUM(r.normalised_points) / MAX(1.0, (
                SELECT SUM(r2.normalised_points)
                FROM results r2
                JOIN races ra2 ON ra2.race_id = r2.race_id
                WHERE ra2.year = ra.year AND ra2.is_complete = 1
            )), 4)
        FROM results r
        JOIN races ra ON ra.race_id = r.race_id
        JOIN constructors c ON c.constructor_id = r.constructor_id
        WHERE ra.is_complete = 1
        GROUP BY ra.year, r.constructor_id
        """
    )

    # 7. agg_race_excitement (completed races only)
    cur.execute("DELETE FROM agg_race_excitement")
    comp_races = cur.execute(
        "SELECT race_id, year, round, name FROM races WHERE is_complete = 1"
    ).fetchall()
    for ra in comp_races:
        rid = ra["race_id"]
        res = cur.execute(
            """
            SELECT grid, position_order, time_ms
            FROM results
            WHERE race_id = ? AND is_sprint = 0
            ORDER BY position_order ASC
            """,
            (rid,),
        ).fetchall()
        pos_changes = sum(abs((r["grid"] or r["position_order"]) - r["position_order"]) for r in res)
        max_gain = max(((r["grid"] or r["position_order"]) - r["position_order"] for r in res), default=0)
        win_margin = None
        if len(res) >= 2 and res[0]["time_ms"] and res[1]["time_ms"]:
            win_margin = max(0, res[1]["time_ms"] - res[0]["time_ms"])

        # Lead changes from lap_times (1996+)
        leaders = [
            row["driver_id"]
            for row in cur.execute(
                "SELECT driver_id FROM lap_times WHERE race_id = ? AND position = 1 ORDER BY lap ASC",
                (rid,),
            ).fetchall()
        ]
        lead_changes = sum(1 for i in range(1, len(leaders)) if leaders[i] != leaders[i - 1])
        score = compute_excitement_score(pos_changes, lead_changes, max_gain, win_margin)
        decade = (ra["year"] // 10) * 10

        cur.execute(
            """
            INSERT INTO agg_race_excitement (
                race_id, year, decade, round, race_name,
                position_changes, lead_changes, max_grid_gain, winning_margin_ms, excitement_score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rid, ra["year"], decade, ra["round"], ra["name"], pos_changes, lead_changes, max_gain, win_margin, score),
        )

    conn.commit()
    return {
        "agg_season_meta": cur.execute("SELECT COUNT(*) FROM agg_season_meta").fetchone()[0],
        "agg_driver_career": cur.execute("SELECT COUNT(*) FROM agg_driver_career").fetchone()[0],
        "agg_driver_season": cur.execute("SELECT COUNT(*) FROM agg_driver_season").fetchone()[0],
        "agg_driver_grid_stats": cur.execute("SELECT COUNT(*) FROM agg_driver_grid_stats").fetchone()[0],
        "agg_constructor_season": cur.execute("SELECT COUNT(*) FROM agg_constructor_season").fetchone()[0],
        "agg_race_excitement": cur.execute("SELECT COUNT(*) FROM agg_race_excitement").fetchone()[0],
    }
