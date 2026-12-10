"""2.5.5 acceptance tests: identity, one-code linking, mobile money rows.

Every database used here is created from scratch in a temporary folder; the
shop database is never opened.
"""

from pathlib import Path
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from patch import remote_apply, sync_client
from patch.remote_apply import apply_batch


CONFIG = {
    "enabled": True,
    "project_url": "https://example.supabase.co",
    "publishable_key": "sb_publishable_test",
    "activation_code": "TEST-CODE",
    "interval_seconds": 120,
    "timeout_seconds": 10,
    "batch_size": 100,
}


def _sync_transport(activate_payload=None, activate_status=200, calls=None):
    """Minimal fake cloud. Records every URL it is asked for."""
    calls = calls if calls is not None else []
    payload = activate_payload or {
        "tenant_id": "tenant-1",
        "branch_id": "branch-1",
        "device_id": "device-1",
        "role": "owner",
        "branch_name": "TestShop",
    }

    def transport(method, url, headers, body, timeout):
        calls.append(url)
        if "/auth/v1/signup" in url:
            return 200, {
                "access_token": "access-token",
                "refresh_token": "refresh-token",
                "expires_in": 3600,
            }
        if "/rest/v1/rpc/activate_device" in url:
            return activate_status, payload
        if "/rest/v1/operations?select=seq" in url:
            return 200, []
        if "/rpc/push_operations" in url:
            op_ids = [item["op_id"] for item in (body or {}).get("p_operations", [])]
            return 200, {"accepted": op_ids, "duplicate": [], "failed": []}
        if "/rpc/pull_operations" in url:
            return 200, []
        return 200, {}

    return transport, calls


class SyncDbMixin:
    def make_db(self, folder):
        path = os.path.join(folder, "shop.db")
        db = sync_client._Db(path)
        db._conn.executescript(
            """
            CREATE TABLE op_intents (
                op_id TEXT PRIMARY KEY,
                seq INTEGER NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                result TEXT,
                status TEXT NOT NULL,
                sync_state TEXT,
                created_at TEXT NOT NULL,
                user_name TEXT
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
            """
        )
        db._conn.commit()
        return db

    def link(self, client):
        client.set_meta("tenant_id", "tenant-1")
        client.set_meta("branch_id", "branch-1")
        client.set_meta("device_id", "device-1")
        client.set_meta("role", "owner")
        client.set_meta("access_token", "access-token")
        client.set_meta("token_expires_at", "2999-01-01T00:00:00")


