"""Reusable data cleaning and metric pipeline for the Zippto Night Owl case study."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

LAUNCH_TS_IST = pd.Timestamp("2026-09-28 00:00:00")
LAUNCH_START_DATE = "2026-09-28"
LAUNCH_END_DATE = "2026-11-22"

HOUR_BAND_ORDER = [
    "00:00–04:00 (Night)",
    "06:00–12:00 (Morning)",
    "12:00–18:00 (Afternoon)",
    "18:00–22:00 (Evening)",
    "22:00–24:00 (Late Eve)",
]


def assign_hour_band(hour_ist: int) -> str:
    """Map IST hour (0-23) to reporting hour band."""
    if hour_ist < 4:
        return "00:00–04:00 (Night)"
    if hour_ist < 12:
        return "06:00–12:00 (Morning)"
    if hour_ist < 18:
        return "12:00–18:00 (Afternoon)"
    if hour_ist < 22:
        return "18:00–22:00 (Evening)"
    return "22:00–24:00 (Late Eve)"


def convert_to_ist_naive(created_at: pd.Series) -> pd.Series:
    """Convert mixed UTC ISO-8601 ('...Z') and naive IST timestamps to naive IST."""
    s = created_at.astype(str)
    is_utc = s.str.endswith("Z")
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    out.loc[is_utc] = (
        pd.to_datetime(s.loc[is_utc], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    out.loc[~is_utc] = pd.to_datetime(s.loc[~is_utc])
    return out


def load_raw_tables(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Load raw CSV and JSON source files."""
    with open(data_dir / "cost_sheet.json", encoding="utf-8") as f:
        cost_sheet = json.load(f)
    return {
        "orders_raw": pd.read_csv(data_dir / "orders.csv"),
        "customers": pd.read_csv(data_dir / "customers.csv"),
        "stores": pd.read_csv(data_dir / "stores.csv"),
        "riders": pd.read_csv(data_dir / "riders.csv"),
        "experiment": pd.read_csv(data_dir / "experiment_assignment.csv"),
        "rider_cost": pd.read_csv(data_dir / "cost_rider_by_hour.csv"),
        "cost_sheet": cost_sheet,
    }


