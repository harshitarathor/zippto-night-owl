"""Zippto Night Owl — Operations & Experiment Dashboard (Stage D).

Reads strictly from data/processed/ via src/dashboard_metrics.py.
"""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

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

NIGHT_COLOR = "#1F3A5F"
DAY_COLOR = "#D97706"
BAND_COLORS = {"Night": NIGHT_COLOR, "Day": DAY_COLOR}
GROUP_LABELS = {"free_delivery": "Free delivery", "control": "Control"}
MINUS = "\u2212"

st.set_page_config(
    page_title="Zippto Night Owl Dashboard",
    layout="wide",
)


def to_unicode_minus(text: str) -> str:
    """Replace ASCII hyphen-minus before digits or ₹ with non-breaking Unicode minus."""
    return text.replace("-₹", f"{MINUS}₹").replace("-", MINUS) if text.startswith("-") else text


def fmt_inr_disp(val: float | int | None, decimals: int = 2) -> str:
    return to_unicode_minus(format_inr(val, decimals))


def fmt_signed_inr(val: float | int | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if num > 0:
        return f"+{format_inr(num, decimals)}"
    if num < 0:
        return f"{MINUS}{format_inr(abs(num), decimals)}"
    return format_inr(0.0, decimals)


def fmt_signed_indian(val: float | int | None, decimals: int = 0) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if num > 0:
        return f"+{format_indian_number(num, decimals)}"
    if num < 0:
        return f"{MINUS}{format_indian_number(abs(num), decimals)}"
    return format_indian_number(0, decimals)


def fmt_pct(val: float | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if num < 0:
        return f"{MINUS}{abs(num):.{decimals}f}%"
    return f"{num:.{decimals}f}%"


def fmt_signed_pct(val: float | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if abs(num) < 0.5 * (10 ** -decimals):
        return f"{0.0:.{decimals}f}%"
    if num > 0:
        return f"+{num:.{decimals}f}%"
    return f"{MINUS}{abs(num):.{decimals}f}%"


def fmt_pp_diff(val: float | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if num < 0:
        return f"{MINUS}{abs(num):.{decimals}f} pp"
    return f"+{num:.{decimals}f} pp"


def fmt_zero_norm(val: float | int | None, decimals: int = 4, signed: bool = False) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    num = float(val)
    if abs(num) < 0.5 * (10 ** -decimals):
        return f"{0.0:,.{decimals}f}"
    if signed:
        return f"+{num:,.{decimals}f}" if num > 0 else f"{MINUS}{abs(num):,.{decimals}f}"
    return f"{num:,.{decimals}f}" if num >= 0 else f"{MINUS}{abs(num):,.{decimals}f}"


def format_group(val: object) -> str:
    if pd.isna(val):
        return "—"
    s = str(val)
    return GROUP_LABELS.get(s, s)


def format_p(val: object) -> str:
    if pd.isna(val):
        return "—"
    if isinstance(val, str):
        s = val.strip()
        try:
            num = float(s)
        except ValueError:
            return s
    else:
        num = float(val)
    if num < 1e-4:
        return "< 0.0001"
    return f"{num:.4f}"


def format_bool(val: object) -> str:
    if pd.isna(val):
        return "—"
    if isinstance(val, str):
        low = val.strip().lower()
        if low == "true":
            return "Yes"
        if low == "false":
            return "No"
        return val
    return "Yes" if bool(val) else "No"


def _fmt_week_list(weeks: list[int]) -> str:
    label = "Week" if len(weeks) == 1 else "Weeks"
    return f"{label} {', '.join(str(w) for w in weeks)}"


def format_weekly_trends_headline(weekly_df: pd.DataFrame) -> str:
    """Summarize filtered Night CM2/order sign across weeks from weekly trends data."""
    if weekly_df is None or weekly_df.empty:
        return "**There are no Night orders in the current filter.**"

    night_rows = weekly_df[
        (weekly_df["hour_band"] == "Night")
        & (weekly_df["orders"] > 0)
        & (weekly_df["cm2_per_order"].notna())
    ].sort_values("week")

    if night_rows.empty:
        return "**There are no Night orders in the current filter.**"

    neg_weeks = [
        int(w) for w, c in zip(night_rows["week"], night_rows["cm2_per_order"]) if float(c) < 0
    ]
    non_neg_weeks = [
        int(w) for w, c in zip(night_rows["week"], night_rows["cm2_per_order"]) if float(c) >= 0
    ]
    n_weeks = len(neg_weeks) + len(non_neg_weeks)

    if not non_neg_weeks:
        if n_weeks == 1:
            return f"**Night CM2/order was negative in the single filtered week (Week {neg_weeks[0]}).**"
        return f"**Night CM2/order was negative in all {n_weeks} filtered weeks.**"

    if not neg_weeks:
        if n_weeks == 1:
            return f"**Night CM2/order was non-negative in the single filtered week (Week {non_neg_weeks[0]}).**"
        return f"**Night CM2/order was non-negative in all {n_weeks} filtered weeks.**"

    return (
        f"**Night CM2/order was negative in {_fmt_week_list(neg_weeks)} "
        f"and non-negative in {_fmt_week_list(non_neg_weeks)}.**"
    )


def format_exp_metrics_table(df: pd.DataFrame) -> pd.DataFrame:
    """Format experiment outcome rows with metric-appropriate units and p-value next to diff."""
    rows = []
    for _, r in df.iterrows():
        metric = str(r["metric"])
        trt = float(r["free_delivery"])
        ctrl = float(r["control"])
        diff = float(r["abs_diff"])

        if "INR" in metric:
            trt_s = fmt_inr_disp(trt, 2)
            ctrl_s = fmt_inr_disp(ctrl, 2)
            diff_s = fmt_signed_inr(diff, 2)
        elif "(%)" in metric:
            trt_s = fmt_pct(trt, 2)
            ctrl_s = fmt_pct(ctrl, 2)
            diff_s = fmt_pp_diff(diff, 2)
        else:
            trt_s = fmt_zero_norm(trt, 4, signed=False)
            ctrl_s = fmt_zero_norm(ctrl, 4, signed=False)
            diff_s = fmt_zero_norm(diff, 4, signed=True)

        rows.append({
            "Metric": metric,
            "Free delivery": trt_s,
            "Control": ctrl_s,
            f"Difference (Free delivery {MINUS} Control)": diff_s,
            "p-value": format_p(r["p_value"]),
            "95% CI (Difference)": r["diff_ci_95"],
            "Relative Lift (%)": fmt_signed_pct(r["lift_pct"], 2),
            "95% CI (Lift %)": r["lift_ci_95_pct"],
        })
    return pd.DataFrame(rows)


@st.cache_data
def get_base_data() -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    return load_processed_data()


@st.cache_data
def get_experiment_data() -> dict[str, pd.DataFrame]:
    return load_experiment_tables()


def main() -> None:
    orders_df, store_nights_df, exp_groups = get_base_data()
    exp_tables = get_experiment_data()
    all_cities = sorted(orders_df["city"].unique().tolist())

    # Initialize session state for sidebar filters
    defaults = {
        "flt_cities": all_cities,
        "flt_hour_band": "All",
        "flt_night_hours": [0, 1, 2, 3],
        "flt_weeks": (9, 16),
        "flt_exp_groups": exp_groups,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

    def reset_filters() -> None:
        for k, v in defaults.items():
            st.session_state[k] = v

    # ------------------------------------------------------------------
    # Sidebar Filters
    # ------------------------------------------------------------------
    st.sidebar.header("Filters")
    sel_cities = st.sidebar.multiselect(
        "City",
        options=all_cities,
        key="flt_cities",
    )
    sel_hour_band = st.sidebar.selectbox(
        "Hour band",
        options=["All", "Night", "Day"],
        key="flt_hour_band",
    )
    sel_night_hours = st.sidebar.multiselect(
        "Night hour (IST 00:00–03:59)",
        options=[0, 1, 2, 3],
        key="flt_night_hours",
        help="Applies only to Night orders (00:00–03:59 IST).",
    )
    sel_weeks = st.sidebar.slider(
        "Week (1–8 pre-launch, 9–16 since launch)",
        min_value=1,
        max_value=16,
        key="flt_weeks",
    )
    sel_exp_groups = st.sidebar.multiselect(
        "Experiment group",
        options=exp_groups,
        key="flt_exp_groups",
        format_func=format_group,
    )
    st.sidebar.button("Reset filters", on_click=reset_filters, width="stretch")

    filtered = apply_filters(
        orders_df,
        store_nights_df,
        cities=sel_cities,
        hour_band=sel_hour_band,
        night_hours=sel_night_hours,
        week_range=sel_weeks,
        experiment_groups=sel_exp_groups,
        all_experiment_groups=exp_groups,
    )

    # ------------------------------------------------------------------
    # Header & Executive Verdict Strip
    # ------------------------------------------------------------------
    st.title("Zippto Night Owl — Operations & Experiment Dashboard")
    st.caption(
        "00:00–03:59 IST Night Owl performance across unit economics, operational reliability, "
        "and the free-delivery experiment."
    )

    with st.container(border=True):
        st.markdown(
            f"**Executive Verdict (full-experiment & overall Weeks 9–16 results; unaffected by sidebar filters):** "
            f"Night delivery is loss-making at **{MINUS}₹21.52/order**, and blanket free night delivery "
            f"changed Total CM1/user by **{MINUS}₹7.11** covariate-adjusted (`p = 0.0071`) and "
            f"**{MINUS}₹7.47** unadjusted (`p = 0.0204`, Holm `p = 0.0611`, not significant at 0.05 after Holm correction), "
            f"with demand lift fading from **+36.57%** in post-launch Week 1 to **{MINUS}0.03%** in post-launch Week 8.\n\n"
            f"- **Operations (Weeks 9–16, all users):** 1,73,726 delivered orders (29,343 Night / 1,44,383 Day); "
            f"Night on-time rate 80.31% vs. 66.58% Day, 85.72% Night repeat rate, Hyderabad Night CM2/order {MINUS}₹52.14.\n"
            f"- **Experiment (42,000 users, Post-Launch Weeks 1–8 = Overall Weeks 9–16):** Night orders/user "
            f"+14.85% (`p < 0.0001`), conversion & AOV flat (`p = 0.3773` / `0.7081`), "
            f"Total CM1/user {MINUS}₹7.47 unadjusted (`p = 0.0204`, Holm `p = 0.0611`, not significant at 0.05 after Holm correction) "
            f"and {MINUS}₹7.11 covariate-adjusted (`p = 0.0071`)."
        )

    if filtered.use_allocated_store_cost:
        reasons = []
        if filtered.is_exp_narrowed:
            reasons.append(
                "experiment group is narrowed (allocated store cost depends on pooled treatment + control volume)"
            )
        if filtered.is_night_hour_narrowed:
            reasons.append("night hour is narrowed (allocated proportionally across selected night hours)")
        st.warning(
            "Night store cost is using **order-level allocated cost** because "
            + " and ".join(reasons)
            + ". Default totals (All experiment groups and All night hours) use exact nightly store-night costs."
        )

    tab_overview, tab_ue, tab_drill, tab_exp = st.tabs(
        ["Overview", "Unit economics", "Drill-down", "Experiment"]
    )

    # ------------------------------------------------------------------
    # Tab 1: Overview
    # ------------------------------------------------------------------
    with tab_overview:
        if filtered.orders.empty:
            st.info("No delivered orders match the current sidebar filters. Try widening your selection or clicking Reset filters.")
        else:
            kpis = compute_kpis(filtered)
            night_k, day_k, total_k = kpis["night"], kpis["day"], kpis["total"]

            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Total Delivered Orders", format_indian_number(total_k["orders"], 0))
            k2.metric("Night CM2 / Order", fmt_inr_disp(night_k["cm2_per_order"], 2))
            k3.metric("Day CM2 / Order", fmt_inr_disp(day_k["cm2_per_order"], 2))
            k4.metric("Night On-Time Rate", fmt_pct(night_k["on_time_pct"]))

            st.subheader("Night vs. Day Performance")
            both_have_orders = (night_k["orders"] > 0) and (day_k["orders"] > 0)
            perf_rows = [
                {
                    "Metric": "Delivered Orders",
                    "Night (00:00–03:59 IST)": format_indian_number(night_k["orders"], 0) if night_k["orders"] > 0 else "N/A",
                    "Day (04:00–23:59 IST)": format_indian_number(day_k["orders"], 0) if day_k["orders"] > 0 else "N/A",
                    f"Difference (Night {MINUS} Day)": fmt_signed_indian(int(night_k["orders"]) - int(day_k["orders"]), 0) if both_have_orders else "N/A",
                },
                {
                    "Metric": "Gross Sales Value",
                    "Night (00:00–03:59 IST)": fmt_inr_disp(night_k["gross_gmv"], 0) if night_k["orders"] > 0 else "N/A",
                    "Day (04:00–23:59 IST)": fmt_inr_disp(day_k["gross_gmv"], 0) if day_k["orders"] > 0 else "N/A",
                    f"Difference (Night {MINUS} Day)": fmt_signed_inr(float(night_k["gross_gmv"]) - float(day_k["gross_gmv"]), 0) if both_have_orders else "N/A",
                },
                {
                    "Metric": "Net Sales Value",
                    "Night (00:00–03:59 IST)": fmt_inr_disp(night_k["net_gmv"], 0) if night_k["orders"] > 0 else "N/A",
                    "Day (04:00–23:59 IST)": fmt_inr_disp(day_k["net_gmv"], 0) if day_k["orders"] > 0 else "N/A",
                    f"Difference (Night {MINUS} Day)": fmt_signed_inr(float(night_k["net_gmv"]) - float(day_k["net_gmv"]), 0) if both_have_orders else "N/A",
                },
                {
                    "Metric": "Average Order Value",
                    "Night (00:00–03:59 IST)": fmt_inr_disp(night_k["aov"], 2),
                    "Day (04:00–23:59 IST)": fmt_inr_disp(day_k["aov"], 2),
                    f"Difference (Night {MINUS} Day)": fmt_signed_inr(float(night_k["aov"]) - float(day_k["aov"]), 2) if (night_k["aov"] is not None and day_k["aov"] is not None) else "N/A",
                },
                {
                    "Metric": "CM1 / Order",
                    "Night (00:00–03:59 IST)": fmt_inr_disp(night_k["cm1_per_order"], 2),
                    "Day (04:00–23:59 IST)": fmt_inr_disp(day_k["cm1_per_order"], 2),
                    f"Difference (Night {MINUS} Day)": fmt_signed_inr(float(night_k["cm1_per_order"]) - float(day_k["cm1_per_order"]), 2) if (night_k["cm1_per_order"] is not None and day_k["cm1_per_order"] is not None) else "N/A",
                },
                {
                    "Metric": "CM2 / Order",
                    "Night (00:00–03:59 IST)": fmt_inr_disp(night_k["cm2_per_order"], 2),
                    "Day (04:00–23:59 IST)": fmt_inr_disp(day_k["cm2_per_order"], 2),
                    f"Difference (Night {MINUS} Day)": fmt_signed_inr(float(night_k["cm2_per_order"]) - float(day_k["cm2_per_order"]), 2) if (night_k["cm2_per_order"] is not None and day_k["cm2_per_order"] is not None) else "N/A",
                },
                {
                    "Metric": "On-Time Rate (≤ Promised)",
                    "Night (00:00–03:59 IST)": fmt_pct(night_k["on_time_pct"]),
                    "Day (04:00–23:59 IST)": fmt_pct(day_k["on_time_pct"]),
                    f"Difference (Night {MINUS} Day)": fmt_pp_diff(float(night_k["on_time_pct"]) - float(day_k["on_time_pct"]), 2) if (night_k["on_time_pct"] is not None and day_k["on_time_pct"] is not None) else "N/A",
                },
                {
                    "Metric": "Night Repeat Rate (≥2 Orders)",
                    "Night (00:00–03:59 IST)": fmt_pct(night_k["repeat_rate_pct"]),
                    "Day (04:00–23:59 IST)": "N/A",
                    f"Difference (Night {MINUS} Day)": "N/A",
                },
            ]
            st.dataframe(pd.DataFrame(perf_rows), width="stretch", hide_index=True)
            st.caption(
                f"Refund-adjusted CM2 / Order sensitivity: Night {fmt_inr_disp(night_k['cm2_adj_refund_per_order'], 2)} | "
                f"Day {fmt_inr_disp(day_k['cm2_adj_refund_per_order'], 2)} (deducts 22% of refunded GMV)."
            )

            st.subheader("Weekly Trends")
            weekly_df = compute_weekly_trends(filtered)
            st.markdown(format_weekly_trends_headline(weekly_df))
            if not weekly_df.empty:
                c_left, c_right = st.columns(2)
                with c_left:
                    fig_ord = px.line(
                        weekly_df,
                        x="week",
                        y="orders",
                        color="hour_band",
                        color_discrete_map=BAND_COLORS,
                        markers=True,
                        title="Weekly Delivered Orders by Hour Band",
                        labels={"week": "Week (1–8 Pre-Launch, 9–16 Since Launch)", "orders": "Delivered Orders", "hour_band": "Hour Band"},
                    )
                    fig_ord.update_xaxes(dtick=1)
                    fig_ord.update_yaxes(rangemode="tozero")
                    fig_ord.update_layout(hovermode="x unified")
                    st.plotly_chart(fig_ord, width="stretch")

                with c_right:
                    fig_cm2 = px.line(
                        weekly_df,
                        x="week",
                        y="cm2_per_order",
                        color="hour_band",
                        color_discrete_map=BAND_COLORS,
                        markers=True,
                        title="Weekly CM2 per Order (INR) by Hour Band",
                        labels={"week": "Week (1–8 Pre-Launch, 9–16 Since Launch)", "cm2_per_order": "CM2 / Order (INR)", "hour_band": "Hour Band"},
                    )
                    fig_cm2.update_xaxes(dtick=1)
                    fig_cm2.add_hline(y=0, line_dash="dash", line_color="#6B7280")
                    fig_cm2.update_layout(hovermode="x unified")
                    st.plotly_chart(fig_cm2, width="stretch")

                fig_ot = px.line(
                    weekly_df,
                    x="week",
                    y="on_time_pct",
                    color="hour_band",
                    color_discrete_map=BAND_COLORS,
                    markers=True,
                    title="Weekly On-Time Delivery Rate (%) by Hour Band",
                    labels={"week": "Week (1–8 Pre-Launch, 9–16 Since Launch)", "on_time_pct": "On-Time Rate (%)", "hour_band": "Hour Band"},
                )
                fig_ot.update_xaxes(dtick=1)
                fig_ot.update_layout(hovermode="x unified", yaxis_range=[0, 100])
                st.plotly_chart(fig_ot, width="stretch")

    # ------------------------------------------------------------------
    # Tab 2: Unit economics
    # ------------------------------------------------------------------
    with tab_ue:
        if filtered.orders.empty:
            st.info("No delivered orders match the current sidebar filters.")
        else:
            kpis = compute_kpis(filtered)
            st.subheader("CM1 vs. CM2 Decomposition (Per-Order Average, INR)")

            wf_specs = []
            y_points = [0.0]
            for b_label, b_key, b_color in [
                ("Night (00:00–03:59 IST)", "night", NIGHT_COLOR),
                ("Day (04:00–23:59 IST)", "day", DAY_COLOR),
            ]:
                bk = kpis[b_key]
                if bk["orders"] == 0:
                    wf_specs.append((b_label, b_color, None))
                else:
                    n_ord = bk["orders"]
                    nr_po = bk["net_revenue"] / n_ord
                    rc_po = -bk["rider_cost"] / n_ord
                    pk_po = -bk["packaging_cost"] / n_ord
                    cm1_po = bk["cm1_per_order"]
                    sc_po = -bk["store_cost"] / n_ord
                    cm2_po = bk["cm2_per_order"]
                    y_points.extend([nr_po, nr_po + rc_po, cm1_po, cm2_po])
                    wf_specs.append((b_label, b_color, (nr_po, rc_po, pk_po, cm1_po, sc_po, cm2_po)))

            y_min, y_max = min(y_points), max(y_points)
            y_span = max(y_max - y_min, 10.0)
            y_pad = 0.16 * y_span
            shared_y_range = [y_min - y_pad, y_max + y_pad]

            wf_cols = st.columns(2)
            for idx_b, (b_label, b_color, vals) in enumerate(wf_specs):
                with wf_cols[idx_b]:
                    if vals is None:
                        st.info(f"No {b_label} orders in current selection.")
                    else:
                        nr_po, rc_po, pk_po, cm1_po, sc_po, cm2_po = vals
                        fig_wf = go.Figure(go.Waterfall(
                            orientation="v",
                            measure=["absolute", "relative", "relative", "total", "relative", "total"],
                            x=["Net Revenue", "Rider Cost", "Packaging (₹7)", "CM1", "Night Store Cost", "CM2"],
                            y=[nr_po, rc_po, pk_po, 0, sc_po, 0],
                            text=[
                                fmt_inr_disp(nr_po, 2),
                                fmt_inr_disp(rc_po, 2),
                                fmt_inr_disp(pk_po, 2),
                                fmt_inr_disp(cm1_po, 2),
                                fmt_inr_disp(sc_po, 2),
                                fmt_inr_disp(cm2_po, 2),
                            ],
                            textposition="outside",
                            textfont={"color": "#1F2937"},
                            increasing={"marker": {"color": b_color}},
                            decreasing={"marker": {"color": "#B91C1C"}},
                            totals={"marker": {"color": "#374151"}},
                        ))
                        fig_wf.update_layout(
                            title=f"{b_label} Unit Economics Waterfall (INR / Order)",
                            yaxis_title="INR per Order",
                            yaxis_range=shared_y_range,
                            showlegend=False,
                        )
                        st.plotly_chart(fig_wf, width="stretch")

            st.markdown(
                "**Takeaway:** Even before fixed Night store costs, Night CM1/order trails Day because lower "
                "AOV and free-delivery subsidies compress Net Revenue while per-order rider and packaging costs stay nearly flat."
            )

            st.subheader("Margin by City and Hour Band")
            city_band_df = compute_city_band_summary(filtered)
            if not city_band_df.empty:
                cb_plot_df = city_band_df.copy()
                cb_plot_df["cm2_label"] = cb_plot_df["cm2_per_order"].map(lambda x: fmt_inr_disp(x, 2))
                fig_cb = px.bar(
                    cb_plot_df,
                    x="city",
                    y="cm2_per_order",
                    color="hour_band",
                    barmode="group",
                    text="cm2_label",
                    color_discrete_map=BAND_COLORS,
                    title="CM2 per Order (INR) by City and Hour Band",
                    labels={
                        "city": "City",
                        "cm2_per_order": "CM2 / Order (INR)",
                        "hour_band": "Hour Band",
                        "orders": "Orders",
                        "cm1_per_order": "CM1 / Order (INR)",
                        "cm2_adj_per_order": "CM2 / Order (Refund-Adj, INR)",
                    },
                    hover_data={"orders": ":,", "cm1_per_order": ":.2f", "cm2_adj_per_order": ":.2f", "cm2_label": False},
                )
                fig_cb.update_traces(textposition="outside", textfont_color="#1F2937", cliponaxis=False)
                fig_cb.add_hline(y=0, line_dash="dash", line_color="#6B7280")
                st.plotly_chart(fig_cb, width="stretch")

                cb_disp = pd.DataFrame({
                    "City": city_band_df["city"],
                    "Hour Band": city_band_df["hour_band"],
                    "Orders": city_band_df["orders"].map(lambda x: format_indian_number(x, 0)),
                    "AOV": city_band_df["aov"].map(lambda x: fmt_inr_disp(x, 2)),
                    "CM1 / Order": city_band_df["cm1_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
                    "Night Store Cost (Total)": city_band_df["store_cost"].map(lambda x: fmt_inr_disp(x, 0)),
                    "CM2 / Order": city_band_df["cm2_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
                    "CM2 / Order (Refund-Adj)": city_band_df["cm2_adj_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
                })
                st.dataframe(cb_disp, width="stretch", hide_index=True)

            st.subheader("City × Night Hour (00:00–03:59 IST) — Hyderabad Highlight")
            cnh_df = compute_city_night_hour_summary(filtered)
            if cnh_df.empty:
                st.info("No Night orders in the current selection to display by night hour.")
            else:
                city_colors = {
                    "Hyderabad": "#B91C1C",
                    "Bengaluru": NIGHT_COLOR,
                    "Mumbai": "#4B5563",
                    "Gurugram": "#0F766E",
                }
                fig_cnh = px.line(
                    cnh_df,
                    x="ist_hour",
                    y="cm2_per_order",
                    color="city",
                    color_discrete_map=city_colors,
                    markers=True,
                    title="Night CM2 per Order (INR) by City and Hour (Hyderabad Highlighted)",
                    labels={
                        "ist_hour": "IST Hour (0 = 00:00–00:59)",
                        "cm2_per_order": "CM2 / Order (INR)",
                        "city": "City",
                        "orders": "Orders",
                        "cm1_per_order": "CM1 / Order (INR)",
                    },
                    hover_data={"orders": ":,", "cm1_per_order": ":.2f"},
                )
                fig_cnh.update_xaxes(dtick=1)
                fig_cnh.add_hline(y=0, line_dash="dash", line_color="#6B7280")
                st.plotly_chart(fig_cnh, width="stretch")
                st.markdown(
                    "**Takeaway:** Night margins are nearly flat across hours 0–3, showing that low order "
                    "volume per store — not late hours — drives Hyderabad and Gurugram losses."
                )

    # ------------------------------------------------------------------
    # Tab 3: Drill-down
    # ------------------------------------------------------------------
    with tab_drill:
        if filtered.orders.empty:
            st.info("No delivered orders match the current sidebar filters.")
        else:
            st.subheader("City -> Store Summary -> Order Rows")
            avail_cities = sorted(filtered.orders["city"].unique().tolist())
            drill_city = st.selectbox("Select City for Drill-Down", options=["All"] + avail_cities)

            store_df = compute_store_summary(filtered).sort_values("store_id", ascending=True).reset_index(drop=True)
            ord_preview = filtered.orders
            if drill_city != "All":
                store_df = store_df[store_df["city"] == drill_city]
                ord_preview = ord_preview[ord_preview["city"] == drill_city]

            st.markdown("**Store Summary**")
            store_disp = pd.DataFrame({
                "City": store_df["city"],
                "Store": store_df["store_id"],
                "Total Orders": store_df["orders"].map(lambda x: format_indian_number(x, 0)),
                "Night Orders": store_df["night_orders"].map(lambda x: format_indian_number(x, 0)),
                "Net Sales Value": store_df["net_gmv"].map(lambda x: fmt_inr_disp(x, 0)),
                "AOV": store_df["aov"].map(lambda x: fmt_inr_disp(x, 2)),
                "CM1 / Order": store_df["cm1_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
                "Night Store Cost (Total)": store_df["store_cost"].map(lambda x: fmt_inr_disp(x, 0)),
                "CM2 / Order": store_df["cm2_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
                "On-Time %": store_df["on_time_pct"].map(lambda x: fmt_pct(x)),
            })
            st.dataframe(store_disp, width="stretch", hide_index=True)
            st.caption("Note: CM1 / Order and CM2 / Order in this store table are blended across Day + Night orders.")

            with st.expander("View raw order rows (50 / 100 / 200)", expanded=False):
                row_limit = st.selectbox("Maximum rows to display", options=[50, 100, 200], index=1)
                ord_sub = ord_preview.sort_values("created_at_ist", ascending=False).head(row_limit)
                ord_disp = pd.DataFrame({
                    "Order ID": ord_sub["order_id"],
                    "Date (IST)": ord_sub["ist_date"].astype(str),
                    "Hour (IST)": ord_sub["ist_hour"],
                    "Hour Band": ord_sub["is_night"].map({True: "Night", False: "Day"}),
                    "City": ord_sub["city"],
                    "Store": ord_sub["store_id"],
                    "Experiment Group": ord_sub["experiment_group"].map(format_group),
                    "Gross Sales Value": ord_sub["gmv"].map(lambda x: fmt_inr_disp(x, 2)),
                    "Delivery Fee": ord_sub["delivery_fee"].map(lambda x: fmt_inr_disp(x, 2)),
                    "CM1": ord_sub["cm1"].map(lambda x: fmt_inr_disp(x, 2)),
                    "CM2": ord_sub["cm2"].map(lambda x: fmt_inr_disp(x, 2)),
                    "Delivered (min)": ord_sub["delivered_minutes"],
                    "Promised (min)": ord_sub["promised_minutes"],
                })
                st.dataframe(ord_disp, width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # Tab 4: Experiment
    # ------------------------------------------------------------------
    with tab_exp:
        st.info(
            "Computed over all **42,000 assigned users** from saved experiment results (sidebar filters do not alter these tests)."
        )

        v1, v2, v3 = st.columns(3)
        with v1:
            with st.container(border=True):
                st.markdown("**More orders from same users**\n\n+14.85% (`p < 0.0001`)")
        with v2:
            with st.container(border=True):
                st.markdown("**Flat conversion & AOV**\n\n`p = 0.3773` / `0.7081`")
        with v3:
            with st.container(border=True):
                st.markdown("**Lower margin & hype faded**\n\n−₹7.47 raw / −₹7.11 adj; +36.57% → −0.03%")

        met_df = exp_tables["metrics"].copy()
        primary_df = met_df[met_df["tier"] == "Primary"]
        secondary_df = met_df[met_df["tier"] != "Primary"]

        st.subheader("Primary Outcomes (Post-Launch Weeks 1–8 = Overall Weeks 9–16)")
        st.dataframe(format_exp_metrics_table(primary_df), width="stretch", hide_index=True)

        st.subheader("Weekly Treatment Lift (%) — Post-Launch Weeks 1–8")
        nov_df = exp_tables["novelty"].copy()
        fig_nov = go.Figure()
        fig_nov.add_trace(go.Scatter(
            x=nov_df["week_num"],
            y=nov_df["orders_lift_pct"],
            mode="lines+markers",
            name="Night Orders / User Lift (%)",
            line={"color": NIGHT_COLOR, "width": 2.5},
        ))
        fig_nov.add_trace(go.Scatter(
            x=nov_df["week_num"],
            y=nov_df["conv_lift_pct"],
            mode="lines+markers",
            name="Night Conversion Lift (%)",
            line={"color": DAY_COLOR, "width": 2.5},
        ))
        fig_nov.add_hline(y=0, line_dash="dash", line_color="#6B7280")
        fig_nov.update_xaxes(dtick=1)
        fig_nov.update_layout(
            title="Weekly Treatment Lift (%) Across Post-Launch Weeks 1–8",
            xaxis_title="Post-Launch Week (1 = Overall Week 9)",
            yaxis_title="Relative Lift (%)",
            hovermode="x unified",
        )
        st.plotly_chart(fig_nov, width="stretch")
        st.markdown(
            "**Takeaway:** Treatment lift spiked at launch (+36.57% orders/user in Week 1) but decayed steadily "
            "to zero by Week 8 (−0.03%), indicating a temporary novelty effect."
        )

        with st.expander("Secondary outcomes (12 metrics)", expanded=False):
            st.dataframe(format_exp_metrics_table(secondary_df), width="stretch", hide_index=True)

        with st.expander("Weekly novelty data table (post-launch Weeks 1–8 = overall Weeks 9–16)", expanded=False):
            nov_disp = pd.DataFrame({
                "Post-Launch Week": nov_df["week_num"],
                "Overall Week": nov_df["overall_week"],
                "Date Range": nov_df["week_range"],
                "Night Orders / User (Free delivery)": nov_df["orders_trt"].map(lambda x: fmt_zero_norm(x, 4, signed=False)),
                "Night Orders / User (Control)": nov_df["orders_ctrl"].map(lambda x: fmt_zero_norm(x, 4, signed=False)),
                "Orders / User Diff": nov_df["orders_diff"].map(lambda x: fmt_zero_norm(x, 4, signed=True)),
                "95% CI (Orders / User Diff)": nov_df["orders_diff_ci"],
                "Orders / User Lift (%)": nov_df["orders_lift_pct"].map(lambda x: fmt_signed_pct(x, 2)),
                "95% CI (Orders / User Lift %)": nov_df["orders_lift_ci"],
                "Orders / User p-value": nov_df["orders_p"].map(format_p),
                "Night Conversion (Free delivery, %)": nov_df["conv_trt_pct"].map(lambda x: fmt_pct(x, 2)),
                "Night Conversion (Control, %)": nov_df["conv_ctrl_pct"].map(lambda x: fmt_pct(x, 2)),
                "Conversion Diff (pp)": nov_df["conv_diff_pp"].map(lambda x: fmt_pp_diff(x, 2)),
                "95% CI (Conversion Diff, pp)": nov_df["conv_diff_ci_pp"],
                "Conversion Lift (%)": nov_df["conv_lift_pct"].map(lambda x: fmt_signed_pct(x, 2)),
                "95% CI (Conversion Lift %)": nov_df["conv_lift_ci"],
                "Conversion p-value": nov_df["conv_p"].map(format_p),
            })
            st.dataframe(nov_disp, width="stretch", hide_index=True)

        with st.expander("Data checks: Pre-launch balance & Treatment compliance", expanded=False):
            st.markdown("**Pre-Launch Balance**")
            bal_raw = exp_tables["balance"].copy()
            bal_disp = pd.DataFrame({
                "Baseline Check": bal_raw["Check"],
                "Free delivery": bal_raw["free_delivery"],
                "Control": bal_raw["control"],
                f"Difference (Free delivery {MINUS} Control)": bal_raw["Diff (T - C)"],
                "Statistical Test": bal_raw["Test"],
                "p-value": bal_raw["p_value"].map(format_p),
            })
            st.dataframe(bal_disp, width="stretch", hide_index=True)

            st.markdown("**Treatment Compliance Check**")
            comp_raw = exp_tables["compliance"].copy()
            comp_disp = pd.DataFrame({
                "Experiment Group": comp_raw["experiment_group"].map(format_group),
                "Period": comp_raw["period"],
                "Hour Band": comp_raw["hour_band"].replace({
                    "Day (06-23h)": "Day (04:00–23:59 IST)",
                    "Night (00-03h)": "Night (00:00–03:59 IST)",
                }),
                "Delivered Orders": comp_raw["delivered_orders"].map(lambda x: format_indian_number(x, 0)),
                "Average Delivery Fee (INR)": comp_raw["avg_delivery_fee"].map(lambda x: fmt_inr_disp(x, 2)),
                "Zero-Fee Orders": comp_raw["zero_fee_orders"].map(lambda x: format_indian_number(x, 0)),
                "Zero-Fee Share (%)": comp_raw["pct_zero_fee"].map(lambda x: fmt_pct(x, 2)),
            })
            st.dataframe(comp_disp, width="stretch", hide_index=True)
            st.caption(
                "Note: Day is defined as 04:00–23:59 IST; 0 delivered orders were placed between 04:00 and 05:59 IST "
                "(observed Day orders fall in 06:00–23:59 IST)."
            )

        with st.expander("Sensitivity checks: Regression-adjusted, Multiplicity & Weekly CM1", expanded=False):
            st.markdown("**Covariate-Adjusted Primary Outcomes (Sensitivity analyses)**")
            reg_raw = exp_tables["reg_adj"].copy()
            reg_disp = pd.DataFrame({
                "Metric": reg_raw["metric"],
                "Unadjusted Difference": reg_raw["unadj_diff"].map(lambda x: fmt_zero_norm(x, 4, signed=True)),
                "Adjusted Difference": reg_raw["adj_diff"].map(lambda x: fmt_zero_norm(x, 4, signed=True)),
                "Robust Standard Error": reg_raw["robust_se"].map(lambda x: fmt_zero_norm(x, 4, signed=False)),
                "95% CI (Adjusted)": reg_raw["adj_ci_95"],
                "Adjusted p-value": reg_raw["adj_p_value"].map(format_p),
                "Standard Error Method": reg_raw["se_method"],
            })
            st.dataframe(reg_disp, width="stretch", hide_index=True)

            st.markdown("**Multiplicity Adjustment (Bonferroni & Holm, m = 4)**")
            mult_raw = exp_tables["multiplicity"].copy()
            mult_disp = pd.DataFrame({
                "Metric": mult_raw["metric"],
                "Unadjusted p-value": mult_raw["raw_p"].map(format_p),
                "Bonferroni p-value": mult_raw["bonferroni_p"].map(format_p),
                "Holm p-value": mult_raw["holm_p"].map(format_p),
                "Significant at 5% (Holm)": mult_raw["sig_at_0_05_holm"].map(format_bool),
            })
            st.dataframe(mult_disp, width="stretch", hide_index=True)

            st.markdown("**Total CM1 per User Difference by Week (Post-Launch Weeks 1–8 = Overall Weeks 9–16)**")
            cm1_raw = exp_tables["cm1_weekly"].copy()
            cm1_disp = pd.DataFrame({
                "Period": cm1_raw["period"],
                "Free delivery (INR)": cm1_raw["free_delivery"].map(lambda x: fmt_inr_disp(x, 2)),
                "Control (INR)": cm1_raw["control"].map(lambda x: fmt_inr_disp(x, 2)),
                "Difference (INR)": cm1_raw["abs_diff"].map(lambda x: fmt_signed_inr(x, 2)),
                "95% CI (Difference)": cm1_raw["diff_ci_95"],
                "p-value": cm1_raw["p_value"].map(format_p),
            })
            st.dataframe(cm1_disp, width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # Methodology Expander
    # ------------------------------------------------------------------
    with st.expander("How these are calculated", expanded=False):
        st.markdown(
            "- **Net Sales Value vs. Net Revenue:** Net Sales Value (Tab 1) is GMV minus refunds, with discounts not deducted; "
            "Net Revenue (Tab 2) is Zippto's own take, 22% of (GMV − discount) plus delivery fee, before costs (refunds are not deducted from Net Revenue).\n"
            "- **IST Timezone & Hour Bands:** Raw UTC timestamps from legacy POS are converted to IST (`+05:30`), "
            "and app timestamps are parsed directly as IST. **Night** orders are `00:00–03:59 IST` (`ist_hour` 0–3); "
            "**Day** orders are `04:00–23:59 IST` (`0` delivered orders were placed between `04:00` and `05:59 IST`, "
            "so observed Day orders fall in `06:00–23:59 IST`).\n"
            "- **On-Time Delivery Rule:** An order is on time when `delivered_minutes <= promised_minutes`.\n"
            "- **Unit Economics Formulas:**\n"
            "  - Net Revenue = `0.22 × (Gross Sales Value - Discount) + Delivery Fee`\n"
            "  - CM1 = `Net Revenue - Rider Cost - Packaging Cost (₹7/order)`\n"
            "  - CM2 = `CM1 - Night Store Cost`\n"
            "  - **Refund-Adjusted CM2 Sensitivity:** `CM2 - 0.22 × Refunded Gross Sales Value` "
            "(at default Weeks 9–16: **−₹24.36** Night / **₹94.88** Day vs. primary **−₹21.52** Night / **₹97.17** Day).\n"
            "- **Night Store-Night Spine:** ₹2,300 per night-enabled store per night across 16 night-enabled stores "
            "for 56 post-launch nights (Weeks 9–16, 896 store-nights total). Applied only to Night orders; ₹0 pre-launch (Weeks 1–8).\n"
            "- **Refund Attribution:** Refunded rows inherit the city, timestamp, hour band, and launch flag of their original delivered order."
        )


if __name__ == "__main__":
    main()
