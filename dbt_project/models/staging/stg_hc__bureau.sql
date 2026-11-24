WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'bureau') }}
)

SELECT
    sk_id_bureau,
    sk_id_curr,
    credit_active AS bureau_credit_status,
    credit_currency,
    days_credit::NUMERIC::INT AS days_since_credit_applied,
    credit_day_overdue::NUMERIC::INT AS days_overdue,
    days_credit_enddate::NUMERIC::INT AS days_credit_enddate,
    amt_credit_max_overdue::NUMERIC(18,2) AS max_overdue_amount,
    cnt_credit_prolong::NUMERIC::INT AS credit_prolong_count,
    amt_credit_sum::NUMERIC(18,2) AS credit_amount,
    amt_credit_sum_debt::NUMERIC(18,2) AS debt_amount,
    amt_credit_sum_limit::NUMERIC(18,2) AS credit_limit_amount,
    amt_credit_sum_overdue::NUMERIC(18,2) AS overdue_amount,
    credit_type
FROM source
