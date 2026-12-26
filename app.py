"""Zippto Night Owl — Operations & Experiment Dashboard (Stage D).

Reads strictly from data/processed/ via src/dashboard_metrics.py.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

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
            diff_s = _fmt_qa_signed_inr(diff, 2)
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


BASE_DIR = Path(__file__).resolve().parent
PROCESSED_DIR = BASE_DIR / "data" / "processed"
DQ_REPORT_PATH = BASE_DIR / "reports" / "data_quality_report.csv"


@st.cache_data
def get_forecast_tables() -> tuple[pd.DataFrame, pd.DataFrame]:
    summary_df = pd.read_csv(PROCESSED_DIR / "forecast_summary.csv")
    daily_df = pd.read_csv(PROCESSED_DIR / "forecast_daily.csv")
    return summary_df, daily_df


@st.cache_data
def get_data_quality_table() -> pd.DataFrame:
    if not DQ_REPORT_PATH.exists():
        return pd.DataFrame(columns=["metric", "value", "description"])
    return pd.read_csv(DQ_REPORT_PATH)


@st.cache_data
def get_exp_user_summary() -> pd.DataFrame:
    return pd.read_parquet(
        PROCESSED_DIR / "experiment_user_summary.parquet",
        columns=["customer_id", "experiment_group", "post_night_orders"],
    )


# ----------------------------------------------------------------------
# Bonus 3: Deterministic "Ask the Data" Q&A Engine (pandas/pyarrow only)
# ----------------------------------------------------------------------
CITY_ALIASES: dict[str, str] = {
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

STARTER_QUESTIONS: list[str] = [
    "How many delivered orders are there after cleaning (all 16 weeks)?",
    "What is the Night vs. Day unit economics and CM2 per order?",
    "Which city has the most negative Night CM2 per order?",
    "What is the on-time % in Bengaluru?",
    "What is the experiment verdict and Holm-adjusted p-value?",
    "Show weekly novelty decay across post-launch weeks",
    "Did free delivery cannibalize Day orders?",
    "What is the 4-week Night demand forecast and implied CM2?",
]


def _clean_query_tokens(query: str) -> tuple[str, set[str]]:
    q = query.strip().lower()
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_") else " " for ch in q)
    tokens = set(cleaned.split())
    return q, tokens


def extract_city_from_query(query: str) -> str | None:
    """Return canonical city name if a supported city or alias is mentioned."""
    _, tokens = _clean_query_tokens(query)
    for alias, canonical in CITY_ALIASES.items():
        if alias in tokens:
            return canonical
    return None


def _asks_pre_launch(query: str) -> bool:
    q = query.lower()
    return any(
        phrase in q
        for phrase in ("pre-launch", "pre launch", "before launch", "weeks 1-8", "weeks 1–8")
    )


def _resolve_city_scope(
    query: str,
    sidebar_cities: list[str],
    all_cities: list[str],
) -> tuple[list[str], str]:
    """Resolve city filter from query alias first, falling back to sidebar cities."""
    explicit_city = extract_city_from_query(query)
    if explicit_city is not None:
        return [explicit_city], f"City = {explicit_city} (matched from question; week/hour sidebar filters ignored)"
    if sidebar_cities and set(sidebar_cities) != set(all_cities):
        joined = ", ".join(sorted(sidebar_cities))
        return list(sidebar_cities), f"City = {joined} (from sidebar; week/hour sidebar filters ignored)"
    return list(all_cities), "None (full dataset; week/hour sidebar filters ignored)"


def _dq_lookup(dq_df: pd.DataFrame, metric_name: str) -> int | None:
    if dq_df.empty or "metric" not in dq_df.columns or "value" not in dq_df.columns:
        return None
    sub = dq_df.loc[dq_df["metric"] == metric_name, "value"]
    if sub.empty or pd.isna(sub.iloc[0]):
        return None
    try:
        return int(float(sub.iloc[0]))
    except (TypeError, ValueError):
        return None


def _qa_total_delivered_orders(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["city"].isin(cities)]

    total_16w = int(len(sub))
    pre_8w = int((~sub["since_launch"]).sum())
    post_8w = int(sub["since_launch"].sum())

    city_tbl = (
        sub.groupby("city", as_index=False)
        .agg(
            total_16w=("order_id", "count"),
            pre_launch_w1_8=("since_launch", lambda s: int((~s).sum())),
            since_launch_w9_16=("since_launch", lambda s: int(s.sum())),
        )
        .sort_values("total_16w", ascending=False)
    )
    disp_tbl = pd.DataFrame({
        "City": city_tbl["city"],
        "All 16 Weeks": city_tbl["total_16w"].map(lambda x: format_indian_number(x, 0)),
        "Pre-Launch (Weeks 1–8)": city_tbl["pre_launch_w1_8"].map(lambda x: format_indian_number(x, 0)),
        "Since Launch (Weeks 9–16)": city_tbl["since_launch_w9_16"].map(lambda x: format_indian_number(x, 0)),
    })

    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"There are **{format_indian_number(total_16w, 0)}** delivered orders after cleaning across all 16 weeks "
        f"({scope_label}): **{format_indian_number(pre_8w, 0)}** pre-launch (Weeks 1–8) and "
        f"**{format_indian_number(post_8w, 0)}** since launch (Weeks 9–16)."
    )
    sql = (
        "SELECT COUNT(*) AS delivered_orders_all_16_weeks,\n"
        "       COUNT(*) FILTER (WHERE NOT since_launch) AS pre_launch_orders,\n"
        "       COUNT(*) FILTER (WHERE since_launch) AS since_launch_orders\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet');"
    )
    return {
        "topic": "Total Delivered Orders (Q1)",
        "answer": answer,
        "scope": scope_note,
        "table": disp_tbl,
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_net_gmv_city(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    sub = orders_df[orders_df["since_launch"]]
    agg = (
        sub.groupby("city", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            gross_gmv=("gmv", "sum"),
            refunded_gmv=("refund_gmv", "sum"),
        )
    )
    agg["net_gmv"] = agg["gross_gmv"] - agg["refunded_gmv"]
    agg = agg.sort_values("net_gmv", ascending=False).reset_index(drop=True)
    agg["rank"] = agg.index + 1

    disp_tbl = pd.DataFrame({
        "Rank": agg["rank"],
        "City": agg["city"],
        "Delivered Orders": agg["delivered_orders"].map(lambda x: format_indian_number(x, 0)),
        "Gross GMV": agg["gross_gmv"].map(lambda x: fmt_inr_disp(x, 2)),
        "Refunded GMV": agg["refunded_gmv"].map(lambda x: fmt_inr_disp(x, 2)),
        "Net GMV": agg["net_gmv"].map(lambda x: fmt_inr_disp(x, 2)),
    })

    ranked_str = ", ".join(
        f"**{r['rank']}. {r['city']}** ({fmt_inr_disp(r['net_gmv'], 2)})"
        for _, r in agg.iterrows()
    )
    pre_note = (
        " *(Note: Net GMV city ranking is defined **since launch** in Weeks 9–16, not pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    answer = f"Net GMV (`gmv - refund_gmv`) by city since launch (Weeks 9–16): {ranked_str}.{pre_note}"

    fig = px.bar(
        agg,
        x="city",
        y="net_gmv",
        text=agg["net_gmv"].map(lambda x: fmt_inr_disp(x, 0)),
        title="Net GMV by City Since Launch (INR)",
        labels={"city": "City", "net_gmv": "Net GMV (INR)"},
        color_discrete_sequence=[NIGHT_COLOR],
    )
    fig.update_traces(textposition="outside", cliponaxis=False)

    sql = (
        "SELECT RANK() OVER (ORDER BY SUM(gmv - refund_gmv) DESC) AS city_rank,\n"
        "       city, COUNT(*) AS delivered_orders,\n"
        "       ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "WHERE since_launch\n"
        "GROUP BY city ORDER BY city_rank;"
    )
    return {
        "topic": "Net GMV Ranking by City (Q2)",
        "answer": answer,
        "scope": "None (full since-launch city ranking; sidebar filters ignored)",
        "table": disp_tbl,
        "chart": fig,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_night_share(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["since_launch"] & orders_df["city"].isin(cities)]

    total_n = int(len(sub))
    night_n = int(sub["is_night"].sum())
    day_n = total_n - night_n
    share_pct = (night_n * 100.0 / total_n) if total_n > 0 else 0.0

    by_city = (
        sub.groupby("city", as_index=False)
        .agg(total_orders=("order_id", "count"), night_orders=("is_night", "sum"))
    )
    by_city["day_orders"] = by_city["total_orders"] - by_city["night_orders"]
    by_city["night_share_pct"] = by_city["night_orders"] * 100.0 / by_city["total_orders"]
    by_city = by_city.sort_values("night_share_pct", ascending=False)

    disp_tbl = pd.DataFrame({
        "City": by_city["city"],
        "Total Orders": by_city["total_orders"].map(lambda x: format_indian_number(x, 0)),
        "Night Orders": by_city["night_orders"].map(lambda x: format_indian_number(x, 0)),
        "Day Orders": by_city["day_orders"].map(lambda x: format_indian_number(x, 0)),
        "Night Share (%)": by_city["night_share_pct"].map(lambda x: fmt_pct(x, 4)),
    })

    pre_note = (
        " *(Note: Night Owl launched in Week 9, so this metric uses **since launch** Weeks 9–16; pre-launch Night share is 0%.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), Night orders (00:00–03:59 IST) account for **{share_pct:.4f}%** "
        f"of delivered orders (**{format_indian_number(night_n, 0)}** Night / **{format_indian_number(total_n, 0)}** total, "
        f"with **{format_indian_number(day_n, 0)}** Day orders).{pre_note}"
    )
    sql = (
        "SELECT COUNT(*) AS total_delivered_since_launch,\n"
        "       COUNT(*) FILTER (WHERE is_night) AS night_orders,\n"
        "       ROUND(COUNT(*) FILTER (WHERE is_night) * 100.0 / COUNT(*), 4) AS night_share_pct\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "WHERE since_launch;"
    )
    return {
        "topic": "Night Share of Orders (Q3)",
        "answer": answer,
        "scope": scope_note,
        "table": disp_tbl,
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_aov(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["since_launch"] & orders_df["city"].isin(cities)]

    rows = []
    stats: dict[str, tuple[int, float]] = {}
    for band_flag, band_name in [(True, "Night"), (False, "Day")]:
        b = sub[sub["is_night"] == band_flag]
        n = int(len(b))
        gross = float(b["gmv"].sum())
        aov = gross / n if n > 0 else 0.0
        stats[band_name] = (n, aov)
        rows.append({
            "Hour Band": band_name,
            "Delivered Orders": format_indian_number(n, 0),
            "Gross GMV": fmt_inr_disp(gross, 2),
            "AOV (Gross GMV)": fmt_inr_disp(aov, 2),
        })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16 because Night Owl did not operate pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), Average Order Value (gross GMV) is **{fmt_inr_disp(stats['Night'][1], 2)}** "
        f"for Night orders ({format_indian_number(stats['Night'][0], 0)} orders) vs. "
        f"**{fmt_inr_disp(stats['Day'][1], 2)}** for Day orders ({format_indian_number(stats['Day'][0], 0)} orders).{pre_note}"
    )
    sql = (
        "SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,\n"
        "       COUNT(*) AS delivered_orders,\n"
        "       ROUND(AVG(gmv), 2) AS aov_gross_gmv\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "WHERE since_launch\n"
        "GROUP BY is_night ORDER BY is_night DESC;"
    )
    return {
        "topic": "Average Order Value — Night vs. Day (Q4)",
        "answer": answer,
        "scope": scope_note,
        "table": pd.DataFrame(rows),
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_on_time(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["since_launch"] & orders_df["city"].isin(cities)]

    rows = []
    stats: dict[str, tuple[int, int, float]] = {}
    for band_flag, band_name in [(True, "Night"), (False, "Day")]:
        b = sub[sub["is_night"] == band_flag]
        n = int(len(b))
        on_time = int((b["delivered_minutes"] <= b["promised_minutes"]).sum())
        pct = (on_time * 100.0 / n) if n > 0 else 0.0
        stats[band_name] = (n, on_time, pct)
        rows.append({
            "Hour Band": band_name,
            "Delivered Orders": format_indian_number(n, 0),
            "On-Time Orders": format_indian_number(on_time, 0),
            "On-Time % (<= Promised)": f"{pct:.4f}%",
        })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16 because Night Owl did not operate pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), Night on-time delivery (`delivered_minutes <= promised_minutes`) is "
        f"**{stats['Night'][2]:.4f}%** ({format_indian_number(stats['Night'][1], 0)} / {format_indian_number(stats['Night'][0], 0)}) "
        f"vs. **{stats['Day'][2]:.4f}%** for Day ({format_indian_number(stats['Day'][1], 0)} / {format_indian_number(stats['Day'][0], 0)}).{pre_note}"
    )
    sql = (
        "SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,\n"
        "       COUNT(*) AS delivered_orders,\n"
        "       COUNT(*) FILTER (WHERE delivered_minutes <= promised_minutes) AS on_time_orders,\n"
        "       ROUND(COUNT(*) FILTER (WHERE delivered_minutes <= promised_minutes) * 100.0 / COUNT(*), 4) AS on_time_pct\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "WHERE since_launch\n"
        "GROUP BY is_night ORDER BY is_night DESC;"
    )
    return {
        "topic": "On-Time Delivery Rate — Night vs. Day (Q5)",
        "answer": answer,
        "scope": scope_note,
        "table": pd.DataFrame(rows),
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_unit_economics(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    store_nights_df: pd.DataFrame = ctx["store_nights_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])

    filtered = apply_filters(
        orders_df,
        store_nights_df,
        cities=cities,
        hour_band="All",
        night_hours=[0, 1, 2, 3],
        week_range=(9, 16),
        experiment_groups=ctx["exp_groups"],
        all_experiment_groups=ctx["exp_groups"],
    )
    kpis = compute_kpis(filtered)
    nk, dk = kpis["night"], kpis["day"]

    rows = []
    for label, bk in [("Night", nk), ("Day", dk)]:
        rows.append({
            "Hour Band": label,
            "Delivered Orders": format_indian_number(bk["orders"], 0),
            "AOV": fmt_inr_disp(bk["aov"], 2),
            "CM1 Total": fmt_inr_disp(bk["cm1_total"], 2),
            "CM1 / Order": fmt_inr_disp(bk["cm1_per_order"], 2),
            "Night Store Cost": fmt_inr_disp(bk["store_cost"], 2),
            "CM2 Total": fmt_inr_disp(bk["cm2_total"], 2),
            "CM2 / Order": fmt_inr_disp(bk["cm2_per_order"], 2),
            "CM2 / Order (Refund-Adj)": fmt_inr_disp(bk["cm2_adj_refund_per_order"], 2),
        })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16 because Night Owl store costs and orders start in Week 9.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), **Night CM2/order is {fmt_inr_disp(nk['cm2_per_order'], 2)}** "
        f"(refund-adjusted: **{fmt_inr_disp(nk['cm2_adj_refund_per_order'], 2)}**; "
        f"CM1/order {fmt_inr_disp(nk['cm1_per_order'], 2)} minus {fmt_inr_disp(nk['store_cost'], 0)} fixed store cost from `store_nights.parquet`) "
        f"vs. **Day CM2/order of {fmt_inr_disp(dk['cm2_per_order'], 2)}** "
        f"(refund-adjusted: **{fmt_inr_disp(dk['cm2_adj_refund_per_order'], 2)}**).{pre_note}"
    )
    sql = (
        "WITH store_cost AS (\n"
        "    SELECT SUM(night_store_cost) AS total_night_store_cost\n"
        "    FROM read_parquet('data/processed/store_nights.parquet')\n"
        "), agg AS (\n"
        "    SELECT is_night, COUNT(*) AS delivered_orders,\n"
        "           SUM(cm1) AS total_cm1, SUM(refund_gmv) AS total_refund_gmv\n"
        "    FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "    WHERE since_launch GROUP BY is_night\n"
        ")\n"
        "SELECT CASE WHEN a.is_night THEN 'Night' ELSE 'Day' END AS hour_band,\n"
        "       a.delivered_orders,\n"
        "       ROUND((a.total_cm1 - CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0 END) / a.delivered_orders, 2) AS cm2_per_order,\n"
        "       ROUND((a.total_cm1 - CASE WHEN a.is_night THEN sc.total_night_store_cost ELSE 0 END - 0.22 * a.total_refund_gmv) / a.delivered_orders, 2) AS cm2_adj_refund_per_order\n"
        "FROM agg a CROSS JOIN store_cost sc ORDER BY a.is_night DESC;"
    )
    return {
        "topic": "Night vs. Day Unit Economics & CM2/Order (Q6)",
        "answer": answer,
        "scope": scope_note,
        "table": pd.DataFrame(rows),
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet, data/processed/store_nights.parquet",
    }


def _qa_city_night_cm2(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    store_nights_df: pd.DataFrame = ctx["store_nights_df"]

    filtered = apply_filters(
        orders_df,
        store_nights_df,
        cities=ctx["all_cities"],
        hour_band="Night",
        night_hours=[0, 1, 2, 3],
        week_range=(9, 16),
        experiment_groups=ctx["exp_groups"],
        all_experiment_groups=ctx["exp_groups"],
    )
    cb_df = compute_city_band_summary(filtered)
    night_city = cb_df[cb_df["hour_band"] == "Night"].sort_values("cm2_per_order", ascending=True).reset_index(drop=True)
    total_loss = float(night_city["cm2_total"].sum())
    night_city["loss_share_pct"] = night_city["cm2_total"] * 100.0 / total_loss if total_loss != 0 else 0.0

    worst = night_city.iloc[0]
    hyd_row = night_city[night_city["city"] == "Hyderabad"].iloc[0]
    gur_row = night_city[night_city["city"] == "Gurugram"].iloc[0]
    combined_loss_share = float(hyd_row["loss_share_pct"]) + float(gur_row["loss_share_pct"])

    disp_tbl = pd.DataFrame({
        "City": night_city["city"],
        "Night Orders": night_city["orders"].map(lambda x: format_indian_number(x, 0)),
        "CM1 / Order": night_city["cm1_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
        "Night Store Cost": night_city["store_cost"].map(lambda x: fmt_inr_disp(x, 0)),
        "Total Night CM2": night_city["cm2_total"].map(lambda x: fmt_inr_disp(x, 2)),
        "Night CM2 / Order": night_city["cm2_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
        "Night CM2 / Order (Refund-Adj)": night_city["cm2_adj_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
        "Share of Night Loss (%)": night_city["loss_share_pct"].map(lambda x: fmt_pct(x, 2)),
    })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16; Night Owl did not operate pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    answer = (
        f"**{worst['city']}** has the most negative Night CM2/order at **{fmt_inr_disp(worst['cm2_per_order'], 2)}** "
        f"(refund-adjusted: **{fmt_inr_disp(worst['cm2_adj_per_order'], 2)}**), followed by Gurugram "
        f"({fmt_inr_disp(gur_row['cm2_per_order'], 2)}). Together, Hyderabad ({hyd_row['loss_share_pct']:.2f}%) and "
        f"Gurugram ({gur_row['loss_share_pct']:.2f}%) account for **{combined_loss_share:.2f}%** of the "
        f"{fmt_inr_disp(total_loss, 2)} total Night loss. Notably, Hyderabad has the highest Night CM1/order "
        f"({fmt_inr_disp(hyd_row['cm1_per_order'], 2)}), proving that low order volume per store — not unit CM1 — drives the loss.{pre_note}"
    )

    fig = px.bar(
        night_city,
        x="city",
        y="cm2_per_order",
        text=night_city["cm2_per_order"].map(lambda x: fmt_inr_disp(x, 2)),
        title="Night CM2 per Order (INR) by City Since Launch",
        labels={"city": "City", "cm2_per_order": "Night CM2 / Order (INR)"},
        color_discrete_sequence=["#B91C1C"],
    )
    fig.update_traces(textposition="outside", cliponaxis=False)
    fig.add_hline(y=0, line_dash="dash", line_color="#6B7280")

    sql = (
        "WITH csc AS (\n"
        "    SELECT city, SUM(night_store_cost) AS total_night_store_cost\n"
        "    FROM read_parquet('data/processed/store_nights.parquet') GROUP BY city\n"
        "), cno AS (\n"
        "    SELECT city, COUNT(*) AS night_orders, SUM(cm1) AS total_cm1, SUM(refund_gmv) AS total_refund_gmv\n"
        "    FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "    WHERE since_launch AND is_night GROUP BY city\n"
        ")\n"
        "SELECT cno.city, cno.night_orders,\n"
        "       ROUND((cno.total_cm1 - csc.total_night_store_cost) / cno.night_orders, 2) AS cm2_per_night_order\n"
        "FROM cno JOIN csc ON cno.city = csc.city\n"
        "ORDER BY cm2_per_night_order ASC;"
    )
    return {
        "topic": "City Ranking by Night CM2/Order (Q7)",
        "answer": answer,
        "scope": "None (full since-launch city ranking; sidebar filters ignored)",
        "table": disp_tbl,
        "chart": fig,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet, data/processed/store_nights.parquet",
    }


def _qa_night_repeat_rate(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["since_launch"] & orders_df["is_night"] & orders_df["city"].isin(cities)]

    cust_counts = sub.groupby("customer_id").size()
    total_cust = int(len(cust_counts))
    repeat_cust = int((cust_counts >= 2).sum())
    repeat_pct = (repeat_cust * 100.0 / total_cust) if total_cust > 0 else 0.0

    city_rows = []
    for c in sorted(cities):
        c_sub = sub[sub["city"] == c]
        cc = c_sub.groupby("customer_id").size()
        tc = int(len(cc))
        rc = int((cc >= 2).sum())
        city_rows.append({
            "City": c,
            "Night Customers (>= 1 Order)": format_indian_number(tc, 0),
            "Repeat Night Customers (>= 2 Orders)": format_indian_number(rc, 0),
            "Night Repeat Rate (%)": f"{(rc * 100.0 / tc) if tc > 0 else 0.0:.4f}%",
        })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16 because Night Owl did not operate pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), the Night repeat rate is **{repeat_pct:.4f}%**: "
        f"**{format_indian_number(repeat_cust, 0)}** of **{format_indian_number(total_cust, 0)}** customers "
        f"with >= 1 Night order placed >= 2 Night orders.{pre_note}"
    )
    sql = (
        "WITH cust_night AS (\n"
        "    SELECT customer_id, COUNT(*) AS night_orders\n"
        "    FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "    WHERE since_launch AND is_night GROUP BY customer_id\n"
        ")\n"
        "SELECT COUNT(*) AS total_night_customers,\n"
        "       COUNT(*) FILTER (WHERE night_orders >= 2) AS repeat_night_customers,\n"
        "       ROUND(COUNT(*) FILTER (WHERE night_orders >= 2) * 100.0 / COUNT(*), 4) AS night_repeat_rate_pct\n"
        "FROM cust_night;"
    )
    return {
        "topic": "Night Repeat Rate (Q8)",
        "answer": answer,
        "scope": scope_note,
        "table": pd.DataFrame(city_rows),
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_refund_rate(ctx: dict) -> dict:
    orders_df: pd.DataFrame = ctx["orders_df"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])
    sub = orders_df[orders_df["since_launch"] & orders_df["city"].isin(cities)]

    rows = []
    stats: dict[str, tuple[float, float]] = {}
    for band_flag, band_name in [(True, "Night"), (False, "Day")]:
        b = sub[sub["is_night"] == band_flag]
        n = int(len(b))
        ref_orders = int(b["is_refunded"].sum())
        gross = float(b["gmv"].sum())
        ref_gmv = float(b["refund_gmv"].sum())
        rate_pct = (ref_gmv * 100.0 / gross) if gross > 0 else 0.0
        stats[band_name] = (rate_pct, ref_gmv)
        rows.append({
            "Hour Band": band_name,
            "Delivered Orders": format_indian_number(n, 0),
            "Refunded Orders": format_indian_number(ref_orders, 0),
            "Gross GMV": fmt_inr_disp(gross, 2),
            "Refunded GMV": fmt_inr_disp(ref_gmv, 2),
            "Refund Rate (Refunded GMV / GMV)": f"{rate_pct:.4f}%",
        })

    pre_note = (
        " *(Note: Uses **since launch** Weeks 9–16 because Night Owl did not operate pre-launch.)*"
        if _asks_pre_launch(ctx["query"])
        else ""
    )
    scope_label = cities[0] if len(cities) == 1 else "all cities"
    answer = (
        f"Since launch ({scope_label}), the Night refund rate (refunded GMV / gross GMV) is "
        f"**{stats['Night'][0]:.4f}%** ({fmt_inr_disp(stats['Night'][1], 2)} refunded GMV) vs. "
        f"**{stats['Day'][0]:.4f}%** for Day ({fmt_inr_disp(stats['Day'][1], 2)} refunded GMV).{pre_note}"
    )
    sql = (
        "SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS hour_band,\n"
        "       COUNT(*) AS delivered_orders, COUNT(*) FILTER (WHERE is_refunded) AS refunded_orders,\n"
        "       ROUND(SUM(refund_gmv), 2) AS refunded_gmv,\n"
        "       ROUND(SUM(refund_gmv) * 100.0 / SUM(gmv), 4) AS refund_rate_pct\n"
        "FROM read_parquet('data/processed/orders_delivered.parquet')\n"
        "WHERE since_launch GROUP BY is_night ORDER BY is_night DESC;"
    )
    return {
        "topic": "Refund Rate & Refunded GMV — Night vs. Day (Q9)",
        "answer": answer,
        "scope": scope_note,
        "table": pd.DataFrame(rows),
        "chart": None,
        "sql": sql,
        "sources": "data/processed/orders_delivered.parquet",
    }


def _qa_duplicates(ctx: dict) -> dict:
    dq_df: pd.DataFrame = ctx["dq_df"]
    total_dupes = _dq_lookup(dq_df, "total_duplicates_removed")
    exact_dupes = _dq_lookup(dq_df, "exact_duplicates_removed")
    oid_dupes = _dq_lookup(dq_df, "order_id_duplicates_removed")
    raw_total = _dq_lookup(dq_df, "raw_orders_total")

    if total_dupes is None:
        answer = "Duplicate order row count is **unavailable** (`reports/data_quality_report.csv` is missing or lacks `total_duplicates_removed`)."
    else:
        answer = (
            f"**{format_indian_number(total_dupes, 0)}** duplicate order rows were removed during cleaning "
            f"(**{format_indian_number(exact_dupes, 0) if exact_dupes is not None else 'unavailable'}** exact duplicates + "
            f"**{format_indian_number(oid_dupes, 0) if oid_dupes is not None else 'unavailable'}** conflicting-format `order_id` duplicates"
            f"{f' out of {format_indian_number(raw_total, 0)} raw rows' if raw_total is not None else ''})."
        )

    sub_dq = dq_df[dq_df["metric"].isin([
        "raw_orders_total",
        "exact_duplicates_removed",
        "after_exact_dedup",
        "order_id_duplicates_removed",
        "total_duplicates_removed",
        "after_all_dedup",
    ])]
    if sub_dq.empty:
        sub_dq = pd.DataFrame([{"metric": "total_duplicates_removed", "value": "unavailable", "description": "Data quality report missing"}])

    sql = (
        "SELECT metric, value, description\n"
        "FROM read_csv('reports/data_quality_report.csv')\n"
        "WHERE metric IN ('raw_orders_total', 'exact_duplicates_removed', 'order_id_duplicates_removed', 'total_duplicates_removed');"
    )
    return {
        "topic": "Duplicate Order Rows Removed (Q10)",
        "answer": answer,
        "scope": "None (saved data quality audit summary)",
        "table": sub_dq,
        "chart": None,
        "sql": sql,
        "sources": "reports/data_quality_report.csv",
    }


def _qa_utc_timestamps(ctx: dict) -> dict:
    dq_df: pd.DataFrame = ctx["dq_df"]
    utc_z = _dq_lookup(dq_df, "raw_utc_rows_z")
    utc_pos = _dq_lookup(dq_df, "raw_utc_rows_legacy_pos")
    raw_total = _dq_lookup(dq_df, "raw_orders_total")

    if utc_z is None:
        answer = "Raw UTC-stamped row count is **unavailable** (`reports/data_quality_report.csv` is missing or lacks `raw_utc_rows_z`)."
    else:
        pct_str = f" ({utc_z * 100.0 / raw_total:.2f}%)" if raw_total else ""
        answer = (
            f"**{format_indian_number(utc_z, 0)}** raw rows{pct_str} had timestamps stamped in UTC "
            f"(`Z` suffix, matching `legacy_pos` rows: "
            f"{format_indian_number(utc_pos, 0) if utc_pos is not None else 'unavailable'})."
        )

    sub_dq = dq_df[dq_df["metric"].isin(["raw_orders_total", "raw_utc_rows_z", "raw_utc_rows_legacy_pos"])]
    if sub_dq.empty:
        sub_dq = pd.DataFrame([{"metric": "raw_utc_rows_z", "value": "unavailable", "description": "Data quality report missing"}])

    sql = (
        "SELECT metric, value, description\n"
        "FROM read_csv('reports/data_quality_report.csv')\n"
        "WHERE metric IN ('raw_orders_total', 'raw_utc_rows_z', 'raw_utc_rows_legacy_pos');"
    )
    return {
        "topic": "Raw Rows Stamped in UTC (Q11)",
        "answer": answer,
        "scope": "None (saved data quality audit summary)",
        "table": sub_dq,
        "chart": None,
        "sql": sql,
        "sources": "reports/data_quality_report.csv",
    }


def _qa_data_quality(ctx: dict) -> dict:
    dq_df: pd.DataFrame = ctx["dq_df"]
    if dq_df.empty:
        answer = "Data quality summary is **unavailable** (`reports/data_quality_report.csv` not found)."
        tbl = pd.DataFrame([{"metric": "status", "value": "unavailable", "description": "reports/data_quality_report.csv missing"}])
    else:
        raw_n = _dq_lookup(dq_df, "raw_orders_total")
        dupes_n = _dq_lookup(dq_df, "total_duplicates_removed")
        utc_n = _dq_lookup(dq_df, "raw_utc_rows_z")
        test_n = _dq_lookup(dq_df, "test_orders_removed")
        deliv_n = _dq_lookup(dq_df, "clean_delivered_total")
        answer = (
            f"Data quality summary from `reports/data_quality_report.csv`: "
            f"**{format_indian_number(raw_n, 0) if raw_n is not None else 'unavailable'}** raw rows -> "
            f"**{format_indian_number(dupes_n, 0) if dupes_n is not None else 'unavailable'}** duplicates removed, "
            f"**{format_indian_number(utc_n, 0) if utc_n is not None else 'unavailable'}** UTC rows converted to IST, "
            f"**{format_indian_number(test_n, 0) if test_n is not None else 'unavailable'}** test orders removed, yielding "
            f"**{format_indian_number(deliv_n, 0) if deliv_n is not None else 'unavailable'}** clean delivered orders."
        )
        tbl = dq_df.copy()

    sql = "SELECT metric, value, description FROM read_csv('reports/data_quality_report.csv');"
    return {
        "topic": "Data Quality Summary",
        "answer": answer,
        "scope": "None (saved data quality audit summary)",
        "table": tbl,
        "chart": None,
        "sql": sql,
        "sources": "reports/data_quality_report.csv",
    }


def _fmt_qa_signed_inr(val: float | int | None, decimals: int = 2) -> str:
    """Format signed INR for Ask the Data using Decimal ROUND_HALF_UP."""
    if val is None or pd.isna(val):
        return "N/A"
    q = Decimal("1").scaleb(-decimals)
    rounded = Decimal(str(val)).quantize(q, rounding=ROUND_HALF_UP)
    return fmt_signed_inr(float(rounded), decimals)


def _fmt_qa_p(val: object) -> str:
    """Format a p-value clause for Ask the Data prose without altering format_p()."""
    p_str = format_p(val)
    return f"p {p_str}" if p_str.startswith("<") else f"p = {p_str}"


def _qa_experiment_verdict(ctx: dict) -> dict:
    exp_tables: dict[str, pd.DataFrame] = ctx["exp_tables"]
    exp_users: pd.DataFrame = ctx["exp_users"]
    met_df = exp_tables["metrics"]
    mult_df = exp_tables["multiplicity"]
    reg_df = exp_tables["reg_adj"]

    grp = exp_users.groupby("experiment_group")["post_night_orders"].agg(["count", "sum", "mean"])
    trt_opu = float(grp.loc["free_delivery", "mean"])
    ctrl_opu = float(grp.loc["control", "mean"])
    lift_opu = (trt_opu - ctrl_opu) * 100.0 / ctrl_opu

    cm1_row = met_df[met_df["metric"] == "Total CM1 / user (Night + Day, INR)"].iloc[0]
    cm1_mult = mult_df[mult_df["metric"] == "Total CM1 / user (Night + Day, INR)"].iloc[0]
    cm1_reg = reg_df[reg_df["metric"] == "Total CM1 / user (Night + Day, INR)"].iloc[0]
    opu_row = met_df[met_df["metric"] == "Night orders / user"].iloc[0]

    answer = (
        f"**Night orders per assigned user (Q12):** Free delivery **{trt_opu:.6f}** vs. Control **{ctrl_opu:.6f}** "
        f"(**+{lift_opu:.4f}%** lift, 95% CI {opu_row['lift_ci_95_pct']}, `{_fmt_qa_p(opu_row['p_value'])}`). "
        f"**Total CM1/user verdict:** **{_fmt_qa_signed_inr(cm1_row['abs_diff'], 2)}** unadjusted "
        f"(95% CI {cm1_row['diff_ci_95']}, raw `{_fmt_qa_p(cm1_row['p_value'])}`, "
        f"Holm-adjusted `{_fmt_qa_p(cm1_mult['holm_p'])}`, significant at 0.05 after Holm = **{format_bool(cm1_mult['sig_at_0_05_holm'])}**) "
        f"and **{_fmt_qa_signed_inr(cm1_reg['adj_diff'], 2)}** covariate-adjusted (`{_fmt_qa_p(cm1_reg['adj_p_value'])}`). "
        f"*(Read from saved experiment CSVs/Parquet; not recomputed on the fly.)*"
    )

    primary_tbl = format_exp_metrics_table(met_df[met_df["tier"] == "Primary"].copy())
    sql = (
        "SELECT m.metric, m.free_delivery, m.control, m.abs_diff, m.diff_ci_95, m.lift_pct, m.p_value, mu.holm_p\n"
        "FROM read_csv('data/processed/experiment_metrics_summary.csv') m\n"
        "LEFT JOIN read_csv('data/processed/experiment_sensitivity_multiplicity.csv') mu USING (metric)\n"
        "WHERE m.tier = 'Primary';"
    )
    return {
        "topic": "Experiment Verdict & Night Orders/User (Q12)",
        "answer": answer,
        "scope": "None (saved 42,000-user experiment summary; sidebar filters ignored)",
        "table": primary_tbl,
        "chart": None,
        "sql": sql,
        "sources": (
            "data/processed/experiment_metrics_summary.csv, "
            "data/processed/experiment_sensitivity_multiplicity.csv, "
            "data/processed/experiment_sensitivity_reg_adj.csv, "
            "data/processed/experiment_user_summary.parquet"
        ),
    }


def _qa_novelty_decay(ctx: dict) -> dict:
    nov_df: pd.DataFrame = ctx["exp_tables"]["novelty"].copy()
    w1 = nov_df.iloc[0]
    w8 = nov_df.iloc[-1]

    disp_tbl = pd.DataFrame({
        "Post-Launch Week": nov_df["week_num"],
        "Overall Week": nov_df["overall_week"],
        "Date Range": nov_df["week_range"],
        "Orders/User (Free delivery)": nov_df["orders_trt"].map(lambda x: fmt_zero_norm(x, 4)),
        "Orders/User (Control)": nov_df["orders_ctrl"].map(lambda x: fmt_zero_norm(x, 4)),
        "Orders/User Lift (%)": nov_df["orders_lift_pct"].map(lambda x: fmt_signed_pct(x, 2)),
        "Orders p-value": nov_df["orders_p"].map(format_p),
        "Conv Lift (%)": nov_df["conv_lift_pct"].map(lambda x: fmt_signed_pct(x, 2)),
    })

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=nov_df["week_num"],
        y=nov_df["orders_lift_pct"],
        mode="lines+markers",
        name="Night Orders / User Lift (%)",
        line={"color": NIGHT_COLOR, "width": 2.5},
    ))
    fig.add_trace(go.Scatter(
        x=nov_df["week_num"],
        y=nov_df["conv_lift_pct"],
        mode="lines+markers",
        name="Night Conversion Lift (%)",
        line={"color": DAY_COLOR, "width": 2.5},
    ))
    fig.add_hline(y=0, line_dash="dash", line_color="#6B7280")
    fig.update_xaxes(dtick=1)
    fig.update_layout(
        title="Weekly Treatment Lift (%) — Post-Launch Weeks 1–8 (Overall Weeks 9–16)",
        xaxis_title="Post-Launch Week",
        yaxis_title="Relative Lift (%)",
        hovermode="x unified",
    )

    answer = (
        f"Night orders/user lift spiked at **{fmt_signed_pct(w1['orders_lift_pct'], 2)}** in post-launch Week 1 "
        f"(overall Week {int(w1['overall_week'])}, `{_fmt_qa_p(w1['orders_p'])}`) and decayed steadily to "
        f"**{fmt_signed_pct(w8['orders_lift_pct'], 2)}** by post-launch Week 8 (overall Week {int(w8['overall_week'])}, "
        f"`{_fmt_qa_p(w8['orders_p'])}`), showing a temporary novelty effect."
    )
    sql = (
        "SELECT week_num, overall_week, week_range, orders_trt, orders_ctrl, orders_lift_pct, orders_p\n"
        "FROM read_csv('data/processed/experiment_weekly_novelty.csv')\n"
        "ORDER BY week_num;"
    )
    return {
        "topic": "Weekly Novelty Decay (Post-Launch Weeks 1–8)",
        "answer": answer,
        "scope": "None (saved 42,000-user weekly experiment summary; sidebar filters ignored)",
        "table": disp_tbl,
        "chart": fig,
        "sql": sql,
        "sources": "data/processed/experiment_weekly_novelty.csv",
    }


def _qa_cannibalization(ctx: dict) -> dict:
    met_df: pd.DataFrame = ctx["exp_tables"]["metrics"]
    target_metrics = [
        "Day orders / user",
        "Total orders / user (Night + Day)",
        "Day CM1 / user (INR)",
    ]
    sub = met_df[met_df["metric"].isin(target_metrics)].copy()
    day_ord = sub[sub["metric"] == "Day orders / user"].iloc[0]
    tot_ord = sub[sub["metric"] == "Total orders / user (Night + Day)"].iloc[0]
    day_cm1 = sub[sub["metric"] == "Day CM1 / user (INR)"].iloc[0]

    trt_day_share = float(day_ord["free_delivery"]) * 100.0 / float(tot_ord["free_delivery"])
    ctrl_day_share = float(day_ord["control"]) * 100.0 / float(tot_ord["control"])
    share_diff_pp = trt_day_share - ctrl_day_share

    disp_tbl = format_exp_metrics_table(sub)
    answer = (
        f"**No Day cannibalization detected.** Day orders/user was **{float(day_ord['free_delivery']):.4f}** (Free delivery) "
        f"vs. **{float(day_ord['control']):.4f}** (Control), a non-significant **{fmt_signed_pct(day_ord['lift_pct'], 2)}** "
        f"difference (95% CI {day_ord['lift_ci_95_pct']}, `{_fmt_qa_p(day_ord['p_value'])}`). Day CM1/user was "
        f"**{fmt_signed_inr(day_cm1['abs_diff'], 2)}** (`{_fmt_qa_p(day_cm1['p_value'])}`). "
        f"*(Ratio-of-sums Day share note: Day share of total orders/user shifted from {ctrl_day_share:.2f}% in Control to "
        f"{trt_day_share:.2f}% in Free delivery [{fmt_pp_diff(share_diff_pp, 2)}] only because Night orders grew while Day stayed flat.)*"
    )
    sql = (
        "SELECT metric, free_delivery, control, abs_diff, diff_ci_95, lift_pct, p_value\n"
        "FROM read_csv('data/processed/experiment_metrics_summary.csv')\n"
        "WHERE metric IN ('Day orders / user', 'Total orders / user (Night + Day)', 'Day CM1 / user (INR)');"
    )
    return {
        "topic": "Day Ordering & Cannibalization Check (Bonus 1)",
        "answer": answer,
        "scope": "None (saved 42,000-user experiment summary; sidebar filters ignored)",
        "table": disp_tbl,
        "chart": None,
        "sql": sql,
        "sources": "data/processed/experiment_metrics_summary.csv",
    }


def _qa_forecast(ctx: dict) -> dict:
    sum_df, daily_df = ctx["forecast_tables"]
    cities, scope_note = _resolve_city_scope(ctx["query"], ctx["sidebar_cities"], ctx["all_cities"])

    if len(cities) == 1:
        target_city = cities[0]
        sum_city = target_city
        daily_city = target_city
    else:
        sum_city = "Total_BottomUp"
        daily_city = "Total"

    prim = sum_df[(sum_df["series_type"] == "primary_control_scaled") & (sum_df["city"] == sum_city)].iloc[0]
    sens = sum_df[(sum_df["series_type"] == "mixed_arm_sensitivity") & (sum_df["city"] == sum_city)].iloc[0]

    sub_sum = sum_df[sum_df["city"] == sum_city].copy() if len(cities) == 1 else sum_df.copy()
    disp_tbl = pd.DataFrame({
        "Series": sub_sum["series_type"].replace({
            "primary_control_scaled": "Primary (control-scaled)",
            "mixed_arm_sensitivity": "Sensitivity (mixed-arm)",
        }),
        "City": sub_sum["city"],
        "28d Forecast Orders": sub_sum["forecast_orders_28d"].map(lambda x: format_indian_number(x, 2)),
        "CM1 / Order": sub_sum["cm1_per_order_inr"].map(lambda x: fmt_inr_disp(x, 2)),
        "Implied CM1": sub_sum["implied_cm1_inr"].map(lambda x: fmt_inr_disp(x, 2)),
        "Fixed Store Cost": sub_sum["fixed_store_cost_inr"].map(lambda x: fmt_inr_disp(x, 0)),
        "Implied CM2": sub_sum["implied_cm2_inr"].map(lambda x: fmt_inr_disp(x, 2)),
        "7d Holdout Err (%)": sub_sum.apply(
            lambda r: f"{fmt_signed_pct(r['err_7d_folds_min_pct'], 2)} to {fmt_signed_pct(r['err_7d_folds_max_pct'], 2)}",
            axis=1,
        ),
        "28d Holdout Err": sub_sum.apply(
            lambda r: f"{r['holdout_28d_err_orders']:+.2f} ({fmt_signed_pct(r['holdout_28d_err_pct'], 2)})",
            axis=1,
        ),
    })

    d_sub = daily_df[daily_df["city"] == daily_city].copy()
    d_sub["Series"] = d_sub["series_type"].replace({
        "primary_control_scaled": "Primary (control-scaled)",
        "mixed_arm_sensitivity": "Sensitivity (mixed-arm)",
    })
    fig = px.line(
        d_sub,
        x="ist_date",
        y="forecast_orders",
        color="Series",
        markers=True,
        color_discrete_map={
            "Primary (control-scaled)": NIGHT_COLOR,
            "Sensitivity (mixed-arm)": DAY_COLOR,
        },
        title=f"28-Day Night Demand Forecast ({daily_city}): Primary vs. Sensitivity",
        labels={"ist_date": "Date (IST)", "forecast_orders": "Forecast Night Orders"},
    )
    fig.update_layout(hovermode="x unified")

    answer = (
        f"For **{sum_city}** over the next 28 days, the primary `control`-scaled `dow_mean_last_28d` forecast is "
        f"**{format_indian_number(prim['forecast_orders_28d'], 2)}** Night orders with implied CM1 of "
        f"**{fmt_inr_disp(prim['implied_cm1_inr'], 2)}** ({fmt_inr_disp(prim['cm1_per_order_inr'], 2)}/order), "
        f"fixed store cost of **{fmt_inr_disp(prim['fixed_store_cost_inr'], 0)}**, and implied CM2 of "
        f"**{fmt_inr_disp(prim['implied_cm2_inr'], 2)}**. Observed holdout errors: 7-day rolling folds "
        f"**{prim['err_7d_folds_min_orders']:+.2f} to {prim['err_7d_folds_max_orders']:+.2f}** orders "
        f"({fmt_signed_pct(prim['err_7d_folds_min_pct'], 2)} to {fmt_signed_pct(prim['err_7d_folds_max_pct'], 2)}), "
        f"28-day holdout **{prim['holdout_28d_err_orders']:+.2f}** orders ({fmt_signed_pct(prim['holdout_28d_err_pct'], 2)}). "
        f"Mixed-arm sensitivity forecasts **{format_indian_number(sens['forecast_orders_28d'], 2)}** orders and "
        f"**{fmt_inr_disp(sens['implied_cm2_inr'], 2)}** implied CM2. "
        f"*(Note: Too few holdout periods exist to construct an honest 80% prediction interval.)*"
    )
    sql = (
        "SELECT series_type, city, model, forecast_orders_28d, implied_cm1_inr, fixed_store_cost_inr, implied_cm2_inr,\n"
        "       err_7d_folds_min_pct, err_7d_folds_max_pct, holdout_28d_err_orders, holdout_28d_err_pct\n"
        "FROM read_csv('data/processed/forecast_summary.csv')\n"
        "ORDER BY series_type, city;"
    )
    return {
        "topic": "4-Week Night Demand Forecast & Implied CM2 (Bonus 2)",
        "answer": answer,
        "scope": scope_note if len(cities) == 1 else "None (all-city bottom-up forecast; sidebar filters ignored)",
        "table": disp_tbl,
        "chart": fig,
        "sql": sql,
        "sources": "data/processed/forecast_summary.csv, data/processed/forecast_daily.csv",
    }


INTENTS: dict[str, dict] = {
    "forecast": {
        "label": "4-week Night demand forecast & implied CM2",
        "keywords": (
            "forecast",
            "4-week",
            "4 week",
            "28-day",
            "28 day",
            "next 4 weeks",
            "holdout",
            "dow_mean",
            "implied cm2",
        ),
        "handler": _qa_forecast,
    },
    "cannibalization": {
        "label": "Day ordering / cannibalization check",
        "keywords": (
            "cannibalize day orders",
            "cannibalize day",
            "cannibaliz",
            "day orders/user",
            "day orders per user",
            "day ordering",
            "day cm1",
            "day share",
            "shift from day",
        ),
        "handler": _qa_cannibalization,
    },
    "novelty_decay": {
        "label": "Weekly novelty decay (post-launch Weeks 1–8)",
        "keywords": (
            "novelty",
            "decay",
            "weekly lift",
            "week by week",
            "fade",
            "fading",
        ),
        "handler": _qa_novelty_decay,
    },
    "experiment_verdict": {
        "label": "Experiment verdict, Night orders/user lift & Holm p-value",
        "keywords": (
            "night orders per",
            "night orders/user",
            "assigned user",
            "free_delivery",
            "free delivery",
            "experiment",
            "verdict",
            "holm",
            "multiplicity",
            "total cm1",
            "cm1/user",
            "cm1 per user",
            "lift",
        ),
        "handler": _qa_experiment_verdict,
    },
    "city_night_cm2": {
        "label": "City ranking by Night CM2/order & loss share",
        "keywords": (
            "most negative",
            "worst city",
            "city ranking",
            "per night order",
            "night cm2 by city",
            "share of night loss",
            "loss share",
        ),
        "handler": _qa_city_night_cm2,
    },
    "net_gmv_city": {
        "label": "Net GMV ranking by city since launch",
        "keywords": (
            "net gmv",
            "gmv minus refund",
            "gmv by city",
            "rank the cities",
            "city gmv",
        ),
        "handler": _qa_net_gmv_city,
    },
    "night_share": {
        "label": "Night share of orders (%) since launch",
        "keywords": (
            "night share",
            "share of orders",
            "share of delivered",
            "% of orders",
            "percentage of orders",
        ),
        "handler": _qa_night_share,
    },
    "aov": {
        "label": "Average Order Value (AOV) — Night vs. Day",
        "keywords": (
            "aov",
            "average order value",
            "order value",
            "basket size",
        ),
        "handler": _qa_aov,
    },
    "on_time": {
        "label": "On-time delivery % — Night vs. Day",
        "keywords": (
            "on-time",
            "on time",
            "ontime",
            "promised",
            "sla",
        ),
        "handler": _qa_on_time,
    },
    "refund_rate": {
        "label": "Refund rate & refunded GMV — Night vs. Day",
        "keywords": (
            "refund rate",
            "refunded gmv",
            "refunds",
            "refund",
        ),
        "handler": _qa_refund_rate,
    },
    "night_repeat_rate": {
        "label": "Night repeat rate (>= 2 Night orders)",
        "keywords": (
            "repeat rate",
            "repeat",
            ">= 2",
            ">=2",
            "two or more",
        ),
        "handler": _qa_night_repeat_rate,
    },
    "duplicates": {
        "label": "Duplicate order rows removed",
        "keywords": (
            "duplicate",
            "duplicates",
            "dedup",
            "rows removed",
        ),
        "handler": _qa_duplicates,
    },
    "utc_timestamps": {
        "label": "Raw rows stamped in UTC",
        "keywords": (
            "utc",
            "timestamp",
            "timestamps",
            "legacy_pos",
        ),
        "handler": _qa_utc_timestamps,
    },
    "data_quality": {
        "label": "Data quality summary",
        "keywords": (
            "data quality",
            "cleaning summary",
            "qa report",
            "test orders",
            "cancelled orders",
        ),
        "handler": _qa_data_quality,
    },
    "unit_economics": {
        "label": "Overall Night vs. Day unit economics & CM2/order",
        "keywords": (
            "unit economics",
            "cm2",
            "cm1",
            "contribution margin",
            "store cost",
            "store_nights",
            "profitability",
            "margin",
            "night vs day",
            "night vs. day",
        ),
        "handler": _qa_unit_economics,
    },
    "total_delivered_orders": {
        "label": "Total delivered orders after cleaning (all 16 weeks)",
        "keywords": (
            "total delivered",
            "delivered orders",
            "how many delivered",
            "all 16 weeks",
            "16 weeks",
            "total orders",
        ),
        "handler": _qa_total_delivered_orders,
    },
}


def match_qa_intent(query: str) -> str | None:
    """Match a natural-language question to an INTENTS key using keyword phrase scoring."""
    q = query.strip().lower()
    if not q:
        return None

    best_key: str | None = None
    best_score = 0
    for key, spec in INTENTS.items():
        matched = [kw for kw in spec["keywords"] if kw in q]
        if not matched:
            continue
        score = sum(len(kw.split()) * 20 + len(kw) for kw in matched)
        if score > best_score:
            best_score = score
            best_key = key
    return best_key


def run_ask_the_data_query(
    query: str,
    *,
    orders_df: pd.DataFrame,
    store_nights_df: pd.DataFrame,
    exp_groups: list[str],
    exp_tables: dict[str, pd.DataFrame],
    exp_users: pd.DataFrame,
    forecast_tables: tuple[pd.DataFrame, pd.DataFrame],
    dq_df: pd.DataFrame,
    sidebar_cities: list[str] | None = None,
) -> dict | None:
    """Execute a deterministic Q&A query over processed datasets; returns None if unsupported."""
    intent_key = match_qa_intent(query)
    if intent_key is None:
        return None

    all_cities = sorted(orders_df["city"].unique().tolist())
    ctx = {
        "query": query,
        "orders_df": orders_df,
        "store_nights_df": store_nights_df,
        "exp_groups": exp_groups,
        "exp_tables": exp_tables,
        "exp_users": exp_users,
        "forecast_tables": forecast_tables,
        "dq_df": dq_df,
        "sidebar_cities": sidebar_cities if sidebar_cities is not None else all_cities,
        "all_cities": all_cities,
    }
    res = INTENTS[intent_key]["handler"](ctx)
    res["intent_key"] = intent_key
    return res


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

    tab_overview, tab_ue, tab_drill, tab_exp, tab_ask = st.tabs(
        ["Overview", "Unit economics", "Drill-down", "Experiment", "Ask the Data"]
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
    # Tab 5: Ask the Data (Bonus 3)
    # ------------------------------------------------------------------
    with tab_ask:
        st.caption(
            "Deterministic local query engine over processed Parquet/CSV outputs using pandas/pyarrow — "
            "no external API keys, no raw SQL execution, and no hardcoded answers."
        )

        if "ask_chat_history" not in st.session_state:
            st.session_state["ask_chat_history"] = []

        pending_query: str | None = None

        hdr_col, clr_col = st.columns([5, 1])
        with hdr_col:
            st.markdown("**Starter questions**")
        with clr_col:
            if st.button("Clear chat", key="ask_clear_btn", width="stretch"):
                st.session_state["ask_chat_history"] = []

        btn_cols_1 = st.columns(4)
        for idx, q_text in enumerate(STARTER_QUESTIONS[:4]):
            with btn_cols_1[idx]:
                if st.button(q_text, key=f"ask_starter_{idx}", width="stretch"):
                    pending_query = q_text
        btn_cols_2 = st.columns(4)
        for idx, q_text in enumerate(STARTER_QUESTIONS[4:8]):
            with btn_cols_2[idx]:
                if st.button(q_text, key=f"ask_starter_{idx + 4}", width="stretch"):
                    pending_query = q_text

        chat_container = st.container()
        chat_prompt = st.chat_input(
            "Ask a question about Zippto night delivery...",
            key="ask_chat_input",
        )
        if chat_prompt and chat_prompt.strip():
            pending_query = chat_prompt.strip()

        if pending_query:
            forecast_tables = get_forecast_tables()
            dq_df = get_data_quality_table()
            exp_users = get_exp_user_summary()
            qa_result = run_ask_the_data_query(
                pending_query,
                orders_df=orders_df,
                store_nights_df=store_nights_df,
                exp_groups=exp_groups,
                exp_tables=exp_tables,
                exp_users=exp_users,
                forecast_tables=forecast_tables,
                dq_df=dq_df,
                sidebar_cities=sel_cities,
            )
            if qa_result is None:
                st.session_state["ask_chat_history"].append(
                    {
                        "question": pending_query,
                        "supported": False,
                        "topic": None,
                        "answer": None,
                        "scope": None,
                        "table": None,
                        "chart": None,
                        "sql": None,
                        "sources": None,
                    }
                )
            else:
                st.session_state["ask_chat_history"].append(
                    {
                        "question": pending_query,
                        "supported": True,
                        "topic": qa_result["topic"],
                        "answer": qa_result["answer"],
                        "scope": qa_result["scope"],
                        "table": (
                            qa_result["table"].copy()
                            if qa_result["table"] is not None
                            else None
                        ),
                        "chart": qa_result["chart"],
                        "sql": qa_result["sql"],
                        "sources": qa_result["sources"],
                    }
                )

        with chat_container:
            if not st.session_state["ask_chat_history"]:
                with st.chat_message("assistant"):
                    st.markdown(
                        "Ask a question about Zippto Night Owl delivery performance, unit economics, "
                        "experiment results, or the 4-week forecast.\n\n"
                        "**Example topics:**\n"
                        "- Total delivered orders & night order share\n"
                        "- Night vs. Day unit economics, CM2/order & city rankings\n"
                        "- On-time delivery %, AOV, repeat rate & refund rate\n"
                        "- Free-delivery experiment verdict, novelty decay & cannibalization\n"
                        "- 4-week Night demand forecast & data quality summary"
                    )
            else:
                for idx, turn in enumerate(st.session_state["ask_chat_history"]):
                    with st.chat_message("user"):
                        st.markdown(turn["question"])
                    with st.chat_message("assistant"):
                        if not turn["supported"]:
                            supported_list = "\n".join(
                                f"- {spec['label']}" for spec in INTENTS.values()
                            )
                            st.info(
                                "I couldn't match that question to a supported metric. "
                                "Try one of these supported topics:\n\n" + supported_list
                            )
                        else:
                            st.subheader(turn["topic"])
                            st.markdown(turn["answer"])
                            st.caption(f"Sidebar filters applied: {turn['scope']}")
                            if turn["table"] is not None:
                                st.dataframe(
                                    turn["table"], width="stretch", hide_index=True
                                )
                            if turn["chart"] is not None:
                                st.plotly_chart(
                                    turn["chart"],
                                    width="stretch",
                                    key=f"ask_chart_{idx}",
                                )
                            with st.expander(
                                "View equivalent read-only DuckDB SQL", expanded=False
                            ):
                                st.caption(
                                    f"Computed locally in `pandas` from `{turn['sources']}`. "
                                    "Equivalent read-only DuckDB SQL:"
                                )
                                st.code(turn["sql"], language="sql")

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
