"""Rate-limited Jolpica-F1 API client (Ergast successor)."""
from __future__ import annotations

import time
from collections import deque
from typing import Any

import requests

BASE_URL = "https://api.jolpi.ca/ergast/f1"
DEFAULT_USER_AGENT = "F1Archive1950-2026/1.0 (https://github.com/f1-archive-1950-2026)"


class TokenBucketRateLimiter:
    """Enforces Jolpica-F1 limits: <= 4 req/sec burst and <= 500 req/hour sustained."""

    def __init__(self, max_per_sec: int = 4, max_per_hour: int = 480) -> None:
        self.max_per_sec = max_per_sec
        self.max_per_hour = max_per_hour
        self._sec_window: deque[float] = deque()
        self._hour_window: deque[float] = deque()

    def wait(self) -> None:
        now = time.monotonic()
        while self._sec_window and now - self._sec_window[0] >= 1.0:
            self._sec_window.popleft()
        while self._hour_window and now - self._hour_window[0] >= 3600.0:
            self._hour_window.popleft()

        if len(self._sec_window) >= self.max_per_sec:
            sleep_s = 1.0 - (now - self._sec_window[0]) + 0.05
            if sleep_s > 0:
                time.sleep(sleep_s)
            now = time.monotonic()

        if len(self._hour_window) >= self.max_per_hour:
            sleep_h = 3600.0 - (now - self._hour_window[0]) + 1.0
            if sleep_h > 0:
                time.sleep(sleep_h)
            now = time.monotonic()

        self._sec_window.append(now)
        self._hour_window.append(now)


class JolpicaClient:
    """Paginated REST client for https://api.jolpi.ca/ergast/f1/."""

    def __init__(
        self,
        base_url: str = BASE_URL,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: int = 20,
        session: requests.Session | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept": "application/json"})
        self.limiter = TokenBucketRateLimiter()

    def get_json(self, path: str, params: dict[str, Any] | None = None, max_retries: int = 4) -> dict[str, Any]:
        """Fetch a single JSON endpoint with rate limiting and exponential backoff."""
        clean_path = path.lstrip("/")
        if not clean_path.endswith("/") and not clean_path.endswith(".json"):
            clean_path = f"{clean_path}/"
        url = f"{self.base_url}/{clean_path}"

        for attempt in range(max_retries):
            self.limiter.wait()
            resp = self.session.get(url, params=params, timeout=self.timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                backoff = min(60.0, (2 ** attempt) * 1.5)
                time.sleep(backoff)
                continue
            resp.raise_for_status()
            return resp.json()
        resp.raise_for_status()
        return {}

    def paginate(self, path: str, table_key: str, list_key: str, limit: int = 100) -> list[dict[str, Any]]:
        """Auto-paginate any Jolpica/Ergast MRData endpoint using limit<=100."""
        page_limit = min(limit, 100)
        offset = 0
        collected: list[dict[str, Any]] = []
        while True:
            payload = self.get_json(path, params={"limit": page_limit, "offset": offset})
            mr = payload.get("MRData", {})
            total = int(mr.get("total", 0))
            table = mr.get(table_key, {})
            items = table.get(list_key, [])
            collected.extend(items)
            offset += page_limit
            if offset >= total or not items:
                break
        return collected

    def get_season_schedule(self, year: int) -> list[dict[str, Any]]:
        return self.paginate(f"{year}/races/", "RaceTable", "Races")

    def get_round_results(self, year: int, round_num: int) -> list[dict[str, Any]]:
        return self.paginate(f"{year}/{round_num}/results/", "RaceTable", "Races")

    def get_round_sprint(self, year: int, round_num: int) -> list[dict[str, Any]]:
        return self.paginate(f"{year}/{round_num}/sprint/", "RaceTable", "Races")

    def get_round_qualifying(self, year: int, round_num: int) -> list[dict[str, Any]]:
        return self.paginate(f"{year}/{round_num}/qualifying/", "RaceTable", "Races")

    def get_round_pitstops(self, year: int, round_num: int) -> list[dict[str, Any]]:
        return self.paginate(f"{year}/{round_num}/pitstops/", "RaceTable", "Races")

    def get_driver_standings(self, year: int, round_num: int | None = None) -> list[dict[str, Any]]:
        path = f"{year}/{round_num}/driverstandings/" if round_num else f"{year}/driverstandings/"
        return self.paginate(path, "StandingsTable", "StandingsLists")

    def get_constructor_standings(self, year: int, round_num: int | None = None) -> list[dict[str, Any]]:
        path = f"{year}/{round_num}/constructorstandings/" if round_num else f"{year}/constructorstandings/"
        return self.paginate(path, "StandingsTable", "StandingsLists")
