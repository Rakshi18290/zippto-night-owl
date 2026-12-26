-- =============================================================================
-- Zippto Night Owl Case Study — Reproducible Analysis Pipeline (DuckDB SQL)
-- =============================================================================
-- Inputs (expected in current directory):
--   orders.csv, stores.csv, customers.csv, riders.csv,
--   experiment_assignment.csv, cost_rider_by_hour.csv
-- Cost sheet constants (from cost_sheet.json):
--   gross_margin_on_goods                    = 0.22
--   packaging_cost_per_order                 = 7.00 INR
--   night_store_cost_per_store_per_night_inr = 2300.00 INR
-- Definitions:
--   Night        = orders placed 00:00 <= hour_ist < 04:00 IST
--   Since launch = created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' IST
--   Refunds      = separate negative rows (status='REFUNDED', order_id='<id>-R')
--                  joined to base delivered orders so night/day & launch flags
--                  reflect the original order timestamp (not the +6h refund lag).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Load Raw Tables
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv_auto('orders.csv', sample_size=-1);

CREATE OR REPLACE TABLE dim_stores AS
SELECT * FROM read_csv_auto('stores.csv');

CREATE OR REPLACE TABLE dim_customers AS
SELECT * FROM read_csv_auto('customers.csv');

CREATE OR REPLACE TABLE dim_experiment AS
SELECT * FROM read_csv_auto('experiment_assignment.csv');

CREATE OR REPLACE TABLE dim_rider_cost AS
SELECT * FROM read_csv_auto('cost_rider_by_hour.csv');

