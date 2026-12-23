"""Stage A cleaning pipeline for Zippto Night Owl.

Validates duplicate order_id consistency after standardizing city and IST
timestamps, executes sql/01_cleaning.sql in DuckDB, exports cleaned parquet
tables (without Stage B margin/cost columns), and writes
reports/data_quality_report.csv.
"""

from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
SQL_PATH = BASE_DIR / "sql" / "01_cleaning.sql"
REPORTS_DIR = BASE_DIR / "reports"
DQ_REPORT_PATH = REPORTS_DIR / "data_quality_report.csv"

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


def check_duplicate_order_id_consistency(raw_orders_path: Path) -> bool:
    """Check if duplicate order_id rows match on all columns except source_system
    after standardizing city and IST timestamp.

    Returns True if all duplicate order_id groups match on every non-source_system
    column; prints differing columns, row counts, and up to 5 sample pairs and
    returns False otherwise.
    """
    df = pd.read_csv(raw_orders_path, dtype={"promo_code": "string"})
    df["city_clean"] = df["city"].astype(str).str.strip().str.lower().map(CITY_MAP)

    s = df["created_at"].astype(str).str.strip()
    is_z = s.str.endswith("Z")
    ist = pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    ist.loc[is_z] = pd.to_datetime(s[is_z], utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    ist.loc[~is_z] = pd.to_datetime(s[~is_z])
    df["created_at_ist"] = ist

    dedup_exact = df.drop_duplicates(keep="first")
    dup_rows = dedup_exact[dedup_exact.duplicated(subset=["order_id"], keep=False)].sort_values("order_id")

    check_cols = [
        c for c in dedup_exact.columns
        if c not in ("order_id", "city", "created_at", "source_system")
    ]

    diff_counts: dict[str, int] = {}
    diff_oids: dict[str, list[str]] = {}
    for oid, grp in dup_rows.groupby("order_id", sort=False):
        for col in check_cols:
            vals = grp[col].astype("string").fillna("__NULL__")
            if vals.nunique() > 1:
                diff_counts[col] = diff_counts.get(col, 0) + 1
                diff_oids.setdefault(col, []).append(str(oid))

    print("=== 1. Duplicate order_id Consistency Check ===")
    print(f"Repeated order_id rows (after exact dedup): {len(dup_rows):,} ({dup_rows['order_id'].nunique():,} unique order_ids)")
    if diff_counts:
        print("DIFFERENCES FOUND after standardizing city and IST timestamp:")
        for col, cnt in diff_counts.items():
            print(f"  - {col}: {cnt:,} differing order_id groups")
            sample_oids = diff_oids[col][:5]
            sample_df = dup_rows[dup_rows["order_id"].isin(sample_oids)][
                ["order_id", "source_system", "city", "city_clean", "created_at", "created_at_ist", col]
            ]
            print(sample_df.to_string(index=False))
        return False

    print("PASS: All duplicate order_id rows match on every column except source_system after standardizing city and IST timestamp.")
    return True


def build_quality_report(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Compute Stage A data quality metrics and reconciliation rows."""
    queries = [
        ("raw_orders_total", "Total raw rows in orders.csv", "SELECT COUNT(*) FROM orders_raw"),
        ("raw_utc_rows_z", "Raw rows stamped in UTC (Z suffix)", "SELECT COUNT(*) FROM orders_standardized WHERE is_utc_raw"),
        ("raw_utc_rows_legacy_pos", "Raw rows from legacy_pos", "SELECT COUNT(*) FROM orders_raw WHERE source_system = 'legacy_pos'"),
        ("raw_city_non_standard", "Raw rows with non-standard city spelling/casing", "SELECT COUNT(*) FROM orders_standardized WHERE raw_city != city"),
        ("raw_city_unmapped", "Raw rows with unmapped city", "SELECT COUNT(*) FROM orders_standardized WHERE city IS NULL"),
        ("exact_duplicates_removed", "Exact duplicate rows removed (Stage 1)", "SELECT (SELECT COUNT(*) FROM orders_standardized) - (SELECT COUNT(*) FROM orders_exact_dedup)"),
        ("after_exact_dedup", "Rows remaining after exact deduplication", "SELECT COUNT(*) FROM orders_exact_dedup"),
        ("order_id_duplicates_removed", "Conflicting-format duplicate order_id rows removed (Stage 2)", "SELECT (SELECT COUNT(*) FROM orders_exact_dedup) - (SELECT COUNT(*) FROM orders_dedup)"),
        ("total_duplicates_removed", "Total duplicate rows removed (Stage 1 + Stage 2)", "SELECT (SELECT COUNT(*) FROM orders_standardized) - (SELECT COUNT(*) FROM orders_dedup)"),
        ("after_all_dedup", "Unique order_id rows after all deduplication", "SELECT COUNT(*) FROM orders_dedup"),
        ("test_orders_removed", "Test orders removed (is_test = TRUE, post-dedup)", "SELECT COUNT(*) FROM orders_dedup WHERE is_test"),
        ("clean_orders_total", "Clean non-test rows across all statuses", "SELECT COUNT(*) FROM orders_clean"),
        ("clean_delivered_total", "Clean DELIVERED orders (all 16 weeks)", "SELECT COUNT(*) FROM orders_delivered"),
        ("clean_refunded_total", "Clean REFUNDED rows (all 16 weeks)", "SELECT COUNT(*) FROM orders_refunded"),
        ("clean_cancelled_total", "Clean CANCELLED orders (all 16 weeks)", "SELECT COUNT(*) FROM orders_cancelled"),
        ("clean_delivered_since_launch", "Clean DELIVERED orders since launch (>= 2026-09-28 00:00 IST)", "SELECT COUNT(*) FROM orders_delivered WHERE since_launch"),
        ("clean_delivered_night_since_launch", "Clean DELIVERED night orders since launch (00:00-03:59 IST)", "SELECT COUNT(*) FROM orders_delivered WHERE since_launch AND is_night"),
        ("clean_delivered_day_since_launch", "Clean DELIVERED day orders since launch (04:00-23:59 IST)", "SELECT COUNT(*) FROM orders_delivered WHERE since_launch AND NOT is_night"),
        ("cancelled_ist_hour_4", "Clean CANCELLED orders in IST hour 4", "SELECT COUNT(*) FROM orders_cancelled WHERE ist_hour = 4"),
        ("cancelled_ist_hour_5", "Clean CANCELLED orders in IST hour 5", "SELECT COUNT(*) FROM orders_cancelled WHERE ist_hour = 5"),
        ("refund_raw_rows", "Raw REFUNDED rows", "SELECT COUNT(*) FROM orders_standardized WHERE status = 'REFUNDED'"),
        ("refund_after_exact_dedup", "REFUNDED rows after exact dedup", "SELECT COUNT(*) FROM orders_exact_dedup WHERE status = 'REFUNDED'"),
        ("refund_unique_clean", "Clean unique REFUNDED rows (after order_id dedup)", "SELECT COUNT(*) FROM orders_refunded"),
        ("refund_linked_to_delivered_raw_rows", "Raw non-REFUNDED rows matching refunded base_order_id (audit 10,112)", "SELECT COUNT(*) FROM orders_standardized WHERE status != 'REFUNDED' AND order_id IN (SELECT DISTINCT base_order_id FROM orders_standardized WHERE status = 'REFUNDED')"),
        ("refund_orphan_clean", "Clean REFUNDED rows without matching DELIVERED order", "SELECT COUNT(*) FROM orders_refunded r LEFT JOIN orders_delivered d ON r.base_order_id = d.order_id WHERE d.order_id IS NULL"),
    ]
    rows = []
    for metric, description, sql in queries:
        val = con.execute(sql).fetchone()[0]
        rows.append({"metric": metric, "value": int(val), "description": description})
    return pd.DataFrame(rows)


def main() -> None:
    raw_orders_path = RAW_DIR / "orders.csv"
    if not check_duplicate_order_id_consistency(raw_orders_path):
        print("\nSTOPPING before choosing a tie-break due to differing columns in duplicate order_id groups.")
        sys.exit(1)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(database=":memory:")
    sql_text = SQL_PATH.read_text(encoding="utf-8")
    con.execute(sql_text)

    # Export cleaned tables to Parquet (without Stage B margin/cost columns)
    for table_name in ("orders_clean", "orders_delivered", "orders_refunded", "orders_cancelled"):
        out_path = PROCESSED_DIR / f"{table_name}.parquet"
        con.execute(f"COPY {table_name} TO '{out_path.as_posix()}' (FORMAT PARQUET)")

    # Print 10,112 vs 10,128 DELIVERED refund reconciliation
    print("\n=== 2. 10,112 vs 10,128 DELIVERED Refund Reconciliation ===")
    recon = con.execute("""
        SELECT
            (SELECT COUNT(*) FROM orders_standardized WHERE status = 'REFUNDED') AS raw_refunded_rows,
            (SELECT COUNT(*) FROM orders_exact_dedup WHERE status = 'REFUNDED') AS exact_dedup_refunded_rows,
            (SELECT COUNT(*) FROM orders_refunded) AS clean_unique_refunded_rows,
            (SELECT COUNT(*) FROM orders_standardized
             WHERE status != 'REFUNDED'
               AND order_id IN (SELECT DISTINCT base_order_id FROM orders_standardized WHERE status = 'REFUNDED')
            ) AS raw_non_refund_rows_matching_refund_base_id,
            (SELECT COUNT(*) FROM orders_delivered d
             INNER JOIN orders_refunded r ON d.order_id = r.base_order_id
            ) AS clean_delivered_orders_with_refund
    """).fetchdf()
    print(recon.to_string(index=False))

    # Print CANCELLED counts in IST hours 4-5 (and 0-6 for context)
    print("\n=== 3. CANCELLED Counts in IST Hours 4-5 (with Hours 0-6 Context) ===")
    canc_hours = con.execute("""
        SELECT ist_hour, COUNT(*) AS cancelled_orders
        FROM orders_cancelled
        WHERE ist_hour BETWEEN 0 AND 6
        GROUP BY ist_hour
        ORDER BY ist_hour
    """).fetchdf()
    print(canc_hours.to_string(index=False))
    canc_4_5 = con.execute("""
        SELECT COUNT(*) AS cancelled_hours_4_5
        FROM orders_cancelled
        WHERE ist_hour IN (4, 5)
    """).fetchone()[0]
    print(f"Total clean CANCELLED orders in IST hours 4-5: {canc_4_5}")

    # Write and print data_quality_report.csv
    dq_df = build_quality_report(con)
    dq_df.to_csv(DQ_REPORT_PATH, index=False)
    print(f"\n=== 4. Data Quality Report Summary ({DQ_REPORT_PATH.relative_to(BASE_DIR)}) ===")
    print(dq_df.to_string(index=False))

    # Verify Stage B columns are NOT in orders_delivered.parquet
    cols = con.execute(
        f"DESCRIBE SELECT * FROM read_parquet('{(PROCESSED_DIR / 'orders_delivered.parquet').as_posix()}')"
    ).fetchdf()["column_name"].tolist()
    print(f"\norders_delivered.parquet columns ({len(cols)}): {cols}")


if __name__ == "__main__":
    main()
