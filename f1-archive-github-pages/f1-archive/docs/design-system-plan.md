# F1 ARCHIVE 1950–2026 — Design-System Plan

This document defines the visual foundations, CSS design tokens, typography, data-visualization grammar, motion choreography, 14 core components, QA routes, and accessibility standards for **F1 ARCHIVE 1950–2026**.

**Design North Stars**: Linear, Vercel, Apple, Stripe, Bloomberg Terminal restraint, and The Pudding / Financial Times editorial data journalism. Calm, confident, data-first, zero decorative clutter.

## 1. Color System & Design Tokens (`tokens.css`)

All colors, radii, elevation shadows, spacing, and motion durations live in a single CSS custom properties file (`frontend/src/styles/tokens.css`) mapped into Tailwind CSS.

### 1.1 Surface, Border & Text Tokens

| Token | Dark Theme (Default) | Light Theme | Usage | 
| ----- | ----- | ----- | ----- | 
| `--bg-canvas` | `#0A0A0D` | `#FAFAF9` | Page canvas background | 
| `--bg-surface` | `#111116` | `#FFFFFF` | Primary cards (`StatCard`, `ChartCard`) | 
| `--bg-elevated` | `#17171D` | `#F4F4F2` | Popovers, drawers, tooltips, active pills | 
| `--border-hairline` | `rgba(255, 255, 255, 0.08)` | `rgba(10, 10, 13, 0.09)` | 1px card & divider borders | 
| `--border-highlight` | `rgba(255, 255, 255, 0.14)` | `rgba(10, 10, 13, 0.16)` | Top-edge card highlight & hover border | 
| `--text-primary` | `#F5F5F7` | `#111116` | Headlines, primary KPIs, active labels (WCAG AAA/AA) | 
| `--text-secondary` | `#A1A1AA` | `#52525B` | Subtitles, axis labels, body copy (≥4.5:1) | 
| `--text-tertiary` | `#6B6B76` | `#71717A` | Captions, gridline units, metadata badges | 

### 1.2 Brand, Data & Semantic Tokens (Colorblind-Safe)

| Token | Value | Strict Usage Rule | 
| ----- | ----- | ----- | 
| `--accent-f1` | `#E10600` | Focused driver/series, primary CTA, and 2026 Live dot only — never decorative | 
| `--series-1` (Focus) | `#E10600` | Primary selected driver/constructor (persists across all pages & charts) | 
| `--series-2` (Compare A) | `#4C8DFF` | Second driver/series (Deuteranopia/Protanopia distinct vs. `#E10600`) | 
| `--series-3` (Compare B) | `#F5B942` | Third driver/series (high luminance contrast in both dark & light themes) | 
| `--series-4` (Compare C) | `#A78BFA` | Fourth driver slot (CompareTray max 4 drivers; dashed stroke pairing for CVD safety) | 
| `--series-neutral` | `#52525B` (dark) / `#A1A1AA` (light) | Non-focused background series & field baselines (revealed on hover) | 
| `--semantic-pos` | `#2BD576` | Positive deltas only (e.g., `+4.2 pos`, `+12%`) | 
| `--semantic-neg` | `#FF5C5C` | Negative deltas only (e.g., `-1.8 pos`, `-6%`) | 

**Persistent Driver Color Assignment**: A global `CompareContext` locks each pinned driver's color slot (`--series-1` through `--series-4`) across Overview, Driver Profile, Compare, Dominance, and Lab so a driver never changes color mid-session.

## 2. Typography, Grid & Surfaces

### 2.1 Type Scale & Numeric Precision

* **UI Font**: `Inter` (`next/font/google`) for navigation, headlines, editorial prose, and chart titles.

* **Numeric / Data Font**: `JetBrains Mono` (or `Geist Mono`) with `font-variant-numeric: tabular-nums` enforced globally on all KPIs, axis ticks, table numbers, deltas, and tooltips so digits align vertically.

| Role | Size / Line-Height | Weight | Letter-Spacing | 
| ----- | ----- | ----- | ----- | 
| **Display** | `40px / 44px` | `600` | `-0.03em` | 
| **H1 (Page Question)** | `28px / 34px` | `600` | `-0.02em` | 
| **H2 (Section / Chart Title)** | `20px / 28px` | `500` | `-0.015em` | 
| **Body** | `15px / 24px` | `400` | `0em` | 
| **Caption / Axis / Badge** | `12px / 16px` | `500` | `+0.01em` | 

**Number Formatting Standard**: Thin-space thousands (`12 450`), consistent decimals (`34.2%`, `287.4 km/h`), signed deltas with directional arrows (`▲ +3.4`, `▼ -1.2`), and explicit units on every axis and tooltip.

### 2.2 Layout, Spacing & Elevation