-- -----------------------------------------------------------------------------
-- 2. Standardize Timestamps (UTC -> IST) & City Spellings
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TABLE staged_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city AS city_raw,
    CASE LOWER(TRIM(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE NULL
    END AS city_clean,
    created_at AS created_at_raw,
    (RIGHT(CAST(created_at AS VARCHAR), 1) = 'Z') AS is_utc_raw,
    CASE
        WHEN RIGHT(CAST(created_at AS VARCHAR), 1) = 'Z'
            THEN (CAST(created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata')::TIMESTAMP
        ELSE CAST(created_at AS TIMESTAMP)
    END AS created_at_ist,
    source_system,
    status,
    CAST(gmv AS DOUBLE)               AS gmv,
    CAST(discount AS DOUBLE)          AS discount,
    CAST(delivery_fee AS DOUBLE)      AS delivery_fee,
    promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    CAST(delivered_minutes AS DOUBLE) AS delivered_minutes,
    CAST(is_test AS BOOLEAN)          AS is_test
FROM raw_orders;

-- -----------------------------------------------------------------------------
-- 3. Deterministic Deduplication on order_id
--    Prefer app (IST) and canonical city spelling when a pair differs only on
--    source_system / UTC-vs-IST representation / city spelling.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TABLE deduped_orders AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                CASE WHEN city_raw = city_clean THEN 0 ELSE 1 END
        ) AS rn
    FROM staged_orders
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;

-- -----------------------------------------------------------------------------
-- 4. Clean Non-Test Orders, Linked Refunds & Enriched Delivered Fact Table
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TABLE clean_refunds AS
SELECT
    REGEXP_REPLACE(order_id, '-R$', '') AS base_order_id,
    SUM(-gmv)                           AS refund_gmv
FROM deduped_orders
WHERE status = 'REFUNDED'
  AND NOT is_test
GROUP BY 1;

CREATE OR REPLACE TABLE clean_delivered_orders AS
SELECT
    o.order_id,
    o.customer_id,
    o.store_id,
    o.rider_id,
    o.city_clean,
    o.created_at_ist,
    CAST(o.created_at_ist AS DATE)                                  AS order_date_ist,
    EXTRACT(HOUR FROM o.created_at_ist)::INTEGER                    AS hour_ist,
    (EXTRACT(HOUR FROM o.created_at_ist) < 4)                       AS is_night,
    (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00')           AS since_launch,
    o.gmv,
    o.discount,
    o.delivery_fee,
    o.promo_code,
    o.promised_minutes,
    o.delivered_minutes,
    (o.delivered_minutes <= o.promised_minutes)                     AS is_on_time,
    COALESCE(r.refund_gmv, 0.0)                                     AS refund_gmv,
    o.gmv - COALESCE(r.refund_gmv, 0.0)                             AS net_gmv,
    rc.rider_cost_per_order,
    7.0                                                             AS packaging_cost,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee)                  AS net_revenue,
    (0.22 * (o.gmv - o.discount) + o.delivery_fee)
        - rc.rider_cost_per_order - 7.0                             AS cm_before_fixed,
    s.night_enabled,
    e.experiment_group
FROM deduped_orders o
LEFT JOIN clean_refunds r
       ON o.order_id = r.base_order_id
LEFT JOIN dim_rider_cost rc
       ON EXTRACT(HOUR FROM o.created_at_ist)::INTEGER = rc.hour
LEFT JOIN dim_stores s
       ON o.store_id = s.store_id
LEFT JOIN dim_experiment e
       ON o.customer_id = e.customer_id
WHERE o.status = 'DELIVERED'
  AND NOT o.is_test;

-- -----------------------------------------------------------------------------
-- 5. Active Store-Nights Spine (includes zero-order store-nights explicitly)
--    16 night-enabled stores x 56 nights (2026-09-28 to 2026-11-22) = 896
-- -----------------------------------------------------------------------------
CREATE OR REPLACE TABLE active_store_nights AS
SELECT
    s.store_id,
    s.city,
    d.night_date::DATE AS night_date,
    2300.0             AS fixed_night_cost
FROM dim_stores s
CROSS JOIN (
    SELECT generate_series::DATE AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY)
) d
WHERE s.night_enabled = TRUE;

-- =============================================================================
-- THE 12 BUSINESS QUESTIONS
-- =============================================================================

-- Q1: Delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS delivered_orders
FROM clean_delivered_orders;

-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked
SELECT
    city_clean,
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    COUNT(*)                                 AS delivered_orders,
    ROUND(SUM(gmv), 2)                       AS gross_gmv,
    ROUND(SUM(refund_gmv), 2)                AS refunded_gmv,
    ROUND(SUM(net_gmv), 2)                   AS net_gmv
FROM clean_delivered_orders
WHERE since_launch
GROUP BY city_clean
ORDER BY net_gmv DESC;

-- Q3: Share of orders since launch that are night orders (%)
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END)                    AS night_orders,
    COUNT(*)                                                     AS total_orders_since_launch,
    ROUND(100.0 * AVG(CASE WHEN is_night THEN 1.0 ELSE 0.0 END), 2) AS night_share_pct
FROM clean_delivered_orders
WHERE since_launch;

-- Q4: Average order value (GMV) of night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS daypart,
    COUNT(*)                                       AS orders,
    ROUND(AVG(gmv), 2)                             AS aov_gmv
FROM clean_delivered_orders
WHERE since_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q5: On-time % (delivered <= promised minutes) for night and day since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END                 AS daypart,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END)                    AS on_time_orders,
    COUNT(*)                                                       AS total_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2)                               AS avg_delivered_min
FROM clean_delivered_orders
WHERE since_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q6: Contribution margin per order for night and day since launch
--     Includes ALL active store-nights (zero-order store-nights included via spine)
WITH fixed_night AS (
    SELECT SUM(fixed_night_cost) AS total_fixed_night_cost
    FROM active_store_nights
),
by_daypart AS (
    SELECT
        is_night,
        COUNT(*)               AS orders,
        SUM(net_revenue)       AS total_net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM(packaging_cost)    AS total_packaging_cost,
        SUM(cm_before_fixed)   AS total_cm_before_fixed
    FROM clean_delivered_orders
    WHERE since_launch
    GROUP BY is_night
)
SELECT
    CASE WHEN b.is_night THEN 'Night' ELSE 'Day' END AS daypart,
    b.orders,
    ROUND(b.total_cm_before_fixed / b.orders, 2)     AS cm_before_fixed_per_order,
    ROUND(CASE WHEN b.is_night THEN f.total_fixed_night_cost ELSE 0.0 END, 2) AS fixed_night_cost,
    ROUND((b.total_cm_before_fixed - CASE WHEN b.is_night THEN f.total_fixed_night_cost ELSE 0.0 END), 2) AS total_cm,
    ROUND((b.total_cm_before_fixed - CASE WHEN b.is_night THEN f.total_fixed_night_cost ELSE 0.0 END) / b.orders, 2) AS cm_per_order
