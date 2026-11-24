{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

WITH scoped_prev AS (
    SELECT p.*
    FROM {{ ref('stg_hc__previous_applications') }} p
    INNER JOIN {{ ref('stg_hc__applications') }} a
        ON p.sk_id_curr = a.sk_id_curr
)

SELECT
    sk_id_curr,
    COUNT(*) AS prev_app_count,
    COUNT(*) FILTER (WHERE prev_contract_status = 'Approved') AS prev_approved_count,
    COUNT(*) FILTER (WHERE prev_contract_status = 'Refused') AS prev_refused_count,
    COUNT(*) FILTER (WHERE prev_contract_status = 'Canceled') AS prev_canceled_count,
    ROUND(
        (COUNT(*) FILTER (WHERE prev_contract_status = 'Approved')::NUMERIC / NULLIF(COUNT(*), 0)),
        4
    ) AS prev_approval_rate,
    ROUND(
        (COUNT(*) FILTER (WHERE prev_contract_status = 'Refused')::NUMERIC / NULLIF(COUNT(*), 0)),
        4
    ) AS prev_refusal_rate,
    ROUND(AVG(prev_credit_amount)::NUMERIC, 2) AS prev_avg_credit_amount,
    ROUND(
        AVG(
            CASE
                WHEN prev_application_amount > 0
                THEN prev_credit_amount / prev_application_amount
            END
        )::NUMERIC,
        4
    ) AS prev_avg_credit_to_app_ratio,
    MAX(days_since_decision) AS days_since_last_prev_decision
FROM scoped_prev
GROUP BY sk_id_curr
