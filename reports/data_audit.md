# Zippto Night Owl — Data Audit Report

- **Raw directory:** `data/raw/` (read-only)
- **Cost sheet:** `gross_margin_on_goods=0.22`, `packaging_cost_per_order=7.0`, `night_store_cost_per_store_per_night_inr=2300.0`


## 1. Inventory

### 1.1 Raw Files

| File | Size | Rows | Columns | Kind |
| --- | --- | --- | --- | --- |
| cost_rider_by_hour.csv | 0.2 KB | 24 | 2 | Tabular CSV |
| cost_sheet.json | 0.32 KB | - | - | Reference / Docs |
| customers.csv | 1,145.1 KB | 42,000 | 3 | Tabular CSV |
| experiment_assignment.csv | 1,231.08 KB | 42,000 | 3 | Tabular CSV |
| orders.csv | 36,056.75 KB | 340,249 | 15 | Tabular CSV |
| questions.md | 1.77 KB | - | - | Reference / Docs |
| README.md | 0.79 KB | - | - | Reference / Docs |
| riders.csv | 4.0 KB | 240 | 2 | Tabular CSV |
| stores.csv | 0.61 KB | 28 | 3 | Tabular CSV |

### 1.2 Column Schema, Types, Date Ranges & Missing Values

#### `orders.csv` (340,249 rows × 15 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| order_id | str | 0 | 0.00% | - | - |
| customer_id | str | 0 | 0.00% | - | - |
| store_id | str | 0 | 0.00% | - | - |
| rider_id | str | 0 | 0.00% | - | - |
| city | str | 0 | 0.00% | - | - |
| created_at | str | 0 | 0.00% | 2026-08-03 06:00:31+05:30 | 2026-11-23 05:03:47+05:30 |
| source_system | str | 0 | 0.00% | - | - |
| status | str | 0 | 0.00% | - | - |
| gmv | float64 | 0 | 0.00% | -3166.67 | 4088.4 |
| discount | float64 | 0 | 0.00% | 0.0 | 75.0 |
| delivery_fee | float64 | 0 | 0.00% | 0.0 | 25.0 |
| promo_code | str | 280,899 | 82.56% | - | - |
| promised_minutes | int64 | 0 | 0.00% | 10 | 15 |
| delivered_minutes | float64 | 18,921 | 5.56% | 4.0 | 27.0 |
| is_test | bool | 0 | 0.00% | False | True |

#### `customers.csv` (42,000 rows × 3 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| customer_id | str | 0 | 0.00% | - | - |
| city | str | 0 | 0.00% | - | - |
| signup_date | str | 0 | 0.00% | 2025-06-30 00:00:00+05:30 | 2026-08-03 00:00:00+05:30 |

#### `stores.csv` (28 rows × 3 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| store_id | str | 0 | 0.00% | - | - |
| city | str | 0 | 0.00% | - | - |
| night_enabled | bool | 0 | 0.00% | False | True |

#### `riders.csv` (240 rows × 2 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| rider_id | str | 0 | 0.00% | - | - |
| city | str | 0 | 0.00% | - | - |

#### `experiment_assignment.csv` (42,000 rows × 3 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| customer_id | str | 0 | 0.00% | - | - |
| experiment_group | str | 0 | 0.00% | - | - |
| assigned_at | str | 0 | 0.00% | 2026-09-28 00:00:00+05:30 | 2026-09-28 00:00:00+05:30 |

#### `cost_rider_by_hour.csv` (24 rows × 2 cols)

| Column | Inferred Dtype | Missing Count | Missing % | Min | Max |
| --- | --- | --- | --- | --- | --- |
| hour | int64 | 0 | 0.00% | 0 | 23 |
| rider_cost_per_order | float64 | 0 | 0.00% | 34.0 | 58.0 |

## 2. Keys & Relationships

### 2.1 Primary Key Uniqueness

