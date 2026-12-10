"""Shift closing: zeroed current numbers, collected history, no midnight split.

Every database is temporary; the shop database is never opened.
"""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from tests.test_step1_sessions import load_shiftops


class ShiftResetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shiftops = load_shiftops()

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = self.shiftops.Database()
        self.db._conn = sqlite3.connect(Path(self.folder.name) / "shop.db")
        self.db._conn.row_factory = sqlite3.Row

    def tearDown(self):
        self.db._conn.close()
        self.folder.cleanup()

    def test_midnight_shift_is_one_row_in_both_day_reports(self):
        shift = {
            "id": 3,
            "opened_at": "2026-12-10T23:58:06",
            "closed_at": "2026-12-11T01:11:00",
        }
        assert self.shiftops._in_period(shift, "2026-12-10", "2026-12-10") is True
        assert self.shiftops._in_period(shift, "2026-12-11", "2026-12-11") is True
        assert self.shiftops._in_period(shift, "2026-12-12", "2026-12-12") is False

    def test_collected_sums_cash_in_kinds_per_shift(self):
        self.db._conn.execute(
            "CREATE TABLE cash_movements (shift_id INTEGER, kind TEXT, amount REAL)"
        )
        self.db._conn.executemany(
            "INSERT INTO cash_movements VALUES(?,?,?)",
            [
                (1, "session", 120.0),
                (1, "expense", 50.0),
                (2, "sale", 30.0),
                (3, "in", 10.0),
            ],
        )
        self.db._conn.commit()

        assert self.shiftops._collected_by_shift(self.db, [1, 2, 3]) == {
            1: 120.0,
            2: 30.0,
            3: 10.0,
        }

    def test_current_numbers_are_zero_without_an_open_shift(self):
        self.db._conn.execute(
            "CREATE TABLE shifts (id INTEGER PRIMARY KEY, status TEXT, opened_at TEXT)"
        )
        self.db._conn.commit()
        self.shiftops.Database.dashboard_stats = lambda self: {
            "today_session_revenue": 120.0,
            "today_product_revenue": 30.0,
        }
        self.shiftops._wrap_dashboard_stats()

        stats = self.db.dashboard_stats()
        assert stats["today_session_revenue"] == 0.0
        assert stats["today_product_revenue"] == 0.0


if __name__ == "__main__":
    unittest.main()
