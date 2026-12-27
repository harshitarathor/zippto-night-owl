# Zippto Night Owl — Experiment Analysis Report (Stage C)

- **Unit of analysis:** Assigned user (`42,000` users; `LEFT JOIN` to `orders_delivered.parquet` so 0-order users remain in the denominator as `0`).
- **Pre-launch window:** Weeks 1–8 (`2026-08-03` to `2026-09-27`, 56 days).
- **Post-launch window:** Weeks 9–16 (`2026-09-28` to `2026-11-22`, 56 days).
- **Inference settings:** Fixed seed = `42`, user-level cluster bootstrap iterations = `5,000`.

## 0. Assignment Coverage & Q12 Reconciliation

| user_status | delivered_night_orders_since_launch | distinct_customers |
| --- | --- | --- |
| assigned | 29343 | 8968 |

- All **29,343** delivered night orders since launch belong to assigned users (`0` unassigned).
- **Q12 reconciliation check:** `free_delivery = 0.746706` (expected `0.746706`), `control = 0.650129` (expected `0.650129`) — **PASSED** (within `1e-6`).

## 1. Randomisation & Pre-Launch Balance

### 1.1 Sample Ratio Mismatch (SRM)

| experiment_group | assigned_users | share_pct |
| --- | --- | --- |
| free_delivery | 21098 | 50.2333 |
| control | 20902 | 49.7667 |

- **SRM Chi-square test (vs. 50/50):** $\chi^2 = 0.9147$, $p = 0.3389$ — **No SRM detected.**

### 1.2 City Balance

| experiment_group | Bengaluru | Gurugram | Hyderabad | Mumbai |
| --- | --- | --- | --- | --- |
| control | 7119 | 3798 | 3731 | 6254 |
| free_delivery | 7255 | 3729 | 3727 | 6387 |

- **City Chi-square test:** $\chi^2 = 2.4062$, $p = 0.4925$ — **Balanced across cities.**

### 1.3 Pre-Launch Covariate Balance

| Check | free_delivery | control | Diff (T - C) | Test | p_value |
| --- | --- | --- | --- | --- | --- |
| Signup date (mean date; days since 2025-06-30) | 2026-01-17 (201.38d) | 2026-01-14 (198.43d) | +2.95d | Welch t-test / Mann-Whitney U | 0.0088 (MWU: 0.0089) |
| Pre-launch active share (>=1 order) | 86.82% | 85.77% | +1.05 pp | Two-proportion z-test | 0.0017 |
| Pre-launch orders / user | 3.4076 | 3.4141 | -0.0065 | Welch t-test | 0.8257 |
| Pre-launch CM1 / user (INR) | 331.3982 | 333.5692 | -2.1710 | Welch t-test | 0.4845 |
| Pre-launch AOV (gross GMV, active users) | 575.71 | 577.87 | -2.16 | Cluster-robust ratio z-test | 0.1379 |

## 2. Treatment Manipulation / Compliance Check

| experiment_group | period | hour_band | delivered_orders | avg_delivery_fee | zero_fee_orders | pct_zero_fee |
| --- | --- | --- | --- | --- | --- | --- |
| free_delivery | Pre-launch (W1-8) | Day (06-23h) | 71893 | 15.0 | 0 | 0.0 |
| free_delivery | Post-launch (W9-16) | Day (06-23h) | 72871 | 15.0 | 0 | 0.0 |
| free_delivery | Post-launch (W9-16) | Night (00-03h) | 15754 | 0.0 | 15754 | 100.0 |
| control | Pre-launch (W1-8) | Day (06-23h) | 71362 | 15.0 | 0 | 0.0 |
| control | Post-launch (W9-16) | Day (06-23h) | 71512 | 15.0 | 0 | 0.0 |
| control | Post-launch (W9-16) | Night (00-03h) | 13589 | 25.0 | 0 | 0.0 |

- **Compliance finding:** 100.00% of post-launch night orders in `free_delivery` have `delivery_fee == 0.0` (avg `0.00 INR`), and 0.00% of `control` night orders or any day/pre-launch orders have `delivery_fee == 0.0` (control night avg `25.00 INR`; day avg `15.00 INR`). No leakage or non-compliance detected (hence no city breakdown needed).

## 3. Post-Launch Experiment Outcomes & Inference (2026-09-28..2026-11-22)

> **Outcome hierarchy (fixed prior to analysis):**
> - **Primary outcomes:** Night conversion (%), Night orders / user, Night AOV (gross GMV), Total CM1 / user (Night + Day).
> - **Secondary outcomes:** All other frequency, AOV, CM1, refund, and CM2 metrics.