| Table | Key Column | Total Rows | Unique Non-Null Keys | Repeated Key Rows | Status |
| --- | --- | --- | --- | --- | --- |
| customers.csv | customer_id | 42,000 | 42,000 | 0 | Unique |
| stores.csv | store_id | 28 | 28 | 0 | Unique |
| riders.csv | rider_id | 240 | 240 | 0 | Unique |
| experiment_assignment.csv | customer_id | 42,000 | 42,000 | 0 | Unique |
| orders.csv | order_id | 340,249 | 336,547 | 3,702 | Has duplicates |

### 2.2 Foreign Key Integrity

| Relationship | Child Rows | Null FK | Unmatched Non-Null FK | Unmatched % | Questions Affected |
| --- | --- | --- | --- | --- | --- |
| orders.customer_id -> customers.customer_id | 340,249 | 0 | 917 | 0.27% | Q1-Q12 |
| orders.store_id -> stores.store_id | 340,249 | 0 | 0 | 0.00% | Q6, Q7 |
| orders.rider_id -> riders.rider_id | 340,249 | 0 | 0 | 0.00% | Q6, Q7 |
| orders.customer_id -> experiment_assignment.customer_id | 340,249 | 0 | 917 | 0.27% | Q12 |
| experiment_assignment.customer_id -> customers.customer_id | 42,000 | 0 | 0 | 0.00% | Q12 |

**Issue — Unmatched FK: `orders.customer_id -> customers.customer_id`** (917 rows, affects Q1-Q12)

- **Proposed fix:** Inspect whether unmatched keys are test/internal records or missing dimension rows; exclude test records and decide whether to retain or impute orphan dimension keys.

| order_id | customer_id | store_id | rider_id | status | is_test |
| --- | --- | --- | --- | --- | --- |
| T0255645 | C_TEST_QA | SBEN01 | RBEN012 | DELIVERED | True |
| T0097453 | C_TEST_QA | SMUM03 | RMUM050 | DELIVERED | True |
| T0284164 | C_TEST_QA | SMUM00 | RMUM042 | DELIVERED | True |
| T0123044 | C_TEST_QA | SHYD03 | RHYD036 | DELIVERED | True |
| T0034652 | C_TEST_QA | SGUR04 | RGUR049 | DELIVERED | True |

**Issue — Unmatched FK: `orders.customer_id -> experiment_assignment.customer_id`** (917 rows, affects Q12)

- **Proposed fix:** Inspect whether unmatched keys are test/internal records or missing dimension rows; exclude test records and decide whether to retain or impute orphan dimension keys.

| order_id | customer_id | store_id | rider_id | status | is_test |
| --- | --- | --- | --- | --- | --- |
| T0255645 | C_TEST_QA | SBEN01 | RBEN012 | DELIVERED | True |
| T0097453 | C_TEST_QA | SMUM03 | RMUM050 | DELIVERED | True |
| T0284164 | C_TEST_QA | SMUM00 | RMUM042 | DELIVERED | True |
| T0123044 | C_TEST_QA | SHYD03 | RHYD036 | DELIVERED | True |
| T0034652 | C_TEST_QA | SGUR04 | RGUR049 | DELIVERED | True |

## 3. Duplicates

| Category | Count | % of Raw Orders | Questions Affected |
| --- | --- | --- | --- |
| Exact duplicate rows (all columns identical, extra copies) | 1,133 | 0.33% | Q1, Q10 |
| Exact duplicate rows (total rows involved, keep=False) | 2,266 | 0.67% | Q1, Q10 |
| Repeated non-REFUNDED order_ids with differing columns (extra rows) | 2,488 | 0.73% | Q1, Q10 |
| Repeated non-REFUNDED order_ids (total rows involved) | 4,976 | 1.46% | Q1, Q10 |
| order_ids shared between non-REFUNDED and REFUNDED rows (expected refund link) | 0 | - | Q2, Q6, Q9 |

### 3.1 Exact Duplicate Examples

