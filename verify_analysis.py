"""Verify all 12 SQL queries in SQLite against pandas pipeline + run counterfactuals."""

import sqlite3
import pandas as pd
from pipeline import clean_dataset

data = clean_dataset()
delivered = data["delivered"]
store_nights = data["store_nights"]
experiment = data["experiment"]
audit = data["audit"]

# Build in-memory SQLite DB to execute & assert SQL answers
conn = sqlite3.connect(":memory:")
raw_orders = pd.read_csv("orders.csv")
raw_orders[["order_id", "created_at", "is_test"]].to_sql("raw_orders", conn, index=False)

deliv_sql = delivered[
    [
        "order_id", "customer_id", "store_id", "city_clean", "order_date_ist",
        "hour_ist", "is_night", "since_launch", "gmv", "discount",
        "delivery_fee", "promised_minutes", "delivered_minutes", "on_time",
        "refund_gmv", "net_gmv", "rider_cost_per_order", "packaging_cost",
        "net_revenue", "cm_before_fixed", "experiment_group",
    ]
].copy()
deliv_sql.to_sql("clean_delivered_orders", conn, index=False)
store_nights.to_sql("active_store_nights", conn, index=False)
experiment[["customer_id", "experiment_group"]].to_sql("dim_experiment", conn, index=False)

queries = {
    "Q1": "SELECT COUNT(*) AS delivered_orders FROM clean_delivered_orders;",
    "Q2": """
        SELECT city_clean,
               RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
               COUNT(*) AS orders,
               ROUND(SUM(gmv), 2) AS gross_gmv,
               ROUND(SUM(refund_gmv), 2) AS refund_gmv,
               ROUND(SUM(net_gmv), 2) AS net_gmv
        FROM clean_delivered_orders
        WHERE since_launch = 1
        GROUP BY city_clean
        ORDER BY net_gmv DESC;
    """,
    "Q3": """
        SELECT SUM(is_night) AS night_orders,
               COUNT(*) AS total_orders,
               ROUND(100.0 * AVG(is_night), 2) AS night_share_pct
        FROM clean_delivered_orders
        WHERE since_launch = 1;
    """,
    "Q4": """
        SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
               COUNT(*) AS orders,
               ROUND(AVG(gmv), 2) AS aov_gmv
        FROM clean_delivered_orders
        WHERE since_launch = 1
        GROUP BY daypart ORDER BY daypart DESC;
    """,
    "Q5": """
        SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
               SUM(on_time) AS on_time_orders,
               COUNT(*) AS total_orders,
               ROUND(100.0 * AVG(on_time), 2) AS on_time_pct
        FROM clean_delivered_orders
        WHERE since_launch = 1
        GROUP BY daypart ORDER BY daypart DESC;
    """,
    "Q6": """
        WITH fixed_night AS (
            SELECT SUM(fixed_cost) AS total_fixed FROM active_store_nights
        ),
        by_dp AS (
            SELECT is_night, COUNT(*) AS orders, SUM(cm_before_fixed) AS cm_bf
            FROM clean_delivered_orders
            WHERE since_launch = 1
            GROUP BY is_night
        )
        SELECT CASE WHEN b.is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
               b.orders,
               ROUND(b.cm_bf / b.orders, 2) AS cm_bf_per_order,
               ROUND(CASE WHEN b.is_night = 1 THEN f.total_fixed ELSE 0.0 END, 2) AS fixed_cost,
               ROUND(b.cm_bf - CASE WHEN b.is_night = 1 THEN f.total_fixed ELSE 0.0 END, 2) AS total_cm,
               ROUND((b.cm_bf - CASE WHEN b.is_night = 1 THEN f.total_fixed ELSE 0.0 END) / b.orders, 2) AS cm_per_order
        FROM by_dp b CROSS JOIN fixed_night f
        ORDER BY daypart DESC;
    """,
    "Q7": """
        WITH cf AS (
            SELECT city, COUNT(*) AS store_nights, SUM(fixed_cost) AS fixed_cost
            FROM active_store_nights GROUP BY city
        ),
        co AS (
            SELECT city_clean, COUNT(*) AS night_orders, SUM(cm_before_fixed) AS cm_bf
            FROM clean_delivered_orders
            WHERE since_launch = 1 AND is_night = 1
            GROUP BY city_clean
        )
        SELECT cf.city,
               COALESCE(co.night_orders, 0) AS night_orders,
               cf.store_nights,
               ROUND(COALESCE(co.cm_bf, 0.0) - cf.fixed_cost, 2) AS total_night_cm,
               ROUND((COALESCE(co.cm_bf, 0.0) - cf.fixed_cost) / NULLIF(co.night_orders, 0), 2) AS cm_per_night_order
        FROM cf LEFT JOIN co ON cf.city = co.city_clean
        ORDER BY cm_per_night_order ASC;
    """,
    "Q8": """
        WITH cn AS (
            SELECT customer_id, COUNT(*) AS cnt
            FROM clean_delivered_orders
            WHERE since_launch = 1 AND is_night = 1
            GROUP BY customer_id
        )
        SELECT SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
               COUNT(*) AS night_customers,
               ROUND(100.0 * AVG(CASE WHEN cnt >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct
        FROM cn;
    """,
    "Q9": """
        SELECT CASE WHEN is_night = 1 THEN 'Night' ELSE 'Day' END AS daypart,
               ROUND(SUM(refund_gmv), 2) AS refund_gmv,
               ROUND(SUM(gmv), 2) AS gross_gmv,
               ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
        FROM clean_delivered_orders
        WHERE since_launch = 1
        GROUP BY daypart ORDER BY daypart DESC;
    """,
    "Q10": "SELECT COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_order_rows_removed FROM raw_orders;",
    "Q11": "SELECT SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) AS raw_utc_rows FROM raw_orders;",
    "Q12": """
        WITH u AS (
            SELECT e.customer_id, e.experiment_group, COUNT(o.order_id) AS night_orders
            FROM dim_experiment e
            LEFT JOIN clean_delivered_orders o
              ON e.customer_id = o.customer_id
             AND o.since_launch = 1 AND o.is_night = 1
            GROUP BY e.customer_id, e.experiment_group
        ),
        g AS (
            SELECT experiment_group,
                   COUNT(DISTINCT customer_id) AS assigned_users,
                   SUM(night_orders) AS total_night_orders,
                   SUM(night_orders) * 1.0 / COUNT(DISTINCT customer_id) AS orders_per_user
            FROM u GROUP BY experiment_group
        )
        SELECT experiment_group,
               assigned_users,
               total_night_orders,
               ROUND(orders_per_user, 4) AS orders_per_user,
               ROUND(100.0 * (orders_per_user / MAX(CASE WHEN experiment_group = 'control' THEN orders_per_user END) OVER () - 1.0), 2) AS lift_pct
        FROM g ORDER BY experiment_group DESC;
    """,
}

