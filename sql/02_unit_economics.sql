-- Section 2: Unit Economics & Store-Night Spine (Stage B)
-- Enriches data/processed/orders_delivered.parquet with margin/cost columns
-- and builds data/processed/store_nights.parquet (16 night_enabled stores x 56 nights).

CREATE OR REPLACE TABLE orders_delivered_base AS
SELECT
    order_id,
    base_order_id,
    customer_id,
    store_id,
    rider_id,
    city,
    created_at_ist,
    ist_date,
    ist_hour,
    is_night,
    since_launch,
    source_system,
    is_utc_raw,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes,
    is_test
FROM read_parquet('data/processed/orders_delivered.parquet');

CREATE OR REPLACE TABLE orders_refunded_base AS
SELECT
    order_id AS refund_order_id,
    base_order_id,
    ABS(gmv) AS refund_gmv
FROM read_parquet('data/processed/orders_refunded.parquet');

CREATE OR REPLACE TABLE stores_dim AS
SELECT
    store_id,
    city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv('data/raw/stores.csv', header = true, auto_detect = true);

CREATE OR REPLACE TABLE cost_rider_by_hour AS
SELECT
    CAST(hour AS INTEGER) AS hour,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv('data/raw/cost_rider_by_hour.csv', header = true, auto_detect = true);

-- Check whether any delivered night orders since launch came from stores where night_enabled is FALSE
CREATE OR REPLACE TABLE check_non_night_enabled_orders AS
SELECT
    d.order_id,
    d.store_id,
    s.city,
    s.night_enabled,
    d.created_at_ist
FROM orders_delivered_base d
LEFT JOIN stores_dim s ON d.store_id = s.store_id
WHERE d.since_launch
  AND d.is_night
  AND (s.night_enabled IS NULL OR NOT s.night_enabled);

-- Build full store_nights spine: ALL night_enabled stores x 56 nights (2026-09-28..2026-11-22)
CREATE OR REPLACE TABLE store_nights AS
WITH night_stores AS (
    SELECT store_id, city
    FROM stores_dim
    WHERE night_enabled
),
night_dates AS (
    SELECT CAST(d AS DATE) AS ist_date
    FROM GENERATE_SERIES(DATE '2026-09-28', DATE '2026-11-22', INTERVAL '1 day') AS t(d)
),
spine AS (
    SELECT
        ns.store_id,
        ns.city,
        nd.ist_date
    FROM night_stores ns
    CROSS JOIN night_dates nd
),
night_orders_agg AS (
    SELECT
        d.store_id,
        d.ist_date,
        COUNT(*) AS night_orders_count,
        SUM(d.gmv) AS night_gmv,
        SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee - cr.rider_cost_per_order - 7.0) AS night_cm1
    FROM orders_delivered_base d
    LEFT JOIN cost_rider_by_hour cr ON d.ist_hour = cr.hour
    WHERE d.since_launch
      AND d.is_night
    GROUP BY d.store_id, d.ist_date
)
SELECT
    sp.store_id,
    sp.city,
    sp.ist_date,
    COALESCE(noa.night_orders_count, 0)::BIGINT AS night_orders_count,
    COALESCE(noa.night_gmv, 0.0) AS night_gmv,
    COALESCE(noa.night_cm1, 0.0) AS night_cm1,
    2300.0 AS night_store_cost,
    CASE
        WHEN COALESCE(noa.night_orders_count, 0) > 0
            THEN 2300.0 / noa.night_orders_count
        ELSE NULL
    END AS allocated_cost_per_night_order
FROM spine sp
LEFT JOIN night_orders_agg noa
    ON sp.store_id = noa.store_id
   AND sp.ist_date = noa.ist_date
ORDER BY sp.ist_date, sp.store_id;