def clean_dataset(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Run the full reproducible cleaning pipeline and return cleaned tables + audit stats."""
    raw = load_raw_tables(data_dir)
    orders_raw: pd.DataFrame = raw["orders_raw"]
    stores: pd.DataFrame = raw["stores"]
    customers: pd.DataFrame = raw["customers"]
    exp: pd.DataFrame = raw["experiment"]
    rider_cost: pd.DataFrame = raw["rider_cost"]
    cost_sheet: dict[str, Any] = raw["cost_sheet"]

    gm_rate = float(cost_sheet["gross_margin_on_goods"])
    pkg_cost = float(cost_sheet["packaging_cost_per_order"])
    night_store_cost = float(cost_sheet["night_store_cost_per_store_per_night_inr"])

    # Q11: count raw rows stamped in UTC BEFORE conversion
    raw_utc_mask = orders_raw["created_at"].astype(str).str.endswith("Z")
    raw_utc_count = int(raw_utc_mask.sum())
    exact_dup_count = int(orders_raw.duplicated().sum())

    # Standardize timestamps (IST), city names, and time flags
    orders = orders_raw.copy()
    orders["is_utc_raw"] = raw_utc_mask.astype(int)
    orders["created_at_ist"] = convert_to_ist_naive(orders["created_at"])
    orders["city_clean"] = (
        orders["city"].astype(str).str.strip().str.lower().map(CITY_MAP)
    )
    orders["hour_ist"] = orders["created_at_ist"].dt.hour
    orders["order_date_ist"] = orders["created_at_ist"].dt.strftime("%Y-%m-%d")
    orders["is_night"] = (orders["hour_ist"] < 4).astype(int)
    orders["since_launch"] = (orders["created_at_ist"] >= LAUNCH_TS_IST).astype(int)

    # Q10: deterministic deduplication on order_id
    # Prefer app (IST) + canonical city spelling when a pair differs only on formatting/source
    orders["is_app"] = (orders["source_system"] == "app").astype(int)
    orders["is_canonical_city"] = (orders["city"] == orders["city_clean"]).astype(int)
    orders_dedup = (
        orders.sort_values(
            by=["order_id", "is_app", "is_canonical_city"],
            ascending=[True, False, False],
        )
        .drop_duplicates(subset=["order_id"], keep="first")
        .copy()
    )
    dups_removed_raw = int(len(orders_raw) - len(orders_dedup))
    non_test_dups = int(orders_raw.loc[~orders_raw["is_test"]].duplicated("order_id").sum())

    # Exclude synthetic QA test orders
    test_rows_unique = int(orders_dedup["is_test"].sum())
    orders_clean = orders_dedup.loc[~orders_dedup["is_test"]].copy()

    cancelled_unique = int((orders_clean["status"] == "CANCELLED").sum())
    refund_rows_unique = int((orders_clean["status"] == "REFUNDED").sum())

    # Link refunds (negative gmv, '-R' suffix) to base delivered orders
    refunds = orders_clean.loc[orders_clean["status"] == "REFUNDED"].copy()
    refunds["base_order_id"] = refunds["order_id"].str.replace(r"-R$", "", regex=True)
    refunds_by_order = (
        refunds.groupby("base_order_id", as_index=False)["gmv"]
        .sum()
        .rename(columns={"gmv": "refund_gmv_neg"})
    )

    # Keep only delivered orders for business metrics
    delivered = orders_clean.loc[orders_clean["status"] == "DELIVERED"].copy()
    delivered = delivered.merge(
        refunds_by_order, left_on="order_id", right_on="base_order_id", how="left"
    ).drop(columns=["base_order_id"])
    delivered["refund_gmv_neg"] = delivered["refund_gmv_neg"].fillna(0.0)
    delivered["refund_gmv"] = -delivered["refund_gmv_neg"]
    delivered["net_gmv"] = delivered["gmv"] - delivered["refund_gmv"]
    delivered["is_refunded"] = (delivered["refund_gmv"] > 0).astype(int)
    delivered["on_time"] = (
        delivered["delivered_minutes"] <= delivered["promised_minutes"]
    ).astype(int)

    # Enrich with hourly rider cost, store metadata, and experiment group
    delivered = delivered.merge(
        rider_cost, left_on="hour_ist", right_on="hour", how="left"
    ).drop(columns=["hour"])
    delivered = delivered.merge(
        stores[["store_id", "night_enabled"]], on="store_id", how="left"
    )
    delivered = delivered.merge(
        exp[["customer_id", "experiment_group"]], on="customer_id", how="left"
    )

    # Unit economics per cost_sheet.json
    delivered["net_revenue"] = (
        gm_rate * (delivered["gmv"] - delivered["discount"]) + delivered["delivery_fee"]
    )
    delivered["packaging_cost"] = pkg_cost
    delivered["cm_before_fixed"] = (
        delivered["net_revenue"]
        - delivered["rider_cost_per_order"]
        - delivered["packaging_cost"]
    )
    delivered["week_num"] = (
        (delivered["created_at_ist"] - pd.Timestamp("2026-08-03")).dt.days // 7
    ) + 1
    delivered["hour_band"] = delivered["hour_ist"].apply(assign_hour_band)

    # Active store-nights cross-join (captures zero-order store-nights explicitly)
    launch_dates = pd.date_range(
        LAUNCH_START_DATE, LAUNCH_END_DATE, freq="D"
    ).strftime("%Y-%m-%d")
    night_stores = stores.loc[stores["night_enabled"] == True, ["store_id", "city"]].copy()  # noqa: E712
    store_nights = (
        night_stores.assign(_k=1)
        .merge(pd.DataFrame({"night_date": launch_dates, "_k": 1}), on="_k")
        .drop(columns=["_k"])
    )
    sn_counts = (
        delivered.loc[(delivered["since_launch"] == 1) & (delivered["is_night"] == 1)]
        .groupby(["store_id", "order_date_ist"], as_index=False)["order_id"]
        .count()
        .rename(columns={"order_date_ist": "night_date", "order_id": "night_orders"})
    )
    store_nights = store_nights.merge(sn_counts, on=["store_id", "night_date"], how="left")
    store_nights["night_orders"] = store_nights["night_orders"].fillna(0).astype(int)
    store_nights["fixed_cost"] = night_store_cost

    audit = {
        "raw_rows": int(len(orders_raw)),
        "raw_utc_rows": raw_utc_count,
        "exact_dup_rows": exact_dup_count,
        "dup_order_id_rows_removed": dups_removed_raw,
        "non_test_dup_order_id_rows": non_test_dups,
        "test_rows_unique": test_rows_unique,
        "cancelled_unique": cancelled_unique,
        "refund_rows_unique": refund_rows_unique,
        "delivered_clean": int(len(delivered)),
        "store_nights_total": int(len(store_nights)),
        "zero_order_store_nights": int((store_nights["night_orders"] == 0).sum()),
        "total_fixed_night_cost": float(len(store_nights) * night_store_cost),
        "gm_rate": gm_rate,
        "pkg_cost": pkg_cost,
        "night_store_cost": night_store_cost,
    }

    return {
        "delivered": delivered,
        "refunds": refunds,
        "store_nights": store_nights,
        "stores": stores,
        "customers": customers,
        "experiment": exp,
        "rider_cost": rider_cost,
        "cost_sheet": cost_sheet,
        "audit": audit,
    }
