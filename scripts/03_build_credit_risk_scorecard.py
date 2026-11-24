"""
03_build_credit_risk_scorecard.py
---------------------------------
Sprint 5: Enterprise Credit Risk Scorecard Engine.

Pipeline steps:
1. Reads clean, zero-fanout Star Schema marts from PostgreSQL
   (analytics_marts.fct_loan_applications + analytics_marts.dim_borrowers).
2. Computes Weight of Evidence (WoE) & Information Value (IV) across key
   underwriting and behavioral features (treating Missing as an explicit bin).
3. Trains an explainable, regulator-friendly Logistic Regression Scorecard
   using 5-fold Stratified Out-of-Fold (OOF) cross-validation so every
   applicant's PD score is 100% out-of-sample (zero data leakage).
4. Evaluates performance using banking-standard ROC-AUC, PR-AUC, and KS Statistic.
5. Assigns FICO-style Credit Scores (300-850), Risk Tiers (A-E), Risk Deciles,
   Risk Percentiles (1-100), and Baseline Expected Credit Loss (LGD = 70%).
6. Bulk-loads analytics_marts.mart_credit_risk_scores back into PostgreSQL
   (with a unique index on sk_id_curr) for Power BI & Excel MIS reporting.
"""

import io
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
import psycopg2
from dotenv import load_dotenv
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

load_dotenv()

DOCS_DIR = Path("docs")
DOCS_DIR.mkdir(exist_ok=True)
IV_CSV_PATH = DOCS_DIR / "feature_iv_ranking.csv"
REPORT_PATH = DOCS_DIR / "scorecard_validation_report.txt"

NUMERIC_FEATURES = [
    "age_years",
    "employment_years",
    "annual_income",
    "loan_credit_amount",
    "loan_annuity_amount",
    "credit_to_income_ratio",
    "annuity_to_income_ratio",
    "credit_to_goods_ratio",
    "estimated_term_months",
    "ext_source_1",
    "ext_source_2",
    "ext_source_3",
    "ext_source_mean",
    "ext_source_missing_count",
    "bureau_inquiries_1y",
    "bureau_loan_count",
    "bureau_active_loan_count",
    "bureau_total_overdue_amount",
    "bureau_debt_to_credit_ratio",
    "bureau_total_dpd_months",
    "bureau_severe_dpd_months",
    "prev_app_count",
    "prev_refusal_rate",
    "prev_avg_credit_to_app_ratio",
    "days_since_last_prev_decision",
    "inst_late_payment_rate",
    "inst_dpd_31_60_count",
    "inst_dpd_60_plus_count",
    "inst_max_dpd",
    "inst_underpaid_rate",
    "inst_payment_to_due_ratio",
    "pos_max_dpd",
    "cc_avg_utilization_ratio",
    "cc_max_dpd",
    "region_rating",
]

CATEGORICAL_FEATURES = [
    "contract_type",
    "gender",
    "education_type",
    "income_type",
    "housing_type",
    "borrower_history_segment",
    "worst_historical_dpd_bucket",
]

FLAG_FEATURES = [
    "is_employed_sentinel",
    "is_thin_file",
    "owns_car",
    "owns_realty",
]


def get_connection():
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5432"),
        dbname=os.getenv("PG_DATABASE", "home_credit_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD"),
    )