- **Proposed fix:** Drop exact duplicate rows (`drop_duplicates(keep='first')`).

| order_id | customer_id | store_id | created_at | status | gmv | is_test |
| --- | --- | --- | --- | --- | --- | --- |
| O0000987 | C002222 | SHYD06 | 2026-08-05 20:18:58 | DELIVERED | 529.04 | False |
| O0000987 | C002222 | SHYD06 | 2026-08-05 20:18:58 | DELIVERED | 529.04 | False |
| O0001063 | C002448 | SMUM03 | 2026-08-03T14:53:50Z | DELIVERED | 753.14 | False |
| O0001063 | C002448 | SMUM03 | 2026-08-03T14:53:50Z | DELIVERED | 753.14 | False |
| O0001199 | C002788 | SMUM02 | 2026-08-03 12:40:31 | DELIVERED | 426.04 | False |
| O0001199 | C002788 | SMUM02 | 2026-08-03 12:40:31 | DELIVERED | 426.04 | False |

### 3.2 Repeated `order_id` with Differing Columns (Non-Refund)

Columns that differ across repeated non-refund `order_id` groups:

| Differing Column | Conflicting order_id Groups |
| --- | --- |
| city | 1,739 |
| created_at | 1,497 |
| source_system | 1,497 |

- **Proposed fix:** Confirm tie-breaker rule (e.g., keep latest/IST/non-null row) before deduplicating.

| order_id | customer_id | city | created_at | source_system | status | gmv | delivered_minutes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| O0000129 | C000269 | mumbai | 2026-08-03 07:09:24 | app | DELIVERED | 473.98 | 12.0 |
| O0000129 | C000269 | Mumbai | 2026-08-03T01:39:24Z | legacy_pos | DELIVERED | 473.98 | 12.0 |
| O0000131 | C000273 | Gurugram | 2026-08-07T00:51:08Z | legacy_pos | DELIVERED | 689.88 | 12.0 |
| O0000131 | C000273 | Gurugram | 2026-08-07 06:21:08 | app | DELIVERED | 689.88 | 12.0 |
| O0000206 | C000426 | Bengaluru | 2026-08-04 13:51:29 | app | DELIVERED | 352.27 | 17.0 |
| O0000206 | C000426 | Bengaluru | 2026-08-04T08:21:29Z | legacy_pos | DELIVERED | 352.27 | 17.0 |

## 4. Categories & Special Rows

### 4.1 City Spellings & Casing

| Raw City Value | Canonical City | Orders | % | Flag |
| --- | --- | --- | --- | --- |
| 'Bengaluru' | Bengaluru | 80,300 | 23.60% | Standard |
| 'Mumbai' | Mumbai | 72,839 | 21.41% | Standard |
| 'Gurugram' | Gurugram | 42,640 | 12.53% | Standard |
| 'Hyderabad' | Hyderabad | 42,111 | 12.38% | Standard |
| 'Bombay' | Mumbai | 15,687 | 4.61% | Non-standard |
| 'mumbai' | Mumbai | 15,577 | 4.58% | Non-standard |
| 'bengaluru ' | Bengaluru | 11,624 | 3.42% | Non-standard |
| 'Bangalore' | Bengaluru | 11,578 | 3.40% | Non-standard |
| 'BLR' | Bengaluru | 11,501 | 3.38% | Non-standard |
| 'Gurgaon' | Gurugram | 9,228 | 2.71% | Non-standard |
| 'gurugram' | Gurugram | 9,088 | 2.67% | Non-standard |
| 'hyderabad ' | Hyderabad | 9,041 | 2.66% | Non-standard |
| 'Hyd' | Hyderabad | 9,035 | 2.66% | Non-standard |

**Issue — Non-standard city spellings/casing:** 102,359 rows (30.08%), affects **Q2, Q7**.

- **Proposed fix:** Strip whitespace and standardize casing (and map any aliases if present) to canonical city names.

