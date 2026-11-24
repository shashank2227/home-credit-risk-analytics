WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'pos_cash_balance') }}
)

SELECT
    sk_id_prev,
    sk_id_curr,
    months_balance::NUMERIC::INT AS months_balance,
    cnt_instalment::NUMERIC::INT AS total_installments,
    cnt_instalment_future::NUMERIC::INT AS remaining_installments,
    name_contract_status AS pos_contract_status,
    sk_dpd::NUMERIC::INT AS dpd_days,
    sk_dpd_def::NUMERIC::INT AS dpd_days_tolerance
FROM source
