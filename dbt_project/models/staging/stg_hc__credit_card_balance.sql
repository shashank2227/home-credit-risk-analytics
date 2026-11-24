WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'credit_card_balance') }}
)

SELECT
    sk_id_prev,
    sk_id_curr,
    months_balance::NUMERIC::INT AS months_balance,
    amt_balance::NUMERIC(18,2) AS cc_balance,
    amt_credit_limit_actual::NUMERIC(18,2) AS cc_credit_limit,
    amt_drawings_atm_current::NUMERIC(18,2) AS atm_drawings,
    amt_drawings_current::NUMERIC(18,2) AS total_drawings,
    amt_payment_total_current::NUMERIC(18,2) AS total_payment,
    cnt_drawings_current::NUMERIC::INT AS drawing_count,
    name_contract_status AS cc_contract_status,
    sk_dpd::NUMERIC::INT AS dpd_days,
    sk_dpd_def::NUMERIC::INT AS dpd_days_tolerance
FROM source