| order_id | store_id | city | status | gmv |
| --- | --- | --- | --- | --- |
| O0281663 | SMUM04 | mumbai | DELIVERED | 491.49 |
| O0012332 | SBEN02 | bengaluru  | DELIVERED | 881.92 |
| O0097905 | SBEN03 | bengaluru  | DELIVERED | 311.05 |
| O0229191 | SBEN03 | Bangalore | DELIVERED | 413.84 |
| O0115248 | SMUM04 | Bombay | DELIVERED | 519.55 |

Dimension table distinct `city` values:

| Table | Distinct Cities |
| --- | --- |
| customers.csv | 'Bengaluru', 'Gurugram', 'Hyderabad', 'Mumbai' |
| stores.csv | 'Bengaluru', 'Gurugram', 'Hyderabad', 'Mumbai' |
| riders.csv | 'Bengaluru', 'Gurugram', 'Hyderabad', 'Mumbai' |

### 4.2 Order Statuses

| Status | Rows | % |
| --- | --- | --- |
| DELIVERED | 321,328 | 94.44% |
| REFUNDED | 10,128 | 2.98% |
| CANCELLED | 8,793 | 2.58% |

### 4.3 Promo Codes

| Promo Code | Rows | % |
| --- | --- | --- |
| '<NONE>' | 280,899 | 82.56% |
| 'SAVE15' | 53,726 | 15.79% |
| 'NIGHT15' | 5,624 | 1.65% |

### 4.4 Refund Rows & Linkage

| Metric | Count | % |
| --- | --- | --- |
| Total REFUNDED rows | 10,128 | 2.98% |
| REFUNDED rows linked via `order_id` without `-R` suffix | 10,128 | 100.00% |
| Orphan REFUNDED rows (no matching original order_id) | 0 | 0.00% |
| Base order_ids with >1 REFUNDED row (e.g., exact dup refunds) | 123 | - |
| Original order statuses for linked refunds | DELIVERED: 10,112 | - |

- **Questions affected:** Q1 (exclude from delivered count), Q2, Q6, Q7, Q9 (net GMV / refund rate).

- **Proposed fix:** Keep `REFUNDED` rows in a separate refund aggregate (or net by `order_id`) after removing exact duplicates; do not count `REFUNDED` rows as delivered orders.

| order_id | customer_id | city | created_at | status | gmv | discount | delivery_fee |
| --- | --- | --- | --- | --- | --- | --- | --- |
| O0306630-R | C006894 | Mumbai | 2026-11-19 17:30:18 | REFUNDED | -369.65 | 0.0 | 0.0 |
| O0191471-R | C035442 | Mumbai | 2026-10-07 08:55:34 | REFUNDED | -348.86 | 0.0 | 0.0 |
| O0161157-R | C032232 | Mumbai | 2026-10-04 01:51:18 | REFUNDED | -545.61 | 0.0 | 0.0 |
| O0243036-R | C013872 | Bengaluru | 2026-10-27 03:52:17 | REFUNDED | -561.78 | 0.0 | 0.0 |
| O0020136-R | C003951 | Bengaluru | 2026-08-14 04:13:30 | REFUNDED | -226.51 | 0.0 | 0.0 |

### 4.5 Test & Internal Orders

| Test Signal | Rows | % | Questions Affected |
| --- | --- | --- | --- |
| Rows with `is_test == True` | 917 | 0.27% | Q1-Q12 |
| Rows with test/internal pattern in ID/promo but `is_test == False` | 0 | 0.00% | Q1-Q12 |

- **Proposed fix:** Exclude all `is_test == True` rows (and review any pattern-matched rows if present) before computing any business metrics.

