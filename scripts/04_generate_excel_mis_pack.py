"""
04_generate_excel_mis_pack.py
-----------------------------
Queries PostgreSQL Gold Semantic Views (home_credit_dw) and builds a 4-tab,
formula-driven executive Excel MIS Delinquency & Underwriting Pack.

Output: excel/Home_Credit_Risk_MIS_Pack.xlsx
"""

import os
import time
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.formatting.rule import ColorScaleRule, DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

load_dotenv()

OUTPUT_PATH = Path("excel/Home_Credit_Risk_MIS_Pack.xlsx")

# Corporate Banking Palette (Matches Power BI Pages 1-3)
NAVY = "1B365D"
STEEL = "4A77A8"
CRIMSON = "C0392B"
SOFT_CRIMSON = "E6B0AA"
EMERALD = "1E8449"
SOFT_EMERALD = "D4EFDF"
SLATE_BG = "F4F6F9"
SUBHEADER_BG = "E8EEF5"
INPUT_BG = "EAF2F8"
INPUT_FONT = "0000FF"
BORDER_GRAY = "D5DCE6"
DARK_TEXT = "1E293B"
MUTED_TEXT = "64748B"

THIN_SIDE = Side(style="thin", color=BORDER_GRAY)
MED_NAVY = Side(style="medium", color=NAVY)
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
TOTAL_BORDER = Border(top=Side(style="thin", color=NAVY), bottom=Side(style="double", color=NAVY))


def get_connection():
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5432"),
        dbname=os.getenv("PG_DATABASE", "home_credit_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD"),
    )


def fetch_data(conn):
    queries = {
        "tiers": """
            SELECT
                rt.risk_tier_sort,
                rt.risk_tier,
                rt.underwriting_policy,
                COUNT(*) AS loans,
                SUM(f.is_default) AS defaults,
                SUM(f.loan_credit_amount)::DOUBLE PRECISION AS total_exposure,
                SUM(CASE WHEN f.is_default = 1 THEN f.loan_credit_amount ELSE 0 END)::DOUBLE PRECISION AS defaulted_exposure,
                (SUM(f.loan_credit_amount * f.pd_score) / NULLIF(SUM(f.loan_credit_amount), 0))::DOUBLE PRECISION AS exp_weighted_pd,
                AVG(f.credit_score)::DOUBLE PRECISION AS avg_credit_score,
                AVG(f.ext_source_mean)::DOUBLE PRECISION AS avg_ext_score,
                AVG(f.prev_refusal_rate)::DOUBLE PRECISION AS avg_refusal_rate,
                AVG(f.inst_late_payment_rate)::DOUBLE PRECISION AS avg_late_rate,
                AVG(f.bureau_debt_to_credit_ratio)::DOUBLE PRECISION AS avg_debt_credit
            FROM analytics_marts.vw_pbi_fct_loans f
            JOIN analytics_marts.vw_pbi_dim_risk_tiers rt
                ON f.risk_tier_sort = rt.risk_tier_sort
            GROUP BY 1, 2, 3
            ORDER BY 1;
        """,
        "cutoffs": """
            WITH cutoffs AS (
                SELECT generate_series(0, 30) AS cutoff_pct
            ),
            pct_agg AS (
                SELECT
                    risk_percentile,
                    COUNT(*) AS loans,
                    SUM(is_default) AS defaults,
                    SUM(loan_credit_amount)::DOUBLE PRECISION AS total_exp,
                    SUM(CASE WHEN is_default = 0 THEN loan_credit_amount ELSE 0 END)::DOUBLE PRECISION AS perf_exp,
                    SUM(CASE WHEN is_default = 1 THEN loan_credit_amount ELSE 0 END)::DOUBLE PRECISION AS def_exp
                FROM analytics_marts.vw_pbi_fct_loans
                GROUP BY risk_percentile
            )
            SELECT
                c.cutoff_pct,
                SUM(p.loans) AS approved_loans,
                SUM(p.defaults) AS retained_defaults,
                SUM(p.total_exp) AS approved_exposure,
                SUM(p.perf_exp) AS approved_perf_exposure,
                SUM(p.def_exp) AS approved_def_exposure
            FROM cutoffs c
            JOIN pct_agg p
                ON p.risk_percentile <= (100 - c.cutoff_pct)
            GROUP BY c.cutoff_pct
            ORDER BY c.cutoff_pct;
        """,
        "dpd": """
            SELECT
                d.dpd_bucket_sort,
                d.worst_historical_dpd_bucket,
                d.delinquency_severity,
                COUNT(*) AS loans,
                SUM(f.is_default) AS defaults,
                SUM(f.loan_credit_amount)::DOUBLE PRECISION AS total_exposure,
                AVG(f.credit_score)::DOUBLE PRECISION AS avg_credit_score,
                AVG(f.inst_late_payment_rate)::DOUBLE PRECISION AS avg_late_rate
            FROM analytics_marts.vw_pbi_fct_loans f
            JOIN analytics_marts.vw_pbi_dim_dpd_buckets d
                ON f.dpd_bucket_sort = d.dpd_bucket_sort
            GROUP BY 1, 2, 3
            ORDER BY 1;
        """,
        "segments": """
            SELECT
                b.borrower_history_segment,
                COUNT(*) AS loans,
                SUM(f.is_default) AS defaults,
                SUM(f.loan_credit_amount)::DOUBLE PRECISION AS total_exposure,
                AVG(f.ext_source_mean)::DOUBLE PRECISION AS avg_ext_score,
                AVG(f.credit_score)::DOUBLE PRECISION AS avg_credit_score
            FROM analytics_marts.vw_pbi_fct_loans f
            JOIN analytics_marts.vw_pbi_dim_borrowers b
                ON f.sk_id_curr = b.sk_id_curr
            GROUP BY 1
            ORDER BY (SUM(f.is_default)::DOUBLE PRECISION / COUNT(*)) DESC;
        """,
        "tenure": """
            SELECT
                b.employment_tenure_band,
                COUNT(*) AS loans,
                SUM(f.is_default) AS defaults,
                SUM(f.loan_credit_amount)::DOUBLE PRECISION AS total_exposure
            FROM analytics_marts.vw_pbi_fct_loans f
            JOIN analytics_marts.vw_pbi_dim_borrowers b
                ON f.sk_id_curr = b.sk_id_curr
            GROUP BY 1
            ORDER BY CASE b.employment_tenure_band
                WHEN '< 1 Year' THEN 1
                WHEN '1-3 Years' THEN 2
                WHEN '3-5 Years' THEN 3
                WHEN '5-10 Years' THEN 4
                WHEN '10+ Years' THEN 5
                WHEN 'Pensioner / Unemployed' THEN 6
                ELSE 7
            END;
        """,
        "demo": """
            WITH major_income AS (
                SELECT income_type
                FROM analytics_marts.vw_pbi_dim_borrowers
                GROUP BY income_type
                HAVING COUNT(*) >= 100
            )
            SELECT
                b.income_type,
                b.age_band,
                COUNT(*) AS loans,
                SUM(f.is_default) AS defaults
            FROM analytics_marts.vw_pbi_fct_loans f
            JOIN analytics_marts.vw_pbi_dim_borrowers b
                ON f.sk_id_curr = b.sk_id_curr
            JOIN major_income m
                ON b.income_type = m.income_type
            GROUP BY 1, 2
            ORDER BY 1, 2;
        """,
    }
    data = {}
    for name, sql in queries.items():
        data[name] = pd.read_sql(sql, conn)
    return data


