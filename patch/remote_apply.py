"""Apply remote SQLite row changes without touching the local operation journal."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Mapping
from datetime import datetime, timezone
from itertools import count

_SAVEPOINTS = count(1)
_INTERNAL_TABLES = {
    "op_context",
    "op_intents",
    "op_journal",
    "remote_ops",
    "remote_row_seq",
}
_STATUSES = {"applied", "own", "unsupported", "failed", "no_changes", "skipped"}
_BACKUP_PREFIX = "remote-apply-"
_BACKUP_LIMIT = 10
_CONFLICT_LIMIT = 1000
_FINANCIAL_TABLES = {
    "session_deposits", "cash_movements", "employee_product_withdrawals",
    "customer_credits",
}
_WAITING_SHIFT_ERROR = "missing_open_shift"
# إعدادات المكان اتجاهها واحد: ديسكتوب → سحابة → موبايل وويب. لو وصلت نسخة
# من السحابة للديسكتوب بنرفضها بدل ما نكتبها فوق بياناته.
_DESKTOP_ONLY_ENTITIES = {
    "devices",
    "users",
    "employee_permissions",
    "app_settings",
    "branch_settings",
    "roles",
}
_RETRYABLE_PREFIX = "retryable:"


class RemoteApplyError(RuntimeError):
    """Raised when a remote batch cannot safely be applied."""


class RetryableRemoteApplyError(RemoteApplyError):
    """Raised when required local source data may become available later."""


class MissingOpenShiftError(RemoteApplyError):
    """A mobile money row needs an open shift that does not exist yet."""

    def __init__(self, table: str, entity_id=None) -> None:
        super().__init__(_WAITING_SHIFT_ERROR)
        self.table = table
        self.entity_id = entity_id


def _connection(db) -> sqlite3.Connection:
    connection = getattr(db, "_conn", db)
    if not isinstance(connection, sqlite3.Connection):
        raise TypeError("db must be a sqlite3.Connection or expose ._conn")
    return connection


def _quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _savepoint(connection: sqlite3.Connection, prefix: str) -> str:
    name = f"remote_apply_{prefix}_{next(_SAVEPOINTS)}"
    connection.execute(f"SAVEPOINT {_quote_identifier(name)}")
    return name


def _rollback_savepoint(connection: sqlite3.Connection, name: str) -> None:
    quoted = _quote_identifier(name)
    connection.execute(f"ROLLBACK TO SAVEPOINT {quoted}")
    connection.execute(f"RELEASE SAVEPOINT {quoted}")


def _release_savepoint(connection: sqlite3.Connection, name: str) -> None:
    connection.execute(f"RELEASE SAVEPOINT {_quote_identifier(name)}")


def _table_name(connection: sqlite3.Connection, requested: str) -> str | None:
    row = connection.execute(
        "SELECT name FROM sqlite_master "
        "WHERE type = 'table' AND name = ? COLLATE NOCASE "
        "AND name NOT LIKE 'sqlite_%'",
        (requested,),
    ).fetchone()
    return None if row is None else str(row[0])


def _table_info(connection: sqlite3.Connection, table: str):
    return connection.execute(
        f"PRAGMA table_info({_quote_identifier(table)})"
    ).fetchall()


def _ensure_schema(connection: sqlite3.Connection) -> None:
    savepoint = _savepoint(connection, "schema")
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS remote_ops (
                op_id TEXT PRIMARY KEY,
                seq INTEGER NOT NULL,
                kind TEXT NOT NULL,
                branch TEXT NOT NULL,
                device_id INTEGER,
                status TEXT NOT NULL,
                changes TEXT NOT NULL DEFAULT '[]',
                result TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                applied_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS remote_row_seq (
                entity TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                op_id TEXT NOT NULL,
                PRIMARY KEY (entity, entity_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_conflicts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                detected_at TEXT NOT NULL,
                branch TEXT NOT NULL DEFAULT '',
                entity TEXT NOT NULL DEFAULT '',
                entity_id TEXT NOT NULL DEFAULT '',
                local_seq INTEGER,
                remote_seq INTEGER,
                op_id TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL DEFAULT '',
                reason TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT ''
            )
            """
        )

        journal = _table_name(connection, "op_journal")
        if journal is None:
            raise RemoteApplyError("op_journal is missing; initialize oplog first")
        columns = {str(row[1]).casefold(): str(row[1]) for row in _table_info(connection, journal)}
        required = ("entity", "entity_id", "seq")
        if any(name not in columns for name in required):
            raise RemoteApplyError(
                "op_journal must contain entity, entity_id, and seq columns"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS ix_op_journal_entity "
            f"ON {_quote_identifier(journal)} "
            f"({_quote_identifier(columns['entity'])}, "
            f"{_quote_identifier(columns['entity_id'])}, "
            f"{_quote_identifier(columns['seq'])})"
        )
        _release_savepoint(connection, savepoint)
    except Exception:
        _rollback_savepoint(connection, savepoint)
        raise


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _journal_count(connection: sqlite3.Connection) -> int:
    journal = _table_name(connection, "op_journal")
    if journal is None:
        return 0
    return int(connection.execute(
        f"SELECT COUNT(*) FROM {_quote_identifier(journal)}"
    ).fetchone()[0])


