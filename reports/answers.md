# Zippto Night Owl — Business Answers (Q1–Q12)

## Notes & Data Integrity Checks

- **Refund-inheritance note:** `REFUNDED` rows inherit `city`, `created_at_ist`, `is_night`, and `since_launch` from their original `DELIVERED` base order via `base_order_id = order_id`.

- **Full-refund sensitivity note:** Primary Q6/Q7 use the literal `cost_sheet.json` formula `net_revenue = 0.22 * (gmv - discount) + delivery_fee`. Under full-refund sensitivity (`cm2_adj_refund = cm2 - 0.22 * refund_gmv`), Night CM2/order is `-24.36` INR and Day CM2/order is `94.88` INR.

- **Non-`night_enabled` night-order check:** `0` delivered night orders since launch came from stores with `night_enabled = FALSE`.

- **Store-nights spine:** `896` store-nights (`16` night-enabled stores × `56` nights `2026-09-28..2026-11-22`), with `0` zero-order store-nights.

- **Q5 `=` boundary count:** `delivered_minutes = promised_minutes` occurs on `2,539` Night orders and `15,823` Day orders since launch.


### Q12 Assignment-Table Check

| total_rows | unique_customers | duplicate_customer_rows | c_test_qa_rows |
| --- | --- | --- | --- |
| 42000 | 42000 | 0 | 0 |


### Delivered Order Counts for IST Hours 0–6

| ist_hour | delivered_orders |
| --- | --- |
| 0 | 12281 |
| 1 | 8796 |
| 2 | 5303 |
| 3 | 2963 |
| 6 | 2872 |


## Concise Answer Table (Q1–Q12)

| Question | Metric | Answer |
| --- | --- | --- |
| Q1 | Delivered orders (all 16 weeks) | 316,981 |
| Q2 | Net GMV by city since launch (INR, ranked) | Bengaluru (32,123,771.74), Mumbai (29,164,027.49), Gurugram (17,017,372.66), Hyderabad (16,815,852.52) |
| Q3 | Night share of delivered orders since launch (%) | 16.8904% |
| Q4 | AOV (gross GMV) since launch (Night / Day) | Night: 475.08 \| Day: 575.30 |
| Q5 | On-time % (<= promised) since launch (Night / Day) | Night: 80.3122% \| Day: 66.5840% |
| Q6 | CM2 per order since launch (Night / Day, INR) | Night: -21.52 (adj: -24.36) \| Day: 97.17 (adj: 94.88) |
| Q7 | City with most negative CM2 per night order | Hyderabad (-52.14 INR/order) |
| Q8 | Night repeat rate (>=2 night orders, %) | 85.7159% |
| Q9 | Refund rate (refunded GMV / GMV, Night / Day) | Night: 2.7188% \| Day: 1.8104% |
| Q10 | Duplicate order rows removed | 3,702 |
| Q11 | Raw rows stamped in UTC | 102,224 |
| Q12 | Night orders/assigned user (free_delivery vs control, % lift) | free_delivery: 0.746706 \| control: 0.650129 \| lift: +14.8550% |


## Detailed Queries & Results

### Q1

```sql
-- 1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM read_parquet('data/processed/orders_delivered.parquet');
```

| delivered_orders_all_16_weeks |
| --- |
| 316981 |


### Q2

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

| city_rank | city | delivered_orders | gross_gmv | refunded_gmv | net_gmv |
| --- | --- | --- | --- | --- | --- |
| 1 | Bengaluru | 58749 | 32768928.7 | 645156.96 | 32123771.74 |
| 2 | Mumbai | 53326 | 29750190.0 | 586162.51 | 29164027.49 |
| 3 | Gurugram | 31009 | 17351666.92 | 334294.26 | 17017372.66 |
| 4 | Hyderabad | 30642 | 17133019.82 | 317167.3 | 16815852.52 |


### Q3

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

| total_delivered_since_launch | night_orders | day_orders | night_share_pct |
| --- | --- | --- | --- |
| 173726.0 | 29343.0 | 144383.0 | 16.8904 |


### Q4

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

| hour_band | delivered_orders | aov_gross_gmv |
| --- | --- | --- |
| Night | 29343 | 475.08 |
| Day | 144383 | 575.3 |


### Q5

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

| hour_band | delivered_orders | on_time_orders | exact_boundary_orders | on_time_pct |
| --- | --- | --- | --- | --- |
| Night | 29343 | 23566 | 2539 | 80.3122 |
| Day | 144383 | 96136 | 15823 | 66.584 |