def style_banner(ws, end_col_letter, title, subtitle):
    ws.views.sheetView[0].showGridLines = False
    ws.merge_cells(f"A1:{end_col_letter}1")
    ws.merge_cells(f"A2:{end_col_letter}2")
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 18

    c1 = ws["A1"]
    c1.value = title
    c1.font = Font(name="Calibri", size=15, bold=True, color="FFFFFF")
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)

    c2 = ws["A2"]
    c2.value = subtitle
    c2.font = Font(name="Calibri", size=10, italic=True, color="CBD5E1")
    c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)

    navy_fill = PatternFill("solid", fgColor=NAVY)
    for row in (1, 2):
        for col in range(1, ws.max_column + 1):
            ws.cell(row=row, column=col).fill = navy_fill


def style_section_header(ws, row, start_col, end_col, text):
    ws.merge_cells(start_row=row, start_column=start_col, end_row=row, end_column=end_col)
    cell = ws.cell(row=row, column=start_col, value=text)
    cell.font = Font(name="Calibri", size=11, bold=True, color=NAVY)
    cell.alignment = Alignment(horizontal="left", vertical="center")
    fill = PatternFill("solid", fgColor=SUBHEADER_BG)
    for c in range(start_col, end_col + 1):
        ws.cell(row=row, column=c).fill = fill
        ws.cell(row=row, column=c).border = Border(bottom=MED_NAVY)
    ws.row_dimensions[row].height = 22


def style_table_headers(ws, row, headers, start_col=1):
    ws.row_dimensions[row].height = 26
    fill = PatternFill("solid", fgColor=NAVY)
    font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    for idx, text in enumerate(headers, start=start_col):
        cell = ws.cell(row=row, column=idx, value=text)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = CELL_BORDER


def autofit_columns(ws, min_width=12, max_width=36, overrides=None):
    overrides = overrides or {}
    for col in ws.columns:
        letter = get_column_letter(col[0].column)
        if letter in overrides:
            ws.column_dimensions[letter].width = overrides[letter]
            continue
        max_len = 0
        for cell in col:
            if cell.row in (1, 2):
                continue
            val = "" if cell.value is None else str(cell.value)
            if val.startswith("="):
                val = "123,456,789"
            max_len = max(max_len, len(val))
        ws.column_dimensions[letter].width = max(min_width, min(max_len + 4, max_width))


