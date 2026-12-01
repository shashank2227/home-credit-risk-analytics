# Home Credit Default Risk — End-to-End Credit Risk Analytics & Underwriting Platform

An enterprise-grade BFSI Credit Risk Analytics platform built on **307,511 loan applications** and **58M+ historical behavioral records** (credit bureau, prior applications, installment repayments, POS cash, and credit card balances).

The platform spans **data engineering (PostgreSQL + dbt Kimball Star Schema)**, **predictive risk modeling (Python WoE/IV + 5-Fold Out-of-Fold Logistic Regression Scorecard)**, **executive BI (3-Page Power BI Dashboard with a Live Risk-Appetite Profit Simulator)**, and **automated financial reporting (4-Tab Formula-Driven Excel MIS Pack)**.

---

## Power BI Executive Dashboard

### 1. Executive Portfolio Overview (Baseline Health & Scorecard Calibration)
![Executive Portfolio Overview](docs/pbi_page1_overview.png)

### 2. Risk-Appetite What-If Simulator (Live Profit Optimization Curve)
![Risk-Appetite Simulator](docs/pbi_page2_simulator.png)

### 3. Borrower & DPD Diagnostics (Demographics, Tenure Sentinel & Behavioral Profile)
![Borrower and DPD Diagnostics](docs/pbi_page3_diagnostics.png)

---

## Executive Impact & Key Findings

* **Headline Policy Recommendation (`70%` LGD, `12%` NIM):** Auto-declining the **riskiest 15% of applicants** maximizes portfolio economics — preventing **43.56% of all defaults** while forfeiting **13.03% of loan volume**, slashing the portfolio default rate from **8.07% to 5.36% (-271 bps)** and lifting Net Profit by **+1.66B Monetary Units** (+120M beyond a 10% Tier E cutoff).
* **Severe Pareto Risk Concentration:** **Tier E (High Risk)** accounts for only **10.0% of total loans** yet drives **33.5% of all portfolio defaults** (`26.90%` default rate) and generates negative net profit.
* **Engineered Feature Dominance:** The dbt-engineered composite feature `ext_source_mean` achieved an **Information Value (IV) of `0.6080`**, nearly doubling the predictive power of any raw external bureau score (`ext_source_3` at `0.3293`).
* **Thin-File & Delinquency Risk Gaps:** Thin-file applicants with no credit bureau history default at **10.12%** vs. **7.43%** for clean bureau borrowers (**+269 bps**). Severe historical delinquency (`60+ DPD`) escalates default risk to **10.53%** vs. **6.53%** for clean `0 DPD` borrowers.
* **Sentinel Data Preservation Insight:** Preserving the `days_employed = 365243` anomaly (55,374 rows) as a dedicated `Pensioner / Unemployed` cohort rather than dropping or naively imputing it uncovered one of the safest segments in the book (**5.40% default rate** vs. **11.07%** for `1–3 Years` tenure).

---

## System Architecture

```text
[Raw Home Credit CSVs: 307K Apps + 58M+ Historical Rows]
                         │
                         ▼
      [PostgreSQL Warehouse: home_credit_dw]
                         │
                         ▼
 [dbt Transformation Layer: Staging → Multi-Grain Rollups → Kimball Star Schema]
   • Zero-fanout integrity tests (100% pass across 307,511 borrower grain)
   • Gold Marts: fct_loan_applications, dim_borrowers
                         │
                         ▼
 [Python Risk Modeling: scripts/03_build_credit_risk_scorecard.py]
   • WoE / IV Feature Ranking + 5-Fold Stratified OOF Logistic Regression
   • ROC-AUC: 0.7582 | PR-AUC: 0.2400 (2.97x lift) | KS: 38.5 pts
   • Automated Write-Back → analytics_marts.mart_credit_risk_scores
                         │
                         ▼
   [PostgreSQL BI Semantic Layer: sql/02_create_pbi_semantic_views.sql]
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
[Power BI Executive Dashboard]  [Automated Excel MIS Pack]
• 3-Page Corporate UI/UX        • 4 Formula-Driven Tabs (.xlsx)
• Live DAX Profit Simulator     • Editable LGD & NIM Stress Tests
```