### Q6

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

| hour_band | delivered_orders | total_cm1 | total_night_store_cost | total_cm2 | cm2_per_order | cm2_adj_refund_per_order |
| --- | --- | --- | --- | --- | --- | --- |
| Night | 29343 | 1429286.57 | 2060800.0 | -631513.43 | -21.52 | -24.36 |
| Day | 144383 | 14030313.76 | 0.0 | 14030313.76 | 97.17 | 94.88 |


### Q7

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

| city | night_orders | total_cm1 | total_night_store_cost | total_cm2 | cm2_per_night_order | cm2_adj_refund_per_night_order |
| --- | --- | --- | --- | --- | --- | --- |
| Hyderabad | 5061 | 251303.83 | 515200.0 | -263896.17 | -52.14 | -54.67 |
| Gurugram | 5239 | 249820.05 | 515200.0 | -265379.95 | -50.65 | -53.49 |
| Mumbai | 8973 | 430778.42 | 515200.0 | -84421.58 | -9.41 | -12.34 |
| Bengaluru | 10070 | 497384.28 | 515200.0 | -17815.72 | -1.77 | -4.69 |


### Q8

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

| total_night_customers | repeat_night_customers | night_repeat_rate_pct |
| --- | --- | --- |
| 8968.0 | 7687.0 | 85.7159 |


### Q9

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

| hour_band | delivered_orders | refunded_orders | gross_gmv | refunded_gmv | refund_rate_pct |
| --- | --- | --- | --- | --- | --- |
| Night | 29343 | 1357 | 13940154.26 | 378998.28 | 2.7188 |
| Day | 144383 | 4320 | 83063651.18 | 1503782.75 | 1.8104 |


### Q10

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

| raw_rows | unique_order_ids | total_duplicate_rows_removed |
| --- | --- | --- |
| 340249 | 336547 | 3702 |


### Q10_BREAKDOWN

```sql
-- Q10 exact overlap breakdown of the removed duplicate rows (no hardcoded overlap assumptions)
WITH raw_orders AS (
    SELECT
        *,
        UPPER(TRIM(status)) = 'REFUNDED' AS is_refunded_row,
        CAST(is_test AS BOOLEAN) AS is_test_row,
        ROW_NUMBER() OVER (
            PARTITION BY
                order_id, customer_id, store_id, rider_id, city,
                created_at, source_system, status, gmv, discount,
                delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
            ORDER BY created_at
        ) AS exact_rn
    FROM read_csv(
        'data/raw/orders.csv',
        header = true,
        auto_detect = true,
        timestampformat = '%Y-%m-%d %H:%M:%S',
        types = {'created_at': 'VARCHAR', 'promo_code': 'VARCHAR'}
    )
),
after_exact AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END, source_system
        ) AS oid_rn
    FROM raw_orders
    WHERE exact_rn = 1
),
removed_rows AS (
    SELECT
        TRUE AS is_exact_copy,
        FALSE AS is_format_dupe,
        is_refunded_row,
        is_test_row
    FROM raw_orders
    WHERE exact_rn > 1
    UNION ALL
    SELECT
        FALSE AS is_exact_copy,
        TRUE AS is_format_dupe,
        is_refunded_row,
        is_test_row
    FROM after_exact
    WHERE oid_rn > 1
)
SELECT
    is_exact_copy,
    is_format_dupe,
    is_refunded_row,
    is_test_row,
    COUNT(*) AS removed_rows
FROM removed_rows
GROUP BY is_exact_copy, is_format_dupe, is_refunded_row, is_test_row
ORDER BY is_exact_copy DESC, is_format_dupe DESC, is_refunded_row, is_test_row;
```

| is_exact_copy | is_format_dupe | is_refunded_row | is_test_row | removed_rows |
| --- | --- | --- | --- | --- |
| True | False | False | False | 1085 |
| True | False | False | True | 6 |
| True | False | True | False | 42 |
| False | True | False | False | 2477 |
| False | True | False | True | 11 |
| False | True | True | False | 81 |


### Q11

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

| raw_rows_total | raw_utc_rows_z | raw_utc_rows_legacy_pos |
| --- | --- | --- |
| 340249 | 102224 | 102224 |


### Q12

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

| experiment_group | assigned_users | total_night_orders | night_orders_per_user | lift_pct |
| --- | --- | --- | --- | --- |
| free_delivery | 21098 | 15754.0 | 0.746706 | 14.855 |
| control | 20902 | 13589.0 | 0.650129 | 14.855 |