| order_id | customer_id | store_id | city | status | gmv | is_test |
| --- | --- | --- | --- | --- | --- | --- |
| T0255645 | C_TEST_QA | SBEN01 | Bengaluru | DELIVERED | 1.0 | True |
| T0097453 | C_TEST_QA | SMUM03 | Bombay | DELIVERED | 1.0 | True |
| T0284164 | C_TEST_QA | SMUM00 | Bombay | DELIVERED | 1.0 | True |
| T0123044 | C_TEST_QA | SHYD03 | Hyderabad | DELIVERED | 1.0 | True |
| T0034652 | C_TEST_QA | SGUR04 | Gurugram | DELIVERED | 1.0 | True |

## 5. Timestamps

### 5.1 Timestamp Format Patterns

| Format Pattern | Rows | % |
| --- | --- | --- |
| YYYY-MM-DD HH:MM:SS (naive) | 238,025 | 69.96% |
| YYYY-MM-DDTHH:MM:SSZ (ISO-8601 UTC) | 102,224 | 30.04% |

### 5.2 UTC vs. IST Identification (`source_system` × Format)

| source_system | YYYY-MM-DD HH:MM:SS (naive) | YYYY-MM-DDTHH:MM:SSZ (ISO-8601 UTC) |
| --- | --- | --- |
| app | 238,025 | 0 |
| legacy_pos | 0 | 102,224 |

- Rows with `Z` UTC suffix: **102,224** (30.04%)

- Rows with `source_system == 'legacy_pos'`: **102,224** (30.04%)

- Rows where `Z` suffix and `legacy_pos` differ: **0**

- **How to tell UTC and IST apart:** UTC rows come from `legacy_pos` and carry ISO-8601 `T...Z` formatting, whereas IST rows come from `app` (or non-`Z` naive `YYYY-MM-DD HH:MM:SS` strings). Converting UTC rows by `+05:30` aligns them to IST.

- **Questions affected:** Q3, Q4, Q5, Q6, Q7, Q8, Q9, Q11, Q12 (night vs. day & since-launch boundaries).

- **Proposed fix:** Parse `Z`-suffixed (UTC) timestamps as UTC and convert to `Asia/Kolkata` (+05:30); parse naive `app` timestamps directly as `Asia/Kolkata`.

Concrete UTC vs. IST examples:

| order_id | source_system | created_at | city | status |
| --- | --- | --- | --- | --- |
| O0070731 | legacy_pos | 2026-08-24T13:17:47Z | Gurugram | DELIVERED |
| O0316234 | legacy_pos | 2026-11-18T16:38:54Z | Bengaluru | DELIVERED |
| O0229191 | legacy_pos | 2026-10-21T12:39:11Z | Bangalore | DELIVERED |
| O0281663 | app | 2026-11-10 18:02:19 | mumbai | DELIVERED |
| O0129039 | app | 2026-09-22 07:25:16 | Bengaluru | DELIVERED |

### 5.3 Order-to-Delivery Duration Anomalies

| Anomaly | Rows | % | Questions Affected |
| --- | --- | --- | --- |
| `delivered_minutes < 0` | 0 | 0.000% | Q5 |
| `delivered_minutes == 0` | 0 | 0.000% | Q5 |
| `delivered_minutes > 120` | 0 | 0.000% | Q5 |
| Missing `delivered_minutes` on DELIVERED orders | 0 | 0.000% | Q5 |
| `promised_minutes <= 0` | 0 | 0.000% | Q5 |

## 6. Store & Experiment Checks

### 6.1 Store Activity & Zero-Order Store-Nights (Since Launch)

- Launch date: **2026-09-28**, Max IST date in delivered orders: **2026-11-22** (**56** nights).

- `night_enabled == True` stores: **16** of **28** total stores.

- Total `night_enabled` store-nights since launch: **896**; store-nights with **0** delivered night orders: **0** (0.00%). Affects **Q6, Q7**.

