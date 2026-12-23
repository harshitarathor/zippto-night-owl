"""Dashboard data loading, filtering, formatting, and KPI calculation helpers.

Reads ONLY from data/processed/ (never raw data files) so the Streamlit app
can be deployed standalone.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"
LAUNCH_ANCHOR = pd.Timestamp("2026-08-03")


def format_indian_number(
    value: float | int | None,
    decimals: int = 0,
    prefix: str = "",
    suffix: str = "",
) -> str:
    """Format a number with Indian digit grouping (e.g. 1,73,726 or -₹21.52)."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "N/A"
    neg = value < 0
    abs_val = abs(float(value))
    formatted = f"{abs_val:.{decimals}f}"
    int_part, *dec_parts = formatted.split(".")

    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        int_grouped = ",".join(reversed(groups)) + "," + last3
    else:
        int_grouped = int_part

    num_str = f"{int_grouped}.{dec_parts[0]}" if dec_parts else int_grouped
    sign = "-" if neg else ""
    return f"{sign}{prefix}{num_str}{suffix}"


def format_inr(value: float | int | None, decimals: int = 2) -> str:
    """Format an INR currency value with Indian grouping and sign before ₹."""
    return format_indian_number(value, decimals=decimals, prefix="₹")


def load_processed_data() -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    """Load orders_delivered, join experiment_group, and load store_nights."""
    orders = pd.read_parquet(PROCESSED_DIR / "orders_delivered.parquet")
    exp_users = pd.read_parquet(
        PROCESSED_DIR / "experiment_user_summary.parquet",
        columns=["customer_id", "experiment_group"],
    )
    orders = orders.merge(exp_users, on="customer_id", how="left")
    orders["experiment_group"] = orders["experiment_group"].fillna("Unassigned")
    orders["packaging_cost"] = orders["packaging_cost"].astype(float)
    orders["ist_dt"] = pd.to_datetime(orders["ist_date"])
    orders["week"] = ((orders["ist_dt"] - LAUNCH_ANCHOR).dt.days // 7 + 1).astype(int)

    store_nights = pd.read_parquet(PROCESSED_DIR / "store_nights.parquet")
    store_nights["night_store_cost"] = store_nights["night_store_cost"].astype(float)
    store_nights["ist_dt"] = pd.to_datetime(store_nights["ist_date"])
    store_nights["week"] = ((store_nights["ist_dt"] - LAUNCH_ANCHOR).dt.days // 7 + 1).astype(int)

    exp_groups = sorted(
        orders["experiment_group"].unique().tolist(),
        key=lambda g: (g == "Unassigned", g != "free_delivery", g),
    )
    return orders, store_nights, exp_groups


def load_experiment_tables() -> dict[str, pd.DataFrame]:
    """Load saved Stage C experiment summary and sensitivity tables."""
    return {
        "metrics": pd.read_csv(PROCESSED_DIR / "experiment_metrics_summary.csv"),
        "balance": pd.read_csv(PROCESSED_DIR / "experiment_balance.csv"),
        "compliance": pd.read_csv(PROCESSED_DIR / "experiment_compliance.csv"),
        "novelty": pd.read_csv(PROCESSED_DIR / "experiment_weekly_novelty.csv"),
        "reg_adj": pd.read_csv(PROCESSED_DIR / "experiment_sensitivity_reg_adj.csv"),
        "multiplicity": pd.read_csv(PROCESSED_DIR / "experiment_sensitivity_multiplicity.csv"),
        "cm1_weekly": pd.read_csv(PROCESSED_DIR / "experiment_sensitivity_cm1_weekly.csv"),
    }


@dataclass
class FilterResult:
    orders: pd.DataFrame
    store_nights: pd.DataFrame
    use_allocated_store_cost: bool
    is_exp_narrowed: bool
    is_night_hour_narrowed: bool


def apply_filters(
    orders: pd.DataFrame,
    store_nights: pd.DataFrame,
    cities: list[str] | None = None,
    hour_band: str = "All",
    night_hours: list[int] | None = None,
    week_range: tuple[int, int] = (9, 16),
    experiment_groups: list[str] | None = None,
    all_experiment_groups: list[str] | None = None,
) -> FilterResult:
    """Filter orders and store_nights and determine store-cost allocation mode."""
    all_cities = sorted(orders["city"].unique().tolist())
    sel_cities = cities if cities is not None else all_cities
    sel_hours = night_hours if night_hours is not None else [0, 1, 2, 3]
    all_exp = all_experiment_groups or sorted(orders["experiment_group"].unique().tolist())
    sel_exp = experiment_groups if experiment_groups is not None else all_exp

    w_min, w_max = week_range

    ord_mask = (
        orders["city"].isin(sel_cities)
        & (orders["week"] >= w_min)
        & (orders["week"] <= w_max)
        & orders["experiment_group"].isin(sel_exp)
    )
    if hour_band == "Night":
        ord_mask &= orders["is_night"] & orders["ist_hour"].isin(sel_hours)
    elif hour_band == "Day":
        ord_mask &= ~orders["is_night"]
    else:
        ord_mask &= (~orders["is_night"]) | (orders["is_night"] & orders["ist_hour"].isin(sel_hours))

    sn_mask = (
        store_nights["city"].isin(sel_cities)
        & (store_nights["week"] >= w_min)
        & (store_nights["week"] <= w_max)
    )

    is_exp_narrowed = set(sel_exp) != set(all_exp)
    is_night_hour_narrowed = (hour_band != "Day") and (set(sel_hours) != {0, 1, 2, 3})
    use_allocated = is_exp_narrowed or is_night_hour_narrowed

    return FilterResult(
        orders=orders.loc[ord_mask].copy(),
        store_nights=store_nights.loc[sn_mask].copy(),
        use_allocated_store_cost=use_allocated,
        is_exp_narrowed=is_exp_narrowed,
        is_night_hour_narrowed=is_night_hour_narrowed,
    )


def _compute_single_band(
    df_band: pd.DataFrame,
    is_night_band: bool,
    store_nights_df: pd.DataFrame,
    use_allocated_store_cost: bool,
) -> dict[str, float | int | None]:
    """Compute KPIs for either the Night or Day subset of filtered orders."""
    n = int(len(df_band))
    if n == 0:
        return {
            "orders": 0,
            "gross_gmv": 0.0,
            "net_gmv": 0.0,
            "refund_gmv": 0.0,
            "aov": None,
            "on_time_pct": None,
            "net_revenue": 0.0,
            "rider_cost": 0.0,
            "packaging_cost": 0.0,
            "cm1_total": 0.0,
            "cm1_per_order": None,
            "store_cost": 0.0,
            "cm2_total": 0.0,
            "cm2_per_order": None,
            "cm2_adj_refund_total": 0.0,
            "cm2_adj_refund_per_order": None,
            "repeat_rate_pct": None,
        }

    gross_gmv = float(df_band["gmv"].sum())
    refund_gmv = float(df_band["refund_gmv"].sum())
    net_gmv = gross_gmv - refund_gmv
    aov = gross_gmv / n
    on_time_pct = float((df_band["delivered_minutes"] <= df_band["promised_minutes"]).mean() * 100.0)
    net_rev = float(df_band["net_revenue"].sum())
    rider_cost = float(df_band["rider_cost"].sum())
    pkg_cost = float(df_band["packaging_cost"].sum())
    cm1_total = float(df_band["cm1"].sum())
    cm1_per_order = cm1_total / n

    if not is_night_band:
        store_cost = 0.0
    elif use_allocated_store_cost:
        store_cost = float(df_band["allocated_night_store_cost"].sum())
    else:
        store_cost = float(store_nights_df["night_store_cost"].sum())

    cm2_total = cm1_total - store_cost
    cm2_per_order = cm2_total / n
    cm2_adj_total = cm2_total - 0.22 * refund_gmv
    cm2_adj_per_order = cm2_adj_total / n

    repeat_rate_pct: float | None = None
    if is_night_band:
        cust_counts = df_band.groupby("customer_id").size()
        if len(cust_counts) > 0:
            repeat_rate_pct = float((cust_counts >= 2).mean() * 100.0)

    return {
        "orders": n,
        "gross_gmv": gross_gmv,
        "net_gmv": net_gmv,
        "refund_gmv": refund_gmv,
        "aov": aov,
        "on_time_pct": on_time_pct,
        "net_revenue": net_rev,
        "rider_cost": rider_cost,
        "packaging_cost": pkg_cost,
        "cm1_total": cm1_total,
        "cm1_per_order": cm1_per_order,
        "store_cost": store_cost,
        "cm2_total": cm2_total,
        "cm2_per_order": cm2_per_order,
        "cm2_adj_refund_total": cm2_adj_total,
        "cm2_adj_refund_per_order": cm2_adj_per_order,
        "repeat_rate_pct": repeat_rate_pct,
    }


def compute_kpis(filtered: FilterResult) -> dict[str, dict[str, float | int | None]]:
    """Compute Night, Day, and Total KPIs for a FilterResult."""
    orders = filtered.orders
    night_df = orders[orders["is_night"]]
    day_df = orders[~orders["is_night"]]

    night = _compute_single_band(
        night_df, True, filtered.store_nights, filtered.use_allocated_store_cost
    )
    day = _compute_single_band(
        day_df, False, filtered.store_nights, filtered.use_allocated_store_cost
    )

    total_orders = int(night["orders"]) + int(day["orders"])
    total_gross_gmv = float(night["gross_gmv"]) + float(day["gross_gmv"])
    total_net_gmv = float(night["net_gmv"]) + float(day["net_gmv"])
    total_cm1 = float(night["cm1_total"]) + float(day["cm1_total"])
    total_cm2 = float(night["cm2_total"]) + float(day["cm2_total"])
    total_cm2_adj = float(night["cm2_adj_refund_total"]) + float(day["cm2_adj_refund_total"])

    total = {
        "orders": total_orders,
        "gross_gmv": total_gross_gmv,
        "net_gmv": total_net_gmv,
        "aov": (total_gross_gmv / total_orders) if total_orders > 0 else None,
        "on_time_pct": (
            float((orders["delivered_minutes"] <= orders["promised_minutes"]).mean() * 100.0)
            if total_orders > 0
            else None
        ),
        "cm1_total": total_cm1,
        "cm1_per_order": (total_cm1 / total_orders) if total_orders > 0 else None,
        "cm2_total": total_cm2,
        "cm2_per_order": (total_cm2 / total_orders) if total_orders > 0 else None,
        "cm2_adj_refund_per_order": (total_cm2_adj / total_orders) if total_orders > 0 else None,
    }
    return {"night": night, "day": day, "total": total}


def compute_weekly_trends(filtered: FilterResult) -> pd.DataFrame:
    """Aggregate orders, GMV, AOV, CM1/order, CM2/order, and on-time % by week and band."""
    orders = filtered.orders
    if orders.empty:
        return pd.DataFrame()

    df = orders.copy()
    df["hour_band"] = np.where(df["is_night"], "Night", "Day")
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype(float)

    agg = (
        df.groupby(["week", "hour_band"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            net_gmv=("gmv", lambda s: float(s.sum())),
            refund_gmv=("refund_gmv", "sum"),
            cm1_total=("cm1", "sum"),
            allocated_store_cost=("allocated_night_store_cost", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)),
        )
    )
    agg["net_gmv"] = agg["net_gmv"] - agg["refund_gmv"]

    if not filtered.use_allocated_store_cost and not filtered.store_nights.empty:
        sn_wk = (
            filtered.store_nights.groupby("week", as_index=False)["night_store_cost"]
            .sum()
            .assign(hour_band="Night")
        )
        agg = agg.merge(sn_wk, on=["week", "hour_band"], how="left")
        agg["store_cost"] = np.where(
            agg["hour_band"] == "Night",
            agg["night_store_cost"].fillna(0.0),
            0.0,
        )
        agg = agg.drop(columns=["night_store_cost"])
    else:
        agg["store_cost"] = np.where(agg["hour_band"] == "Night", agg["allocated_store_cost"], 0.0)

    agg["aov"] = agg["gross_gmv"] / agg["orders"]
    agg["cm1_per_order"] = agg["cm1_total"] / agg["orders"]
    agg["cm2_total"] = agg["cm1_total"] - agg["store_cost"]
    agg["cm2_per_order"] = agg["cm2_total"] / agg["orders"]
    return agg.sort_values(["week", "hour_band"]).reset_index(drop=True)


def compute_city_band_summary(filtered: FilterResult) -> pd.DataFrame:
    """Compute unit economics summary by city and hour band."""
    orders = filtered.orders
    if orders.empty:
        return pd.DataFrame()

    df = orders.copy()
    df["hour_band"] = np.where(df["is_night"], "Night", "Day")
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype(float)

    agg = (
        df.groupby(["city", "hour_band"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            net_revenue=("net_revenue", "sum"),
            rider_cost=("rider_cost", "sum"),
            packaging_cost=("packaging_cost", "sum"),
            cm1_total=("cm1", "sum"),
            allocated_store_cost=("allocated_night_store_cost", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)),
        )
    )
    if not filtered.use_allocated_store_cost and not filtered.store_nights.empty:
        sn_city = (
            filtered.store_nights.groupby("city", as_index=False)["night_store_cost"]
            .sum()
            .assign(hour_band="Night")
        )
        agg = agg.merge(sn_city, on=["city", "hour_band"], how="left")
        agg["store_cost"] = np.where(
            agg["hour_band"] == "Night",
            agg["night_store_cost"].fillna(0.0),
            0.0,
        )
        agg = agg.drop(columns=["night_store_cost"])
    else:
        agg["store_cost"] = np.where(agg["hour_band"] == "Night", agg["allocated_store_cost"], 0.0)

    agg["aov"] = agg["gross_gmv"] / agg["orders"]
    agg["cm1_per_order"] = agg["cm1_total"] / agg["orders"]
    agg["cm2_total"] = agg["cm1_total"] - agg["store_cost"]
    agg["cm2_per_order"] = agg["cm2_total"] / agg["orders"]
    agg["cm2_adj_per_order"] = (agg["cm2_total"] - 0.22 * agg["refund_gmv"]) / agg["orders"]
    return agg.sort_values(["city", "hour_band"]).reset_index(drop=True)


def compute_city_night_hour_summary(filtered: FilterResult) -> pd.DataFrame:
    """Compute Night unit economics by city and night hour (0-3)."""
    night_df = filtered.orders[filtered.orders["is_night"]]
    if night_df.empty:
        return pd.DataFrame()

    agg = (
        night_df.groupby(["city", "ist_hour"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            cm1_total=("cm1", "sum"),
            allocated_store_cost=("allocated_night_store_cost", "sum"),
            cm2_total=("cm2", "sum"),
        )
    )
    agg["aov"] = agg["gross_gmv"] / agg["orders"]
    agg["cm1_per_order"] = agg["cm1_total"] / agg["orders"]
    agg["cm2_per_order"] = agg["cm2_total"] / agg["orders"]
    return agg.sort_values(["city", "ist_hour"]).reset_index(drop=True)


def compute_store_summary(filtered: FilterResult) -> pd.DataFrame:
    """Compute store-level summary table for the Drill-down tab."""
    orders = filtered.orders
    if orders.empty:
        return pd.DataFrame()

    df = orders.copy()
    df["on_time"] = (df["delivered_minutes"] <= df["promised_minutes"]).astype(float)
    agg = (
        df.groupby(["city", "store_id"], as_index=False)
        .agg(
            orders=("order_id", "count"),
            night_orders=("is_night", "sum"),
            gross_gmv=("gmv", "sum"),
            refund_gmv=("refund_gmv", "sum"),
            cm1_total=("cm1", "sum"),
            allocated_store_cost=("allocated_night_store_cost", "sum"),
            on_time_pct=("on_time", lambda s: float(s.mean() * 100.0)),
        )
    )
    if not filtered.use_allocated_store_cost and not filtered.store_nights.empty:
        sn_store = filtered.store_nights.groupby("store_id", as_index=False)["night_store_cost"].sum()
        agg = agg.merge(sn_store, on="store_id", how="left")
        agg["store_cost"] = agg["night_store_cost"].fillna(0.0)
        agg = agg.drop(columns=["night_store_cost"])
    else:
        agg["store_cost"] = agg["allocated_store_cost"]

    agg["net_gmv"] = agg["gross_gmv"] - agg["refund_gmv"]
    agg["aov"] = agg["gross_gmv"] / agg["orders"]
    agg["cm1_per_order"] = agg["cm1_total"] / agg["orders"]
    agg["cm2_total"] = agg["cm1_total"] - agg["store_cost"]
    agg["cm2_per_order"] = agg["cm2_total"] / agg["orders"]
    return agg.sort_values(["city", "cm2_total"]).reset_index(drop=True)
