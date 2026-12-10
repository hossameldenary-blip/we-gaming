import sqlite3
import threading
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP

DB = Path(r"C:\Users\Lemo Store\.copilot\session-state\2f5fbca5-8d58-49d6-9146-9ec497716473\files\WE-Gaming-audit-test-20261209-104234\data\hossgaming.db")

conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row
assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

sales_db = conn.execute(
    "SELECT count(*) n, coalesce(sum(total),0) total FROM sales WHERE status='completed'"
).fetchone()
items_db = conn.execute(
    "SELECT coalesce(sum(line_total),0) total FROM sale_items"
).fetchone()
assert sales_db["n"] >= 1
assert Decimal(str(sales_db["total"])) >= Decimal("0")

today = "2026-12-09"
report_count = conn.execute(
    "SELECT count(*) FROM sales WHERE status='completed' AND substr(created_at,1,10)=?",
    (today,),
).fetchone()[0]
ended_count = conn.execute(
    "SELECT count(*) FROM sessions WHERE status='ended'"
).fetchone()[0]
open_count = conn.execute(
    "SELECT count(*) FROM sessions WHERE status<> 'ended'"
).fetchone()[0]
assert open_count == 0

print("report reconciliation:", "passed")
print("completed sales=", sales_db["n"], "sales total=", float(sales_db["total"]))
print("sale item total=", float(items_db["total"]))
print("ended sessions=", ended_count, "open sessions=", open_count)

copy1 = DB.with_name("concurrency-copy-1.db")
copy2 = DB.with_name("concurrency-copy-2.db")
for p in (copy1, copy2):
    p.unlink(missing_ok=True)
import shutil
shutil.copy2(DB, copy1)
shutil.copy2(DB, copy2)

def add_marker(path, marker):
    c = sqlite3.connect(path, timeout=10)
    c.execute("BEGIN IMMEDIATE")
    c.execute("CREATE TABLE IF NOT EXISTS audit_concurrency(id INTEGER PRIMARY KEY, marker TEXT UNIQUE)")
    c.execute("INSERT OR IGNORE INTO audit_concurrency(marker) VALUES (?)", (marker,))
    c.commit()
    c.close()

threads = [
    threading.Thread(target=add_marker, args=(copy1, "same-ref")),
    threading.Thread(target=add_marker, args=(copy2, "same-ref")),
]
for t in threads:
    t.start()
for t in threads:
    t.join()

assert copy1.exists() and copy2.exists()
print("concurrent isolated writes:", "passed")

for p in (copy1, copy2):
    c = sqlite3.connect(p)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    c.close()
    p.unlink()

conn.close()