| store_id | city | night_enabled | First Delivered | Last Delivered | First Night Order | Night Orders (Since Launch) | Zero-Order Nights |
| --- | --- | --- | --- | --- | --- | --- | --- |
| SBEN00 | Bengaluru | True | 2026-08-03 07:03:28 | 2026-11-22 23:56:23 | 2026-09-28 00:01:47 | 2,541 | 0 / 56 |
| SBEN01 | Bengaluru | True | 2026-08-03 06:13:59 | 2026-11-22 23:43:30 | 2026-09-28 00:01:09 | 2,599 | 0 / 56 |
| SBEN02 | Bengaluru | True | 2026-08-03 06:02:33 | 2026-11-22 23:57:51 | 2026-09-28 00:02:46 | 2,510 | 0 / 56 |
| SBEN03 | Bengaluru | True | 2026-08-03 06:21:09 | 2026-11-22 23:45:50 | 2026-09-28 00:02:52 | 2,497 | 0 / 56 |
| SBEN04 | Bengaluru | False | 2026-08-03 06:05:06 | 2026-11-22 23:45:23 | N/A | 0 | 56 / 56 |
| SBEN05 | Bengaluru | False | 2026-08-03 06:29:19 | 2026-11-22 23:49:21 | N/A | 0 | 56 / 56 |
| SBEN06 | Bengaluru | False | 2026-08-03 06:00:31 | 2026-11-22 23:39:51 | N/A | 0 | 56 / 56 |
| SMUM00 | Mumbai | True | 2026-08-03 07:05:26 | 2026-11-22 23:44:31 | 2026-09-28 00:01:28 | 2,180 | 0 / 56 |
| SMUM01 | Mumbai | True | 2026-08-03 07:41:15 | 2026-11-22 23:59:32 | 2026-09-28 00:00:28 | 2,263 | 0 / 56 |
| SMUM02 | Mumbai | True | 2026-08-03 07:01:12 | 2026-11-22 23:58:36 | 2026-09-28 00:01:16 | 2,328 | 0 / 56 |
| SMUM03 | Mumbai | True | 2026-08-03 06:00:34 | 2026-11-22 23:37:28 | 2026-09-28 00:05:57 | 2,262 | 0 / 56 |
| SMUM04 | Mumbai | False | 2026-08-03 06:09:48 | 2026-11-22 23:53:52 | N/A | 0 | 56 / 56 |
| SMUM05 | Mumbai | False | 2026-08-03 06:13:38 | 2026-11-22 23:48:40 | N/A | 0 | 56 / 56 |
| SMUM06 | Mumbai | False | 2026-08-03 06:26:25 | 2026-11-22 23:57:45 | N/A | 0 | 56 / 56 |
| SGUR00 | Gurugram | True | 2026-08-03 07:15:07 | 2026-11-22 23:57:27 | 2026-09-28 00:02:32 | 1,282 | 0 / 56 |
| SGUR01 | Gurugram | True | 2026-08-03 08:27:27 | 2026-11-22 23:59:22 | 2026-09-28 00:09:47 | 1,352 | 0 / 56 |
| SGUR02 | Gurugram | True | 2026-08-03 06:12:54 | 2026-11-22 23:01:51 | 2026-09-28 00:02:22 | 1,318 | 0 / 56 |
| SGUR03 | Gurugram | True | 2026-08-03 06:06:21 | 2026-11-22 23:54:15 | 2026-09-28 00:22:47 | 1,334 | 0 / 56 |
| SGUR04 | Gurugram | False | 2026-08-03 07:47:01 | 2026-11-22 23:47:51 | N/A | 0 | 56 / 56 |
| SGUR05 | Gurugram | False | 2026-08-03 07:46:31 | 2026-11-22 23:59:33 | N/A | 0 | 56 / 56 |
| SGUR06 | Gurugram | False | 2026-08-03 06:28:05 | 2026-11-22 23:49:46 | N/A | 0 | 56 / 56 |
| SHYD00 | Hyderabad | True | 2026-08-03 07:41:23 | 2026-11-22 23:51:16 | 2026-09-28 00:00:33 | 1,270 | 0 / 56 |
| SHYD01 | Hyderabad | True | 2026-08-03 06:36:38 | 2026-11-22 23:31:14 | 2026-09-28 00:11:49 | 1,268 | 0 / 56 |
| SHYD02 | Hyderabad | True | 2026-08-03 06:46:11 | 2026-11-22 23:15:42 | 2026-09-28 00:03:32 | 1,251 | 0 / 56 |
| SHYD03 | Hyderabad | True | 2026-08-03 07:51:01 | 2026-11-22 23:20:14 | 2026-09-28 00:04:04 | 1,310 | 0 / 56 |
| SHYD04 | Hyderabad | False | 2026-08-03 07:05:44 | 2026-11-22 23:38:55 | N/A | 0 | 56 / 56 |
| SHYD05 | Hyderabad | False | 2026-08-03 06:45:37 | 2026-11-22 23:44:10 | N/A | 0 | 56 / 56 |
| SHYD06 | Hyderabad | False | 2026-08-03 06:21:54 | 2026-11-22 23:14:13 | N/A | 0 | 56 / 56 |

