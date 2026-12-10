"""One-time correction: journal open sessions that predate the oplog.

The shop database is never opened; every database here is temporary.
"""

import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_shiftops():
    package = types.ModuleType("hossgaming")
    package.__path__ = [str(ROOT / "patch")]
    sys.modules["hossgaming"] = package
    db_module = types.ModuleType("hossgaming.db")
    db_module.Database = type("Database", (), {})
    db_module.DatabaseError = type("DatabaseError", (Exception,), {})
    sys.modules["hossgaming.db"] = db_module
    widgets = types.ModuleType("hossgaming.widgets")
    widgets.money = lambda value: f"{value:.2f}"
    sys.modules["hossgaming.widgets"] = widgets
    spec = importlib.util.spec_from_file_location(
        "hossgaming.shiftops", ROOT / "patch" / "shiftops_new.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["hossgaming.shiftops"] = module
    spec.loader.exec_module(module)
    return module


class SessionBackfillTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shiftops = load_shiftops()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        path = Path(self.folder.name) / "shop.db"
        self.db = types.SimpleNamespace()
        self.db._conn = sqlite3.connect(path)
        self.db._conn.row_factory = sqlite3.Row
        self.db._conn.executescript(
            """
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY,
                device_id INTEGER,
                status TEXT,
                started_at TEXT,
                shift_id INTEGER
            );
            CREATE TABLE op_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entity TEXT,
                entity_id INTEGER
            );
            """
        )
        self.recorded = []
        self.wakes = 0

    def tearDown(self):
        self.db._conn.close()
        self.folder.cleanup()

    def _backfill(self):
        shiftops = self.shiftops
        original_record = shiftops._record
        original_wake = shiftops._wake_sync
        shiftops._record = lambda db, kind, entity, entity_id, action, snapshot, payload=None, user=None: self.recorded.append(
            (kind, entity, entity_id, action, snapshot.get("status"), payload)
        )
        shiftops._wake_sync = lambda db: setattr(self, "wakes", self.wakes + 1)
        try:
            return shiftops.backfill_sessions(self.db)
        finally:
            shiftops._record = original_record
            shiftops._wake_sync = original_wake

    def test_journals_only_open_sessions_without_journal_rows(self):
        self.db._conn.executemany(
            "INSERT INTO sessions(id, device_id, status, started_at) VALUES(?,?,?,?)",
            [
                (1, 4, "open", "2026-12-10T10:00:00"),
                (2, 5, "ended", "2026-12-10T09:00:00"),
                (3, 6, "paused", "2026-12-10T11:00:00"),
                (4, 7, "open", "2026-12-10T12:00:00"),
            ],
        )
        self.db._conn.execute(
            "INSERT INTO op_journal(entity, entity_id) VALUES('sessions', 4)"
        )
        self.db._conn.commit()

        assert self._backfill() == 2
        assert sorted(item[2] for item in self.recorded) == [1, 3]
        assert all(item[0] == "session_open" and item[3] == "insert" for item in self.recorded)
        assert all(item[5] == {"backfill": True} for item in self.recorded)
        assert self.wakes == 1

    def test_second_run_is_idempotent(self):
        self.db._conn.execute(
            "INSERT INTO sessions(id, device_id, status, started_at) VALUES(1,4,'open','2026-12-10T10:00:00')"
        )
        self.db._conn.commit()

        def fake_record(db, kind, entity, entity_id, action, snapshot, payload=None, user=None):
            self.recorded.append(entity_id)
            db._conn.execute(
                "INSERT INTO op_journal(entity, entity_id) VALUES('sessions', ?)",
                (entity_id,),
            )
            db._conn.commit()

        shiftops = self.shiftops
        original_record = shiftops._record
        original_wake = shiftops._wake_sync
        shiftops._record = fake_record
        shiftops._wake_sync = lambda db: setattr(self, "wakes", self.wakes + 1)
        try:
            assert shiftops.backfill_sessions(self.db) == 1
            assert shiftops.backfill_sessions(self.db) == 0
        finally:
            shiftops._record = original_record
            shiftops._wake_sync = original_wake
        assert self.recorded == [1]


if __name__ == "__main__":
    unittest.main()
