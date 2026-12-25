-- Bonus 1: Day Ordering Analysis (Zippto Night Owl)
-- Standalone, read-only DuckDB SQL script against data/processed/.
--
-- Analytical rules & interpretation notes:
--   1. Cohort and experiment arm are sourced exclusively from
--      data/processed/experiment_user_summary.parquet (42,000 assigned users:
--      21,098 free_delivery, 20,902 control).
--   2. Per-user metrics include all assigned users with zero orders via
--      LEFT JOIN onto the cohort (including the full assigned-user x week grid).
--   3. Day hours are 04:00-23:59 IST (NOT is_night; observed Day orders span 06-23h IST).
--      Day share of total orders is defined as ratio of sums: SUM(day_orders) / SUM(all_orders).
--   4. Causal interpretation:
--      (a) ONLY the randomized arm comparison (free_delivery vs. control, Query 2 & Query 4)
--          supports causal claims.
--      (b) Descriptive splits (pre vs. post overall/by-city in Query 1, and post-treatment
--          Night-activity stratification in Query 3) do NOT support causal claims.
--      (c) A statistically non-significant result means no detectable change under this
--          design/sample, NOT proof of no effect.

SET threads = 1;

-- === Q1_DAY_ORDERING_PRE_VS_POST_OVERALL_AND_BY_CITY ===
-- Note: experiment_user_summary.parquet includes each assigned user's city (`city`),
-- which matches orders_delivered.city for all 316,981 delivered orders.
-- Therefore, by-city `day_orders_per_user` uses assigned city users (including
-- zero-order users) as the denominator; order-level metrics (`day_orders`,
-- `total_orders`, `day_aov_inr`, `day_share_pct`) are grouped by order's city.
WITH cohort AS (
    SELECT customer_id, city
    FROM read_parquet('data/processed/experiment_user_summary.parquet')
),
periods AS (
    SELECT FALSE AS since_launch, 'Pre-launch (W1-8)' AS period
    UNION ALL
    SELECT TRUE AS since_launch, 'Post-launch (W9-16)' AS period
),
city_users AS (
    SELECT city, COUNT(*) AS assigned_users
    FROM cohort
    GROUP BY city
),
total_users AS (
    SELECT COUNT(*) AS assigned_users
    FROM cohort
),
orders_by_city_period AS (
    SELECT
        o.city,
        o.since_launch,
        COUNT(*) FILTER (WHERE NOT o.is_night) AS day_orders,
        COUNT(*) AS total_orders,
        SUM(o.gmv) FILTER (WHERE NOT o.is_night) AS day_gmv
    FROM read_parquet('data/processed/orders_delivered.parquet') o
    INNER JOIN cohort c
        ON o.customer_id = c.customer_id
    GROUP BY o.city, o.since_launch
),
overall_rows AS (
    SELECT
        'All' AS city,
        p.period,
        tu.assigned_users,
        COALESCE(SUM(ocp.day_orders), 0) AS day_orders,
        COALESCE(SUM(ocp.total_orders), 0) AS total_orders,
        ROUND(COALESCE(SUM(ocp.day_orders), 0) * 1.0 / tu.assigned_users, 4) AS day_orders_per_user,
        ROUND(SUM(ocp.day_gmv) / NULLIF(SUM(ocp.day_orders), 0), 2) AS day_aov_inr,
        ROUND(COALESCE(SUM(ocp.day_orders), 0) * 100.0 / NULLIF(SUM(ocp.total_orders), 0), 2) AS day_share_pct
    FROM periods p
    CROSS JOIN total_users tu
    LEFT JOIN orders_by_city_period ocp
        ON ocp.since_launch = p.since_launch
    GROUP BY p.period, p.since_launch, tu.assigned_users
),
city_rows AS (
    SELECT
        cu.city,
        p.period,
        cu.assigned_users,
        COALESCE(ocp.day_orders, 0) AS day_orders,
        COALESCE(ocp.total_orders, 0) AS total_orders,
        ROUND(COALESCE(ocp.day_orders, 0) * 1.0 / cu.assigned_users, 4) AS day_orders_per_user,
        ROUND(ocp.day_gmv / NULLIF(ocp.day_orders, 0), 2) AS day_aov_inr,
        ROUND(COALESCE(ocp.day_orders, 0) * 100.0 / NULLIF(ocp.total_orders, 0), 2) AS day_share_pct
    FROM city_users cu
    CROSS JOIN periods p
    LEFT JOIN orders_by_city_period ocp
        ON ocp.city = cu.city
        AND ocp.since_launch = p.since_launch
)
SELECT
    city,
    period,
    assigned_users,
    day_orders,
    total_orders,
    day_orders_per_user,
    day_aov_inr,
    day_share_pct