def backup_before_apply(db) -> str | None:
    """Create and verify an online SQLite backup before applying cloud rows."""
    connection = _connection(db)
    path = getattr(db, "path", None)
    if not path:
        row = connection.execute("PRAGMA database_list").fetchone()
        path = row[2] if row is not None else None
    if not path or str(path) == ":memory:":
        return None

    database_path = os.path.abspath(str(path))
    backup_dir = os.path.join(os.path.dirname(database_path), "backups")
    os.makedirs(backup_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_path = os.path.join(backup_dir, f"{_BACKUP_PREFIX}{stamp}.db")
    destination = sqlite3.connect(backup_path, timeout=30)
    try:
        connection.backup(destination)
        integrity = destination.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or integrity[0] != "ok":
            detail = integrity[0] if integrity else "no result"
            raise RemoteApplyError(f"backup integrity check failed: {detail}")
    except Exception:
        destination.close()
        try:
            os.remove(backup_path)
        except OSError:
            pass
        raise
    else:
        destination.close()

    backups = sorted(
        (
            os.path.join(backup_dir, name)
            for name in os.listdir(backup_dir)
            if name.startswith(_BACKUP_PREFIX) and name.endswith(".db")
        ),
        key=os.path.getmtime,
    )
    for old_path in backups[:-_BACKUP_LIMIT]:
        os.remove(old_path)
    return backup_path


def restore_latest_backup(db) -> str:
    """Restore the newest verified remote-apply backup into the open database."""
    connection = _connection(db)
    if connection.in_transaction:
        raise RemoteApplyError("database has an active transaction; cannot restore safely")
    path = getattr(db, "path", None)
    if not path:
        row = connection.execute("PRAGMA database_list").fetchone()
        path = row[2] if row is not None else None
    if not path or str(path) == ":memory:":
        raise RemoteApplyError("database path is unavailable; cannot restore a backup")

    backup_dir = os.path.join(os.path.dirname(os.path.abspath(str(path))), "backups")
    if not os.path.isdir(backup_dir):
        raise RemoteApplyError("no remote-apply backup is available")
    backups = sorted(
        (
            os.path.join(backup_dir, name)
            for name in os.listdir(backup_dir)
            if name.startswith(_BACKUP_PREFIX) and name.endswith(".db")
        ),
        key=os.path.getmtime,
    )
    if not backups:
        raise RemoteApplyError("no remote-apply backup is available")

    backup_path = backups[-1]
    source = sqlite3.connect(backup_path, timeout=30)
    try:
        integrity = source.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or integrity[0] != "ok":
            detail = integrity[0] if integrity else "no result"
            raise RemoteApplyError(f"backup integrity check failed: {detail}")
        source.backup(connection)
        connection.commit()
    finally:
        source.close()
    return backup_path


def _active_context(connection: sqlite3.Connection) -> bool:
    context = _table_name(connection, "op_context")
    if context is None:
        return False
    return connection.execute(
        f"SELECT 1 FROM {_quote_identifier(context)} LIMIT 1"
    ).fetchone() is not None


def _has_intent(connection: sqlite3.Connection, op_id: str) -> bool:
    intents = _table_name(connection, "op_intents")
    if intents is None:
        return False
    return connection.execute(
        f"SELECT 1 FROM {_quote_identifier(intents)} "
        f"WHERE {_quote_identifier('op_id')} = ? LIMIT 1",
        (op_id,),
    ).fetchone() is not None


def _local_device_id(connection: sqlite3.Connection) -> str | None:
    meta = _table_name(connection, "sync_meta")
    if meta is None:
        return None
    row = connection.execute(
        f"SELECT value FROM {_quote_identifier(meta)} WHERE key = ?",
        ("device_id",),
    ).fetchone()
    return None if row is None or row[0] is None else str(row[0])


def _is_our_device(connection: sqlite3.Connection, operation: Mapping) -> bool:
    remote_device_id = operation.get("device_id")
    local_device_id = _local_device_id(connection)
    return (
        remote_device_id is not None
        and local_device_id is not None
        and str(remote_device_id) == local_device_id
    )


def _existing_remote_status(connection: sqlite3.Connection, op_id: str) -> str | None:
    row = connection.execute(
        "SELECT status FROM remote_ops WHERE op_id = ?", (op_id,)
    ).fetchone()
    return None if row is None else str(row[0])


def _existing_remote_is_retryable(connection: sqlite3.Connection, op_id: str) -> bool:
    row = connection.execute(
        "SELECT status, error FROM remote_ops WHERE op_id = ?", (op_id,)
    ).fetchone()
    if row is None:
        return False
    status = str(row[0])
    error = str(row[1] or "")
    return status in {"failed", "unsupported"} or (
        status == "skipped"
        and (
            error == _WAITING_SHIFT_ERROR
            or error.startswith(_RETRYABLE_PREFIX)
            or "batch rolled back because another operation failed" in error
        )
    )


def _record_remote_op(
    connection: sqlite3.Connection,
    operation: Mapping,
    branch: str,
    status: str,
    changes,
    result,
    error: str | None,
) -> None:
    if status not in _STATUSES:
        raise ValueError(f"invalid remote operation status: {status}")
    applied_at = _now() if status == "applied" else None
    op_id = str(operation["op_id"])
    values = (
        int(operation["seq"]),
        str(operation.get("kind") or "unknown"),
        branch,
        operation.get("device_id"),
        status,
        _json(changes),
        None if result is None else _json(result),
        error,
        str(operation.get("created_at") or _now()),
        applied_at,
    )
    existing = connection.execute(
        "SELECT 1 FROM remote_ops WHERE op_id = ?", (op_id,)
    ).fetchone()
    if existing is not None:
        connection.execute(
            """
            UPDATE remote_ops
            SET seq = ?, kind = ?, branch = ?, device_id = ?, status = ?,
                changes = ?, result = ?, error = ?, created_at = ?, applied_at = ?
            WHERE op_id = ?
            """,
            values + (op_id,),
        )
    else:
        connection.execute(
            """
            INSERT INTO remote_ops(
                op_id, seq, kind, branch, device_id, status, changes, result, error,
                created_at, applied_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (op_id,) + values,
        )


def _local_branch(connection: sqlite3.Connection) -> str:
    meta = _table_name(connection, "sync_meta")
    if meta is None:
        return ""
    row = connection.execute(
        f"SELECT value FROM {_quote_identifier(meta)} WHERE key = ?",
        ("branch_id",),
    ).fetchone()
    return "" if row is None or row[0] is None else str(row[0])


def _record_conflict(
    connection: sqlite3.Connection,
    reason: str,
    entity: str = "",
    entity_id: str = "",
    local_seq: int | None = None,
    remote_seq: int | None = None,
    op_id: str = "",
    kind: str = "",
    detail: str = "",
) -> None:
    connection.execute(
        """
        INSERT INTO sync_conflicts(
            detected_at, branch, entity, entity_id, local_seq, remote_seq,
            op_id, kind, reason, detail
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _now(), _local_branch(connection), str(entity), str(entity_id),
            None if local_seq is None else int(local_seq),
            None if remote_seq is None else int(remote_seq),
            str(op_id), str(kind), str(reason), str(detail)[:1000],
        ),
    )
    total = int(connection.execute("SELECT COUNT(*) FROM sync_conflicts").fetchone()[0])
    if total > _CONFLICT_LIMIT:
        cutoff = connection.execute(
            "SELECT id FROM sync_conflicts ORDER BY id DESC LIMIT 1 OFFSET ?",
            (_CONFLICT_LIMIT,),
        ).fetchone()
        if cutoff is not None:
            connection.execute(
                "DELETE FROM sync_conflicts WHERE id <= ?", (int(cutoff[0]),)
            )


def record_conflict(db, reason: str, **fields) -> bool:
    """تسجيل تعارض من خارج دورة تطبيق العمليات (رفع/إعادة ترتيب)."""
    connection = _connection(db)
    try:
        _ensure_schema(connection)
        _record_conflict(connection, reason, **fields)
        if connection.in_transaction:
            connection.commit()
        return True
    except Exception:
        return False


def conflicts(db, branch: str | None = None, limit: int = 20) -> list[dict]:
    """آخر التعارضات المسجلة، الأحدث أولًا."""
    connection = _connection(db)
    try:
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'sync_conflicts'"
        ).fetchone()
        if exists is None:
            return []
        where = ""
        params: list = []
        if branch:
            where = "WHERE branch = ?"
            params.append(str(branch))
        params.append(max(1, int(limit)))
        rows = connection.execute(
            "SELECT detected_at, branch, entity, entity_id, local_seq, remote_seq, "
            f"op_id, kind, reason, detail FROM sync_conflicts {where} "
            "ORDER BY id DESC LIMIT ?",
            tuple(params),
        ).fetchall()
        return [
            {
                "detected_at": str(row[0]),
                "branch": str(row[1]),
                "entity": str(row[2]),
                "entity_id": str(row[3]),
                "local_seq": row[4],
                "remote_seq": row[5],
                "op_id": str(row[6]),
                "kind": str(row[7]),
                "reason": str(row[8]),
                "detail": str(row[9]),
            }
            for row in rows
        ]
    except Exception:
        return []