---


## Automated Excel MIS Pack (Live Reconciliation)

Reconciled to exact precision with PostgreSQL and Power BI (`307,511` loans | `8.07%` default rate | `9.70B` Expected Loss at `70%` LGD | `+1.66B` Peak Profit Lift at `15%` Cutoff):

* **Download Offline Workbook:** [`excel/Home_Credit_Risk_MIS_Pack.xlsx`](excel/Home_Credit_Risk_MIS_Pack.xlsx)
* **View Live Interactive MIS Pack (Google Sheets):** [Open in Google Sheets]https://docs.google.com/spreadsheets/d/1-VBQ8wGcoKVbxpL-KODpD5WUwgoWwDGYnMH9xQb01Fs/edit?usp=sharing *(Click **File → Make a copy** to stress-test the blue LGD & NIM cells in Tab 1)*

---

## Scorecard Calibration & Lift Summary (5-Fold Out-of-Sample)

| Risk Tier | Underwriting Policy | Loans | Portfolio Share | Default Share | Predicted PD | Actual Default Rate | Avg Score |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Tier A - Prime (<3%)** | Auto-Approve (Fast Track) | 82,016 | 26.7% | 6.3% | 1.91% | **1.89%** | 606 |
| **Tier B - Low Risk (3-6%)** | Auto-Approve (Standard) | 86,422 | 28.1% | 14.8% | 4.36% | **4.24%** | 554 |
| **Tier C - Standard (6-10%)** | Approve w/ Standard Pricing | 59,458 | 19.3% | 18.6% | 7.76% | **7.76%** | 518 |
| **Tier D - Elevated (10-18%)** | Manual Underwriting / Risk Pricing | 48,726 | 15.8% | 27.0% | 13.28% | **13.73%** | 483 |
| **Tier E - High Risk (18%+)** | Auto-Decline Candidate | 30,889 | 10.0% | 33.5% | 27.26% | **26.90%** | 433 |
| **Total Portfolio** | **Full Book Baseline** | **307,511** | **100.0%** | **100.0%** | **8.07%** | **8.07%** | **537** |

---

## Repository Structure

```text
home-credit-risk-analytics/
├── dbt_project/                         # dbt staging, intermediate rollups, star schema marts & tests
├── sql/
│   └── 02_create_pbi_semantic_views.sql # 4 BI-ready Kimball views joining dbt marts + risk scores
├── scripts/
│   ├── 03_build_credit_risk_scorecard.py # WoE/IV engine, 5-fold OOF scorecard & Postgres write-back
│   └── 04_generate_excel_mis_pack.py     # Automated 4-tab formula-driven Excel MIS generator
├── powerbi/
│   └── home_credit_risk_analytics.pbix   # 3-page Executive Dashboard & DAX Profit Simulator
├── excel/
│   └── Home_Credit_Risk_MIS_Pack.xlsx    # Auditable MIS workbook with live LGD/NIM stress formulas
└── docs/
    ├── feature_iv_ranking.csv            # Full Information Value (IV) feature table
    ├── scorecard_validation_report.txt   # Out-of-sample AUC, PR-AUC, KS & lift report
    └── pbi_page*.png                     # Dashboard screenshots
```

---

## Tech Stack

* **Database & Data Engineering:** PostgreSQL, SQL, dbt Core (Kimball Star Schema, Zero-Fanout Testing)
* **Predictive Modeling & Automation:** Python (`pandas`, `scikit-learn`, `psycopg2`, `openpyxl`)
* **Business Intelligence & Reporting:** Power BI Desktop (DAX What-If Parameters, Semantic Layer), Microsoft Excel / Google Sheets MIS
---

## Author

**Shashank Sinha** — Data Analyst (SQL • Python • Power BI • Excel MIS)  
[![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white)](https://www.linkedin.com/in/shashank-sinha-428535198)
[![Email](https://img.shields.io/badge/Email-shashank2227%40gmail.com-EA4335?style=for-the-badge&logo=gmail&logoColor=white)](mailto:shashank2227@gmail.com)
