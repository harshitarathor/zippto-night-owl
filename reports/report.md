# 1. CFO memo: night delivery

**To:** CFO, Zippto  
**From:** Harshita  
**Date:** 25 December 2026

## Decision
Do not roll out free night delivery. Keep night delivery in Bengaluru and Mumbai and monitor it, as both still lose a little per order. Trial fewer night stores in Gurugram and Hyderabad before deciding on them.

## Evidence (28 September to 22 November 2026)
1. **Nights lose money after store cost.** Each night order earns ₹48.71 before store cost and loses ₹21.52 after it, about ₹6.3 lakh in total.
2. **The loss is concentrated.** Gurugram (−₹50.65 per order) and Hyderabad (−₹52.14) account for about 84% of it, against <span style="white-space: nowrap;">−₹1.77</span> in Bengaluru and −₹9.41 in Mumbai. Hyderabad earns the most per order before store cost (₹49.65) but has too few night orders to cover its stores.
3. **Free delivery did not pay back.** Night orders per user rose 14.85%, but the lift had disappeared by week 8 of the test. Total margin per user before store cost fell ₹7.47 (p = 0.020; 0.061 after correcting for multiple tests).

Day orders per user showed no clear increase (+0.95%, p = 0.28), so the test does not show a wider habit effect.

## Risks
- Fewer night stores could lose orders or slow deliveries. This is untested.
- The margin fall from free delivery is borderline after correction.
- Eight weeks cannot show long-term habits.
- The main margin figure does not deduct refunds. Deducting them gives −₹24.36 per night order.

## Next step
Run a four-week store consolidation trial, tracking orders, on-time rate and margin.

<div style="page-break-after: always;"></div>

# Zippto Night Owl Economics — Full Technical Report

## 2. Data Quality

### 2.1 Raw Data Inventory
The raw dataset in `data/raw/` comprises six tabular CSV files and reference documentation covering 16 weeks (`2026-08-03` to `2026-11-22` IST; post-launch window `2026-09-28` to `2026-11-22`):

| File | Rows | Columns | Primary Key / Grain |
| --- | ---: | ---: | --- |
| `orders.csv` | 340,249 | 15 | `order_id` (raw; 336,547 unique) |
| `customers.csv` | 42,000 | 3 | `customer_id` |
| `stores.csv` | 28 | 3 | `store_id` (16 `night_enabled`) |
| `riders.csv` | 240 | 2 | `rider_id` |
| `experiment_assignment.csv` | 42,000 | 3 | `customer_id` |
| `cost_rider_by_hour.csv` | 24 | 2 | `hour` (0–23) |

### 2.2 Issues Identified, Rows Affected, and Cleaning Fixes (`sql/01_cleaning.sql`)
1. **Mixed UTC and IST timestamps:** `102,224` raw rows (`30.04%`) from `legacy_pos` carried ISO-8601 UTC `Z`-suffixed strings, while `238,025` rows (`69.96%`) from `app` were naive IST strings (`0` mismatches between `Z` suffix and `legacy_pos`).
   - *Fix:* Parsed `Z`-suffixed timestamps as UTC and shifted `+5 hours 30 minutes` to IST (`Asia/Kolkata`); parsed naive `app` timestamps directly as IST.
2. **Non-standard city spellings and casing:** `102,359` raw rows (`30.08%`) used variants (`Bombay`, `mumbai`, `bengaluru `, `Bangalore`, `BLR`, `Gurgaon`, `gurugram`, `hyderabad `, `Hyd`).
   - *Fix:* Standardized via `LOWER(TRIM(city))` mapping to the 4 canonical cities (`Bengaluru`, `Mumbai`, `Gurugram`, `Hyderabad`); `0` rows unmapped.
3. **Exact duplicate rows (Stage 1):** `1,133` extra exact duplicate rows (`0.33%`; `2,266` total rows involved).
   - *Fix:* Deduplicated using `ROW_NUMBER()` partitioned by all 15 raw columns (`340,249` → `339,116`).
4. **Conflicting-format duplicate `order_id` rows (Stage 2):** `2,569` extra rows remaining after Stage 1 (`2,488` non-refunded + `81` refunded) shared an `order_id` across `app` (IST) and `legacy_pos` (UTC) representations, differing only in raw `city`, `created_at`, and `source_system`. Total duplicates removed across Stage 1 + Stage 2: `3,702`.
   - *Fix:* After standardizing city and IST timestamps, deduplicated on `order_id` preferring `source_system = 'app'` over `'legacy_pos'` (`339,116` → `336,547` unique `order_id`s).
5. **Test / QA orders and unmatched customer keys:** `917` raw rows (`0.27%`, `900` post-dedup) had `is_test = TRUE` and `customer_id = 'C_TEST_QA'`. These accounted for all `917` unmatched `orders.customer_id` foreign keys and all `171` `discount > gmv` anomalies (`0` non-test `discount > gmv` rows).
   - *Fix:* Excluded `is_test = TRUE` (`336,547` → `335,647` clean rows).