def _remote_row_sequence(
    connection: sqlite3.Connection, entity: str, entity_id: str
) -> int | None:
    row = connection.execute(
        "SELECT seq FROM remote_row_seq WHERE entity = ? AND entity_id = ?",
        (entity, entity_id),
    ).fetchone()
    return None if row is None else int(row[0])


def _store_remote_row_sequence(
    connection: sqlite3.Connection, entity: str, entity_id: str, seq: int, op_id: str
) -> None:
    connection.execute(
        """
        INSERT INTO remote_row_seq(entity, entity_id, seq, op_id)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(entity, entity_id) DO UPDATE SET
            seq = excluded.seq,
            op_id = excluded.op_id
        WHERE excluded.seq >= remote_row_seq.seq
        """,
        (entity, entity_id, seq, op_id),
    )


def _newer_local_sequence(
    connection: sqlite3.Connection, entity: str, entity_id
) -> int | None:
    journal = _table_name(connection, "op_journal")
    if journal is None:
        return None
    columns = {
        str(row[1]).casefold(): str(row[1]) for row in _table_info(connection, journal)
    }
    if not all(name in columns for name in ("entity", "entity_id", "seq")):
        return None
    row = connection.execute(
        f"SELECT MAX({_quote_identifier(columns['seq'])}) "
        f"FROM {_quote_identifier(journal)} "
        f"WHERE {_quote_identifier(columns['entity'])} = ? "
        f"AND {_quote_identifier(columns['entity_id'])} = ?",
        (entity, entity_id),
    ).fetchone()
    return None if row is None or row[0] is None else int(row[0])


def _open_shift(connection: sqlite3.Connection) -> dict | None:
    """Latest open shift for this branch, or None when the shift table is absent."""
    table = _table_name(connection, "shifts")
    if table is None:
        return None
    columns = {
        str(row[1]).casefold(): str(row[1]) for row in _table_info(connection, table)
    }
    id_column = columns.get("id")
    if id_column is None:
        return None
    quoted_table = _quote_identifier(table)
    status_column = columns.get("status")
    closed_column = columns.get("closed_at")
    if status_column is not None:
        condition = (
            f"LOWER(COALESCE({_quote_identifier(status_column)}, '')) = 'open'"
        )
    elif closed_column is not None:
        condition = f"{_quote_identifier(closed_column)} IS NULL"
    else:
        return None
    ordering = ""
    opened_column = columns.get("opened_at")
    if opened_column is not None:
        ordering = f"{_quote_identifier(opened_column)} DESC, "
    row = connection.execute(
        f"SELECT {_quote_identifier(id_column)} FROM {quoted_table} "
        f"WHERE {condition} "
        f"ORDER BY {ordering}{_quote_identifier(id_column)} DESC LIMIT 1"
    ).fetchone()
    return None if row is None else {"id": row[0]}


def _default_user_id(connection: sqlite3.Connection):
    """Prefer an active owner; fall back to any active user of this branch."""
    table = _table_name(connection, "users")
    if table is None:
        return None
    columns = {
        str(row[1]).casefold(): str(row[1]) for row in _table_info(connection, table)
    }
    id_column = columns.get("id")
    if id_column is None:
        return None
    quoted_table = _quote_identifier(table)
    quoted_id = _quote_identifier(id_column)
    base = []
    if "is_deleted" in columns:
        base.append(f"COALESCE({_quote_identifier(columns['is_deleted'])}, 0) = 0")
    if "is_active" in columns:
        base.append(f"COALESCE({_quote_identifier(columns['is_active'])}, 1) = 1")
    owner = None
    if "role" in columns:
        owner = (
            f"LOWER(COALESCE({_quote_identifier(columns['role'])}, '')) = 'owner'"
        )
    for extra in (owner, None):
        conditions = list(base)
        if extra is not None:
            conditions.append(extra)
        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        row = connection.execute(
            f"SELECT {quoted_id} FROM {quoted_table}{where} "
            f"ORDER BY {quoted_id} LIMIT 1"
        ).fetchone()
        if row is not None and row[0] is not None:
            return row[0]
    return None


