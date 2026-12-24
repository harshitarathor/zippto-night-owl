# AI Judgment, Oversight & Debugging Log — Zippto Night Owl Economics

This document records the analytical judgment calls, AI/default-assumption oversights caught during review, and engineering/UI fixes applied across SQL (`sql/`), Python pipelines (`src/`), experimentation (`src/experiment.py`), and the Streamlit dashboard (`app.py`).

**Evidence Labeling Convention:**
- **Repo-verified:** Directly backed by committed code, SQL, git diffs, or saved outputs in `data/processed/` and `reports/`.
- **Author-reported:** Process/discovery details not provable from git history alone (where a fix is in git but how it was spotted is not, the entry is labeled **Hybrid** and each part is noted).

---

## Summary Table

| # | Area / Entry | Category | Evidence | Primary Reference |
| --- | --- | --- | --- | --- |
| 1 | IST Audit Date-Range, Cleaning & Deduplication | Data Engineering | Repo-verified | `5aaa5e7`, `4152d99`, `src/audit.py`, `sql/01_cleaning.sql`, `reports/data_quality_report.csv` |
| 2 | Revenue Definitions, Store-Night Spine & City Margin Trap | Accounting & Unit Economics | Repo-verified | `00b7b9f`, `12d74cc`, `sql/02_unit_economics.sql`, `reports/answers.md` |
| 3 | Refund Inheritance & Sensitivity Accounting | Accounting & Reconciliation | Repo-verified | `sql/01_cleaning.sql`, `sql/02_unit_economics.sql`, `reports/answers.md` |
| 4 | On-Time SLA Boundary Condition (`<=` vs. `<`) | Metric Definition | Repo-verified | `sql/03_q01_to_q12.sql`, `reports/answers.md` (Q5) |
| 5 | Experiment Rigor, Multiplicity & Novelty Decay | Experimentation | Repo-verified | `63ef95c`, `12d74cc`, `src/experiment.py`, `reports/experiment.md` |
| 6 | Reproducibility & Deterministic Ordering | Numerical & Pipeline QA | Repo-verified | `12d74cc`, `sql/04_experiment.sql`, `src/experiment.py` |
| 7 | Dashboard UX, Formatting & Visual QA Fixes | Dashboard & Visual QA | Hybrid (code: Repo-verified; visual discovery: Author-reported / not recorded) | `369b983`, `79fdafb`, `1001585`, `app.py` |

---

## Detailed Entries

### 1. IST Audit Date-Range, Cleaning & Deduplication Rules
- **Problem / Default Assumption:**
  - In the initial audit (`09a6175`), `infer_dates()` in `src/audit.py` parsed all `created_at` strings with `pd.to_datetime(series, errors="coerce", utc=True)`, treating naive IST app timestamps as UTC and shifting `orders.created_at` min/max to UTC (`2026-08-03 00:30:34+00:00` to `2026-11-22 23:33:47+00:00`).
  - Raw `orders.csv` (`340,249` rows) mixed `legacy_pos` UTC timestamps (`Z` suffix, `102,224` rows) with naive IST `app` timestamps, contained `102,359` non-standard city spellings/casings (`Bombay`, `BLR`, `Bangalore`, `Gurgaon`, `Hyd`, trailing spaces/lowercase), exact duplicate rows, conflicting-format duplicate `order_id` rows, and `is_test = TRUE` QA rows (`C_TEST_QA`).
- **How It Was Caught:**
  - *Repo-verified:* Audit inspection (`reports/data_audit.md`) flagged `legacy_pos` vs. `app` timestamp format divergence, `city` aliases, and duplicate `order_id` groups differing across `city`, `created_at`, and `source_system`. Discovery method for the `5aaa5e7` IST audit fix is not recorded in git.
