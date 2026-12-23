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

st.set_page_config(
    page_title="Zippto Night Owl Dashboard",
    layout="wide",
)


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


@st.cache_data
def get_base_data() -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    return load_processed_data()


@st.cache_data
def get_experiment_data() -> dict[str, pd.DataFrame]:
    return load_experiment_tables()


def fmt_pct(val: float | None, decimals: int = 2) -> str:
    if val is None or pd.isna(val):
        return "N/A"
    return f"{val:.{decimals}f}%"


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
    # Header & Static Key Findings Box
    # ------------------------------------------------------------------
    st.title("Zippto Night Owl — Operations & Experiment Dashboard")
    st.caption(
        "How is the 00:00–03:59 IST Night Owl service performing on unit economics, "
        "operational reliability, and the free-delivery experiment?"
    )

    with st.container(border=True):
        st.markdown("**Key findings**")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown(
                "**Since launch (Weeks 9–16), all users:**\n"
                "- **Volume & Reliability:** 1,73,726 delivered orders (29,343 Night / 1,44,383 Day); "
                "Night on-time rate is 80.31% vs. 66.58% Day, with 85.72% Night repeat rate.\n"
                "- **Unit Economics:** Night CM2/order is -₹21.52 (-₹24.36 refund-adjusted) vs. "
                "₹97.17 Day (₹94.88 refund-adjusted); Hyderabad Night CM2/order is -₹52.14."
            )
        with c2:
            st.markdown(
                "**Free delivery experiment (42,000 assigned users, Weeks 9–16):**\n"
                "- **Frequency vs. Conversion:** Night orders/user rose +14.85% (0.7467 Free delivery vs. 0.6501 Control, p < 0.0001), "
                "while Night conversion was flat (+0.35 pp, p = 0.3773) and Night AOV was unchanged (+0.21%, p = 0.7081).\n"
                "- **Margin & Novelty:** Total CM1/user fell -₹7.47 (-2.01%, p = 0.0204; covariate-adjusted -₹7.11, p = 0.0071), "
                "and weekly order lift decayed from +36.57% in Week 1 to -0.03% in Week 8."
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
            night_k, day_k = kpis["night"], kpis["day"]

            st.subheader("Night vs. Day Performance")
            col_n, col_d = st.columns(2)
            with col_n:
                st.markdown(f"#### Night (00:00–03:59 IST)")
                m1, m2, m3 = st.columns(3)
                m1.metric("Delivered Orders", format_indian_number(night_k["orders"], 0))
                m2.metric("Gross Sales Value", format_inr(night_k["gross_gmv"], 0))
                m3.metric("Net Sales Value", format_inr(night_k["net_gmv"], 0))

                m4, m5, m6 = st.columns(3)
                m4.metric("Average Order Value", format_inr(night_k["aov"], 2))
                m5.metric("CM1 / Order", format_inr(night_k["cm1_per_order"], 2))
                m6.metric(
                    "CM2 / Order",
                    format_inr(night_k["cm2_per_order"], 2),
                    help=(
                        "Literal cost-sheet CM2. Refund-adjusted sensitivity: "
                        f"{format_inr(night_k['cm2_adj_refund_per_order'], 2)} / order."
                    ),
                )

                m7, m8 = st.columns(2)
                m7.metric("On-Time Rate (<= Promised)", fmt_pct(night_k["on_time_pct"]))
                m8.metric("Night Repeat Rate (>=2 Orders)", fmt_pct(night_k["repeat_rate_pct"]))

            with col_d:
                st.markdown("#### Day (04:00–23:59 IST)")
                m1, m2, m3 = st.columns(3)
                m1.metric("Delivered Orders", format_indian_number(day_k["orders"], 0))
                m2.metric("Gross Sales Value", format_inr(day_k["gross_gmv"], 0))
                m3.metric("Net Sales Value", format_inr(day_k["net_gmv"], 0))

                m4, m5, m6 = st.columns(3)
                m4.metric("Average Order Value", format_inr(day_k["aov"], 2))
                m5.metric("CM1 / Order", format_inr(day_k["cm1_per_order"], 2))
                m6.metric(
                    "CM2 / Order",
                    format_inr(day_k["cm2_per_order"], 2),
                    help=(
                        "Literal cost-sheet CM2. Refund-adjusted sensitivity: "
                        f"{format_inr(day_k['cm2_adj_refund_per_order'], 2)} / order."
                    ),
                )

                m7, m8 = st.columns(2)
                m7.metric("On-Time Rate (<= Promised)", fmt_pct(day_k["on_time_pct"]))
                m8.metric("Night Repeat Rate (>=2 Orders)", "N/A")

            st.subheader("Weekly Trends")
            weekly_df = compute_weekly_trends(filtered)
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
            wf_cols = st.columns(2)
            for idx_b, (b_label, b_key, b_color) in enumerate([
                ("Night (00:00–03:59 IST)", "night", NIGHT_COLOR),
                ("Day (04:00–23:59 IST)", "day", DAY_COLOR),
            ]):
                bk = kpis[b_key]
                with wf_cols[idx_b]:
                    if bk["orders"] == 0:
                        st.info(f"No {b_label} orders in current selection.")
                    else:
                        n_ord = bk["orders"]
                        nr_po = bk["net_revenue"] / n_ord
                        rc_po = -bk["rider_cost"] / n_ord
                        pk_po = -bk["packaging_cost"] / n_ord
                        cm1_po = bk["cm1_per_order"]
                        sc_po = -bk["store_cost"] / n_ord
                        cm2_po = bk["cm2_per_order"]
                        fig_wf = go.Figure(go.Waterfall(
                            orientation="v",
                            measure=["absolute", "relative", "relative", "total", "relative", "total"],
                            x=["Net Revenue", "Rider Cost", "Packaging (₹7)", "CM1", "Night Store Cost", "CM2"],
                            y=[nr_po, rc_po, pk_po, 0, sc_po, 0],
                            text=[
                                format_inr(nr_po, 2),
                                format_inr(rc_po, 2),
                                format_inr(pk_po, 2),
                                format_inr(cm1_po, 2),
                                format_inr(sc_po, 2),
                                format_inr(cm2_po, 2),
                            ],
                            textposition="outside",
                            increasing={"marker": {"color": b_color}},
                            decreasing={"marker": {"color": "#B91C1C"}},
                            totals={"marker": {"color": "#374151"}},
                        ))
                        fig_wf.update_layout(
                            title=f"{b_label} Unit Economics Waterfall (INR / Order)",
                            yaxis_title="INR per Order",
                            showlegend=False,
                        )
                        st.plotly_chart(fig_wf, width="stretch")

            st.subheader("Margin by City and Hour Band")
            city_band_df = compute_city_band_summary(filtered)
            if not city_band_df.empty:
                fig_cb = px.bar(
                    city_band_df,
                    x="city",
                    y="cm2_per_order",
                    color="hour_band",
                    barmode="group",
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
                    hover_data={"orders": ":,", "cm1_per_order": ":.2f", "cm2_adj_per_order": ":.2f"},
                )
                fig_cb.add_hline(y=0, line_dash="dash", line_color="#6B7280")
                st.plotly_chart(fig_cb, width="stretch")

                cb_disp = pd.DataFrame({
                    "City": city_band_df["city"],
                    "Hour Band": city_band_df["hour_band"],
                    "Orders": city_band_df["orders"].map(lambda x: format_indian_number(x, 0)),
                    "AOV": city_band_df["aov"].map(lambda x: format_inr(x, 2)),
                    "CM1 / Order": city_band_df["cm1_per_order"].map(lambda x: format_inr(x, 2)),
                    "Store Cost": city_band_df["store_cost"].map(lambda x: format_inr(x, 0)),
                    "CM2 / Order": city_band_df["cm2_per_order"].map(lambda x: format_inr(x, 2)),
                    "CM2 / Order (Refund-Adj)": city_band_df["cm2_adj_per_order"].map(lambda x: format_inr(x, 2)),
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

            store_df = compute_store_summary(filtered)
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
                "Net Sales Value": store_df["net_gmv"].map(lambda x: format_inr(x, 0)),
                "AOV": store_df["aov"].map(lambda x: format_inr(x, 2)),
                "CM1 / Order": store_df["cm1_per_order"].map(lambda x: format_inr(x, 2)),
                "Night Store Cost": store_df["store_cost"].map(lambda x: format_inr(x, 0)),
                "CM2 / Order": store_df["cm2_per_order"].map(lambda x: format_inr(x, 2)),
                "On-Time %": store_df["on_time_pct"].map(lambda x: fmt_pct(x)),
            })
            st.dataframe(store_disp, width="stretch", hide_index=True)

            st.markdown("**Order Rows Preview**")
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
                "Gross Sales Value": ord_sub["gmv"].map(lambda x: format_inr(x, 2)),
                "Delivery Fee": ord_sub["delivery_fee"].map(lambda x: format_inr(x, 2)),
                "CM1": ord_sub["cm1"].map(lambda x: format_inr(x, 2)),
                "CM2": ord_sub["cm2"].map(lambda x: format_inr(x, 2)),
                "Delivered (min)": ord_sub["delivered_minutes"],
                "Promised (min)": ord_sub["promised_minutes"],
            })
            st.dataframe(ord_disp, width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # Tab 4: Experiment
    # ------------------------------------------------------------------
    with tab_exp:
        st.info(
            "Experiment results below are computed over all **42,000 assigned users** from saved Stage C outputs. "
            "**Sidebar filters do NOT change these experiment tests.**"
        )

        st.subheader("Primary & Secondary Outcomes (Post-Launch: Weeks 9–16)")
        met_df = exp_tables["metrics"].copy()
        met_disp = pd.DataFrame({
            "Tier": met_df["tier"],
            "Metric": met_df["metric"],
            "Free delivery": met_df["free_delivery"].map(lambda x: f"{x:,.4f}"),
            "Control": met_df["control"].map(lambda x: f"{x:,.4f}"),
            "Difference (Free delivery - Control)": met_df["abs_diff"].map(lambda x: f"{x:+,.4f}"),
            "95% CI (Difference)": met_df["diff_ci_95"],
            "Relative Lift (%)": met_df["lift_pct"].map(lambda x: f"{x:+.2f}%"),
            "95% CI (Lift %)": met_df["lift_ci_95_pct"],
            "p-value": met_df["p_value"].map(format_p),
        })
        st.dataframe(met_disp, width="stretch", hide_index=True)

        st.subheader("Weekly Novelty Effect (Post-Launch Weeks 1–8)")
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
        fig_nov.update_layout(
            title="Weekly Treatment Lift (%) Across Post-Launch Weeks 1–8",
            xaxis_title="Post-Launch Week (1 = Overall Week 9)",
            yaxis_title="Relative Lift (%)",
            hovermode="x unified",
        )
        st.plotly_chart(fig_nov, width="stretch")
        nov_disp = pd.DataFrame({
            "Post-Launch Week": nov_df["week_num"],
            "Overall Week": nov_df["overall_week"],
            "Date Range": nov_df["week_range"],
            "Night Orders / User (Free delivery)": nov_df["orders_trt"].map(lambda x: f"{x:.4f}"),
            "Night Orders / User (Control)": nov_df["orders_ctrl"].map(lambda x: f"{x:.4f}"),
            "Orders / User Diff": nov_df["orders_diff"].map(lambda x: f"{x:+.4f}"),
            "95% CI (Orders / User Diff)": nov_df["orders_diff_ci"],
            "Orders / User Lift (%)": nov_df["orders_lift_pct"].map(lambda x: f"{x:+.2f}%"),
            "95% CI (Orders / User Lift %)": nov_df["orders_lift_ci"],
            "Orders / User p-value": nov_df["orders_p"].map(format_p),
            "Night Conversion (Free delivery, %)": nov_df["conv_trt_pct"].map(lambda x: f"{x:.2f}%"),
            "Night Conversion (Control, %)": nov_df["conv_ctrl_pct"].map(lambda x: f"{x:.2f}%"),
            "Conversion Diff (pp)": nov_df["conv_diff_pp"].map(lambda x: f"{x:+.2f}"),
            "95% CI (Conversion Diff, pp)": nov_df["conv_diff_ci_pp"],
            "Conversion Lift (%)": nov_df["conv_lift_pct"].map(lambda x: f"{x:+.2f}%"),
            "95% CI (Conversion Lift %)": nov_df["conv_lift_ci"],
            "Conversion p-value": nov_df["conv_p"].map(format_p),
        })
        st.dataframe(nov_disp, width="stretch", hide_index=True)

        col_b, col_c = st.columns(2)
        with col_b:
            st.subheader("Pre-Launch Balance")
            bal_raw = exp_tables["balance"].copy()
            bal_disp = pd.DataFrame({
                "Baseline Check": bal_raw["Check"],
                "Free delivery": bal_raw["free_delivery"],
                "Control": bal_raw["control"],
                "Difference (Free delivery - Control)": bal_raw["Diff (T - C)"],
                "Statistical Test": bal_raw["Test"],
                "p-value": bal_raw["p_value"].map(format_p),
            })
            st.dataframe(bal_disp, width="stretch", hide_index=True)
        with col_c:
            st.subheader("Treatment Compliance Check")
            comp_raw = exp_tables["compliance"].copy()
            comp_disp = pd.DataFrame({
                "Experiment Group": comp_raw["experiment_group"].map(format_group),
                "Period": comp_raw["period"],
                "Hour Band": comp_raw["hour_band"].replace({"Day (06-23h)": "Day (04:00–23:59 IST)"}),
                "Delivered Orders": comp_raw["delivered_orders"].map(lambda x: format_indian_number(x, 0)),
                "Average Delivery Fee (INR)": comp_raw["avg_delivery_fee"].map(lambda x: format_inr(x, 2)),
                "Zero-Fee Orders": comp_raw["zero_fee_orders"].map(lambda x: format_indian_number(x, 0)),
                "Zero-Fee Share (%)": comp_raw["pct_zero_fee"].map(lambda x: f"{x:.2f}%"),
            })
            st.dataframe(comp_disp, width="stretch", hide_index=True)
            st.caption(
                "Note: Day is defined as 04:00–23:59 IST; 0 delivered orders were placed between 04:00 and 05:59 IST "
                "(observed Day orders fall in 06:00–23:59 IST)."
            )

        st.subheader("Stage C Sensitivity Analyses")
        s1, s2 = st.columns(2)
        with s1:
            st.markdown("**Covariate-Adjusted Primary Outcomes**")
            reg_raw = exp_tables["reg_adj"].copy()
            reg_disp = pd.DataFrame({
                "Metric": reg_raw["metric"],
                "Unadjusted Difference": reg_raw["unadj_diff"].map(lambda x: f"{x:+.4f}"),
                "Adjusted Difference": reg_raw["adj_diff"].map(lambda x: f"{x:+.4f}"),
                "Robust Standard Error": reg_raw["robust_se"].map(lambda x: f"{x:.4f}"),
                "95% CI (Adjusted)": reg_raw["adj_ci_95"],
                "Adjusted p-value": reg_raw["adj_p_value"].map(format_p),
                "Standard Error Method": reg_raw["se_method"],
            })
            st.dataframe(reg_disp, width="stretch", hide_index=True)
        with s2:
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

        st.markdown("**Total CM1 per User Difference by Week & Weeks 1–4 vs. Weeks 5–8**")
        cm1_raw = exp_tables["cm1_weekly"].copy()
        cm1_disp = pd.DataFrame({
            "Period": cm1_raw["period"],
            "Free delivery (INR)": cm1_raw["free_delivery"].map(lambda x: format_inr(x, 2)),
            "Control (INR)": cm1_raw["control"].map(lambda x: format_inr(x, 2)),
            "Difference (INR)": cm1_raw["abs_diff"].map(lambda x: format_inr(x, 2)),
            "95% CI (Difference)": cm1_raw["diff_ci_95"],
            "p-value": cm1_raw["p_value"].map(format_p),
        })
        st.dataframe(cm1_disp, width="stretch", hide_index=True)

    # ------------------------------------------------------------------
    # Methodology Expander
    # ------------------------------------------------------------------
    with st.expander("How these are calculated"):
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
            "(at default Weeks 9–16: **-₹24.36** Night / **₹94.88** Day vs. primary **-₹21.52** Night / **₹97.17** Day).\n"
            "- **Night Store-Night Spine:** ₹2,300 per night-enabled store per night across 16 night-enabled stores "
            "for 56 post-launch nights (Weeks 9–16, 896 store-nights total). Applied only to Night orders; ₹0 pre-launch (Weeks 1–8).\n"
            "- **Refund Attribution:** Refunded rows inherit the city, timestamp, hour band, and launch flag of their original delivered order."
        )


if __name__ == "__main__":
    main()