class IdentityAndLinkTests(SyncDbMixin, unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = self.make_db(self.folder.name)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def _link(self, client):
        self.link(client)

    def test_linked_device_never_calls_activate_device(self):
        transport, calls = _sync_transport()
        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)
        self._link(client)

        result = client.run_once()

        self.assertTrue(result["ok"])
        self.assertFalse(any("activate_device" in url for url in calls))
        self.assertFalse(any("/auth/v1/signup" in url for url in calls))
        self.assertEqual(client.meta("branch_id"), "branch-1")

    def test_correct_code_stores_identity_and_version(self):
        transport, calls = _sync_transport()
        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)

        result = client.activate("GOOD-CODE")

        self.assertEqual(result["branch_id"], "branch-1")
        self.assertEqual(client.meta("tenant_id"), "tenant-1")
        self.assertEqual(client.meta("branch_id"), "branch-1")
        self.assertEqual(client.meta("device_id"), "device-1")
        self.assertEqual(client.meta("role"), "owner")
        activation = next(url for url in calls if "activate_device" in url)
        self.assertTrue(activation)

    def test_activation_body_carries_desktop_label_and_app_version(self):
        seen = {}

        def transport(method, url, headers, body, timeout):
            if "/auth/v1/signup" in url:
                return 200, {"access_token": "token", "expires_in": 3600}
            if "activate_device" in url:
                seen.update(body or {})
                return 200, {
                    "tenant_id": "tenant-1",
                    "branch_id": "branch-1",
                    "device_id": "device-1",
                    "role": "owner",
                }
            return 200, {}

        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)
        client.activate("GOOD-CODE")

        self.assertEqual(seen.get("p_code"), "GOOD-CODE")
        self.assertEqual(seen.get("p_label"), "Desktop")
        self.assertEqual(seen.get("p_app_version"), sync_client.APP_VERSION)
        self.assertTrue(seen.get("p_fingerprint"))
        self.assertEqual(client.meta("device_fingerprint"), seen["p_fingerprint"])

    def test_wrong_code_is_clear_and_sync_keeps_running(self):
        transport, _ = _sync_transport(
            {"message": "invalid activation code"}, activate_status=422
        )
        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)

        with self.assertRaises(sync_client.AuthError) as caught:
            client.activate("WRONG-CODE")
        self.assertIn("invalid activation code", str(caught.exception))

        # The same client recovers with the right code; sync was not disabled.
        good_transport, calls = _sync_transport()
        client._transport = good_transport
        client.activate("GOOD-CODE")
        result = client.run_once()
        self.assertTrue(result["ok"])
        self.assertFalse(any("/auth/v1/signup" in url for url in calls))

    def test_missing_config_is_not_configured(self):
        # The project URL/key live only in data/sync_config.json (shipped by the
        # installer) — a missing file must never fall back to a built-in project.
        config = sync_client.load_config(
            self.db, path=os.path.join(self.folder.name, "missing.json")
        )
        self.assertEqual(config["project_url"], "")
        self.assertEqual(config["publishable_key"], "")
        self.assertFalse(
            sync_client.SyncClient(
                self.db, config=config, transport=lambda *a: (200, {})
            ).configured
        )

        placeholder_path = os.path.join(self.folder.name, "placeholders.json")
        with open(placeholder_path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "project_url": sync_client.PLACEHOLDER_URL,
                    "publishable_key": sync_client.PLACEHOLDER_KEY,
                },
                handle,
            )
        loaded = sync_client.load_config(self.db, path=placeholder_path)
        self.assertEqual(loaded["project_url"], "")
        self.assertEqual(loaded["publishable_key"], "")

    def test_external_config_file_drives_the_client(self):
        path = os.path.join(self.folder.name, "sync_config.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "enabled": True,
                    "project_url": "https://external.supabase.co",
                    "publishable_key": "sb_publishable_external",
                    "activation_code": "EXT-CODE",
                },
                handle,
            )
        config = sync_client.load_config(self.db, path=path)
        client = sync_client.SyncClient(
            self.db, config=config, transport=lambda *a: (200, {})
        )
        self.assertTrue(client.configured)
        self.assertEqual(client.config["project_url"], "https://external.supabase.co")
        self.assertEqual(client.config["publishable_key"], "sb_publishable_external")

    def test_failed_network_keeps_cursor(self):
        self._link(
            client := sync_client.SyncClient(
                self.db, config=CONFIG, transport=lambda *a: (200, {})
            )
        )
        self.db._conn.execute(
            "INSERT INTO op_intents(op_id, seq, kind, payload, status, sync_state, "
            "created_at) VALUES ('pending-1', 1, 'sale', '{}', 'applied', '', "
            "'2026-12-10T00:00:00')"
        )
        self.db._conn.execute(
            "INSERT INTO op_journal(op_id, seq, entity, entity_id, action, payload, "
            "created_at) VALUES ('pending-1', 1, 'sales', 1, 'insert', '{}', "
            "'2026-12-10T00:00:00')"
        )
        self.db._conn.commit()
        client.set_meta("pull_seq:branch-1", "5")

        def offline(method, url, headers, body, timeout):
            raise urllib.error.URLError("network down")

        client._transport = offline
        result = client.run_once()

        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "offline")
        self.assertEqual(client.meta("pull_seq:branch-1"), "5")

    def test_app_restart_stays_linked(self):
        transport, _ = _sync_transport()
        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)
        client.activate("GOOD-CODE")
        path = self.db.path
        self.db.close()

        fresh = sync_client._Db(path)
        try:
            calls = []

            def guarded(method, url, headers, body, timeout):
                calls.append(url)
                if "activate_device" in url:
                    raise AssertionError("restart must not activate again")
                if "/rest/v1/operations?select=seq" in url:
                    return 200, []
                if "/rpc/pull_operations" in url:
                    return 200, []
                return 200, {}

            restarted = sync_client.SyncClient(
                fresh, config=CONFIG, transport=guarded
            )
            self.assertTrue(restarted.activated)
            self.assertEqual(restarted.meta("branch_id"), "branch-1")
            self.assertTrue(restarted.run_once()["ok"])
            self.assertFalse(any("activate_device" in url for url in calls))
        finally:
            fresh.close()


class MobileMoneyTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(
            """
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL,
                display_name TEXT NOT NULL,
                role TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                is_deleted INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE shifts (
                id INTEGER PRIMARY KEY,
                cashbox_id INTEGER NOT NULL DEFAULT 1,
                user_id INTEGER NOT NULL,
                opened_at TEXT NOT NULL,
                closed_at TEXT,
                status TEXT NOT NULL,
                opening_cash REAL NOT NULL DEFAULT 0,
                expected_cash REAL NOT NULL DEFAULT 0
            );
            CREATE TABLE session_deposits (
                id INTEGER PRIMARY KEY,
                session_id INTEGER NOT NULL,
                customer_name TEXT NOT NULL,
                amount REAL NOT NULL,
                created_at TEXT NOT NULL,
                user_id INTEGER
            );
            CREATE TABLE cash_movements (
                id INTEGER PRIMARY KEY,
                shift_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                kind TEXT NOT NULL,
                amount REAL NOT NULL,
                reason TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE op_journal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                seq INTEGER NOT NULL,
                entity TEXT NOT NULL,
                entity_id INTEGER
            );
            CREATE TABLE op_intents (op_id TEXT PRIMARY KEY);
            """
        )
        self.connection.execute(
            "INSERT INTO users(id, username, display_name, role) "
            "VALUES (3, 'owner', 'Owner', 'owner')"
        )
        self.connection.commit()
        self.db = type("DB", (), {"_conn": self.connection})()

    def tearDown(self):
        self.connection.close()

    def _op(self, op_id, seq):
        return {
            "op_id": op_id,
            "seq": seq,
            "kind": "payment",
            "device_id": 99,
            "created_at": "2026-12-10T12:00:00Z",
        }

    def _payment(self, row_id=501, amount=25.0):
        return {
            "entity": "session_deposits",
            "entity_id": row_id,
            "action": "insert",
            "snapshot": {
                "id": row_id,
                "session_id": 77,
                "customer_name": "موبايل",
                "amount": amount,
                "created_at": "2026-12-10T12:00:00Z",
            },
        }

    def _open_shift(self, shift_id=9):
        self.connection.execute(
            "INSERT INTO shifts(id, user_id, opened_at, status) "
            "VALUES (?, 3, '2026-12-10T08:00:00', 'open')",
            (shift_id,),
        )
        self.connection.commit()

    def test_mobile_payment_with_open_shift_is_linked_and_attributed(self):
        self._open_shift()
        op = self._op("payment-1", 501)

        result = apply_batch(self.db, [op], {"payment-1": [self._payment()]}, "branch-1")

        self.assertTrue(result["ok"])
        self.assertEqual(result["cursor"], 501)
        self.assertEqual(result["results"][0]["status"], "applied")
        row = self.connection.execute(
            "SELECT user_id, amount FROM session_deposits WHERE id = 501"
        ).fetchone()
        self.assertEqual(tuple(row), (3, 25.0))
        stored = json.loads(
            self.connection.execute(
                "SELECT result FROM remote_ops WHERE op_id = 'payment-1'"
            ).fetchone()[0]
        )
        self.assertEqual(stored["attributed_user_id"], 3)
        self.assertEqual(stored["attributed_shift_id"], 9)

    def test_mobile_payment_without_shift_waits_then_applies(self):
        op = self._op("payment-wait", 502)
        changes = {"payment-wait": [self._payment(row_id=502)]}

        first = apply_batch(self.db, [op], changes, "branch-1")

        self.assertTrue(first["ok"])
        self.assertEqual(first["cursor"], 502)
        self.assertEqual(first["results"][0]["status"], "skipped")
        self.assertEqual(first["results"][0]["error"], "missing_open_shift")
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM session_deposits"
            ).fetchone()[0], 0
        )
        waiting = remote_apply.waiting_operations(self.db, "branch-1")
        self.assertEqual([item["op_id"] for item in waiting], ["payment-wait"])

        self._open_shift(shift_id=11)
        retried = remote_apply.retry_waiting(self.db, "branch-1")

        self.assertTrue(retried["ok"])
        self.assertEqual(retried["applied"], 1)
        row = self.connection.execute(
            "SELECT user_id FROM session_deposits WHERE id = 502"
        ).fetchone()
        self.assertEqual(row[0], 3)
        status = self.connection.execute(
            "SELECT status, error FROM remote_ops WHERE op_id = 'payment-wait'"
        ).fetchone()
        self.assertEqual(tuple(status), ("applied", None))
        stored = json.loads(
            self.connection.execute(
                "SELECT result FROM remote_ops WHERE op_id = 'payment-wait'"
            ).fetchone()[0]
        )
        self.assertEqual(stored["attributed_user_id"], 3)
        self.assertEqual(stored["attributed_shift_id"], 11)

    def test_mobile_expense_gets_shift_and_user(self):
        self._open_shift()
        operation = self._op("expense-1", 503)
        operation["kind"] = "expense_add"
        change = {
            "entity": "cash_movements",
            "entity_id": 601,
            "action": "insert",
            "snapshot": {
                "id": 601,
                "created_at": "2026-12-10T12:30:00Z",
                "kind": "out",
                "amount": 40.0,
                "reason": "موبايل",
            },
        }

        result = apply_batch(
            self.db, [operation], {"expense-1": [change]}, "branch-1"
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["results"][0]["status"], "applied")
        row = self.connection.execute(
            "SELECT shift_id, user_id, amount FROM cash_movements WHERE id = 601"
        ).fetchone()
        self.assertEqual(tuple(row), (9, 3, 40.0))

    def test_missing_required_column_is_skipped_and_cursor_advances(self):
        self._open_shift()
        operation = self._op("expense-broken", 504)
        operation["kind"] = "expense_add"
        change = {
            "entity": "cash_movements",
            "entity_id": 602,
            "action": "insert",
            "snapshot": {
                "id": 602,
                "created_at": "2026-12-10T12:40:00Z",
                "amount": 3.0,
            },
        }

        result = apply_batch(
            self.db, [operation], {"expense-broken": [change]}, "branch-1"
        )

        self.assertTrue(result["ok"])
        self.assertEqual(result["cursor"], 504)
        self.assertEqual(result["results"][0]["status"], "skipped")
        self.assertIn("missing required columns", result["results"][0]["error"])
        self.assertEqual(
            self.connection.execute(
                "SELECT COUNT(*) FROM cash_movements"
            ).fetchone()[0], 0
        )
        self.assertEqual(
            self.connection.execute(
                "SELECT status FROM remote_ops WHERE op_id = 'expense-broken'"
            ).fetchone()[0],
            "skipped",
        )


