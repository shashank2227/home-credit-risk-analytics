WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'bureau_balance') }}
)

SELECT
    sk_id_bureau,
    months_balance::NUMERIC::INT AS months_balance,
    status AS bureau_month_status,
    (status IN ('1', '2', '3', '4', '5')) AS is_dpd_month,
    (status IN ('2', '3', '4', '5')) AS is_severe_dpd_month,
    (status = '5') AS is_writeoff_dpd_month
FROM source
