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

    import app as dashboard_app

    formatted_metrics = dashboard_app.format_exp_metrics_table(exp_tables["metrics"])
    cm1_disp = formatted_metrics.loc[
        formatted_metrics["Metric"] == "Total CM1 / user (Night + Day, INR)"
    ].iloc[0]
    diff_col = f"Difference (Free delivery {dashboard_app.MINUS} Control)"
    assert cm1_disp[diff_col] == f"{dashboard_app.MINUS}₹7.47"
    assert not cm1_disp["Free delivery"].startswith("+")
    assert not cm1_disp["Control"].startswith("+")


def test_app_compiles_and_no_raw_reads() -> None:
    app_path = BASE_DIR / "app.py"
    metrics_path = BASE_DIR / "src" / "dashboard_metrics.py"
    py_compile.compile(str(app_path), doraise=True)
    py_compile.compile(str(metrics_path), doraise=True)

    for p in (app_path, metrics_path):
        txt = p.read_text(encoding="utf-8")
        assert "data/raw" not in txt, f"{p.name} must not reference data/raw"
        assert "data\\raw" not in txt, f"{p.name} must not reference data\\raw"


def _run_qa(query: str, *, dq_df=None, sidebar_cities=None):
    import app as dashboard_app

    orders, store_nights, exp_groups = load_processed_data()
    exp_tables = load_experiment_tables()
    exp_users = dashboard_app.get_exp_user_summary()
    forecast_tables = dashboard_app.get_forecast_tables()
    if dq_df is None:
        dq_df = dashboard_app.get_data_quality_table()
    return dashboard_app.run_ask_the_data_query(
        query,
        orders_df=orders,
        store_nights_df=store_nights,
        exp_groups=exp_groups,
        exp_tables=exp_tables,
        exp_users=exp_users,
        forecast_tables=forecast_tables,
        dq_df=dq_df,
        sidebar_cities=sidebar_cities,
    )


def test_ask_the_data_routing_and_aliases() -> None:
    import app as dashboard_app

    assert dashboard_app.extract_city_from_query("What is on-time % in Gurgaon?") == "Gurugram"
    assert dashboard_app.extract_city_from_query("Refund rate in Bangalore") == "Bengaluru"
    assert dashboard_app.extract_city_from_query("Night share in blr") == "Bengaluru"
    assert dashboard_app.extract_city_from_query("Orders in Bombay") == "Mumbai"
    assert dashboard_app.extract_city_from_query("CM2 in hyd") == "Hyderabad"
    assert dashboard_app.extract_city_from_query("What is the on-time %?") is None

    expected_routes = {
        "How many delivered orders are there after cleaning (all 16 weeks)?": "total_delivered_orders",
        "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.": "net_gmv_city",
        "What share of orders since launch are night orders (%)?": "night_share",
        "What is the average order value (GMV) of night orders and of day orders since launch?": "aov",
        "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?": "on_time",
        "What is the contribution margin per order for night and for day orders since launch?": "unit_economics",
        "Which city has the most negative contribution margin per night order?": "city_night_cm2",
        "What is the night repeat rate: of customers with >= 1 night order since launch, what % placed >= 2?": "night_repeat_rate",
        "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?": "refund_rate",
        "How many duplicate order rows did you remove?": "duplicates",
        "How many raw rows have timestamps stamped in UTC?": "utc_timestamps",
        "Experiment: night orders per assigned user (free_delivery vs control) since launch & % lift": "experiment_verdict",
        "Show weekly novelty decay across post-launch weeks": "novelty_decay",
        "Did free delivery cannibalize Day orders?": "cannibalization",
        "What is the 4-week Night demand forecast and implied CM2?": "forecast",
        "Show the data quality summary": "data_quality",
    }
    for prompt, expected_key in expected_routes.items():
        assert dashboard_app.match_qa_intent(prompt) == expected_key, f"Failed routing for: {prompt}"

    assert dashboard_app.match_qa_intent("What is the weather in Tokyo?") is None
    assert _run_qa("Who won the cricket match?") is None


