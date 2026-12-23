-- Stage C: Experiment Analysis Queries (Zippto Night Owl)
-- Reads delivered orders from data/processed/orders_delivered.parquet and
-- read-only dimension/assignment tables from data/raw/.

-- === ASSIGNED_VS_UNASSIGNED ===
WITH exp AS (
    SELECT customer_id, experiment_group
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
)
SELECT
    CASE WHEN e.customer_id IS NOT NULL THEN 'assigned' ELSE 'unassigned' END AS user_status,
    COUNT(*) AS delivered_night_orders_since_launch,
    COUNT(DISTINCT o.customer_id) AS distinct_customers
FROM read_parquet('data/processed/orders_delivered.parquet') o
LEFT JOIN exp e
    ON o.customer_id = e.customer_id
WHERE o.since_launch AND o.is_night
GROUP BY 1
ORDER BY 1;

-- === SRM_AND_GROUP_COUNTS ===
SELECT
    experiment_group,
    COUNT(*) AS assigned_users,
    ROUND(COUNT(*) * 100.0 / SUM(COUNT(*)) OVER (), 4) AS share_pct
FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
WHERE customer_id != 'C_TEST_QA'
GROUP BY experiment_group
ORDER BY experiment_group DESC;

-- === BALANCE_CITY ===
WITH exp AS (
    SELECT customer_id, experiment_group
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
),
cust AS (
    SELECT customer_id, city
    FROM read_csv('data/raw/customers.csv', header = true, auto_detect = true)
)
SELECT
    e.experiment_group,
    c.city,
    COUNT(*) AS users
FROM exp e
INNER JOIN cust c
    ON e.customer_id = c.customer_id
GROUP BY e.experiment_group, c.city
ORDER BY e.experiment_group DESC, c.city;

-- === COMPLIANCE_CHECK ===
WITH exp AS (
    SELECT customer_id, experiment_group
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
)
SELECT
    e.experiment_group,
    CASE WHEN o.since_launch THEN 'Post-launch (W9-16)' ELSE 'Pre-launch (W1-8)' END AS period,
    CASE WHEN o.is_night THEN 'Night (00-03h)' ELSE 'Day (06-23h)' END AS hour_band,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(o.delivery_fee), 4) AS avg_delivery_fee,
    COUNT(*) FILTER (WHERE o.delivery_fee = 0) AS zero_fee_orders,
    ROUND(AVG(CASE WHEN o.delivery_fee = 0 THEN 1.0 ELSE 0.0 END) * 100.0, 4) AS pct_zero_fee
FROM read_parquet('data/processed/orders_delivered.parquet') o
INNER JOIN exp e
    ON o.customer_id = e.customer_id
GROUP BY e.experiment_group, o.since_launch, o.is_night
ORDER BY e.experiment_group DESC, o.since_launch, o.is_night;