FROM (
    SELECT * FROM overall_rows
    UNION ALL
    SELECT * FROM city_rows
)
ORDER BY
    CASE WHEN city = 'All' THEN 0 ELSE 1 END,
    city,
    CASE WHEN period = 'Pre-launch (W1-8)' THEN 0 ELSE 1 END;

-- === Q2_DAY_ORDERING_EXPERIMENT_ARM_COMPARISON ===
-- Causal comparison (Weeks 9-16: free_delivery vs. control), including zero-order assigned users.
-- Saved inference from data/processed/experiment_metrics_summary.csv (not recomputed in SQL):
--   - Day orders / user: diff = +0.0326, 95% CI [-0.0247, +0.0920], lift = +0.95% [-0.72%, +2.71%], p = 0.2752
--   - Day CM1 / user (INR): diff = +5.0124, 95% CI [-0.9926, +11.1236], lift = +1.51% [-0.30%, +3.38%], p = 0.1062
-- Neither metric is statistically significant at alpha = 0.05; this indicates no detectable
-- change in Day ordering or Day CM1, not proof of no effect.
WITH cohort AS (
    SELECT customer_id, experiment_group
    FROM read_parquet('data/processed/experiment_user_summary.parquet')
),
user_post AS (
    SELECT
        c.customer_id,
        c.experiment_group,
        COALESCE(COUNT(*) FILTER (WHERE o.since_launch AND NOT o.is_night), 0) AS post_day_orders,
        COALESCE(COUNT(*) FILTER (WHERE o.since_launch), 0) AS post_total_orders,
        COALESCE(SUM(o.cm1) FILTER (WHERE o.since_launch AND NOT o.is_night), 0.0) AS post_day_cm1
    FROM cohort c
    LEFT JOIN read_parquet('data/processed/orders_delivered.parquet') o
        ON c.customer_id = o.customer_id
    GROUP BY c.customer_id, c.experiment_group
),
arm_stats AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(post_day_orders) AS day_orders,
        SUM(post_total_orders) AS total_orders,
        AVG(post_day_orders) AS day_orders_per_user,
        SUM(post_day_orders) * 100.0 / NULLIF(SUM(post_total_orders), 0) AS day_share_pct,
        AVG(post_day_cm1) AS day_cm1_per_user
    FROM user_post
    GROUP BY experiment_group
),
ctrl AS (
    SELECT *
    FROM arm_stats
    WHERE experiment_group = 'control'
)
SELECT
    a.experiment_group,
    a.assigned_users,
    a.day_orders,
    a.total_orders,
    ROUND(a.day_orders_per_user, 4) AS day_orders_per_user,
    ROUND(a.day_share_pct, 4) AS day_share_pct,
    ROUND(a.day_cm1_per_user, 4) AS day_cm1_per_user,
    ROUND(a.day_orders_per_user - c.day_orders_per_user, 4) AS diff_day_orders_per_user,
    ROUND((a.day_orders_per_user - c.day_orders_per_user) * 100.0 / NULLIF(c.day_orders_per_user, 0), 2) AS lift_day_orders_pct,
    ROUND(a.day_share_pct - c.day_share_pct, 4) AS diff_day_share_pp,
    ROUND(a.day_cm1_per_user - c.day_cm1_per_user, 4) AS diff_day_cm1_per_user,
    ROUND((a.day_cm1_per_user - c.day_cm1_per_user) * 100.0 / NULLIF(c.day_cm1_per_user, 0), 2) AS lift_day_cm1_pct
FROM arm_stats a
CROSS JOIN ctrl c
ORDER BY CASE WHEN a.experiment_group = 'free_delivery' THEN 0 ELSE 1 END;