6. **Refund row linkage (`-R` suffix):** `10,128` raw `REFUNDED` rows (`10,086` after Stage 1 dedup; `10,005` clean unique rows) had `-R`-suffixed `order_id`s and negative `gmv`, sharing `0` direct `order_id` matches with non-refunded rows.
   - *Fix:* Stripped `-R` suffix (`REGEXP_REPLACE(order_id, '-R$', '')`) to form `base_order_id`, separated into `orders_refunded.parquet`, and joined to `orders_delivered.parquet` (`0` orphan refunds).
7. **Overlapping flags & SLA boundary check:** In raw `orders.csv`, `163,066` rows (`47.93%`) had 0 flags, `143,388` (`42.14%`) had 1 flag, and `33,795` (`9.93%`) had 2+ overlapping flags. Duration checks found `0` negative, zero, missing, or `>120`-minute `delivered_minutes` on delivered orders, and `0` delivered or cancelled orders in IST hours `4–5` (`04:00–05:59`), confirming the Night (`00:00–03:59`) vs. Day (`04:00–23:59`) split.

### 2.3 Row Counts Before and After Cleaning (`reports/data_quality_report.csv`)

| Stage / Metric | Row Count | Notes |
| --- | ---: | --- |
| Raw `orders.csv` total | 340,249 | `102,224` UTC (`Z` / `legacy_pos`), `102,359` non-standard city |
| After Stage 1 (exact dedup) | 339,116 | `1,133` exact duplicate rows removed |
| After Stage 2 (`order_id` dedup) | 336,547 | `2,569` conflicting-format duplicate rows removed (`3,702` total) |
| After test-order exclusion | 335,647 | `900` post-dedup `is_test = TRUE` rows removed |
| Clean `DELIVERED` (all 16 weeks) | 316,981 | Primary order table (`orders_delivered.parquet`) |
| Clean `REFUNDED` (all 16 weeks) | 10,005 | `0` orphan refunds (`orders_refunded.parquet`) |
| Clean `CANCELLED` (all 16 weeks) | 8,661 | `0` cancelled orders in IST hours 4–5 |
| Clean `DELIVERED` since launch (`>= 2026-09-28`) | 173,726 | `29,343` Night (`16.8904%`) + `144,383` Day (`83.1096%`) |

---

## 3. Unit Economics (Since Launch: `2026-09-28` to `2026-11-22` IST)

### 3.1 Margin per Order by Hour Band
Per `cost_sheet.json` and `sql/02_unit_economics.sql`, `net_revenue = 0.22 * (gmv - discount) + delivery_fee`, `cm1 = net_revenue - rider_cost - 7.0`, and `cm2 = cm1 - allocated_night_store_cost`.

| Hour Band | Delivered Orders | Total CM1 (₹) | CM1 / Order (₹) | Night Store Cost (₹) | Total CM2 (₹) | CM2 / Order (₹) | Refund-Adj CM2 / Order (₹) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Night (`00:00–03:59`) | 29,343 | 1,429,286.57 | 48.71 | 2,060,800.00 | −631,513.43 | −21.52 | −24.36 |
| Day (`04:00–23:59`) | 144,383 | 14,030,313.76 | 97.17 | 0.00 | 14,030,313.76 | 97.17 | 94.88 |

### 3.2 Night Store-Night Cost Spine (`store_nights.parquet`)
- **Spine construction:** Cross-join of all `16` `night_enabled` stores (4 per city) × `56` post-launch nights (`2026-09-28` to `2026-11-22`) = **`896` store-nights** (`224` per city).
- **Fixed cost:** `896 × ₹2,300 = ₹2,060,800.00` total (`₹515,200.00` per city, or `₹70.23` per night order).
- **Integrity checks:** `0` zero-order store-nights among the `896` store-nights; `0` delivered night orders came from non-`night_enabled` stores; `₹0.00` store-night cost is allocated to Day orders or pre-launch Weeks 1–8.

### 3.3 Margin per Order by City (Night vs. Day)

**Night (`00:00–03:59` IST):**

| City | Night Orders | AOV (₹) | CM1 / Order (₹) | Store Cost (₹) | Total CM2 (₹) | CM2 / Order (₹) | Refund-Adj CM2 / Order (₹) | Share of Night Loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Hyderabad | 5,061 | 478.21 | 49.65 | 515,200.00 | −263,896.17 | −52.14 | −54.67 | 41.79% |
| Gurugram | 5,239 | 471.39 | 47.68 | 515,200.00 | −265,379.95 | −50.65 | −53.49 | 42.02% |
| Mumbai | 8,973 | 472.94 | 48.01 | 515,200.00 | −84,421.58 | −9.41 | −12.34 | 13.37% |
| Bengaluru | 10,070 | 477.32 | 49.39 | 515,200.00 | −17,815.72 | −1.77 | −4.69 | 2.82% |

**Day (`04:00–23:59` IST):**

