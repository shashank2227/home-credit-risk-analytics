{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

WITH scoped_inst AS (
    SELECT i.*
    FROM {{ ref('stg_hc__installments_payments') }} i
    INNER JOIN {{ ref('stg_hc__applications') }} a
        ON i.sk_id_curr = a.sk_id_curr
)

SELECT
    sk_id_curr,
    COUNT(*) AS inst_total_payments,
    COUNT(*) FILTER (WHERE is_late_payment = TRUE) AS inst_late_payment_count,
    ROUND(
        AVG(
            CASE
                WHEN is_late_payment = TRUE THEN 1.0
                WHEN is_late_payment = FALSE THEN 0.0
            END
        )::NUMERIC,
        4
    ) AS inst_late_payment_rate,
    COUNT(*) FILTER (WHERE days_past_due BETWEEN 1 AND 30) AS inst_dpd_1_30_count,
    COUNT(*) FILTER (WHERE days_past_due BETWEEN 31 AND 60) AS inst_dpd_31_60_count,
    COUNT(*) FILTER (WHERE days_past_due > 60) AS inst_dpd_60_plus_count,
    GREATEST(0, COALESCE(MAX(days_past_due), 0)) AS inst_max_dpd,
    ROUND(
        COALESCE(AVG(days_past_due) FILTER (WHERE days_past_due > 0), 0)::NUMERIC,
        2
    ) AS inst_avg_dpd_when_late,
    COUNT(*) FILTER (WHERE is_underpayment = TRUE) AS inst_underpaid_count,
    ROUND(
        AVG(
            CASE
                WHEN is_underpayment = TRUE THEN 1.0
                WHEN is_underpayment = FALSE THEN 0.0
            END
        )::NUMERIC,
        4
    ) AS inst_underpaid_rate,
    COALESCE(SUM(underpayment_amount) FILTER (WHERE underpayment_amount > 0), 0)::NUMERIC(18,2) AS inst_total_underpayment_amount,
    ROUND(
        (SUM(amount_paid) / NULLIF(SUM(amount_due), 0))::NUMERIC,
        4
    ) AS inst_payment_to_due_ratio
FROM scoped_inst
GROUP BY sk_id_curr
