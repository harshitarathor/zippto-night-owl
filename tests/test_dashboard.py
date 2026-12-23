"""Tests for Stage D dashboard metrics, filtering, formatting, and deployment safety."""

from __future__ import annotations

import py_compile
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.dashboard_metrics import (
    apply_filters,
    compute_city_band_summary,
    compute_city_night_hour_summary,
    compute_kpis,
    compute_store_summary,
    compute_weekly_trends,
    format_indian_number,
    format_inr,
    load_experiment_tables,
    load_processed_data,
)


def test_default_filters_match_answers_md() -> None:
    orders, store_nights, exp_groups = load_processed_data()
    filtered = apply_filters(
        orders,
        store_nights,
        week_range=(9, 16),
        all_experiment_groups=exp_groups,
    )
    assert not filtered.use_allocated_store_cost

    kpis = compute_kpis(filtered)
    assert kpis["total"]["orders"] == 173_726
    assert kpis["night"]["orders"] == 29_343
    assert kpis["day"]["orders"] == 144_383

    assert abs(kpis["night"]["aov"] - 475.08) < 0.01
    assert abs(kpis["day"]["aov"] - 575.30) < 0.01
    assert abs(kpis["night"]["on_time_pct"] - 80.31) < 0.01
    assert abs(kpis["day"]["on_time_pct"] - 66.58) < 0.01
    assert abs(kpis["night"]["cm2_per_order"] - (-21.52)) < 0.01
    assert abs(kpis["day"]["cm2_per_order"] - 97.17) < 0.01
    assert abs(kpis["night"]["cm2_adj_refund_per_order"] - (-24.36)) < 0.01
    assert abs(kpis["day"]["cm2_adj_refund_per_order"] - 94.88) < 0.01
    assert abs(kpis["night"]["repeat_rate_pct"] - 85.72) < 0.01

    city_band = compute_city_band_summary(filtered)
    hyd_night = city_band[(city_band["city"] == "Hyderabad") & (city_band["hour_band"] == "Night")]
    assert len(hyd_night) == 1
    assert abs(float(hyd_night["cm2_per_order"].iloc[0]) - (-52.14)) < 0.01


def test_empty_filter_handling() -> None:
    orders, store_nights, exp_groups = load_processed_data()
    # Weeks 1-8 + Night-only produces 0 orders since Night Owl launched in Week 9
    filtered = apply_filters(
        orders,
        store_nights,
        hour_band="Night",
        week_range=(1, 8),
        all_experiment_groups=exp_groups,
    )
    assert filtered.orders.empty
    kpis = compute_kpis(filtered)
    assert kpis["night"]["orders"] == 0
    assert kpis["night"]["aov"] is None
    assert kpis["night"]["repeat_rate_pct"] is None
    assert format_inr(kpis["night"]["cm2_per_order"]) == "N/A"
    assert compute_weekly_trends(filtered).empty
    assert compute_city_band_summary(filtered).empty
    assert compute_city_night_hour_summary(filtered).empty
    assert compute_store_summary(filtered).empty


def test_allocated_cost_branch_triggers() -> None:
    orders, store_nights, exp_groups = load_processed_data()

    # Narrowing experiment_group triggers allocated store cost
    f_exp = apply_filters(
        orders,
        store_nights,
        experiment_groups=["free_delivery"],
        all_experiment_groups=exp_groups,
    )
    assert f_exp.use_allocated_store_cost
    assert f_exp.is_exp_narrowed
    k_exp = compute_kpis(f_exp)
    assert k_exp["night"]["orders"] > 0

    # Narrowing night_hours triggers allocated store cost
    f_hr = apply_filters(
        orders,
        store_nights,
        night_hours=[0, 1],
        all_experiment_groups=exp_groups,
    )
    assert f_hr.use_allocated_store_cost
    assert f_hr.is_night_hour_narrowed


def test_indian_formatting_and_experiment_tables() -> None:
    assert format_indian_number(173726, 0) == "1,73,726"
    assert format_inr(-21.52, 2) == "-₹21.52"
    assert format_inr(97.17, 2) == "₹97.17"
    assert format_inr(None) == "N/A"

    exp_tables = load_experiment_tables()
    assert len(exp_tables["metrics"]) == 16
    assert len(exp_tables["novelty"]) == 8
    assert len(exp_tables["reg_adj"]) == 4


def test_app_compiles_and_no_raw_reads() -> None:
    app_path = BASE_DIR / "app.py"
    metrics_path = BASE_DIR / "src" / "dashboard_metrics.py"
    py_compile.compile(str(app_path), doraise=True)
    py_compile.compile(str(metrics_path), doraise=True)

    for p in (app_path, metrics_path):
        txt = p.read_text(encoding="utf-8")
        assert "data/raw" not in txt, f"{p.name} must not reference data/raw"
        assert "data\\raw" not in txt, f"{p.name} must not reference data\\raw"


if __name__ == "__main__":
    test_default_filters_match_answers_md()
    test_empty_filter_handling()
    test_allocated_cost_branch_triggers()
    test_indian_formatting_and_experiment_tables()
    test_app_compiles_and_no_raw_reads()
    print("All Stage D dashboard tests passed.")