### 3.1 Primary Outcomes

| metric | free_delivery | control | abs_diff | diff_ci_95 | lift_pct | lift_ci_95_pct | p_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Night conversion (%) | 21.5281 | 21.175 | 0.3531 | [-0.4156, +1.1352] | 1.67 | [-1.92%, +5.44%] | 0.3773 |
| Night orders / user | 0.7467 | 0.6501 | 0.0966 | [+0.0686, +0.1256] | 14.85 | [+10.30%, +19.77%] | < 0.0001 |
| Night AOV (gross GMV, INR) | 475.5359 | 474.5427 | 0.9932 | [-4.1268, +6.2565] | 0.21 | [-0.86%, +1.32%] | 0.7081 |
| Total CM1 / user (Night + Day, INR) | 364.3706 | 371.8357 | -7.465 | [-13.6072, -1.1711] | -2.01 | [-3.64%, -0.32%] | 0.0204 |

### 3.2 Secondary & Sensitivity Outcomes

| metric | free_delivery | control | abs_diff | diff_ci_95 | lift_pct | lift_ci_95_pct | p_value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Day orders / user | 3.4539 | 3.4213 | 0.0326 | [-0.0247, +0.0920] | 0.95 | [-0.72%, +2.71%] | 0.2752 |
| Total orders / user (Night + Day) | 4.2006 | 4.0714 | 0.1292 | [+0.0637, +0.1956] | 3.17 | [+1.55%, +4.86%] | 0.0001 |
| All-order AOV (gross GMV, INR) | 558.5882 | 558.1477 | 0.4405 | [-2.1768, +3.0135] | 0.08 | [-0.39%, +0.54%] | 0.7372 |
| Night CM1 / user (INR) | 27.8211 | 40.2984 | -12.4774 | [-14.1473, -10.7543] | -30.96 | [-34.16%, -27.45%] | < 0.0001 |
| Day CM1 / user (INR) | 336.5496 | 331.5372 | 5.0124 | [-0.9926, +11.1236] | 1.51 | [-0.30%, +3.38%] | 0.1062 |
| Night CM1 / order (INR) | 37.2584 | 61.9853 | -24.7269 | [-25.8318, -23.5580] | -39.89 | [-41.37%, -38.35%] | < 0.0001 |
| All-order CM1 / order (INR) | 86.7418 | 91.3281 | -4.5863 | [-5.2273, -3.9515] | -5.02 | [-5.71%, -4.34%] | < 0.0001 |
| Refund-adj Night CM1 / user (INR) | 25.7081 | 38.4422 | -12.7341 | [-14.3153, -11.1043] | -33.13 | [-36.30%, -29.65%] | < 0.0001 |
| Refund-adj Total CM1 / user (INR) | 354.3653 | 362.118 | -7.7527 | [-13.8062, -1.4899] | -2.14 | [-3.78%, -0.42%] | 0.0140 |
| Night refund rate (%) | 2.7048 | 2.7349 | -0.0301 | [-0.3968, +0.3159] | -1.1 | [-13.39%, +12.37%] | 0.8678 |
| Night CM2 / user (INR, pooled fixed cost*) | -24.5768 | -5.4058 | -19.1711 | [-20.4831, -17.8721] | 354.64 | [+295.81%, +430.69%] | < 0.0001 |
| Total CM2 / user (INR, pooled fixed cost*) | 311.9727 | 326.1314 | -14.1587 | [-20.3137, -7.9085] | -4.34 | [-6.17%, -2.44%] | < 0.0001 |

> `*` **Pooled CM2 interference warning:** Night CM2 and Total CM2 allocate the fixed `2,300 INR/night` dark-store cost across pooled Night Owl volume (`treatment + control` orders). Because `free_delivery` increases order volume, it lowers the per-order fixed-cost allocation for *both* groups, violating SUTVA (interference between treatment and control). Use **CM1** for unbiased causal margin inference.

## 4. Novelty Effect Analysis (Post-Launch Weeks 1–8 / Overall Weeks 9–16)

