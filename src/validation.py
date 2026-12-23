"""Independent Stage B validation suite for Zippto Night Owl.

Independently verifies row conservation, cleaning invariants, store-night spine
totals, refund bounds, and recomputes Q1-Q12 in pure pandas to assert agreement
with DuckDB SQL within 0.01 tolerance.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
SQL_Q_PATH = BASE_DIR / "sql" / "03_q01_to_q12.sql"


def parse_named_queries(sql_text: str) -> dict[str, str]:
    import re
    pattern = re.compile(r"^--\s*===\s*([A-Z0-9_]+)\s*===\s*$", re.MULTILINE)
    matches = list(pattern.finditer(sql_text))
    queries: dict[str, str] = {}
    for i, m in enumerate(matches):
        name = m.group(1)
        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(sql_text)
        body = sql_text[start:end].strip()
        if body:
            queries[name] = body
    return queries


def main() -> None:
    checks: list[tuple[str, bool, str]] = []

    def record(name: str, passed: bool, detail: str) -> None:
        checks.append((name, bool(passed), detail))

    raw_orders = pd.read_csv(RAW_DIR / "orders.csv", dtype={"promo_code": "string"})
    dq_report = pd.read_csv(BASE_DIR / "reports" / "data_quality_report.csv")
    delivered = pd.read_parquet(PROCESSED_DIR / "orders_delivered.parquet")
    refunded = pd.read_parquet(PROCESSED_DIR / "orders_refunded.parquet")
    cancelled = pd.read_parquet(PROCESSED_DIR / "orders_cancelled.parquet")
    clean_all = pd.read_parquet(PROCESSED_DIR / "orders_clean.parquet")
    store_nights = pd.read_parquet(PROCESSED_DIR / "store_nights.parquet")
    exp_assign = pd.read_csv(RAW_DIR / "experiment_assignment.csv")
    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))

    # 1. Row conservation & unmapped city
    raw_cnt = len(raw_orders)
    clean_sum = len(delivered) + len(refunded) + len(cancelled)
    unmapped_city = int(dq_report.loc[dq_report["metric"] == "raw_city_unmapped", "value"].iloc[0])
    record(
        "row_conservation",
        raw_cnt == 340249 and len(clean_all) == 335647 and clean_sum == 335647 and unmapped_city == 0,
        f"raw={raw_cnt}, clean_all={len(clean_all)}, split_sum={clean_sum}, unmapped_city={unmapped_city}",
    )

    # 2. Zero duplicate order_ids, zero UTC leftovers, zero C_TEST_QA in clean tables
    dup_clean = clean_all["order_id"].duplicated().sum()
    tz_aware = getattr(clean_all["created_at_ist"].dtype, "tz", None) is not None
    c_test_cnt = (clean_all["customer_id"] == "C_TEST_QA").sum() + clean_all["is_test"].sum()
    record(
        "clean_invariants",
        dup_clean == 0 and not tz_aware and c_test_cnt == 0,
        f"dup_order_ids={dup_clean}, tz_aware={tz_aware}, test_rows={c_test_cnt}",
    )

    # 3. Max delivered IST date = 2026-11-22 (56 nights since launch)
    max_ist_date = pd.to_datetime(delivered["ist_date"]).max().date()
    n_nights = (max_ist_date - pd.Timestamp("2026-09-28").date()).days + 1
    record(
        "date_window_56_nights",
        str(max_ist_date) == "2026-11-22" and n_nights == 56,
        f"max_ist_date={max_ist_date}, nights_since_launch={n_nights}",
    )

    # 4. Refund integrity
    canc_linked = refunded["base_order_id"].isin(cancelled["order_id"]).sum()
    orphan_ref = (~refunded["base_order_id"].isin(delivered["order_id"])).sum()
    bounds_ok = ((delivered["refund_gmv"] >= 0) & (delivered["refund_gmv"] <= delivered["gmv"] + 1e-6)).all()
    ref_sum_raw = float(refunded["gmv"].abs().sum())
    ref_sum_deliv = float(delivered["refund_gmv"].sum())
    ref_diff = abs(ref_sum_raw - ref_sum_deliv)
    record(
        "refund_integrity",
        canc_linked == 0 and orphan_ref == 0 and bool(bounds_ok) and ref_diff < 0.01,
        f"canc_linked={canc_linked}, orphan={orphan_ref}, bounds_ok={bool(bounds_ok)}, sum_diff={ref_diff:.6f}",
    )

    # 5. Store-nights spine: 896 rows, 2,060,800 INR
    sn_rows = len(store_nights)
    sn_cost = float(store_nights["night_store_cost"].sum())
    sn_zero = int((store_nights["night_orders_count"] == 0).sum())
    expected_cost = 896 * float(cost_sheet["night_store_cost_per_store_per_night_inr"])
    record(
        "store_nights_spine",
        sn_rows == 896 and abs(sn_cost - expected_cost) < 0.01,
        f"rows={sn_rows}, total_cost={sn_cost:,.2f}, zero_order_store_nights={sn_zero}",
    )

    # 6. Independent pandas recomputation vs DuckDB SQL Q1-Q12 (tolerance 0.01)
    con = duckdb.connect(database=":memory:")
    queries = parse_named_queries(SQL_Q_PATH.read_text(encoding="utf-8"))
    sql_res = {k: con.execute(v).fetchdf() for k, v in queries.items()}

    sl = delivered[delivered["since_launch"]]
    sl_night = sl[sl["is_night"]]
    sl_day = sl[~sl["is_night"]]

    tol_failures: list[str] = []

    def check_close(label: str, pd_val: float, sql_val: float, tol: float = 0.01) -> None:
        if abs(pd_val - sql_val) > tol:
            tol_failures.append(f"{label}: pandas={pd_val} vs sql={sql_val}")

    # Q1
    check_close("Q1", len(delivered), float(sql_res["Q1"].iloc[0, 0]))
    # Q2
    pd_q2 = sl.assign(net_gmv=sl["gmv"] - sl["refund_gmv"]).groupby("city")["net_gmv"].sum()
    for _, r in sql_res["Q2"].iterrows():
        check_close(f"Q2_{r['city']}", float(pd_q2[r["city"]]), float(r["net_gmv"]))
    # Q3
    check_close("Q3", len(sl_night) * 100.0 / len(sl), float(sql_res["Q3"]["night_share_pct"].iloc[0]))
    # Q4
    check_close("Q4_night", float(sl_night["gmv"].mean()), float(sql_res["Q4"].loc[sql_res["Q4"]["hour_band"] == "Night", "aov_gross_gmv"].iloc[0]))
    check_close("Q4_day", float(sl_day["gmv"].mean()), float(sql_res["Q4"].loc[sql_res["Q4"]["hour_band"] == "Day", "aov_gross_gmv"].iloc[0]))
    # Q5
    check_close("Q5_night", float((sl_night["delivered_minutes"] <= sl_night["promised_minutes"]).mean() * 100.0), float(sql_res["Q5"].loc[sql_res["Q5"]["hour_band"] == "Night", "on_time_pct"].iloc[0]))
    check_close("Q5_day", float((sl_day["delivered_minutes"] <= sl_day["promised_minutes"]).mean() * 100.0), float(sql_res["Q5"].loc[sql_res["Q5"]["hour_band"] == "Day", "on_time_pct"].iloc[0]))
    # Q6
    pd_cm2_night = (float(sl_night["cm1"].sum()) - sn_cost) / len(sl_night)
    pd_cm2_day = float(sl_day["cm1"].sum()) / len(sl_day)
    check_close("Q6_night", pd_cm2_night, float(sql_res["Q6"].loc[sql_res["Q6"]["hour_band"] == "Night", "cm2_per_order"].iloc[0]))
    check_close("Q6_day", pd_cm2_day, float(sql_res["Q6"].loc[sql_res["Q6"]["hour_band"] == "Day", "cm2_per_order"].iloc[0]))
    # Q7
    sn_by_city = store_nights.groupby("city")["night_store_cost"].sum()
    for _, r in sql_res["Q7"].iterrows():
        c = r["city"]
        c_df = sl_night[sl_night["city"] == c]
        pd_c_cm2 = (float(c_df["cm1"].sum()) - float(sn_by_city[c])) / len(c_df)
        check_close(f"Q7_{c}", pd_c_cm2, float(r["cm2_per_night_order"]))
    # Q8
    cust_counts = sl_night.groupby("customer_id").size()
    check_close("Q8", float((cust_counts >= 2).mean() * 100.0), float(sql_res["Q8"]["night_repeat_rate_pct"].iloc[0]))
    # Q9
    check_close("Q9_night", float(sl_night["refund_gmv"].sum() * 100.0 / sl_night["gmv"].sum()), float(sql_res["Q9"].loc[sql_res["Q9"]["hour_band"] == "Night", "refund_rate_pct"].iloc[0]))
    check_close("Q9_day", float(sl_day["refund_gmv"].sum() * 100.0 / sl_day["gmv"].sum()), float(sql_res["Q9"].loc[sql_res["Q9"]["hour_band"] == "Day", "refund_rate_pct"].iloc[0]))
    # Q10
    check_close("Q10", float(len(raw_orders) - raw_orders["order_id"].nunique()), float(sql_res["Q10"]["total_duplicate_rows_removed"].iloc[0]))
    # Q11
    raw_utc = int(raw_orders["created_at"].astype(str).str.strip().str.endswith("Z").sum())
    check_close("Q11", float(raw_utc), float(sql_res["Q11"]["raw_utc_rows_z"].iloc[0]))
    # Q12
    valid_exp = exp_assign[exp_assign["customer_id"] != "C_TEST_QA"].copy()
    u_night = sl_night.groupby("customer_id").size().rename("night_orders")
    merged_exp = valid_exp.merge(u_night, on="customer_id", how="left").fillna({"night_orders": 0})
    grp_means = merged_exp.groupby("experiment_group")["night_orders"].mean()
    pd_lift = (float(grp_means["free_delivery"]) - float(grp_means["control"])) * 100.0 / float(grp_means["control"])
    check_close("Q12_fd", float(grp_means["free_delivery"]), float(sql_res["Q12"].loc[sql_res["Q12"]["experiment_group"] == "free_delivery", "night_orders_per_user"].iloc[0]))
    check_close("Q12_ctrl", float(grp_means["control"]), float(sql_res["Q12"].loc[sql_res["Q12"]["experiment_group"] == "control", "night_orders_per_user"].iloc[0]))
    check_close("Q12_lift", pd_lift, float(sql_res["Q12"]["lift_pct"].iloc[0]))

    record(
        "pandas_vs_sql_q1_to_q12",
        len(tol_failures) == 0,
        "All Q1-Q12 metrics match within 0.01" if not tol_failures else "; ".join(tol_failures),
    )

    print("=== 4. Validation Pass/Fail Summary ===")
    all_passed = True
    for name, passed, detail in checks:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_passed = False
        print(f"[{status}] {name}: {detail}")

    if not all_passed:
        sys.exit(1)


if __name__ == "__main__":
    main()
