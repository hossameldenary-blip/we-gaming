import shutil
import importlib.util
import sqlite3
import tempfile
import sys
from pathlib import Path

owner_db = r"C:\Users\Lemo Store\.copilot\session-state\2f5fbca5-8d58-49d6-9146-9ec497716473\files\WE-Gaming-audit-test-20261209-104234\data\hossgaming.db"

conn = sqlite3.connect(owner_db)
row = conn.execute("SELECT role,is_active,is_deleted FROM users WHERE username='audit_test_owner'").fetchone()
assert row is not None and row == ("owner", 1, 0)
assert row[0] == "owner"

spec = importlib.util.spec_from_file_location(
    "audit_auth",
    r"D:\WeGaming 4\_old-build-20261023\hossgaming\auth.py",
)
auth = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = auth
spec.loader.exec_module(auth)
owner = auth.UserContext(1, "owner", "owner", "Owner")
employee = auth.UserContext(2, "employee", "employee", "Employee")
assert owner.can_view_reports()
assert not employee.can_view_reports()
assert owner.can_manage_users()
assert not employee.can_manage_users()
assert owner.can_edit_devices()
assert not employee.can_edit_devices()
conn.close()

with tempfile.TemporaryDirectory() as td:
    dst = Path(td) / "restored.db"
    shutil.copy2(owner_db, dst)
    restore = sqlite3.connect(dst)
    assert restore.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert restore.execute("SELECT count(*) FROM users").fetchone()[0] >= 1
    restore.close()

print("permissions: owner/employee matrix checked")
print("backup restore copy: passed")