| week_num | overall_week | week_range | orders_trt | orders_ctrl | orders_diff | orders_diff_ci | orders_lift_pct | orders_lift_ci | orders_p | conv_trt_pct | conv_ctrl_pct | conv_diff_pp | conv_diff_ci_pp | conv_lift_pct | conv_lift_ci | conv_p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 9 | 2026-09-28..2026-10-04 | 0.1084 | 0.0794 | 0.029 | [+0.0223, +0.0358] | 36.57 | [+26.93%, +46.95%] | < 0.0001 | 8.57 | 6.61 | 1.96 | [+1.47, +2.46] | 29.68 | [+21.38%, +38.70%] | < 0.0001 |
| 2 | 10 | 2026-10-05..2026-10-11 | 0.1003 | 0.0789 | 0.0214 | [+0.0149, +0.0281] | 27.19 | [+18.09%, +36.87%] | < 0.0001 | 8.14 | 6.75 | 1.4 | [+0.91, +1.90] | 20.71 | [+12.96%, +29.22%] | < 0.0001 |
| 3 | 11 | 2026-10-12..2026-10-18 | 0.0954 | 0.0851 | 0.0103 | [+0.0037, +0.0169] | 12.05 | [+4.15%, +20.68%] | 0.0023 | 7.67 | 7.09 | 0.58 | [+0.09, +1.09] | 8.24 | [+1.24%, +16.03%] | 0.0222 |
| 4 | 12 | 2026-10-19..2026-10-25 | 0.0904 | 0.079 | 0.0114 | [+0.0052, +0.0177] | 14.42 | [+6.45%, +23.30%] | 0.0004 | 7.48 | 6.75 | 0.74 | [+0.26, +1.23] | 10.95 | [+3.75%, +18.90%] | 0.0033 |
| 5 | 13 | 2026-10-26..2026-11-01 | 0.0883 | 0.0801 | 0.0082 | [+0.0019, +0.0145] | 10.19 | [+2.34%, +18.78%] | 0.0112 | 7.31 | 6.78 | 0.53 | [+0.04, +1.01] | 7.8 | [+0.58%, +15.46%] | 0.0341 |
| 6 | 14 | 2026-11-02..2026-11-08 | 0.0917 | 0.0815 | 0.0102 | [+0.0041, +0.0165] | 12.51 | [+4.78%, +20.89%] | 0.0017 | 7.54 | 6.89 | 0.65 | [+0.16, +1.13] | 9.46 | [+2.21%, +16.92%] | 0.0099 |
| 7 | 15 | 2026-11-09..2026-11-15 | 0.088 | 0.0819 | 0.0061 | [-0.0001, +0.0124] | 7.47 | [-0.13%, +15.84%] | 0.0620 | 7.19 | 6.77 | 0.42 | [-0.06, +0.90] | 6.21 | [-0.93%, +13.64%] | 0.0908 |
| 8 | 16 | 2026-11-16..2026-11-22 | 0.0842 | 0.0843 | -0.0 | [-0.0061, +0.0061] | -0.03 | [-7.02%, +7.51%] | 0.9940 | 6.92 | 7.17 | -0.24 | [-0.72, +0.23] | -3.38 | [-9.66%, +3.31%] | 0.3326 |

### 4.1 Formal Trend Test (User-Week Interaction OLS with User-Clustered SEs)

- **Night orders / user (`is_treatment × week_num`):** slope = `-0.00337` orders/user/week, clustered SE = `0.00045`, 95% CI = `[-0.00425, -0.00250]`, $t = -7.523$, $p < 0.0001$.
- **Night conversion (`is_treatment × week_num`):** slope = `-0.2419` pp/week, clustered SE = `0.0333` pp, 95% CI = `[-0.3071, -0.1766]` pp, $t = -7.265$, $p < 0.0001$.
- **Multiple comparisons:** Across 8 weekly checks, a Bonferroni-adjusted $\alpha = 0.05 / 8 = 0.00625$ applies to individual week tests; interpret isolated weekly fluctuations cautiously.

## 5. Key Assumptions & Limitations

1. **Pooled CM2 interference (SUTVA violation):** Fixed night dark-store costs (`2,300 INR/store/night`) are allocated across combined treatment + control orders in `orders_delivered.parquet`, so CM2 per user is coupled across arms.

2. **Potential cannibalization:** Free night delivery could shift daytime demand into night hours; we explicitly test Day orders/user and Total CM1/user to detect substitution.

3. **Multiple comparisons:** We fixed 4 primary outcomes before inspecting results; secondary metrics and 8 weekly novelty checks increase family-wise false-positive risk.

4. **Short 8-week horizon:** Post-launch observation spans only 8 weeks (`2026-09-28..2026-11-22`); longer-term retention, habit formation, or competitive response is unobserved.

5. **External validity:** Results apply to existing Zippto users in 4 metro cities during launch promotions and may not generalize to new markets, unsubsidized pricing, or non-metro cities.

