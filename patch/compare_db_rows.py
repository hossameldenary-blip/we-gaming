"""Compare two WE Gaming databases: integrity and row counts per table."""

import sqlite3
import sys


def info(path):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    tables = [
        r[0]
        for r in con.execute(
            "select name from sqlite_master where type='table' order by name"
        )
    ]
    counts = {}
    for table in tables:
        try:
            counts[table] = con.execute(f'select count(*) from "{table}"').fetchone()[0]
        except Exception as exc:  # noqa: BLE001
            counts[table] = str(exc)
    ok = con.execute("pragma integrity_check").fetchone()[0]
    con.close()
    return ok, counts


before = info(sys.argv[1])
after = info(sys.argv[2])
print("before integrity:", before[0], "tables:", len(before[1]))
print("after  integrity:", after[0], "tables:", len(after[1]))
diff = {
    key: (before[1].get(key), after[1].get(key))
    for key in set(before[1]) | set(after[1])
    if before[1].get(key) != after[1].get(key)
}
print("row-count diffs:", diff or "none")