def _attribute_insert(
    connection: sqlite3.Connection,
    table: str,
    columns: Mapping,
    values: dict,
    required: set[str],
) -> dict:
    """Fill shift_id/user_id for money rows that arrive without them."""
    key = table.casefold()
    financial = key in _FINANCIAL_TABLES
    shift_column = columns.get("shift_id")
    user_column = columns.get("user_id")
    attribution = {}

    has_shift = (
        shift_column is not None
        and shift_column in values
        and values[shift_column] is not None
    )
    shift_required = (financial and not has_shift) or (
        shift_column is not None
        and not has_shift
        and shift_column in required
    )
    if shift_required:
        shift = _open_shift(connection)
        if shift is None:
            raise MissingOpenShiftError(table, values.get("id"))
        if shift_column is not None and not has_shift:
            values[shift_column] = shift["id"]
        attribution["attributed_shift_id"] = shift["id"]
    elif has_shift:
        attribution["attributed_shift_id"] = values[shift_column]
    elif shift_column is not None and shift_column not in values:
        shift = _open_shift(connection)
        if shift is not None:
            values[shift_column] = shift["id"]
            attribution["attributed_shift_id"] = shift["id"]

    has_user = (
        user_column is not None
        and user_column in values
        and values[user_column] is not None
    )
    user_required = (financial and not has_user) or (
        user_column is not None
        and not has_user
        and user_column in required
    )
    if user_required:
        user_id = _default_user_id(connection)
        if user_id is None:
            raise RemoteApplyError(
                f"{table} insert needs a default user but no active user exists"
            )
        if user_column is not None and not has_user:
            values[user_column] = user_id
        attribution["attributed_user_id"] = user_id
    elif has_user:
        attribution["attributed_user_id"] = values[user_column]
    elif user_column is not None and user_column not in values:
        user_id = _default_user_id(connection)
        if user_id is not None:
            values[user_column] = user_id
            attribution["attributed_user_id"] = user_id

    return attribution


_BRANCH_SETTINGS_ENTITY = "branch_settings"


def _apply_branch_settings(
    connection: sqlite3.Connection, change: Mapping, seq: int
) -> dict:
    """إعداد مشترك زي موقع الفرع: بيتحفظ في sync_meta مش في جدول بيانات."""
    raw_values = change.get("snapshot")
    if not isinstance(raw_values, Mapping):
        raw_values = change.get("payload")
    if not isinstance(raw_values, Mapping):
        raw_values = {}
    location = str(raw_values.get("location") or "").strip()[:60]
    entity_id = str(change.get("entity_id") or raw_values.get("id") or "")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS sync_meta (key TEXT PRIMARY KEY, value TEXT)"
    )
    row = connection.execute(
        "SELECT value FROM sync_meta WHERE key = 'branch_location_seq'"
    ).fetchone()
    try:
        stored = int(row[0] or 0) if row else 0
    except (TypeError, ValueError):
        stored = 0
    if stored >= seq:
        return {
            "status": "no_changes",
            "entity": _BRANCH_SETTINGS_ENTITY,
            "entity_id": entity_id,
            "reason": "newer branch location already applied",
        }
    connection.execute(
        "INSERT INTO sync_meta(key, value) VALUES('branch_location', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (location,),
    )
    connection.execute(
        "INSERT INTO sync_meta(key, value) VALUES('branch_location_seq', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (str(int(seq)),),
    )
    return {
        "status": "applied",
        "entity": _BRANCH_SETTINGS_ENTITY,
        "entity_id": entity_id,
        "location": location,
    }