* **Navigation Chrome**: Slim 56px top bar (desktop) with only the 6 primary pages, global `Cmd/Ctrl+K` trigger, theme toggle, and 2026 Live indicator; collapses to a clean mobile drawer below 768px.

* **Container & Grid**: Content max-width `1200px`, full-bleed chart cards up to `1360px`, 12-column CSS Grid, strict `8px` spacing scale (`8 / 16 / 24 / 32 / 48 / 64px`), consistent `24px` (mobile) or `32px` (desktop) card padding.

* **Surfaces**: `rounded-2xl` (`16px`) cards, `1px solid var(--border-hairline)`, subtle top-edge inner highlight (`inset 0 1px 0 var(--border-highlight)`), soft layered shadows, restrained `backdrop-filter: blur(12px)` only on sticky nav and popovers. Zero heavy gradients, zero neon glow, zero emojis, zero stock illustrations.

* **Iconography**: `lucide-react` thin-stroke icons (`strokeWidth={1.5}`), strictly `16px` (inline/controls) or `20px` (navigation/cards).

## 3. Data-Visualization Grammar

### 3.1 Core Chart Rules (ECharts Primary + D3 Specialist)

* **Data-Ink Ratio**: Faint horizontal gridlines only (`rgba(255,255,255,0.06)` dark / `rgba(0,0,0,0.06)` light), no outer chart boxes, minimal ticks, explicit axis units, mandatory **zero baselines** on all bar charts (never truncated axes).

* **Direct Labeling & Annotations**: Place series labels directly at line endpoints or bar ends instead of detached legend boxes whenever ≤4 series. Mark regime shifts (e.g., *1994 Safety Rules*, *2014 V6 Hybrid*, *2026 PU & Active Aero Reset*) with vertical hairline callout pins and concise labels.

* **Incomplete / Era-Limited Data Visuals**:

  * 2026 in-progress segments render with **dashed strokes** and **45° diagonal hatched fills**, paired with a `DataBadge` (`2026 in progress: N of M rounds`).

  * Pre-2018 speed charts auto-switch from telemetry speed to derived average/fastest-lap speed with a `DataBadge` (`Derived speed · Telemetry 2018+`).

  * Unavailable era metrics display a structured `EmptyState` (`Not available for this era`) — never zero-filled or fabricated.

* **Anatomy of Every `ChartCard`**:

  1. Finding-led title (e.g., *"Mercedes holds 42% of available points in the 2026 reset"*).

  2. Muted subtitle stating exact metric and unit.

  3. `"i"` `MetricTooltip` explaining the formula and `"Why this chart"` one-liner.

  4. `"View as"` `SegmentedControl` (≤3 alternatives, smooth transition, strictly one chart visible per section).

  5. Export menu (`PNG` at 2× DPI + `CSV` raw data).

  6. One auto-generated `InsightCallout` sentence beneath the chart.

* **Interactions**: Synchronized crosshair tooltips across small multiples, brush-to-zoom on multi-decade time axes, click-to-pin series, toggleable legend chips, and compact mono tooltips with value + delta vs. baseline + inline sparkline.

### 3.2 Compare Page Chart Matrix (15 Questions + Mobile Collapse)

| Comparison Question | Default Chart (Engine) | Alternatives (≤3) | Mobile (`<640px`) Behavior | 
| ----- | ----- | ----- | ----- | 
| Overall profile (2–4 drivers) | 8-axis Radar, 0–100 normalised (ECharts) | Grouped bar, Parallel coordinates | Collapses to ranked horizontal bars | 
| Season-by-season head-to-head | Diverging bar (ECharts) | Dumbbell, Slope chart | Horizontal scroll-free stacked bars | 
| Race-by-race gap to rival | Cumulative points diff + shaded gap (ECharts) | Two-line cumulative, Step chart | Simplified tick density | 
| Gap vs. field average | Line vs. mean ± 1 SD band (ECharts) | Small multiples, Heatmap (season × round) | Single-column small multiples | 
| Finishing consistency | Box plot (ECharts) | Violin, Ridgeline (D3), Histogram | Compact horizontal box plot | 
| Season position battles | Bump chart (D3) | Streamgraph, Rank line | Focus top-6 + pinned drivers | 
| Qualifying vs. race strength | Grid vs. finish scatter + diagonal (ECharts) | Hexbin density, Places-gained diverging bar | Reduced marker density | 
| Grid-to-finish flow | Sankey (D3) | Grid × finish heatmap, Waterfall | Collapses to ranked band bars | 
| Strengths by circuit / country | Driver × circuit/country heatmap (ECharts) | Ranked lollipop, Choropleth map | Top-10 ranked lollipop | 
| Strengths by month / era | Calendar heatmap month × year (ECharts) | Polar bar by month, Stacked area by era | Stacked area by era | 
| Constructor & engine dominance | Stacked area points share (ECharts) | 100% stacked bar by decade, Treemap, Engine band | 100% stacked bar | 
| Speed comparison (2018+) | Overlaid speed-vs-distance + delta panel (ECharts) | Top speed bars, Speed-trap box plot | Top speed bars | 
| Prev vs. current vs. next gen | 3-polygon Radar (ECharts) | Slope chart, Table + inline sparklines | Table + inline sparklines | 
| Peer ranking in season/era | Ranked lollipop + percentile marker (ECharts) | Bullet chart, Z-score diverging bar | Ranked lollipop | 
| Best car or engine | Ranked horizontal bars (ECharts) | Bubble (races × win rate × pts), Treemap | Ranked horizontal bars | 

