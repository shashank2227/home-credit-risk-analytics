-- Singular data test: Fails if ANY row violates our underwriting sanity rules
-- (returns 0 rows = PASS).
SELECT
    sk_id_curr,
    is_default,
    age_years,
    employment_years,
    is_employed_sentinel
FROM {{ ref('stg_hc__applications') }}
WHERE is_default NOT IN (0, 1)
   OR employment_years > 100
   OR (is_employed_sentinel = TRUE AND employment_years IS NOT NULL)
   OR age_years < 18
   OR age_years > 100