def _apply_change(
    connection: sqlite3.Connection,
    change: Mapping,
    seq: int,
    op_id: str,
    kind: str | None = None,
    created_at: str | None = None,
) -> dict:
    requested_entity = change.get("entity")
    if not isinstance(requested_entity, str) or not requested_entity:
        raise RemoteApplyError("change is missing a valid entity name")

    if requested_entity.casefold() in _DESKTOP_ONLY_ENTITIES:
        return {
            "status": "unsupported",
            "entity": requested_entity,
            "reason": "configuration flows desktop -> cloud only",
            "skipped_columns": [],
        }

    if requested_entity.casefold() == _BRANCH_SETTINGS_ENTITY:
        return _apply_branch_settings(connection, change, seq)

    table = _table_name(connection, requested_entity)
    if table is None:
        return {
            "status": "unsupported",
            "entity": requested_entity,
            "reason": "table does not exist locally",
            "skipped_columns": [],
        }
    if table.casefold() in _INTERNAL_TABLES:
        return {
            "status": "unsupported",
            "entity": table,
            "reason": "internal synchronization tables cannot be changed remotely",
            "skipped_columns": [],
        }

    info = _table_info(connection, table)
    column_names = [str(row[1]) for row in info]
    columns = {name.casefold(): name for name in column_names}
    id_column = columns.get("id")
    if id_column is None:
        return {
            "status": "unsupported",
            "entity": table,
            "reason": "table has no id column",
            "skipped_columns": [],
        }

    action = str(change.get("action") or "").casefold()
    if action not in {"insert", "update", "delete"}:
        return {
            "status": "unsupported",
            "entity": table,
            "reason": "unsupported action",
            "skipped_columns": [],
        }

    raw_values = change.get("snapshot")
    if raw_values is None:
        raw_values = change.get("payload")
    if raw_values is None:
        raw_values = {}
    if not isinstance(raw_values, Mapping):
        raise RemoteApplyError(f"{table} change payload must be an object")

    entity_id = change.get("entity_id")
    payload_id = raw_values.get(id_column, raw_values.get("id"))
    if entity_id is None:
        entity_id = payload_id
    if entity_id is None:
        raise RemoteApplyError(f"{table} {action} change is missing entity_id")
    if payload_id is not None and str(payload_id) != str(entity_id):
        raise RemoteApplyError(
            f"{table} change entity_id does not match the payload id"
        )

    values = {}
    skipped_columns = []
    for key, value in raw_values.items():
        if not isinstance(key, str):
            skipped_columns.append(str(key))
            continue
        actual = columns.get(key.casefold())
        if actual is None:
            skipped_columns.append(key)
        else:
            values[actual] = value
    values[id_column] = entity_id

    local_seq = _newer_local_sequence(connection, table, entity_id)
    if local_seq is not None and local_seq > seq:
        try:
            _record_conflict(
                connection,
                "newer local journal sequence",
                entity=table,
                entity_id=str(entity_id),
                local_seq=local_seq,
                remote_seq=int(seq),
                op_id=op_id,
                kind=str(kind or ""),
                detail=f"remote change skipped; local seq {local_seq} > remote seq {seq}",
            )
        except sqlite3.Error:
            pass
        return {
            "status": "no_changes",
            "entity": table,
            "entity_id": str(entity_id),
            "reason": "newer local journal sequence",
            "local_seq": local_seq,
            "skipped_columns": skipped_columns,
        }

    remote_seq = _remote_row_sequence(connection, table, str(entity_id))
    if remote_seq is not None and remote_seq > seq:
        return {
            "status": "no_changes",
            "entity": table,
            "entity_id": str(entity_id),
            "reason": "newer remote row sequence",
            "remote_seq": remote_seq,
            "skipped_columns": skipped_columns,
        }

    quoted_table = _quote_identifier(table)
    quoted_id = _quote_identifier(id_column)
    existing = connection.execute(
        f"SELECT * FROM {quoted_table} WHERE {quoted_id} = ?", (entity_id,)
    ).fetchone()

    if action == "delete":
        if existing is None:
            _store_remote_row_sequence(connection, table, str(entity_id), seq, op_id)
            return {
                "status": "no_changes",
                "entity": table,
                "entity_id": str(entity_id),
                "reason": "row already absent",
                "skipped_columns": skipped_columns,
            }
        connection.execute(
            f"DELETE FROM {quoted_table} WHERE {quoted_id} = ?", (entity_id,)
        )
        _store_remote_row_sequence(connection, table, str(entity_id), seq, op_id)
        return {
            "status": "applied",
            "entity": table,
            "entity_id": str(entity_id),
            "action": action,
            "skipped_columns": skipped_columns,
        }

    if action == "insert":
        required = {
            str(row[1])
            for row in info
            if bool(row[3]) and row[4] is None
        }
        attribution = _attribute_insert(connection, table, columns, values, required)
        derived = {}
        missing_session_values = []
        if table.casefold() == "sessions":
            session_columns = {
                name.casefold(): name for name in column_names
            }
            if "hourly_rate" in session_columns and session_columns["hourly_rate"] not in values:
                device_id = values.get(session_columns.get("device_id", "device_id"))
                if device_id is None:
                    raise RemoteApplyError(
                        f"sessions insert for operation {op_id} is missing device_id; "
                        "cannot derive hourly_rate"
                    )
                devices_table = _table_name(connection, "devices")
                if devices_table is None:
                    raise RetryableRemoteApplyError(
                        f"sessions insert for operation {op_id} cannot derive hourly_rate: "
                        "local devices table is missing"
                    )
                device_columns = {
                    str(row[1]).casefold(): str(row[1])
                    for row in _table_info(connection, devices_table)
                }
                device_pk = device_columns.get("id")
                device_rate = device_columns.get("hourly_rate")
                if device_pk is None or device_rate is None:
                    raise RetryableRemoteApplyError(
                        f"sessions insert for operation {op_id} cannot derive hourly_rate: "
                        "devices.id or devices.hourly_rate is missing"
                    )
                device_row = connection.execute(
                    f"SELECT {_quote_identifier(device_rate)} "
                    f"FROM {_quote_identifier(devices_table)} "
                    f"WHERE {_quote_identifier(device_pk)} = ?",
                    (device_id,),
                ).fetchone()
                if device_row is None or device_row[0] is None:
                    raise RetryableRemoteApplyError(
                        f"sessions insert for operation {op_id} cannot derive hourly_rate: "
                        f"device {device_id} is not available locally"
                    )
                values[session_columns["hourly_rate"]] = device_row[0]
                derived["hourly_rate"] = device_row[0]

            started_at_column = session_columns.get("started_at")
            if started_at_column is not None and started_at_column not in values:
                if not created_at:
                    raise RemoteApplyError(
                        f"sessions insert for operation {op_id} cannot derive started_at: "
                        "operation created_at is missing"
                    )
                values[started_at_column] = created_at
                derived["started_at"] = created_at

            status_column = session_columns.get("status")
            if status_column is not None and status_column not in values:
                status_by_kind = {
                    "session_open": "open",
                    "session_close": "ended",
                }
                derived_status = status_by_kind.get(str(kind or "").casefold())
                if derived_status is not None:
                    values[status_column] = derived_status
                    derived["status"] = derived_status

            for field in ("charge", "ended_at"):
                column = session_columns.get(field)
                if column is not None and column not in values:
                    values[column] = None
                    missing_session_values.append(field)

        required_missing = [
            str(row[1])
            for row in info
            if bool(row[3])
            and row[4] is None
            and str(row[1]) not in values
        ]
        if required_missing:
            raise RemoteApplyError(
                f"{table} insert for operation {op_id} is missing required columns: "
                + ", ".join(required_missing)
            )
        if existing is not None:
            current = dict(zip(column_names, existing))
            if all(current.get(name) == value for name, value in values.items()):
                _store_remote_row_sequence(connection, table, str(entity_id), seq, op_id)
                result = {
                    "status": "no_changes",
                    "entity": table,
                    "entity_id": str(entity_id),
                    "reason": "row already matches",
                    "skipped_columns": skipped_columns,
                }
                result.update(attribution)
                return result
            raise RemoteApplyError(f"{table} insert would replace existing id {entity_id}")
        ordered_values = [(name, values[name]) for name in column_names if name in values]
        names_sql = ", ".join(_quote_identifier(name) for name, _ in ordered_values)
        placeholders = ", ".join("?" for _ in ordered_values)
        connection.execute(
            f"INSERT INTO {quoted_table} ({names_sql}) VALUES ({placeholders})",
            tuple(value for _, value in ordered_values),
        )
        _store_remote_row_sequence(connection, table, str(entity_id), seq, op_id)
        result = {
            "status": "applied",
            "entity": table,
            "entity_id": str(entity_id),
            "action": action,
            "skipped_columns": skipped_columns,
        }
        if derived:
            result["derived"] = derived
        if missing_session_values:
            result["missing"] = missing_session_values
        result.update(attribution)
        return result

    if existing is None:
        return {
            "status": "no_changes",
            "entity": table,
            "entity_id": str(entity_id),
            "reason": "row does not exist for update",
            "skipped_columns": skipped_columns,
        }

    update_values = {name: value for name, value in values.items() if name != id_column}
    current = dict(zip(column_names, existing))
    update_values = {
        name: value for name, value in update_values.items()
        if current.get(name) != value
    }
    if not update_values:
        return {
            "status": "no_changes",
            "entity": table,
            "entity_id": str(entity_id),
            "reason": "row already matches",
            "skipped_columns": skipped_columns,
        }
    ordered_values = [(name, update_values[name]) for name in column_names if name in update_values]
    assignments = ", ".join(
        f"{_quote_identifier(name)} = ?" for name, _ in ordered_values
    )
    connection.execute(
        f"UPDATE {quoted_table} SET {assignments} WHERE {quoted_id} = ?",
        tuple(value for _, value in ordered_values) + (entity_id,),
    )
    _store_remote_row_sequence(connection, table, str(entity_id), seq, op_id)
    return {
        "status": "applied",
        "entity": table,
        "entity_id": str(entity_id),
        "action": action,
        "skipped_columns": skipped_columns,
    }


