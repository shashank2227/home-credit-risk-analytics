{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

WITH scoped_applicants AS (
    SELECT sk_id_curr FROM {{ ref('stg_hc__applications') }}
),

-- Step 1: Compress 27.3M monthly bureau snapshots to 1 row per external loan (sk_id_bureau)
bureau_balance_by_loan AS (
    SELECT
        sk_id_bureau,
        COUNT(*) AS bb_months_count,
        COUNT(*) FILTER (WHERE is_dpd_month) AS bb_dpd_months,
        COUNT(*) FILTER (WHERE is_severe_dpd_month) AS bb_severe_dpd_months,
        COUNT(*) FILTER (WHERE is_writeoff_dpd_month) AS bb_writeoff_months
    FROM {{ ref('stg_hc__bureau_balance') }}
    GROUP BY sk_id_bureau
),

-- Step 2: Join to external bureau loans (filtered to in-scope applicants) & roll up to borrower grain
bureau_enriched AS (
    SELECT
        b.*,
        COALESCE(bb.bb_months_count, 0) AS bb_months_count,
        COALESCE(bb.bb_dpd_months, 0) AS bb_dpd_months,
        COALESCE(bb.bb_severe_dpd_months, 0) AS bb_severe_dpd_months,
        COALESCE(bb.bb_writeoff_months, 0) AS bb_writeoff_months
    FROM {{ ref('stg_hc__bureau') }} b
    INNER JOIN scoped_applicants s
        ON b.sk_id_curr = s.sk_id_curr
    LEFT JOIN bureau_balance_by_loan bb
        ON b.sk_id_bureau = bb.sk_id_bureau
)

SELECT
    sk_id_curr,
    COUNT(*) AS bureau_loan_count,
    COUNT(*) FILTER (WHERE bureau_credit_status = 'Active') AS bureau_active_loan_count,
    COUNT(*) FILTER (WHERE bureau_credit_status = 'Closed') AS bureau_closed_loan_count,
    COUNT(*) FILTER (WHERE bureau_credit_status = 'Bad debt') AS bureau_bad_debt_loan_count,
    COALESCE(SUM(credit_amount), 0)::NUMERIC(18,2) AS bureau_total_credit_amount,
    COALESCE(SUM(debt_amount), 0)::NUMERIC(18,2) AS bureau_total_debt_amount,
    COALESCE(SUM(overdue_amount), 0)::NUMERIC(18,2) AS bureau_total_overdue_amount,
    COALESCE(MAX(days_overdue), 0) AS bureau_max_days_overdue,
    ROUND(
        (COALESCE(SUM(debt_amount), 0) / NULLIF(SUM(credit_amount), 0))::NUMERIC,
        4
    ) AS bureau_debt_to_credit_ratio,
    SUM(bb_dpd_months)::INT AS bureau_total_dpd_months,
    SUM(bb_severe_dpd_months)::INT AS bureau_severe_dpd_months,
    SUM(bb_writeoff_months)::INT AS bureau_writeoff_months,
    (SUM(bb_writeoff_months) > 0 OR COUNT(*) FILTER (WHERE bureau_credit_status = 'Bad debt') > 0) AS bureau_has_writeoff_history
FROM bureau_enriched
GROUP BY sk_id_curr
