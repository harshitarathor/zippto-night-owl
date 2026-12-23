"""Reusable data audit script for the Zippto Night Owl dataset.

Reads raw files from data/raw/ without modifying them and writes a structured
audit report to reports/data_audit.md.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

# Relative paths from project root
BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
REPORTS_DIR = BASE_DIR / "reports"
REPORT_PATH = REPORTS_DIR / "data_audit.md"

IST_OFFSET = pd.Timedelta(hours=5, minutes=30)
LAUNCH_IST = pd.Timestamp("2026-09-28 00:00:00")


def md_table(headers: list[str], rows: list[list[object]]) -> str:
    """Render a list of rows as a GitHub-flavored Markdown table."""
    if not rows:
        return "_No rows to display._\n"
    header_line = "| " + " | ".join(str(h) for h in headers) + " |"
    sep_line = "| " + " | ".join("---" for _ in headers) + " |"
    body_lines = [
        "| " + " | ".join(str(c).replace("\n", " ").replace("|", "\\|") for c in row) + " |"
        for row in rows
    ]
    return "\n".join([header_line, sep_line, *body_lines]) + "\n"


def format_examples(df: pd.DataFrame, cols: list[str], n: int = 5) -> str:
    """Format up to n example rows as a compact Markdown table."""
    if df.empty:
        return "_None found._\n"
    sub = df[cols].head(n).copy()
    for c in sub.columns:
        sub[c] = sub[c].astype(str)
    return md_table(list(sub.columns), sub.values.tolist())


def classify_timestamp_pattern(val: object) -> str:
    """Classify a raw timestamp string into its structural format pattern."""
    if pd.isna(val):
        return "MISSING"
    s = str(val).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", s):
        return "YYYY-MM-DDTHH:MM:SSZ (ISO-8601 UTC)"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}", s):
        return "YYYY-MM-DDTHH:MM:SS+HH:MM (ISO-8601 offset)"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", s):
        return "YYYY-MM-DD HH:MM:SS (naive)"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return "YYYY-MM-DD (date only)"
    return f"OTHER ({s[:25]})"


def infer_dates(series: pd.Series) -> tuple[str, str]:
    """Return min and max parsed IST timestamps as strings, or N/A if not parseable."""
    s_str = series.dropna().astype(str).str.strip()
    if s_str.empty:
        return "N/A", "N/A"

    is_z = s_str.str.endswith("Z")
    parts: list[pd.Series] = []
    if is_z.any():
        z_parsed = pd.to_datetime(s_str[is_z], format="mixed", errors="coerce", utc=True).dt.tz_convert("Asia/Kolkata")
        parts.append(z_parsed)
    if (~is_z).any():
        naive_parsed = pd.to_datetime(s_str[~is_z], format="mixed", errors="coerce").dt.tz_localize("Asia/Kolkata")
        parts.append(naive_parsed)

    valid = pd.concat(parts).dropna() if parts else pd.Series(dtype="datetime64[ns, Asia/Kolkata]")
    if valid.empty:
        return "N/A", "N/A"
    return str(valid.min()), str(valid.max())


def build_inventory(tables: dict[str, pd.DataFrame], raw_files: list[Path]) -> str:
    """Section 1: File, schema, type, date-range, and missing-value inventory."""
    lines = ["## 1. Inventory\n"]

    file_rows = []
    for p in sorted(raw_files, key=lambda x: x.name.lower()):
        size_kb = round(p.stat().st_size / 1024, 2)
        if p.name in tables:
            df = tables[p.name]
            file_rows.append([p.name, f"{size_kb:,} KB", f"{len(df):,}", len(df.columns), "Tabular CSV"])
        else:
            file_rows.append([p.name, f"{size_kb:,} KB", "-", "-", "Reference / Docs"])
    lines.append("### 1.1 Raw Files\n")
    lines.append(md_table(["File", "Size", "Rows", "Columns", "Kind"], file_rows))

    lines.append("### 1.2 Column Schema, Types, Date Ranges & Missing Values\n")
    for fname, df in tables.items():
        lines.append(f"#### `{fname}` ({len(df):,} rows × {len(df.columns)} cols)\n")
        col_rows = []
        for col in df.columns:
            s = df[col]
            miss_cnt = int(s.isna().sum())
            miss_pct = (miss_cnt / len(df) * 100) if len(df) else 0.0
            dtype_str = str(s.dtype)
            if any(k in col.lower() for k in ("date", "_at")):
                min_v, max_v = infer_dates(s)
            elif pd.api.types.is_numeric_dtype(s):
                non_na = s.dropna()
                min_v = f"{non_na.min()}" if not non_na.empty else "N/A"
                max_v = f"{non_na.max()}" if not non_na.empty else "N/A"
            else:
                min_v, max_v = "-", "-"
            col_rows.append([col, dtype_str, f"{miss_cnt:,}", f"{miss_pct:.2f}%", min_v, max_v])
        lines.append(md_table(["Column", "Inferred Dtype", "Missing Count", "Missing %", "Min", "Max"], col_rows))
    return "\n".join(lines)


def build_keys_and_relationships(
    orders: pd.DataFrame,
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
    exp: pd.DataFrame,
) -> str:
    """Section 2: Primary-key uniqueness and foreign-key integrity."""
    lines = ["## 2. Keys & Relationships\n"]

    pk_checks = [
        ("customers.csv", "customer_id", customers),
        ("stores.csv", "store_id", stores),
        ("riders.csv", "rider_id", riders),
        ("experiment_assignment.csv", "customer_id", exp),
        ("orders.csv", "order_id", orders),
    ]
    pk_rows = []
    for tbl, col, df in pk_checks:
        total = len(df)
        non_null = int(df[col].notna().sum())
        nunique = int(df[col].nunique(dropna=True))
        extra_dups = non_null - nunique
        pk_rows.append([tbl, col, f"{total:,}", f"{nunique:,}", f"{extra_dups:,}", "Unique" if extra_dups == 0 else "Has duplicates"])
    lines.append("### 2.1 Primary Key Uniqueness\n")
    lines.append(md_table(["Table", "Key Column", "Total Rows", "Unique Non-Null Keys", "Repeated Key Rows", "Status"], pk_rows))

    fk_defs = [
        ("orders.customer_id -> customers.customer_id", orders, "customer_id", customers, "customer_id", "Q1-Q12"),
        ("orders.store_id -> stores.store_id", orders, "store_id", stores, "store_id", "Q6, Q7"),
        ("orders.rider_id -> riders.rider_id", orders, "rider_id", riders, "rider_id", "Q6, Q7"),
        ("orders.customer_id -> experiment_assignment.customer_id", orders, "customer_id", exp, "customer_id", "Q12"),
        ("experiment_assignment.customer_id -> customers.customer_id", exp, "customer_id", customers, "customer_id", "Q12"),
    ]
    fk_rows = []
    unmatched_details = []
    for label, child, c_col, parent, p_col, q_impact in fk_defs:
        valid_parent = set(parent[p_col].dropna().astype(str))
        non_null_child = child[child[c_col].notna()]
        unmatched_mask = ~non_null_child[c_col].astype(str).isin(valid_parent)
        unmatched_df = non_null_child[unmatched_mask]
        null_cnt = int(child[c_col].isna().sum())
        fk_rows.append([
            label,
            f"{len(child):,}",
            f"{null_cnt:,}",
            f"{len(unmatched_df):,}",
            f"{len(unmatched_df) / len(child) * 100:.2f}%",
            q_impact,
        ])
        if not unmatched_df.empty:
            cols = [c for c in ["order_id", "customer_id", "store_id", "rider_id", "status", "is_test"] if c in unmatched_df.columns]
            unmatched_details.append((label, unmatched_df, cols, q_impact))

    lines.append("### 2.2 Foreign Key Integrity\n")
    lines.append(md_table(["Relationship", "Child Rows", "Null FK", "Unmatched Non-Null FK", "Unmatched %", "Questions Affected"], fk_rows))

    for label, udf, cols, q_impact in unmatched_details:
        lines.append(f"**Issue — Unmatched FK: `{label}`** ({len(udf):,} rows, affects {q_impact})\n")
        lines.append("- **Proposed fix:** Inspect whether unmatched keys are test/internal records or missing dimension rows; exclude test records and decide whether to retain or impute orphan dimension keys.\n")
        lines.append(format_examples(udf, cols, 5))

    return "\n".join(lines)


def build_duplicates(orders: pd.DataFrame) -> tuple[str, dict[str, pd.Series]]:
    """Section 3: Exact duplicate rows vs. repeated order_id rows."""
    lines = ["## 3. Duplicates\n"]

    exact_dup_extra = orders.duplicated(keep="first")
    exact_dup_all = orders.duplicated(keep=False)

    # Group by order_id to separate exact duplicates, refund linkages, and conflicting non-refund repeats
    oid_counts = orders["order_id"].value_counts()
    repeated_oids = oid_counts[oid_counts > 1].index
    repeated_df = orders[orders["order_id"].isin(repeated_oids)].copy()

    # Non-refund repeated order_ids (ignoring exact duplicates by deduplicating exact rows first)
    dedup_exact = orders.drop_duplicates(keep="first")
    non_refund = dedup_exact[dedup_exact["status"].astype(str).str.upper() != "REFUNDED"]
    nr_counts = non_refund["order_id"].value_counts()
    conflicting_oids = nr_counts[nr_counts > 1].index
    conflicting_df = non_refund[non_refund["order_id"].isin(conflicting_oids)].sort_values("order_id")

    # Refund linkages: order_ids that have both REFUNDED and non-REFUNDED rows
    refund_oids = set(dedup_exact.loc[dedup_exact["status"].astype(str).str.upper() == "REFUNDED", "order_id"])
    non_refund_oids = set(non_refund["order_id"])
    linked_refund_oids = refund_oids & non_refund_oids

    summary_rows = [
        ["Exact duplicate rows (all columns identical, extra copies)", f"{int(exact_dup_extra.sum()):,}", f"{exact_dup_extra.sum() / len(orders) * 100:.2f}%", "Q1, Q10"],
        ["Exact duplicate rows (total rows involved, keep=False)", f"{int(exact_dup_all.sum()):,}", f"{exact_dup_all.sum() / len(orders) * 100:.2f}%", "Q1, Q10"],
        ["Repeated non-REFUNDED order_ids with differing columns (extra rows)", f"{len(conflicting_df) - len(conflicting_oids):,}", f"{(len(conflicting_df) - len(conflicting_oids)) / len(orders) * 100:.2f}%", "Q1, Q10"],
        ["Repeated non-REFUNDED order_ids (total rows involved)", f"{len(conflicting_df):,}", f"{len(conflicting_df) / len(orders) * 100:.2f}%", "Q1, Q10"],
        ["order_ids shared between non-REFUNDED and REFUNDED rows (expected refund link)", f"{len(linked_refund_oids):,}", "-", "Q2, Q6, Q9"],
    ]
    lines.append(md_table(["Category", "Count", "% of Raw Orders", "Questions Affected"], summary_rows))

    lines.append("### 3.1 Exact Duplicate Examples\n")
    lines.append("- **Proposed fix:** Drop exact duplicate rows (`drop_duplicates(keep='first')`).\n")
    lines.append(format_examples(
        orders[exact_dup_all].sort_values("order_id"),
        ["order_id", "customer_id", "store_id", "created_at", "status", "gmv", "is_test"],
        6,
    ))

    lines.append("### 3.2 Repeated `order_id` with Differing Columns (Non-Refund)\n")
    if not conflicting_df.empty:
        diff_cols_counter: dict[str, int] = {}
        compare_cols = [c for c in orders.columns if c != "order_id"]
        for _, grp in conflicting_df.groupby("order_id"):
            for c in compare_cols:
                if grp[c].nunique(dropna=False) > 1:
                    diff_cols_counter[c] = diff_cols_counter.get(c, 0) + 1
        diff_rows = [[col, f"{cnt:,}"] for col, cnt in sorted(diff_cols_counter.items(), key=lambda x: -x[1])]
        lines.append("Columns that differ across repeated non-refund `order_id` groups:\n")
        lines.append(md_table(["Differing Column", "Conflicting order_id Groups"], diff_rows))
        lines.append("- **Proposed fix:** Confirm tie-breaker rule (e.g., keep latest/IST/non-null row) before deduplicating.\n")
        lines.append(format_examples(
            conflicting_df,
            ["order_id", "customer_id", "city", "created_at", "source_system", "status", "gmv", "delivered_minutes"],
            6,
        ))
    else:
        lines.append("_No non-refund repeated `order_id` rows with differing columns found._\n")

    flags = {
        "is_exact_dup_extra": exact_dup_extra,
        "is_exact_dup_any": exact_dup_all,
        "is_conflicting_oid": orders["order_id"].isin(conflicting_oids) & (orders["status"].astype(str).str.upper() != "REFUNDED"),
    }
    return "\n".join(lines), flags


def build_categories_and_special_rows(
    orders: pd.DataFrame,
    customers: pd.DataFrame,
    stores: pd.DataFrame,
    riders: pd.DataFrame,
) -> tuple[str, dict[str, pd.Series]]:
    """Section 4: City spellings, statuses, promo codes, refunds, and test orders."""
    lines = ["## 4. Categories & Special Rows\n"]

    # 4.1 City spellings
    lines.append("### 4.1 City Spellings & Casing\n")
    canonical_cities = set(stores["city"].dropna().unique())
    city_alias_map = {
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
    norm_city = orders["city"].astype(str).str.strip().str.lower().map(city_alias_map).fillna(orders["city"].astype(str).str.strip().str.title())
    city_counts = orders["city"].fillna("<MISSING>").value_counts()
    city_rows = []
    for val, cnt in city_counts.items():
        norm = city_alias_map.get(str(val).strip().lower(), str(val).strip().title())
        is_std = val in canonical_cities
        city_rows.append([repr(val), norm, f"{cnt:,}", f"{cnt / len(orders) * 100:.2f}%", "Standard" if is_std else "Non-standard"])
    lines.append(md_table(["Raw City Value", "Canonical City", "Orders", "%", "Flag"], city_rows))

    bad_city_mask = orders["city"].isna() | (~orders["city"].isin(canonical_cities))
    lines.append(f"**Issue — Non-standard city spellings/casing:** {int(bad_city_mask.sum()):,} rows ({bad_city_mask.sum() / len(orders) * 100:.2f}%), affects **Q2, Q7**.\n")
    lines.append("- **Proposed fix:** Strip whitespace and standardize casing (and map any aliases if present) to canonical city names.\n")
    lines.append(format_examples(orders[bad_city_mask], ["order_id", "store_id", "city", "status", "gmv"], 5))

    # Also check dimension tables for city variations
    dim_city_issues = []
    for name, df in [("customers.csv", customers), ("stores.csv", stores), ("riders.csv", riders)]:
        vals = sorted(df["city"].dropna().unique().tolist())
        dim_city_issues.append([name, ", ".join(repr(v) for v in vals)])
    lines.append("Dimension table distinct `city` values:\n")
    lines.append(md_table(["Table", "Distinct Cities"], dim_city_issues))

    # 4.2 Order statuses
    lines.append("### 4.2 Order Statuses\n")
    st_counts = orders["status"].fillna("<MISSING>").value_counts()
    st_rows = [[val, f"{cnt:,}", f"{cnt / len(orders) * 100:.2f}%"] for val, cnt in st_counts.items()]
    lines.append(md_table(["Status", "Rows", "%"], st_rows))

    # 4.3 Promo codes
    lines.append("### 4.3 Promo Codes\n")
    promo_counts = orders["promo_code"].fillna("<NONE>").value_counts()
    promo_rows = [[repr(val), f"{cnt:,}", f"{cnt / len(orders) * 100:.2f}%"] for val, cnt in promo_counts.items()]
    lines.append(md_table(["Promo Code", "Rows", "%"], promo_rows))

    # 4.4 Refund rows
    lines.append("### 4.4 Refund Rows & Linkage\n")
    refund_mask = orders["status"].astype(str).str.upper() == "REFUNDED"
    refund_df = orders[refund_mask].copy()
    non_refund_df = orders[~refund_mask]
    non_refund_oids = set(non_refund_df["order_id"].astype(str))
    refund_df["base_order_id"] = refund_df["order_id"].astype(str).str.removesuffix("-R")
    linked_mask = refund_df["base_order_id"].isin(non_refund_oids)
    orphan_refunds = refund_df[~linked_mask]
    multi_refund_oids = refund_df["base_order_id"].value_counts()
    multi_refund_oids = multi_refund_oids[multi_refund_oids > 1]

    # Check original order status for linked refunds
    orig_status_counts = non_refund_df[non_refund_df["order_id"].astype(str).isin(set(refund_df["base_order_id"]))]["status"].value_counts()
    orig_status_str = ", ".join(f"{k}: {v:,}" for k, v in orig_status_counts.items()) or "None"

    ref_summary = [
        ["Total REFUNDED rows", f"{len(refund_df):,}", f"{len(refund_df) / len(orders) * 100:.2f}%"],
        ["REFUNDED rows linked via `order_id` without `-R` suffix", f"{int(linked_mask.sum()):,}", f"{linked_mask.sum() / max(len(refund_df), 1) * 100:.2f}%"],
        ["Orphan REFUNDED rows (no matching original order_id)", f"{len(orphan_refunds):,}", f"{len(orphan_refunds) / max(len(refund_df), 1) * 100:.2f}%"],
        ["Base order_ids with >1 REFUNDED row (e.g., exact dup refunds)", f"{len(multi_refund_oids):,}", "-"],
        ["Original order statuses for linked refunds", orig_status_str, "-"],
    ]
    lines.append(md_table(["Metric", "Count", "%"], ref_summary))
    lines.append("- **Questions affected:** Q1 (exclude from delivered count), Q2, Q6, Q7, Q9 (net GMV / refund rate).\n")
    lines.append("- **Proposed fix:** Keep `REFUNDED` rows in a separate refund aggregate (or net by `order_id`) after removing exact duplicates; do not count `REFUNDED` rows as delivered orders.\n")
    lines.append(format_examples(refund_df, ["order_id", "customer_id", "city", "created_at", "status", "gmv", "discount", "delivery_fee"], 5))

    # 4.5 Test / internal orders
    lines.append("### 4.5 Test & Internal Orders\n")
    is_test_flag = orders["is_test"].fillna(False).astype(bool)
    suspect_pattern = (
        orders["customer_id"].astype(str).str.contains("test|internal|qa|demo", case=False, na=False)
        | orders["order_id"].astype(str).str.contains("test|internal|qa|demo", case=False, na=False)
        | orders["promo_code"].astype(str).str.contains("test|internal|qa|staff", case=False, na=False)
    )
    only_pattern_not_flag = suspect_pattern & ~is_test_flag

    test_rows = [
        ["Rows with `is_test == True`", f"{int(is_test_flag.sum()):,}", f"{is_test_flag.sum() / len(orders) * 100:.2f}%", "Q1-Q12"],
        ["Rows with test/internal pattern in ID/promo but `is_test == False`", f"{int(only_pattern_not_flag.sum()):,}", f"{only_pattern_not_flag.sum() / len(orders) * 100:.2f}%", "Q1-Q12"],
    ]
    lines.append(md_table(["Test Signal", "Rows", "%", "Questions Affected"], test_rows))
    lines.append("- **Proposed fix:** Exclude all `is_test == True` rows (and review any pattern-matched rows if present) before computing any business metrics.\n")
    lines.append(format_examples(orders[is_test_flag], ["order_id", "customer_id", "store_id", "city", "status", "gmv", "is_test"], 5))

    flags = {
        "is_bad_city": bad_city_mask,
        "is_refund": refund_mask,
        "is_test": is_test_flag,
    }
    return "\n".join(lines), flags


def build_timestamps(orders: pd.DataFrame) -> tuple[str, dict[str, pd.Series]]:
    """Section 5: Timestamp formats, UTC vs IST separation, and duration anomalies."""
    lines = ["## 5. Timestamps\n"]

    patterns = orders["created_at"].map(classify_timestamp_pattern)
    pat_counts = patterns.value_counts()
    pat_rows = [[pat, f"{cnt:,}", f"{cnt / len(orders) * 100:.2f}%"] for pat, cnt in pat_counts.items()]
    lines.append("### 5.1 Timestamp Format Patterns\n")
    lines.append(md_table(["Format Pattern", "Rows", "%"], pat_rows))

    # Cross-tab source_system vs format pattern
    lines.append("### 5.2 UTC vs. IST Identification (`source_system` × Format)\n")
    ct = pd.crosstab(orders["source_system"].fillna("<MISSING>"), patterns)
    ct_rows = []
    for src, row in ct.iterrows():
        ct_rows.append([src] + [f"{int(row[c]):,}" for c in ct.columns])
    lines.append(md_table(["source_system", *list(ct.columns)], ct_rows))

    utc_mask = orders["created_at"].astype(str).str.endswith("Z") | (orders["source_system"].astype(str) == "legacy_pos")
    # Distinguish strictly Z suffix vs legacy_pos
    z_suffix_mask = orders["created_at"].astype(str).str.strip().str.endswith("Z")
    legacy_pos_mask = orders["source_system"].astype(str) == "legacy_pos"

    lines.append(f"- Rows with `Z` UTC suffix: **{int(z_suffix_mask.sum()):,}** ({z_suffix_mask.sum() / len(orders) * 100:.2f}%)\n")
    lines.append(f"- Rows with `source_system == 'legacy_pos'`: **{int(legacy_pos_mask.sum()):,}** ({legacy_pos_mask.sum() / len(orders) * 100:.2f}%)\n")
    lines.append(f"- Rows where `Z` suffix and `legacy_pos` differ: **{int((z_suffix_mask ^ legacy_pos_mask).sum()):,}**\n")
    lines.append("- **How to tell UTC and IST apart:** UTC rows come from `legacy_pos` and carry ISO-8601 `T...Z` formatting, whereas IST rows come from `app` (or non-`Z` naive `YYYY-MM-DD HH:MM:SS` strings). Converting UTC rows by `+05:30` aligns them to IST.\n")
    lines.append("- **Questions affected:** Q3, Q4, Q5, Q6, Q7, Q8, Q9, Q11, Q12 (night vs. day & since-launch boundaries).\n")
    lines.append("- **Proposed fix:** Parse `Z`-suffixed (UTC) timestamps as UTC and convert to `Asia/Kolkata` (+05:30); parse naive `app` timestamps directly as `Asia/Kolkata`.\n")

    lines.append("Concrete UTC vs. IST examples:\n")
    utc_ex = orders[z_suffix_mask].head(3)
    ist_ex = orders[~z_suffix_mask].head(2)
    lines.append(format_examples(pd.concat([utc_ex, ist_ex]), ["order_id", "source_system", "created_at", "city", "status"], 5))

    # Duration anomalies
    lines.append("### 5.3 Order-to-Delivery Duration Anomalies\n")
    delivered = orders[orders["status"].astype(str).str.upper() == "DELIVERED"]
    neg_deliv = orders["delivered_minutes"] < 0
    zero_deliv = orders["delivered_minutes"] == 0
    extreme_deliv = orders["delivered_minutes"] > 120
    missing_deliv_on_delivered = (orders["status"].astype(str).str.upper() == "DELIVERED") & orders["delivered_minutes"].isna()
    bad_promised = orders["promised_minutes"] <= 0

    dur_rows = [
        ["`delivered_minutes < 0`", f"{int(neg_deliv.sum()):,}", f"{neg_deliv.sum() / len(orders) * 100:.3f}%", "Q5"],
        ["`delivered_minutes == 0`", f"{int(zero_deliv.sum()):,}", f"{zero_deliv.sum() / len(orders) * 100:.3f}%", "Q5"],
        ["`delivered_minutes > 120`", f"{int(extreme_deliv.sum()):,}", f"{extreme_deliv.sum() / len(orders) * 100:.3f}%", "Q5"],
        ["Missing `delivered_minutes` on DELIVERED orders", f"{int(missing_deliv_on_delivered.sum()):,}", f"{missing_deliv_on_delivered.sum() / max(len(delivered), 1) * 100:.3f}%", "Q5"],
        ["`promised_minutes <= 0`", f"{int(bad_promised.sum()):,}", f"{bad_promised.sum() / len(orders) * 100:.3f}%", "Q5"],
    ]
    lines.append(md_table(["Anomaly", "Rows", "%", "Questions Affected"], dur_rows))
    anom_dur = orders[neg_deliv | zero_deliv | extreme_deliv | missing_deliv_on_delivered | bad_promised]
    if not anom_dur.empty:
        lines.append("- **Proposed fix:** Confirm whether negative/zero/missing `delivered_minutes` on DELIVERED rows should be excluded from Q5 on-time % denominator or treated as late/invalid.\n")
        lines.append(format_examples(anom_dur, ["order_id", "status", "created_at", "promised_minutes", "delivered_minutes", "is_test"], 5))

    flags = {
        "is_utc": z_suffix_mask | legacy_pos_mask,
        "is_bad_duration": neg_deliv | zero_deliv | extreme_deliv | missing_deliv_on_delivered | bad_promised,
    }
    return "\n".join(lines), flags


def build_store_and_experiment_checks(
    orders: pd.DataFrame,
    stores: pd.DataFrame,
    exp: pd.DataFrame,
    customers: pd.DataFrame,
) -> str:
    """Section 6: Store night-launch checks, zero-order store-nights, and experiment checks."""
    lines = ["## 6. Store & Experiment Checks\n"]

    # Convert created_at to naive IST for audit inspection
    is_utc = orders["created_at"].astype(str).str.strip().str.endswith("Z") | (orders["source_system"].astype(str) == "legacy_pos")
    ist_ts = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
    ist_ts.loc[is_utc] = (
        pd.to_datetime(orders.loc[is_utc, "created_at"], format="mixed", utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
        .astype("datetime64[ns]")
    )
    ist_ts.loc[~is_utc] = (
        pd.to_datetime(orders.loc[~is_utc, "created_at"], format="mixed", errors="coerce")
        .astype("datetime64[ns]")
    )

    valid_orders = orders[
        (~orders["is_test"].fillna(False).astype(bool))
        & (orders["status"].astype(str).str.upper() == "DELIVERED")
    ].copy()
    valid_orders["ist_ts"] = ist_ts.loc[valid_orders.index]
    valid_orders = valid_orders.drop_duplicates(keep="first")
    valid_orders["is_night"] = (valid_orders["ist_ts"].dt.hour >= 0) & (valid_orders["ist_ts"].dt.hour < 4)
    valid_orders["since_launch"] = valid_orders["ist_ts"] >= LAUNCH_IST
    valid_orders["order_date"] = valid_orders["ist_ts"].dt.date

    max_date = valid_orders["ist_ts"].max().normalize()
    launch_nights = pd.date_range(LAUNCH_IST.normalize(), max_date, freq="D").date

    night_since_launch = valid_orders[valid_orders["is_night"] & valid_orders["since_launch"]]
    store_night_counts = night_since_launch.groupby(["store_id", "order_date"]).size()

    store_rows = []
    zero_store_nights_enabled = 0
    total_store_nights_enabled = 0
    non_enabled_with_night_orders = []

    for _, srow in stores.iterrows():
        sid = srow["store_id"]
        enabled = bool(srow["night_enabled"])
        s_all = valid_orders[valid_orders["store_id"] == sid]
        s_night = night_since_launch[night_since_launch["store_id"] == sid]
        first_order = str(s_all["ist_ts"].min()) if not s_all.empty else "N/A"
        last_order = str(s_all["ist_ts"].max()) if not s_all.empty else "N/A"
        first_night = str(s_night["ist_ts"].min()) if not s_night.empty else "N/A"
        zero_nights = sum(1 for d in launch_nights if store_night_counts.get((sid, d), 0) == 0)
        if enabled:
            total_store_nights_enabled += len(launch_nights)
            zero_store_nights_enabled += zero_nights
        elif len(s_night) > 0:
            non_enabled_with_night_orders.append((sid, len(s_night)))
        store_rows.append([
            sid,
            srow["city"],
            str(enabled),
            first_order[:19],
            last_order[:19],
            first_night[:19],
            f"{len(s_night):,}",
            f"{zero_nights} / {len(launch_nights)}",
        ])

    lines.append("### 6.1 Store Activity & Zero-Order Store-Nights (Since Launch)\n")
    lines.append(f"- Launch date: **{LAUNCH_IST.date()}**, Max IST date in delivered orders: **{max_date.date()}** (**{len(launch_nights)}** nights).\n")
    lines.append(f"- `night_enabled == True` stores: **{int(stores['night_enabled'].sum())}** of **{len(stores)}** total stores.\n")
    lines.append(f"- Total `night_enabled` store-nights since launch: **{total_store_nights_enabled:,}**; store-nights with **0** delivered night orders: **{zero_store_nights_enabled:,}** ({zero_store_nights_enabled / max(total_store_nights_enabled, 1) * 100:.2f}%). Affects **Q6, Q7**.\n")
    if non_enabled_with_night_orders:
        lines.append(f"- Note: `night_enabled == False` stores with night orders since launch: {non_enabled_with_night_orders}\n")
    lines.append(md_table(
        ["store_id", "city", "night_enabled", "First Delivered", "Last Delivered", "First Night Order", "Night Orders (Since Launch)", "Zero-Order Nights"],
        store_rows,
    ))

    # 6.2 Experiment checks
    lines.append("### 6.2 Experiment Assignment Checks\n")
    grp_counts = exp["experiment_group"].fillna("<MISSING>").value_counts()
    grp_rows = [[g, f"{cnt:,}", f"{cnt / len(exp) * 100:.2f}%"] for g, cnt in grp_counts.items()]
    lines.append(md_table(["experiment_group", "Rows", "%"], grp_rows))

    dup_exp_users = exp["customer_id"].value_counts()
    dup_exp_users = dup_exp_users[dup_exp_users > 1]
    conflicting_exp = exp[exp["customer_id"].isin(dup_exp_users.index)].groupby("customer_id")["experiment_group"].nunique()
    conflicting_exp = conflicting_exp[conflicting_exp > 1]

    assigned_set = set(exp["customer_id"].dropna().astype(str))
    unassigned_orders = orders[~orders["customer_id"].astype(str).isin(assigned_set)]
    unassigned_custs = customers[~customers["customer_id"].astype(str).isin(assigned_set)]
    assigned_dates = exp["assigned_at"].fillna("<MISSING>").value_counts().head(10)
    assigned_dates_str = ", ".join(f"{k}: {v:,}" for k, v in assigned_dates.items())

    exp_check_rows = [
        ["Duplicate `customer_id` rows in `experiment_assignment.csv`", f"{len(dup_exp_users):,}", "Q12"],
        ["Conflicting `experiment_group` for same `customer_id`", f"{len(conflicting_exp):,}", "Q12"],
        ["Orders from unassigned `customer_id`s", f"{len(unassigned_orders):,} ({unassigned_orders['customer_id'].nunique():,} users)", "Q12"],
        ["Customers in `customers.csv` not in `experiment_assignment.csv`", f"{len(unassigned_custs):,}", "Q12"],
        ["Top `assigned_at` values", assigned_dates_str, "Q12"],
    ]
    lines.append(md_table(["Check", "Result", "Questions Affected"], exp_check_rows))
    if not unassigned_orders.empty:
        lines.append("- **Proposed fix (unassigned orders):** Exclude unassigned users from Q12 per-assigned-user metrics (or confirm if they are test/pre-launch-only customers).\n")
        lines.append(format_examples(unassigned_orders, ["order_id", "customer_id", "created_at", "status", "is_test"], 5))

    return "\n".join(lines)


def build_numeric_anomalies(orders: pd.DataFrame) -> tuple[str, dict[str, pd.Series]]:
    """Section 7: Negative, zero, and extreme/outlier numeric values."""
    lines = ["## 7. Numeric Anomalies\n"]

    is_refund = orders["status"].astype(str).str.upper() == "REFUNDED"
    non_refund = orders[~is_refund]

    checks = [
        ("gmv <= 0 (non-REFUNDED rows)", (~is_refund) & (orders["gmv"] <= 0), "Q2, Q4, Q6, Q7, Q9"),
        ("gmv > 10,000 (extreme high GMV)", orders["gmv"] > 10000, "Q2, Q4, Q6, Q7"),
        ("discount < 0 (non-REFUNDED rows)", (~is_refund) & (orders["discount"] < 0), "Q6, Q7"),
        ("discount > gmv (non-REFUNDED, all)", (~is_refund) & (orders["discount"] > orders["gmv"]), "Q6, Q7"),
        ("discount > gmv (non-REFUNDED, non-test)", (~is_refund) & (~orders["is_test"].fillna(False).astype(bool)) & (orders["discount"] > orders["gmv"]), "Q6, Q7"),
        ("delivery_fee < 0 (non-REFUNDED rows)", (~is_refund) & (orders["delivery_fee"] < 0), "Q6, Q7"),
        ("delivery_fee > 200 (extreme fee)", orders["delivery_fee"] > 200, "Q6, Q7"),
        ("gmv >= 0 on REFUNDED rows (expected negative)", is_refund & (orders["gmv"] >= 0), "Q2, Q9"),
        ("promised_minutes <= 0", orders["promised_minutes"] <= 0, "Q5"),
        ("delivered_minutes < 0 or > 120", (orders["delivered_minutes"] < 0) | (orders["delivered_minutes"] > 120), "Q5"),
    ]

    anom_rows = []
    any_num_anom = pd.Series(False, index=orders.index)
    for label, mask, q_impact in checks:
        cnt = int(mask.sum())
        any_num_anom = any_num_anom | mask
        anom_rows.append([label, f"{cnt:,}", f"{cnt / len(orders) * 100:.3f}%", q_impact])
    lines.append(md_table(["Numeric Check", "Rows", "% of Orders", "Questions Affected"], anom_rows))

    # Summary quantiles for non-refund numeric columns
    num_cols = ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]
    q_rows = []
    for col in num_cols:
        s = non_refund[col].dropna()
        q_rows.append([
            col,
            f"{s.min():.2f}",
            f"{s.quantile(0.01):.2f}",
            f"{s.median():.2f}",
            f"{s.quantile(0.99):.2f}",
            f"{s.max():.2f}",
        ])
    lines.append("### 7.1 Non-Refund Numeric Distribution (Min / P1 / Median / P99 / Max)\n")
    lines.append(md_table(["Column", "Min", "P1", "Median", "P99", "Max"], q_rows))

    if any_num_anom.any():
        lines.append("### 7.2 Sample Numeric Anomalies\n")
        lines.append("- **Proposed fix:** Investigate extreme/negative non-refund values; cap or exclude corrupted rows after confirming with stakeholders.\n")
        lines.append(format_examples(orders[any_num_anom], ["order_id", "status", "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "is_test"], 5))

    return "\n".join(lines), {"is_numeric_anom": any_num_anom}


def build_issue_overlaps(orders: pd.DataFrame, flags: dict[str, pd.Series]) -> str:
    """Section 8: Multi-issue overlap counts on orders.csv."""
    lines = ["## 8. Issue Overlaps\n"]

    flag_df = pd.DataFrame({
        "exact_dup_extra": flags["is_exact_dup_extra"],
        "conflicting_oid": flags["is_conflicting_oid"],
        "bad_city": flags["is_bad_city"],
        "utc_timestamp": flags["is_utc"],
        "is_test": flags["is_test"],
        "bad_duration": flags["is_bad_duration"],
        "numeric_anom": flags["is_numeric_anom"],
        "is_refund": flags["is_refund"],
    }, index=orders.index)

    # For issue overlaps, separate data-quality issues from expected REFUNDED status
    dq_cols = ["exact_dup_extra", "conflicting_oid", "bad_city", "utc_timestamp", "is_test", "bad_duration", "numeric_anom"]
    dq_count = flag_df[dq_cols].sum(axis=1)

    lines.append(f"- Clean rows (0 data-quality flags): **{int((dq_count == 0).sum()):,}** ({(dq_count == 0).mean() * 100:.2f}%)\n")
    lines.append(f"- Rows with exactly 1 data-quality flag: **{int((dq_count == 1).sum()):,}** ({(dq_count == 1).mean() * 100:.2f}%)\n")
    lines.append(f"- Rows with 2+ data-quality flags (overlapping issues): **{int((dq_count >= 2).sum()):,}** ({(dq_count >= 2).mean() * 100:.2f}%)\n\n")

    combos = (
        flag_df[dq_cols]
        .apply(lambda r: " + ".join([c for c in dq_cols if r[c]]) or "CLEAN", axis=1)
        .value_counts()
        .head(15)
    )
    combo_rows = [[combo, f"{cnt:,}", f"{cnt / len(orders) * 100:.2f}%"] for combo, cnt in combos.items()]
    lines.append("### 8.1 Top Flag Combinations (Including Single & Overlapping Issues)\n")
    lines.append(md_table(["Issue Combination", "Rows", "% of Raw Orders"], combo_rows))

    return "\n".join(lines)


def build_open_questions() -> str:
    """Section 9: Ambiguous rules to clarify before cleaning/answering."""
    return """## 9. Open Questions for Me

