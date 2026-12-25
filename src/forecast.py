"""Bonus 2: Night Demand Forecast (Zippto Night Owl).

Standalone, deterministic Python script using only data/processed/ and existing
dependencies (duckdb, pandas, numpy).

Primary series:
  Control-scaled daily Night delivered orders per city:
    control_arm_daily_night_orders * (city_assigned_users / city_control_users)
  using per-city cohort ratios from experiment_user_summary.parquet.
  Variance trade-off: halving the sample to control removes free_delivery
  promo/novelty bias, at the cost of higher daily count noise.

Sensitivity series:
  Mixed-arm (pooled) daily Night delivered orders per city, paired with
  per-city blended Night CM1/order.

Produces:
  - data/processed/forecast_backtest.csv
  - data/processed/forecast_daily.csv
  - data/processed/forecast_summary.csv
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"
ORDERS_PATH = PROCESSED_DIR / "orders_delivered.parquet"
USER_SUMMARY_PATH = PROCESSED_DIR / "experiment_user_summary.parquet"
STORE_NIGHTS_PATH = PROCESSED_DIR / "store_nights.parquet"

FORECAST_START = pd.Timestamp("2026-11-23")
HORIZON_DAYS = 28
CITIES = ["Bengaluru", "Gurugram", "Hyderabad", "Mumbai"]
EWMA_ALPHAS = [0.1, 0.2, 0.3, 0.5]
MODELS = [
    "seasonal_naive_7d",
    "dow_mean_all",
    "dow_mean_last_28d",
    "level_x_dow_ewma",
]


def load_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load per-city control-scaled & mixed-arm daily series, cohort ratios, CM1/order, and store costs."""
    con = duckdb.connect()
    con.execute("SET threads = 1;")

    city_cohort = con.execute(
        f"""
        SELECT
            city,
            COUNT(*)::BIGINT AS assigned_users,
            COUNT(*) FILTER (WHERE experiment_group = 'control')::BIGINT AS control_users,
            COUNT(*) * 1.0 / COUNT(*) FILTER (WHERE experiment_group = 'control') AS scale_ratio
        FROM read_parquet('{USER_SUMMARY_PATH.as_posix()}')
        GROUP BY city
        ORDER BY city
        """
    ).fetchdf()

    city_cm1 = con.execute(
        f"""
        SELECT
            o.city,
            AVG(o.cm1) FILTER (WHERE u.experiment_group = 'control')::DOUBLE AS control_cm1_per_order,
            AVG(o.cm1)::DOUBLE AS blended_cm1_per_order,
            COUNT(*) FILTER (WHERE u.experiment_group = 'control')::BIGINT AS control_night_orders,
            COUNT(*)::BIGINT AS blended_night_orders
        FROM read_parquet('{ORDERS_PATH.as_posix()}') o
        JOIN read_parquet('{USER_SUMMARY_PATH.as_posix()}') u
          ON o.customer_id = u.customer_id
        WHERE o.is_night = TRUE AND o.since_launch = TRUE
        GROUP BY o.city
        ORDER BY o.city
        """
    ).fetchdf()

    daily_raw = con.execute(
        f"""
        WITH dates AS (
            SELECT CAST(d AS DATE) AS ist_date
            FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL '1 day') AS t(d)
        ),
        cities AS (
            SELECT DISTINCT city
            FROM read_parquet('{STORE_NIGHTS_PATH.as_posix()}')
        ),
        counts AS (
            SELECT
                o.ist_date,
                o.city,
                COUNT(*) FILTER (WHERE u.experiment_group = 'control')::BIGINT AS control_orders,
                COUNT(*)::BIGINT AS mixed_orders
            FROM read_parquet('{ORDERS_PATH.as_posix()}') o
            JOIN read_parquet('{USER_SUMMARY_PATH.as_posix()}') u
              ON o.customer_id = u.customer_id
            WHERE o.is_night = TRUE AND o.since_launch = TRUE
            GROUP BY o.ist_date, o.city
        )
        SELECT
            d.ist_date,
            c.city,
            COALESCE(cnt.control_orders, 0)::BIGINT AS control_orders,
            COALESCE(cnt.mixed_orders, 0)::BIGINT AS mixed_orders
        FROM dates d
        CROSS JOIN cities c
        LEFT JOIN counts cnt
            ON d.ist_date = cnt.ist_date
           AND c.city = cnt.city
        ORDER BY d.ist_date, c.city
        """
    ).fetchdf()
    daily_raw["ist_date"] = pd.to_datetime(daily_raw["ist_date"])

    ratio_map = dict(zip(city_cohort["city"], city_cohort["scale_ratio"]))
    daily_raw["control_scaled_orders"] = daily_raw.apply(
        lambda r: float(r["control_orders"]) * float(ratio_map[r["city"]]),
        axis=1,
    )

    store_info = con.execute(
        f"""
        SELECT
            city,
            COUNT(DISTINCT store_id)::BIGINT AS stores,
            MIN(night_store_cost)::DOUBLE AS cost_per_store_night
        FROM read_parquet('{STORE_NIGHTS_PATH.as_posix()}')
        GROUP BY city
        ORDER BY city
        """
    ).fetchdf()

    arm_weekly = con.execute(
        f"""
        SELECT
            CAST(FLOOR(DATE_DIFF('day', DATE '2026-09-28', o.ist_date) / 7) AS INTEGER) + 9 AS overall_week,
            u.experiment_group,
            COUNT(*)::BIGINT AS night_orders,
            ROUND(COUNT(*) * 1.0 / 7.0, 2) AS orders_per_night,
            ROUND(AVG(o.cm1), 4) AS cm1_per_order
        FROM read_parquet('{ORDERS_PATH.as_posix()}') o
        JOIN read_parquet('{USER_SUMMARY_PATH.as_posix()}') u
          ON o.customer_id = u.customer_id
        WHERE o.is_night = TRUE AND o.since_launch = TRUE
        GROUP BY 1, 2
        ORDER BY 1, 2 DESC
        """
    ).fetchdf()

    con.close()
    return daily_raw, city_cohort, city_cm1, store_info, arm_weekly


