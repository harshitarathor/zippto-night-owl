# Zippto Night Owl Economics

Analysis, unit economics, 8-week free-delivery experiment evaluation, and interactive Streamlit dashboard for Zippto's Night Owl (`00:00–03:59` IST) delivery service across Bengaluru, Mumbai, Gurugram, and Hyderabad (`2026-08-03` to `2026-11-22` IST; post-launch `2026-09-28` to `2026-11-22`).

**Live dashboard:** [https://zippto-night-owl-economics.streamlit.app/](https://zippto-night-owl-economics.streamlit.app/)

## Headline Findings

- **Data cleaning:** From `340,249` raw rows in `orders.csv`, removed `3,702` duplicate rows (`1,133` exact + `2,569` conflicting-format `order_id`s), standardized `102,224` UTC `legacy_pos` timestamps to IST and `102,359` non-standard city spellings, and excluded `900` post-dedup test rows (`C_TEST_QA`), leaving `316,981` delivered orders (`173,726` since launch: `29,343` Night / `144,383` Day).
- **Unit economics (since launch):** Night orders earn **₹48.71/order** before store cost (CM1) but lose **−₹21.52/order** (**−₹631,513.43** total) after allocating `₹2,060,800.00` in fixed night store costs (`16` stores × `56` nights × `₹2,300`). Deducting lost margin on refunds gives **−₹24.36/order**.
- **City concentration:** Gurugram (**−₹50.65/order**, `42.02%` of loss) and Hyderabad (**−₹52.14/order**, `41.79%` of loss) account for **83.81%** of total Night CM2 losses, vs. **−₹1.77/order** in Bengaluru and **−₹9.41/order** in Mumbai. Hyderabad has the highest Night CM1/order (**₹49.65**) but the fewest Night orders (`5,061`) to cover its `₹515,200` store cost.
- **Free-delivery experiment (`42,000` users):** Night orders/user rose **+14.85%** (`0.7467` vs. `0.6501`, `p < 0.0001`), but the lift decayed from **+36.57%** in Week 1 to **−0.03%** (`p = 0.9940`) by Week 8. Night conversion (`p = 0.3773`) and Night AOV (`p = 0.7081`) did not move, Day orders/user showed no clear change (**+0.95%**, `p = 0.2752`), and Total CM1/user fell **−₹7.47** (`p = 0.0204`; Holm `p = 0.0611`; covariate-adjusted `−₹7.11`, `p = 0.0071`).

## Setup & Running Locally

1. **Raw data:** Place raw CSV/JSON files in `data/raw/` (not committed to git).
2. **Dashboard dependencies:** `requirements.txt` (`streamlit`, `plotly`, `pandas`, `numpy`, `pyarrow`) runs `streamlit run app.py`:
   ```bash
   python -m pip install -r requirements.txt
   ```
3. **Analysis & test dependencies:** `requirements-dev.txt` (including `duckdb==2.0.0`, `scipy`, and `pytest`) is required to re-run `sql/` scripts, `src/forecast.py`, and `tests/`:
   ```bash
   python -m pip install -r requirements-dev.txt
   ```
4. **Run the dashboard:**
   ```bash
   streamlit run app.py
   ```
5. **Run the 28-day demand forecast pipeline:**
   ```bash
   python src/forecast.py
   ```
6. **Run tests:**
   ```bash
   pytest -v
   ```

## Repository Layout

```text
.
├── .devcontainer/
│   └── devcontainer.json
├── .gitignore
├── app.py                                           # Streamlit dashboard (incl. Ask the Data tab)
├── requirements.txt                                 # Dashboard runtime dependencies (streamlit, plotly, pandas, numpy, pyarrow)
├── requirements-dev.txt                             # Analysis & test dependencies (duckdb==2.0.0, scipy, pytest)
├── README.md
├── data/
│   └── processed/
│       ├── experiment_balance.csv
│       ├── experiment_compliance.csv
│       ├── experiment_metrics_summary.csv
│       ├── experiment_metrics_summary.parquet
│       ├── experiment_sensitivity_cm1_weekly.csv
│       ├── experiment_sensitivity_multiplicity.csv
│       ├── experiment_sensitivity_reg_adj.csv
│       ├── experiment_user_summary.parquet
│       ├── experiment_weekly_novelty.csv
│       ├── forecast_backtest.csv
│       ├── forecast_daily.csv
│       ├── forecast_summary.csv
│       ├── orders_cancelled.parquet
│       ├── orders_clean.parquet
│       ├── orders_delivered.parquet
│       ├── orders_refunded.parquet
│       └── store_nights.parquet
├── reports/
│   ├── ai_judgment.md
│   ├── answers.md
│   ├── cfo_memo.md
│   ├── data_audit.md
│   ├── data_quality_report.csv
│   ├── experiment.md
│   ├── report.md
│   └── report.pdf
├── sql/
│   ├── 01_cleaning.sql
│   ├── 02_unit_economics.sql
│   ├── 03_q01_to_q12.sql
│   ├── 04_experiment.sql
│   └── 05_day_ordering.sql
├── src/
│   ├── audit.py
│   ├── cleaning.py
│   ├── dashboard_metrics.py
│   ├── experiment.py
│   ├── forecast.py
│   ├── metrics.py
│   └── validation.py
└── tests/
    └── test_dashboard.py
```
