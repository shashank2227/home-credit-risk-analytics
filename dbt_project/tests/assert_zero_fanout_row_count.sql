-- Singular Proof Test: Fails if multi-grain rollups introduced ANY fan-out duplicates,
-- dropped applicants, or distorted total portfolio loan exposure by even 0.01.
WITH stg_check AS (
    SELECT
        COUNT(*) AS row_cnt,
        SUM(loan_credit_amount) AS total_credit
    FROM {{ ref('stg_hc__applications') }}
),
fct_check AS (
    SELECT
        COUNT(*) AS row_cnt,
        SUM(loan_credit_amount) AS total_credit
    FROM {{ ref('fct_loan_applications') }}
),
dim_check AS (
    SELECT COUNT(*) AS row_cnt
    FROM {{ ref('dim_borrowers') }}
)

SELECT
    s.row_cnt AS stg_rows,
    f.row_cnt AS fct_rows,
    d.row_cnt AS dim_rows,
    s.total_credit AS stg_credit,
    f.total_credit AS fct_credit
FROM stg_check s
CROSS JOIN fct_check f
CROSS JOIN dim_check d
WHERE s.row_cnt <> f.row_cnt
   OR s.row_cnt <> d.row_cnt
   OR s.total_credit <> f.total_credit
