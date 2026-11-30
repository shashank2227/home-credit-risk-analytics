-- ============================================================================
-- 02_create_pbi_semantic_views.sql
-- Purpose: Slim, BI-ready Kimball Star Schema views for Power BI Desktop.
--          Joins dbt Gold Marts with Sprint 5 Python Credit Risk Scores.
-- ============================================================================

-- 1. Dimension: Risk Tiers (5 rows — true 1-to-Many with guaranteed sort order)
CREATE OR REPLACE VIEW analytics_marts.vw_pbi_dim_risk_tiers AS
SELECT * FROM (VALUES
    (1, 'Tier A - Prime (<3%)',      'Auto-Approve (Fast Track)'),
    (2, 'Tier B - Low Risk (3-6%)',  'Auto-Approve (Standard)'),
    (3, 'Tier C - Standard (6-10%)', 'Approve w/ Standard Pricing'),
    (4, 'Tier D - Elevated (10-18%)','Manual Underwriting / Risk Pricing'),
    (5, 'Tier E - High Risk (18%+)', 'Auto-Decline Candidate')
) AS t(risk_tier_sort, risk_tier, underwriting_policy);


-- 2. Dimension: Worst Historical DPD Buckets (4 rows — true 1-to-Many with sort order)
CREATE OR REPLACE VIEW analytics_marts.vw_pbi_dim_dpd_buckets AS
SELECT * FROM (VALUES
    (1, '0 DPD (Clean)',     'Current / Clean'),
    (2, '1-30 DPD',          'Early Delinquency'),
    (3, '31-60 DPD',         'Moderate Delinquency'),
    (4, '60+ DPD / Severe',  'Severe Delinquency / Write-Off')
) AS t(dpd_bucket_sort, worst_historical_dpd_bucket, delinquency_severity);


-- 3. Dimension: Borrowers (307,511 rows — Demographics & Segments for BI Slicers)
CREATE OR REPLACE VIEW analytics_marts.vw_pbi_dim_borrowers AS
SELECT
    sk_id_curr,
    gender,
    age_years,
    age_band,
    income_type,
    education_type,
    family_status,
    housing_type,
    occupation_type,
    region_rating,
    owns_car,
    owns_realty,
    employment_years,
    is_employed_sentinel,
    employment_tenure_band,
    is_thin_file,
    CASE WHEN is_thin_file THEN 'Thin-File' ELSE 'Bureau-File' END AS file_depth_label,
    borrower_history_segment
FROM analytics_marts.dim_borrowers;


-- 4. Fact Table: Loans + Behavioral KPIs + Credit Risk Scores (307,511 rows)
CREATE OR REPLACE VIEW analytics_marts.vw_pbi_fct_loans AS
SELECT
    f.sk_id_curr,
    s.risk_tier_sort,
    CASE d.worst_historical_dpd_bucket
        WHEN '0 DPD (Clean)'    THEN 1
        WHEN '1-30 DPD'         THEN 2
        WHEN '31-60 DPD'        THEN 3
        ELSE 4
    END AS dpd_bucket_sort,
    f.contract_type,
    f.is_default,
    f.annual_income,
    f.loan_credit_amount,
    f.loan_annuity_amount,
    f.credit_to_income_ratio,
    f.annuity_to_income_ratio,
    f.estimated_term_months,
    f.ext_source_mean,
    f.ext_source_missing_count,
    f.bureau_loan_count,
    f.bureau_active_loan_count,
    f.bureau_debt_to_credit_ratio,
    f.bureau_total_overdue_amount,
    f.bureau_total_dpd_months,
    f.prev_app_count,
    f.prev_approval_rate,
    f.prev_refusal_rate,
    f.inst_total_payments,
    f.inst_late_payment_rate,
    f.inst_underpaid_rate,
    f.inst_max_dpd,
    f.cc_avg_utilization_ratio,
    s.pd_score,
    s.credit_score,
    s.risk_decile,
    s.risk_percentile,
    s.expected_loss_lgd70
FROM analytics_marts.fct_loan_applications f
INNER JOIN analytics_marts.dim_borrowers d
    ON f.sk_id_curr = d.sk_id_curr
INNER JOIN analytics_marts.mart_credit_risk_scores s
    ON f.sk_id_curr = s.sk_id_curr;