def apply_change(db, change, seq: int, op_id: str) -> dict:
    """Apply one change and return its status and skipped-column details."""
    connection = _connection(db)
    _ensure_schema(connection)
    if _active_context(connection):
        raise RemoteApplyError("a local operation is in progress (op_context is not empty)")
    if not isinstance(change, Mapping):
        raise RemoteApplyError("change must be an object")
    before = _journal_count(connection)
    savepoint = _savepoint(connection, "change")
    try:
        result = _apply_change(connection, change, int(seq), str(op_id))
        if _journal_count(connection) != before:
            raise RemoteApplyError("op_journal changed while applying a remote change")
        _release_savepoint(connection, savepoint)
        return result
    except Exception:
        _rollback_savepoint(connection, savepoint)
        raise


def _operation_result(operation, status: str, result=None, error=None, **extra) -> dict:
    item = {
        "op_id": str(operation.get("op_id", "")),
        "seq": int(operation.get("seq", 0)),
        "status": status,
        "result": result,
        "error": error,
    }
    item.update(extra)
    return item


def _stored_remote_result(result):
    if not isinstance(result, list):
        return result
    derived = {}
    missing = []
    attributed_user = None
    attributed_shift = None
    for change_result in result:
        if not isinstance(change_result, Mapping):
            continue
        derived.update(change_result.get("derived") or {})
        missing.extend(change_result.get("missing") or [])
        if change_result.get("attributed_user_id") is not None:
            attributed_user = change_result["attributed_user_id"]
        if change_result.get("attributed_shift_id") is not None:
            attributed_shift = change_result["attributed_shift_id"]
    if not derived and attributed_user is None and attributed_shift is None:
        return result
    stored = {"changes": result}
    if derived:
        stored["derived"] = derived
    if missing:
        stored["missing"] = sorted(set(missing))
    if attributed_user is not None:
        stored["attributed_user_id"] = attributed_user
    if attributed_shift is not None:
        stored["attributed_shift_id"] = attributed_shift
    return stored


def _cursor(results) -> int:
    # Every operation is recorded with a terminal status, so the cursor always
    # passes it; only a structural batch failure keeps the cursor behind.
    return max((int(result["seq"]) for result in results), default=0)


def _waiting_rows(connection: sqlite3.Connection, branch=None, limit: int = 500):
    row = connection.execute(
        "SELECT 1 FROM sqlite_master "
        "WHERE type = 'table' AND name = 'remote_ops'"
    ).fetchone()
    if row is None:
        return []
    where = (
        "status = 'skipped' AND (error = ? OR error LIKE ?)"
    )
    params = [_WAITING_SHIFT_ERROR, _RETRYABLE_PREFIX + "%"]
    if branch:
        where += " AND branch = ?"
        params.append(branch)
    params.append(max(1, int(limit)))
    return connection.execute(
        "SELECT op_id, seq, kind, branch, device_id, error, changes, created_at "
        f"FROM remote_ops WHERE {where} ORDER BY seq DESC LIMIT ?",
        tuple(params),
    ).fetchall()


def waiting_operations(db, branch=None, limit: int = 50) -> list[dict]:
    """Rows kept for a later retry: no open shift yet, or temporary data gap."""
    connection = _connection(db)
    try:
        rows = _waiting_rows(connection, branch, limit)
    except Exception:
        return []
    items = []
    for row in rows:
        error = str(row[5] or "")
        items.append({
            "op_id": str(row[0]),
            "seq": int(row[1]),
            "kind": str(row[2]),
            "error": error,
            "reason": (
                _WAITING_SHIFT_ERROR
                if error == _WAITING_SHIFT_ERROR
                else "retryable"
            ),
            "created_at": str(row[7] or ""),
        })
    return items