| City | Day Orders | AOV (₹) | CM1 / Order (₹) | CM2 / Order (₹) | Refund-Adj CM2 / Order (₹) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bengaluru | 48,679 | 574.42 | 96.98 | 96.98 | 94.67 |
| Hyderabad | 25,581 | 575.15 | 97.14 | 97.14 | 94.91 |
| Mumbai | 44,353 | 575.08 | 97.14 | 97.14 | 94.83 |
| Gurugram | 25,770 | 577.50 | 97.63 | 97.63 | 95.35 |

### 3.4 Are Night Orders Margin-Positive? (And the Hyderabad Nuance)
- **Before store cost (CM1):** Yes. Night orders earn **+₹48.71/order** overall and are CM1-positive in every city (`₹47.68` to `₹49.65`).
- **After store cost (CM2):** No. Night orders lose **−₹21.52/order** (`−₹631,513.43` total) and are CM2-negative in all four cities. Gurugram (`42.02%`) and Hyderabad (`41.79%`) together account for **83.81%** (~84%) of the total Night CM2 loss.
- **Hyderabad volume vs. CM1 nuance:** Hyderabad actually achieves the **highest** Night AOV (`₹478.21`) and **highest** Night CM1/order (`₹49.65`) of all four cities, yet posts the **worst** Night CM2/order (`−₹52.14`). Because each city incurs an identical `₹515,200.00` fixed store-night cost (`4 stores × 56 nights × ₹2,300`), Hyderabad's lower Night order volume (`5,061` orders vs. `5,239` in Gurugram, `8,973` in Mumbai, `10,070` in Bengaluru) yields the highest fixed-cost burden per order (`₹101.80/order`).
- **Refund-adjusted CM2 sensitivity (`cm2_adj_refund = cm2 - 0.22 * refund_gmv`):** Deducting lost gross margin on refunded GMV (`₹378,998.28` at Night, `₹1,503,782.75` at Day) reduces Night CM2/order from **−₹21.52** to **−₹24.36** (a `₹2.84/order` deeper loss) and Day CM2/order from **₹97.17** to **₹94.88**.

---

## 4. All 12 Business Questions (`reports/answers.md` & `sql/03_q01_to_q12.sql`)

### Q1. How many delivered orders are there after cleaning (all 16 weeks)?
- **Answer:** **316,981** delivered orders.

```sql
-- 1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM read_parquet('data/processed/orders_delivered.parquet');
```

### Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
- **Answer:** 1. **Bengaluru:** ₹32,123,771.74 (`58,749` orders) · 2. **Mumbai:** ₹29,164,027.49 (`53,326` orders) · 3. **Gurugram:** ₹17,017,372.66 (`31,009` orders) · 4. **Hyderabad:** ₹16,815,852.52 (`30,642` orders).

```sql
-- 2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    RANK() OVER (ORDER BY SUM(gmv - refund_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch
GROUP BY city
ORDER BY city_rank;
```

### Q3. What share of orders since launch are night orders (%)?
- **Answer:** **16.8904%** (`29,343` Night orders out of `173,726` total delivered orders since launch; `144,383` Day orders).

```sql
-- 3. What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS total_delivered_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
    ROUND(COUNT(*) FILTER (WHERE is_night) * 100.0 / COUNT(*), 4) AS night_share_pct
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch;
```

### Q4. What is the average order value (GMV) of night orders and of day orders since launch?
- **Answer:** Night AOV: **₹475.08** · Day AOV: **₹575.30**.

```sql
-- 4. What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS aov_gross_gmv
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

### Q5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
- **Answer:** Night: **80.3122%** (`23,566 / 29,343`, including `2,539` exact-boundary `delivered_minutes = promised_minutes` orders) · Day: **66.5840%** (`96,136 / 144,383`, including `15,823` exact-boundary orders).

```sql
-- 5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE delivered_minutes <= promised_minutes) AS on_time_orders,
    COUNT(*) FILTER (WHERE delivered_minutes = promised_minutes) AS exact_boundary_orders,
    ROUND(COUNT(*) FILTER (WHERE delivered_minutes <= promised_minutes) * 100.0 / COUNT(*), 4) AS on_time_pct
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

### Q6. What is the contribution margin per order for night and for day orders since launch?
- **Answer:** Night CM2/order: **−₹21.52** (refund-adjusted: **−₹24.36**) · Day CM2/order: **₹97.17** (refund-adjusted: **₹94.88**).

