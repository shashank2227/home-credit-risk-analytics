WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'previous_application') }}
)

SELECT
    sk_id_prev,
    sk_id_curr,
    name_contract_type AS prev_contract_type,
    amt_annuity::NUMERIC(18,2) AS prev_annuity_amount,
    amt_application::NUMERIC(18,2) AS prev_application_amount,
    amt_credit::NUMERIC(18,2) AS prev_credit_amount,
    amt_down_payment::NUMERIC(18,2) AS prev_down_payment,
    amt_goods_price::NUMERIC(18,2) AS prev_goods_price,
    name_contract_status AS prev_contract_status,
    days_decision::NUMERIC::INT AS days_since_decision,
    name_payment_type AS prev_payment_type,
    code_reject_reason AS reject_reason_code,
    name_client_type AS client_type,
    channel_type,
    cnt_payment::NUMERIC::INT AS prev_term_months,
    (days_first_drawing::NUMERIC = 365243) AS is_first_drawing_sentinel,
    CASE
        WHEN days_first_drawing::NUMERIC = 365243 THEN NULL
        ELSE days_first_drawing::NUMERIC::INT
    END AS days_first_drawing,
    (days_termination::NUMERIC = 365243) AS is_termination_sentinel,
    CASE
        WHEN days_termination::NUMERIC = 365243 THEN NULL
        ELSE days_termination::NUMERIC::INT
    END AS days_termination
FROM source
