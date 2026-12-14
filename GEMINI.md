# GEMINI.md — warnotwar.com

Static editorial and data site served as a Cloudflare Worker (`wrangler.jsonc`) directly from the repository root. No bundler, framework, or frontend build step: pages are self-contained HTML/CSS/JS files that fetch JSON from `data/`, `history.json`, and `spr/data/`.

## Architecture & Directory Layout

- **Main site** (public navigation):
  - `index.html` — Live front page (`Peace` / `Perpetual war sweet spot` / `War` from BNO price, via `/history.json` fallback + Finnhub live quote).
  - `era.html` — Interstitial linked from `index.html`'s `?` (`<!-- KURT'S WORDS -->` — do not edit).
  - `heuristic.html` (`info.html` redirects here) — Standalone dark BNO chart since `2026-02-28`.
  - `quadrant.html` — Weekly 2×2+band quadrant (`data/quadrant.json`, `history.json`) comparing BNO ("think") against Hormuz oil flows ("are") and UCDP deaths.
- **Testing / secondary pages** (under the `testing` dropdown in `nav.topnav`):
  - Root HTML pages (`conflicts.html`, `wars.html`, `record.html`, `oilflows.html`, `market.html`, `moment.html`, `level.html`, `barrel.html`, `sweetspot.html`, `qa.html`, `readings.html`, `methodology.html`, `lab*.html`).
  - `spr/` — Strategic Petroleum Reserve page and game (`spr/data/spr_stocks.json`).
  - `teaching-module/` — 8-lab interactive Hormuz simulator (`teaching-module/check.sh`).
- **Data & vendor**:
  - `history.json` — Daily BNO closes (`d`, `p`, optional intraday high `h`).
  - `data/` — All published JSON/CSV datasets read by the site (`quadrant.json`, `market_daily.json`, `conflicts.json`, `ucdp*.json`, `oilflows_*`, `hormuz_verification.json`, `us_oil_flow_claims.json`, `barrel.json`, `oil_monthly.json`, `changes.json`, etc.).
  - `vendor/` — Local `d3.v7.min.js` and `topojson-client.v3.min.js`.
- **Pipelines & automation** (excluded from Cloudflare upload via `.assetsignore`):
  - `scripts/` — Build and validation scripts (stdlib Python + `xlrd`/`pandas`).
  - `oilflows/` — Python package (`oilflows/requirements.txt`) for PortWatch, JODI, SOMO, EIA inventory/buffers, Hormuz verification ledger, and teaching checkpoints (`oilflows/data/curated/` is tracked; `raw/`, `processed/`, and `published/` are gitignored except `raw/somo/` and `processed/terminal_candidates.csv`).
  - `.github/workflows/` — Scheduled data bots, PR CI, derived-data sync, and Cloudflare deploy.

## Setup, Build & Test Commands

### Python environment
```bash
uv venv oilflows/.venv && uv pip install --python oilflows/.venv/bin/python -r oilflows/requirements.txt
# or: python3 -m venv oilflows/.venv && oilflows/.venv/bin/pip install -r oilflows/requirements.txt
```

### Verification & test suite (matches `.github/workflows/ci.yml`)
```bash
# Oilflows unit tests (73 tests)
(cd oilflows && .venv/bin/python -m pytest -q)

# Main-site & quadrant threshold/source parity
python3 scripts/check_quadrant.py

# UCDP counts, anomalies, and no-low/high page guard
python3 scripts/check_numbers.py

# Conflicts map schema, sources, and wars.html token checks (invokes check_wars.py)
python3 scripts/check_conflicts.py
python3 scripts/check_wars.py

# Teaching-module inline JS syntax check (requires node)
bash teaching-module/check.sh
```

### Common data build commands
```bash
# Rebuild derived files after editing curated data
python3 scripts/build_quadrant.py
python3 scripts/changelog.py
(cd oilflows && .venv/bin/python -m oilflows.build_verification) && \
  cp oilflows/data/published/hormuz_verification.json oilflows/data/published/us_oil_flow_claims.json data/

# Full weekly oilflows + quadrant + oil_monthly + barrel refresh
./scripts/refresh_weekly.sh

# Individual series refreshes
python3 scripts/build_market.py        # FRED (optional FRED_KEY) + Yahoo BNO/SPY + EIA Brent fallback
python3 scripts/update_price.py        # Finnhub BNO close (requires FINNHUB_KEY; skips during NY market hours)
python3 scripts/build_spr.py           # EIA weekly/monthly SPR stocks
python3 scripts/build_oil_monthly.py   # FRED monthly Brent/WTI (keyless)
oilflows/.venv/bin/python scripts/build_barrel.py  # EIA retail/pump/spot + data/barrel_quotes.csv
```

### Deployment
Pushing to `main` triggers `.github/workflows/deploy.yml` (Cloudflare Workers via Wrangler). Bot workflows call `deploy.yml` via `workflow_call`. Keep repo-only docs/scripts listed in `.assetsignore`.

## Automated Workflows (`.github/workflows/`)

- `ci.yml` — Runs `pytest`, `check_quadrant.py`, `check_numbers.py`, and `check_conflicts.py` on PRs to `main`.
- `sync-derived.yml` — On pushes to `main` touching `data/hormuz_verification.json`, `data/conflicts.json`, or `data/ucdp.json`, rebuilds `data/quadrant.json` and `data/changes.json` (with `fetch-depth: 0`) and deploys.
- `update-price.yml` / `update-market.yml` — Weekday close + catch-up refreshes for `history.json`, `market_*.json`, and `quadrant.json`.
- `update-spr.yml` / `update-oilflows.yml` — Weekly EIA/PortWatch/JODI/oil_monthly/barrel refreshes.

## Coding Conventions & Data Invariants

- **Frontend style**: Vanilla HTML/CSS/JS in standalone pages (no build tools). Research/editorial pages (`quadrant.html`, `conflicts.html`, etc.) share the `paper`/`ink` CSS custom-property theme (`data-theme="paper"|"ink"`, `localStorage['ww-theme']`), `Newsreader` serif + `IBM Plex Mono`, and the fixed `nav.topnav` with `<details class="testing">`. Fetch live-updated JSON with `{ cache: 'no-cache' }`.
- **Heuristic threshold parity**: `TICKER = "BNO"`, `LOW_MAX = 49`, `HIGH_MIN = 55`, and `WAR_START = "2026-02-28"` must match across `index.html`, `era.html`, `heuristic.html`, `scripts/build_market.py`, and `scripts/build_quadrant.py` (enforced by `check_quadrant.py`).
- **UCDP rule (no low/high on pages)**: Pages display UCDP `best` counts only. Never reference `.low`, `.high`, or low-to-high range phrasing in `conflicts.html`, `wars.html`, `level.html`, `moment.html`, or `quadrant.html` (`check_numbers.py` fails on regex matches).
- **Schema strictness**: `check_quadrant.py` and `check_numbers.py` fail on unknown JSON keys—update the checker in the same commit when adding a field.
- **No-op timestamp guards**: Automated build scripts compare generated JSON excluding timestamp fields (`generated_at_utc`, `generated`, `pulled`, `built`) and skip writing when data is unchanged, avoiding empty commits and needless deploys.
- **Fail-closed data updates**: Never fabricate fallback values on upstream fetch failures; let the script exit non-zero so the previous committed dataset stays live.
- **Duplicate published files**: `oilflows/data/published/` is gitignored; `data/` is the single committed source of truth for served files.