-- === Q3_WITHIN_USER_DESCRIPTIVE_PRE_ACTIVE_BY_NIGHT_ACTIVITY ===
-- DESCRIPTIVE / NON-CAUSAL CHECK ONLY:
-- Splitting by post-launch Night activity (>= 1 Night order vs. 0 Night orders) conditions
-- on a post-treatment outcome (post-treatment selection bias) and cannot support causal claims.
-- In particular, the `0 post-launch Night orders` group includes users who stopped ordering
-- altogether post-launch (churned/inactive), which mechanically biases its Day order change downward.
WITH pre_active_cohort AS (
    SELECT customer_id, experiment_group
    FROM read_parquet('data/processed/experiment_user_summary.parquet')
    WHERE pre_orders >= 1
),
user_pre_post AS (
    SELECT
        c.customer_id,
        c.experiment_group,
        COALESCE(COUNT(*) FILTER (WHERE NOT o.since_launch AND NOT o.is_night), 0) AS pre_day_orders,
        COALESCE(COUNT(*) FILTER (WHERE o.since_launch AND NOT o.is_night), 0) AS post_day_orders,
        COALESCE(COUNT(*) FILTER (WHERE o.since_launch AND o.is_night), 0) AS post_night_orders
    FROM pre_active_cohort c
    LEFT JOIN read_parquet('data/processed/orders_delivered.parquet') o
        ON c.customer_id = o.customer_id
    GROUP BY c.customer_id, c.experiment_group
)
SELECT
    experiment_group,
    CASE
        WHEN post_night_orders >= 1 THEN '>= 1 post-launch Night order'
        ELSE '0 post-launch Night orders'
    END AS post_night_segment,
    COUNT(*) AS users,
    ROUND(AVG(pre_day_orders), 4) AS pre_day_orders_per_user,
    ROUND(AVG(post_day_orders), 4) AS post_day_orders_per_user,
    ROUND(AVG(post_day_orders) - AVG(pre_day_orders), 4) AS abs_change_day_orders_per_user,
    ROUND((AVG(post_day_orders) - AVG(pre_day_orders)) * 100.0 / NULLIF(AVG(pre_day_orders), 0), 2) AS pct_change_day_orders
FROM user_pre_post
GROUP BY experiment_group, post_night_segment
ORDER BY
    CASE WHEN experiment_group = 'free_delivery' THEN 0 ELSE 1 END,
    CASE WHEN post_night_segment = '>= 1 post-launch Night order' THEN 0 ELSE 1 END;

-- === Q4_POST_LAUNCH_WEEKLY_DAY_ORDERING_TREND ===
-- Full assigned-user x post-launch-week grid (42,000 users x 8 weeks = 336,000 user-weeks),
-- including zero-order user-weeks, to check whether any Day-ordering shift appeared early vs. late.
WITH cohort AS (
    SELECT customer_id, experiment_group
    FROM read_parquet('data/processed/experiment_user_summary.parquet')
),
weeks AS (
    SELECT
        w AS week_num,
        w + 8 AS overall_week,
        CAST(DATE '2026-09-28' + (w - 1) * INTERVAL '7 days' AS DATE) AS week_start,
        CAST(DATE '2026-09-28' + w * INTERVAL '7 days' - INTERVAL '1 day' AS DATE) AS week_end
    FROM generate_series(1, 8) AS t(w)
),
user_week_orders AS (
    SELECT
        customer_id,
        CAST(FLOOR(DATE_DIFF('day', DATE '2026-09-28', CAST(ist_date AS DATE)) / 7) AS INTEGER) + 1 AS week_num,
        COUNT(*) FILTER (WHERE NOT is_night) AS day_orders,
        COUNT(*) AS total_orders
    FROM read_parquet('data/processed/orders_delivered.parquet')
    WHERE since_launch
    GROUP BY customer_id, week_num
),
grid AS (
    SELECT
        c.customer_id,
        c.experiment_group,
        w.week_num,
        w.overall_week,
        w.week_start,
        w.week_end,
        COALESCE(uwo.day_orders, 0) AS day_orders,
        COALESCE(uwo.total_orders, 0) AS total_orders
    FROM cohort c
    CROSS JOIN weeks w
    LEFT JOIN user_week_orders uwo
        ON c.customer_id = uwo.customer_id
        AND w.week_num = uwo.week_num
),
weekly_arm AS (
    SELECT
        week_num,
        overall_week,
        week_start,
        week_end,
        experiment_group,
        AVG(day_orders) AS day_orders_per_user,
        SUM(day_orders) * 100.0 / NULLIF(SUM(total_orders), 0) AS day_share_pct
    FROM grid
    GROUP BY week_num, overall_week, week_start, week_end, experiment_group
)
SELECT
    t.overall_week,
    t.week_start,
    t.week_end,
    ROUND(t.day_orders_per_user, 4) AS trt_day_orders_per_user,
    ROUND(c.day_orders_per_user, 4) AS ctrl_day_orders_per_user,
    ROUND(t.day_orders_per_user - c.day_orders_per_user, 4) AS diff_day_orders_per_user,
    ROUND((t.day_orders_per_user - c.day_orders_per_user) * 100.0 / NULLIF(c.day_orders_per_user, 0), 2) AS lift_day_orders_pct,
    ROUND(t.day_share_pct, 4) AS trt_day_share_pct,
    ROUND(c.day_share_pct, 4) AS ctrl_day_share_pct,
    ROUND(t.day_share_pct - c.day_share_pct, 4) AS diff_day_share_pp
FROM weekly_arm t
INNER JOIN weekly_arm c
    ON t.overall_week = c.overall_week
WHERE t.experiment_group = 'free_delivery'
  AND c.experiment_group = 'control'
ORDER BY t.overall_week;
