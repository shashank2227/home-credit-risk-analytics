"""
01_ingest_raw_to_postgres.py
----------------------------
High-speed Bronze-layer (raw schema) bulk loader for the Home Credit Default Risk
dataset using PostgreSQL native COPY streaming via psycopg2.

Design choices:
- Streams CSVs directly from disk (minimal RAM footprint across 58.4M rows).
- Types relational join keys (sk_id_*) as BIGINT and raw attributes as TEXT
  (schema-on-read ELT pattern; strict casting happens in dbt staging models).
- Builds B-Tree indexes AFTER bulk COPY for maximum ingestion speed.
"""

import csv
import os
import time
from pathlib import Path

import psycopg2
from psycopg2 import sql
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
load_dotenv()

DATA_DIR = Path("data/raw")
TARGET_SCHEMA = "raw"

# Exact 7 relational tables (excluding application_test & sample_submission)
TABLES_CONFIG = [
    {
        "table": "application_train",
        "file": "application_train.csv",
        "indexes": ["sk_id_curr"],
    },
    {
        "table": "bureau",
        "file": "bureau.csv",
        "indexes": ["sk_id_curr", "sk_id_bureau"],
    },
    {
        "table": "bureau_balance",
        "file": "bureau_balance.csv",
        "indexes": ["sk_id_bureau"],
    },
    {
        "table": "previous_application",
        "file": "previous_application.csv",
        "indexes": ["sk_id_curr", "sk_id_prev"],
    },
    {
        "table": "pos_cash_balance",
        "file": "POS_CASH_balance.csv",
        "indexes": ["sk_id_curr", "sk_id_prev"],
    },
    {
        "table": "credit_card_balance",
        "file": "credit_card_balance.csv",
        "indexes": ["sk_id_curr", "sk_id_prev"],
    },
    {
        "table": "installments_payments",
        "file": "installments_payments.csv",
        "indexes": ["sk_id_curr", "sk_id_prev"],
    },
]

BIGINT_KEYS = {"sk_id_curr", "sk_id_prev", "sk_id_bureau"}


def get_connection():
    """Establish a connection to PostgreSQL using .env credentials."""
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=os.getenv("PG_PORT", "5432"),
        dbname=os.getenv("PG_DATABASE", "home_credit_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD"),
    )


def read_csv_headers(csv_path: Path) -> list[str]:
    """Read only the first row of a CSV and normalize column names to lowercase."""
    with open(csv_path, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        headers = next(reader)
    return [col.strip().lower() for col in headers]


def create_raw_table(cur, schema: str, table: str, columns: list[str]) -> None:
    """Drop and recreate the raw table with BIGINT keys and TEXT raw fields."""
    col_defs = [
        sql.SQL("{} {}").format(
            sql.Identifier(col),
            sql.SQL("BIGINT" if col in BIGINT_KEYS else "TEXT"),
        )
        for col in columns
    ]

    cur.execute(
        sql.SQL("DROP TABLE IF EXISTS {}.{} CASCADE;").format(
            sql.Identifier(schema), sql.Identifier(table)
        )
    )
    cur.execute(
        sql.SQL("CREATE TABLE {}.{} ({});").format(
            sql.Identifier(schema),
            sql.Identifier(table),
            sql.SQL(", ").join(col_defs),
        )
    )


def copy_csv_to_table(cur, schema: str, table: str, csv_path: Path) -> None:
    """Stream CSV contents directly into PostgreSQL via COPY FROM STDIN."""
    copy_stmt = sql.SQL(
        "COPY {}.{} FROM STDIN WITH (FORMAT CSV, HEADER TRUE, NULL '');"
    ).format(sql.Identifier(schema), sql.Identifier(table))

    with open(csv_path, mode="r", encoding="utf-8") as f:
        cur.copy_expert(copy_stmt, f)


def create_indexes_and_analyze(cur, schema: str, table: str, index_cols: list[str]) -> None:
    """Build B-Tree indexes on relational join keys after bulk load and update stats."""
    for col in index_cols:
        idx_name = f"idx_{table}_{col}"
        cur.execute(
            sql.SQL("CREATE INDEX {} ON {}.{} ({});").format(
                sql.Identifier(idx_name),
                sql.Identifier(schema),
                sql.Identifier(table),
                sql.Identifier(col),
            )
        )
    cur.execute(
        sql.SQL("ANALYZE {}.{};").format(
            sql.Identifier(schema), sql.Identifier(table)
        )
    )


def main():
    total_start = time.time()
    conn = get_connection()
    conn.autocommit = False

    print(f"Connected to PostgreSQL database: {os.getenv('PG_DATABASE')}")
    print("=" * 72)

    try:
        with conn.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {};").format(
                    sql.Identifier(TARGET_SCHEMA)
                )
            )
            conn.commit()

            summary = []

            for cfg in TABLES_CONFIG:
                table = cfg["table"]
                csv_path = DATA_DIR / cfg["file"]

                if not csv_path.exists():
                    raise FileNotFoundError(f"Missing CSV file: {csv_path}")

                t0 = time.time()
                print(f"[LOADING] {cfg['file']} -> {TARGET_SCHEMA}.{table} ...")

                columns = read_csv_headers(csv_path)
                create_raw_table(cur, TARGET_SCHEMA, table, columns)
                copy_csv_to_table(cur, TARGET_SCHEMA, table, csv_path)
                conn.commit()

                load_sec = time.time() - t0

                t1 = time.time()
                print(f"  -> Building indexes on {cfg['indexes']} & running ANALYZE ...")
                create_indexes_and_analyze(cur, TARGET_SCHEMA, table, cfg["indexes"])
                conn.commit()
                idx_sec = time.time() - t1

                cur.execute(
                    sql.SQL("SELECT COUNT(*) FROM {}.{};").format(
                        sql.Identifier(TARGET_SCHEMA), sql.Identifier(table)
                    )
                )
                row_count = cur.fetchone()[0]
                summary.append((table, len(columns), row_count, load_sec, idx_sec))
                print(
                    f"  [OK] {row_count:,} rows | Load: {load_sec:.1f}s | Index: {idx_sec:.1f}s\n"
                )

        print("=" * 72)
        print(f"{'TABLE':<25} {'COLS':>5} {'ROWS':>14} {'LOAD(s)':>9} {'IDX(s)':>8}")
        print("-" * 72)
        total_rows = 0
        for table, cols, rows, l_sec, i_sec in summary:
            total_rows += rows
            print(f"{table:<25} {cols:>5} {rows:>14,} {l_sec:>9.1f} {i_sec:>8.1f}")
        print("-" * 72)
        print(f"{'TOTAL':<25} {'':>5} {total_rows:>14,} {time.time() - total_start:>17.1f}s")
        print("=" * 72)

    except Exception as exc:
        conn.rollback()
        print(f"\n[ERROR] Ingestion failed and rolled back: {exc}")
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    main()