from pathlib import Path
import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from patch import remote_apply, sync_client
from patch.remote_apply import apply_batch


class RemoteApplyTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY,
                device_id INTEGER NOT NULL,
                hourly_rate REAL NOT NULL,
                started_at TEXT NOT NULL,
                status TEXT NOT NULL,
                charge REAL,
                ended_at TEXT,
                note TEXT
            );
            CREATE TABLE devices (
                id INTEGER PRIMARY KEY,
                hourly_rate REAL NOT NULL
            );
            CREATE TABLE sales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                total REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'completed'
            );
            CREATE TABLE device_tabs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
            );
            CREATE TABLE device_tab_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tab_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL
            );
            CREATE TABLE session_deposits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                amount REAL NOT NULL
            );
            CREATE TABLE products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                selling_price REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE nullable_rows (
                id INTEGER PRIMARY KEY,
                optional_note TEXT
            );
            CREATE TABLE op_intents (op_id TEXT PRIMARY KEY);
            CREATE TABLE sync_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE op_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seq INTEGER NOT NULL,
                entity TEXT NOT NULL,
                entity_id INTEGER
            );
            CREATE TABLE op_context (id INTEGER PRIMARY KEY, op_id TEXT NOT NULL);
            INSERT INTO op_journal(seq, entity, entity_id)
            VALUES (4, 'sessions', 55);
            """
        )
        self.db = type("DB", (), {"_conn": self.connection})()

    def tearDown(self):
        self.connection.close()

    def _journal_count(self):
        return self.connection.execute("SELECT COUNT(*) FROM op_journal").fetchone()[0]

    def _op(self, op_id, seq=10, kind="remote_change", device_id=8):
        return {
            "op_id": op_id,
            "seq": seq,
            "kind": kind,
            "device_id": device_id,
            "created_at": "2026-12-10T00:00:00Z",
        }

    def _insert_product(self, product_id=5, **extra):
        snapshot = {
            "id": product_id,
            "name": "Water",
            "quantity": 12,
            "selling_price": 5.0,
        }
        snapshot.update(extra)
        return {
            "entity": "products",
            "entity_id": product_id,
            "action": "insert",
            "snapshot": snapshot,
        }

    def _apply(self, operations, changes_by_op):
        journal_before = self._journal_count()
        result = apply_batch(self.db, operations, changes_by_op, "main")
        self.assertEqual(self._journal_count(), journal_before)
        return result

    def test_applies_remote_operation_once(self):
        op = self._op("remote-1")
        result = self._apply([op], {"remote-1": [self._insert_product()]})

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        self.assertEqual(result["cursor"], 10)
        row = self.connection.execute(
            "SELECT id, name, quantity FROM products WHERE id = ?", (5,)
        ).fetchone()
        self.assertEqual(tuple(row), (5, "Water", 12))
        self.assertEqual(
            self.connection.execute("SELECT status FROM remote_ops").fetchone()[0],
            "applied",
        )

    def test_same_batch_twice_does_not_duplicate_row(self):
        op = self._op("remote-duplicate")
        changes = {"remote-duplicate": [self._insert_product()]}

        first = self._apply([op], changes)
        second = self._apply([op], changes)

        self.assertEqual(first["results"][0]["status"], "applied")
        self.assertEqual(second["results"][0]["status"], "skipped")
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM remote_ops").fetchone()[0], 1)

    def test_same_session_operation_twice_keeps_one_row(self):
        self.connection.execute("INSERT INTO devices(id, hourly_rate) VALUES (7, 20.0)")
        op = self._op("same-session", seq=20, kind="session_open")
        op["created_at"] = "2026-12-10T09:00:00Z"
        changes = {
            "same-session": [{
                "entity": "sessions",
                "entity_id": 41,
                "action": "insert",
                "snapshot": {"id": 41, "device_id": 7},
            }]
        }

        first = self._apply([op], changes)
        second = self._apply([op], changes)

        self.assertEqual(first["results"][0]["status"], "applied")
        self.assertEqual(second["results"][0]["status"], "skipped")
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)

    def test_remote_operation_from_same_device_is_recorded_own(self):
        self.connection.execute(
            "INSERT INTO sync_meta(key, value) VALUES ('device_id', 'same-device')"
        )
        op = self._op("same-device-op", device_id="same-device")
        result = self._apply(
            [op],
            {"same-device-op": [self._insert_product(product_id=77)]},
        )

        self.assertEqual(result["results"][0]["status"], "own")
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        self.assertEqual(
            self.connection.execute(
                "SELECT status FROM remote_ops WHERE op_id = 'same-device-op'"
            ).fetchone()[0],
            "own",
        )

    def test_local_operation_is_recorded_own_without_table_changes(self):
        self.connection.execute("INSERT INTO op_intents(op_id) VALUES (?)", ("local-1",))
        before = {
            table: self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "sessions", "sales", "device_tabs", "device_tab_items",
                "session_deposits", "products",
            )
        }
        result = self._apply(
            [self._op("local-1")],
            {"local-1": [self._insert_product(product_id=99)]},
        )

        self.assertEqual(result["results"][0]["status"], "own")
        after = {
            table: self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)
        self.assertEqual(
            self.connection.execute(
                "SELECT status FROM remote_ops WHERE op_id = ?", ("local-1",)
            ).fetchone()[0],
            "own",
        )

    def test_older_remote_sequence_does_not_overwrite_local_row(self):
        self.connection.execute(
            "INSERT INTO products(id, name, quantity, selling_price) VALUES (5, 'Local', 2, 9)"
        )
        self.connection.execute(
            "INSERT INTO op_journal(seq, entity, entity_id) VALUES (20, 'products', 5)"
        )
        result = self._apply(
            [self._op("stale-1", seq=10)],
            {
                "stale-1": [{
                    "entity": "products",
                    "entity_id": 5,
                    "action": "update",
                    "snapshot": {"id": 5, "name": "Remote", "quantity": 99},
                }]
            },
        )

        self.assertEqual(result["results"][0]["status"], "no_changes")
        row = self.connection.execute(
            "SELECT name, quantity, selling_price FROM products WHERE id = 5"
        ).fetchone()
        self.assertEqual(tuple(row), ("Local", 2, 9.0))

        conflicts = remote_apply.conflicts(self.db)
        self.assertEqual(len(conflicts), 1)
        conflict = conflicts[0]
        self.assertEqual(conflict["reason"], "newer local journal sequence")
        self.assertEqual(conflict["entity"], "products")
        self.assertEqual(conflict["entity_id"], "5")
        self.assertEqual(conflict["local_seq"], 20)
        self.assertEqual(conflict["remote_seq"], 10)
        self.assertEqual(conflict["op_id"], "stale-1")

    def test_conflicts_helper_is_empty_without_recorded_conflicts(self):
        self.assertEqual(remote_apply.conflicts(self.db), [])

    def test_missing_table_is_skipped_with_reason_and_cursor_advances(self):
        result = self._apply(
            [self._op("unsupported-1", seq=1)],
            {
                "unsupported-1": [{
                    "entity": "mobile_only_table",
                    "entity_id": 3,
                    "action": "insert",
                    "snapshot": {"id": 3},
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "skipped")
        self.assertEqual(result["cursor"], 1)
        self.assertEqual(
            self.connection.execute(
                "SELECT status, error FROM remote_ops WHERE op_id = ?", ("unsupported-1",)
            ).fetchone()[:],
            ("skipped", "table does not exist locally"),
        )

    def test_missing_required_insert_column_is_skipped_without_partial_row(self):
        result = self._apply(
            [self._op("failed-1")],
            {
                "failed-1": [{
                    "entity": "products",
                    "entity_id": 6,
                    "action": "insert",
                    "snapshot": {"id": 6, "quantity": 1},
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "skipped")
        self.assertEqual(result["cursor"], 10)
        self.assertIn("name", result["results"][0]["error"])
        self.assertIn("failed-1", result["results"][0]["error"])
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        self.assertEqual(
            self.connection.execute(
                "SELECT status FROM remote_ops WHERE op_id = ?", ("failed-1",)
            ).fetchone()[0],
            "skipped",
        )

    def test_permanent_validation_skip_does_not_block_later_operation(self):
        operations = [
            self._op("permanent-bad", seq=30),
            self._op("after-permanent", seq=31),
        ]
        result = self._apply(
            operations,
            {
                "permanent-bad": [{
                    "entity": "products",
                    "entity_id": 60,
                    "action": "insert",
                    "snapshot": {"id": 60, "quantity": 1},
                }],
                "after-permanent": [self._insert_product(product_id=61)],
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(
            [item["status"] for item in result["results"]],
            ["skipped", "applied"],
        )
        self.assertEqual(result["cursor"], 31)
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0],
            1,
        )

    def test_missing_nullable_insert_column_stays_null(self):
        result = self._apply(
            [self._op("nullable-1")],
            {
                "nullable-1": [{
                    "entity": "nullable_rows",
                    "entity_id": 1,
                    "action": "insert",
                    "snapshot": {"id": 1},
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        self.assertIsNone(
            self.connection.execute(
                "SELECT optional_note FROM nullable_rows WHERE id = 1"
            ).fetchone()[0]
        )

    def test_session_open_derives_only_required_accounting_values(self):
        self.connection.execute("INSERT INTO devices(id, hourly_rate) VALUES (7, 20.0)")
        op = self._op("session-derived", seq=21, kind="session_open")
        op["created_at"] = "2026-12-10T09:12:34Z"
        result = self._apply(
            [op],
            {
                "session-derived": [{
                    "entity": "sessions",
                    "entity_id": 42,
                    "action": "insert",
                    "snapshot": {"id": 42, "device_id": 7},
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        row = self.connection.execute(
            "SELECT hourly_rate, started_at, status, charge, ended_at "
            "FROM sessions WHERE id = 42"
        ).fetchone()
        self.assertEqual(tuple(row), (20.0, op["created_at"], "open", None, None))
        stored = json.loads(
            self.connection.execute(
                "SELECT result FROM remote_ops WHERE op_id = 'session-derived'"
            ).fetchone()[0]
        )
        self.assertEqual(
            stored["derived"],
            {
                "hourly_rate": 20.0,
                "started_at": op["created_at"],
                "status": "open",
            },
        )
        self.assertEqual(stored["missing"], ["charge", "ended_at"])

    def test_session_open_with_missing_local_device_fails_without_cursor(self):
        op = self._op("session-no-device", seq=22, kind="session_open")
        op["created_at"] = "2026-12-10T09:20:00Z"
        result = self._apply(
            [op],
            {
                "session-no-device": [{
                    "entity": "sessions",
                    "entity_id": 43,
                    "action": "insert",
                    "snapshot": {"id": 43, "device_id": 404},
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["cursor"], 22)
        self.assertEqual(result["results"][0]["status"], "skipped")
        self.assertIn("hourly_rate", result["results"][0]["error"])
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)

    def test_failed_operation_can_be_retried_after_device_is_available(self):
        op = self._op("session-retry", seq=25, kind="session_open")
        op["created_at"] = "2026-12-10T09:40:00Z"
        changes = {
            "session-retry": [{
                "entity": "sessions",
                "entity_id": 46,
                "action": "insert",
                "snapshot": {"id": 46, "device_id": 10},
            }]
        }

        first = self._apply([op], changes)
        self.assertTrue(first["ok"])
        self.assertEqual(first["cursor"], 25)
        self.assertEqual(first["results"][0]["status"], "skipped")

        self.connection.execute("INSERT INTO devices(id, hourly_rate) VALUES (10, 17.0)")
        second = self._apply([op], changes)

        self.assertTrue(second["ok"])
        self.assertEqual(second["cursor"], 25)
        self.assertEqual(second["results"][0]["status"], "applied")
        self.assertEqual(
            self.connection.execute(
                "SELECT status FROM remote_ops WHERE op_id = 'session-retry'"
            ).fetchone()[0],
            "applied",
        )
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 1)

    def test_session_close_derives_ended_status(self):
        self.connection.execute("INSERT INTO devices(id, hourly_rate) VALUES (9, 15.0)")
        op = self._op("session-close-derived", seq=24, kind="session_close")
        op["created_at"] = "2026-12-10T09:25:00Z"
        result = self._apply(
            [op],
            {
                "session-close-derived": [{
                    "entity": "sessions",
                    "entity_id": 45,
                    "action": "insert",
                    "snapshot": {"id": 45, "device_id": 9},
                }]
            },
        )

        self.assertTrue(result["ok"])
        row = self.connection.execute(
            "SELECT status FROM sessions WHERE id = 45"
        ).fetchone()
        self.assertEqual(row[0], "ended")

    def test_complete_session_snapshot_is_preserved_without_derivation(self):
        op = self._op("session-complete", seq=23, kind="session_open")
        op["created_at"] = "2026-12-10T09:30:00Z"
        snapshot = {
            "id": 44,
            "device_id": 999,
            "hourly_rate": 31.5,
            "started_at": "2026-12-09T18:00:00Z",
            "status": "custom-status",
            "charge": 12.5,
            "ended_at": None,
        }
        result = self._apply(
            [op],
            {
                "session-complete": [{
                    "entity": "sessions",
                    "entity_id": 44,
                    "action": "insert",
                    "snapshot": snapshot,
                }]
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        row = self.connection.execute(
            "SELECT hourly_rate, started_at, status, charge, ended_at "
            "FROM sessions WHERE id = 44"
        ).fetchone()
        self.assertEqual(
            tuple(row),
            (31.5, snapshot["started_at"], "custom-status", 12.5, None),
        )
        stored = json.loads(
            self.connection.execute(
                "SELECT result FROM remote_ops WHERE op_id = 'session-complete'"
            ).fetchone()[0]
        )
        self.assertNotIn("derived", stored)
        self.assertNotIn("missing", stored)

    def test_retryable_operation_error_rolls_back_earlier_operations(self):
        operations = [
            self._op("batch-good", seq=10),
            self._op("batch-bad", seq=11, kind="session_open"),
        ]
        result = self._apply(
            operations,
            {
                "batch-good": [self._insert_product(product_id=10)],
                "batch-bad": [{
                    "entity": "sessions",
                    "entity_id": 11,
                    "action": "insert",
                    "snapshot": {"id": 11, "device_id": 999},
                }],
            },
        )

        self.assertTrue(result["ok"])
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 1)
        self.assertEqual(
            [row[0] for row in self.connection.execute(
                "SELECT status FROM remote_ops ORDER BY seq"
            ).fetchall()],
            ["applied", "skipped"],
        )

    def test_active_local_context_rejects_whole_batch(self):
        self.connection.execute(
            "INSERT INTO op_context(id, op_id) VALUES (1, 'local-in-progress')"
        )
        result = self._apply(
            [self._op("blocked-1")],
            {"blocked-1": [self._insert_product()]},
        )

        self.assertFalse(result["ok"])
        self.assertIn("op_context", result["error"])
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM remote_ops").fetchone()[0], 0)

    def test_unknown_columns_are_skipped_and_reported(self):
        result = self._apply(
            [self._op("unknown-column-1")],
            {
                "unknown-column-1": [
                    self._insert_product(product_id=7, mobile_note="not a local column")
                ]
            },
        )

        self.assertTrue(result["ok"])
        details = result["results"][0]["result"][0]
        self.assertEqual(details["skipped_columns"], ["mobile_note"])
        self.assertEqual(
            self.connection.execute("SELECT name FROM products WHERE id = 7").fetchone()[0],
            "Water",
        )

    def test_updates_and_deletes_use_id_and_track_remote_sequence(self):
        self.connection.execute(
            "INSERT INTO products(id, name, quantity, selling_price) VALUES (5, 'Water', 1, 5)"
        )
        update = self._apply(
            [self._op("update-1", seq=12)],
            {
                "update-1": [{
                    "entity": "products",
                    "entity_id": 5,
                    "action": "update",
                    "snapshot": {"id": 5, "quantity": 4},
                }]
            },
        )
        self.assertEqual(update["results"][0]["status"], "applied")
        self.assertEqual(
            self.connection.execute("SELECT quantity FROM products WHERE id = 5").fetchone()[0],
            4,
        )
        self.assertEqual(
            tuple(self.connection.execute(
                "SELECT entity, entity_id, seq, op_id FROM remote_row_seq"
            ).fetchone()),
            ("products", "5", 12, "update-1"),
        )

        delete = self._apply(
            [self._op("delete-1", seq=13)],
            {
                "delete-1": [{
                    "entity": "products",
                    "entity_id": 5,
                    "action": "delete",
                    "snapshot": {"id": 5},
                }]
            },
        )
        self.assertEqual(delete["results"][0]["status"], "applied")
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)

    def test_journal_entity_index_is_created(self):
        self._apply([], {})
        indexes = {
            row[1] for row in self.connection.execute("PRAGMA index_list(op_journal)")
        }
        self.assertIn("ix_op_journal_entity", indexes)


class SyncPullTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            CREATE TABLE products (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE op_intents (
                op_id TEXT PRIMARY KEY,
                seq INTEGER NOT NULL DEFAULT 0,
                kind TEXT NOT NULL DEFAULT 'local',
                payload TEXT NOT NULL DEFAULT '{}',
                result TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                user_name TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'applied',
                sync_state TEXT,
                branch TEXT NOT NULL DEFAULT 'branch-1'
            );
            CREATE TABLE op_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                op_id TEXT,
                seq INTEGER NOT NULL,
                entity TEXT NOT NULL,
                entity_id INTEGER,
                action TEXT,
                payload TEXT,
                created_at TEXT
            );
            CREATE TABLE op_context (id INTEGER PRIMARY KEY, op_id TEXT NOT NULL);
            """
        )
        self.db = type("DB", (), {"_conn": self.connection})()
        self.operation = {
            "op_id": "remote-pull-1",
            "seq": 5,
            "kind": "order_add",
            "branch": "branch-1",
            "device_id": 8,
            "changes": [{
                "entity": "products",
                "entity_id": 10,
                "action": "insert",
                "snapshot": {"id": 10, "name": "Remote", "quantity": 3},
            }],
        }

    def tearDown(self):
        self.connection.close()

    def _client(self, operation, transport=None):
        if transport is None:
            def transport(method, url, headers, body, timeout):
                if "operations?select=seq" in url:
                    return 200, []
                if "/rpc/push_operations" in url:
                    op_ids = [item["op_id"] for item in body.get("p_operations", [])]
                    return 200, {"accepted": op_ids, "duplicate": [], "failed": []}
                return 200, [operation]

        config = {
            "enabled": True,
            "project_url": "https://example.supabase.co",
            "publishable_key": "sb_publishable_test",
            "activation_code": "test-code",
            "interval_seconds": 120,
            "batch_size": 100,
        }
        client = sync_client.SyncClient(self.db, config=config, transport=transport)
        client.set_meta("branch_id", "branch-1")
        client.set_meta("tenant_id", "tenant-1")
        client.set_meta("access_token", "test-token")
        client.set_meta("token_expires_at", "2999-01-01T00:00:00")
        return client

    def test_pull_applies_rows_and_persists_branch_cursor_without_journaling(self):
        client = self._client(self.operation)
        before = self.connection.execute("SELECT COUNT(*) FROM op_journal").fetchone()[0]

        result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(result["applied"], 1)
        self.assertEqual(client.meta("pull_seq:branch-1"), "5")
        self.assertEqual(
            tuple(self.connection.execute(
                "SELECT id, name, quantity FROM products"
            ).fetchone()),
            (10, "Remote", 3),
        )
        self.assertEqual(
            self.connection.execute("SELECT COUNT(*) FROM op_journal").fetchone()[0],
            before,
        )

    def test_pull_permanent_validation_skip_advances_cursor(self):
        operation = dict(self.operation)
        operation["op_id"] = "remote-pull-fail"
        operation["changes"] = [{
            "entity": "products",
            "entity_id": 11,
            "action": "insert",
            "snapshot": {"id": 11, "quantity": 3},
        }]
        client = self._client(operation)

        result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(client.meta("pull_seq:branch-1", "0"), "5")
        self.assertEqual(self.connection.execute("SELECT COUNT(*) FROM products").fetchone()[0], 0)
        skipped = client.status()["skipped"]
        self.assertEqual(skipped[0]["op_id"], "remote-pull-fail")
        self.assertIn("name", skipped[0]["error"])

    def test_pull_http_503_keeps_cursor_for_retry(self):
        def transport(method, url, headers, body, timeout):
            if "/rpc/pull_operations" in url:
                return 503, {"message": "temporarily unavailable"}
            if "/rpc/push_operations" in url:
                return 200, {"accepted": [], "duplicate": [], "failed": []}
            return 200, []

        client = self._client(self.operation, transport)
        result = client.run_once()

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "rejected")
        self.assertEqual(client.meta("pull_seq:branch-1", "0"), "0")

    def test_saved_access_token_does_not_trigger_signup(self):
        calls = []

        def transport(method, url, headers, body, timeout):
            calls.append((url, headers))
            if "/rpc/activate_device" in url:
                return 200, {
                    "tenant_id": "tenant-1",
                    "branch_id": "branch-1",
                    "device_id": "device-1",
                    "role": "owner",
                    "branch_name": "TestShop",
                }
            if "/auth/v1/signup" in url:
                return 500, {"message": "should not sign up"}
            return 200, {}

        client = self._client(self.operation, transport)
        client.set_meta("access_token", "stored-access-token")
        client.set_meta("token_expires_at", "2000-01-01T00:00:00")

        result = client.activate("test-code")

        self.assertEqual(result["branch_name"], "TestShop")
        self.assertEqual(sum("/auth/v1/signup" in url for url, _ in calls), 0)
        activation = next(item for item in calls if "/activate_device" in item[0])
        self.assertEqual(activation[1]["Authorization"], "Bearer stored-access-token")

    def test_401_refreshes_once_then_retries_rpc(self):
        calls = {"refresh": 0, "pull": 0, "signup": 0}

        def transport(method, url, headers, body, timeout):
            if "/auth/v1/token?grant_type=refresh_token" in url:
                calls["refresh"] += 1
                return 200, {
                    "access_token": "new-access",
                    "refresh_token": "new-refresh",
                    "expires_in": 3600,
                }
            if "/rpc/pull_operations" in url:
                calls["pull"] += 1
                return (401, {"message": "expired"}) if calls["pull"] == 1 else (200, [])
            if "/auth/v1/signup" in url:
                calls["signup"] += 1
            return 200, {}

        client = self._client(self.operation, transport)
        client.set_meta("refresh_token", "old-refresh")

        result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(calls, {"refresh": 1, "pull": 2, "signup": 0})

    def test_failed_refresh_activates_with_saved_code_before_signup(self):
        calls = {"refresh": 0, "activate": 0, "pull": 0, "signup": 0}

        def transport(method, url, headers, body, timeout):
            if "/auth/v1/token?grant_type=refresh_token" in url:
                calls["refresh"] += 1
                return 400, {"message": "refresh expired"}
            if "/rest/v1/rpc/activate_device" in url:
                calls["activate"] += 1
                return 200, {
                    "tenant_id": "tenant-1",
                    "branch_id": "branch-1",
                    "device_id": "device-1",
                    "role": "owner",
                    "branch_name": "TestShop",
                }
            if "/rpc/pull_operations" in url:
                calls["pull"] += 1
                return (401, {"message": "expired"}) if calls["pull"] == 1 else (200, [])
            if "/auth/v1/signup" in url:
                calls["signup"] += 1
            return 200, {}

        client = self._client(self.operation, transport)
        client.set_meta("refresh_token", "bad-refresh")

        result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(calls, {"refresh": 1, "activate": 1, "pull": 2, "signup": 0})

    def test_signup_occurs_only_after_unknown_identity_response(self):
        calls = {"refresh": 0, "activate": 0, "pull": 0, "signup": 0}

        def transport(method, url, headers, body, timeout):
            if "/auth/v1/token?grant_type=refresh_token" in url:
                calls["refresh"] += 1
                return 400, {"message": "refresh expired"}
            if "/rest/v1/rpc/activate_device" in url:
                calls["activate"] += 1
                if calls["activate"] == 1:
                    return 401, {"message": "unknown identity"}
                return 200, {
                    "tenant_id": "tenant-1",
                    "branch_id": "branch-1",
                    "device_id": "device-1",
                    "role": "owner",
                }
            if "/auth/v1/signup" in url:
                calls["signup"] += 1
                return 200, {
                    "access_token": "new-access",
                    "refresh_token": "new-refresh",
                    "expires_in": 3600,
                }
            if "/rpc/pull_operations" in url:
                calls["pull"] += 1
                return (401, {"message": "expired"}) if calls["pull"] == 1 else (200, [])
            return 200, {}

        client = self._client(self.operation, transport)
        client.set_meta("refresh_token", "bad-refresh")

        result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(calls, {"refresh": 1, "activate": 2, "pull": 2, "signup": 1})

    def test_missing_tenant_or_branch_is_unbound(self):
        client = self._client(self.operation)
        client.set_meta("tenant_id", "")
        self.assertFalse(client.activated)
        self.assertEqual(client.status()["binding_label"], "غير مربوط")
        client.set_meta("tenant_id", "tenant-1")
        client.set_meta("branch_id", "")
        self.assertFalse(client.activated)
        self.assertEqual(client.status()["binding_label"], "غير مربوط")

    def test_run_once_pulls_after_a_successful_push(self):
        client = self._client(self.operation)
        self.connection.execute(
            "INSERT INTO op_intents(op_id, seq, kind, payload, status, sync_state) "
            "VALUES ('local-push-1', 1, 'session_open', '{}', 'applied', '')"
        )
        self.connection.execute(
            "INSERT INTO op_journal(op_id, seq, entity, entity_id, action, payload, created_at) "
            "VALUES ('local-push-1', 1, 'sessions', 3, 'insert', "
            "'{\"id\":3,\"status\":\"open\"}', '2026-12-10T00:00:00')"
        )
        self.connection.commit()

        result = client.run_once()

        self.assertTrue(result["ok"])
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(result["pulled"], 1)
        self.assertEqual(client.meta("pull_seq:branch-1"), "5")
        self.assertEqual(
            self.connection.execute(
                "SELECT sync_state FROM op_intents WHERE op_id = 'local-push-1'"
            ).fetchone()[0],
            "synced",
        )

    def test_push_sequence_conflict_rebases_only_pending_rows_and_retries(self):
        self.connection.executescript(
            """
            INSERT INTO op_intents(op_id, seq, kind, payload, status, sync_state)
            VALUES ('pending-op', 5, 'session_open', '{}', 'applied', '');
            INSERT INTO op_intents(op_id, seq, kind, payload, status, sync_state)
            VALUES ('synced-op', 5, 'session_open', '{}', 'applied', 'synced');
            INSERT INTO op_journal(op_id, seq, entity, entity_id, action, payload, created_at)
            VALUES ('pending-op', 5, 'sessions', 3, 'insert', '{"id":3}', '2026-12-10T00:00:00');
            INSERT INTO op_journal(op_id, seq, entity, entity_id, action, payload, created_at)
            VALUES ('synced-op', 5, 'sessions', 4, 'insert', '{"id":4}', '2026-12-10T00:00:00');
            """
        )
        self.connection.commit()

        calls = {"heads": 0, "pushes": 0}

        def transport(method, url, headers, body, timeout):
            if "operations?select=seq" in url:
                calls["heads"] += 1
                return 200, [] if calls["heads"] == 1 else [{"seq": 20}]
            if "/rpc/push_operations" in url:
                calls["pushes"] += 1
                if calls["pushes"] == 1:
                    return 200, {
                        "accepted": [],
                        "duplicate": [],
                        "failed": [{
                            "op_id": "pending-op",
                            "error": "duplicate key value violates unique constraint "
                                     "operations_branch_id_seq_key",
                        }],
                    }
                op_ids = [item["op_id"] for item in body.get("p_operations", [])]
                return 200, {"accepted": op_ids, "duplicate": [], "failed": []}
            return 200, []

        client = self._client(self.operation, transport)

        result = client.push()

        self.assertTrue(result["ok"])
        self.assertEqual(result["accepted"], 1)
        self.assertEqual(result["sent"], 2)
        self.assertEqual(result["pending"], 0)
        self.assertEqual(calls["pushes"], 2)
        seqs = {
            row[0]: int(row[1])
            for row in self.connection.execute(
                "SELECT op_id, seq FROM op_intents"
            ).fetchall()
        }
        self.assertEqual(seqs["pending-op"], 21)
        self.assertEqual(seqs["synced-op"], 5)
        journal_seqs = {
            row[0]: int(row[1])
            for row in self.connection.execute(
                "SELECT op_id, seq FROM op_journal"
            ).fetchall()
        }
        self.assertEqual(journal_seqs["pending-op"], 21)
        self.assertEqual(journal_seqs["synced-op"], 5)
        self.assertEqual(
            self.connection.execute(
                "SELECT sync_state FROM op_intents WHERE op_id = 'pending-op'"
            ).fetchone()[0],
            "synced",
        )
        reasons = {item["reason"] for item in client.conflict_log()}
        self.assertIn("push sequence conflict", reasons)
        self.assertIn("branch sequence rebased", reasons)


