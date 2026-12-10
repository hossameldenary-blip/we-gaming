import importlib.util
import sqlite3
import shutil
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("cloud_outbox_test", r"D:\WeGaming 4\patch\cloud_outbox_new.py")
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

class Wrapper:
    pass

with tempfile.TemporaryDirectory() as td:
    path = Path(td) / "hossgaming.db"
    shutil.copy2(r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db", path)
    db = Wrapper()
    db._conn = sqlite3.connect(path)
    db._conn.row_factory = sqlite3.Row

    first = module.enqueue(db, "session_closed", {"session_id": 123, "charge_cents": 4000}, "branch-a")
    second = module.enqueue(db, "session_closed", {"session_id": 123, "charge_cents": 4000}, "branch-a")
    assert first != second

    queued = module.pending(db)
    assert len(queued) == 2
    module.mark_failed(db, first, "offline")
    assert module.pending(db)[0]["attempt_count"] == 1
    module.mark_sent(db, first)
    assert module.counts(db)["sent"] == 1
    assert module.counts(db)["pending"] == 1

    db._conn.close()

print("cloud outbox enqueue/retry/send:", "passed")