```sql
-- 6. What is the contribution margin per order for night and for day orders since launch?
-- Total night store cost is pulled directly from store_nights.parquet (not summed from order rows).
WITH store_cost AS (
    SELECT SUM(night_store_cost) AS total_night_store_cost
    FROM read_parquet('data/processed/store_nights.parquet')
),
agg AS (
    SELECT
        is_night,
        COUNT(*) AS delivered_orders,
        SUM(cm1) AS total_cm1,
        SUM(refund_gmv) AS total_refund_gmv
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch
    GROUP BY is_night
)
SELECT
    CASE WHEN a.is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    a.delivered_orders,
    ROUND(a.total_cm1, 2) AS total_cm1,
    ROUND(CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0.0 END, 2) AS total_night_store_cost,
    ROUND(a.total_cm1 - CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0.0 END, 2) AS total_cm2,
    ROUND((a.total_cm1 - CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0.0 END) / a.delivered_orders, 2) AS cm2_per_order,
    ROUND((a.total_cm1 - CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0.0 END - 0.22 * a.total_refund_gmv) / a.delivered_orders, 2) AS cm2_adj_refund_per_order
FROM agg a
CROSS JOIN store_cost sc
ORDER BY a.is_night DESC;
```

### Q7. Which city has the most negative contribution margin per night order?
- **Answer:** **Hyderabad** (**−₹52.14** per night order; refund-adjusted: **−₹54.67**), followed by Gurugram (**−₹50.65**), Mumbai (**−₹9.41**), and Bengaluru (**−₹1.77**).

```sql
-- 7. Which city has the most negative contribution margin per night order?
WITH city_store_cost AS (
    SELECT city, SUM(night_store_cost) AS total_night_store_cost
    FROM read_parquet('data/processed/store_nights.parquet')
    GROUP BY city
),
city_night_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(cm1) AS total_cm1,
        SUM(refund_gmv) AS total_refund_gmv
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch AND is_night
    GROUP BY city
)
SELECT
    cno.city,
    cno.night_orders,
    ROUND(cno.total_cm1, 2) AS total_cm1,
    ROUND(csc.total_night_store_cost, 2) AS total_night_store_cost,
    ROUND(cno.total_cm1 - csc.total_night_store_cost, 2) AS total_cm2,
    ROUND((cno.total_cm1 - csc.total_night_store_cost) / cno.night_orders, 2) AS cm2_per_night_order,
    ROUND((cno.total_cm1 - csc.total_night_store_cost - 0.22 * cno.total_refund_gmv) / cno.night_orders, 2) AS cm2_adj_refund_per_night_order
FROM city_night_orders cno
JOIN city_store_cost csc ON cno.city = csc.city
ORDER BY cm2_per_night_order ASC;
```

### Q8. What is the night repeat rate: of customers with ≥ 1 night order since launch, what % placed ≥ 2?
- **Answer:** **85.7159%** (`7,687` repeat customers out of `8,968` total night customers).

```sql
-- 8. What is the night repeat rate: of customers with >= 1 night order since launch, what % placed >= 2?
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS total_night_customers,
    COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,
    ROUND(COUNT(*) FILTER (WHERE night_orders >= 2) * 100.0 / COUNT(*), 4) AS night_repeat_rate_pct
FROM cust_night;
```

### Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
- **Answer:** Night: **2.7188%** (`₹378,998.28 / ₹13,940,154.26`, `1,357` refunded orders) · Day: **1.8104%** (`₹1,503,782.75 / ₹83,063,651.18`, `4,320` refunded orders).

```sql
-- 9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS delivered_orders,
    COUNT(*) FILTER (WHERE is_refunded) AS refunded_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(refund_gmv) * 100.0 / SUM(gmv), 4) AS refund_rate_pct
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

### Q10. How many duplicate order rows did you remove?
- **Answer:** **3,702** duplicate rows removed (`340,249` raw rows − `336,547` unique `order_id`s), consisting of `1,133` exact duplicates (`1,085` non-refund/non-test, `6` test, `42` refunded) and `2,569` conflicting-format `order_id` duplicates (`2,477` non-refund/non-test, `11` test, `81` refunded).

```sql
-- 10. How many duplicate order rows did you remove? (Primary total + dynamic overlap breakdown)
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS total_duplicate_rows_removed
FROM read_csv(
    'data/raw/orders.csv',
    header = true,
    auto_detect = true,
    timestampformat = '%Y-%m-%d %H:%M:%S',
    types = {'created_at': 'VARCHAR', 'promo_code': 'VARCHAR'}
);
```

### Q11. How many raw rows have timestamps stamped in UTC?
- **Answer:** **102,224** raw rows (matching both `Z`-suffix count and `source_system = 'legacy_pos'` count).

```sql
-- 11. How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS raw_rows_total,
    COUNT(*) FILTER (WHERE RIGHT(TRIM(created_at), 1) = 'Z') AS raw_utc_rows_z,
    COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS raw_utc_rows_legacy_pos