FROM by_daypart b
CROSS JOIN fixed_night f
ORDER BY daypart DESC;

-- Q7: Which city has the most negative contribution margin per night order?
WITH city_fixed AS (
    SELECT
        city,
        COUNT(*)              AS store_nights,
        SUM(fixed_night_cost) AS fixed_night_cost
    FROM active_store_nights
    GROUP BY city
),
city_orders AS (
    SELECT
        city_clean,
        COUNT(*)             AS night_orders,
        SUM(cm_before_fixed) AS cm_before_fixed
    FROM clean_delivered_orders
    WHERE since_launch
      AND is_night
    GROUP BY city_clean
)
SELECT
    cf.city,
    COALESCE(co.night_orders, 0)                                     AS night_orders,
    cf.store_nights,
    ROUND(COALESCE(co.night_orders, 0) * 1.0 / cf.store_nights, 2)   AS orders_per_store_night,
    ROUND(cf.fixed_night_cost, 2)                                    AS fixed_night_cost,
    ROUND(COALESCE(co.cm_before_fixed, 0.0) - cf.fixed_night_cost, 2) AS total_night_cm,
    ROUND((COALESCE(co.cm_before_fixed, 0.0) - cf.fixed_night_cost)
          / NULLIF(co.night_orders, 0), 2)                           AS cm_per_night_order
FROM city_fixed cf
LEFT JOIN city_orders co
       ON cf.city = co.city_clean
ORDER BY cm_per_night_order ASC;

-- Q8: Night repeat rate (% of night customers since launch with >= 2 orders)
WITH customer_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM clean_delivered_orders
    WHERE since_launch
      AND is_night
    GROUP BY customer_id
)
SELECT
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    COUNT(*)                                           AS night_customers,
    ROUND(100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct
FROM customer_night_orders;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day since launch
SELECT
    CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS daypart,
    ROUND(SUM(refund_gmv), 2)                      AS refunded_gmv,
    ROUND(SUM(gmv), 2)                             AS gross_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2)   AS refund_rate_pct
FROM clean_delivered_orders
WHERE since_launch
GROUP BY daypart
ORDER BY daypart DESC;

-- Q10: Duplicate order rows removed (raw order_id deduplication)
SELECT
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed
FROM raw_orders;

-- Q11: Raw rows with timestamps stamped in UTC
SELECT
    SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS raw_utc_rows,
    COUNT(*)                                    AS total_raw_rows,
    ROUND(100.0 * AVG(CASE WHEN is_utc_raw THEN 1.0 ELSE 0.0 END), 2) AS raw_utc_pct
FROM staged_orders;

-- Q12: Experiment — night orders per assigned user (free_delivery vs control) & % lift
WITH assigned_users AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM dim_experiment e
    LEFT JOIN clean_delivered_orders o
           ON e.customer_id = o.customer_id
          AND o.since_launch = TRUE
          AND o.is_night = TRUE
    GROUP BY e.customer_id, e.experiment_group
),
group_stats AS (
    SELECT
        experiment_group,
        COUNT(DISTINCT customer_id)                     AS assigned_users,
        SUM(night_orders)                               AS total_night_orders,
        SUM(night_orders) * 1.0 / COUNT(DISTINCT customer_id) AS orders_per_user
    FROM assigned_users
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(orders_per_user, 4) AS orders_per_user,
    ROUND(
        100.0 * (
            orders_per_user
            / MAX(CASE WHEN experiment_group = 'control' THEN orders_per_user END) OVER ()
            - 1.0
        ),
        2
    ) AS lift_vs_control_pct
FROM group_stats
ORDER BY experiment_group DESC;