-- Enrich delivered orders with Stage B margin/cost columns
CREATE OR REPLACE TABLE orders_delivered AS
WITH base_calc AS (
    SELECT
        d.*,
        COALESCE(r.refund_gmv, 0.0) AS refund_gmv,
        (r.base_order_id IS NOT NULL) AS is_refunded,
        cr.rider_cost_per_order AS rider_cost,
        7.0 AS packaging_cost,
        (0.22 * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
        CASE
            WHEN d.since_launch AND d.is_night AND COALESCE(sn.night_orders_count, 0) > 0
                THEN 2300.0 / sn.night_orders_count
            ELSE 0.0
        END AS allocated_night_store_cost
    FROM orders_delivered_base d
    LEFT JOIN orders_refunded_base r
        ON d.order_id = r.base_order_id
    LEFT JOIN cost_rider_by_hour cr
        ON d.ist_hour = cr.hour
    LEFT JOIN store_nights sn
        ON d.store_id = sn.store_id
       AND d.ist_date = sn.ist_date
       AND d.since_launch
       AND d.is_night
)
SELECT
    *,
    (net_revenue - rider_cost - packaging_cost) AS cm1,
    (net_revenue - rider_cost - packaging_cost - allocated_night_store_cost) AS cm2,
    (net_revenue - rider_cost - packaging_cost - allocated_night_store_cost - 0.22 * refund_gmv) AS cm2_adj_refund
FROM base_calc;

-- Export enriched orders_delivered.parquet and store_nights.parquet
COPY orders_delivered TO 'data/processed/orders_delivered.parquet' (FORMAT PARQUET);
COPY store_nights TO 'data/processed/store_nights.parquet' (FORMAT PARQUET);

-- Summary table 1: city x hour_band since launch
CREATE OR REPLACE TABLE summary_city_hour_band AS
WITH order_agg AS (
    SELECT
        city,
        CASE WHEN is_night THEN 'Night (00:00-03:59)' ELSE 'Day (04:00-23:59)' END AS hour_band,
        is_night,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(refund_gmv) AS refund_gmv,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(cm1) AS cm1
    FROM orders_delivered
    WHERE since_launch
    GROUP BY city, is_night
),
store_cost_by_city AS (
    SELECT city, SUM(night_store_cost) AS total_night_store_cost
    FROM store_nights
    GROUP BY city
)
SELECT
    oa.city,
    oa.hour_band,
    oa.orders,
    ROUND(oa.gmv, 2) AS gmv,
    ROUND(oa.refund_gmv, 2) AS refund_gmv,
    ROUND(oa.net_revenue, 2) AS net_revenue,
    ROUND(oa.cm1, 2) AS cm1,
    ROUND(CASE WHEN oa.is_night THEN sc.total_night_store_cost ELSE 0.0 END, 2) AS night_store_cost,
    ROUND(oa.cm1 - CASE WHEN oa.is_night THEN sc.total_night_store_cost ELSE 0.0 END, 2) AS cm2,
    ROUND((oa.cm1 - CASE WHEN oa.is_night THEN sc.total_night_store_cost ELSE 0.0 END) / oa.orders, 2) AS cm2_per_order
FROM order_agg oa
LEFT JOIN store_cost_by_city sc ON oa.city = sc.city
ORDER BY oa.city, oa.is_night DESC;

-- Summary table 2: city x night hour (0-3) since launch
CREATE OR REPLACE TABLE summary_city_night_hour AS
SELECT
    city,
    ist_hour,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(net_revenue), 2) AS net_revenue,
    ROUND(SUM(cm1), 2) AS cm1,
    ROUND(SUM(allocated_night_store_cost), 2) AS allocated_night_store_cost,
    ROUND(SUM(cm2), 2) AS cm2,
    ROUND(AVG(cm2), 2) AS cm2_per_order
FROM orders_delivered
WHERE since_launch AND is_night
GROUP BY city, ist_hour
ORDER BY city, ist_hour;

-- Summary table 3: store-night summary by city
CREATE OR REPLACE TABLE summary_store_nights AS
SELECT
    city,
    COUNT(DISTINCT store_id) AS night_enabled_stores,
    COUNT(*) AS store_nights,
    COUNT(*) FILTER (WHERE night_orders_count = 0) AS zero_order_store_nights,
    SUM(night_orders_count) AS total_night_orders,
    ROUND(AVG(night_orders_count), 2) AS avg_orders_per_store_night,
    ROUND(SUM(night_store_cost), 2) AS total_night_store_cost
FROM store_nights
GROUP BY city
ORDER BY city;