FROM read_csv(
    'data/raw/orders.csv',
    header = true,
    auto_detect = true,
    timestampformat = '%Y-%m-%d %H:%M:%S',
    types = {'created_at': 'VARCHAR', 'promo_code': 'VARCHAR'}
);
```

### Q12. Experiment: night orders per assigned user (`free_delivery` vs. `control`) since launch & % lift
- **Answer:** `free_delivery`: **0.746706** (`15,754 / 21,098` users) · `control`: **0.650129** (`13,589 / 20,902` users) · Lift: **+14.8550%**.

```sql
-- 12. Experiment: night orders per assigned user (free_delivery vs control) since launch & % lift
WITH assigned_users AS (
    SELECT
        customer_id,
        experiment_group
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
),
user_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch AND is_night
    GROUP BY customer_id
),
group_stats AS (
    SELECT
        au.experiment_group,
        COUNT(*) AS assigned_users,
        COALESCE(SUM(uno.night_orders), 0) AS total_night_orders,
        COALESCE(SUM(uno.night_orders), 0) * 1.0 / COUNT(*) AS night_orders_per_user
    FROM assigned_users au
    LEFT JOIN user_night_orders uno
        ON au.customer_id = uno.customer_id
    GROUP BY au.experiment_group
)
SELECT
    gs.experiment_group,
    gs.assigned_users,
    gs.total_night_orders,
    ROUND(gs.night_orders_per_user, 6) AS night_orders_per_user,
    ROUND(
        (MAX(CASE WHEN gs.experiment_group = 'free_delivery' THEN gs.night_orders_per_user END) OVER ()
         - MAX(CASE WHEN gs.experiment_group = 'control' THEN gs.night_orders_per_user END) OVER ())
        * 100.0
        / MAX(CASE WHEN gs.experiment_group = 'control' THEN gs.night_orders_per_user END) OVER (),
        4
    ) AS lift_pct