def _dow_factors_from_train(train_s: pd.Series) -> dict[int, float]:
    """Compute normalized day-of-week factors strictly from training series."""
    overall_mean = float(train_s.mean())
    if overall_mean <= 0:
        return {d: 1.0 for d in range(7)}
    dow_means = train_s.groupby(train_s.index.dayofweek).mean()
    factors = {}
    for d in range(7):
        val = float(dow_means.get(d, overall_mean))
        factors[d] = val / overall_mean if overall_mean > 0 else 1.0
    mean_f = float(np.mean(list(factors.values())))
    if mean_f > 0:
        factors = {d: v / mean_f for d, v in factors.items()}
    return factors


def _select_ewma_alpha(train_s: pd.Series, factors: dict[int, float]) -> float:
    """Select EWMA smoothing alpha inside training only via 1-step-ahead deseasonalized MAE."""
    deseason = np.array(
        [
            float(val) / max(factors[dt.dayofweek], 1e-6)
            for dt, val in train_s.items()
        ],
        dtype=np.float64,
    )
    if len(deseason) < 14:
        return 0.2
    best_alpha = EWMA_ALPHAS[0]
    best_mae = float("inf")
    eval_start = max(7, len(deseason) // 2)
    for alpha in EWMA_ALPHAS:
        level = deseason[0]
        errs = []
        for t in range(1, len(deseason)):
            if t >= eval_start:
                pred = level * factors[train_s.index[t].dayofweek]
                errs.append(abs(float(train_s.iloc[t]) - pred))
            level = alpha * deseason[t] + (1.0 - alpha) * level
        mae = float(np.mean(errs)) if errs else float("inf")
        if mae < best_mae:
            best_mae = mae
            best_alpha = alpha
    return best_alpha


def predict_series(
    train_s: pd.Series, test_dates: pd.DatetimeIndex, model_name: str
) -> np.ndarray:
    """Generate deterministic forecasts for test_dates from train_s only (zero leakage)."""
    train_s = train_s.sort_index()
    if model_name == "seasonal_naive_7d":
        last_7 = train_s.iloc[-7:]
        dow_to_val = {dt.dayofweek: float(val) for dt, val in last_7.items()}
        return np.array([dow_to_val[dt.dayofweek] for dt in test_dates], dtype=np.float64)

    if model_name == "dow_mean_all":
        dow_means = train_s.groupby(train_s.index.dayofweek).mean().to_dict()
        fallback = float(train_s.mean())
        return np.array(
            [float(dow_means.get(dt.dayofweek, fallback)) for dt in test_dates],
            dtype=np.float64,
        )

    if model_name == "dow_mean_last_28d":
        recent = train_s.iloc[-28:]
        dow_means = recent.groupby(recent.index.dayofweek).mean().to_dict()
        fallback = float(recent.mean())
        return np.array(
            [float(dow_means.get(dt.dayofweek, fallback)) for dt in test_dates],
            dtype=np.float64,
        )

    if model_name == "level_x_dow_ewma":
        factors = _dow_factors_from_train(train_s)
        alpha = _select_ewma_alpha(train_s, factors)
        deseason = [
            float(val) / max(factors[dt.dayofweek], 1e-6)
            for dt, val in train_s.items()
        ]
        level = deseason[0]
        for val in deseason[1:]:
            level = alpha * val + (1.0 - alpha) * level
        return np.array(
            [max(0.0, level * factors[dt.dayofweek]) for dt in test_dates],
            dtype=np.float64,
        )

    raise ValueError(f"Unknown model_name: {model_name}")


def compute_metrics(actual: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    """Compute daily MAE, RMSE, WAPE (%), Bias (mean pred - actual), and period total error."""
    err = pred - actual
    mae = float(np.mean(np.abs(err)))
    rmse = float(np.sqrt(np.mean(err ** 2)))
    sum_actual = float(np.sum(actual))
    sum_pred = float(np.sum(pred))
    wape = float(np.sum(np.abs(err)) * 100.0 / sum_actual) if sum_actual > 0 else 0.0
    bias = float(np.mean(err))
    period_err = sum_pred - sum_actual
    period_err_pct = (period_err * 100.0 / sum_actual) if sum_actual > 0 else 0.0
    return {
        "mae": mae,
        "rmse": rmse,
        "wape_pct": wape,
        "bias": bias,
        "actual_period_sum": sum_actual,
        "pred_period_sum": sum_pred,
        "period_err_orders": period_err,
        "period_err_pct": period_err_pct,
    }


def run_backtest_for_series(
    wide_city: pd.DataFrame, series_type: str
) -> pd.DataFrame:
    """Run 4 non-overlapping 7d folds + holdout_14d + holdout_28d backtest."""
    folds = [
        ("fold_1_7d", pd.Timestamp("2026-10-25"), pd.Timestamp("2026-10-26"), pd.Timestamp("2026-11-01")),
        ("fold_2_7d", pd.Timestamp("2026-11-01"), pd.Timestamp("2026-11-02"), pd.Timestamp("2026-11-08")),
        ("fold_3_7d", pd.Timestamp("2026-11-08"), pd.Timestamp("2026-11-09"), pd.Timestamp("2026-11-15")),
        ("fold_4_7d", pd.Timestamp("2026-11-15"), pd.Timestamp("2026-11-16"), pd.Timestamp("2026-11-22")),
        ("holdout_14d", pd.Timestamp("2026-11-08"), pd.Timestamp("2026-11-09"), pd.Timestamp("2026-11-22")),
        ("holdout_28d", pd.Timestamp("2026-10-25"), pd.Timestamp("2026-10-26"), pd.Timestamp("2026-11-22")),
    ]

    rows = []
    for fold_name, train_end, test_start, test_end in folds:
        train_df = wide_city.loc[wide_city.index <= train_end]
        test_df = wide_city.loc[(wide_city.index >= test_start) & (wide_city.index <= test_end)]
        test_dates = test_df.index

        for model_name in MODELS:
            bu_pred = np.zeros(len(test_dates), dtype=np.float64)
            bu_actual = np.zeros(len(test_dates), dtype=np.float64)

            for city in CITIES:
                pred = predict_series(train_df[city], test_dates, model_name)
                actual = test_df[city].to_numpy(dtype=np.float64)
                bu_pred += pred
                bu_actual += actual
                m = compute_metrics(actual, pred)
                rows.append(
                    {
                        "series_type": series_type,
                        "fold": fold_name,
                        "train_start": train_df.index.min().strftime("%Y-%m-%d"),
                        "train_end": train_end.strftime("%Y-%m-%d"),
                        "test_start": test_start.strftime("%Y-%m-%d"),
                        "test_end": test_end.strftime("%Y-%m-%d"),
                        "test_days": len(test_dates),
                        "series": city,
                        "model": model_name,
                        **{k: round(v, 4) for k, v in m.items()},
                    }
                )

            m_bu = compute_metrics(bu_actual, bu_pred)
            rows.append(
                {
                    "series_type": series_type,
                    "fold": fold_name,
                    "train_start": train_df.index.min().strftime("%Y-%m-%d"),
                    "train_end": train_end.strftime("%Y-%m-%d"),
                    "test_start": test_start.strftime("%Y-%m-%d"),
                    "test_end": test_end.strftime("%Y-%m-%d"),
                    "test_days": len(test_dates),
                    "series": "Total_BottomUp",
                    "model": model_name,
                    **{k: round(v, 4) for k, v in m_bu.items()},
                }
            )

            total_train = train_df[CITIES].sum(axis=1)
            pred_dir = predict_series(total_train, test_dates, model_name)
            m_dir = compute_metrics(bu_actual, pred_dir)
            rows.append(
                {
                    "series_type": series_type,
                    "fold": fold_name,
                    "train_start": train_df.index.min().strftime("%Y-%m-%d"),
                    "train_end": train_end.strftime("%Y-%m-%d"),
                    "test_start": test_start.strftime("%Y-%m-%d"),
                    "test_end": test_end.strftime("%Y-%m-%d"),
                    "test_days": len(test_dates),
                    "series": "Total_Direct",
                    "model": model_name,
                    **{k: round(v, 4) for k, v in m_dir.items()},
                }
            )

    return pd.DataFrame(rows).sort_values(
        ["series_type", "fold", "series", "model"]
    ).reset_index(drop=True)


def evaluate_selection(primary_bt: pd.DataFrame) -> tuple[str, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Select lowest mean Total_BottomUp WAPE across the 4 non-overlapping 7d folds; check holdouts."""
    r7 = primary_bt[
        primary_bt["fold"].str.startswith("fold_")
        & (primary_bt["series"] == "Total_BottomUp")
    ]
    ranking = (
        r7.groupby("model", as_index=False)
        .agg(
            mean_wape_4x7d=("wape_pct", "mean"),
            mean_mae_4x7d=("mae", "mean"),
            mean_rmse_4x7d=("rmse", "mean"),
            mean_bias_4x7d=("bias", "mean"),
        )
        .sort_values(["mean_wape_4x7d", "mean_mae_4x7d", "model"])
        .reset_index(drop=True)
    )
    winner = str(ranking.iloc[0]["model"])

    h14 = (
        primary_bt[
            (primary_bt["fold"] == "holdout_14d")
            & (primary_bt["series"] == "Total_BottomUp")
        ][["model", "wape_pct", "mae", "rmse", "bias", "period_err_orders", "period_err_pct"]]
        .sort_values(["wape_pct", "mae", "model"])
        .reset_index(drop=True)
    )
    h28 = (
        primary_bt[
            (primary_bt["fold"] == "holdout_28d")
            & (primary_bt["series"] == "Total_BottomUp")
        ][["model", "wape_pct", "mae", "rmse", "bias", "period_err_orders", "period_err_pct"]]
        .sort_values(["wape_pct", "mae", "model"])
        .reset_index(drop=True)
    )
    return winner, ranking, h14, h28


def build_daily_and_summary(
    primary_wide: pd.DataFrame,
    mixed_wide: pd.DataFrame,
    backtest_df: pd.DataFrame,
    winner_model: str,
    city_cm1: pd.DataFrame,
    store_info: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build 28-day daily forecasts and reconciled 4-week CFO summary (primary + mixed sensitivity)."""
    forecast_dates = pd.date_range(FORECAST_START, periods=HORIZON_DAYS, freq="D")

    daily_rows = []
    for series_type, wide_df in [
        ("primary_control_scaled", primary_wide),
        ("mixed_arm_sensitivity", mixed_wide),
    ]:
        city_preds: dict[str, np.ndarray] = {}
        for city in CITIES:
            preds = predict_series(wide_df[city], forecast_dates, winner_model)
            city_preds[city] = preds
            for dt, p in zip(forecast_dates, preds):
                daily_rows.append(
                    {
                        "ist_date": dt.strftime("%Y-%m-%d"),
                        "dow": dt.strftime("%a"),
                        "series_type": series_type,
                        "city": city,
                        "model": winner_model,
                        "forecast_orders": round(p, 2),
                    }
                )
        total_preds = np.sum([city_preds[c] for c in CITIES], axis=0)
        for dt, p in zip(forecast_dates, total_preds):
            daily_rows.append(
                {
                    "ist_date": dt.strftime("%Y-%m-%d"),
                    "dow": dt.strftime("%a"),
                    "series_type": series_type,
                    "city": "Total",
                    "model": f"{winner_model}_bottom_up",
                    "forecast_orders": round(p, 2),
                }
            )

    daily_df = (
        pd.DataFrame(daily_rows)
        .sort_values(["series_type", "ist_date", "city"])
        .reset_index(drop=True)
    )

    cm1_lookup = city_cm1.set_index("city")
    store_lookup = store_info.set_index("city")

    summary_rows = []
    for series_type, cm1_col in [
        ("primary_control_scaled", "control_cm1_per_order"),
        ("mixed_arm_sensitivity", "blended_cm1_per_order"),
    ]:
        city_rows = []
        for city in CITIES:
            sub_daily = daily_df[
                (daily_df["series_type"] == series_type)
                & (daily_df["city"] == city)
            ]
            pts = float(sub_daily["forecast_orders"].sum())
            cm1_rate = float(cm1_lookup.loc[city, cm1_col])
            implied_cm1 = pts * cm1_rate
            stores = int(store_lookup.loc[city, "stores"])
            cost_sn = float(store_lookup.loc[city, "cost_per_store_night"])
            fixed_cost = float(stores * HORIZON_DAYS * cost_sn)
            implied_cm2 = implied_cm1 - fixed_cost

            bt_7d = backtest_df[
                (backtest_df["series_type"] == series_type)
                & (backtest_df["fold"].str.startswith("fold_"))
                & (backtest_df["series"] == city)
                & (backtest_df["model"] == winner_model)
            ]
            bt_28d = backtest_df[
                (backtest_df["series_type"] == series_type)
                & (backtest_df["fold"] == "holdout_28d")
                & (backtest_df["series"] == city)
                & (backtest_df["model"] == winner_model)
            ].iloc[0]

            row = {
                "series_type": series_type,
                "city": city,
                "model": winner_model,
                "horizon_days": HORIZON_DAYS,
                "open_night_stores": stores,
                "fixed_store_cost_inr": round(fixed_cost, 2),
                "forecast_orders_28d": round(pts, 2),
                "cm1_per_order_inr": round(cm1_rate, 4),
                "implied_cm1_inr": round(implied_cm1, 2),
                "implied_cm2_inr": round(implied_cm2, 2),
                "err_7d_folds_min_orders": round(float(bt_7d["period_err_orders"].min()), 2),
                "err_7d_folds_max_orders": round(float(bt_7d["period_err_orders"].max()), 2),
                "err_7d_folds_min_pct": round(float(bt_7d["period_err_pct"].min()), 2),
                "err_7d_folds_max_pct": round(float(bt_7d["period_err_pct"].max()), 2),
                "holdout_28d_err_orders": round(float(bt_28d["period_err_orders"]), 2),
                "holdout_28d_err_pct": round(float(bt_28d["period_err_pct"]), 2),
            }
            city_rows.append(row)
            summary_rows.append(row)

        # Reconcile Total_BottomUp as sum of the 4 city forecasts/CM1/CM2/fixed_cost
        tot_orders = sum(r["forecast_orders_28d"] for r in city_rows)
        tot_cm1 = sum(r["implied_cm1_inr"] for r in city_rows)
        tot_fixed = sum(r["fixed_store_cost_inr"] for r in city_rows)
        tot_cm2 = sum(r["implied_cm2_inr"] for r in city_rows)
        tot_stores = sum(r["open_night_stores"] for r in city_rows)
        eff_cm1_rate = tot_cm1 / tot_orders if tot_orders > 0 else 0.0

        bt_7d_tot = backtest_df[
            (backtest_df["series_type"] == series_type)
            & (backtest_df["fold"].str.startswith("fold_"))
            & (backtest_df["series"] == "Total_BottomUp")
            & (backtest_df["model"] == winner_model)
        ]
        bt_28d_tot = backtest_df[
            (backtest_df["series_type"] == series_type)
            & (backtest_df["fold"] == "holdout_28d")
            & (backtest_df["series"] == "Total_BottomUp")
            & (backtest_df["model"] == winner_model)
        ].iloc[0]

        summary_rows.append(
            {
                "series_type": series_type,
                "city": "Total_BottomUp",
                "model": f"{winner_model}_bottom_up",
                "horizon_days": HORIZON_DAYS,
                "open_night_stores": tot_stores,
                "fixed_store_cost_inr": round(tot_fixed, 2),
                "forecast_orders_28d": round(tot_orders, 2),
                "cm1_per_order_inr": round(eff_cm1_rate, 4),
                "implied_cm1_inr": round(tot_cm1, 2),
                "implied_cm2_inr": round(tot_cm2, 2),
                "err_7d_folds_min_orders": round(float(bt_7d_tot["period_err_orders"].min()), 2),
                "err_7d_folds_max_orders": round(float(bt_7d_tot["period_err_orders"].max()), 2),
                "err_7d_folds_min_pct": round(float(bt_7d_tot["period_err_pct"].min()), 2),
                "err_7d_folds_max_pct": round(float(bt_7d_tot["period_err_pct"].max()), 2),
                "holdout_28d_err_orders": round(float(bt_28d_tot["period_err_orders"]), 2),
                "holdout_28d_err_pct": round(float(bt_28d_tot["period_err_pct"]), 2),
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    return daily_df, summary_df


def sha256_file(path: Path) -> str:
    """Return hex SHA-256 digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    daily_raw, city_cohort, city_cm1, store_info, arm_weekly = load_data()

    print("=== PER-CITY COHORT SCALING RATIOS & NIGHT CM1/ORDER ===")
    diag_city = city_cohort.merge(city_cm1, on="city")
    print(diag_city.round(4).to_string(index=False))
    print(
        "\nVariance trade-off note: Halving the sample to control removes free_delivery "
        "promo/novelty bias, but increases daily count noise."
    )

    print("\n=== WEEK 9-16 ARM CONVERGENCE ===")
    print(arm_weekly.to_string(index=False))

    primary_wide = daily_raw.pivot(
        index="ist_date", columns="city", values="control_scaled_orders"
    ).sort_index()
    mixed_wide = daily_raw.pivot(
        index="ist_date", columns="city", values="mixed_orders"
    ).sort_index()

    primary_bt = run_backtest_for_series(primary_wide, "primary_control_scaled")
    mixed_bt = run_backtest_for_series(mixed_wide, "mixed_arm_sensitivity")
    backtest_df = pd.concat([primary_bt, mixed_bt], ignore_index=True)

    winner_model, ranking_4x7d, h14, h28 = evaluate_selection(primary_bt)

    print("\n=== PRIMARY SERIES: MODEL RANKING ON 4 NON-OVERLAPPING 7-DAY FOLDS (Total_BottomUp) ===")
    print(ranking_4x7d.round(4).to_string(index=False))
    print(f"\nSelected model (lowest mean Total_BottomUp WAPE across 4x7d folds): {winner_model}")

    print("\n=== HORIZON CHECK: holdout_14d (2026-11-09..2026-11-22, Total_BottomUp) ===")
    print(h14.round(4).to_string(index=False))
    h14_best = str(h14.iloc[0]["model"])
    if h14_best != winner_model:
        print(f"NOTE: {h14_best} beat {winner_model} on holdout_14d ({h14.iloc[0]['wape_pct']:.4f}% vs {h14.loc[h14['model']==winner_model, 'wape_pct'].iloc[0]:.4f}%).")

    print("\n=== HORIZON CHECK: holdout_28d (2026-10-26..2026-11-22, n=1, Total_BottomUp) ===")
    print("Note: holdout_28d gives n=1 period, overlaps the 7d/14d folds, and makes dow_mean_all == dow_mean_last_28d.")
    print(h28.round(4).to_string(index=False))
    h28_best = str(h28.iloc[0]["model"])
    if h28_best != winner_model:
        print(f"NOTE: {h28_best} beat {winner_model} on holdout_28d ({h28.iloc[0]['wape_pct']:.4f}% vs {h28.loc[h28['model']==winner_model, 'wape_pct'].iloc[0]:.4f}%).")

    print("\n=== PER-FOLD WINNERS ON PRIMARY SERIES (Total_BottomUp, 4x7d + holdouts) ===")
    tot_primary = primary_bt[primary_bt["series"] == "Total_BottomUp"]
    for fold_name in ["fold_1_7d", "fold_2_7d", "fold_3_7d", "fold_4_7d", "holdout_14d", "holdout_28d"]:
        sub = tot_primary[tot_primary["fold"] == fold_name].sort_values(["wape_pct", "mae"])
        best_m = str(sub.iloc[0]["model"])
        best_w = float(sub.iloc[0]["wape_pct"])
        sel_w = float(sub.loc[sub["model"] == winner_model, "wape_pct"].iloc[0])
        beaten_by = sub[sub["wape_pct"] < sel_w]["model"].tolist()
        beaten_str = ", ".join(beaten_by) if beaten_by else "none (winner best)"
        print(f"  {fold_name}: best={best_m} ({best_w:.4f}%), {winner_model}={sel_w:.4f}%, beaten_by=[{beaten_str}]")

    daily_df, summary_df = build_daily_and_summary(
        primary_wide=primary_wide,
        mixed_wide=mixed_wide,
        backtest_df=backtest_df,
        winner_model=winner_model,
        city_cm1=city_cm1,
        store_info=store_info,
    )

    print("\n=== 4-WEEK CFO PLANNING SUMMARY (2026-11-23 to 2026-12-20, 28 NIGHTS) ===")
    print(
        "Uncertainty note: Sample sizes (n=1 at 28d holdout; n=4 at 7d folds) are too small for an honest 80% "
        "prediction interval; reporting observed 7d min-max fold errors and 28d holdout error directly."
    )
    print(summary_df.to_string(index=False))

    bt_path = PROCESSED_DIR / "forecast_backtest.csv"
    dy_path = PROCESSED_DIR / "forecast_daily.csv"
    sm_path = PROCESSED_DIR / "forecast_summary.csv"

    backtest_df.to_csv(bt_path, index=False, lineterminator="\n")
    daily_df.to_csv(dy_path, index=False, lineterminator="\n")
    summary_df.to_csv(sm_path, index=False, lineterminator="\n")

    print("\n=== OUTPUT SHA-256 HASHES ===")
    for p in [bt_path, dy_path, sm_path]:
        print(f"  {p.name}: {sha256_file(p)}")


if __name__ == "__main__":
    main()