def retry_waiting(db, branch=None) -> dict:
    """Apply operations that were parked for a missing shift or temporary gap."""
    connection = _connection(db)
    try:
        _ensure_schema(connection)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "retried": 0,
                "applied": 0, "still_waiting": 0, "failed": 0}
    if _active_context(connection):
        return {"ok": False, "error": "a local operation is in progress",
                "retried": 0, "applied": 0, "still_waiting": 0, "failed": 0}

    rows = _waiting_rows(connection, branch)
    summary = {"ok": True, "retried": 0, "applied": 0,
               "still_waiting": 0, "failed": 0}
    if not rows:
        return summary

    has_open_shift = _open_shift(connection) is not None
    journal_before = _journal_count(connection)
    for row in rows:
        op_id = str(row[0])
        seq = int(row[1])
        kind = str(row[2] or "")
        row_branch = str(row[3] or "")
        device_id = row[4]
        error = str(row[5] or "")
        created_at = str(row[7] or "")
        if error == _WAITING_SHIFT_ERROR and not has_open_shift:
            summary["still_waiting"] += 1
            continue
        try:
            changes = json.loads(row[6] or "[]")
        except Exception:  # noqa: BLE001 — malformed stored payload
            changes = None
        if not isinstance(changes, list) or not changes:
            _record_remote_op(
                connection,
                {"op_id": op_id, "seq": seq, "kind": kind,
                 "device_id": device_id, "created_at": created_at},
                row_branch, "skipped", [], None,
                "retry failed: stored changes are missing or invalid",
            )
            summary["failed"] += 1
            summary["retried"] += 1
            continue

        operation = {
            "op_id": op_id,
            "seq": seq,
            "kind": kind,
            "branch": row_branch,
            "device_id": device_id,
            "created_at": created_at,
        }
        savepoint = _savepoint(connection, "retry")
        change_results = []
        try:
            for change in changes:
                if not isinstance(change, Mapping):
                    raise RemoteApplyError("each change must be an object")
                change_results.append(_apply_change(
                    connection, change, seq, op_id, kind, created_at
                ))
            if _journal_count(connection) != journal_before:
                raise RemoteApplyError("op_journal changed while retrying")
            status = (
                "applied"
                if any(result["status"] == "applied" for result in change_results)
                else "no_changes"
            )
            _record_remote_op(
                connection, operation, row_branch, status, changes,
                _stored_remote_result(change_results), None,
            )
            _release_savepoint(connection, savepoint)
            summary["applied"] += 1
        except MissingOpenShiftError as exc:
            _rollback_savepoint(connection, savepoint)
            detail = [{
                "status": "skipped",
                "entity": exc.table,
                "entity_id": None if exc.entity_id is None else str(exc.entity_id),
                "reason": _WAITING_SHIFT_ERROR,
            }]
            _record_remote_op(
                connection, operation, row_branch, "skipped", changes, detail,
                _WAITING_SHIFT_ERROR,
            )
            summary["still_waiting"] += 1
        except RetryableRemoteApplyError as exc:
            _rollback_savepoint(connection, savepoint)
            _record_remote_op(
                connection, operation, row_branch, "skipped", changes,
                change_results, f"{_RETRYABLE_PREFIX} {type(exc).__name__}: {exc}",
            )
            summary["still_waiting"] += 1
        except Exception as exc:  # noqa: BLE001 — one row must not block others
            _rollback_savepoint(connection, savepoint)
            try:
                _record_remote_op(
                    connection, operation, row_branch, "skipped", changes,
                    change_results, f"{type(exc).__name__}: {exc}",
                )
            except Exception:  # noqa: BLE001
                pass
            summary["failed"] += 1
        summary["retried"] += 1
    return summary


def _persist_aborted_results(connection, planned, remaining, branch, failure) -> None:
    savepoint = _savepoint(connection, "abort_log")
    try:
        persisted = set()
        for item in planned:
            if not item["record"]:
                continue
            op_id = item["op_id"]
            if op_id in persisted:
                continue
            persisted.add(op_id)
            status = item["status"]
            error = item["error"]
            if item is failure:
                status = "failed"
                error = str(failure["error"])
            elif status in {"applied", "no_changes"}:
                status = "failed"
                error = "batch rolled back because another operation failed"
            _record_remote_op(
                connection,
                item["operation"],
                branch,
                status,
                item["changes"],
                item["result"],
                error,
            )

        for operation in remaining:
            op_id = str(operation["op_id"])
            if op_id in persisted or _existing_remote_status(connection, op_id) is not None:
                continue
            if _has_intent(connection, op_id) or _is_our_device(connection, operation):
                status, error = "own", None
                result = {"reason": "local operation or device"}
            else:
                status = "skipped"
                error = "batch rolled back before this operation was applied"
                result = None
            _record_remote_op(
                connection,
                operation,
                branch,
                status,
                [],
                result,
                error,
            )
        _release_savepoint(connection, savepoint)
    except Exception:
        _rollback_savepoint(connection, savepoint)
        raise


