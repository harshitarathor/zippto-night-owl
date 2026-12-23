-- Section 3: Business Questions Q1-Q12 (Stage B)
-- Each query is standalone and reads from data/processed/ (and data/raw/orders.csv for Q10-Q11).
-- Refund-inheritance note: REFUNDED rows inherit city, created_at_ist, is_night, and since_launch
-- from their original DELIVERED base order (via base_order_id = order_id).
-- Sensitivity note: Primary Q6/Q7 use literal cost_sheet.json net_revenue = 0.22*(gmv-discount)+delivery_fee;
-- Q6 also reports cm2_adj_refund = cm2 - 0.22 * refund_gmv separately.

-- === Q1 ===
-- 1. How many delivered orders are there after cleaning (all 16 weeks)?
SELECT
    COUNT(*) AS delivered_orders_all_16_weeks
FROM read_parquet('data/processed/orders_delivered.parquet');

-- === Q2 ===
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

-- === Q3 ===
-- 3. What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS total_delivered_since_launch,
    COUNT(*) FILTER (WHERE is_night) AS night_orders,
    COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
    ROUND(COUNT(*) FILTER (WHERE is_night) * 100.0 / COUNT(*), 4) AS night_share_pct
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch;

-- === Q4 ===
-- 4. What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS aov_gross_gmv
FROM read_parquet('data/processed/orders_delivered.parquet')
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;

-- === Q5 ===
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

-- === Q6 ===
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

-- === Q7 ===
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

-- === Q8 ===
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

-- === Q9 ===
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

-- === Q10 ===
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

-- === Q10_BREAKDOWN ===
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

-- === Q11 ===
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

-- === Q12 ===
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
