-- ============================================================================
-- 01_bronze_data_quality_audit.sql
-- Purpose: Profile all 7 raw Home Credit tables (58.4M rows) before building
--          dbt staging models and automated data quality tests.
-- ============================================================================

-- >>> QUERY: 1. Primary Key Integrity & Portfolio Default Baseline
SELECT
    COUNT(*) AS total_rows,
    COUNT(DISTINCT sk_id_curr) AS unique_applicants,
    COUNT(*) - COUNT(DISTINCT sk_id_curr) AS duplicate_keys,
    SUM(CASE WHEN target = '1' THEN 1 ELSE 0 END) AS defaulted_loans,
    ROUND(100.0 * AVG(target::NUMERIC), 2) AS baseline_default_rate_pct
FROM raw.application_train;


-- >>> QUERY: 2. Sentinel Values, Outliers & Critical Missingness Audit
SELECT
    'application_train' AS table_name,
    'days_employed = 365243 (1000-yr sentinel)' AS anomaly_check,
    COUNT(*) FILTER (WHERE days_employed::NUMERIC = 365243) AS affected_rows,
    ROUND(100.0 * COUNT(*) FILTER (WHERE days_employed::NUMERIC = 365243) / COUNT(*), 2) AS pct_of_table
FROM raw.application_train
UNION ALL
SELECT
    'application_train',
    'code_gender = XNA (unknown gender)',
    COUNT(*) FILTER (WHERE code_gender = 'XNA'),
    ROUND(100.0 * COUNT(*) FILTER (WHERE code_gender = 'XNA') / COUNT(*), 4)
FROM raw.application_train
UNION ALL
SELECT
    'application_train',
    'amt_income_total > 10,000,000 (extreme outlier)',
    COUNT(*) FILTER (WHERE amt_income_total::NUMERIC > 10000000),
    ROUND(100.0 * COUNT(*) FILTER (WHERE amt_income_total::NUMERIC > 10000000) / COUNT(*), 4)
FROM raw.application_train
UNION ALL
SELECT
    'application_train',
    'ext_source_1 IS NULL (missing external score 1)',
    COUNT(*) FILTER (WHERE ext_source_1 IS NULL),
    ROUND(100.0 * COUNT(*) FILTER (WHERE ext_source_1 IS NULL) / COUNT(*), 2)
FROM raw.application_train
UNION ALL
SELECT
    'application_train',
    'ext_source_2 IS NULL (missing external score 2)',
    COUNT(*) FILTER (WHERE ext_source_2 IS NULL),
    ROUND(100.0 * COUNT(*) FILTER (WHERE ext_source_2 IS NULL) / COUNT(*), 2)
FROM raw.application_train
UNION ALL
SELECT
    'application_train',
    'ext_source_3 IS NULL (missing external score 3)',
    COUNT(*) FILTER (WHERE ext_source_3 IS NULL),
    ROUND(100.0 * COUNT(*) FILTER (WHERE ext_source_3 IS NULL) / COUNT(*), 2)
FROM raw.application_train
UNION ALL
SELECT
    'previous_application',
    'days_first_drawing = 365243 (sentinel)',
    COUNT(*) FILTER (WHERE days_first_drawing::NUMERIC = 365243),
    ROUND(100.0 * COUNT(*) FILTER (WHERE days_first_drawing::NUMERIC = 365243) / COUNT(*), 2)
FROM raw.previous_application
UNION ALL
SELECT
    'previous_application',
    'days_termination = 365243 (sentinel)',
    COUNT(*) FILTER (WHERE days_termination::NUMERIC = 365243),
    ROUND(100.0 * COUNT(*) FILTER (WHERE days_termination::NUMERIC = 365243) / COUNT(*), 2)
FROM raw.previous_application;


-- >>> QUERY: 3. Thin-File Borrower Risk Analysis (No Bureau History vs. Has History)
WITH bureau_borrowers AS (
    SELECT DISTINCT sk_id_curr
    FROM raw.bureau
)
SELECT
    CASE
        WHEN b.sk_id_curr IS NOT NULL THEN 'Has External Bureau History'
        ELSE 'Thin-File (No Bureau Record)'
    END AS borrower_segment,
    COUNT(*) AS applicant_count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS portfolio_share_pct,
    ROUND(100.0 * AVG(a.target::NUMERIC), 2) AS default_rate_pct
FROM raw.application_train a
LEFT JOIN bureau_borrowers b
    ON a.sk_id_curr = b.sk_id_curr
GROUP BY 1
ORDER BY 1;


