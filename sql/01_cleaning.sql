-- Section 1: Data Cleaning & Standardization (Stage A)
-- Reads raw CSVs from data/raw/ and builds cleaned views/tables in DuckDB.
-- Note: Margin/cost columns (rider_cost, net_revenue, cm1, allocated_night_store_cost,
-- cm2, cm2_adj_refund) are intentionally omitted in Stage A and added in Stage B.

CREATE OR REPLACE TABLE orders_raw AS
SELECT *
FROM read_csv(
    'data/raw/orders.csv',
    header = true,
    auto_detect = true,
    timestampformat = '%Y-%m-%d %H:%M:%S',
    types = {'created_at': 'VARCHAR', 'promo_code': 'VARCHAR'}
);

-- 1. Standardize city names, parse IST timestamps, and flag UTC rows
CREATE OR REPLACE TABLE orders_standardized AS
WITH parsed AS (
    SELECT
        order_id,
        customer_id,
        store_id,
        rider_id,
        city AS raw_city,
        CASE LOWER(TRIM(city))
            WHEN 'bengaluru' THEN 'Bengaluru'
            WHEN 'bangalore' THEN 'Bengaluru'
            WHEN 'blr' THEN 'Bengaluru'
            WHEN 'mumbai' THEN 'Mumbai'
            WHEN 'bombay' THEN 'Mumbai'
            WHEN 'gurugram' THEN 'Gurugram'
            WHEN 'gurgaon' THEN 'Gurugram'
            WHEN 'hyderabad' THEN 'Hyderabad'
            WHEN 'hyd' THEN 'Hyderabad'
            ELSE NULL
        END AS city,
        created_at AS raw_created_at,
        source_system,
        RIGHT(TRIM(created_at), 1) = 'Z' AS is_utc_raw,
        CASE
            WHEN RIGHT(TRIM(created_at), 1) = 'Z'
                THEN (CAST(REPLACE(REPLACE(TRIM(created_at), 'T', ' '), 'Z', '') AS TIMESTAMP) + INTERVAL '5 hours 30 minutes')
            ELSE CAST(TRIM(created_at) AS TIMESTAMP)
        END AS created_at_ist,
        UPPER(TRIM(status)) AS status,
        CAST(gmv AS DOUBLE) AS gmv,
        CAST(discount AS DOUBLE) AS discount,
        CAST(delivery_fee AS DOUBLE) AS delivery_fee,
        promo_code,
        CAST(promised_minutes AS INTEGER) AS promised_minutes,
        CAST(delivered_minutes AS DOUBLE) AS delivered_minutes,
        CAST(is_test AS BOOLEAN) AS is_test
    FROM orders_raw
)
SELECT
    *,
    CASE
        WHEN status = 'REFUNDED' THEN REGEXP_REPLACE(order_id, '-R$', '')
        ELSE order_id
    END AS base_order_id,
    CAST(created_at_ist AS DATE) AS ist_date,
    EXTRACT(HOUR FROM created_at_ist)::INTEGER AS ist_hour,
    (EXTRACT(HOUR FROM created_at_ist) >= 0 AND EXTRACT(HOUR FROM created_at_ist) < 4) AS is_night,
    (created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS since_launch
FROM parsed;

-- 2. Stage 1 deduplication: remove exact duplicate raw rows
CREATE OR REPLACE TABLE orders_exact_dedup AS
SELECT *
FROM orders_standardized
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY
        order_id, customer_id, store_id, rider_id, raw_city,
        raw_created_at, source_system, status, gmv, discount,
        delivery_fee, promo_code, promised_minutes, delivered_minutes, is_test
    ORDER BY raw_created_at
) = 1;

-- 3. Stage 2 deduplication: deduplicate on order_id after standardizing city and IST timestamp.
-- All non-source_system columns match across duplicate order_id rows; tie-break prefers 'app' over 'legacy_pos'.
CREATE OR REPLACE TABLE orders_dedup AS
SELECT *
FROM orders_exact_dedup
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY order_id
    ORDER BY CASE WHEN source_system = 'app' THEN 0 ELSE 1 END, source_system
) = 1;

-- 4. Exclude test orders (is_test = TRUE)
CREATE OR REPLACE TABLE orders_clean AS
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
FROM orders_dedup
WHERE NOT is_test;

-- 5. Split by status
CREATE OR REPLACE TABLE orders_delivered AS
SELECT *
FROM orders_clean
WHERE status = 'DELIVERED';

CREATE OR REPLACE TABLE orders_refunded AS
SELECT *
FROM orders_clean
WHERE status = 'REFUNDED';

CREATE OR REPLACE TABLE orders_cancelled AS
SELECT *
FROM orders_clean
WHERE status = 'CANCELLED';