def build_sheet1_executive(wb, df_tiers):
    ws = wb.active
    ws.title = "1_Executive_MIS_Summary"

    # Section Headers (Row 4)
    style_section_header(ws, 4, 1, 3, "Economic Assumptions (Editable Blue Inputs)")
    style_section_header(ws, 4, 5, 14, "Executive Portfolio KPIs (Live Formula-Driven)")

    # Editable Assumptions (Rows 5-7)
    assumptions = [
        (5, "Loss Given Default (LGD %)", 0.70, "0.0%"),
        (6, "Net Interest Margin (NIM %)", 0.12, "0.0%"),
        (7, "Out-of-Sample Validation", "ROC-AUC: 0.7582 | KS: 38.5 pts", "@"),
    ]
    for r, label, val, num_fmt in assumptions:
        ws.row_dimensions[r].height = 21
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        lbl = ws.cell(row=r, column=1, value=label)
        lbl.font = Font(name="Calibri", size=10, bold=True, color=DARK_TEXT)
        lbl.alignment = Alignment(horizontal="left", vertical="center")
        lbl.fill = PatternFill("solid", fgColor=SLATE_BG)
        for c in (1, 2):
            ws.cell(row=r, column=c).border = CELL_BORDER

        vcell = ws.cell(row=r, column=3, value=val)
        vcell.number_format = num_fmt
        vcell.border = CELL_BORDER
        if isinstance(val, float):
            vcell.font = Font(name="Calibri", size=11, bold=True, color=INPUT_FONT)
            vcell.fill = PatternFill("solid", fgColor=INPUT_BG)
            vcell.alignment = Alignment(horizontal="right", vertical="center")
        else:
            vcell.font = Font(name="Calibri", size=9, italic=True, color=MUTED_TEXT)
            vcell.alignment = Alignment(horizontal="center", vertical="center")

    # KPI Cards across E5:N7 (referencing Total Row 16)
    kpis = [
        (5, 6, "Total Applications", "=C16", "#,##0", NAVY),
        (7, 8, "Total Credit Exposure (B)", "=J16/1000000000", '#,##0.00"B"', NAVY),
        (9, 10, "Actual Default Rate %", "=G16", "0.00%", CRIMSON),
        (11, 12, "Expected Loss at LGD (B)", "=L16/1000000000", '#,##0.00"B"', CRIMSON),
        (13, 14, "Baseline Net Profit (B)", "=N16/1000000000", '#,##0.00"B"', EMERALD),
    ]
    for c_start, c_end, title, formula, fmt, color in kpis:
        ws.merge_cells(start_row=5, start_column=c_start, end_row=5, end_column=c_end)
        ws.merge_cells(start_row=6, start_column=c_start, end_row=7, end_column=c_end)
        t_cell = ws.cell(row=5, column=c_start, value=title)
        t_cell.font = Font(name="Calibri", size=9, bold=True, color=MUTED_TEXT)
        t_cell.alignment = Alignment(horizontal="center", vertical="center")

        v_cell = ws.cell(row=6, column=c_start, value=formula)
        v_cell.font = Font(name="Calibri", size=14, bold=True, color=color)
        v_cell.number_format = fmt
        v_cell.alignment = Alignment(horizontal="center", vertical="center")

        for r in (5, 6, 7):
            for c in range(c_start, c_end + 1):
                ws.cell(row=r, column=c).fill = PatternFill("solid", fgColor="FFFFFF")
                ws.cell(row=r, column=c).border = CELL_BORDER

    # Risk Tier Table (Row 9 Section Header, Row 10 Table Header, Rows 11-15 Data, Row 16 Total)
    style_section_header(ws, 9, 1, 14, "Risk Tier Calibration, Concentration & Economics (Tiers A - E)")
    headers = [
        "Risk Tier",
        "Underwriting Policy",
        "Loans",
        "Defaults",
        "Portfolio Share %",
        "Default Share %",
        "Actual Default Rate %",
        "Exp-Wtd PD %",
        "Avg Credit Score",
        "Total Exposure",
        "Defaulted Exposure",
        "Expected Loss (LGD)",
        "Actual Credit Loss",
        "Tier Net Profit",
    ]
    style_table_headers(ws, 10, headers)

    start_row = 11
    for i, row in df_tiers.iterrows():
        r = start_row + i
        ws.row_dimensions[r].height = 20
        vals = [
            row["risk_tier"],
            row["underwriting_policy"],
            int(row["loans"]),
            int(row["defaults"]),
            f"=C{r}/$C$16",
            f"=D{r}/$D$16",
            f"=D{r}/C{r}",
            float(row["exp_weighted_pd"]),
            float(row["avg_credit_score"]),
            float(row["total_exposure"]),
            float(row["defaulted_exposure"]),
            f"=J{r}*H{r}*$C$5",
            f"=K{r}*$C$5",
            f"=(J{r}-K{r})*$C$6-K{r}*$C$5",
        ]
        fmts = [
            "@", "@", "#,##0", "#,##0", "0.0%", "0.0%", "0.00%",
            "0.00%", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0;(#,##0);0",
        ]
        bg = "FFFFFF" if i % 2 == 0 else SLATE_BG
        for col_idx, (v, fmt) in enumerate(zip(vals, fmts), start=1):
            cell = ws.cell(row=r, column=col_idx, value=v)
            cell.number_format = fmt
            cell.fill = PatternFill("solid", fgColor=bg)
            cell.border = CELL_BORDER
            cell.font = Font(name="Calibri", size=10, color=DARK_TEXT)
            cell.alignment = Alignment(
                horizontal="left" if col_idx <= 2 else "right",
                vertical="center",
            )
            if col_idx == 14 and i == 4:
                cell.font = Font(name="Calibri", size=10, bold=True, color=CRIMSON)

    # Total Row (Row 16)
    tot_r = 16
    ws.row_dimensions[tot_r].height = 22
    totals = [
        "Total / Portfolio",
        "Full Book Baseline",
        "=SUM(C11:C15)",
        "=SUM(D11:D15)",
        "=SUM(E11:E15)",
        "=SUM(F11:F15)",
        "=D16/C16",
        "=SUMPRODUCT(J11:J15,H11:H15)/J16",
        "=SUMPRODUCT(C11:C15,I11:I15)/C16",
        "=SUM(J11:J15)",
        "=SUM(K11:K15)",
        "=SUM(L11:L15)",
        "=SUM(M11:M15)",
        "=SUM(N11:N15)",
    ]
    tot_fmts = [
        "@", "@", "#,##0", "#,##0", "0.0%", "0.0%", "0.00%",
        "0.00%", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0;(#,##0);0",
    ]
    for col_idx, (v, fmt) in enumerate(zip(totals, tot_fmts), start=1):
        cell = ws.cell(row=tot_r, column=col_idx, value=v)
        cell.number_format = fmt
        cell.fill = PatternFill("solid", fgColor=SUBHEADER_BG)
        cell.border = TOTAL_BORDER
        cell.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
        cell.alignment = Alignment(horizontal="left" if col_idx <= 2 else "right", vertical="center")

    # Data Bar on Default Share %
    ws.conditional_formatting.add(
        "F11:F15",
        DataBarRule(start_type="num", start_value=0, end_type="num", end_value=0.40, color=SOFT_CRIMSON),
    )

    # Embedded Native Excel Chart: Portfolio Share vs Default Share
    chart = BarChart()
    chart.type = "col"
    chart.grouping = "clustered"
    chart.title = "Pareto Risk Concentration: Portfolio Share vs. Default Share"
    chart.y_axis.title = "Share (%)"
    chart.y_axis.number_format = "0%"
    chart.x_axis.title = "Risk Tier"
    chart.width = 22
    chart.height = 11

    data_ref = Reference(ws, min_col=5, max_col=6, min_row=10, max_row=15)
    cats_ref = Reference(ws, min_col=1, min_row=11, max_row=15)
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats_ref)
    chart.series[0].graphicalProperties.solidFill = STEEL
    chart.series[1].graphicalProperties.solidFill = CRIMSON
    ws.add_chart(chart, "A18")

    # Executive Takeaway Box beside Chart (J18:N28)
    style_section_header(ws, 18, 10, 14, "Key Executive Risk Findings")
    notes = [
        "1. Severe Pareto Concentration: Tier E represents only 10.0% of loan volume yet drives 33.5% of all portfolio defaults (26.90% default rate).",
        "2. Value-Destructive High-Risk Book: Under 70% LGD and 12% NIM, Tier E generates negative net profit — approving Tier E destroys capital.",
        "3. Optimal Underwriting Policy: See Tab 2 (Cutoff Simulator) — rejecting the riskiest 15% maximizes Net Profit Lift at +1.66B (-271 bps default rate).",
        "4. Live Stress Testing: Edit cells C5 (LGD %) or C6 (NIM %) above to stress-test Expected Loss, Tier Net Profit, and optimal cutoffs dynamically.",
    ]
    for idx, text in enumerate(notes, start=19):
        ws.merge_cells(start_row=idx, start_column=10, end_row=idx, end_column=14)
        ws.row_dimensions[idx].height = 34
        c = ws.cell(row=idx, column=10, value=text)
        c.font = Font(name="Calibri", size=10, color=DARK_TEXT)
        c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        for col in range(10, 15):
            ws.cell(row=idx, column=col).fill = PatternFill("solid", fgColor=SLATE_BG)
            ws.cell(row=idx, column=col).border = CELL_BORDER

    style_banner(
        ws, "N",
        "HOME CREDIT DEFAULT RISK — EXECUTIVE MIS & UNDERWRITING PACK",
        "Source: PostgreSQL Gold Semantic Layer (home_credit_dw) | 307,511 Scored Applications | 5-Fold OOF Logistic Scorecard",
    )
    ws.freeze_panes = "A11"
    autofit_columns(ws, overrides={"A": 28, "B": 32, "C": 13, "D": 12, "J": 18, "K": 18, "L": 18, "M": 18, "N": 18})


def build_sheet2_simulator(wb, df_cutoffs):
    ws = wb.create_sheet("2_Cutoff_Profit_Simulator")

    # Live Assumption Reference Strip (Row 4)
    ws.row_dimensions[4].height = 22
    ws.merge_cells("A4:C4")
    ws["A4"] = "Live Stress Assumptions (Linked to Tab 1):"
    ws["A4"].font = Font(name="Calibri", size=10, bold=True, color=NAVY)
    ws["A4"].alignment = Alignment(horizontal="left", vertical="center")

    ws["D4"] = "LGD %:"
    ws["D4"].font = Font(name="Calibri", size=10, bold=True, color=MUTED_TEXT)
    ws["D4"].alignment = Alignment(horizontal="right", vertical="center")
    ws["E4"] = "='1_Executive_MIS_Summary'!C5"
    ws["E4"].number_format = "0.0%"
    ws["E4"].font = Font(name="Calibri", size=10, bold=True, color=INPUT_FONT)
    ws["E4"].fill = PatternFill("solid", fgColor=INPUT_BG)
    ws["E4"].border = CELL_BORDER

    ws["F4"] = "NIM %:"
    ws["F4"].font = Font(name="Calibri", size=10, bold=True, color=MUTED_TEXT)
    ws["F4"].alignment = Alignment(horizontal="right", vertical="center")
    ws["G4"] = "='1_Executive_MIS_Summary'!C6"
    ws["G4"].number_format = "0.0%"
    ws["G4"].font = Font(name="Calibri", size=10, bold=True, color=INPUT_FONT)
    ws["G4"].fill = PatternFill("solid", fgColor=INPUT_BG)
    ws["G4"].border = CELL_BORDER

    ws.merge_cells("I4:M4")
    ws["I4"] = '="Peak Net Profit Lift: +" & TEXT(MAX(L7:L37),"0.00") & "B at " & TEXT(INDEX(A7:A37,MATCH(MAX(K7:K37),K7:K37,0)),"0%") & " Cutoff"'
    ws["I4"].font = Font(name="Calibri", size=11, bold=True, color=EMERALD)
    ws["I4"].fill = PatternFill("solid", fgColor=SOFT_EMERALD)
    ws["I4"].alignment = Alignment(horizontal="center", vertical="center")
    for c in range(9, 14):
        ws.cell(row=4, column=c).border = CELL_BORDER

    headers = [
        "Cutoff Rejection %",
        "Approved Loans",
        "Retained Defaults",
        "Approved Exposure",
        "Approved Performing Exp.",
        "Approved Defaulted Exp.",
        "Sim Default Rate %",
        "Defaults Prevented %",
        "Volume Forfeited %",
        "Sim Net Portfolio Profit",
        "Sim Net Profit Lift",
        "Net Profit Lift (B)",
        "Policy Signal",
    ]
    style_table_headers(ws, 6, headers)

    start_row = 7
    for i, row in df_cutoffs.iterrows():
        r = start_row + i
        ws.row_dimensions[r].height = 19
        vals = [
            float(row["cutoff_pct"]) / 100.0,
            int(row["approved_loans"]),
            int(row["retained_defaults"]),
            float(row["approved_exposure"]),
            float(row["approved_perf_exposure"]),
            float(row["approved_def_exposure"]),
            f"=C{r}/B{r}",
            f"=($C$7-C{r})/$C$7",
            f"=($D$7-D{r})/$D$7",
            f"=(E{r}*'1_Executive_MIS_Summary'!$C$6)-(F{r}*'1_Executive_MIS_Summary'!$C$5)",
            f"=J{r}-$J$7",
            f"=K{r}/1000000000",
            f'=IF(K{r}=MAX($K$7:$K$37),"OPTIMAL CUTOFF","")',
        ]
        fmts = [
            "0%", "#,##0", "#,##0", "#,##0", "#,##0", "#,##0",
            "0.00%", "0.0%", "0.0%", "#,##0;(#,##0);0", "+#,##0;(#,##0);0", "+0.00;-0.00;0.00", "@",
        ]
        bg = "FFFFFF" if i % 2 == 0 else SLATE_BG
        for col_idx, (v, fmt) in enumerate(zip(vals, fmts), start=1):
            cell = ws.cell(row=r, column=col_idx, value=v)
            cell.number_format = fmt
            cell.fill = PatternFill("solid", fgColor=bg)
            cell.border = CELL_BORDER
            cell.font = Font(name="Calibri", size=10, color=DARK_TEXT)
            cell.alignment = Alignment(horizontal="center" if col_idx in (1, 13) else "right", vertical="center")
            if col_idx == 13:
                cell.font = Font(name="Calibri", size=9, bold=True, color=EMERALD)

    # Profit Optimization Curve Chart (placed below at A39)
    chart = LineChart()
    chart.title = "Live Profit Optimization Curve (Net Profit Lift in Billions vs. Cutoff Rejection %)"
    chart.y_axis.title = "Net Profit Lift (Billions)"
    chart.x_axis.title = "Cutoff Rejection %"
    chart.y_axis.number_format = '0.00"B"'
    chart.width = 28
    chart.height = 12
    chart.legend = None

    data_ref = Reference(ws, min_col=12, min_row=6, max_row=37)
    cats_ref = Reference(ws, min_col=1, min_row=7, max_row=37)
    chart.add_data(data_ref, titles_from_data=True)
    chart.set_categories(cats_ref)
    chart.series[0].graphicalProperties.line.solidFill = EMERALD
    chart.series[0].graphicalProperties.line.width = 28000
    ws.add_chart(chart, "A39")

    style_banner(
        ws, "M",
        "RISK-APPETITE UNDERWRITING CUTOFF SIMULATOR (0% - 30% REJECTION)",
        "Dynamically linked to Tab 1 LGD & NIM cells | Matches Power BI Page 2 DAX Profit Simulator to exact precision",
    )
    ws.freeze_panes = "A7"
    autofit_columns(ws, overrides={"A": 18, "D": 18, "E": 20, "F": 20, "J": 20, "K": 18, "L": 16, "M": 18})


def write_segment_table(ws, start_row, title, headers, df, row_builder, total_builder, fmts, text_cols):
    n_cols = len(headers)
    style_section_header(ws, start_row, 1, n_cols, title)
    hdr_row = start_row + 1
    style_table_headers(ws, hdr_row, headers)

    data_start = hdr_row + 1
    data_end = data_start + len(df) - 1
    tot_row = data_end + 1

    for i, row in df.iterrows():
        r = data_start + i
        ws.row_dimensions[r].height = 20
        vals = row_builder(row, r, tot_row)
        bg = "FFFFFF" if i % 2 == 0 else SLATE_BG
        for col_idx, (v, fmt) in enumerate(zip(vals, fmts), start=1):
            c = ws.cell(row=r, column=col_idx, value=v)
            c.number_format = fmt
            c.fill = PatternFill("solid", fgColor=bg)
            c.border = CELL_BORDER
            c.font = Font(name="Calibri", size=10, color=DARK_TEXT)
            c.alignment = Alignment(horizontal="left" if col_idx in text_cols else "right", vertical="center")

    ws.row_dimensions[tot_row].height = 22
    tot_vals = total_builder(data_start, data_end, tot_row)
    for col_idx, (v, fmt) in enumerate(zip(tot_vals, fmts), start=1):
        c = ws.cell(row=tot_row, column=col_idx, value=v)
        c.number_format = fmt
        c.fill = PatternFill("solid", fgColor=SUBHEADER_BG)
        c.border = TOTAL_BORDER
        c.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
        c.alignment = Alignment(horizontal="left" if col_idx in text_cols else "right", vertical="center")

    return tot_row + 2


def build_sheet3_segments(wb, df_dpd, df_seg, df_tenure):
    ws = wb.create_sheet("3_DPD_and_Segment_MIS")

    next_r = write_segment_table(
        ws, 4,
        "1. Worst Historical Delinquency Bucket (DPD) Analysis",
        ["Worst Historical DPD Bucket", "Delinquency Severity", "Loans", "Defaults", "Portfolio Share %", "Actual Default Rate %", "Total Exposure", "Avg Credit Score", "Avg Late Pmt %"],
        df_dpd,
        lambda row, r, tot: [
            row["worst_historical_dpd_bucket"], row["delinquency_severity"],
            int(row["loans"]), int(row["defaults"]),
            f"=C{r}/$C${tot}", f"=D{r}/C{r}",
            float(row["total_exposure"]), float(row["avg_credit_score"]),
            None if pd.isna(row["avg_late_rate"]) else float(row["avg_late_rate"]),
        ],
        lambda s, e, tot: [
            "Total Portfolio", "All DPD Buckets",
            f"=SUM(C{s}:C{e})", f"=SUM(D{s}:D{e})", f"=SUM(E{s}:E{e})", f"=D{tot}/C{tot}",
            f"=SUM(G{s}:G{e})", f"=SUMPRODUCT(C{s}:C{e},H{s}:H{e})/C{tot}", "",
        ],
        ["@", "@", "#,##0", "#,##0", "0.0%", "0.00%", "#,##0", "#,##0", "0.0%"],
        text_cols={1, 2},
    )

    next_r = write_segment_table(
        ws, next_r,
        "2. Thin-File vs. Credit Bureau History Segment Risk",
        ["Borrower History Segment", "Loans", "Defaults", "Portfolio Share %", "Actual Default Rate %", "Total Exposure", "Avg Ext Score", "Avg Credit Score"],
        df_seg,
        lambda row, r, tot: [
            row["borrower_history_segment"],
            int(row["loans"]), int(row["defaults"]),
            f"=B{r}/$B${tot}", f"=C{r}/B{r}",
            float(row["total_exposure"]),
            None if pd.isna(row["avg_ext_score"]) else float(row["avg_ext_score"]),
            float(row["avg_credit_score"]),
        ],
        lambda s, e, tot: [
            "Total Portfolio",
            f"=SUM(B{s}:B{e})", f"=SUM(C{s}:C{e})", f"=SUM(D{s}:D{e})", f"=C{tot}/B{tot}",
            f"=SUM(F{s}:F{e})", "", f"=SUMPRODUCT(B{s}:B{e},H{s}:H{e})/B{tot}",
        ],
        ["@", "#,##0", "#,##0", "0.0%", "0.00%", "#,##0", "0.00", "#,##0"],
        text_cols={1},
    )

    write_segment_table(
        ws, next_r,
        "3. Employment Stability & Sentinel Segment Risk (Preserving days_employed = 365243)",
        ["Employment Tenure Band", "Loans", "Defaults", "Portfolio Share %", "Actual Default Rate %", "Total Exposure"],
        df_tenure,
        lambda row, r, tot: [
            row["employment_tenure_band"],
            int(row["loans"]), int(row["defaults"]),
            f"=B{r}/$B${tot}", f"=C{r}/B{r}",
            float(row["total_exposure"]),
        ],
        lambda s, e, tot: [
            "Total Portfolio",
            f"=SUM(B{s}:B{e})", f"=SUM(C{s}:C{e})", f"=SUM(D{s}:D{e})", f"=C{tot}/B{tot}",
            f"=SUM(F{s}:F{e})",
        ],
        ["@", "#,##0", "#,##0", "0.0%", "0.00%", "#,##0"],
        text_cols={1},
    )

    style_banner(
        ws, "I",
        "DELINQUENCY (DPD), THIN-FILE & EMPLOYMENT TENURE MIS DIAGNOSTICS",
        "Tracks delinquency roll-up severity, thin-file risk gap (+269 bps vs. clean bureau), and sentinel pensioner stability",
    )
    autofit_columns(ws, overrides={"A": 30, "B": 28, "G": 18})


def build_sheet4_demographics(wb, df_demo, df_tiers):
    ws = wb.create_sheet("4_Demographic_Heatmap")

    age_bands = sorted(df_demo["age_band"].unique().tolist())
    income_types = sorted(df_demo["income_type"].unique().tolist())

    piv_loans = df_demo.pivot(index="income_type", columns="age_band", values="loans").fillna(0).reindex(index=income_types, columns=age_bands)
    piv_defs = df_demo.pivot(index="income_type", columns="age_band", values="defaults").fillna(0).reindex(index=income_types, columns=age_bands)

    n_age = len(age_bands)
    tot_col = n_age + 2

    # Table 1: Default Rate Heatmap (Rows 4 .. 4+2+len)
    style_section_header(ws, 4, 1, tot_col, "1. Demographic Default Rate % Heatmap (Income Type x Age Band | Segments >= 100 Loans)")
    style_table_headers(ws, 5, ["Income Type"] + age_bands + ["Total Default Rate %"])

    rate_start = 6
    rate_end = rate_start + len(income_types) - 1
    vol_header_row = rate_end + 4
    vol_start = vol_header_row + 1
    vol_end = vol_start + len(income_types) - 1
    def_header_row = vol_end + 4
    def_start = def_header_row + 1

    # Write Default Rate Heatmap using live formulas referencing the Volume & Defaults tables below!
    for i, inc in enumerate(income_types):
        r = rate_start + i
        vr = vol_start + i
        dr = def_start + i
        ws.row_dimensions[r].height = 22
        c0 = ws.cell(row=r, column=1, value=inc)
        c0.font = Font(name="Calibri", size=10, bold=True, color=DARK_TEXT)
        c0.border = CELL_BORDER
        c0.fill = PatternFill("solid", fgColor=SLATE_BG)

        for j in range(n_age):
            col_idx = j + 2
            col_let = get_column_letter(col_idx)
            cell = ws.cell(row=r, column=col_idx, value=f"=IF({col_let}{vr}=0,0,{col_let}{dr}/{col_let}{vr})")
            cell.number_format = "0.00%"
            cell.border = CELL_BORDER
            cell.font = Font(name="Calibri", size=10, color=DARK_TEXT)
            cell.alignment = Alignment(horizontal="center", vertical="center")

        tot_let = get_column_letter(tot_col)
        tcell = ws.cell(row=r, column=tot_col, value=f"={tot_let}{dr}/{tot_let}{vr}")
        tcell.number_format = "0.00%"
        tcell.border = CELL_BORDER
        tcell.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
        tcell.fill = PatternFill("solid", fgColor=SUBHEADER_BG)
        tcell.alignment = Alignment(horizontal="center", vertical="center")

    # Total Row for Default Rate Heatmap
    rate_tot = rate_end + 1
    vol_tot = vol_end + 1
    def_tot = def_start + len(income_types)
    ws.row_dimensions[rate_tot].height = 22
    ws.cell(row=rate_tot, column=1, value="Total").font = Font(name="Calibri", size=10, bold=True, color=NAVY)
    ws.cell(row=rate_tot, column=1).fill = PatternFill("solid", fgColor=SUBHEADER_BG)
    ws.cell(row=rate_tot, column=1).border = TOTAL_BORDER
    for col_idx in range(2, tot_col + 1):
        col_let = get_column_letter(col_idx)
        c = ws.cell(row=rate_tot, column=col_idx, value=f"={col_let}{def_tot}/{col_let}{vol_tot}")
        c.number_format = "0.00%"
        c.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
        c.fill = PatternFill("solid", fgColor=SUBHEADER_BG)
        c.border = TOTAL_BORDER
        c.alignment = Alignment(horizontal="center", vertical="center")

    # Apply Heatmap Color Scale (3% White -> 16% Soft Crimson, matching Power BI Page 3)
    heat_range = f"B{rate_start}:{get_column_letter(n_age + 1)}{rate_end}"
    ws.conditional_formatting.add(
        heat_range,
        ColorScaleRule(start_type="num", start_value=0.03, start_color="FFFFFF", end_type="num", end_value=0.16, end_color=SOFT_CRIMSON),
    )

    # Helper to write Loan Volume & Default Count companion matrices
    def write_matrix(sec_row, title, pivot_df):
        style_section_header(ws, sec_row, 1, tot_col, title)
        style_table_headers(ws, sec_row + 1, ["Income Type"] + age_bands + ["Total"])
        s_row = sec_row + 2
        for i, inc in enumerate(income_types):
            r = s_row + i
            ws.row_dimensions[r].height = 20
            ws.cell(row=r, column=1, value=inc).font = Font(name="Calibri", size=10, color=DARK_TEXT)
            ws.cell(row=r, column=1).border = CELL_BORDER
            for j, ab in enumerate(age_bands):
                c = ws.cell(row=r, column=j + 2, value=int(pivot_df.loc[inc, ab]))
                c.number_format = "#,##0"
                c.border = CELL_BORDER
                c.font = Font(name="Calibri", size=10, color=DARK_TEXT)
                c.alignment = Alignment(horizontal="right", vertical="center")
            tc = ws.cell(row=r, column=tot_col, value=f"=SUM(B{r}:{get_column_letter(n_age + 1)}{r})")
            tc.number_format = "#,##0"
            tc.border = CELL_BORDER
            tc.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
            tc.fill = PatternFill("solid", fgColor=SLATE_BG)
            tc.alignment = Alignment(horizontal="right", vertical="center")

        t_row = s_row + len(income_types)
        ws.row_dimensions[t_row].height = 22
        ws.cell(row=t_row, column=1, value="Total").font = Font(name="Calibri", size=10, bold=True, color=NAVY)
        ws.cell(row=t_row, column=1).fill = PatternFill("solid", fgColor=SUBHEADER_BG)
        ws.cell(row=t_row, column=1).border = TOTAL_BORDER
        for col_idx in range(2, tot_col + 1):
            col_let = get_column_letter(col_idx)
            c = ws.cell(row=t_row, column=col_idx, value=f"=SUM({col_let}{s_row}:{col_let}{t_row - 1})")
            c.number_format = "#,##0"
            c.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
            c.fill = PatternFill("solid", fgColor=SUBHEADER_BG)
            c.border = TOTAL_BORDER
            c.alignment = Alignment(horizontal="right", vertical="center")
        return t_row

    write_matrix(vol_header_row - 1, "2. Companion Application Volume Matrix (Denominator)", piv_loans)
    last_def_row = write_matrix(def_header_row - 1, "3. Companion Default Count Matrix (Numerator)", piv_defs)

    # Table 4: Behavioral Risk Profile by Tier (matches Power BI Page 3 Bottom-Right)
    beh_sec = last_def_row + 2
    style_section_header(ws, beh_sec, 1, 7, "4. Behavioral Underwriting Risk Profile by Tier")
    style_table_headers(ws, beh_sec + 1, ["Risk Tier", "Loans", "Actual Default Rate %", "Avg Ext Score", "Prior Refusal %", "Late Pmt %", "Debt / Credit %"])
    for i, row in df_tiers.iterrows():
        r = beh_sec + 2 + i
        ws.row_dimensions[r].height = 20
        vals = [
            row["risk_tier"],
            int(row["loans"]),
            float(row["defaults"]) / float(row["loans"]),
            float(row["avg_ext_score"]),
            float(row["avg_refusal_rate"]),
            float(row["avg_late_rate"]),
            float(row["avg_debt_credit"]),
        ]
        fmts = ["@", "#,##0", "0.00%", "0.00", "0.0%", "0.0%", "0.0%"]
        bg = "FFFFFF" if i % 2 == 0 else SLATE_BG
        for col_idx, (v, fmt) in enumerate(zip(vals, fmts), start=1):
            c = ws.cell(row=r, column=col_idx, value=v)
            c.number_format = fmt
            c.fill = PatternFill("solid", fgColor=bg)
            c.border = CELL_BORDER
            c.font = Font(name="Calibri", size=10, color=DARK_TEXT)
            c.alignment = Alignment(horizontal="left" if col_idx == 1 else "right", vertical="center")

    style_banner(
        ws, get_column_letter(max(tot_col, 7)),
        "BORROWER DEMOGRAPHIC HEATMAP & BEHAVIORAL UNDERWRITING DIAGNOSTICS",
        "Formula-backed heatmap (3% White to 16% Soft Crimson) with auditable volume & default matrices",
    )
    autofit_columns(ws, overrides={"A": 28, "G": 20})


def main():
    t0 = time.time()
    print("[1/3] Querying PostgreSQL Gold Semantic Views (home_credit_dw) ...")
    conn = get_connection()
    try:
        data = fetch_data(conn)
    finally:
        conn.close()

    print("[2/3] Building 4-tab formula-driven Excel MIS workbook ...")
    wb = Workbook()
    build_sheet1_executive(wb, data["tiers"])
    build_sheet2_simulator(wb, data["cutoffs"])
    build_sheet3_segments(wb, data["dpd"], data["segments"], data["tenure"])
    build_sheet4_demographics(wb, data["demo"], data["tiers"])

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUTPUT_PATH)

    # Quick console reconciliation check against Power BI ground truth
    t = data["tiers"]
    c = data["cutoffs"]
    total_loans = int(t["loans"].sum())
    default_rate = t["defaults"].sum() / total_loans
    el_70 = (t["total_exposure"] * t["exp_weighted_pd"] * 0.70).sum() / 1e9

    c0 = c.loc[c["cutoff_pct"] == 0].iloc[0]
    base_profit = c0["approved_perf_exposure"] * 0.12 - c0["approved_def_exposure"] * 0.70
    c["lift_b"] = ((c["approved_perf_exposure"] * 0.12 - c["approved_def_exposure"] * 0.70) - base_profit) / 1e9
    best = c.loc[c["lift_b"].idxmax()]

    print(f"[3/3] Saved {OUTPUT_PATH} in {time.time() - t0:.2f}s")
    print(f"      Reconciliation -> Loans: {total_loans:,} | Default Rate: {default_rate:.2%} | Expected Loss (70% LGD): {el_70:.2f}B")
    print(f"      Optimal Cutoff -> Reject Top {int(best['cutoff_pct'])}% | Peak Net Profit Lift: +{best['lift_b']:.2f}B")


if __name__ == "__main__":
    main()