class BackupTests(unittest.TestCase):
    def test_backup_restore_and_retention_are_limited_to_ten(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "shop.db")
            connection = sqlite3.connect(path)
            connection.execute("CREATE TABLE sample (value TEXT)")
            connection.execute("INSERT INTO sample(value) VALUES ('before')")
            connection.commit()
            db = type("DB", (), {"_conn": connection, "path": path})()

            first_backup = remote_apply.backup_before_apply(db)
            self.assertTrue(os.path.isfile(first_backup))
            connection.execute("UPDATE sample SET value = 'after'")
            connection.commit()
            self.assertEqual(remote_apply.restore_latest_backup(db), first_backup)
            self.assertEqual(connection.execute("SELECT value FROM sample").fetchone()[0], "before")

            for _ in range(10):
                remote_apply.backup_before_apply(db)
            backups = [
                name for name in os.listdir(os.path.join(folder, "backups"))
                if name.startswith("remote-apply-") and name.endswith(".db")
            ]
            self.assertEqual(len(backups), 10)
            connection.close()


class DebugLogTests(unittest.TestCase):
    def test_rotation_keeps_current_and_two_rotated_logs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "sync_debug.log")
            old_limit = sync_client.MAX_LOG_BYTES
            try:
                sync_client.MAX_LOG_BYTES = 80
                Path(path + ".3").write_text("stale rotated log", encoding="utf-8")
                for index in range(8):
                    sync_client.log_debug_to_path(path, f"entry {index} " + ("x" * 24))
                self.assertTrue(os.path.isfile(path))
                self.assertTrue(os.path.isfile(path + ".1"))
                self.assertTrue(os.path.isfile(path + ".2"))
                self.assertFalse(os.path.exists(path + ".3"))
            finally:
                sync_client.MAX_LOG_BYTES = old_limit


if __name__ == "__main__":
    unittest.main(verbosity=2)