6. **Baseline covariate imbalances:** Two pre-launch covariates in `data/processed/experiment_balance.csv` show statistically significant baseline imbalance ($p < 0.05$): **Signup date (mean date; days since 2025-06-30)** (`2026-01-17 (201.38d)` in `free_delivery` vs. `2026-01-14 (198.43d)` in `control`, Diff = `+2.95d`, Welch $p = 0.0088$, Mann-Whitney U $p = 0.0089$) and **Pre-launch active share (>=1 order)** (`86.82%` vs. `85.77%`, Diff = `+1.05 pp`, two-proportion z-test $p = 0.0017$). No other tested baseline variable has $p < 0.05$ (SRM $p = 0.3389$; city $p = 0.4925$; pre-launch orders/user $p = 0.8257$; pre-launch CM1/user $p = 0.4845$; pre-launch AOV $p = 0.1379$). Both imbalanced covariates (`signup_days` and `pre_active`) are controlled for—alongside `pre_orders` and `pre_cm1`—in the covariate-adjusted OLS models in `src/experiment.py` (Section 6.1), where Total CM1/user changes from `-7.465` INR unadjusted ($p = 0.0204$) to `-7.1129` INR adjusted ($p = 0.0071$).

## 6. Sensitivity Analysis (Primary Results Unchanged)

### 6.1 Covariate-Adjusted Primary Outcomes (Pre-Launch Orders, CM1, Active Flag, Signup Date)

| metric | unadj_diff | adj_diff | robust_se | adj_ci_95 | adj_p_value | se_method |
| --- | --- | --- | --- | --- | --- | --- |
| Night conversion (%) | 0.3531 | 0.3541 | 0.4002 | [-0.4302, +1.1384] | 0.3762 | HC1 robust SE (user-level OLS) |
| Night orders / user | 0.0966 | 0.097 | 0.0151 | [+0.0673, +0.1266] | < 0.0001 | HC1 robust SE (user-level OLS) |
| Night AOV (gross GMV, INR) | 0.9932 | 1.0595 | 2.654 | [-4.1423, +6.2613] | 0.6898 | User-clustered SE (order-level OLS) |
| Total CM1 / user (Night + Day, INR) | -7.465 | -7.1129 | 2.6404 | [-12.2881, -1.9378] | 0.0071 | HC1 robust SE (user-level OLS) |

### 6.2 Multiple-Testing Adjustment for Primary Outcomes (m = 4)

| metric | raw_p | bonferroni_p | holm_p | sig_at_0_05_holm |
| --- | --- | --- | --- | --- |
| Night conversion (%) | 0.3773 | 1.0000 | 0.7546 | False |
| Night orders / user | < 0.0001 | < 0.0001 | < 0.0001 | True |
| Night AOV (gross GMV, INR) | 0.7081 | 1.0000 | 0.7546 | False |
| Total CM1 / user (Night + Day, INR) | 0.0204 | 0.0814 | 0.0611 | False |

### 6.3 Total CM1 / User Difference by Week and Weeks 1–4 vs. Weeks 5–8

| period | free_delivery | control | abs_diff | diff_ci_95 | p_value |
| --- | --- | --- | --- | --- | --- |
| Week 1 (2026-09-28..2026-10-04) | 46.18 | 46.22 | -0.04 | [-1.64, +1.59] | 0.9593 |
| Week 2 (2026-10-05..2026-10-11) | 45.78 | 46.97 | -1.19 | [-2.74, +0.41] | 0.1441 |
| Week 3 (2026-10-12..2026-10-18) | 45.59 | 46.98 | -1.4 | [-2.96, +0.25] | 0.0857 |
| Week 4 (2026-10-19..2026-10-25) | 45.83 | 46.18 | -0.35 | [-2.00, +1.20] | 0.6660 |
| Week 5 (2026-10-26..2026-11-01) | 45.29 | 45.47 | -0.19 | [-1.87, +1.44] | 0.8190 |
| Week 6 (2026-11-02..2026-11-08) | 45.23 | 46.86 | -1.64 | [-3.24, -0.02] | 0.0431 |
| Week 7 (2026-11-09..2026-11-15) | 45.88 | 46.27 | -0.39 | [-1.97, +1.23] | 0.6386 |
| Week 8 (2026-11-16..2026-11-22) | 44.6 | 46.87 | -2.27 | [-3.86, -0.66] | 0.0054 |
| Weeks 1-4 (2026-09-28..2026-10-25) | 183.37 | 186.36 | -2.98 | [-6.75, +0.75] | 0.1228 |
| Weeks 5-8 (2026-10-26..2026-11-22) | 181.0 | 185.48 | -4.48 | [-8.31, -0.55] | 0.0200 |
| Change (Weeks 5-8 minus Weeks 1-4) | -2.38 | -0.88 | -1.5 | [-5.75, +2.72] | 0.4832 |