## 4. Motion Choreography

* **Standard transitions**: `150–220ms cubic-bezier(0.16, 1, 0.3, 1)` (ease-out) for hovers, tab switches, and `"View as"` chart morphs.

* **Drawers & Popovers**: Framer Motion spring (`stiffness: 380, damping: 32`) for `RefineDrawer` and `CommandPalette`.

* **Entry reveals**: Staggered card fade-up (`30ms` step), KPI count-up on initial viewport entry, and chart line draw-in / bar grow-in **on first view only** (never re-triggered on filter tweaks).

* **Reduced motion & Performance**: Global `prefers-reduced-motion` hook disables entrance animations and count-ups; GPU-composited properties only (`transform`, `opacity`) for 60fps and zero layout shift (`CLS = 0`) using shape-matched `SkeletonChart` loaders.

## 5. Core Component Library (14 Components + `/design` & `/charts`)

All 14 primitives are built in Phase 2 and documented interactively at `/design`:

 1. **`StatCard`** — Mono KPI with count-up, signed delta pill, optional sparkline, and `DataBadge`.

 2. **`ChartCard`** — Unified chart frame with finding headline, metric subtitle, formula `"i"` tooltip, `"View as"` switcher, PNG/CSV export, ARIA table toggle, and bottom `InsightCallout`.

 3. **`FilterBar`** — Strictly **≤2 primary filters visible** at once + `"Refine"` drawer trigger; all state persisted in URL query parameters.

 4. **`RefineDrawer`** — Slide-over panel for secondary filters (era, points mode, min starts, teammate-only, sprint toggle).

 5. **`InsightCallout`** — Single data-generated editorial sentence anchored beneath every hero visual and chart.

 6. **`DataBadge`** — Subtle pill for data provenance (`2026 in progress: N of M rounds`, `Telemetry 2018+`, `Derived speed`, `Qualifying 1994+`).

 7. **`DriverChip`** — Driver pill with persistent color dot, 3-letter code, active years, and remove/pin action.

 8. **`CompareTray`** — Sticky bottom/top tray managing up to 4 pinned drivers across pages.

 9. **`CommandPalette`** — `Cmd/Ctrl+K` modal with instant keyboard-navigable search across drivers, constructors, circuits, and races.

10. **`SegmentedControl`** — Tactile pill switcher for `"View as"` chart modes and `Official` / `Normalised` / `Share` toggles.

11. **`MetricTooltip`** — Hover/focus popover explaining exact mathematical formulas and `"Why this chart"` rationale.

12. **`SkeletonChart`** — Aspect-ratio-locked shimmering placeholders matching bar, line, heatmap, radar, and scatter geometry.

13. **`EmptyState`** — Honest, calm fallback for era-unavailable metrics (`Not available for this era`) or zero-result filters.

14. **QA Routes (`/design` and `/charts`)** — `/design` showcases all color tokens, type scale, and 14 components in Dark & Light modes; `/charts` renders every ECharts and D3 chart type plus every `"View as"` switcher with verified sample data in both themes.

## 6. Page Narrative, Accessibility & Performance Standards

* **Editorial Narrative Flow**: Every page opens with **one question as its H1** (e.g., *"How dominant was Schumacher in 2004?"*), immediately followed by the hero visual, one data-generated insight sentence, and optional depth inside `RefineDrawer`.

* **WCAG AA & Keyboard Navigation**: Minimum `4.5:1` text contrast (`3:1` UI/graphical), visible `2px` focus rings (`--accent-f1` / `--series-2`), full `Tab` / `Arrow` / `Escape` support across `CommandPalette`, `SegmentedControl`, and `RefineDrawer`, and an accessible `"View data table"` fallback + ARIA summary on every chart.

* **Responsive Down to 360px**: Tables convert into stacked metric cards; Radar and Sankey collapse into ranked horizontal bars; touch targets ≥44px.

* **Performance Targets**: Backend precomputed aggregates + HTTP cache headers, paginated tables, intersection-observer lazy loading for below-the-fold charts, target **Lighthouse Performance ≥ 90**.