def load_mart_data(conn) -> pd.DataFrame:
    """Fetch 307,511 clean borrower-level rows from dbt Gold Marts."""
    query = """
    SELECT
        f.sk_id_curr,
        f.is_default,
        f.contract_type,
        f.annual_income,
        f.loan_credit_amount,
        f.loan_annuity_amount,
        f.credit_to_income_ratio,
        f.annuity_to_income_ratio,
        f.credit_to_goods_ratio,
        f.estimated_term_months,
        f.ext_source_1,
        f.ext_source_2,
        f.ext_source_3,
        f.ext_source_mean,
        f.ext_source_missing_count,
        f.bureau_inquiries_1y,
        f.bureau_loan_count,
        f.bureau_active_loan_count,
        f.bureau_total_overdue_amount,
        f.bureau_debt_to_credit_ratio,
        f.bureau_total_dpd_months,
        f.bureau_severe_dpd_months,
        f.prev_app_count,
        f.prev_refusal_rate,
        f.prev_avg_credit_to_app_ratio,
        f.days_since_last_prev_decision,
        f.inst_late_payment_rate,
        f.inst_dpd_31_60_count,
        f.inst_dpd_60_plus_count,
        f.inst_max_dpd,
        f.inst_underpaid_rate,
        f.inst_payment_to_due_ratio,
        f.pos_max_dpd,
        f.cc_avg_utilization_ratio,
        f.cc_max_dpd,
        d.age_years,
        d.employment_years,
        d.is_employed_sentinel,
        d.is_thin_file,
        d.region_rating,
        d.owns_car,
        d.owns_realty,
        d.gender,
        d.education_type,
        d.income_type,
        d.housing_type,
        d.borrower_history_segment,
        d.worst_historical_dpd_bucket
    FROM analytics_marts.fct_loan_applications f
    INNER JOIN analytics_marts.dim_borrowers d
        ON f.sk_id_curr = d.sk_id_curr
    ORDER BY f.sk_id_curr;
    """
    with conn.cursor() as cur:
        cur.execute(query)
        cols = [desc[0] for desc in cur.description]
        rows = cur.fetchall()

    df = pd.DataFrame(rows, columns=cols)

    # Convert Postgres Decimal columns cleanly to float64
    for col in NUMERIC_FEATURES:
        df[col] = pd.to_numeric(df[col], errors="coerce").replace([np.inf, -np.inf], np.nan)
    for col in FLAG_FEATURES:
        df[col] = df[col].astype(int)
    for col in CATEGORICAL_FEATURES:
        df[col] = df[col].fillna("Missing").astype(str)

    df["is_default"] = df["is_default"].astype(int)
    return df


def compute_information_value(df: pd.DataFrame, target_col: str = "is_default") -> pd.DataFrame:
    """Compute banking-standard Information Value (IV) treating Missing as its own bin."""
    y = df[target_col]
    total_good = (y == 0).sum()
    total_bad = (y == 1).sum()
    eps = 0.5

    records = []
    all_features = NUMERIC_FEATURES + CATEGORICAL_FEATURES + FLAG_FEATURES

    for col in all_features:
        s = df[col]
        if col in NUMERIC_FEATURES:
            non_null = s.dropna()
            try:
                binned = pd.qcut(non_null, q=10, duplicates="drop").astype(str)
            except ValueError:
                binned = non_null.astype(str)
            groups = pd.Series("Missing", index=df.index, dtype="object")
            groups.loc[non_null.index] = binned
        else:
            groups = s.fillna("Missing").astype(str)

        ct = pd.crosstab(groups, y)
        good = ct.get(0, pd.Series(0, index=ct.index))
        bad = ct.get(1, pd.Series(0, index=ct.index))

        dist_good = (good + eps) / (total_good + eps * len(ct))
        dist_bad = (bad + eps) / (total_bad + eps * len(ct))
        woe = np.log(dist_good / dist_bad)
        iv = float(((dist_good - dist_bad) * woe).sum())

        if iv >= 0.30:
            strength = "Strong"
        elif iv >= 0.10:
            strength = "Medium"
        elif iv >= 0.02:
            strength = "Weak"
        else:
            strength = "Unpredictive"

        records.append({
            "feature": col,
            "missing_pct": round(100.0 * df[col].isna().mean(), 2),
            "information_value": round(iv, 4),
            "predictive_power": strength,
        })

    return pd.DataFrame(records).sort_values("information_value", ascending=False).reset_index(drop=True)


def build_pipeline() -> Pipeline:
    """Create a leak-free, explainable Logistic Regression scorecard pipeline."""
    num_pipe = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("scaler", StandardScaler()),
    ])

    cat_pipe = Pipeline([
        ("ohe", OneHotEncoder(handle_unknown="ignore", drop="first")),
    ])

    preprocessor = ColumnTransformer(
        transformers=[
            ("num", num_pipe, NUMERIC_FEATURES),
            ("flags", "passthrough", FLAG_FEATURES),
            ("cat", cat_pipe, CATEGORICAL_FEATURES),
        ]
    )

    return Pipeline([
        ("prep", preprocessor),
        ("clf", LogisticRegression(C=0.5, max_iter=1000, solver="lbfgs")),
    ])