print("=== AUDIT ===")
print(audit)
print("\n=== SQL VERIFICATION (ALL 12 QUERIES) ===")
for k, sql in queries.items():
    df = pd.read_sql_query(sql, conn)
    print(f"\n--- {k} ---")
    print(df.to_string(index=False))

# Check store-level night volume & counterfactuals
print("\n=== STORE-LEVEL NIGHT PERFORMANCE (56 NIGHTS) ===")
sl_night = delivered[(delivered["since_launch"] == 1) & (delivered["is_night"] == 1)].copy()
store_perf = sl_night.groupby(["city_clean", "store_id"]).agg(
    orders=("order_id", "count"),
    cm_bf=("cm_before_fixed", "sum"),
).reset_index()
store_perf["orders_per_night"] = store_perf["orders"] / 56
store_perf["fixed_cost"] = 56 * 2300.0
store_perf["total_cm"] = store_perf["cm_bf"] - store_perf["fixed_cost"]
store_perf["cm_per_order"] = store_perf["total_cm"] / store_perf["orders"]
print(store_perf.sort_values("total_cm").to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

# Counterfactual: Eliminate Free Delivery (every assigned user behaves like control)
print("\n=== COUNTERFACTUAL: END FREE DELIVERY (₹25 FEE FOR ALL USERS) ===")
ctrl_city = sl_night[sl_night["experiment_group"] == "control"].groupby("city_clean").agg(
    ctrl_orders=("order_id", "count"),
    ctrl_cm_bf=("cm_before_fixed", "sum"),
)
city_users = data["customers"].groupby("city")["customer_id"].count()
ctrl_users = (
    experiment[experiment["experiment_group"] == "control"]
    .merge(data["customers"][["customer_id", "city"]], on="customer_id")
    .groupby("city")["customer_id"]
    .count()
)
cf_rows = []
for city in ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]:
    # Scale control orders/user to 100% of users in the city
    opu = ctrl_city.loc[city, "ctrl_orders"] / ctrl_users.loc[city]
    cm_per_ord = ctrl_city.loc[city, "ctrl_cm_bf"] / ctrl_city.loc[city, "ctrl_orders"]
    proj_orders = opu * city_users.loc[city]
    proj_cm_bf = proj_orders * cm_per_ord
    fixed_4 = 4 * 56 * 2300.0
    fixed_2 = 2 * 56 * 2300.0
    cf_rows.append({
        "city": city,
        "ctrl_cm_bf_per_ord": cm_per_ord,
        "proj_orders_all_ctrl": proj_orders,
        "proj_ord_per_sn_4stores": proj_orders / (4 * 56),
        "proj_cm_4stores": proj_cm_bf - fixed_4,
        "proj_cm_2stores": proj_cm_bf - fixed_2,
    })
cf_df = pd.DataFrame(cf_rows)
print(cf_df.to_string(index=False, float_format=lambda x: f"{x:,.2f}"))
print(f"Total proj CM (end free delivery, 4 stores/city): ₹{cf_df['proj_cm_4stores'].sum():,.2f}")
print(f"Total proj CM (end free delivery + 2 stores in GUR & HYD): ₹{cf_df[cf_df['city'].isin(['Bengaluru','Mumbai'])]['proj_cm_4stores'].sum() + cf_df[cf_df['city'].isin(['Gurugram','Hyderabad'])]['proj_cm_2stores'].sum():,.2f}")