### 6.2 Experiment Assignment Checks

| experiment_group | Rows | % |
| --- | --- | --- |
| free_delivery | 21,098 | 50.23% |
| control | 20,902 | 49.77% |

| Check | Result | Questions Affected |
| --- | --- | --- |
| Duplicate `customer_id` rows in `experiment_assignment.csv` | 0 | Q12 |
| Conflicting `experiment_group` for same `customer_id` | 0 | Q12 |
| Orders from unassigned `customer_id`s | 917 (1 users) | Q12 |
| Customers in `customers.csv` not in `experiment_assignment.csv` | 0 | Q12 |
| Top `assigned_at` values | 2026-09-28: 42,000 | Q12 |

- **Proposed fix (unassigned orders):** Exclude unassigned users from Q12 per-assigned-user metrics (or confirm if they are test/pre-launch-only customers).

| order_id | customer_id | created_at | status | is_test |
| --- | --- | --- | --- | --- |
| T0255645 | C_TEST_QA | 2026-10-30T21:24:05Z | DELIVERED | True |
| T0097453 | C_TEST_QA | 2026-09-12T02:20:10Z | DELIVERED | True |
| T0284164 | C_TEST_QA | 2026-11-11 19:48:57 | DELIVERED | True |
| T0123044 | C_TEST_QA | 2026-09-14 12:23:35 | DELIVERED | True |
| T0034652 | C_TEST_QA | 2026-08-10 18:31:44 | DELIVERED | True |

## 7. Numeric Anomalies

| Numeric Check | Rows | % of Orders | Questions Affected |
| --- | --- | --- | --- |
| gmv <= 0 (non-REFUNDED rows) | 0 | 0.000% | Q2, Q4, Q6, Q7, Q9 |
| gmv > 10,000 (extreme high GMV) | 0 | 0.000% | Q2, Q4, Q6, Q7 |
| discount < 0 (non-REFUNDED rows) | 0 | 0.000% | Q6, Q7 |
| discount > gmv (non-REFUNDED, all) | 171 | 0.050% | Q6, Q7 |
| discount > gmv (non-REFUNDED, non-test) | 0 | 0.000% | Q6, Q7 |
| delivery_fee < 0 (non-REFUNDED rows) | 0 | 0.000% | Q6, Q7 |
| delivery_fee > 200 (extreme fee) | 0 | 0.000% | Q6, Q7 |
| gmv >= 0 on REFUNDED rows (expected negative) | 0 | 0.000% | Q2, Q9 |
| promised_minutes <= 0 | 0 | 0.000% | Q5 |
| delivered_minutes < 0 or > 120 | 0 | 0.000% | Q5 |

### 7.1 Non-Refund Numeric Distribution (Min / P1 / Median / P99 / Max)