-- === USER_LEVEL_DATASET ===
WITH exp AS (
    SELECT
        customer_id,
        experiment_group,
        CASE WHEN experiment_group = 'free_delivery' THEN 1 ELSE 0 END AS is_treatment
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
),
cust AS (
    SELECT
        customer_id,
        city,
        CAST(signup_date AS DATE) AS signup_date
    FROM read_csv('data/raw/customers.csv', header = true, auto_detect = true)
),
user_orders AS (
    SELECT
        customer_id,
        -- Pre-launch (Weeks 1-8: 2026-08-03..2026-09-27)
        COUNT(*) FILTER (WHERE NOT since_launch) AS pre_orders,
        COALESCE(SUM(gmv) FILTER (WHERE NOT since_launch), 0.0) AS pre_gmv,
        COALESCE(SUM(cm1) FILTER (WHERE NOT since_launch), 0.0) AS pre_cm1,
        -- Post-launch (Weeks 9-16: 2026-09-28..2026-11-22)
        COUNT(*) FILTER (WHERE since_launch AND is_night) AS post_night_orders,
        COUNT(*) FILTER (WHERE since_launch AND NOT is_night) AS post_day_orders,
        COUNT(*) FILTER (WHERE since_launch) AS post_total_orders,
        COALESCE(SUM(gmv) FILTER (WHERE since_launch AND is_night), 0.0) AS post_night_gmv,
        COALESCE(SUM(gmv) FILTER (WHERE since_launch AND NOT is_night), 0.0) AS post_day_gmv,
        COALESCE(SUM(gmv) FILTER (WHERE since_launch), 0.0) AS post_total_gmv,
        COALESCE(SUM(refund_gmv) FILTER (WHERE since_launch AND is_night), 0.0) AS post_night_refund_gmv,
        COALESCE(SUM(refund_gmv) FILTER (WHERE since_launch), 0.0) AS post_total_refund_gmv,
        COALESCE(SUM(cm1) FILTER (WHERE since_launch AND is_night), 0.0) AS post_night_cm1,
        COALESCE(SUM(cm1) FILTER (WHERE since_launch AND NOT is_night), 0.0) AS post_day_cm1,
        COALESCE(SUM(cm1) FILTER (WHERE since_launch), 0.0) AS post_total_cm1,
        COALESCE(SUM(cm1 - 0.22 * refund_gmv) FILTER (WHERE since_launch AND is_night), 0.0) AS post_night_cm1_adj,
        COALESCE(SUM(cm1 - 0.22 * refund_gmv) FILTER (WHERE since_launch), 0.0) AS post_total_cm1_adj,
        COALESCE(SUM(cm2) FILTER (WHERE since_launch AND is_night), 0.0) AS post_night_cm2,
        COALESCE(SUM(cm2) FILTER (WHERE since_launch), 0.0) AS post_total_cm2
    FROM read_parquet('data/processed/orders_delivered.parquet')
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    e.is_treatment,
    c.city,
    c.signup_date,
    DATE_DIFF('day', DATE '2025-06-30', c.signup_date) AS signup_days,
    COALESCE(uo.pre_orders, 0) AS pre_orders,
    CASE WHEN COALESCE(uo.pre_orders, 0) >= 1 THEN 1 ELSE 0 END AS pre_active,
    COALESCE(uo.pre_gmv, 0.0) AS pre_gmv,
    COALESCE(uo.pre_cm1, 0.0) AS pre_cm1,
    COALESCE(uo.post_night_orders, 0) AS post_night_orders,
    COALESCE(uo.post_day_orders, 0) AS post_day_orders,
    COALESCE(uo.post_total_orders, 0) AS post_total_orders,
    CASE WHEN COALESCE(uo.post_night_orders, 0) >= 1 THEN 1 ELSE 0 END AS post_night_converted,
    COALESCE(uo.post_night_gmv, 0.0) AS post_night_gmv,
    COALESCE(uo.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(uo.post_total_gmv, 0.0) AS post_total_gmv,
    COALESCE(uo.post_night_refund_gmv, 0.0) AS post_night_refund_gmv,
    COALESCE(uo.post_total_refund_gmv, 0.0) AS post_total_refund_gmv,
    COALESCE(uo.post_night_cm1, 0.0) AS post_night_cm1,
    COALESCE(uo.post_day_cm1, 0.0) AS post_day_cm1,
    COALESCE(uo.post_total_cm1, 0.0) AS post_total_cm1,
    COALESCE(uo.post_night_cm1_adj, 0.0) AS post_night_cm1_adj,
    COALESCE(uo.post_total_cm1_adj, 0.0) AS post_total_cm1_adj,
    COALESCE(uo.post_night_cm2, 0.0) AS post_night_cm2,
    COALESCE(uo.post_total_cm2, 0.0) AS post_total_cm2
FROM exp e
INNER JOIN cust c
    ON e.customer_id = c.customer_id
LEFT JOIN user_orders uo
    ON e.customer_id = uo.customer_id
ORDER BY e.customer_id;

-- === USER_WEEK_NOVELTY ===
WITH exp AS (
    SELECT
        customer_id,
        experiment_group,
        CASE WHEN experiment_group = 'free_delivery' THEN 1 ELSE 0 END AS is_treatment
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
),
weeks AS (
    SELECT
        w AS week_num,
        w + 8 AS overall_week,
        DATE '2026-09-28' + (w - 1) * INTERVAL '7 days' AS week_start,
        DATE '2026-09-28' + w * INTERVAL '7 days' - INTERVAL '1 day' AS week_end
    FROM generate_series(1, 8) AS t(w)
),
user_week_orders AS (
    SELECT
        customer_id,
        CAST(FLOOR(DATE_DIFF('day', DATE '2026-09-28', CAST(ist_date AS DATE)) / 7) AS INTEGER) + 1 AS week_num,
        COUNT(*) AS night_orders
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch AND is_night
    GROUP BY customer_id, week_num
)
SELECT
    e.customer_id,
    e.experiment_group,
    e.is_treatment,
    w.week_num,
    w.overall_week,
    CAST(w.week_start AS DATE) AS week_start,
    CAST(w.week_end AS DATE) AS week_end,
    COALESCE(uwo.night_orders, 0) AS night_orders,
    CASE WHEN COALESCE(uwo.night_orders, 0) >= 1 THEN 1 ELSE 0 END AS night_converted
FROM exp e
CROSS JOIN weeks w
LEFT JOIN user_week_orders uwo
    ON e.customer_id = uwo.customer_id
    AND w.week_num = uwo.week_num
ORDER BY e.customer_id, w.week_num;

-- === Q12_RECONCILIATION ===
WITH exp AS (
    SELECT customer_id, experiment_group
    FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    WHERE customer_id != 'C_TEST_QA'
),
user_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    e.experiment_group,
    COUNT(*) AS assigned_users,
    COALESCE(SUM(un.night_orders), 0) AS total_night_orders,
    COALESCE(SUM(un.night_orders), 0) * 1.0 / COUNT(*) AS night_orders_per_user
FROM exp e
LEFT JOIN user_night un
    ON e.customer_id = un.customer_id
GROUP BY e.experiment_group
ORDER BY e.experiment_group DESC;
