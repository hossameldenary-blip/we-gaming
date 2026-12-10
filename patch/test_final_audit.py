import hashlib
import importlib.util
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

patch = Path(r"D:\WeGaming 4\patch")
live = Path(r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db")
audit_backup = max((patch / "backups").glob("audit-before-*.db"), key=lambda p: p.stat().st_mtime)

def sha(path):
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()

print("database backup exists:", audit_backup.is_file())
print("live database sha256:", sha(live))
print("audit backup sha256:", sha(audit_backup))

conn = sqlite3.connect(f"file:{live.as_posix()}?mode=ro", uri=True)
print("integrity:", conn.execute("PRAGMA integrity_check").fetchone()[0])
print("foreign-key violations:", len(conn.execute("PRAGMA foreign_key_check").fetchall()))
print("open sessions:", conn.execute("SELECT count(*) FROM sessions WHERE status <> 'ended'").fetchone()[0])
print("sales:", conn.execute("SELECT count(*) FROM sales").fetchone()[0])
print("products:", conn.execute("SELECT count(*) FROM products").fetchone()[0])
conn.close()

spec = importlib.util.spec_from_file_location("qrlib_test", patch / "qrlib_new.py")
qrlib = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qrlib)
qr = qrlib.QrCode.encode_text("https://example.invalid/o/test-token", qrlib.QrCode.Ecc.MEDIUM)
assert qr.get_size() >= 21
print("QR encode:", "passed", "size", qr.get_size())

with tempfile.TemporaryDirectory() as td:
    copy = Path(td) / "hossgaming.db"
    shutil.copy2(live, copy)
    c = sqlite3.connect(copy)
    assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    c.execute("BEGIN IMMEDIATE")
    c.execute("CREATE TABLE IF NOT EXISTS audit_test (id INTEGER PRIMARY KEY, value TEXT)")
    c.execute("INSERT INTO audit_test(value) VALUES ('offline-copy-ok')")
    c.commit()
    c.close()
    shutil.copy2(copy, Path(td) / "restored.db")
    r = sqlite3.connect(Path(td) / "restored.db")
    assert r.execute("SELECT value FROM audit_test").fetchone()[0] == "offline-copy-ok"
    r.close()
    print("offline copy/restore:", "passed")