- **Exact Fix & Repo Reference:**
  - Commit `5aaa5e7` (`src/audit.py`, `reports/data_audit.md`): Updated `infer_dates()` to split `Z`-suffixed timestamps (converted from UTC to `Asia/Kolkata`) from naive timestamps (localized directly to `Asia/Kolkata`), correcting `orders.created_at` range to `2026-08-03 06:00:31+05:30` through `2026-11-23 05:03:47+05:30`.
  - Commit `4152d99` (`sql/01_cleaning.sql`, `src/cleaning.py`, `reports/data_quality_report.csv`):
    1. Converted `Z`-suffixed `legacy_pos` timestamps by `+ INTERVAL '5 hours 30 minutes'` and parsed `app` timestamps directly as IST.
    2. Mapped all `city` variants to 4 canonical cities (`0` unmapped rows).
    3. Verified via `check_duplicate_order_id_consistency()` in `src/cleaning.py` that after standardizing city and IST timestamp, all repeated `order_id` groups match on every non-`source_system` column.
    4. Applied two-stage deduplication (`1,133` exact duplicates + `2,569` conflicting-format `order_id` duplicates preferring `app` over `legacy_pos` = `3,702` total removed) and excluded `900` `is_test = TRUE` rows, leaving `335,647` clean rows (`316,981` delivered, `10,005` refunded, `8,661` cancelled).
    5. Confirmed `0` delivered orders and `0` cancelled orders in `04:00–05:59 IST` (`ist_hour` 4–5), validating the Night (`00:00–03:59 IST`) vs. Day (`04:00–23:59 IST`) partition.
- **Impact on Decision:** Prevents misclassifying UTC `legacy_pos` orders into wrong IST hours/dates, eliminates double-counted orders and test traffic, and establishes a clean `173,726`-order post-launch baseline (`29,343` Night / `144,383` Day).