FROM group_stats gs
ORDER BY gs.experiment_group DESC;
```

---

## 5. Experiment Analysis (`reports/experiment.md` & `data/processed/experiment_*.csv`)

- **Design:** `42,000` assigned users (`21,098` `free_delivery` [50.2333%], `20,902` `control` [49.7667%]), pre-launch Weeks 1–8 (`2026-08-03..2026-09-27`), post-launch Weeks 9–16 (`2026-09-28..2026-11-22`). Inference uses `SEED = 42` and `5,000` user-level cluster bootstrap iterations.

### 5.1 Randomisation & Pre-Launch Balance
- **SRM check:** χ² = 0.9147, p = 0.3389 (no Sample Ratio Mismatch).
- **City balance:** χ² = 2.4062, p = 0.4925 (`control`: Bengaluru `7,119`, Gurugram `3,798`, Hyderabad `3,731`, Mumbai `6,254`; `free_delivery`: `7,255`, `3,729`, `3,727`, `6,387`).
- **Pre-launch covariates & two baseline imbalances:**

| Covariate | `free_delivery` | `control` | Diff (T − C) | Test | p-value |
| --- | --- | --- | --- | --- | --- |
| **Signup date (mean; days since 2025-06-30)** | 2026-01-17 (201.38d) | 2026-01-14 (198.43d) | +2.95d | Welch t / MWU | **0.0088** (MWU: **0.0089**) |
| **Pre-launch active share (≥1 order)** | 86.82% | 85.77% | +1.05 pp | Two-proportion z | **0.0017** |
| Pre-launch orders / user | 3.4076 | 3.4141 | −0.0065 | Welch t-test | 0.8257 |
| Pre-launch CM1 / user (₹) | 331.3982 | 333.5692 | −2.1710 | Welch t-test | 0.4845 |
| Pre-launch AOV (gross GMV, active) | 575.71 | 577.87 | −2.16 | Cluster-robust ratio z | 0.1379 |

Signup date (`p = 0.0088`) and pre-launch active share (`p = 0.0017`) show statistically significant baseline imbalance (p < 0.05) and are explicitly controlled for in the covariate-adjusted OLS models below.

### 5.2 Treatment Compliance Check
`100.00%` of post-launch night orders in `free_delivery` (`15,754` orders) had `delivery_fee = ₹0.00`, whereas `0.00%` of `control` night orders (`13,589` orders, avg `₹25.00`) or any Day/pre-launch orders (`₹15.00` avg) had zero delivery fee. No leakage or non-compliance occurred.

### 5.3 Conversion, Frequency, AOV, and Margin Outcomes

**Primary Outcomes (Unadjusted):**

| Metric | `free_delivery` | `control` | Abs Diff | 95% CI (Diff) | Lift (%) | Raw p-value |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Night conversion (%) | 21.5281 | 21.1750 | +0.3531 | [−0.4156, +1.1352] | +1.67% | 0.3773 |
| Night orders / user | 0.7467 | 0.6501 | +0.0966 | [+0.0686, +0.1256] | +14.85% | < 0.0001 |
| Night AOV (gross GMV, ₹) | 475.5359 | 474.5427 | +0.9932 | [−4.1268, +6.2565] | +0.21% | 0.7081 |
| Total CM1 / user (Night + Day, ₹) | 364.3706 | 371.8357 | −7.4650 | [−13.6072, −1.1711] | −2.01% | 0.0204 |

**Key Secondary Outcomes (Unadjusted):**

| Metric | `free_delivery` | `control` | Abs Diff | 95% CI (Diff) | Lift (%) | p-value |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Total orders / user (Night + Day) | 4.2006 | 4.0714 | +0.1292 | [+0.0637, +0.1956] | +3.17% | 0.0001 |
| All-order AOV (gross GMV, ₹) | 558.5882 | 558.1477 | +0.4405 | [−2.1768, +3.0135] | +0.08% | 0.7372 |
| Night CM1 / user (₹) | 27.8211 | 40.2984 | −12.4774 | [−14.1473, −10.7543] | −30.96% | < 0.0001 |
| Day CM1 / user (₹) | 336.5496 | 331.5372 | +5.0124 | [−0.9926, +11.1236] | +1.51% | 0.1062 |
| Night CM1 / order (₹) | 37.2584 | 61.9853 | −24.7269 | [−25.8318, −23.5580] | −39.89% | < 0.0001 |
| Refund-adj Total CM1 / user (₹) | 354.3653 | 362.1180 | −7.7527 | [−13.8062, −1.4899] | −2.14% | 0.0140 |
| Night refund rate (%) | 2.7048 | 2.7349 | −0.0301 | [−0.3968, +0.3159] | −1.10% | 0.8678 |

**Covariate-Adjusted OLS & Multiple-Testing Adjustment (`m = 4` Primary Outcomes):**

Covariate adjustment was added after seeing the unadjusted results (post hoc).

| Primary Metric | Unadj Diff | Covariate-Adj Diff (95% CI) | Adj p-value | Raw p-value | Holm p-value | Bonferroni p-value |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| Night conversion (%) | +0.3531 | +0.3541 [−0.4302, +1.1384] | 0.3762 | 0.3773 | 0.7546 | 1.0000 |
| Night orders / user | +0.0966 | +0.0970 [+0.0673, +0.1266] | < 0.0001 | < 0.0001 | < 0.0001 | < 0.0001 |
| Night AOV (gross GMV, ₹) | +0.9932 | +1.0595 [−4.1423, +6.2613] | 0.6898 | 0.7081 | 0.7546 | 1.0000 |
| Total CM1 / user (₹) | −7.4650 | −7.1129 [−12.2881, −1.9378] | 0.0071 | 0.0204 | 0.0611 | 0.0814 |

### 5.4 Novelty Effect (Post-Launch Weeks 1–8 / Overall Weeks 9–16)
The order-frequency lift decayed steadily over the 8-week test, dropping from **+36.57%** in Week 1 to **−0.03%** in Week 8:

| Post-Launch Week | Dates | Orders/User (Trt) | Orders/User (Ctrl) | Orders Lift (%) | Orders p-value | Conv Lift (%) | Conv p-value |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Week 1 (W9) | <span style="white-space: nowrap;">2026-09-28..10-04</span> | 0.1084 | 0.0794 | +36.57% | < 0.0001 | +29.68% | < 0.0001 |
| Week 2 (W10) | <span style="white-space: nowrap;">2026-10-05..10-11</span> | 0.1003 | 0.0789 | +27.19% | < 0.0001 | +20.71% | < 0.0001 |
| Week 3 (W11) | <span style="white-space: nowrap;">2026-10-12..10-18</span> | 0.0954 | 0.0851 | +12.05% | 0.0023 | +8.24% | 0.0222 |
| Week 4 (W12) | <span style="white-space: nowrap;">2026-10-19..10-25</span> | 0.0904 | 0.0790 | +14.42% | 0.0004 | +10.95% | 0.0033 |
| Week 5 (W13) | <span style="white-space: nowrap;">2026-10-26..11-01</span> | 0.0883 | 0.0801 | +10.19% | 0.0112 | +7.80% | 0.0341 |
| Week 6 (W14) | <span style="white-space: nowrap;">2026-11-02..11-08</span> | 0.0917 | 0.0815 | +12.51% | 0.0017 | +9.46% | 0.0099 |
| Week 7 (W15) | <span style="white-space: nowrap;">2026-11-09..11-15</span> | 0.0880 | 0.0819 | +7.47% | 0.0620 | +6.21% | 0.0908 |
| Week 8 (W16) | <span style="white-space: nowrap;">2026-11-16..11-22</span> | 0.0842 | 0.0843 | −0.03% | 0.9940 | −3.38% | 0.3326 |

- **Formal trend test (user-clustered OLS):** `is_treatment × week_num` slope is **−0.00337 orders/user/week** (t = -7.523, p < 0.0001) and **−0.2419 pp/week** in conversion (t = -7.265, p < 0.0001).
- **Weekly Total CM1/user:** Weeks 1–4 diff = `−₹2.98` (p = 0.1228); Weeks 5–8 diff = `−₹4.48` (p = 0.0200); Week 8 diff = `−₹2.27` (p = 0.0054); the change from weeks 1–4 to weeks 5–8 is not significant (p = 0.4832).

### 5.5 Limitations
1. **Pooled CM2 SUTVA violation:** Fixed `₹2,300/store/night` costs are allocated across pooled treatment + control night orders, coupling CM2 across arms; causal margin inference relies on CM1/user.
2. **Potential cannibalization:** Free night delivery could shift daytime orders to night; Day orders/user and Total CM1/user are tested explicitly.
3. **Multiple comparisons:** `m = 4` primary outcomes plus 8 weekly checks increase family-wise error risk.
4. **Short 8-week horizon:** Post-launch observation ends at `2026-11-22`; longer-term habits or competitive responses are unobserved.
5. **External validity:** Results reflect existing Zippto users in 4 metro cities during launch promotions.
6. **Baseline imbalances:** Signup date (`p = 0.0088`) and pre-launch active share (`p = 0.0017`) differed at baseline, though covariate-adjusted OLS gives similar estimates.

---

## 6. Day Ordering (`reports/experiment.md`, `sql/05_day_ordering.sql` & `data/processed/experiment_metrics_summary.csv`)

From `data/processed/experiment_metrics_summary.csv` and `reports/experiment.md`:

| Metric | `free_delivery` | `control` | Abs Diff | 95% CI (Diff) | Lift (%) | 95% CI (Lift) | p-value |
| --- | ---: | ---: | ---: | --- | ---: | --- | ---: |
| Day orders / user | 3.4539 | 3.4213 | +0.0326 | [−0.0247, +0.0920] | +0.95% | [−0.72%, +2.71%] | 0.2752 |

**Do night users also order more in the day?** Executed `sql/05_day_ordering.sql` against `data/processed/` shows:
- **Pre- vs. post-launch Day ordering (Q1, all 42,000 assigned users):** Day orders per user edged up from **3.4108** (`143,255` Day orders; `100.00%` Day share) in Pre-launch (W1–8) to **3.4377** (`144,383` Day orders; `83.11%` Day share) in Post-launch (W9–16), with small increases in all four cities (Bengaluru `3.3662 → 3.3866`, Gurugram `3.4227 → 3.4237`, Hyderabad `3.4060 → 3.4300`, Mumbai `3.4573 → 3.5087`).
- **Causal arm comparison (Q2, W9–16):** Day orders/user was **3.4539** (`free_delivery`, `72,871` orders) vs. **3.4213** (`control`, `71,512` orders; `+0.0326`, `+0.95%`, `p = 0.2752`), and Day CM1/user was **₹336.55** vs. **₹331.54** (`+₹5.0124`, `+1.51%`, `p = 0.1062`). Neither difference is statistically significant; a non-significant result means no detectable difference under this design and sample, rather than proof of no effect.
- **Descriptive split by post-launch Night activity (Q3, active users):**

| Arm | Post-Launch Night Activity | Users | Pre Day Orders/User | Post Day Orders/User | Abs Change | % Change |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `free_delivery` | `>= 1` Night order | 3,928 | 3.9926 | 3.8162 | −0.1764 | −4.42% |
| `free_delivery` | `0` Night orders | 14,389 | 3.9065 | 3.7780 | −0.1284 | −3.29% |
| `control` | `>= 1` Night order | 3,847 | 3.9750 | 3.7447 | −0.2303 | −5.79% |
| `control` | `0` Night orders | 14,080 | 3.9822 | 3.7885 | −0.1938 | −4.87% |

  Q3 is **descriptive, not causal**, because users chose whether to order at night after assignment and users who stopped ordering altogether fall into the `0` Night orders group. Across Weeks 9–16 (Q4), Day share in `free_delivery` converged toward `control` (`−4.49 pp` in W9 to `−0.07 pp` in W16) as the Night promo novelty faded.

---

## 7. Night Demand Forecast (next 28 days)

- **Method & selection rule (`src/forecast.py`, `data/processed/forecast_backtest.csv`):** Selected `dow_mean_last_28d` (trailing 28-day day-of-week mean summed bottom-up across the 4 cities) by lowest mean `Total_BottomUp` WAPE across the 4 non-overlapping 7-day folds: **`5.3028%`** (vs. `5.3532%` for `level_x_dow_ewma`, `5.4387%` for `dow_mean_all`, and `6.5256%` for `seasonal_naive_7d`). It did not beat every benchmark on every individual weekly fold: `level_x_dow_ewma` won Folds 1 (`4.5825%`), 2 (`4.9417%`), and 4 (`4.9859%`), and `seasonal_naive_7d` won Fold 3 (`4.0810%`). On the overlapping `n = 1` holdout checks (`Total_BottomUp`), `dow_mean_last_28d` recorded `5.1231%` WAPE (`−136.82` orders / `−1.96%` period error) on `holdout_14d` and `5.6151%` WAPE (`−223.67` orders / `−1.62%` period error) on `holdout_28d`.
- **28-day forecast & implied economics (`data/processed/forecast_summary.csv`; error sign = `forecast − actual`):**

| Series / City | Forecast Orders (28d) | CM1 / Order (INR) | Fixed Store Cost (INR) | Implied CM1 (INR) | Implied CM2 (INR) | `err_7d` Min..Max (Orders) | `err_7d` Min..Max (%) | `holdout_28d` Error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Bengaluru (control-scaled) | 4,793.36 | ₹61.83 | ₹257,600.00 | ₹296,376.73 | ₹38,776.73 | −122.66..+35.33 | −9.58%..+3.08% | −34.32 (−0.72%) |
| Gurugram (control-scaled) | 2,366.32 | ₹61.08 | ₹257,600.00 | ₹144,531.16 | −₹113,068.84 | −21.30..+49.05 | −3.42%..+9.07% | −5.95 (−0.25%) |
| Hyderabad (control-scaled) | 2,428.68 | ₹63.28 | ₹257,600.00 | ₹153,681.20 | −₹103,918.80 | −24.49..+32.48 | −3.95%..+5.66% | −47.97 (−1.98%) |
| Mumbai (control-scaled) | 4,177.92 | ₹61.93 | ₹257,600.00 | ₹258,748.39 | ₹1,148.39 | −60.13..+18.19 | −5.54%..+1.83% | −135.42 (−3.24%) |
| **Total_BottomUp (control-scaled)** | **13,766.28** | **₹61.99** | **₹1,030,400.00** | **₹853,337.48** | **−₹177,062.52** | **−153.28..+19.03** | **−4.33%..+0.57%** | **−223.67 (−1.62%)** |
| Total_BottomUp (`mixed_arm_sensitivity`) | 14,280.00 | ₹48.70 | ₹1,030,400.00 | ₹695,469.70 | −₹334,930.30 | +26.75..+227.75 | +0.74%..+6.44% | +783.00 (+5.48%) |

  Fixed store cost reflects `16 stores × 28 nights × ₹2,300 = ₹1,030,400.00`. Comparing `primary_control_scaled` (`−₹177,062.52` CM2) against `mixed_arm_sensitivity` (`−₹334,930.30` CM2) shows the promo-vs-no-promo margin gap.
- **Scope & limitations:** This is a status-quo, no-free-delivery capacity baseline (`16` open stores; untested consolidation loss is not modeled) scaled from the `control` group. It has no explicit trend or holiday component, uses only 8 post-launch weeks (`2026-09-28` to `2026-11-22`), and has no 80% prediction interval because `n = 1` (`28d` holdout) and `n = 4` (`7d` folds) are too small.

---

## 8. Ask the Data

The **Ask the Data** tab in `app.py` is a deterministic Q&A interface that matches question keywords and city aliases to saved `data/processed/` outputs (and `reports/data_quality_report.csv` for duplicate/UTC counts) using `pandas` and `pyarrow` only (with no `duckdb` runtime import). Each response displays an equivalent read-only DuckDB SQL expander and an explicit sidebar-filter scope line indicating whether sidebar filters apply or whether full-experiment/saved summaries are shown. **No AI model, LLM, or external API key generates the answers.**

---

## 9. AI-Assisted Workflow and Validation

**How AI helped:** I used AI tools (Claude and Gemini), along with the Antigravity CLI (Gemini models), to assist with planning, code generation, and debugging. I broke the analysis into stages, identified the checks required at each stage based on the challenge requirements, executed and reviewed the generated code, validated the results, and used the findings to develop the final business recommendations.

**Key analytical decisions:**
- UTC timestamps are converted to IST and timestamps without a timezone are read as IST, so night orders are classified correctly.
- Exact duplicate rows are removed first, then duplicate `order_id` rows (keeping `app` over `legacy_pos`), to prevent double-counting.
- Store cost is charged for all 896 night-enabled store-nights, so the full fixed cost is counted.
- The experiment is judged on margin per user before store cost (CM1/user), because store cost is shared across both groups.

**Validation approach:** I ran a separate plain-Python recount of the raw file, which matched the row, UTC, test-order, and city-spelling counts. I also checked delivered and night-order totals and refund integrity, and ran the validation script and dashboard tests.

**Where AI-generated work was wrong** (found during review):
- The audit code read naive IST timestamps as UTC, which shifted the date range (fixed in `5aaa5e7`).
- The dashboard's hardcoded Weekly Trends headline said night margin after store cost was negative every week, which was false when filtered to Bengaluru in overall Weeks 9–11 (fixed in `369b983`).
- Section 5 (Limitations) of the experiment report left out two significant baseline imbalances (`signup date`, `p = 0.0088`; `pre-launch active share`, `p = 0.0017`), added in `cb6a787`.
- The initial Bonus 2 forecast used mixed-arm totals without isolating the control-scaled no-promo baseline or reporting period-level errors (revised to `primary_control_scaled` with `mixed_arm_sensitivity` and explicit `err_7d` / `holdout_28d` period errors).
- In `app.py`, the Ask the Data experiment verdict and `format_exp_metrics_table` originally rounded `-7.465` via binary float formatting to `−₹7.46` instead of `−₹7.47`; fixed using `decimal.Decimal(str(value))` with `ROUND_HALF_UP`.