| Column | Min | P1 | Median | P99 | Max |
| --- | --- | --- | --- | --- | --- |
| gmv | 1.00 | 168.13 | 510.10 | 1471.72 | 4088.40 |
| discount | 0.00 | 0.00 | 0.00 | 75.00 | 75.00 |
| delivery_fee | 0.00 | 0.00 | 15.00 | 25.00 | 25.00 |
| promised_minutes | 10.00 | 10.00 | 10.00 | 15.00 | 15.00 |
| delivered_minutes | 4.00 | 4.00 | 9.00 | 18.00 | 27.00 |

### 7.2 Sample Numeric Anomalies

- **Proposed fix:** Investigate extreme/negative non-refund values; cap or exclude corrupted rows after confirming with stakeholders.

| order_id | status | gmv | discount | delivery_fee | promised_minutes | delivered_minutes | is_test |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T0034652 | DELIVERED | 1.0 | 75.0 | 15.0 | 10 | 12.0 | True |
| T0089530 | DELIVERED | 1.0 | 75.0 | 15.0 | 10 | 7.0 | True |
| T0058747 | DELIVERED | 1.0 | 75.0 | 15.0 | 10 | 9.0 | True |
| T0033796 | DELIVERED | 1.0 | 73.41 | 15.0 | 10 | 12.0 | True |
| T0231066 | DELIVERED | 1.0 | 45.06 | 15.0 | 10 | 13.0 | True |

## 8. Issue Overlaps

- Clean rows (0 data-quality flags): **163,066** (47.93%)

- Rows with exactly 1 data-quality flag: **143,388** (42.14%)

- Rows with 2+ data-quality flags (overlapping issues): **33,795** (9.93%)


### 8.1 Top Flag Combinations (Including Single & Overlapping Issues)

| Issue Combination | Rows | % of Raw Orders |
| --- | --- | --- |
| CLEAN | 163,066 | 47.93% |
| utc_timestamp | 70,243 | 20.64% |
| bad_city | 70,134 | 20.61% |
| bad_city + utc_timestamp | 29,808 | 8.76% |
| conflicting_oid | 1,771 | 0.52% |
| conflicting_oid + bad_city | 1,444 | 0.42% |
| conflicting_oid + utc_timestamp | 1,118 | 0.33% |
| exact_dup_extra | 883 | 0.26% |
| conflicting_oid + bad_city + utc_timestamp | 621 | 0.18% |
| is_test | 357 | 0.10% |
| exact_dup_extra + utc_timestamp | 167 | 0.05% |
| bad_city + is_test | 154 | 0.05% |
| utc_timestamp + is_test | 148 | 0.04% |
| is_test + numeric_anom | 95 | 0.03% |
| bad_city + utc_timestamp + is_test | 65 | 0.02% |

## 9. Open Questions for Me

1. **Exact 04:00:00 IST boundary (Q3–Q9, Q12):** Is `04:00:00` IST inclusive (`00:00:00 <= t <= 04:00:00`) or exclusive (`00:00:00 <= t < 04:00:00`)?
2. **Duplicate counting in Q10:** Should Q10 count only extra duplicate rows removed (`duplicated(keep='first')`), or also include any non-exact repeated `order_id` rows? Should duplicates among `is_test == True` or `REFUNDED` rows be counted in Q10 or excluded first?
3. **UTC counting in Q11:** Does Q11 ("raw rows have timestamps stamped in UTC") count all rows in raw `orders.csv` with `Z` / `legacy_pos` before deduplication and test-order removal?
4. **Refunded orders in Q2, Q6, Q7, Q9:** If a `REFUNDED` row is linked to a `CANCELLED` or non-`DELIVERED` order (if any), or occurs in a different hour/day than the original order, should refunds be attributed to the original order's timestamp/city or the refund row's timestamp/city?
5. **Duration anomalies in Q5:** For `DELIVERED` orders with missing, negative, zero, or extreme `delivered_minutes`, should they be excluded from the Q5 on-time % denominator or treated as late?
6. **Store-night end date in Q6 & Q7:** Should the night-store cost window end at the max date observed in `orders.csv`, or a fixed 16-week end date?