def apply_batch(db, operations, changes_by_op, branch: str) -> dict:
    """Apply an atomic batch; ``cursor`` stops before the first unsupported op."""
    connection = _connection(db)
    try:
        _ensure_schema(connection)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "cursor": 0, "results": []}

    if _active_context(connection):
        return {
            "ok": False,
            "error": "a local operation is in progress (op_context is not empty)",
            "cursor": 0,
            "results": [],
        }
    if not isinstance(changes_by_op, Mapping):
        return {
            "ok": False,
            "error": "changes_by_op must be a mapping keyed by op_id",
            "cursor": 0,
            "results": [],
        }

    normalized = []
    try:
        for operation in operations:
            if not isinstance(operation, Mapping):
                raise RemoteApplyError("each operation must be an object")
            op_id = str(operation.get("op_id") or "")
            if not op_id:
                raise RemoteApplyError("operation is missing op_id")
            seq = int(operation["seq"])
            normalized.append((seq, dict(operation, op_id=op_id)))
        normalized.sort(key=lambda item: item[0])
    except Exception as exc:
        return {"ok": False, "error": str(exc), "cursor": 0, "results": []}

    if normalized:
        try:
            backup_before_apply(db)
        except Exception as exc:
            return {
                "ok": False,
                "error": f"backup before remote apply failed: {type(exc).__name__}: {exc}",
                "cursor": 0,
                "results": [],
            }

    branch = str(branch or "")
    journal_before = _journal_count(connection)
    batch_savepoint = _savepoint(connection, "batch")
    planned = []
    failing_item = None
    try:
        for position, (seq, operation) in enumerate(normalized):
            op_id = operation["op_id"]
            changes = changes_by_op.get(op_id, [])
            if not isinstance(changes, (list, tuple)):
                raise RemoteApplyError(f"changes for {op_id} must be a list")
            item = {
                "operation": operation,
                "op_id": op_id,
                "seq": seq,
                "changes": list(changes),
                "result": None,
                "error": None,
                "status": "skipped",
                "record": False,
            }
            planned.append(item)

            operation_savepoint = _savepoint(connection, "operation")
            existing_status = _existing_remote_status(connection, op_id)
            if (
                existing_status is not None
                and not _existing_remote_is_retryable(connection, op_id)
            ):
                item["status"] = (
                    existing_status
                    if existing_status in {"unsupported", "failed"}
                    else "skipped"
                )
                item["result"] = {"already_recorded": True}
                _release_savepoint(connection, operation_savepoint)
                continue

            item["record"] = True
            own_by_intent = _has_intent(connection, op_id)
            own_by_device = _is_our_device(connection, operation)
            if own_by_intent or own_by_device:
                item["status"] = "own"
                reasons = []
                if own_by_intent:
                    reasons.append("op_id exists in op_intents")
                if own_by_device:
                    reasons.append("device_id matches local device")
                item["result"] = {"reason": "; ".join(reasons)}
                _record_remote_op(
                    connection, operation, branch, item["status"], changes,
                    item["result"], None,
                )
                _release_savepoint(connection, operation_savepoint)
                continue

            change_results = []
            try:
                unsupported = False
                for change in changes:
                    if not isinstance(change, Mapping):
                        raise RemoteApplyError("each change must be an object")
                    change_result = _apply_change(
                        connection,
                        change,
                        seq,
                        op_id,
                        str(operation.get("kind") or ""),
                        operation.get("created_at"),
                    )
                    change_results.append(change_result)
                    if change_result["status"] == "unsupported":
                        unsupported = True
                        break

                if unsupported:
                    connection.execute(
                        f"ROLLBACK TO SAVEPOINT {_quote_identifier(operation_savepoint)}"
                    )
                    item["status"] = "skipped"
                    item["result"] = change_results
                    item["error"] = "; ".join(
                        str(result.get("reason") or "unsupported change")
                        for result in change_results
                        if result.get("status") == "unsupported"
                    )
                    _record_remote_op(
                        connection, operation, branch, item["status"], changes,
                        item["result"], item["error"],
                    )
                else:
                    item["status"] = (
                        "applied"
                        if any(result["status"] == "applied" for result in change_results)
                        else "no_changes"
                    )
                    item["result"] = change_results
                    _record_remote_op(
                        connection, operation, branch, item["status"], changes,
                        _stored_remote_result(item["result"]), None,
                    )
                _release_savepoint(connection, operation_savepoint)
            except MissingOpenShiftError as exc:
                _rollback_savepoint(connection, operation_savepoint)
                item["status"] = "skipped"
                item["error"] = _WAITING_SHIFT_ERROR
                item["result"] = [{
                    "status": "skipped",
                    "entity": exc.table,
                    "entity_id": None if exc.entity_id is None else str(exc.entity_id),
                    "reason": _WAITING_SHIFT_ERROR,
                }]
                _record_remote_op(
                    connection, operation, branch, item["status"], changes,
                    item["result"], item["error"],
                )
            except RetryableRemoteApplyError as exc:
                _rollback_savepoint(connection, operation_savepoint)
                item["status"] = "skipped"
                item["error"] = f"{_RETRYABLE_PREFIX} {type(exc).__name__}: {exc}"
                item["result"] = change_results
                _record_remote_op(
                    connection, operation, branch, item["status"], changes,
                    item["result"], item["error"],
                )
            except (RemoteApplyError, sqlite3.IntegrityError, TypeError, ValueError) as exc:
                _rollback_savepoint(connection, operation_savepoint)
                item["status"] = "skipped"
                item["error"] = f"{type(exc).__name__}: {exc}"
                item["result"] = change_results
                _record_remote_op(
                    connection,
                    operation,
                    branch,
                    item["status"],
                    changes,
                    item["result"],
                    item["error"],
                )
            except Exception as exc:
                # One unexpected row must never freeze the whole sync cursor.
                _rollback_savepoint(connection, operation_savepoint)
                item["status"] = "skipped"
                item["error"] = f"{type(exc).__name__}: {exc}"
                item["result"] = change_results
                _record_remote_op(
                    connection, operation, branch, item["status"], changes,
                    item["result"], item["error"],
                )

        journal_after = _journal_count(connection)
        if journal_after != journal_before:
            failing_item = planned[-1] if planned else None
            if failing_item is not None:
                failing_item["status"] = "failed"
                failing_item["error"] = (
                    f"op_journal row count changed: {journal_before} -> {journal_after}"
                )
            raise RemoteApplyError(
                f"op_journal row count changed: {journal_before} -> {journal_after}"
            )
        _release_savepoint(connection, batch_savepoint)
        results = [
            _operation_result(
                item["operation"], item["status"], item["result"], item["error"]
            )
            for item in planned
        ]
        return {"ok": True, "cursor": _cursor(results), "results": results}
    except Exception as exc:
        _rollback_savepoint(connection, batch_savepoint)
        try:
            remaining = [operation for _, operation in normalized[len(planned):]]
            _persist_aborted_results(
                connection, planned, remaining, branch, failing_item
            )
        except Exception as persist_exc:
            return {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}; could not persist status: "
                f"{type(persist_exc).__name__}: {persist_exc}",
                "cursor": 0,
                "results": [],
            }
        results = []
        for item in planned:
            status = item["status"]
            error = item["error"]
            if item is not failing_item and status in {"applied", "no_changes"}:
                status = "skipped"
                error = "batch rolled back because another operation failed"
            results.append(
                _operation_result(
                    item["operation"], status, item["result"], error
                )
            )
        for _, operation in normalized[len(planned):]:
            is_own = _has_intent(connection, operation["op_id"]) or _is_our_device(
                connection, operation
            )
            status = "own" if is_own else "skipped"
            results.append(
                _operation_result(
                    operation,
                    status,
                    {"reason": "local operation or device"} if is_own else None,
                    None if status == "own" else "batch rolled back before this operation",
                )
            )
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "cursor": 0,
            "results": results,
        }
