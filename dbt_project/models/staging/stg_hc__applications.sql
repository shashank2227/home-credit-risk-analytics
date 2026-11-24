WITH source AS (
    SELECT * FROM {{ source('raw_home_credit', 'application_train') }}
)

SELECT
    sk_id_curr,
    target::NUMERIC::INT AS is_default,
    name_contract_type AS contract_type,
    CASE
        WHEN code_gender = 'XNA' THEN NULL
        ELSE code_gender
    END AS gender,
    (flag_own_car = 'Y') AS owns_car,
    (flag_own_realty = 'Y') AS owns_realty,
    cnt_children::NUMERIC::INT AS num_children,
    amt_income_total::NUMERIC(18,2) AS annual_income,
    (amt_income_total::NUMERIC > 10000000) AS is_income_outlier,
    amt_credit::NUMERIC(18,2) AS loan_credit_amount,
    amt_annuity::NUMERIC(18,2) AS loan_annuity_amount,
    amt_goods_price::NUMERIC(18,2) AS goods_price,
    name_income_type AS income_type,
    name_education_type AS education_type,
    name_family_status AS family_status,
    name_housing_type AS housing_type,
    ROUND(ABS(days_birth::NUMERIC) / 365.25, 1) AS age_years,
    (days_employed::NUMERIC = 365243) AS is_employed_sentinel,
    CASE
        WHEN days_employed::NUMERIC = 365243 THEN NULL
        ELSE ROUND(ABS(days_employed::NUMERIC) / 365.25, 2)
    END AS employment_years,
    occupation_type,
    cnt_fam_members::NUMERIC::INT AS family_member_count,
    region_rating_client::NUMERIC::INT AS region_rating,
    organization_type,
    ext_source_1::NUMERIC(10,6) AS ext_source_1,
    ext_source_2::NUMERIC(10,6) AS ext_source_2,
    ext_source_3::NUMERIC(10,6) AS ext_source_3,
    amt_req_credit_bureau_year::NUMERIC::INT AS bureau_inquiries_1y
FROM source