### 2. Metric Definitions & Accounting Traps
- **Problem / Default Assumption:**
  - Conflating **Net Sales Value** (`GMV - refunds`, discounts not deducted) with **Net Revenue** (Zippto's take: `0.22 * (GMV - discount) + delivery_fee`, before costs and without deducting refunds).
  - Risk of omitting fixed dark-store night costs on zero-order store-nights or misallocating them to Day/pre-launch periods if joined naively from order rows.
  - Assuming the city with the worst Night CM2/order (Hyderabad, `-₹52.14`) also has the worst per-order unit economics (AOV / CM1).
- **How It Was Caught:**
  - *Repo-verified:* `sql/02_unit_economics.sql` explicitly constructs the `store_nights` spine and checks `night_orders_count = 0` and `check_non_night_enabled_orders`. Revenue definition clarification was explicitly added to `app.py` in commit `12d74cc` (discovery method not recorded in git).
- **Exact Fix & Repo Reference:**
  - `sql/02_unit_economics.sql`, `reports/answers.md` (Q6, Q7): Built `store_nights.parquet` as a cross-join of `16` `night_enabled` stores × `56` post-launch nights (`2026-09-28..2026-11-22` = `896` store-nights, `0` zero-order nights, `0` non-`night_enabled` night orders), totaling `₹20,60,800` at `₹2,300/night`, with `₹0` allocated to Day orders and pre-launch Weeks 1–8.
  - `app.py` (`12d74cc`): Added explicit methodology distinction between Tab 1 Net Sales Value and Tab 2 Net Revenue.
  - `orders_delivered.parquet` / `reports/answers.md` (Q7): Verified that Hyderabad actually has the **highest** Night AOV (`₹478.21`) and **highest** Night CM1/order (`₹49.65`) across all 4 cities (ahead of Bengaluru `₹477.32`/`₹49.39`, Mumbai `₹472.94`/`₹48.01`, Gurugram `₹471.39`/`₹47.68`), yet posts the worst Night CM2/order (`-₹52.14` vs. Gurugram `-₹50.65`) because lower Night volume (`5,061` vs. `5,239` orders) spreads the identical `₹5,15,200` city store-night cost (`4 stores × 56 nights × ₹2,300`) across fewer orders.
- **Impact on Decision:** Directs leadership away from cutting basket size or promos in Hyderabad and toward fixed-cost / store-utilization levers (volume density or selective store hours).

### 3. Refund Reconciliation & Sensitivity Accounting
- **Problem / Default Assumption:**
  - `REFUNDED` rows (`10,005` clean rows) have `-R`-suffixed `order_id`s and negative `gmv`, and do not directly match `DELIVERED` rows on `order_id`. Moreover, the literal `cost_sheet.json` Net Revenue formula does not deduct refunds.
- **How It Was Caught:**
  - *Repo-verified:* `reports/data_audit.md` noted `0` `order_id`s shared directly between non-`REFUNDED` and `REFUNDED` rows; `sql/01_cleaning.sql` and `sql/02_unit_economics.sql` implement `base_order_id` linking and dual CM2 reporting.
- **Exact Fix & Repo Reference:**
  - `sql/01_cleaning.sql`: Stripped `-R` suffix (`REGEXP_REPLACE(order_id, '-R$', '')`) to form `base_order_id` (`0` orphan refunds in `reports/data_quality_report.csv`).
  - `sql/02_unit_economics.sql` & `reports/answers.md` (Q6, Q7, Q9): Joined `orders_refunded.parquet` onto `orders_delivered.parquet` on `order_id = base_order_id` so refunds inherit the original order's `city`, `created_at_ist`, `is_night`, and `since_launch`. Reported both primary CM2 (`-₹21.52/order` Night, `₹97.17/order` Day) and refund-adjusted sensitivity `cm2_adj_refund = cm2 - 0.22 * refund_gmv` (`-₹24.36/order` Night, `₹94.88/order` Day).
- **Impact on Decision:** Ensures refund attribution matches the originating order's time/city and shows that Night Owl's loss deepens by `₹2.84/order` when lost gross margin on refunds is included.

### 4. On-Time SLA Boundary Condition (`<=` vs. `<`)
- **Problem / Default Assumption:**
  - Using strict inequality (`delivered_minutes < promised_minutes`) instead of inclusive (`delivered_minutes <= promised_minutes`) silently classifies exact-promise deliveries as late.
- **How It Was Caught:**
  - *Repo-verified:* `sql/03_q01_to_q12.sql` and `reports/answers.md` (Q5) explicitly track `exact_boundary_orders`.
- **Exact Fix & Repo Reference:**
  - `sql/03_q01_to_q12.sql` & `reports/answers.md` (Q5): Defined on-time as `delivered_minutes <= promised_minutes` and logged `delivered_minutes = promised_minutes` counts (`2,539` Night orders and `15,823` Day orders since launch), yielding `80.3122%` Night vs. `66.5840%` Day on-time rates.
- **Impact on Decision:** Prevents understating operational SLA reliability by ~8.7 pp at Night and ~11.0 pp during the Day.

### 5. Experiment Rigor, Multiplicity & Novelty Decay
- **Problem / Default Assumption:**
  - Evaluating a free-delivery experiment only on Night orders/user (`+14.85%`, `p < 0.0001`) or a single unadjusted p-value (`Total CM1/user` raw `p = 0.0204`) risks mistaking a temporary promotional spike for sustainable unit-economic lift, or overstating significance across multiple primary endpoints.
- **How It Was Caught:**
  - *Repo-verified:* Built into `src/experiment.py` and `reports/experiment.md` (commit `63ef95c`, updated in `12d74cc`).
- **Exact Fix & Repo Reference:**
  - `src/experiment.py`, `reports/experiment.md`, `data/processed/experiment_*.csv`:
    - **Balance & Covariate Adjustment:** Verified no SRM (`p = 0.3389`) and city balance (`p = 0.4925`), detected slight baseline imbalance in signup date (`p = 0.0088`) and pre-launch active share (`p = 0.0017`), and ran covariate-adjusted OLS with HC1 robust SEs (`Total CM1/user` `-₹7.465` raw -> `-₹7.1129` adjusted, `p = 0.0071`).
    - **Multiplicity Transparency (`experiment_sensitivity_multiplicity.csv`):** Reported unadjusted (`p = 0.0204`), Holm-adjusted (`p = 0.0611`, `sig_at_0_05_holm = False`), and Bonferroni-adjusted (`p = 0.0814`) p-values across `m = 4` primary outcomes rather than cherry-picking one.
    - **Treatment Compliance (`experiment_compliance.csv`):** Verified `100.00%` zero-fee compliance on post-launch `free_delivery` night orders (`15,754` orders, `₹0.00` avg fee) vs. `0.00%` in `control` (`13,589` orders, `₹25.00` avg fee) and Day/pre-launch (`₹15.00`).
    - **Weekly Novelty Decay (`experiment_weekly_novelty.csv`):** Tracked weekly lift from `+36.57%` in post-launch Week 1 (overall Week 9, `p < 0.0001`) to `-0.03%` in post-launch Week 8 (overall Week 16, `p = 0.9940`), with a formal interaction slope of `-0.00337` orders/user/week (`p = 0.0000`).
- **Impact on Decision:** Supports rejecting blanket free night delivery: it did not raise conversion (`p = 0.3773`) or AOV (`p = 0.7081`), reduced Total CM1/user, and lost all order-frequency lift by Week 8.

### 6. Reproducibility & Numerical Precision Fixes
- **Problem / Default Assumption:**
  - Multi-threaded DuckDB queries without explicit `ORDER BY` clauses can return rows in non-deterministic order, shifting floating-point summation and `SEED = 42` bootstrap resampling across runs.
- **How It Was Caught:**
  - *Repo-verified:* Fixed in commit `12d74cc` (`sql/04_experiment.sql`, `src/experiment.py`); how the non-determinism was originally triggered is not recorded in git.
- **Exact Fix & Repo Reference:**
  - Commit `12d74cc`: Added `con.execute("SET threads = 1")` in `src/experiment.py`; added `ORDER BY e.customer_id` (`USER_LEVEL_DATASET`), `ORDER BY e.customer_id, w.week_num` (`USER_WEEK_NOVELTY`), `ORDER BY o.customer_id, o.order_id` (order-level Night AOV regression), and `ORDER BY customer_id, week_num` (weekly CM1 query); and sorted `users_df`, `uw_df`, `trt_df`, `ctrl_df`, and `night_orders_df` in pandas before bootstrap/OLS. (No separate bootstrap-array sorting commit exists in git history.)
- **Impact on Decision:** Guarantees bit-reproducible experiment estimates, confidence intervals, and p-values across reruns.

### 7. Dashboard UX, Formatting & Visual QA Fixes
- **Problem / Default Assumption:**
  - Initial dashboard (`1001585`) had truncated multi-row KPI cards, clipped side-by-side Experiment sensitivity tables, independent waterfall y-axes that distorted Night vs. Day visual scale, unsorted Store Summary rows without a blended-margin warning, ambiguous `Store Cost` column labels, signed `-0.0000` artifacts, ASCII `-₹` line-breaking, and internal `"Stage C"` jargon.
- **How It Was Caught:**
  - *Hybrid:* Code changes are **Repo-verified** in commit `79fdafb` (`app.py`); how the visual/screenshot issues were discovered during review is **Author-reported / not recorded** in git.
- **Exact Fix & Repo Reference:**
  - Commit `79fdafb` (`app.py`):
    1. Replaced 2-column × 8-metric KPI grids with 4 headline KPIs + a full-width `Night vs. Day Performance` comparison table.
    2. Stacked Experiment sensitivity and audit tables full-width inside collapsed `st.expander` blocks.
    3. Synchronized Night and Day waterfall y-axes via `shared_y_range`.
    4. Sorted Store Summary by `store_id` ascending and added caption: *"CM1 / Order and CM2 / Order in this store table are blended across Day + Night orders."*
    5. Renamed `Store Cost` / `Night Store Cost` columns to `Night Store Cost (Total)`.
    6. Normalized `-0.0000` / `-0.00%` to `0.0000` / `0.00%` via `fmt_zero_norm()` and `fmt_signed_pct()`.
    7. Replaced ASCII `-` before `₹` and numbers with Unicode minus `\u2212` (`to_unicode_minus()`, `fmt_inr_disp()`, `fmt_signed_inr()`).
    8. Removed internal `"Stage C"` references from UI headers and info banners.
- **Impact on Decision:** Eliminates visual scale distortion, prevents misreading total store cost as per-order cost, and makes executive/experiment tables readable without horizontal clipping.

---

## Resolved Post-Audit

1. **Asymmetric p-value & wording in `app.py` Executive Verdict (Repo-verified in commit `369b983`):**
   - *Originally caught:* `app.py` previously highlighted only the covariate-adjusted `p = 0.0071` (`−₹7.11`), omitted the Holm-adjusted `p = 0.0611` (and Bonferroni `p = 0.0814`) for the unadjusted primary result (`−₹7.47`, raw `p = 0.0204`, `sig_at_0_05_holm = False`), phrased the impact as `"reduced Total CM1/user by −₹7.11"` (double negative), and did not clarify that verdict figures are unaffected by sidebar filters.
   - *Resolution:* Executive Verdict now reports both covariate-adjusted `−₹7.11` (`p = 0.0071`) and unadjusted `−₹7.47` (`p = 0.0204`, Holm `p = 0.0611`, explicitly noted as not significant at 0.05 after Holm correction), removes the `"reduced by -₹"` double negative (`"changed Total CM1/user by"`), and labels the figures as full-experiment & overall Weeks 9–16 results unaffected by sidebar filters.
2. **Hardcoded Weekly Trends headline in `app.py` (Repo-verified in commit `369b983`):**
   - *Originally caught:* `app.py` previously hardcoded `"yet Night CM2/order stayed negative every week."`, which failed for Bengaluru where Night CM2/order was positive in post-launch Weeks 1–3 (overall Weeks 9–11) before turning negative in Weeks 4–8 (overall Weeks 12–16).
   - *Resolution:* Replaced the static headline with pure helper `format_weekly_trends_headline` computed from filtered Night rows (negative across all 8 default weeks; mixed on Bengaluru with Weeks 12–16 negative and Weeks 9–11 non-negative).
3. **Baseline imbalance disclosure in `reports/experiment.md` Limitations (Updated alongside this log):**
   - *Originally caught:* `data/processed/experiment_balance.csv` showed statistically significant imbalance in signup date (`+2.95d`, Welch `p = 0.0088`, MWU `p = 0.0089`) and pre-launch active share (`+1.05 pp`, `p = 0.0017`), which appeared in Section 1.3 and Section 6.1 but was omitted from Section 5 ("Key Assumptions & Limitations").
   - *Resolution:* Section 5 of `reports/experiment.md` has been updated with the verified `experiment_balance.csv` disclosure (exact metric names, group values, and p-values) and notes that both imbalanced covariates (`signup_days` and `pre_active`) are controlled for alongside `pre_orders` and `pre_cm1` in the covariate-adjusted OLS models in `src/experiment.py`.

---

## What Remains Open / Known Limitations

### Confirmed Analytical Caveats
1. **Refunds excluded from primary Net Revenue:** Following `cost_sheet.json` literally, primary `net_revenue` and `cm2` do not deduct refunded GMV; only `cm2_adj_refund` (`cm2 - 0.22 * refund_gmv`) reflects lost gross margin on refunds.
2. **Pooled CM2 SUTVA interference:** Because `₹2,300/store/night` is allocated across pooled Night Owl volume (`treatment + control`), experiment CM2/user is coupled across arms; causal margin inference relies on CM1/user.
3. **8-week post-launch horizon:** Observation ends at post-launch Week 8 (`2026-11-22`); no causal extrapolation beyond post-launch Week 8 is supported.

### Remaining Repo-Verified Gaps
1. **Missing `README.md` and incomplete `requirements.txt`:** No `README.md` exists at the repo root, and `requirements.txt` lists only `streamlit==1.58.0`, `plotly==6.8.0`, `pandas==3.0.3`, `numpy==2.4.2`, and `pyarrow==24.0.0`, omitting `duckdb`, `scipy`, and `pytest` required by `src/` and `tests/test_dashboard.py`.