class _FakeHttpResponse:
    def __init__(self, status, body):
        self.status = status
        self._body = body.encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False


class EmptyPullTests(SyncDbMixin, unittest.TestCase):
    """HTTP 200 with an empty list is a successful pull, never an error."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.db = self.make_db(self.folder.name)

    def tearDown(self):
        self.db.close()
        self.folder.cleanup()

    def test_http_transport_keeps_empty_json_list(self):
        with mock.patch.object(
            sync_client.urllib.request, "urlopen",
            return_value=_FakeHttpResponse(200, "[]"),
        ):
            status, payload = sync_client.http_transport(
                "POST",
                "https://example.supabase.co/rest/v1/rpc/pull_operations",
                {}, {}, 10,
            )

        self.assertEqual(status, 200)
        self.assertEqual(payload, [])

    def test_empty_pull_is_success_updates_time_and_clears_error(self):
        client = sync_client.SyncClient(self.db, config=CONFIG)
        self.link(client)
        client.set_meta("last_error", "خطأ من محاولة قديمة")

        with mock.patch.object(
            sync_client.urllib.request, "urlopen",
            return_value=_FakeHttpResponse(200, "[]"),
        ):
            result = client.pull()

        self.assertTrue(result["ok"])
        self.assertEqual(result["received"], 0)
        self.assertEqual(client.meta("pull_seq:branch-1", "0"), "0")
        self.assertTrue(client.meta("last_pull_at"))
        self.assertEqual(client.meta("last_error"), "")
        self.assertEqual(client.status()["last_error"], "")

    def test_http_200_with_error_body_still_reports_error(self):
        def transport(method, url, headers, body, timeout):
            return 200, {"error": "pull failed upstream"}

        client = sync_client.SyncClient(self.db, config=CONFIG, transport=transport)
        self.link(client)

        with self.assertRaises(sync_client.SyncError):
            client.pull()


class OplogWakeTests(unittest.TestCase):
    def test_operation_wakes_sync_after_finish(self):
        from patch import oplog

        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        db = type("DB", (), {"_conn": connection})()
        try:
            oplog.ensure_schema(db, force=True)
            with mock.patch.object(oplog, "_wake_sync") as wake:
                with oplog.operation(db, "unit_test"):
                    pass
            wake.assert_called_once_with(db)
        finally:
            connection.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
