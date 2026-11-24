WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'installments_payments') }}
)

SELECT
    sk_id_prev,
    sk_id_curr,
    num_instalment_version::NUMERIC::INT AS installment_version,
    num_instalment_number::NUMERIC::INT AS installment_number,
    days_instalment::NUMERIC::INT AS days_due,
    days_entry_payment::NUMERIC::INT AS days_paid,
    amt_instalment::NUMERIC(18,2) AS amount_due,
    amt_payment::NUMERIC(18,2) AS amount_paid,
    CASE
        WHEN days_entry_payment IS NOT NULL
        THEN (days_entry_payment::NUMERIC - days_instalment::NUMERIC)::INT
    END AS days_past_due,
    (days_entry_payment::NUMERIC > days_instalment::NUMERIC) AS is_late_payment,
    (amt_payment::NUMERIC < amt_instalment::NUMERIC) AS is_underpayment,
    CASE
        WHEN amt_payment IS NOT NULL AND amt_instalment IS NOT NULL
        THEN (amt_instalment::NUMERIC - amt_payment::NUMERIC)::NUMERIC(18,2)
    END AS underpayment_amount
FROM source
