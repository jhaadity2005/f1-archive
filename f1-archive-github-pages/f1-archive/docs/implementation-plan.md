# F1 ARCHIVE 1950–2026 — Implementation Plan

This document specifies the architecture, verified 2026 regulation and data-source rules, database schema, ingestion pipeline, API contracts, 6-page frontend structure, Machine Learning and Soft Computing modules, testing strategy, and 7-phase build order for **F1 ARCHIVE 1950–2026**.

---

## 1. Repository & System Architecture

### 1.1 Monorepo Layout

- `/data` — Raw downloaded CSV/JSON caches (gitignored), curated seed tables (`engine_suppliers.csv`, `constructor_lineages.csv`, `eras.csv`, `points_systems.csv`), and local database file (`f1_archive.duckdb` or `f1_archive.sqlite`).
- `/pipeline` — Ingestion CLI (`ingest.py`, `refresh_latest.py`), Jolpica-F1 client, FastF1 telemetry extractor, precomputed aggregate builder, and data-quality reporter.
- `/backend` — Python FastAPI service (`main.py`, `/routers`, `/services`, `/schemas`, `/tests`), read-optimized SQL queries against precomputed aggregate tables, and ML inference endpoints.
- `/frontend` — Next.js (App Router) + TypeScript + Tailwind CSS + shadcn/ui + Radix primitives + Framer Motion + Apache ECharts + D3 (ridgeline, Sankey, bump).
- `/ml` — Leakage-free feature pipeline, training scripts and notebooks (MLP, Random Forest, XGBoost, Mamdani FIS, K-Means/SOM, Genetic Algorithm), saved model artifacts, experiment registry (`experiments.json`), model cards, and markdown evaluation report with plots.
- `/docs` — Implementation plan, design-system plan, viva/technical report, and QA screenshots.
- `README.md` — Problem statement, architecture, datasets, algorithms, metric formulas, results, known data limitations, one-command run instructions, and future work.

### 1.2 Runtime & Environment Note

- **Backend**: Python 3.11+, FastAPI, Uvicorn, DuckDB (preferred for analytical aggregations; SQLite fallback if DuckDB is unavailable), pandas, NumPy, SciPy, scikit-learn, PyTorch, XGBoost, SHAP, UMAP, pytest.
- **Frontend**: Node.js 18+, Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Radix UI, Framer Motion, Lucide icons, Apache ECharts, D3.
- **Sandbox Execution Requirement**: Live ingestion from Jolpica-F1/FastF1 and installing Node/Python packages (`next`, `echarts`, `d3`, `duckdb`, `scikit-learn`, `xgboost`, `torch`, `shap`, `umap-learn`, `fastf1`, `pytest`) require outbound internet access and package installation to be enabled in the remote VM settings (or running locally on a machine with internet access).

---

## 2. Verified 2026 Rule, Era Definitions & Constructor Lineages

### 2.1 Live 2026 Season Detection (Zero Hard-Coding)

