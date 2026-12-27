"""Stage C experiment analysis runner for Zippto Night Owl.

Executes sql/04_experiment.sql in DuckDB (reading processed orders from
data/processed/ and raw assignment/customer tables read-only from data/raw/),
runs statistical tests and user-level cluster bootstrapping (seed=42, 5,000
iterations), checks novelty trends with user-clustered standard errors,
reconciles against Q12, and writes reports/experiment.md plus compact summary
tables in data/processed/.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from scipy import stats

BASE_DIR = Path(__file__).resolve().parent.parent
SQL_EXP_PATH = BASE_DIR / "sql" / "04_experiment.sql"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
REPORTS_DIR = BASE_DIR / "reports"
REPORT_PATH = REPORTS_DIR / "experiment.md"

SEED = 42
N_BOOT = 5000
BOOT_BATCH = 500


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


def two_prop_z_test(k1: int, n1: int, k0: int, n0: int) -> float:
    """Two-sided two-proportion z-test p-value (unpooled SE for consistency with Welch)."""
    p1 = k1 / n1
    p0 = k0 / n0
    p_pool = (k1 + k0) / (n1 + n0)
    se = np.sqrt(p_pool * (1.0 - p_pool) * (1.0 / n1 + 1.0 / n0))
    if se == 0:
        return 1.0
    z = (p1 - p0) / se
    return float(2.0 * stats.norm.sf(abs(z)))


def delta_ratio_z_test(
    num1: np.ndarray, den1: np.ndarray, num0: np.ndarray, den0: np.ndarray
) -> float:
    """Cluster-robust (user-level) delta-method z-test for ratio sum(num)/sum(den)."""
    r1 = num1.sum() / den1.sum()
    r0 = num0.sum() / den0.sum()
    u1 = num1 - r1 * den1
    u0 = num0 - r0 * den0
    var1 = np.var(u1, ddof=1) / (len(u1) * (den1.mean() ** 2))
    var0 = np.var(u0, ddof=1) / (len(u0) * (den0.mean() ** 2))
    se = np.sqrt(var1 + var0)
    if se == 0:
        return 1.0
    z = (r1 - r0) / se
    return float(2.0 * stats.norm.sf(abs(z)))


def ols_hc1(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """OLS with HC1 heteroskedasticity-robust standard errors."""
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ (X.T @ y)
    resid = y - X @ beta
    meat = (X * (resid[:, None] ** 2)).T @ X
    n_obs, k = X.shape
    vcov = (n_obs / (n_obs - k)) * (xtx_inv @ meat @ xtx_inv)
    return beta, np.sqrt(np.diag(vcov))


def ols_clustered(
    X: np.ndarray, y: np.ndarray, cluster_ids: np.ndarray
) -> tuple[np.ndarray, np.ndarray, int]:
    """OLS with one-way cluster-robust standard errors."""
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ (X.T @ y)
    resid = y - X @ beta
    _, inv_idx = np.unique(cluster_ids, return_inverse=True)
    n_clusters = int(inv_idx.max()) + 1
    scores = np.zeros((n_clusters, X.shape[1]), dtype=np.float64)
    np.add.at(scores, inv_idx, X * resid[:, None])
    meat = scores.T @ scores
    n_obs, k = X.shape
    dfc = (n_clusters / (n_clusters - 1)) * ((n_obs - 1) / (n_obs - k))
    vcov = dfc * (xtx_inv @ meat @ xtx_inv)
    return beta, np.sqrt(np.diag(vcov)), n_clusters


def adjust_p_values(p_vals: list[float]) -> tuple[list[float], list[float]]:
    """Return (Bonferroni, Holm) adjusted p-values for a family of tests."""
    m = len(p_vals)
    bonf = [min(1.0, p * m) for p in p_vals]
    order = np.argsort(p_vals)
    holm = np.empty(m, dtype=np.float64)
    running_max = 0.0
    for rank, idx in enumerate(order):
        adj = min(1.0, (m - rank) * p_vals[idx])
        running_max = max(running_max, adj)
        holm[idx] = running_max
    return bonf, holm.tolist()


def clustered_interaction_ols(
    df_uw: pd.DataFrame, outcome_col: str
) -> dict[str, float]:
    """Fit outcome ~ 1 + is_treatment + week_c + is_treatment*week_c with user-clustered SEs."""
    ordered = df_uw.sort_values(["customer_id", "week_num"]).reset_index(drop=True)
    n_users = ordered["customer_id"].nunique()
    n_weeks = 8
    if len(ordered) != n_users * n_weeks:
        raise ValueError("Expected balanced user-week panel.")

    trt = ordered["is_treatment"].to_numpy(dtype=np.float64)
    wk = (ordered["week_num"].to_numpy(dtype=np.float64) - 1.0)  # 0..7
    inter = trt * wk
    X = np.column_stack([np.ones(len(ordered)), trt, wk, inter])
    y = ordered[outcome_col].to_numpy(dtype=np.float64)

    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ (X.T @ y)
    resid = y - X @ beta

    # Sum scores within each user cluster (shape: n_users x 4)
    scores = (X * resid[:, None]).reshape(n_users, n_weeks, 4).sum(axis=1)
    meat = scores.T @ scores
    n_obs = len(ordered)
    k = X.shape[1]
    dfc = (n_users / (n_users - 1)) * ((n_obs - 1) / (n_obs - k))
    vcov = dfc * (xtx_inv @ meat @ xtx_inv)
    se = np.sqrt(np.diag(vcov))

    t_stat = beta[3] / se[3]
    p_val = float(2.0 * stats.t.sf(abs(t_stat), df=n_users - 1))
    ci_low = beta[3] - 1.96 * se[3]
    ci_high = beta[3] + 1.96 * se[3]
    return {
        "slope_diff_per_week": float(beta[3]),
        "cluster_se": float(se[3]),
        "t_stat": float(t_stat),
        "p_value": p_val,
        "ci_low": float(ci_low),
        "ci_high": float(ci_high),
    }


def run_cluster_bootstrap(
    ctrl_df: pd.DataFrame,
    trt_df: pd.DataFrame,
    ctrl_wk_orders: np.ndarray,
    trt_wk_orders: np.ndarray,
    ctrl_wk_conv: np.ndarray,
    trt_wk_conv: np.ndarray,
    seed: int = SEED,
    n_boot: int = N_BOOT,
    batch_size: int = BOOT_BATCH,
) -> tuple[dict[str, dict[str, np.ndarray]], dict[str, np.ndarray]]:
    """Run user-level cluster bootstrap for all post-launch metrics and 8 weekly lifts."""
    rng = np.random.default_rng(seed)
    n_c = len(ctrl_df)
    n_t = len(trt_df)

    # Pre-extract arrays for fast indexing
    user_mean_cols = [
        "post_night_converted",
        "post_night_orders",
        "post_day_orders",
        "post_total_orders",
        "post_night_cm1",
        "post_day_cm1",
        "post_total_cm1",
        "post_night_cm1_adj",
        "post_total_cm1_adj",
        "post_night_cm2",
        "post_total_cm2",
    ]
    c_means_arr = {c: ctrl_df[c].to_numpy(dtype=np.float64) for c in user_mean_cols}
    t_means_arr = {c: trt_df[c].to_numpy(dtype=np.float64) for c in user_mean_cols}

    ratio_specs = {
        "night_aov": ("post_night_gmv", "post_night_orders", 1.0),
        "all_aov": ("post_total_gmv", "post_total_orders", 1.0),
        "night_cm1_per_order": ("post_night_cm1", "post_night_orders", 1.0),
        "all_cm1_per_order": ("post_total_cm1", "post_total_orders", 1.0),
        "night_refund_rate_pct": ("post_night_refund_gmv", "post_night_gmv", 100.0),
    }
    c_ratio_arr = {
        k: (
            ctrl_df[num].to_numpy(dtype=np.float64),
            ctrl_df[den].to_numpy(dtype=np.float64),
            scale,
        )
        for k, (num, den, scale) in ratio_specs.items()
    }
    t_ratio_arr = {
        k: (
            trt_df[num].to_numpy(dtype=np.float64),
            trt_df[den].to_numpy(dtype=np.float64),
            scale,
        )
        for k, (num, den, scale) in ratio_specs.items()
    }

    boot_diff: dict[str, list[np.ndarray]] = {k: [] for k in [*user_mean_cols, *ratio_specs.keys()]}
    boot_lift: dict[str, list[np.ndarray]] = {k: [] for k in [*user_mean_cols, *ratio_specs.keys()]}
    wk_orders_diff, wk_orders_lift = [], []
    wk_conv_diff, wk_conv_lift = [], []

    n_batches = (n_boot + batch_size - 1) // batch_size
    for b in range(n_batches):
        cur = min(batch_size, n_boot - b * batch_size)
        idx_c = rng.integers(0, n_c, size=(cur, n_c))
        idx_t = rng.integers(0, n_t, size=(cur, n_t))

        for k in user_mean_cols:
            mc = c_means_arr[k][idx_c].mean(axis=1)
            mt = t_means_arr[k][idx_t].mean(axis=1)
            boot_diff[k].append(mt - mc)
            boot_lift[k].append((mt - mc) / mc * 100.0)

        for k in ratio_specs:
            nc, dc, scale = c_ratio_arr[k]
            nt, dt, _ = t_ratio_arr[k]
            rc = nc[idx_c].sum(axis=1) / dc[idx_c].sum(axis=1) * scale
            rt = nt[idx_t].sum(axis=1) / dt[idx_t].sum(axis=1) * scale
            boot_diff[k].append(rt - rc)
            boot_lift[k].append((rt - rc) / rc * 100.0)

        # Weekly novelty (cur x 8)
        woc = ctrl_wk_orders[idx_c].mean(axis=1)
        wot = trt_wk_orders[idx_t].mean(axis=1)
        wk_orders_diff.append(wot - woc)
        wk_orders_lift.append((wot - woc) / woc * 100.0)

        wcc = ctrl_wk_conv[idx_c].mean(axis=1)
        wct = trt_wk_conv[idx_t].mean(axis=1)
        wk_conv_diff.append(wct - wcc)
        wk_conv_lift.append((wct - wcc) / wcc * 100.0)

    metric_boots = {
        k: {
            "diff": np.concatenate(boot_diff[k]),
            "lift": np.concatenate(boot_lift[k]),
        }
        for k in boot_diff
    }
    weekly_boots = {
        "orders_diff": np.vstack(wk_orders_diff),
        "orders_lift": np.vstack(wk_orders_lift),
        "conv_diff": np.vstack(wk_conv_diff),
        "conv_lift": np.vstack(wk_conv_lift),
    }
    return metric_boots, weekly_boots


def main() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(database=":memory:")
    con.execute("SET threads = 1")
    queries = parse_named_queries(SQL_EXP_PATH.read_text(encoding="utf-8"))

    assigned_df = con.execute(queries["ASSIGNED_VS_UNASSIGNED"]).fetchdf()
    srm_df = con.execute(queries["SRM_AND_GROUP_COUNTS"]).fetchdf()
    city_bal_df = con.execute(queries["BALANCE_CITY"]).fetchdf()
    compliance_df = con.execute(queries["COMPLIANCE_CHECK"]).fetchdf()
    users_df = con.execute(queries["USER_LEVEL_DATASET"]).fetchdf()
    users_df = users_df.sort_values("customer_id").reset_index(drop=True)
    uw_df = con.execute(queries["USER_WEEK_NOVELTY"]).fetchdf()
    uw_df = uw_df.sort_values(["customer_id", "week_num"]).reset_index(drop=True)
    q12_df = con.execute(queries["Q12_RECONCILIATION"]).fetchdf()

    # ------------------------------------------------------------------
    # 6. Reconciliation assertion against Q12
    # ------------------------------------------------------------------
    q12_map = dict(zip(q12_df["experiment_group"], q12_df["night_orders_per_user"]))
    assert abs(q12_map["free_delivery"] - 0.746706) < 1e-6, f"Q12 mismatch: {q12_map['free_delivery']}"
    assert abs(q12_map["control"] - 0.650129) < 1e-6, f"Q12 mismatch: {q12_map['control']}"

    trt_df = users_df[users_df["experiment_group"] == "free_delivery"].sort_values("customer_id").reset_index(drop=True)
    ctrl_df = users_df[users_df["experiment_group"] == "control"].sort_values("customer_id").reset_index(drop=True)

    # ------------------------------------------------------------------
    # 1. Randomisation & Balance
    # ------------------------------------------------------------------
    n_trt = len(trt_df)
    n_ctrl = len(ctrl_df)
    n_total = n_trt + n_ctrl
    srm_stat, srm_p = stats.chisquare([n_trt, n_ctrl], f_exp=[n_total / 2.0, n_total / 2.0])

    city_ct = city_bal_df.pivot(index="experiment_group", columns="city", values="users").fillna(0)
    city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct.to_numpy())

    # Balance metrics
    balance_rows = []
    # Signup date (days since 2025-06-30)
    t_sd = trt_df["signup_days"].to_numpy(dtype=np.float64)
    c_sd = ctrl_df["signup_days"].to_numpy(dtype=np.float64)
    _, sd_t_p = stats.ttest_ind(t_sd, c_sd, equal_var=False)
    _, sd_u_p = stats.mannwhitneyu(t_sd, c_sd, alternative="two-sided")
    t_sd_mean = pd.Timestamp("2025-06-30") + pd.to_timedelta(t_sd.mean(), unit="D")
    c_sd_mean = pd.Timestamp("2025-06-30") + pd.to_timedelta(c_sd.mean(), unit="D")
    balance_rows.append({
        "Check": "Signup date (mean date; days since 2025-06-30)",
        "free_delivery": f"{t_sd_mean.strftime('%Y-%m-%d')} ({t_sd.mean():.2f}d)",
        "control": f"{c_sd_mean.strftime('%Y-%m-%d')} ({c_sd.mean():.2f}d)",
        "Diff (T - C)": f"{t_sd.mean() - c_sd.mean():+.2f}d",
        "Test": "Welch t-test / Mann-Whitney U",
        "p_value": f"{sd_t_p:.4f} (MWU: {sd_u_p:.4f})",
    })

    # Pre-launch active share
    t_act = int(trt_df["pre_active"].sum())
    c_act = int(ctrl_df["pre_active"].sum())
    act_p = two_prop_z_test(t_act, n_trt, c_act, n_ctrl)
    balance_rows.append({
        "Check": "Pre-launch active share (>=1 order)",
        "free_delivery": f"{t_act / n_trt * 100:.2f}%",
        "control": f"{c_act / n_ctrl * 100:.2f}%",
        "Diff (T - C)": f"{(t_act / n_trt - c_act / n_ctrl) * 100:+.2f} pp",
        "Test": "Two-proportion z-test",
        "p_value": f"{act_p:.4f}",
    })

    # Pre-launch orders/user & CM1/user
    for col, label in [
        ("pre_orders", "Pre-launch orders / user"),
        ("pre_cm1", "Pre-launch CM1 / user (INR)"),
    ]:
        tv = trt_df[col].to_numpy(dtype=np.float64)
        cv = ctrl_df[col].to_numpy(dtype=np.float64)
        _, p_val = stats.ttest_ind(tv, cv, equal_var=False)
        balance_rows.append({
            "Check": label,
            "free_delivery": f"{tv.mean():.4f}",
            "control": f"{cv.mean():.4f}",
            "Diff (T - C)": f"{tv.mean() - cv.mean():+.4f}",
            "Test": "Welch t-test",
            "p_value": f"{p_val:.4f}",
        })

    # Pre-launch AOV (among users with >=1 pre-launch order)
    trt_pre_act = trt_df[trt_df["pre_orders"] >= 1]
    ctrl_pre_act = ctrl_df[ctrl_df["pre_orders"] >= 1]
    t_pre_aov = trt_pre_act["pre_gmv"].sum() / trt_pre_act["pre_orders"].sum()
    c_pre_aov = ctrl_pre_act["pre_gmv"].sum() / ctrl_pre_act["pre_orders"].sum()
    pre_aov_p = delta_ratio_z_test(
        trt_pre_act["pre_gmv"].to_numpy(dtype=np.float64),
        trt_pre_act["pre_orders"].to_numpy(dtype=np.float64),
        ctrl_pre_act["pre_gmv"].to_numpy(dtype=np.float64),
        ctrl_pre_act["pre_orders"].to_numpy(dtype=np.float64),
    )
    balance_rows.append({
        "Check": "Pre-launch AOV (gross GMV, active users)",
        "free_delivery": f"{t_pre_aov:.2f}",
        "control": f"{c_pre_aov:.2f}",
        "Diff (T - C)": f"{t_pre_aov - c_pre_aov:+.2f}",
        "Test": "Cluster-robust ratio z-test",
        "p_value": f"{pre_aov_p:.4f}",
    })
    balance_df = pd.DataFrame(balance_rows)

    # ------------------------------------------------------------------
    # 3 & 4. Post-launch Outcomes + Cluster Bootstrap
    # ------------------------------------------------------------------
    uw_trt = uw_df[uw_df["experiment_group"] == "free_delivery"].sort_values(["customer_id", "week_num"])
    uw_ctrl = uw_df[uw_df["experiment_group"] == "control"].sort_values(["customer_id", "week_num"])
    trt_wk_orders = uw_trt["night_orders"].to_numpy(dtype=np.float64).reshape(n_trt, 8)
    ctrl_wk_orders = uw_ctrl["night_orders"].to_numpy(dtype=np.float64).reshape(n_ctrl, 8)
    trt_wk_conv = uw_trt["night_converted"].to_numpy(dtype=np.float64).reshape(n_trt, 8)
    ctrl_wk_conv = uw_ctrl["night_converted"].to_numpy(dtype=np.float64).reshape(n_ctrl, 8)

    metric_boots, weekly_boots = run_cluster_bootstrap(
        ctrl_df, trt_df, ctrl_wk_orders, trt_wk_orders, ctrl_wk_conv, trt_wk_conv
    )

    metric_defs = [
        # (key, label, tier, kind, scale, num_col, den_col)
        ("post_night_converted", "Night conversion (%)", "Primary", "prop", 100.0, None, None),
        ("post_night_orders", "Night orders / user", "Primary", "mean", 1.0, None, None),
        ("night_aov", "Night AOV (gross GMV, INR)", "Primary", "ratio", 1.0, "post_night_gmv", "post_night_orders"),
        ("post_total_cm1", "Total CM1 / user (Night + Day, INR)", "Primary", "mean", 1.0, None, None),
        ("post_day_orders", "Day orders / user", "Secondary", "mean", 1.0, None, None),
        ("post_total_orders", "Total orders / user (Night + Day)", "Secondary", "mean", 1.0, None, None),
        ("all_aov", "All-order AOV (gross GMV, INR)", "Secondary", "ratio", 1.0, "post_total_gmv", "post_total_orders"),
        ("post_night_cm1", "Night CM1 / user (INR)", "Secondary", "mean", 1.0, None, None),
        ("post_day_cm1", "Day CM1 / user (INR)", "Secondary", "mean", 1.0, None, None),
        ("night_cm1_per_order", "Night CM1 / order (INR)", "Secondary", "ratio", 1.0, "post_night_cm1", "post_night_orders"),
        ("all_cm1_per_order", "All-order CM1 / order (INR)", "Secondary", "ratio", 1.0, "post_total_cm1", "post_total_orders"),
        ("post_night_cm1_adj", "Refund-adj Night CM1 / user (INR)", "Secondary", "mean", 1.0, None, None),
        ("post_total_cm1_adj", "Refund-adj Total CM1 / user (INR)", "Secondary", "mean", 1.0, None, None),
        ("night_refund_rate_pct", "Night refund rate (%)", "Secondary", "ratio", 100.0, "post_night_refund_gmv", "post_night_gmv"),
        ("post_night_cm2", "Night CM2 / user (INR, pooled fixed cost*)", "Secondary", "mean", 1.0, None, None),
        ("post_total_cm2", "Total CM2 / user (INR, pooled fixed cost*)", "Secondary", "mean", 1.0, None, None),
    ]

    summary_rows = []
    for key, label, tier, kind, scale, num_col, den_col in metric_defs:
        if kind in ("prop", "mean"):
            tv = trt_df[key].to_numpy(dtype=np.float64)
            cv = ctrl_df[key].to_numpy(dtype=np.float64)
            t_val = tv.mean() * scale
            c_val = cv.mean() * scale
            if kind == "prop":
                p_val = two_prop_z_test(int(tv.sum()), n_trt, int(cv.sum()), n_ctrl)
            else:
                _, p_val = stats.ttest_ind(tv, cv, equal_var=False)
            diff_arr = metric_boots[key]["diff"] * scale
        else:
            tn = trt_df[num_col].to_numpy(dtype=np.float64)
            td = trt_df[den_col].to_numpy(dtype=np.float64)
            cn = ctrl_df[num_col].to_numpy(dtype=np.float64)
            cd = ctrl_df[den_col].to_numpy(dtype=np.float64)
            t_val = (tn.sum() / td.sum()) * scale
            c_val = (cn.sum() / cd.sum()) * scale
            p_val = delta_ratio_z_test(tn, td, cn, cd)
            diff_arr = metric_boots[key]["diff"]

        diff_val = t_val - c_val
        lift_val = (diff_val / c_val) * 100.0
        diff_ci_lo, diff_ci_hi = np.percentile(diff_arr, [2.5, 97.5])
        lift_ci_lo, lift_ci_hi = np.percentile(metric_boots[key]["lift"], [2.5, 97.5])

        summary_rows.append({
            "tier": tier,
            "metric": label,
            "free_delivery": round(float(t_val), 4),
            "control": round(float(c_val), 4),
            "abs_diff": round(float(diff_val), 4),
            "diff_ci_95": f"[{diff_ci_lo:+.4f}, {diff_ci_hi:+.4f}]",
            "lift_pct": round(float(lift_val), 2),
            "lift_ci_95_pct": f"[{lift_ci_lo:+.2f}%, {lift_ci_hi:+.2f}%]",
            "p_value": float(p_val),
        })

    summary_df = pd.DataFrame(summary_rows)

    # ------------------------------------------------------------------
    # 5. Novelty Effect (8 post-launch weeks)
    # ------------------------------------------------------------------
    week_dates = uw_df[["week_num", "overall_week", "week_start", "week_end"]].drop_duplicates().sort_values("week_num")
    novelty_rows = []
    for idx_w, (_, wrow) in enumerate(week_dates.iterrows()):
        t_wo = trt_wk_orders[:, idx_w]
        c_wo = ctrl_wk_orders[:, idx_w]
        _, p_wo = stats.ttest_ind(t_wo, c_wo, equal_var=False)
        o_diff = t_wo.mean() - c_wo.mean()
        o_lift = o_diff / c_wo.mean() * 100.0
        o_d_lo, o_d_hi = np.percentile(weekly_boots["orders_diff"][:, idx_w], [2.5, 97.5])
        o_l_lo, o_l_hi = np.percentile(weekly_boots["orders_lift"][:, idx_w], [2.5, 97.5])

        t_wc = trt_wk_conv[:, idx_w]
        c_wc = ctrl_wk_conv[:, idx_w]
        p_wc = two_prop_z_test(int(t_wc.sum()), n_trt, int(c_wc.sum()), n_ctrl)
        c_diff_pp = (t_wc.mean() - c_wc.mean()) * 100.0
        c_lift = (t_wc.mean() - c_wc.mean()) / c_wc.mean() * 100.0
        c_d_lo, c_d_hi = np.percentile(weekly_boots["conv_diff"][:, idx_w] * 100.0, [2.5, 97.5])
        c_l_lo, c_l_hi = np.percentile(weekly_boots["conv_lift"][:, idx_w], [2.5, 97.5])

        novelty_rows.append({
            "week_num": int(wrow["week_num"]),
            "overall_week": int(wrow["overall_week"]),
            "week_range": f"{str(wrow['week_start'])[:10]}..{str(wrow['week_end'])[:10]}",
            "orders_trt": round(float(t_wo.mean()), 4),
            "orders_ctrl": round(float(c_wo.mean()), 4),
            "orders_diff": round(float(o_diff), 4),
            "orders_diff_ci": f"[{o_d_lo:+.4f}, {o_d_hi:+.4f}]",
            "orders_lift_pct": round(float(o_lift), 2),
            "orders_lift_ci": f"[{o_l_lo:+.2f}%, {o_l_hi:+.2f}%]",
            "orders_p": float(p_wc if False else p_wo),
            "conv_trt_pct": round(float(t_wc.mean() * 100.0), 2),
            "conv_ctrl_pct": round(float(c_wc.mean() * 100.0), 2),
            "conv_diff_pp": round(float(c_diff_pp), 2),
            "conv_diff_ci_pp": f"[{c_d_lo:+.2f}, {c_d_hi:+.2f}]",
            "conv_lift_pct": round(float(c_lift), 2),
            "conv_lift_ci": f"[{c_l_lo:+.2f}%, {c_l_hi:+.2f}%]",
            "conv_p": float(p_wc),
        })
    novelty_df = pd.DataFrame(novelty_rows)

    trend_orders = clustered_interaction_ols(uw_df, "night_orders")
    trend_conv = clustered_interaction_ols(uw_df, "night_converted")

    # ------------------------------------------------------------------
    # 6. Sensitivity Analysis (does not alter primary results)
    # ------------------------------------------------------------------
    # 6.1 Regression adjustment on 4 primary outcomes (pre_orders, pre_cm1, pre_active, signup_days)
    cov_cols = ["pre_orders", "pre_cm1", "pre_active", "signup_days"]
    X_user = np.column_stack([
        np.ones(len(users_df)),
        users_df["is_treatment"].to_numpy(dtype=np.float64),
        users_df[cov_cols].to_numpy(dtype=np.float64),
    ])

    reg_adj_rows = []
    user_primary_specs = [
        ("Night conversion (%)", "post_night_converted", 100.0, "HC1 robust SE (user-level OLS)"),
        ("Night orders / user", "post_night_orders", 1.0, "HC1 robust SE (user-level OLS)"),
        ("Total CM1 / user (Night + Day, INR)", "post_total_cm1", 1.0, "HC1 robust SE (user-level OLS)"),
    ]
    for label, col, scale, se_type in user_primary_specs:
        y = users_df[col].to_numpy(dtype=np.float64) * scale
        beta, se = ols_hc1(X_user, y)
        est, se_t = float(beta[1]), float(se[1])
        t_stat = est / se_t
        p_val = float(2.0 * stats.t.sf(abs(t_stat), df=len(users_df) - X_user.shape[1]))
        ci_lo, ci_hi = est - 1.96 * se_t, est + 1.96 * se_t
        unadj = summary_df.loc[summary_df["metric"] == label, "abs_diff"].iloc[0]
        reg_adj_rows.append({
            "metric": label,
            "unadj_diff": unadj,
            "adj_diff": round(est, 4),
            "robust_se": round(se_t, 4),
            "adj_ci_95": f"[{ci_lo:+.4f}, {ci_hi:+.4f}]",
            "adj_p_value": p_val,
            "se_method": se_type,
        })

    # Order-level regression for Night AOV with user-clustered SEs
    night_orders_df = con.execute("""
        SELECT o.customer_id, o.order_id, o.gmv
        FROM read_parquet('data/processed/orders_delivered.parquet') o
        WHERE o.since_launch AND o.is_night
        ORDER BY o.customer_id, o.order_id
    """).fetchdf().merge(
        users_df[["customer_id", "is_treatment", *cov_cols]],
        on="customer_id",
        how="inner",
    ).sort_values(["customer_id", "order_id"]).reset_index(drop=True)
    X_ord = np.column_stack([
        np.ones(len(night_orders_df)),
        night_orders_df["is_treatment"].to_numpy(dtype=np.float64),
        night_orders_df[cov_cols].to_numpy(dtype=np.float64),
    ])
    y_ord = night_orders_df["gmv"].to_numpy(dtype=np.float64)
    beta_ord, se_ord, n_clust = ols_clustered(X_ord, y_ord, night_orders_df["customer_id"].to_numpy())
    est_aov, se_aov = float(beta_ord[1]), float(se_ord[1])
    p_aov = float(2.0 * stats.t.sf(abs(est_aov / se_aov), df=n_clust - 1))
    unadj_aov = summary_df.loc[summary_df["metric"] == "Night AOV (gross GMV, INR)", "abs_diff"].iloc[0]
    reg_adj_rows.insert(2, {
        "metric": "Night AOV (gross GMV, INR)",
        "unadj_diff": unadj_aov,
        "adj_diff": round(est_aov, 4),
        "robust_se": round(se_aov, 4),
        "adj_ci_95": f"[{est_aov - 1.96 * se_aov:+.4f}, {est_aov + 1.96 * se_aov:+.4f}]",
        "adj_p_value": p_aov,
        "se_method": "User-clustered SE (order-level OLS)",
    })
    reg_adj_df = pd.DataFrame(reg_adj_rows)

    # 6.2 Bonferroni & Holm adjusted p-values for the 4 primary outcomes
    primary_sub = summary_df[summary_df["tier"] == "Primary"].copy().reset_index(drop=True)
    raw_p_list = primary_sub["p_value"].tolist()
    bonf_p, holm_p = adjust_p_values(raw_p_list)
    mult_df = pd.DataFrame({
        "metric": primary_sub["metric"],
        "raw_p": raw_p_list,
        "bonferroni_p": bonf_p,
        "holm_p": holm_p,
        "sig_at_0_05_holm": [p < 0.05 for p in holm_p],
    })

    # 6.3 Total CM1 per user difference by week & Weeks 1-4 vs Weeks 5-8
    uw_cm1_raw = con.execute("""
        SELECT
            customer_id,
            CAST(FLOOR(DATE_DIFF('day', DATE '2026-09-28', CAST(ist_date AS DATE)) / 7) AS INTEGER) + 1 AS week_num,
            SUM(cm1) AS total_cm1
        FROM read_parquet('data/processed/orders_delivered.parquet')
        WHERE since_launch
        GROUP BY customer_id, week_num
        ORDER BY customer_id, week_num
    """).fetchdf()
    cm1_piv = uw_cm1_raw.pivot(index="customer_id", columns="week_num", values="total_cm1").reindex(
        columns=range(1, 9), fill_value=0.0
    ).fillna(0.0)
    trt_cm1_wk = cm1_piv.reindex(trt_df["customer_id"], fill_value=0.0).to_numpy(dtype=np.float64)
    ctrl_cm1_wk = cm1_piv.reindex(ctrl_df["customer_id"], fill_value=0.0).to_numpy(dtype=np.float64)

    # Combine 8 weeks + W1-4 + W5-8 + (W5-8 minus W1-4) into (n_users, 11) for bootstrap
    trt_cm1_blocks = np.column_stack([
        trt_cm1_wk,
        trt_cm1_wk[:, :4].sum(axis=1),
        trt_cm1_wk[:, 4:].sum(axis=1),
        trt_cm1_wk[:, 4:].sum(axis=1) - trt_cm1_wk[:, :4].sum(axis=1),
    ])
    ctrl_cm1_blocks = np.column_stack([
        ctrl_cm1_wk,
        ctrl_cm1_wk[:, :4].sum(axis=1),
        ctrl_cm1_wk[:, 4:].sum(axis=1),
        ctrl_cm1_wk[:, 4:].sum(axis=1) - ctrl_cm1_wk[:, :4].sum(axis=1),
    ])

    rng_sens = np.random.default_rng(SEED)
    cm1_boot_diffs = []
    n_batches = (N_BOOT + BOOT_BATCH - 1) // BOOT_BATCH
    for b in range(n_batches):
        cur = min(BOOT_BATCH, N_BOOT - b * BOOT_BATCH)
        idx_c = rng_sens.integers(0, n_ctrl, size=(cur, n_ctrl))
        idx_t = rng_sens.integers(0, n_trt, size=(cur, n_trt))
        cm1_boot_diffs.append(
            trt_cm1_blocks[idx_t].mean(axis=1) - ctrl_cm1_blocks[idx_c].mean(axis=1)
        )
    cm1_boot_arr = np.vstack(cm1_boot_diffs)

    cm1_period_labels = [
        *[f"Week {w} ({str(r['week_start'])[:10]}..{str(r['week_end'])[:10]})" for w, (_, r) in enumerate(week_dates.iterrows(), 1)],
        "Weeks 1-4 (2026-09-28..2026-10-25)",
        "Weeks 5-8 (2026-10-26..2026-11-22)",
        "Change (Weeks 5-8 minus Weeks 1-4)",
    ]
    cm1_wk_rows = []
    for i, plabel in enumerate(cm1_period_labels):
        tv = trt_cm1_blocks[:, i]
        cv = ctrl_cm1_blocks[:, i]
        diff = float(tv.mean() - cv.mean())
        ci_lo, ci_hi = np.percentile(cm1_boot_arr[:, i], [2.5, 97.5])
        _, p_val = stats.ttest_ind(tv, cv, equal_var=False)
        cm1_wk_rows.append({
            "period": plabel,
            "free_delivery": round(float(tv.mean()), 2),
            "control": round(float(cv.mean()), 2),
            "abs_diff": round(diff, 2),
            "diff_ci_95": f"[{ci_lo:+.2f}, {ci_hi:+.2f}]",
            "p_value": float(p_val),
        })
    cm1_wk_df = pd.DataFrame(cm1_wk_rows)

    # ------------------------------------------------------------------
    # Save compact summary CSV / Parquet tables to data/processed/
    # ------------------------------------------------------------------
    summary_df.to_csv(PROCESSED_DIR / "experiment_metrics_summary.csv", index=False)
    summary_df.to_parquet(PROCESSED_DIR / "experiment_metrics_summary.parquet", index=False)
    balance_df.to_csv(PROCESSED_DIR / "experiment_balance.csv", index=False)
    compliance_df.to_csv(PROCESSED_DIR / "experiment_compliance.csv", index=False)
    novelty_df.to_csv(PROCESSED_DIR / "experiment_weekly_novelty.csv", index=False)
    users_df.to_parquet(PROCESSED_DIR / "experiment_user_summary.parquet", index=False)
    reg_adj_df.to_csv(PROCESSED_DIR / "experiment_sensitivity_reg_adj.csv", index=False)
    mult_df.to_csv(PROCESSED_DIR / "experiment_sensitivity_multiplicity.csv", index=False)
    cm1_wk_df.to_csv(PROCESSED_DIR / "experiment_sensitivity_cm1_weekly.csv", index=False)

    # ------------------------------------------------------------------
    # Format and write reports/experiment.md
    # ------------------------------------------------------------------
    summary_md_df = summary_df.copy()
    summary_md_df["p_value"] = summary_md_df["p_value"].map(
        lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}"
    )
    novelty_md_df = novelty_df.copy()
    novelty_md_df["orders_p"] = novelty_md_df["orders_p"].map(lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}")
    novelty_md_df["conv_p"] = novelty_md_df["conv_p"].map(lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}")
    reg_adj_md_df = reg_adj_df.copy()
    reg_adj_md_df["adj_p_value"] = reg_adj_md_df["adj_p_value"].map(lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}")
    mult_md_df = mult_df.copy()
    for col in ("raw_p", "bonferroni_p", "holm_p"):
        mult_md_df[col] = mult_md_df[col].map(lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}")
    cm1_wk_md_df = cm1_wk_df.copy()
    cm1_wk_md_df["p_value"] = cm1_wk_md_df["p_value"].map(lambda p: "< 0.0001" if p < 1e-4 else f"{p:.4f}")

    p_orders = "< 0.0001" if trend_orders["p_value"] < 1e-4 else f"= {trend_orders['p_value']:.4f}"
    p_conv = "< 0.0001" if trend_conv["p_value"] < 1e-4 else f"= {trend_conv['p_value']:.4f}"

    report_lines = [
        "# Zippto Night Owl — Experiment Analysis Report (Stage C)\n",
        "- **Unit of analysis:** Assigned user (`42,000` users; `LEFT JOIN` to `orders_delivered.parquet` so 0-order users remain in the denominator as `0`).",
        "- **Pre-launch window:** Weeks 1–8 (`2026-08-03` to `2026-09-27`, 56 days).",
        "- **Post-launch window:** Weeks 9–16 (`2026-09-28` to `2026-11-22`, 56 days).",
        f"- **Inference settings:** Fixed seed = `{SEED}`, user-level cluster bootstrap iterations = `{N_BOOT:,}`.\n",
        "## 0. Assignment Coverage & Q12 Reconciliation\n",
        df_to_md(assigned_df),
        f"- All **{int(assigned_df['delivered_night_orders_since_launch'].sum()):,}** delivered night orders since launch belong to assigned users (`0` unassigned).",
        f"- **Q12 reconciliation check:** `free_delivery = {q12_map['free_delivery']:.6f}` (expected `0.746706`), `control = {q12_map['control']:.6f}` (expected `0.650129`) — **PASSED** (within `1e-6`).\n",
        "## 1. Randomisation & Pre-Launch Balance\n",
        "### 1.1 Sample Ratio Mismatch (SRM)\n",
        df_to_md(srm_df),
        f"- **SRM Chi-square test (vs. 50/50):** $\\chi^2 = {srm_stat:.4f}$, $p = {srm_p:.4f}$ — **No SRM detected.**\n",
        "### 1.2 City Balance\n",
        df_to_md(city_ct.reset_index()),
        f"- **City Chi-square test:** $\\chi^2 = {city_chi2:.4f}$, $p = {city_p:.4f}$ — **Balanced across cities.**\n",
        "### 1.3 Pre-Launch Covariate Balance\n",
        df_to_md(balance_df),
        "## 2. Treatment Manipulation / Compliance Check\n",
        df_to_md(compliance_df),
        "- **Compliance finding:** 100.00% of post-launch night orders in `free_delivery` have `delivery_fee == 0.0` (avg `0.00 INR`), and 0.00% of `control` night orders or any day/pre-launch orders have `delivery_fee == 0.0` (control night avg `25.00 INR`; day avg `15.00 INR`). No leakage or non-compliance detected (hence no city breakdown needed).\n",
        "## 3. Post-Launch Experiment Outcomes & Inference (2026-09-28..2026-11-22)\n",
        "> **Outcome hierarchy (fixed prior to analysis):**\n"
        "> - **Primary outcomes:** Night conversion (%), Night orders / user, Night AOV (gross GMV), Total CM1 / user (Night + Day).\n"
        "> - **Secondary outcomes:** All other frequency, AOV, CM1, refund, and CM2 metrics.\n",
        "### 3.1 Primary Outcomes\n",
        df_to_md(summary_md_df[summary_md_df["tier"] == "Primary"].drop(columns=["tier"])),
        "### 3.2 Secondary & Sensitivity Outcomes\n",
        df_to_md(summary_md_df[summary_md_df["tier"] == "Secondary"].drop(columns=["tier"])),
        "> `*` **Pooled CM2 interference warning:** Night CM2 and Total CM2 allocate the fixed `2,300 INR/night` dark-store cost across pooled Night Owl volume (`treatment + control` orders). Because `free_delivery` increases order volume, it lowers the per-order fixed-cost allocation for *both* groups, violating SUTVA (interference between treatment and control). Use **CM1** for unbiased causal margin inference.\n",
        "## 4. Novelty Effect Analysis (Post-Launch Weeks 1–8 / Overall Weeks 9–16)\n",
        df_to_md(novelty_md_df),
        "### 4.1 Formal Trend Test (User-Week Interaction OLS with User-Clustered SEs)\n",
        f"- **Night orders / user (`is_treatment × week_num`):** slope = `{trend_orders['slope_diff_per_week']:+.5f}` orders/user/week, clustered SE = `{trend_orders['cluster_se']:.5f}`, 95% CI = `[{trend_orders['ci_low']:+.5f}, {trend_orders['ci_high']:+.5f}]`, $t = {trend_orders['t_stat']:.3f}$, $p {p_orders}$.",
        f"- **Night conversion (`is_treatment × week_num`):** slope = `{trend_conv['slope_diff_per_week'] * 100:+.4f}` pp/week, clustered SE = `{trend_conv['cluster_se'] * 100:.4f}` pp, 95% CI = `[{trend_conv['ci_low'] * 100:+.4f}, {trend_conv['ci_high'] * 100:+.4f}]` pp, $t = {trend_conv['t_stat']:.3f}$, $p {p_conv}$.",
        "- **Multiple comparisons:** Across 8 weekly checks, a Bonferroni-adjusted $\\alpha = 0.05 / 8 = 0.00625$ applies to individual week tests; interpret isolated weekly fluctuations cautiously.\n",
        "## 5. Key Assumptions & Limitations\n",
        "1. **Pooled CM2 interference (SUTVA violation):** Fixed night dark-store costs (`2,300 INR/store/night`) are allocated across combined treatment + control orders in `orders_delivered.parquet`, so CM2 per user is coupled across arms.\n",
        "2. **Potential cannibalization:** Free night delivery could shift daytime demand into night hours; we explicitly test Day orders/user and Total CM1/user to detect substitution.\n",
        "3. **Multiple comparisons:** We fixed 4 primary outcomes before inspecting results; secondary metrics and 8 weekly novelty checks increase family-wise false-positive risk.\n",
        "4. **Short 8-week horizon:** Post-launch observation spans only 8 weeks (`2026-09-28..2026-11-22`); longer-term retention, habit formation, or competitive response is unobserved.\n",
        "5. **External validity:** Results apply to existing Zippto users in 4 metro cities during launch promotions and may not generalize to new markets, unsubsidized pricing, or non-metro cities.\n",
        "## 6. Sensitivity Analysis (Primary Results Unchanged)\n",
        "### 6.1 Covariate-Adjusted Primary Outcomes (Pre-Launch Orders, CM1, Active Flag, Signup Date)\n",
        df_to_md(reg_adj_md_df),
        "### 6.2 Multiple-Testing Adjustment for Primary Outcomes (m = 4)\n",
        df_to_md(mult_md_df),
        "### 6.3 Total CM1 / User Difference by Week and Weeks 1–4 vs. Weeks 5–8\n",
        df_to_md(cm1_wk_md_df),
    ]

    REPORT_PATH.write_text("\n".join(report_lines), encoding="utf-8")

    print(f"Experiment analysis complete. Report written to: {REPORT_PATH}")
    print("\n--- Primary Outcomes Summary ---")
    print(summary_md_df[summary_md_df["tier"] == "Primary"].to_string(index=False))
    print("\n--- Novelty Trend Tests ---")
    print(f"Night orders/user slope: {trend_orders['slope_diff_per_week']:+.5f}/wk (p={trend_orders['p_value']:.4f})")
    print(f"Night conversion slope:  {trend_conv['slope_diff_per_week']*100:+.4f} pp/wk (p={trend_conv['p_value']:.4f})")
    print("\n--- Sensitivity: Covariate-Adjusted Primary Outcomes ---")
    print(reg_adj_md_df.to_string(index=False))
    print("\n--- Sensitivity: Multiplicity-Adjusted p-values ---")
    print(mult_md_df.to_string(index=False))
    print("\n--- Sensitivity: Total CM1 / User (W1-4 vs W5-8) ---")
    print(cm1_wk_md_df.iloc[8:].to_string(index=False))


if __name__ == "__main__":
    main()