def compute_ks_statistic(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    """Compute banking-standard Kolmogorov-Smirnov (KS) separation statistic."""
    fpr, tpr, _ = roc_curve(y_true, y_prob)
    return float(np.max(tpr - fpr))


def pd_to_credit_score(pd_prob: np.ndarray) -> np.ndarray:
    """
    Map Probability of Default (PD) to a standard 300-850 credit score scale.
    Convention: Base score = 600 at 50:1 good:bad odds; PDO (Points to Double Odds) = 40.
    """
    p = np.clip(pd_prob, 1e-5, 1.0 - 1e-5)
    odds = (1.0 - p) / p
    factor = 40.0 / np.log(2.0)
    offset = 600.0 - factor * np.log(50.0)
    scores = np.round(offset + factor * np.log(odds))
    return np.clip(scores, 300, 850).astype(int)


def assign_risk_tier(pd_prob: float) -> str:
    if pd_prob < 0.03:
        return "Tier A - Prime (<3%)"
    elif pd_prob < 0.06:
        return "Tier B - Low Risk (3-6%)"
    elif pd_prob < 0.10:
        return "Tier C - Standard (6-10%)"
    elif pd_prob < 0.18:
        return "Tier D - Elevated (10-18%)"
    else:
        return "Tier E - High Risk (18%+)"


def write_scores_to_postgres(conn, scored_df: pd.DataFrame) -> None:
    """Bulk-load scored risk mart back into analytics_marts via PostgreSQL COPY."""
    ddl = """
    DROP TABLE IF EXISTS analytics_marts.mart_credit_risk_scores CASCADE;
    CREATE TABLE analytics_marts.mart_credit_risk_scores (
        sk_id_curr              BIGINT PRIMARY KEY,
        pd_score                NUMERIC(8,6) NOT NULL,
        credit_score            INT NOT NULL,
        risk_tier               TEXT NOT NULL,
        risk_tier_sort          INT NOT NULL,
        risk_decile             INT NOT NULL,
        risk_percentile         INT NOT NULL,
        expected_loss_lgd70     NUMERIC(18,2) NOT NULL
    );
    """
    buf = io.StringIO()
    scored_df.to_csv(buf, index=False, header=False)
    buf.seek(0)

    with conn.cursor() as cur:
        cur.execute(ddl)
        cur.copy_expert(
            "COPY analytics_marts.mart_credit_risk_scores FROM STDIN WITH (FORMAT CSV);",
            buf,
        )
        cur.execute("CREATE INDEX idx_risk_scores_tier ON analytics_marts.mart_credit_risk_scores (risk_tier);")
        cur.execute("CREATE INDEX idx_risk_scores_pct ON analytics_marts.mart_credit_risk_scores (risk_percentile);")
        cur.execute("ANALYZE analytics_marts.mart_credit_risk_scores;")
    conn.commit()


def main():
    t0 = time.time()
    conn = get_connection()

    try:
        print("[1/5] Loading 307,511 clean borrower records from PostgreSQL Gold Marts ...")
        df = load_mart_data(conn)
        print(f"      Loaded {len(df):,} rows x {df.shape[1]} columns in {time.time() - t0:.1f}s")

        # -------------------------------------------------------------------
        # Step 2: Information Value (IV) Ranking
        # -------------------------------------------------------------------
        print("\n[2/5] Computing Weight of Evidence (WoE) & Information Value (IV) ...")
        iv_df = compute_information_value(df)
        iv_df.to_csv(IV_CSV_PATH, index=False)
        print("      Top 12 Risk Drivers by Information Value (IV):")
        print(iv_df.head(12).to_string(index=False))

        # -------------------------------------------------------------------
        # Step 3: 5-Fold Out-of-Fold Logistic Regression Scorecard
        # -------------------------------------------------------------------
        print("\n[3/5] Training 5-Fold Stratified Out-of-Fold Logistic Regression Scorecard ...")
        X = df[NUMERIC_FEATURES + FLAG_FEATURES + CATEGORICAL_FEATURES].copy()

        # Clip extreme 0.001% income outliers before linear modeling (99.9th pct cap)
        income_cap = float(X["annual_income"].quantile(0.999))
        X["annual_income"] = X["annual_income"].clip(upper=income_cap)
        X["credit_to_income_ratio"] = X["credit_to_income_ratio"].clip(upper=float(X["credit_to_income_ratio"].quantile(0.999)))

        y = df["is_default"].values
        skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        oof_pd = np.zeros(len(df), dtype=float)

        fold_aucs = []
        for fold, (train_idx, val_idx) in enumerate(skf.split(X, y), start=1):
            pipe = build_pipeline()
            pipe.fit(X.iloc[train_idx], y[train_idx])
            val_prob = pipe.predict_proba(X.iloc[val_idx])[:, 1]
            oof_pd[val_idx] = val_prob
            fold_auc = roc_auc_score(y[val_idx], val_prob)
            fold_aucs.append(fold_auc)
            print(f"      Fold {fold} Out-of-Sample ROC-AUC: {fold_auc:.4f}")

        overall_roc = roc_auc_score(y, oof_pd)
        overall_pr = average_precision_score(y, oof_pd)
        overall_ks = compute_ks_statistic(y, oof_pd)
        baseline_rate = float(y.mean())

        print("\n      === OUT-OF-SAMPLE SCORECARD VALIDATION ===")
        print(f"      ROC-AUC            : {overall_roc:.4f}")
        print(f"      PR-AUC (Avg Prec)  : {overall_pr:.4f} (Baseline = {baseline_rate:.4f}, Lift = {overall_pr / baseline_rate:.2f}x)")
        print(f"      KS Statistic       : {overall_ks:.4f} ({overall_ks * 100:.1f} pts separation)")

        # -------------------------------------------------------------------
        # Step 4: Score Portfolio, Risk Tiers & Expected Loss (LGD = 70%)
        # -------------------------------------------------------------------
        print("\n[4/5] Assigning Credit Scores (300-850), Risk Tiers (A-E) & Percentiles ...")
        credit_scores = pd_to_credit_score(oof_pd)
        risk_tiers = [assign_risk_tier(p) for p in oof_pd]
        tier_sort_map = {
            "Tier A - Prime (<3%)": 1,
            "Tier B - Low Risk (3-6%)": 2,
            "Tier C - Standard (6-10%)": 3,
            "Tier D - Elevated (10-18%)": 4,
            "Tier E - High Risk (18%+)": 5,
        }

        # Rank 1 = Safest, 100 = Riskiest 1% (strictly uniform percentiles for Power BI What-If Slider)
        ranks = pd.Series(oof_pd).rank(method="first")
        risk_decile = pd.qcut(ranks, q=10, labels=range(1, 11)).astype(int)
        risk_percentile = pd.qcut(ranks, q=100, labels=range(1, 101)).astype(int)

        expected_loss_lgd70 = np.round(oof_pd * df["loan_credit_amount"].values * 0.70, 2)

        scored_df = pd.DataFrame({
            "sk_id_curr": df["sk_id_curr"].values,
            "pd_score": np.round(oof_pd, 6),
            "credit_score": credit_scores,
            "risk_tier": risk_tiers,
            "risk_tier_sort": [tier_sort_map[t] for t in risk_tiers],
            "risk_decile": risk_decile.values,
            "risk_percentile": risk_percentile.values,
            "expected_loss_lgd70": expected_loss_lgd70,
        })

        # Diagnostic Risk-Tier Validation Table
        diag = scored_df.copy()
        diag["is_default"] = y
        diag["loan_credit_amount"] = df["loan_credit_amount"].values

        tier_summary = (
            diag.groupby(["risk_tier_sort", "risk_tier"], as_index=False)
            .agg(
                loans=("sk_id_curr", "count"),
                defaults=("is_default", "sum"),
                avg_pd_pct=("pd_score", lambda s: round(100.0 * s.mean(), 2)),
                actual_default_pct=("is_default", lambda s: round(100.0 * s.mean(), 2)),
                avg_credit_score=("credit_score", lambda s: int(round(s.mean()))),
                total_exposure_m=("loan_credit_amount", lambda s: round(s.sum() / 1e6, 1)),
            )
            .sort_values("risk_tier_sort")
            .drop(columns=["risk_tier_sort"])
        )
        tier_summary["share_of_loans_pct"] = (100.0 * tier_summary["loans"] / len(diag)).round(2)
        tier_summary["share_of_defaults_pct"] = (100.0 * tier_summary["defaults"] / diag["is_default"].sum()).round(2)

        print("\n      === RISK TIER CALIBRATION & LIFT TABLE ===")
        print(tier_summary.to_string(index=False))

        # Cutoff Simulation Preview (Rejecting Top 10% vs Top 20% Riskiest)
        cutoff_lines = []
        for reject_pct in [5, 10, 15, 20]:
            cutoff_mask = diag["risk_percentile"] > (100 - reject_pct)
            def_captured = 100.0 * diag.loc[cutoff_mask, "is_default"].sum() / diag["is_default"].sum()
            vol_lost = 100.0 * diag.loc[cutoff_mask, "loan_credit_amount"].sum() / diag["loan_credit_amount"].sum()
            remaining_def_rate = 100.0 * diag.loc[~cutoff_mask, "is_default"].mean()
            line = (
                f"      Reject Top {reject_pct:>2}% Riskiest -> "
                f"Prevents {def_captured:>5.1f}% of ALL defaults | "
                f"Gives up {vol_lost:>4.1f}% loan volume | "
                f"New Portfolio Default Rate: {remaining_def_rate:.2f}%"
            )
            cutoff_lines.append(line)

        print("\n      === UNDERWRITING CUTOFF SIMULATOR PREVIEW ===")
        for line in cutoff_lines:
            print(line)

        # -------------------------------------------------------------------
        # Step 5: Write Scored Mart Back to PostgreSQL
        # -------------------------------------------------------------------
        print("\n[5/5] Writing analytics_marts.mart_credit_risk_scores back to PostgreSQL ...")
        write_scores_to_postgres(conn, scored_df)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM analytics_marts.mart_credit_risk_scores;")
            pg_count = cur.fetchone()[0]
        print(f"      [OK] Persisted {pg_count:,} scored rows to analytics_marts.mart_credit_risk_scores")

        # Save executive validation report for GitHub docs
        report_text = "\n".join([
            "HOME CREDIT DEFAULT RISK -- CREDIT RISK SCORECARD VALIDATION REPORT",
            "=" * 78,
            f"Scored Applicants      : {len(scored_df):,}",
            f"Baseline Default Rate  : {baseline_rate * 100:.2f}%",
            f"Out-of-Sample ROC-AUC  : {overall_roc:.4f}",
            f"Out-of-Sample PR-AUC   : {overall_pr:.4f} ({overall_pr / baseline_rate:.2f}x lift over baseline)",
            f"Kolmogorov-Smirnov (KS): {overall_ks:.4f} ({overall_ks * 100:.1f} pts)",
            "",
            "TOP 12 FEATURES BY INFORMATION VALUE (IV):",
            iv_df.head(12).to_string(index=False),
            "",
            "RISK TIER CALIBRATION TABLE:",
            tier_summary.to_string(index=False),
            "",
            "UNDERWRITING CUTOFF SIMULATOR PREVIEW:",
            *cutoff_lines,
            "",
            f"Total runtime: {time.time() - t0:.1f}s",
        ])
        REPORT_PATH.write_text(report_text, encoding="utf-8")
        print(f"      [SAVED] {IV_CSV_PATH} and {REPORT_PATH}")
        print(f"      Done in {time.time() - t0:.1f}s.")

    finally:
        conn.close()


if __name__ == "__main__":
    main()