1. **Exact 04:00:00 IST boundary (Q3–Q9, Q12):** Is `04:00:00` IST inclusive (`00:00:00 <= t <= 04:00:00`) or exclusive (`00:00:00 <= t < 04:00:00`)?
2. **Duplicate counting in Q10:** Should Q10 count only extra duplicate rows removed (`duplicated(keep='first')`), or also include any non-exact repeated `order_id` rows? Should duplicates among `is_test == True` or `REFUNDED` rows be counted in Q10 or excluded first?
3. **UTC counting in Q11:** Does Q11 ("raw rows have timestamps stamped in UTC") count all rows in raw `orders.csv` with `Z` / `legacy_pos` before deduplication and test-order removal?
4. **Refunded orders in Q2, Q6, Q7, Q9:** If a `REFUNDED` row is linked to a `CANCELLED` or non-`DELIVERED` order (if any), or occurs in a different hour/day than the original order, should refunds be attributed to the original order's timestamp/city or the refund row's timestamp/city?
5. **Duration anomalies in Q5:** For `DELIVERED` orders with missing, negative, zero, or extreme `delivered_minutes`, should they be excluded from the Q5 on-time % denominator or treated as late?
6. **Store-night end date in Q6 & Q7:** Should the night-store cost window end at the max date observed in `orders.csv`, or a fixed 16-week end date?
"""


def run_audit() -> None:
    """Execute the full read-only audit and write reports/data_audit.md."""
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    orders = pd.read_csv(RAW_DIR / "orders.csv", low_memory=False)
    customers = pd.read_csv(RAW_DIR / "customers.csv")
    stores = pd.read_csv(RAW_DIR / "stores.csv")
    riders = pd.read_csv(RAW_DIR / "riders.csv")
    exp = pd.read_csv(RAW_DIR / "experiment_assignment.csv")

    cost_sheet = json.loads((RAW_DIR / "cost_sheet.json").read_text(encoding="utf-8"))
    cost_rider = pd.read_csv(RAW_DIR / "cost_rider_by_hour.csv")

    tables = {
        "orders.csv": orders,
        "customers.csv": customers,
        "stores.csv": stores,
        "riders.csv": riders,
        "experiment_assignment.csv": exp,
        "cost_rider_by_hour.csv": cost_rider,
    }
    raw_files = list(RAW_DIR.iterdir())

    sec1 = build_inventory(tables, raw_files)
    sec2 = build_keys_and_relationships(orders, customers, stores, riders, exp)
    sec3, dup_flags = build_duplicates(orders)
    sec4, cat_flags = build_categories_and_special_rows(orders, customers, stores, riders)
    sec5, ts_flags = build_timestamps(orders)
    sec6 = build_store_and_experiment_checks(orders, stores, exp, customers)
    sec7, num_flags = build_numeric_anomalies(orders)

    all_flags = {**dup_flags, **cat_flags, **ts_flags, **num_flags}
    sec8 = build_issue_overlaps(orders, all_flags)
    sec9 = build_open_questions()

    header = (
        "# Zippto Night Owl — Data Audit Report\n\n"
        f"- **Raw directory:** `data/raw/` (read-only)\n"
        f"- **Cost sheet:** `gross_margin_on_goods={cost_sheet.get('gross_margin_on_goods')}`, "
        f"`packaging_cost_per_order={cost_sheet.get('packaging_cost_per_order')}`, "
        f"`night_store_cost_per_store_per_night_inr={cost_sheet.get('night_store_cost_per_store_per_night_inr')}`\n\n"
    )

    report = "\n".join([header, sec1, sec2, sec3, sec4, sec5, sec6, sec7, sec8, sec9])
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"Audit complete. Report written to: {REPORT_PATH}")
    print(f"Orders: {len(orders):,} | Exact dup extra: {int(dup_flags['is_exact_dup_extra'].sum()):,} | "
          f"UTC rows: {int(ts_flags['is_utc'].sum()):,} | Test rows: {int(cat_flags['is_test'].sum()):,} | "
          f"Bad city rows: {int(cat_flags['is_bad_city'].sum()):,} | Refund rows: {int(cat_flags['is_refund'].sum()):,}")


if __name__ == "__main__":
    run_audit()
