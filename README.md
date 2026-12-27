# Zippto Night Owl: are late-night orders making or losing money?

Data Analyst (Gen AI) build submission. Zippto launched midnight-to-4 AM delivery in 4 cities and waived the delivery fee for a random half of users. This repo answers all 12 business questions, audits data quality, reads out the free-delivery experiment, and provides a CFO recommendation with an interactive dashboard.

## Submission links & deliverables

- **Report (PDF, CFO memo on p. 3):** [`report/Zippto_Night_Owl_Report.pdf`](report/Zippto_Night_Owl_Report.pdf)
- **Interactive Dashboard (GitHub Pages / Offline HTML):** [`dashboard/public/index.html`](dashboard/public/index.html)
  *(Root [`index.html`](index.html) redirects straight to it; `.github/workflows/pages.yml` deploys it automatically on push to GitHub Pages.)*
- **Streamlit Dashboard (one-click Streamlit Cloud):** [`dashboard/streamlit_app.py`](dashboard/streamlit_app.py)
  *(Run locally with `streamlit run dashboard/streamlit_app.py`, or deploy `dashboard/streamlit_app.py` on [Streamlit Community Cloud](https://share.streamlit.io).)*
- **SQL (DuckDB):** [`sql/`](sql/) — one query per answer (`q01`–`q12`) plus `m1_margin_by_hour_city.sql` and `run_all.py`
- **Notebook (executed):** [`notebook/zippto_night_owl_analysis.ipynb`](notebook/zippto_night_owl_analysis.ipynb)
- **Answer table & logs:** [`answer_table/Answer_Table.xlsx`](answer_table/Answer_Table.xlsx)

## How to open or deploy the dashboard

1. **Instant local preview (no server or Node.js required):** double-click `dashboard/public/index.html` in your browser. Data loads directly from `dashboard/public/data/dashboard_data.js` (no CORS issues).
2. **Streamlit (local or live URL):**
   ```bash
   pip install -r dashboard/requirements.txt
   streamlit run dashboard/streamlit_app.py
   ```
   To get a public Streamlit link: push this repo to GitHub, open [share.streamlit.io](https://share.streamlit.io), pick this repo, and set Main file path to `dashboard/streamlit_app.py`.
3. **GitHub Pages (public HTML/ECharts link):** push this repo to GitHub and enable **Settings → Pages → Source: GitHub Actions** (uses [`.github/workflows/pages.yml`](.github/workflows/pages.yml)) or **Deploy from branch `main` / `/ (root)`** (uses root [`index.html`](index.html)).
4. **Optional Node/Express server:**
   ```bash
   cd dashboard && npm install && npm start
   ```
   Opens at `http://localhost:3000`.

## Headline results (since launch, 28 Sep – 22 Nov 2026)

| Metric | Night (00:00–04:00 IST) | Day |
|---|---:|---:|
| Delivered orders | 29,343 (16.89% of orders) | 144,383 |
| AOV (GMV) | Rs 475.08 | Rs 575.30 |
| On-time % | 80.31% | 66.58% |
| Refund rate | 2.72% | 1.81% |
| **Contribution margin / order** | **-Rs 24.36** | **+Rs 94.88** |

**Margin formula (headline):** `0.22 × (GMV − discount − refunds) + delivery_fee − rider_cost − packaging − night_store_pool`, where night store pool = Rs 2,060,800 (16 night-enabled stores × 56 nights × Rs 2,300; all 896 store-nights had ≥1 order). Cost-sheet literal (no refund reversal: `-Rs 21.52 / +Rs 97.17`) and strict cash (`-Rs 34.44 / +Rs 86.76`) sensitivities are toggleable inside the dashboard and documented in the report.

- **Night loses money in every city.** Worst: **Hyderabad (-Rs 54.67/order)**, Gurugram (-Rs 53.49), Mumbai (-Rs 12.34), Bengaluru (-Rs 4.69).
- **Free-delivery experiment:** `+14.85%` pooled lift (`0.7467` vs `0.6501` night orders/assigned user, `p = 1.66e-10`), SRM PASS (`p = 0.339`), minor signup-date imbalance (`~3 days`, `p = 0.0088`) whose OLS adjustment leaves the effect unchanged (`+0.0966` orders/user). Lift decays from **`+36.6%` (W9) to `0.0%` (W16)** and destroys **`Rs 12.73/user`** in variable margin.
- **No day-order halo:** DiD `-0.053` day orders/user (`p = 0.089`); within-adopter ±4 weeks `0.497 → 0.473` orders/week (`p = 4.75e-05`).
- **4-week night demand forecast:** `13,433` orders (80% PI: `13,049–13,817`).
- **Recommendation:** Keep Night Owl in Bengaluru & Mumbai, exit or restructure Hyderabad & Gurugram, and end the free-delivery subsidy.

## Repository layout

```text
index.html                       Root redirect -> dashboard/public/index.html (GitHub Pages)
.github/workflows/pages.yml      Automated GitHub Pages deployment workflow
report/                          Zippto_Night_Owl_Report.pdf (CFO memo on p. 3)
notebook/                        zippto_night_owl_analysis.ipynb (executed end-to-end)
sql/                             q01-q12.sql + m1_margin_by_hour_city.sql + run_all.py
cleaning/                        clean.py (R0-R7 -> DuckDB) + audit_timezone_bug.py
answer_table/                    Answer_Table.xlsx (answers, queries, DQ, unit econ, experiment)
dashboard/
  build_dashboard_data.py        Rebuilds dashboard_data.json & dashboard_data.js from raw data
  streamlit_app.py               Streamlit interactive dashboard (+ requirements.txt)
  server.js, package.json        Optional Node/Express server
  public/                        Self-contained HTML + ECharts dashboard (works offline & Pages)
data/                            Empty — place dataset CSV/JSON files here to reproduce
```

## Reproduce from raw data

1. Download `zippto_night_owl_v1.1.zip` and extract its 7 files into `data/`.
2. `pip install pandas numpy duckdb scipy statsmodels matplotlib openpyxl`
3. `python cleaning/clean.py` → builds `work/zippto.duckdb` and prints the DQ log.
4. `python sql/run_all.py` → prints all 12 SQL answers.
5. `python cleaning/audit_timezone_bug.py` → reproduces the TZ bug check (`33,227` phantom orders vs `0`).
6. `python dashboard/build_dashboard_data.py` → regenerates `dashboard/public/data/dashboard_data.{json,js}`.
7. Notebook: `jupyter nbconvert --to notebook --execute notebook/zippto_night_owl_analysis.ipynb --inplace`

## Data quality summary (M1)

`340,249` raw rows → `316,981` cleaned delivered orders.

| Issue | Rows | Fix |
|---|---:|---|
| Byte-identical duplicate rows | 1,133 | Dropped (kept first) |
| Same `order_id` re-ingested across `app` & `legacy_pos` | 2,569 | Kept canonical `app` row |
| Test orders (`is_test=True`, prefix `T`, unknown customer) | 900 | Dropped |
| City spelling variants (13 spellings for 4 cities) | 102,359 | Normalised; 100% match to `stores.csv` |
| UTC-stamped timestamps (`Z`, all `legacy_pos`) mixed with IST | 102,224 | Converted UTC→IST before night-window cut |
| Refunds as negative-GMV rows (`<orig>-R`) | 10,005 | Retained as linked ledger (0 orphans) |
"# Zippto-Night-Owl" 
