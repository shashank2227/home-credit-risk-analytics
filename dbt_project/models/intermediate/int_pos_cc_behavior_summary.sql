{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

WITH scoped_applicants AS (
    SELECT sk_id_curr FROM {{ ref('stg_hc__applications') }}
),

pos_agg AS (
    SELECT
        p.sk_id_curr,
        COUNT(*) AS pos_months_count,
        GREATEST(0, COALESCE(MAX(p.dpd_days), 0)) AS pos_max_dpd,
        COUNT(*) FILTER (WHERE p.dpd_days > 0) AS pos_dpd_months_count
    FROM {{ ref('stg_hc__pos_cash_balance') }} p
    INNER JOIN scoped_applicants s
        ON p.sk_id_curr = s.sk_id_curr
    GROUP BY p.sk_id_curr
),

cc_agg AS (
    SELECT
        c.sk_id_curr,
        COUNT(*) AS cc_months_count,
        ROUND(AVG(c.cc_balance)::NUMERIC, 2) AS cc_avg_balance,
        ROUND(AVG(c.cc_credit_limit)::NUMERIC, 2) AS cc_avg_credit_limit,
        ROUND(
            AVG(
                CASE
                    WHEN c.cc_credit_limit > 0 THEN c.cc_balance / c.cc_credit_limit
                END
            )::NUMERIC,
            4
        ) AS cc_avg_utilization_ratio,
        GREATEST(0, COALESCE(MAX(c.dpd_days), 0)) AS cc_max_dpd,
        COUNT(*) FILTER (WHERE c.dpd_days > 0) AS cc_dpd_months_count
    FROM {{ ref('stg_hc__credit_card_balance') }} c
    INNER JOIN scoped_applicants s
        ON c.sk_id_curr = s.sk_id_curr
    GROUP BY c.sk_id_curr
)

SELECT
    COALESCE(p.sk_id_curr, c.sk_id_curr) AS sk_id_curr,
    COALESCE(p.pos_months_count, 0) AS pos_months_count,
    COALESCE(p.pos_max_dpd, 0) AS pos_max_dpd,
    COALESCE(p.pos_dpd_months_count, 0) AS pos_dpd_months_count,
    COALESCE(c.cc_months_count, 0) AS cc_months_count,
    c.cc_avg_balance,
    c.cc_avg_credit_limit,
    c.cc_avg_utilization_ratio,
    COALESCE(c.cc_max_dpd, 0) AS cc_max_dpd,
    COALESCE(c.cc_dpd_months_count, 0) AS cc_dpd_months_count
FROM pos_agg p
FULL OUTER JOIN cc_agg c
    ON p.sk_id_curr = c.sk_id_curr