def test_ask_the_data_official_answers_reconcile() -> None:
    import pandas as pd

    answers_text = (BASE_DIR / "reports" / "answers.md").read_text(encoding="utf-8")
    assert "316,981" in answers_text

    # Q1: Total delivered orders
    r1 = _run_qa("How many delivered orders are there after cleaning (all 16 weeks)?")
    assert r1 is not None and "3,16,981" in r1["answer"]

    # Q2: Net GMV by city
    r2 = _run_qa("What is the net GMV (GMV minus refunds) by city since launch?")
    assert r2 is not None
    assert list(r2["table"]["City"]) == ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    assert "3,21,23,771.74" in r2["answer"]

    # Q3: Night share
    r3 = _run_qa("What share of orders since launch are night orders (%)?")
    assert r3 is not None and "16.8904%" in r3["answer"]

    # Q4: AOV
    r4 = _run_qa("What is the average order value (GMV) of night orders and of day orders since launch?")
    assert r4 is not None and "475.08" in r4["answer"] and "575.30" in r4["answer"]

    # Q5: On-time %
    r5 = _run_qa("What is the on-time % for night and day orders since launch?")
    assert r5 is not None and "80.3122%" in r5["answer"] and "66.5840%" in r5["answer"]

    # Q6: Unit economics & store cost from store_nights.parquet
    r6 = _run_qa("What is the Night vs. Day unit economics and CM2 per order?")
    assert r6 is not None
    assert "21.52" in r6["answer"] and "24.36" in r6["answer"]
    assert "97.17" in r6["answer"] and "94.88" in r6["answer"]
    assert "20,60,800" in r6["answer"]

    # Q7: City with most negative Night CM2/order
    r7 = _run_qa("Which city has the most negative contribution margin per night order?")
    assert r7 is not None and "Hyderabad" in r7["answer"] and "52.14" in r7["answer"]

    # Q8: Night repeat rate
    r8 = _run_qa("What is the night repeat rate?")
    assert r8 is not None and "85.7159%" in r8["answer"]

    # Q9: Refund rate
    r9 = _run_qa("What is the refund rate for night and day orders?")
    assert r9 is not None and "2.7188%" in r9["answer"] and "1.8104%" in r9["answer"]

    # Q10 & Q11: Duplicates & UTC from data_quality_report.csv + unavailable fallback
    r10 = _run_qa("How many duplicate order rows did you remove?")
    assert r10 is not None and "3,702" in r10["answer"]
    r11 = _run_qa("How many raw rows have timestamps stamped in UTC?")
    assert r11 is not None and "1,02,224" in r11["answer"]

    empty_dq = pd.DataFrame(columns=["metric", "value", "description"])
    r10_missing = _run_qa("How many duplicate order rows did you remove?", dq_df=empty_dq)
    assert r10_missing is not None and "unavailable" in r10_missing["answer"].lower()

    # Q12 & Holm-adjusted p-value from experiment_sensitivity_multiplicity.csv
    r12 = _run_qa("What is the experiment verdict and Holm-adjusted p-value?")
    assert r12 is not None
    assert "0.746706" in r12["answer"] and "0.650129" in r12["answer"] and "14.8550%" in r12["answer"]
    assert "−₹7.47" in r12["answer"]
    mult_df = load_experiment_tables()["multiplicity"]
    cm1_holm = float(mult_df.loc[mult_df["metric"] == "Total CM1 / user (Night + Day, INR)", "holm_p"].iloc[0])
    assert f"{cm1_holm:.4f}" in r12["answer"]


def test_ask_the_data_forecast_reconciles() -> None:
    import app as dashboard_app

    sum_df, _ = dashboard_app.get_forecast_tables()
    prim_tot = sum_df[
        (sum_df["series_type"] == "primary_control_scaled") & (sum_df["city"] == "Total_BottomUp")
    ].iloc[0]
    sens_tot = sum_df[
        (sum_df["series_type"] == "mixed_arm_sensitivity") & (sum_df["city"] == "Total_BottomUp")
    ].iloc[0]

    r_fc = _run_qa("What is the 4-week Night demand forecast and implied CM2?")
    assert r_fc is not None
    assert dashboard_app.format_indian_number(prim_tot["forecast_orders_28d"], 2) in r_fc["answer"]
    assert dashboard_app.fmt_inr_disp(prim_tot["implied_cm2_inr"], 2) in r_fc["answer"]
    assert dashboard_app.format_indian_number(sens_tot["forecast_orders_28d"], 2) in r_fc["answer"]
    assert dashboard_app.fmt_inr_disp(sens_tot["implied_cm2_inr"], 2) in r_fc["answer"]
    assert dashboard_app.fmt_signed_pct(prim_tot["holdout_28d_err_pct"], 2) in r_fc["answer"]


def test_ask_the_data_no_duckdb_import() -> None:
    app_txt = (BASE_DIR / "app.py").read_text(encoding="utf-8")
    assert "import duckdb" not in app_txt
    assert "from duckdb" not in app_txt


def test_app_smoke_apptest() -> None:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(BASE_DIR / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert at.session_state["ask_chat_history"] == []
    assert len(at.chat_message) == 1
    assert "Example topics" in at.chat_message[0].markdown[0].value

    # Submit an official brief question via st.chat_input (produces a chart)
    forecast_q = "What is the 4-week Night demand forecast and implied CM2?"
    at.chat_input(key="ask_chat_input").set_value(forecast_q).run()
    assert not at.exception
    assert len(at.session_state["ask_chat_history"]) == 1
    assert len(at.chat_message) == 2

    # Ask the exact same chart-producing question a second time (no duplicate element ID)
    at.chat_input(key="ask_chat_input").set_value(forecast_q).run()
    assert not at.exception
    assert len(at.session_state["ask_chat_history"]) == 2
    assert len(at.chat_message) == 4

    # Submit a city-alias question via st.chat_input
    at.chat_input(key="ask_chat_input").set_value("What is the on-time % in Gurgaon?").run()
    assert not at.exception
    assert len(at.session_state["ask_chat_history"]) == 3
    assert "Gurugram" in at.session_state["ask_chat_history"][-1]["answer"]

    # Click a starter-question button
    at.button(key="ask_starter_0").click().run()
    assert not at.exception
    assert len(at.session_state["ask_chat_history"]) == 4

    # Submit an unsupported question for fallback handling
    at.chat_input(key="ask_chat_input").set_value("Who won the cricket match?").run()
    assert not at.exception
    assert len(at.session_state["ask_chat_history"]) == 5
    assert at.session_state["ask_chat_history"][-1]["supported"] is False

    # Clear chat history and verify welcome bubble returns
    at.button(key="ask_clear_btn").click().run()
    assert not at.exception
    assert at.session_state["ask_chat_history"] == []
    assert len(at.chat_message) == 1
    assert "Example topics" in at.chat_message[0].markdown[0].value


if __name__ == "__main__":
    test_default_filters_match_answers_md()
    test_empty_filter_handling()
    test_allocated_cost_branch_triggers()
    test_indian_formatting_and_experiment_tables()
    test_app_compiles_and_no_raw_reads()
    print("All Stage D dashboard tests passed.")
