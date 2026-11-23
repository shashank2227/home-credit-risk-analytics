"""
02_run_audit.py
---------------
Executes sql/01_bronze_data_quality_audit.sql against PostgreSQL, prints
formatted tables to stdout, and saves a documented audit report to
docs/bronze_audit_report.txt for portfolio documentation.
"""

import os
import re
import time
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()

SQL_FILE = Path("sql/01_bronze_data_quality_audit.sql")
REPORT_FILE = Path("docs/bronze_audit_report.txt")


def get_connection():
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5432"),
        dbname=os.getenv("PG_DATABASE", "home_credit_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD"),
    )


def parse_named_queries(sql_path: Path) -> list[tuple[str, str]]:
    """Split SQL file into (title, query_sql) pairs using '-- >>> QUERY:' markers."""
    text = sql_path.read_text(encoding="utf-8")
    parts = re.split(r"-- >>> QUERY:\s*", text)
    queries = []
    for part in parts[1:]:
        lines = part.strip().splitlines()
        title = lines[0].strip()
        query_sql = "\n".join(lines[1:]).strip()
        if query_sql:
            queries.append((title, query_sql))
    return queries


def format_table(headers: list[str], rows: list[tuple]) -> str:
    """Format query output as a clean ASCII table without external dependencies."""
    str_rows = [[("" if v is None else f"{v:,}" if isinstance(v, int) else str(v)) for v in row] for row in rows]
    widths = [len(h) for h in headers]
    for r in str_rows:
        for i, val in enumerate(r):
            widths[i] = max(widths[i], len(val))

    sep = "+-" + "-+-".join("-" * w for w in widths) + "-+"
    header_line = "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |"
    lines = [sep, header_line, sep]
    for r in str_rows:
        lines.append("| " + " | ".join(r[i].ljust(widths[i]) for i in range(len(headers))) + " |")
    lines.append(sep)
    return "\n".join(lines)


def main():
    queries = parse_named_queries(SQL_FILE)
    conn = get_connection()
    report_blocks = ["HOME CREDIT DEFAULT RISK — BRONZE LAYER DATA QUALITY AUDIT", "=" * 78, ""]

    total_start = time.time()
    try:
        with conn.cursor() as cur:
            for title, query_sql in queries:
                t0 = time.time()
                print(f"\n[RUNNING] {title} ...")
                cur.execute(query_sql)
                headers = [desc[0] for desc in cur.description]
                rows = cur.fetchall()
                elapsed = time.time() - t0

                table_str = format_table(headers, rows)
                block = f"### {title} ({elapsed:.1f}s)\n{table_str}\n"
                print(table_str)
                print(f"    Completed in {elapsed:.1f}s")
                report_blocks.append(block)

        report_blocks.append(f"Total audit runtime: {time.time() - total_start:.1f}s")
        REPORT_FILE.write_text("\n".join(report_blocks), encoding="utf-8")
        print(f"\n[SAVED] Audit report written to {REPORT_FILE}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()