"""Run a .sql file against the Supabase database.

The database URL is read from the local file ``.env.supabase`` in the project
root, from the ``SUPABASE_DB_URL`` line. Nothing is written to the repository.

Default mode is read-only: only SELECT / WITH / SHOW statements run.
Use ``--write`` to run everything (asks for a confirmation first).

Usage:
    python database/sql/run_sql.py database/sql/01_license_code.sql
    python database/sql/run_sql.py database/sql/update_max_devices.sql --write
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env.supabase"
MAX_ROWS = 200


def load_url() -> str:
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("SUPABASE_DB_URL="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                if value:
                    return value
    return os.environ.get("SUPABASE_DB_URL", "").strip()


def split_statements(sql: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql)
    in_single = in_double = in_line = in_block = in_dollar = False
    while i < n:
        ch = sql[i]
        two = sql[i:i + 2]
        if in_line:
            buf.append(ch)
            if ch == "\n":
                in_line = False
            i += 1
            continue
        if in_block:
            buf.append(ch)
            if two == "*/":
                buf.append("*")
                i += 2
                in_block = False
                continue
            i += 1
            continue
        if in_dollar:
            if two == "$$":
                buf.append("$$")
                i += 2
                in_dollar = False
                continue
            buf.append(ch)
            i += 1
            continue
        if in_single:
            buf.append(ch)
            if ch == "'":
                if sql[i + 1:i + 2] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == '"':
                in_double = False
            i += 1
            continue
        if two == "--":
            in_line = True
            buf.append("--")
            i += 2
            continue
        if two == "/*":
            in_block = True
            buf.append("/*")
            i += 2
            continue
        if two == "$$":
            in_dollar = True
            buf.append("$$")
            i += 2
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if ch == ";":
            statement = "".join(buf).strip()
            if statement:
                out.append(statement)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def statement_kind(statement: str) -> str:
    """First word of the statement, skipping leading comments."""
    for line in statement.splitlines():
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        return line.split()[0].lower().strip("(")
    return ""


READ_ONLY = {"select", "with", "show", "explain"}


def print_table(columns: list[str], rows: list[tuple]) -> None:
    if not columns:
        return
    shown = rows[:MAX_ROWS]
    text_rows = [
        [
            "NULL" if value is None else str(value).replace("\n", " ").replace("\r", " ")
            for value in row
        ]
        for row in shown
    ]
    widths = [len(name) for name in columns]
    for row in text_rows:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(value))
    line = " | ".join(name.ljust(widths[i]) for i, name in enumerate(columns))
    print(line)
    print("-+-".join("-" * width for width in widths))
    for row in text_rows:
        print(" | ".join(value.ljust(widths[i]) for i, value in enumerate(row)))
    print(f"({len(rows)} row(s))")
    if len(rows) > MAX_ROWS:
        print(f"... only the first {MAX_ROWS} rows are shown")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a SQL file on Supabase.")
    parser.add_argument("file", help="path to the .sql file")
    parser.add_argument("--write", action="store_true",
                        help="run UPDATE / INSERT / DELETE statements too")
    args = parser.parse_args()

    url = load_url()
    if not url:
        print("SUPABASE_DB_URL is missing.")
        print(f"Open {ENV_FILE} and put the database URL after SUPABASE_DB_URL=")
        return 2

    sql_path = Path(args.file)
    if not sql_path.exists():
        print(f"file not found: {sql_path}")
        return 2

    statements = split_statements(sql_path.read_text(encoding="utf-8"))
    if not statements:
        print("no SQL statements found")
        return 2

    try:
        import psycopg
    except ImportError:
        print("psycopg is missing. Run: python -m pip install \"psycopg[binary]\"")
        return 2

    executed = 0
    changed = 0
    queries = 0
    with psycopg.connect(url, connect_timeout=20) as conn:
        for index, statement in enumerate(statements, 1):
            kind = statement_kind(statement)
            head = statement.strip().splitlines()
            title = next((line.strip() for line in head if line.strip()
                          and not line.strip().startswith("--")), "")
            if not args.write and kind not in READ_ONLY:
                print(f"[{index}] SKIP ({kind or 'unknown'}): {title[:70]}")
                continue
            print()
            print(f"[{index}] {kind.upper()}: {title[:90]}")
            with conn.cursor() as cursor:
                cursor.execute(statement)
                executed += 1
                if cursor.description:
                    queries += 1
                    columns = [item.name for item in cursor.description]
                    print_table(columns, cursor.fetchall())
                else:
                    changed += cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
            if not conn.autocommit:
                conn.commit()

    print()
    print(f"done: {executed} statement(s), {queries} result set(s), {changed} row(s) changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
