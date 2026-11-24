{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

SELECT
    a.sk_id_curr,
    a.contract_type,
    a.is_default,

    -- Core Financial Exposure & Underwriting Ratios
    a.annual_income,
    a.is_income_outlier,
    a.loan_credit_amount,
    a.loan_annuity_amount,
    a.goods_price,
    ROUND((a.loan_credit_amount / NULLIF(a.annual_income, 0))::NUMERIC, 4) AS credit_to_income_ratio,
    ROUND((a.loan_annuity_amount / NULLIF(a.annual_income, 0))::NUMERIC, 4) AS annuity_to_income_ratio,
    ROUND((a.loan_credit_amount / NULLIF(a.goods_price, 0))::NUMERIC, 4) AS credit_to_goods_ratio,
    ROUND((a.loan_credit_amount / NULLIF(a.loan_annuity_amount, 0))::NUMERIC, 1) AS estimated_term_months,

    -- External Bureau Risk Scores
    a.ext_source_1,
    a.ext_source_2,
    a.ext_source_3,
    CASE
        WHEN a.ext_source_1 IS NOT NULL OR a.ext_source_2 IS NOT NULL OR a.ext_source_3 IS NOT NULL
        THEN ROUND(
            (
                COALESCE(a.ext_source_1, 0) + COALESCE(a.ext_source_2, 0) + COALESCE(a.ext_source_3, 0)
            ) / NULLIF(
                (CASE WHEN a.ext_source_1 IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN a.ext_source_2 IS NOT NULL THEN 1 ELSE 0 END) +
                (CASE WHEN a.ext_source_3 IS NOT NULL THEN 1 ELSE 0 END),
                0
            )::NUMERIC,
            6
        )
    END AS ext_source_mean,
    (
        (CASE WHEN a.ext_source_1 IS NULL THEN 1 ELSE 0 END) +
        (CASE WHEN a.ext_source_2 IS NULL THEN 1 ELSE 0 END) +
        (CASE WHEN a.ext_source_3 IS NULL THEN 1 ELSE 0 END)
    ) AS ext_source_missing_count,
    COALESCE(a.bureau_inquiries_1y, 0) AS bureau_inquiries_1y,

    -- External Credit Bureau Rollups
    COALESCE(b.bureau_loan_count, 0) AS bureau_loan_count,
    COALESCE(b.bureau_active_loan_count, 0) AS bureau_active_loan_count,
    COALESCE(b.bureau_bad_debt_loan_count, 0) AS bureau_bad_debt_loan_count,
    COALESCE(b.bureau_total_credit_amount, 0)::NUMERIC(18,2) AS bureau_total_credit_amount,
    COALESCE(b.bureau_total_debt_amount, 0)::NUMERIC(18,2) AS bureau_total_debt_amount,
    COALESCE(b.bureau_total_overdue_amount, 0)::NUMERIC(18,2) AS bureau_total_overdue_amount,
    COALESCE(b.bureau_max_days_overdue, 0) AS bureau_max_days_overdue,
    b.bureau_debt_to_credit_ratio,
    COALESCE(b.bureau_total_dpd_months, 0) AS bureau_total_dpd_months,
    COALESCE(b.bureau_severe_dpd_months, 0) AS bureau_severe_dpd_months,
    COALESCE(b.bureau_has_writeoff_history, FALSE) AS bureau_has_writeoff_history,

    -- Prior Internal Application Rollups
    COALESCE(p.prev_app_count, 0) AS prev_app_count,
    COALESCE(p.prev_approved_count, 0) AS prev_approved_count,
    COALESCE(p.prev_refused_count, 0) AS prev_refused_count,
    p.prev_approval_rate,
    p.prev_refusal_rate,
    p.prev_avg_credit_amount,
    p.prev_avg_credit_to_app_ratio,
    p.days_since_last_prev_decision,

    -- Internal Installment Repayment & DPD Rollups
    COALESCE(i.inst_total_payments, 0) AS inst_total_payments,
    COALESCE(i.inst_late_payment_count, 0) AS inst_late_payment_count,
    i.inst_late_payment_rate,
    COALESCE(i.inst_dpd_1_30_count, 0) AS inst_dpd_1_30_count,
    COALESCE(i.inst_dpd_31_60_count, 0) AS inst_dpd_31_60_count,
    COALESCE(i.inst_dpd_60_plus_count, 0) AS inst_dpd_60_plus_count,
    COALESCE(i.inst_max_dpd, 0) AS inst_max_dpd,
    i.inst_avg_dpd_when_late,
    COALESCE(i.inst_underpaid_count, 0) AS inst_underpaid_count,
    i.inst_underpaid_rate,
    COALESCE(i.inst_total_underpayment_amount, 0)::NUMERIC(18,2) AS inst_total_underpayment_amount,
    i.inst_payment_to_due_ratio,

    -- POS & Credit Card Behavior Rollups
    COALESCE(pc.pos_months_count, 0) AS pos_months_count,
    COALESCE(pc.pos_max_dpd, 0) AS pos_max_dpd,
    COALESCE(pc.pos_dpd_months_count, 0) AS pos_dpd_months_count,
    COALESCE(pc.cc_months_count, 0) AS cc_months_count,
    pc.cc_avg_balance,
    pc.cc_avg_credit_limit,
    pc.cc_avg_utilization_ratio,
    COALESCE(pc.cc_max_dpd, 0) AS cc_max_dpd,
    COALESCE(pc.cc_dpd_months_count, 0) AS cc_dpd_months_count
FROM {{ ref('stg_hc__applications') }} a
LEFT JOIN {{ ref('int_bureau_borrower_summary') }} b
    ON a.sk_id_curr = b.sk_id_curr
LEFT JOIN {{ ref('int_previous_applications_summary') }} p
    ON a.sk_id_curr = p.sk_id_curr
LEFT JOIN {{ ref('int_installments_dpd_summary') }} i
    ON a.sk_id_curr = i.sk_id_curr
LEFT JOIN {{ ref('int_pos_cc_behavior_summary') }} pc
    ON a.sk_id_curr = pc.sk_id_curr
