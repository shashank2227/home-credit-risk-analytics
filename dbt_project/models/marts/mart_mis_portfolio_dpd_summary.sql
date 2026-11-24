{{ config(materialized='table') }}

SELECT
    f.contract_type,
    d.income_type,
    d.borrower_history_segment,
    d.worst_historical_dpd_bucket,
    d.age_band,
    COUNT(*) AS total_applications,
    SUM(f.is_default) AS defaulted_loans,
    ROUND((100.0 * AVG(f.is_default))::NUMERIC, 2) AS default_rate_pct,
    SUM(f.loan_credit_amount)::NUMERIC(18,2) AS total_credit_exposure,
    SUM(CASE WHEN f.is_default = 1 THEN f.loan_credit_amount ELSE 0 END)::NUMERIC(18,2) AS defaulted_credit_exposure,
    ROUND(AVG(f.loan_credit_amount)::NUMERIC, 2) AS avg_loan_amount,
    ROUND(AVG(f.credit_to_income_ratio)::NUMERIC, 2) AS avg_credit_to_income_ratio,
    ROUND((100.0 * AVG(f.inst_late_payment_rate))::NUMERIC, 2) AS avg_late_payment_rate_pct
FROM {{ ref('fct_loan_applications') }} f
INNER JOIN {{ ref('dim_borrowers') }} d
    ON f.sk_id_curr = d.sk_id_curr
GROUP BY 1, 2, 3, 4, 5
