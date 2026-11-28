# F1 ARCHIVE 1950–2026

An editorial analytics and Machine Learning / Soft Computing platform covering Formula 1 World Championship history from 1950 to 2026.

## Phase 1 Quickstart (Data Pipeline, Database & Core API)

### 1. Ingest Data
- **Curated reference tables (offline-ready)**:
  ```bash
  python3 -m pipeline.ingest --mode curated
  ```
- **Live Jolpica-F1 ingestion (requires internet access)**:
  ```bash
  python3 -m pipeline.ingest --mode live --start-year 1950 --end-year 2026
  ```
  Pass `--with-telemetry` (with `fastf1>=3.9.2` installed and `F1TV_AUTH` configured) to populate 2018–2026 speed traces.

### 2. Incremental Refresh (`refresh_latest`)
Fetches only newly completed 2026 rounds, updates aggregates, and scores pending predictions in `predictions_2026_log` without silent retraining:
```bash
python3 -m pipeline.refresh_latest --season 2026
```

### 3. Run the FastAPI Backend
```bash
uvicorn backend.main:app --reload --port 8000
```

### 4. Run Phase 1 Tests
```bash
python3 -m unittest discover -s backend/tests -v
```