-- >>> QUERY: 4. Multi-Grain Fan-Out Risk & Out-of-Scope (Test Set) ID Audit
WITH train_ids AS (
    SELECT sk_id_curr FROM raw.application_train
),
bureau_agg AS (
    SELECT sk_id_curr, COUNT(*) AS cnt FROM raw.bureau GROUP BY sk_id_curr
),
prev_agg AS (
    SELECT sk_id_curr, COUNT(*) AS cnt FROM raw.previous_application GROUP BY sk_id_curr
),
pos_agg AS (
    SELECT sk_id_curr, COUNT(*) AS cnt FROM raw.pos_cash_balance GROUP BY sk_id_curr
),
cc_agg AS (
    SELECT sk_id_curr, COUNT(*) AS cnt FROM raw.credit_card_balance GROUP BY sk_id_curr
),
inst_agg AS (
    SELECT sk_id_curr, COUNT(*) AS cnt FROM raw.installments_payments GROUP BY sk_id_curr
)
SELECT
    'bureau' AS child_table,
    COUNT(*) AS distinct_borrowers,
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NOT NULL) AS matched_in_train,
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NULL) AS out_of_scope_ids,
    MAX(c.cnt) AS max_rows_per_borrower,
    ROUND(AVG(c.cnt), 1) AS avg_rows_per_borrower
FROM bureau_agg c LEFT JOIN train_ids t ON c.sk_id_curr = t.sk_id_curr
UNION ALL
SELECT
    'previous_application',
    COUNT(*),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NOT NULL),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NULL),
    MAX(c.cnt),
    ROUND(AVG(c.cnt), 1)
FROM prev_agg c LEFT JOIN train_ids t ON c.sk_id_curr = t.sk_id_curr
UNION ALL
SELECT
    'pos_cash_balance',
    COUNT(*),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NOT NULL),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NULL),
    MAX(c.cnt),
    ROUND(AVG(c.cnt), 1)
FROM pos_agg c LEFT JOIN train_ids t ON c.sk_id_curr = t.sk_id_curr
UNION ALL
SELECT
    'credit_card_balance',
    COUNT(*),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NOT NULL),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NULL),
    MAX(c.cnt),
    ROUND(AVG(c.cnt), 1)
FROM cc_agg c LEFT JOIN train_ids t ON c.sk_id_curr = t.sk_id_curr
UNION ALL
SELECT
    'installments_payments',
    COUNT(*),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NOT NULL),
    COUNT(*) FILTER (WHERE t.sk_id_curr IS NULL),
    MAX(c.cnt),
    ROUND(AVG(c.cnt), 1)
FROM inst_agg c LEFT JOIN train_ids t ON c.sk_id_curr = t.sk_id_curr;


-- >>> QUERY: 5. Repayment Behavior Preview (13.6M Installment Payments)
SELECT
    COUNT(*) AS total_installments,
    COUNT(*) FILTER (WHERE days_entry_payment IS NULL OR amt_payment IS NULL) AS missing_payment_rows,
    COUNT(*) FILTER (WHERE days_entry_payment::NUMERIC > days_instalment::NUMERIC) AS late_payment_rows,
    ROUND(100.0 * COUNT(*) FILTER (WHERE days_entry_payment::NUMERIC > days_instalment::NUMERIC) / COUNT(*), 2) AS late_payment_pct,
    COUNT(*) FILTER (WHERE amt_payment::NUMERIC < amt_instalment::NUMERIC) AS underpaid_rows,
    ROUND(100.0 * COUNT(*) FILTER (WHERE amt_payment::NUMERIC < amt_instalment::NUMERIC) / COUNT(*), 2) AS underpaid_pct
FROM raw.installments_payments;


-- >>> QUERY: 6. External Bureau Monthly Status Distribution (27.3M Rows)
SELECT
    status AS bureau_status_code,
    CASE status
        WHEN 'C' THEN 'Closed'
        WHEN 'X' THEN 'Status Unknown'
        WHEN '0' THEN 'No DPD (Current)'
        WHEN '1' THEN '1-30 DPD'
        WHEN '2' THEN '31-60 DPD'
        WHEN '3' THEN '61-90 DPD'
        WHEN '4' THEN '91-120 DPD'
        WHEN '5' THEN '120+ DPD / Write-off'
        ELSE 'Other'
    END AS status_meaning,
    COUNT(*) AS monthly_records,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_share
FROM raw.bureau_balance
GROUP BY status
ORDER BY monthly_records DESC;
