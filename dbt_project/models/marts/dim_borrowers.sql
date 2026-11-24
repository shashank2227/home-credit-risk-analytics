{{ config(
    materialized='table',
    indexes=[{'columns': ['sk_id_curr'], 'unique': True}]
) }}

WITH base AS (
    SELECT
        a.sk_id_curr,
        COALESCE(a.gender, 'Unknown') AS gender,
        a.age_years,
        CASE
            WHEN a.age_years < 26 THEN '18-25'
            WHEN a.age_years < 36 THEN '26-35'
            WHEN a.age_years < 46 THEN '36-45'
            WHEN a.age_years < 56 THEN '46-55'
            ELSE '56+'
        END AS age_band,
        a.income_type,
        a.education_type,
        a.family_status,
        a.housing_type,
        COALESCE(a.occupation_type, 'Not Specified') AS occupation_type,
        a.organization_type,
        a.region_rating,
        a.owns_car,
        a.owns_realty,
        a.num_children,
        a.family_member_count,
        a.employment_years,
        a.is_employed_sentinel,
        CASE
            WHEN a.is_employed_sentinel THEN 'Pensioner / Unemployed'
            WHEN a.employment_years < 1 THEN '< 1 Year'
            WHEN a.employment_years < 3 THEN '1-3 Years'
            WHEN a.employment_years < 5 THEN '3-5 Years'
            WHEN a.employment_years < 10 THEN '5-10 Years'
            ELSE '10+ Years'
        END AS employment_tenure_band,
        (b.sk_id_curr IS NULL) AS is_thin_file,
        GREATEST(
            0,
            COALESCE(i.inst_max_dpd, 0),
            COALESCE(pc.pos_max_dpd, 0),
            COALESCE(pc.cc_max_dpd, 0),
            COALESCE(b.bureau_max_days_overdue, 0)
        ) AS max_overall_dpd_days,
        COALESCE(b.bureau_total_dpd_months, 0) AS bureau_total_dpd_months,
        COALESCE(b.bureau_severe_dpd_months, 0) AS bureau_severe_dpd_months,
        COALESCE(b.bureau_writeoff_months, 0) AS bureau_writeoff_months,
        COALESCE(b.bureau_has_writeoff_history, FALSE) AS bureau_has_writeoff_history
    FROM {{ ref('stg_hc__applications') }} a
    LEFT JOIN {{ ref('int_bureau_borrower_summary') }} b
        ON a.sk_id_curr = b.sk_id_curr
    LEFT JOIN {{ ref('int_installments_dpd_summary') }} i
        ON a.sk_id_curr = i.sk_id_curr
    LEFT JOIN {{ ref('int_pos_cc_behavior_summary') }} pc
        ON a.sk_id_curr = pc.sk_id_curr
)

SELECT
    sk_id_curr,
    gender,
    age_years,
    age_band,
    income_type,
    education_type,
    family_status,
    housing_type,
    occupation_type,
    organization_type,
    region_rating,
    owns_car,
    owns_realty,
    num_children,
    family_member_count,
    employment_years,
    is_employed_sentinel,
    employment_tenure_band,
    is_thin_file,
    CASE
        WHEN is_thin_file THEN 'Thin-File (No Bureau)'
        WHEN bureau_has_writeoff_history OR bureau_severe_dpd_months > 0 THEN 'Bureau Severe DPD (30+)'
        WHEN bureau_total_dpd_months > 0 THEN 'Bureau Mild DPD (1-30)'
        ELSE 'Bureau Clean (0 DPD)'
    END AS borrower_history_segment,
    max_overall_dpd_days,
    CASE
        WHEN max_overall_dpd_days = 0 AND bureau_total_dpd_months = 0 THEN '0 DPD (Clean)'
        WHEN max_overall_dpd_days <= 30 AND bureau_severe_dpd_months = 0 AND NOT bureau_has_writeoff_history THEN '1-30 DPD'
        WHEN max_overall_dpd_days <= 60 AND bureau_writeoff_months = 0 AND NOT bureau_has_writeoff_history THEN '31-60 DPD'
        ELSE '60+ DPD / Severe'
    END AS worst_historical_dpd_bucket
FROM base
