"""Stage B metrics runner for Zippto Night Owl.

Executes sql/02_unit_economics.sql and sql/03_q01_to_q12.sql in DuckDB,
writes reports/answers.md, and prints the Stage B summary.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
SQL_UE_PATH = BASE_DIR / "sql" / "02_unit_economics.sql"
SQL_Q_PATH = BASE_DIR / "sql" / "03_q01_to_q12.sql"
REPORTS_DIR = BASE_DIR / "reports"
ANSWERS_PATH = REPORTS_DIR / "answers.md"


def parse_named_queries(sql_text: str) -> dict[str, str]:
    """Split a SQL file delimited by `-- === <NAME> ===` into {name: sql}."""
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


def df_to_md(df: pd.DataFrame) -> str:
    """Render a DataFrame as a GitHub-flavored Markdown table."""
    if df.empty:
        return "_No rows returned._\n"
    headers = list(df.columns)
    lines = [
        "| " + " | ".join(str(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for _, row in df.iterrows():
        vals = [str(v).replace("\n", " ").replace("|", "\\|") for v in row.tolist()]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(database=":memory:")

    # 1. Run 02_unit_economics.sql
    ue_sql = SQL_UE_PATH.read_text(encoding="utf-8")
    con.execute(ue_sql)

    non_night_enabled_cnt = con.execute("SELECT COUNT(*) FROM check_non_night_enabled_orders").fetchone()[0]
    zero_order_sn_cnt = con.execute(
        "SELECT COUNT(*) FROM read_parquet('data/processed/store_nights.parquet') WHERE night_orders_count = 0"
    ).fetchone()[0]
    total_sn_cnt = con.execute("SELECT COUNT(*) FROM read_parquet('data/processed/store_nights.parquet')").fetchone()[0]

    # Delivered counts for IST hours 0-6
    deliv_hours_df = con.execute("""
        SELECT ist_hour, COUNT(*) AS delivered_orders
        FROM read_parquet('data/processed/orders_delivered.parquet')
        WHERE ist_hour BETWEEN 0 AND 6
        GROUP BY ist_hour
        ORDER BY ist_hour
    """).fetchdf()

    # Q12 assignment-table check
    exp_check = con.execute("""
        SELECT
            COUNT(*) AS total_rows,
            COUNT(DISTINCT customer_id) AS unique_customers,
            COUNT(*) - COUNT(DISTINCT customer_id) AS duplicate_customer_rows,
            COUNT(*) FILTER (WHERE customer_id = 'C_TEST_QA') AS c_test_qa_rows
        FROM read_csv('data/raw/experiment_assignment.csv', header = true, auto_detect = true)
    """).fetchdf()

    # 2. Run 03_q01_to_q12.sql
    q_sql_text = SQL_Q_PATH.read_text(encoding="utf-8")
    named_queries = parse_named_queries(q_sql_text)
    results: dict[str, pd.DataFrame] = {}
    for name, q in named_queries.items():
        results[name] = con.execute(q).fetchdf()

    # Sample 3 delivered orders since launch (1 day, 1 night, 1 refunded)
    sample_orders_df = con.execute("""
        (
            SELECT 'Day (non-refunded)' AS sample_type, order_id, city, ist_hour, gmv, discount, delivery_fee,
                   net_revenue, rider_cost, packaging_cost, allocated_night_store_cost, cm2, refund_gmv, cm2_adj_refund
            FROM read_parquet('data/processed/orders_delivered.parquet')
            WHERE since_launch AND NOT is_night AND NOT is_refunded
            ORDER BY order_id
            LIMIT 1
        )
        UNION ALL
        (
            SELECT 'Night (non-refunded)' AS sample_type, order_id, city, ist_hour, gmv, discount, delivery_fee,
                   net_revenue, rider_cost, packaging_cost, allocated_night_store_cost, cm2, refund_gmv, cm2_adj_refund
            FROM read_parquet('data/processed/orders_delivered.parquet')
            WHERE since_launch AND is_night AND NOT is_refunded
            ORDER BY order_id
            LIMIT 1
        )
        UNION ALL
        (
            SELECT 'Refunded (since launch)' AS sample_type, order_id, city, ist_hour, gmv, discount, delivery_fee,
                   net_revenue, rider_cost, packaging_cost, allocated_night_store_cost, cm2, refund_gmv, cm2_adj_refund
            FROM read_parquet('data/processed/orders_delivered.parquet')
            WHERE since_launch AND is_refunded
            ORDER BY order_id
            LIMIT 1
        )
    """).fetchdf()

    # Build concise Q1-Q12 summary table
    q1_val = int(results["Q1"].iloc[0, 0])
    q2_str = ", ".join(
        f"{r['city']} ({r['net_gmv']:,.2f})" for _, r in results["Q2"].iterrows()
    )
    q3_val = float(results["Q3"]["night_share_pct"].iloc[0])
    q4_night = float(results["Q4"].loc[results["Q4"]["hour_band"] == "Night", "aov_gross_gmv"].iloc[0])
    q4_day = float(results["Q4"].loc[results["Q4"]["hour_band"] == "Day", "aov_gross_gmv"].iloc[0])
    q5_night = float(results["Q5"].loc[results["Q5"]["hour_band"] == "Night", "on_time_pct"].iloc[0])
    q5_day = float(results["Q5"].loc[results["Q5"]["hour_band"] == "Day", "on_time_pct"].iloc[0])
    q5_eq_night = int(results["Q5"].loc[results["Q5"]["hour_band"] == "Night", "exact_boundary_orders"].iloc[0])
    q5_eq_day = int(results["Q5"].loc[results["Q5"]["hour_band"] == "Day", "exact_boundary_orders"].iloc[0])
    q6_night = float(results["Q6"].loc[results["Q6"]["hour_band"] == "Night", "cm2_per_order"].iloc[0])
    q6_day = float(results["Q6"].loc[results["Q6"]["hour_band"] == "Day", "cm2_per_order"].iloc[0])
    q6_night_adj = float(results["Q6"].loc[results["Q6"]["hour_band"] == "Night", "cm2_adj_refund_per_order"].iloc[0])
    q6_day_adj = float(results["Q6"].loc[results["Q6"]["hour_band"] == "Day", "cm2_adj_refund_per_order"].iloc[0])
    q7_city = str(results["Q7"].iloc[0]["city"])
    q7_val = float(results["Q7"].iloc[0]["cm2_per_night_order"])
    q8_val = float(results["Q8"]["night_repeat_rate_pct"].iloc[0])
    q9_night = float(results["Q9"].loc[results["Q9"]["hour_band"] == "Night", "refund_rate_pct"].iloc[0])
    q9_day = float(results["Q9"].loc[results["Q9"]["hour_band"] == "Day", "refund_rate_pct"].iloc[0])
    q10_val = int(results["Q10"]["total_duplicate_rows_removed"].iloc[0])
    q11_val = int(results["Q11"]["raw_utc_rows_z"].iloc[0])
    q12_fd = float(results["Q12"].loc[results["Q12"]["experiment_group"] == "free_delivery", "night_orders_per_user"].iloc[0])
    q12_ctrl = float(results["Q12"].loc[results["Q12"]["experiment_group"] == "control", "night_orders_per_user"].iloc[0])
    q12_lift = float(results["Q12"]["lift_pct"].iloc[0])

    concise_df = pd.DataFrame([
        ("Q1", "Delivered orders (all 16 weeks)", f"{q1_val:,}"),
        ("Q2", "Net GMV by city since launch (INR, ranked)", q2_str),
        ("Q3", "Night share of delivered orders since launch (%)", f"{q3_val:.4f}%"),
        ("Q4", "AOV (gross GMV) since launch (Night / Day)", f"Night: {q4_night:,.2f} | Day: {q4_day:,.2f}"),
        ("Q5", "On-time % (<= promised) since launch (Night / Day)", f"Night: {q5_night:.4f}% | Day: {q5_day:.4f}%"),
        ("Q6", "CM2 per order since launch (Night / Day, INR)", f"Night: {q6_night:,.2f} (adj: {q6_night_adj:,.2f}) | Day: {q6_day:,.2f} (adj: {q6_day_adj:,.2f})"),
        ("Q7", "City with most negative CM2 per night order", f"{q7_city} ({q7_val:,.2f} INR/order)"),
        ("Q8", "Night repeat rate (>=2 night orders, %)", f"{q8_val:.4f}%"),
        ("Q9", "Refund rate (refunded GMV / GMV, Night / Day)", f"Night: {q9_night:.4f}% | Day: {q9_day:.4f}%"),
        ("Q10", "Duplicate order rows removed", f"{q10_val:,}"),
        ("Q11", "Raw rows stamped in UTC", f"{q11_val:,}"),
        ("Q12", "Night orders/assigned user (free_delivery vs control, % lift)", f"free_delivery: {q12_fd:.6f} | control: {q12_ctrl:.6f} | lift: +{q12_lift:.4f}%"),
    ], columns=["Question", "Metric", "Answer"])

    # Write reports/answers.md
    md_parts = [
        "# Zippto Night Owl — Business Answers (Q1–Q12)\n",
        "## Notes & Data Integrity Checks\n",
        "- **Refund-inheritance note:** `REFUNDED` rows inherit `city`, `created_at_ist`, `is_night`, and `since_launch` from their original `DELIVERED` base order via `base_order_id = order_id`.\n",
        f"- **Full-refund sensitivity note:** Primary Q6/Q7 use the literal `cost_sheet.json` formula `net_revenue = 0.22 * (gmv - discount) + delivery_fee`. Under full-refund sensitivity (`cm2_adj_refund = cm2 - 0.22 * refund_gmv`), Night CM2/order is `{q6_night_adj:,.2f}` INR and Day CM2/order is `{q6_day_adj:,.2f}` INR.\n",
        f"- **Non-`night_enabled` night-order check:** `{non_night_enabled_cnt}` delivered night orders since launch came from stores with `night_enabled = FALSE`.\n",
        f"- **Store-nights spine:** `{total_sn_cnt}` store-nights (`16` night-enabled stores × `56` nights `2026-09-28..2026-11-22`), with `{zero_order_sn_cnt}` zero-order store-nights.\n",
        f"- **Q5 `=` boundary count:** `delivered_minutes = promised_minutes` occurs on `{q5_eq_night:,}` Night orders and `{q5_eq_day:,}` Day orders since launch.\n",
        "\n### Q12 Assignment-Table Check\n",
        df_to_md(exp_check),
        "\n### Delivered Order Counts for IST Hours 0–6\n",
        df_to_md(deliv_hours_df),
        "\n## Concise Answer Table (Q1–Q12)\n",
        df_to_md(concise_df),
        "\n## Detailed Queries & Results\n",
    ]
    for name, q in named_queries.items():
        md_parts.append(f"### {name}\n\n```sql\n{q}\n```\n\n{df_to_md(results[name])}\n")

    ANSWERS_PATH.write_text("\n".join(md_parts), encoding="utf-8")

    # Print requested Stage B items (1, 2, 3, 5, 6; validation.py prints item 4)
    print("=== 1. Integrity & Boundary Checks ===")
    print(f"Non-night_enabled delivered night orders since launch: {non_night_enabled_cnt}")
    print(f"Q5 '=' boundary count (delivered_minutes == promised_minutes): Night={q5_eq_night:,}, Day={q5_eq_day:,}, Total={q5_eq_night + q5_eq_day:,}")
    print(f"Q12 assignment-table check: {exp_check.to_dict(orient='records')[0]}")
    print(f"Store-nights spine: {total_sn_cnt} rows, 0-order store-nights: {zero_order_sn_cnt}")

    print("\n=== 2. Delivered Order Counts for IST Hours 0-6 ===")
    print(deliv_hours_df.to_string(index=False))

    print("\n=== 3. Concise Q1-Q12 Answer Table ===")
    print(concise_df.to_string(index=False))
    print("\n--- Q10 Dynamic Overlap Breakdown ---")
    print(results["Q10_BREAKDOWN"].to_string(index=False))

    print("\n=== 5. SQL Margin Spine Explanation ===")
    print(
        "sql/02_unit_economics.sql builds store_nights.parquet as a full Cartesian spine of all 16 night_enabled "
        "stores x 56 nights (2026-09-28..2026-11-22 = 896 store-nights, 2,300 INR/night = 2,060,800 INR total), "
        "left-joining delivered night orders so 0-order store-nights are preserved. Order rows receive rider_cost by "
        "ist_hour, packaging_cost=7.0, net_revenue=0.22*(gmv-discount)+delivery_fee, cm1, and allocated_night_store_cost "
        "(2300/store_night_orders for night orders since launch, 0 otherwise). Q6 and Q7 pull total night store cost "
        "directly from store_nights.parquet rather than summing order rows."
    )

    print("\n=== 6. Step-by-Step Margin Calculation for 3 Sample Delivered Orders Since Launch ===")
    print(sample_orders_df.to_string(index=False))


if __name__ == "__main__":
    main()