As of November 28, 2026, the revised 2026 calendar has **23 scheduled Grands Prix** (down from 24 after the April Bahrain and Saudi Arabian Grands Prix were cancelled; the Bahrain GP was relocated to Sepang, Malaysia as Round 16 on October 2–4, 2026, while Saudi Arabia was not reinstated) ([Formula1.com 2026 Schedule](https://www.formula1.com/en/racing/2026), [Formula1.com Bahrain/Saudi Statement](https://www.formula1.com/en/latest/article/bahrain-and-saudi-arabian-grands-prix-will-not-take-place-in-april.1hnqllVG85RSt8pbFc5Ivx), [Formula1.com Bahrain GP in Malaysia](https://www.formula1.com/en/latest/article/formula-1-gulf-air-bahrain-grand-prix-in-malaysia-2026.1IHoy7D2dfCIugb5mH78cE)). Through November 21, 2026, **21 of 23 rounds** are completed (latest: Round 21 Las Vegas GP, won by Max Verstappen), with Qatar (Nov 27–29) and Abu Dhabi (Dec 4–6) remaining ([Formula1.com 2026 Race Results](https://www.formula1.com/en/results/2026/races), [Formula1.com 2026 Schedule](https://www.formula1.com/en/racing/2026)).

Both 2026 titles are already mathematically decided: **Kimi Antonelli** (Mercedes) clinched the Drivers' Championship at Round 19 (Mexico City GP, Nov 1, 2026) and **Mercedes** clinched the Constructors' Championship at Round 20 (São Paulo GP, Nov 8, 2026) ([Formula1.com Mexico City GP](https://www.formula1.com/en/latest/article/antonelli-crowned-youngest-ever-f1-champion-as-verstappen-wins-eventful-mexico-city-grand-prix.xpMMeef0KmRURs9IDs3LH), [Formula1.com São Paulo GP](https://www.formula1.com/en/latest/article/norris-beats-verstappen-in-wet-sao-paulo-gp-thriller-as-mercedes-win-constructors-championship.7JN7MXLZf5lk5l0C3gfKGI)).

Implementation rules:
1. **Dynamic round detection**: `races.is_complete` is derived at ingestion time from whether official race results exist for that round. `season_meta` computes `completed_rounds`, `scheduled_rounds`, and `is_season_complete = (completed_rounds == scheduled_rounds)`.
2. **Dynamic champion display**: `wdc_decided` and `wcc_decided` are computed mathematically from the points lead vs. maximum remaining available points (including remaining Sprints). A 2026 champion badge renders only when `wdc_decided = true` (or `wcc_decided = true`), never via a hard-coded name.
3. **In-progress badge**: Every chart, stat card, and table touching 2026 displays `2026 in progress: N of M rounds` while `completed_rounds < scheduled_rounds`.
4. **Normalisation rule**: Every cross-season aggregate exposes both raw totals and normalised views (**share of available points** and **per-race rates**), defaulting to normalised views whenever comparing seasons with different race counts.

### 2.2 Verified 2026 Regulation Reset (Dedicated Era)

2026 is stored as its own era (`2026_power_unit_reset`) in `eras` and `engine_suppliers`:

| Dimension | Verified 2026 Specification | Source |
| :--- | :--- | :--- |
| **Power Unit Architecture** | 1.6L V6 Turbo-Hybrid; MGU-H removed; ~50/50 ICE (400 kW) to MGU-K (350 kW, up from 120 kW) split; up to 8.5 MJ/lap recovery | [FIA 2026 Regulations](https://www.fia.com/news/f1s-new-era-everything-you-need-to-know-about-how-fia-making-formula-1-more-competitive-more), [Formula1.com PU Explainer](https://www.formula1.com/en/latest/article/2026-regulations-explained-all-you-need-to-know-about-f1s-new-power-units.14jfv7a36905uDJDdNyfQd), [Honda Global](https://global.honda/en/F1/features/2026_Commentary/regulations/) |
| **Fuel** | 100% Advanced Sustainable Fuel verified under FIA SRFAS | [FIA 2026 Regulations](https://www.fia.com/news/f1s-new-era-everything-you-need-to-know-about-how-fia-making-formula-1-more-competitive-more) |
| **Active Aero & Overtaking** | DRS abolished; official FIA/F1 names (Dec 2025 update): **Active Aero** (**Straight Mode** / **Corner Mode**), **Overtake Mode** (+0.5 MJ and 350 kW to 337 km/h when within 1s), **Boost Mode**, **Recharge** | [F1 Terminology Update](https://corp.formula1.com/f1-2026-regulations-terminology-update/), [Formula1.com Beginner's Guide](https://www.formula1.com/en/latest/article/the-beginners-guide-to-the-2026-regulations.6j0tS0hrHG2T01tpmK6XYz) |
| **Chassis & Dimensions** | Wheelbase 3,400 mm (-200 mm), width 1,900 mm (-100 mm), floor width -150 mm, minimum weight 724 kg + tyres (~768–770 kg, -30 kg), flatter floor (ground-effect tunnels removed), narrower 18" tyres | [FIA 2026 Regulations](https://www.fia.com/news/f1s-new-era-everything-you-need-to-know-about-how-fia-making-formula-1-more-competitive-more), [F1 Terminology Update](https://corp.formula1.com/f1-2026-regulations-terminology-update/) |
| **Grid & Qualifying** | 11 teams / 22 cars (Cadillac joins; Audi takes over Sauber); Q1/Q2 eliminate 6 cars each, 10 in Q3 | [Formula1.com 2026 Teams](https://www.formula1.com/en/latest/article/who-are-the-2026-formula-1-teams.1lkaenQFrnBNcRxQo28Ckv), [Formula1.com Beginner's Guide](https://www.formula1.com/en/latest/article/the-beginners-guide-to-the-2026-regulations.6j0tS0hrHG2T01tpmK6XYz) |
| **2026 PU Suppliers (5)** | **Mercedes** (Mercedes, McLaren, Williams, Alpine), **Ferrari** (Ferrari, Haas, Cadillac), **Red Bull Ford Powertrains** (Red Bull Racing, Racing Bulls), **Honda** (Aston Martin), **Audi** (Audi) | [Formula1.com PU Components](https://www.formula1.com/en/latest/article/how-many-power-unit-components-has-each-driver-used-in-2026-so-far.6DLZYWn0uEpsB0409mFRTF), [Formula1.com 2026 Teams](https://www.formula1.com/en/latest/article/who-are-the-2026-formula-1-teams.1lkaenQFrnBNcRxQo28Ckv), [Formula1.com Cadillac](https://www.formula1.com/en/teams/cadillac) |

### 2.3 Historical Engine Eras & Constructor Lineages

- **Engine Eras Table** (`eras`): 1950–1953 (4.5L NA / 1.5L SC & 2.0L F2), 1954–1960 (2.5L NA), 1961–1965 (1.5L NA), 1966–1985 (3.0L NA / Cosworth DFV & early Turbo), 1986–1988 (1.5L Turbo Peak / Boost-Capped), 1989–1994 (3.5L NA), 1995–2005 (3.0L V10), 2006–2013 (2.4L V8 + KERS), 2014–2025 (1.6L V6 Turbo-Hybrid, sub-tagged 2022–2025 Ground Effect), and **2026–present (2026 Power Unit & Active Aero Reset)** ([Formula One engines - Wikipedia](https://en.wikipedia.org/wiki/Formula_One_engines), [Formula1.com Key Regulation Changes](https://www.formula1.com/en/latest/article/the-key-regulation-changes-in-f1-history-and-the-teams-that-nailed-them.2iq8c5E6S1HOffT5PBLl6i)).
- **Verified Constructor Lineages Table** (`constructor_lineages`):
  - **Enstone**: Toleman (1981–1985) → Benetton (1986–2001) → Renault (2002–2011; 2011 raced as Renault chassis under Lotus Renault GP sponsorship) → Lotus (2012–2015) → Renault (2016–2020) → Alpine (2021–present) ([Alpine F1 Team - Wikipedia](https://en.wikipedia.org/wiki/Alpine_F1_Team), [Renault in F1 - Wikipedia](https://en.wikipedia.org/wiki/Renault_in_Formula_One)).
  - **Brackley**: Tyrrell (1970–1998) → BAR (1999–2005) → Honda (2006–2008) → Brawn (2009) → Mercedes (2010–present) ([Mercedes Year by Year - Formula1.com](https://www.formula1.com/en/information/mercedes-year-by-year.45gq1OShE3U1H5iEJSVtNd)).
  - **Hinwil**: Sauber (1993–2005) → BMW Sauber (2006–2010; kept name with Ferrari engines in 2010) → Sauber (2011–2018) → Alfa Romeo (2019–2023) → Kick Sauber (2024–2025) → Audi (2026–present) ([Sauber Motorsport - Wikipedia](https://en.wikipedia.org/wiki/Sauber_Motorsport), [Audi 2026 Preview - Formula1.com](https://www.formula1.com/en/latest/article/team-preview-audi-all-you-need-to-know-about-the-team-ahead-of-the-2026-f1.5y9HVx7EdVeUf5Mz26dbDg)).
  - **Milton Keynes**: Stewart (1997–1999) → Jaguar (2000–2004) → Red Bull (2005–present) ([Stewart Grand Prix - Wikipedia](https://en.wikipedia.org/wiki/Stewart_Grand_Prix)).
  - **Faenza**: Minardi (1985–2005) → Toro Rosso (2006–2019) → AlphaTauri (2020–2023) → RB (2024) → Racing Bulls (2025–present) ([Racing Bulls - Wikipedia](https://en.wikipedia.org/wiki/Racing_Bulls)).
- **Points Systems** (`points_systems`): Official era scales from 1950 (`8-6-4-3-2` + 1 FL) through 2019–2024 (`25-18-15-12-10-8-6-4-2-1` + 1 FL) and 2025–2026 (`25-18-15-12-10-8-6-4-2-1`, fastest lap point abolished; Sprints top 8 `8-7-6-5-4-3-2-1`) ([List of Formula One points systems - Wikipedia](https://en.wikipedia.org/wiki/List_of_Formula_One_points_systems)). Normalised view maps every GP finish to the modern `25-18-15-12-10-8-6-4-2-1` scale and computes **share of available points**.

---

## 3. Data Pipeline & Database Schema

### 3.1 Data Sources & Operational Caveats

1. **Jolpica-F1 API** (`https://api.jolpi.ca/ergast/f1/`): Backwards-compatible Ergast successor covering 1950–2026 with no API key, `limit<=100`, burst limit **4 req/s**, sustained limit **500 req/hr**, and mandatory custom `User-Agent` header (`F1Archive1950-2026/1.0`) ([jolpica-f1/docs/README.md](https://github.com/jolpica/jolpica-f1/blob/main/docs/README.md), [wasup00/jolpica-f1-java](https://github.com/wasup00/jolpica-f1-java)). Backfill strategy: support optional local Kaggle F1 1950–2024 CSV bulk load to avoid hitting Jolpica's 500 req/hr cap, then top up 2025–2026 via Jolpica with token-bucket rate limiting and exponential backoff.
2. **FastF1 (`>=3.9.2`) Telemetry (2018–2026)**: Extracts per-driver/race `top_speed_kmh`, `min_speed_kmh`, `avg_speed_kmh`, and downsampled distance-vs-speed traces using `Cache.configure()` ([FastF1 Releases](https://github.com/theOehrly/Fast-F1/releases)).
   - **Important October 2026 Auth Caveat**: Since FastF1 v3.9.0 (Oct 23, 2026), Formula 1 requires an **F1TV Access** (or higher) login for live-timing/telemetry endpoints ([FastF1 Releases](https://github.com/theOehrly/Fast-F1/releases)). The pipeline will support F1TV credentials via environment variables (`F1TV_AUTH`), gracefully fall back to derived speeds when unauthenticated, and optionally support CDN-cached public telemetry archives (e.g. `tif1` format) without ever fabricating telemetry ([tif1 Introduction](https://tif1.tracinginsights.com/introduction)).
3. **Curated Reference CSVs**: `engine_suppliers.csv` (1950–2026 with source URLs), `constructor_lineages.csv`, `eras.csv`, and `points_systems.csv`.

### 3.2 Relational Schema & Indexes

Core tables:
- `drivers` (`driver_id` PK, `code`, `number`, `forename`, `surname`, `dob`, `nationality`, `wiki_url`)
- `constructors` (`constructor_id` PK, `name`, `nationality`, `lineage_id`, `wiki_url`)
- `constructor_lineages` (`lineage_id` PK, `base_location`, `canonical_name`, `history_summary`, `source_url`)
- `circuits` (`circuit_id` PK, `name`, `location`, `country`, `iso_a3`, `lat`, `lng`, `length_km`)
- `eras` (`era_id` PK, `label`, `start_year`, `end_year`, `engine_formula`, `key_rules`, `source_url`)
- `races` (`race_id` PK, `year`, `round`, `circuit_id` FK, `name`, `date`, `month`, `era_id` FK, `is_complete`, `has_sprint`, `total_laps`, `race_distance_km`)
- `results` (`result_id` PK, `race_id` FK, `driver_id` FK, `constructor_id` FK, `is_sprint`, `grid`, `position`, `position_text`, `position_order`, `points`, `normalised_points`, `laps`, `time_ms`, `fastest_lap_time_ms`, `fastest_lap_speed_kmh`, `derived_avg_speed_kmh`, `status_id` FK, `is_dnf`, `is_dsq`, `is_shared_drive`)
- `qualifying` (`race_id`, `driver_id`, `constructor_id`, `position`, `q1_ms`, `q2_ms`, `q3_ms`) — reliable from 1994+
- `lap_times` (`race_id`, `driver_id`, `lap`, `position`, `milliseconds`) — 1996+
- `pit_stops` (`race_id`, `driver_id`, `stop`, `lap`, `duration_ms`) — 2011+
- `standings_driver` & `standings_constructor` (`race_id`, `driver_id`/`constructor_id`, `points`, `position`, `wins`)
- `engine_suppliers` (`year`, `constructor_id`, `engine_name`, `manufacturer`, `is_works`, `source_url`)
- `telemetry_summary` (`race_id`, `driver_id`, `top_speed_kmh`, `min_speed_kmh`, `avg_speed_kmh`, `speed_trace_json`, `source_type`) — `telemetry` (2018+) vs. `derived` (pre-2018)
- `predictions_2026_log` (`prediction_id` PK, `race_id`, `driver_id`, `model_version`, `created_at_utc`, `p_win`, `p_podium`, `expected_pos`, `ci_low`, `ci_high`, `actual_pos`, `scored_at_utc`)

Precomputed aggregate tables (rebuilt after every ingest/refresh):
- `agg_season_meta` (year, scheduled_rounds, completed_rounds, is_complete, wdc_decided, wcc_decided, champion_driver_id, champion_constructor_id)
- `agg_driver_career`, `agg_driver_season`, `agg_driver_circuit`, `agg_driver_country`, `agg_driver_month`, `agg_driver_era`, `agg_driver_grid_stats`
- `agg_constructor_season`, `agg_constructor_era`, `agg_engine_era`
- `agg_dominance_index` (by driver-year, constructor-year, country, era, decade, month)
- `agg_race_excitement` (excitement score components + rank by year/decade)

### 3.3 One-Command CLI Workflows & Data-Quality Report

- `python -m pipeline.ingest` — Full backfill (Kaggle CSV if present + Jolpica-F1 top-up + optional FastF1 2018–2026), builds indexes & aggregates, prints a Data-Quality Report (row counts per season, missing values by column/era, shared-drive/DSQ counts, 2026 completion status).
- `python -m pipeline.refresh_latest` — Queries Jolpica-F1 for the active season (`2026`), ingests only rounds newly completed since the last run, fetches FastF1 telemetry for new rounds (if authenticated), rebuilds affected aggregate tables, and scores any pending rows in `predictions_2026_log` against actual results without silent model retraining.
- `make run` (or `./scripts/run.sh`) — Starts FastAPI (`:8000`) and Next.js (`:3000`) together.

---

## 4. Backend API Contracts (FastAPI)

All endpoints return JSON with a `meta` envelope containing `season_2026_status` (`completed_rounds`, `scheduled_rounds`, `wdc_decided`, `wcc_decided`), `data_availability` badges, and `normalisation_mode` (`official` | `normalised_25` | `points_share`).

- `GET /api/overview` — Hero KPIs, era timeline (1950–2026 with 2026 Live badge), season completion metadata.
- `GET /api/search?q=` — Fuzzy global search across drivers, constructors (with lineage aliases), circuits, and races for `Cmd/Ctrl+K`.
- `GET /api/drivers/{id}` — Full profile, career timeline, fastest/slowest race, speed range (labelled telemetry vs derived), rolling form + consistency, best car/constructor/engine, grid-slot win/podium probabilities with 95% Wilson CIs, career best race, and circuit/country/month/era splits.
- `GET /api/compare` — Accepts 2–4 `driver_ids` + `mode` (`all` | `shared` | `teammates`) + `season`/`era` filters; returns payloads for all 15 Compare chart modules, head-to-head table, field-average bands (mean ± 1 SD), and peer percentile/z-scores.
- `GET /api/dominance` — Filterable by `era`, `decade`, `year`, `month`, `country`, `circuit`, `points_mode`; returns driver-by-year heatmap, country choropleth, constructor stacked area, engine-era bands, and car-generation comparisons.
- `GET /api/races/best` & `GET /api/races/{race_id}` — Excitement Score rankings (by year/decade, completed 2026 rounds only), greatest grid-to-finish gains, closest finishes, dominant seasons, and single-race detail (grid vs finish, 1996+ lap chart, 2011+ pit stops, 2018+ top speeds).
- `POST /api/lab/predict` & `GET /api/lab/predict/metrics` — Tab A race outcome prediction (MLP, RF, XGBoost), uncertainty bands, SHAP importance, ROC/calibration/confusion data, same-reg vs new-reg split metrics, and 2026 live forward-test scoreboard.
- `POST /api/lab/fuzzy` — Tab B live Mamdani FIS evaluation (membership curves, 14 IF-THEN rule firing strengths, centroid defuzzified 0–100 score + Low/Medium/High/Elite tier).
- `GET /api/lab/clusters?era=` — Tab C K-Means & SOM 2D PCA/UMAP embeddings, elbow/silhouette diagnostics, and named driver-style clusters across 1950–2026.
- `POST /api/lab/ga/run` — Tab D Genetic Algorithm Dominance Index weight evolution (1950–2025 completed seasons only; configurable population, crossover, mutation; returns generation fitness curve, evolved weights, and before/after ranking).
- `GET /api/lab/experiments` — Model cards and experiment run history.

---

## 5. Frontend Architecture (Strictly 6 App Pages + 2 QA Routes)

Navigation exposes **only the 6 primary pages** (slim top bar or left icon rail); `/design` and `/charts` are internal QA routes accessible by direct URL only.

1. **`/` (Overview)** — Hero count-up stats, 1950–2026 era timeline (2026 marked Live), global `Cmd/Ctrl+K` command palette.
2. **`/drivers/[id]` (Driver Profile)** — Bio KPIs, career timeline, fastest/slowest race, speed range floating bars, form + rolling average + consistency, best car/constructor/engine, grid-slot probability + CIs + ideal grid insight, best race score, best/worst circuits, months, eras, and dominant countries.
3. **`/compare` (Compare)** — Up to 4 drivers via `CompareTray`, teammate/shared-race toggle, and all 15 comparison questions rendered with ONE default chart + `"View as"` segmented switcher (≤3 alternatives) + `"Why this chart"` tooltip + PNG/CSV export.
4. **`/dominance` (Dominance)** — Filter bar (`Era`, `Decade`, `Year`, `Month`, `Country`, `Circuit`), official vs. modern-25 vs. share-of-available-points switcher, driver-by-year heatmap (2026 partial), country choropleth + ranked table, constructor stacked area, engine-era timeline, and car-generation comparison.
5. **`/races` (Best Races)** — Excitement Score scatter by year, greatest grid-to-finish gains, closest finishes, dominant seasons, and slide-over/drilldown single-race detail view (lap-by-lap 1996+, pit stops 2011+, top speeds 2018+).
6. **`/lab` (ML & Soft Computing Lab)** — Tabs A–D, each with plain-language explainer, interactive controls, visual output, uncertainty/model-limits callout, `"How it works"` math drawer, and `"Experiments"` drawer.

---

## 6. ML & Soft Computing Methodology (Honest, Leakage-Free)

### Tab A: Race Outcome Predictor (MLP vs. Random Forest vs. XGBoost)
- **Strict Temporal Split**: Train `1950–2020`, Validation `2021–2023`, Test `2024–2025`. Zero random shuffling.
- **Zero-Leakage Feature Builder**: Every rolling feature (driver last-5 form, constructor rolling points share, driver circuit history, era, engine supplier, `rounds_since_reg_change`) is computed strictly from races with `race_date < current_race_date`.
- **Targets**: `P(win)`, `P(podium)` (calibrated classifiers), and `expected_finish_position` (regression with bootstrap/quantile confidence band).
- **2026 Live Forward Test**: Predictions for upcoming 2026 rounds are written to `predictions_2026_log` with UTC timestamps before race start and scored post-race by `refresh_latest`. Accuracy is reported separately for **same-regulation** vs. **new-regulation** years (2009, 2014, 2017, 2022, 2026) to expose distribution shift honestly, alongside a clear note that car competitiveness (grid + constructor strength) drives the majority of predictive power.

### Tab B: Mamdani Fuzzy Inference System (Implemented From Scratch)
- **4 Fuzzified Inputs** (triangular/trapezoidal MFs): Consistency (`0–100`), Avg Positions Gained (`-5 to +5`), Qualifying Strength (`0–100`), Finish Rate (`0–100%`).
- **Rule Base**: 14 transparent IF-THEN rules mapping combinations to output fuzzy sets (`Low`, `Medium`, `High`, `Elite`), aggregated via Mamdani min-max composition and defuzzified via **centroid** over `[0, 100]`.
- **UI**: Interactive membership plots, rule-firing strength bars, and live sliders with instant recalculation.

### Tab C: Driver Style Clustering (K-Means + Self-Organizing Map)
- **Unit**: Driver-season (min 5 starts) using 6 standardized features: avg grid, avg finish, positions gained, DNF rate, consistency, win share.
- **Selection & Projection**: Elbow + Silhouette score to select `k`, compared against a 2D SOM grid; projected to 2D via PCA and UMAP with human-readable cluster labels (e.g., *Front-Runner*, *Sunday Overtaker*, *Consistent Midfielder*, *High-Variance Charger*) and a 1950–2026 era slider.

### Tab D: Genetic Algorithm Dominance Index Optimizer
- **Scope**: Completed seasons `1950–2025` only (2026 excluded while partial).
- **Encoding & Fitness**: 5-gene normalized weight vector `[w_wins, w_podiums, w_points_share, w_poles, w_consistency]` summing to 1.0; fitness = mean **Spearman rank correlation** between Dominance Index rankings and official WDC standings across eras.
- **Operators**: Configurable tournament/roulette selection, blend crossover, Gaussian mutation, elitism, fixed seed reproducibility, and live `"Run again"` endpoint.

---

## 7. Quality, Testing & 7-Phase Build Roadmap

### Automated & Browser Verification
- **Unit tests (`pytest`)**: Dominance Index calculation, H2H shared/teammate logic, Wilson CI grid-slot stats, Mamdani FIS centroid accuracy, strict temporal split (`assert max(train_date) < min(val_date) < min(test_date)` and zero future-race leakage), and partial-2026 exclusion tests.
- **Visual & Browser QA (Playwright / Selenium + Chromium)**: Verify `/design`, `/charts` (all chart types & View-as switchers in dark + light themes), all 6 pages, 2026 live badges, 360px mobile collapse (radar/Sankey → ranked bars), keyboard-only navigation, and capture before/after screenshots.

### Build Order (Gate: Test & Fix Before Next Phase)

| Phase | Scope | Exit Gate |
| :--- | :--- | :--- |
| **Phase 1** | Repo scaffolding, DB schema, curated 1950–2026 era/lineage/engine tables, `ingest.py`, `refresh_latest.py`, precomputed aggregates, data-quality report | Unit tests pass; 1950–2026 data loaded cleanly; partial 2026 rounds flagged accurately |
| **Phase 2** | Design tokens (`tokens.css`), 14 core components, `/design` & `/charts` QA routes, FastAPI overview/search endpoints, **Page 1: Overview** | `/design` and `/charts` verified in dark & light themes; `Cmd/Ctrl+K` search works in browser |
| **Phase 3** | Driver Profile backend aggregations + **Page 2: Driver Profile** (telemetry vs derived speed badges, Wilson CIs, form & consistency) | Verified across pre-1994, 1996–2017, 2018–2025, and 2026 drivers in browser |
| **Phase 4** | **Page 3: Compare** with full ECharts + D3 library (all 15 questions, View-as switchers, PNG/CSV export, 4-driver tray, mobile bar fallbacks) | Every chart and View-as switch tested on desktop & 360px mobile |
| **Phase 5** | **Page 4: Dominance** & **Page 5: Best Races** (choropleth, heatmap, engine eras, excitement score, race detail view) | Official vs normalised points verified; 2026 partial column hatched & badged |
| **Phase 6** | `/ml` training pipeline, saved models, evaluation report + **Page 6: Lab** (Tabs A–D, model cards, Experiments drawer, 2026 forward-test log) | Zero-leakage test passes; all 4 interactive tabs verified in browser |
| **Phase 7** | Motion polish, WCAG AA audit, performance caching/lazy-loading, full browser walkthrough recording, visual QA before/after screenshots, `README.md`, and viva report | All tests green; Lighthouse performance target 90+; all deliverables verified |
