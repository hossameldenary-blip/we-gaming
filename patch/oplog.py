# -*- coding: utf-8 -*-
"""سجل العمليات (append-only) — أساس المزامنة بين الديسكتوب والموبايل والسحابة.

ليه الطريقة دي
---------------
كل عملية بتلمس فلوس أو حجز ليها **نيّة** بتتكتب في ``op_intents`` قبل التنفيذ
(بحالة ``pending``)، وكل تغيير فعلي في الجداول المالية بيتكتب سطر في
``op_journal`` عن طريق **trigger** جوه نفس المعاملة بتاعة البرنامج:

* الـ trigger بيكتب في نفس معاملة التغيير، فإما الاتنين يتعملوا commit مع بعض
  أو مايتعملوش خالص. مفيش حالة «الفلوس اتغيرت والسجل لأ».
* كود البرنامج الأصلي بيعمل ``commit`` بنفسه جوه كل دالة، فمستحيل نلفّه في
  معاملة من بره. الـ trigger هو الطريقة الوحيدة اللي بتدخل جوه معاملته.
* لو البرنامج وقع بين التنفيذ وكتابة الحالة، الصف بيفضل ``pending``،
  و``recover_pending`` في أول تشغيل بيقرر من وجود سطور السجل: حصلت فعلًا
  فيعلّمها ``applied`` من غير ما يعيد التنفيذ، أو ما حصلتش فيعلّمها ``failed``.
* ``op_id`` مفتاح أساسي، و``apply_operation`` بيرجّع نفس النتيجة لو اتنادى
  تاني بنفس المعرّف. فإعادة الإرسال من الموبايل ما بتعملش فاتورة تانية.

الترتيب: ``seq`` رقم متزايد لكل (محل، فرع) — هو اللي السحابة هتقرا بيه
بترتيب، وبيتاخد جوه ``BEGIN IMMEDIATE`` فمستحيل يتكرر.
"""

from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime

MODULE_NAME = "oplog"
SCHEMA_VERSION = 1

# الجداول اللي بيتسجل عليها. أي جدول مش موجود في القاعدة بيتخطى.
JOURNAL_TABLES = (
    "sessions",
    "device_tabs",
    "device_tab_items",
    "table_tabs",
    "table_tab_items",
    "session_deposits",
    "sales",
    "products",
    "cash_movements",
    "shifts",
)

# الدوال اللي بتتلف في Database لو حبينا نفعّل التسجيل التلقائي.
MONEY_METHODS = (
    "start_session",
    "pause_session",
    "resume_session",
    "end_session",
    "add_device_tab_item",
    "remove_device_tab_item",
    "edit_device_tab_item",
    "add_session_deposit",
    "complete_sale",
    "open_shift",
    "close_shift",
)

SETTING_TENANT = "tenant_id"
SETTING_BRANCH = "branch_id"
DEFAULT_TENANT = "default"
DEFAULT_BRANCH = "main"
STATUS_PENDING = "pending"
STATUS_APPLIED = "applied"
STATUS_FAILED = "failed"

_migrated: set[int] = set()
_debug_db = None


def _log(*parts) -> None:
    if _debug_db is None:
        return
    sync_client = sys.modules.get("hossgaming.sync_client")
    if sync_client is None:
        return
    exc = next((part for part in reversed(parts) if isinstance(part, BaseException)), None)
    try:
        sync_client.log_debug(
            _debug_db,
            f"[{MODULE_NAME}] " + " ".join(str(part) for part in parts),
            exc,
        )
    except Exception:
        pass


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _new_op_id() -> str:
    raw = bytearray(os.urandom(16))
    raw[6] = (raw[6] & 0x0F) | 0x40
    raw[8] = (raw[8] & 0x3F) | 0x80
    value = raw.hex()
    return f"{value[:8]}-{value[8:12]}-{value[12:16]}-{value[16:20]}-{value[20:]}"


# --------------------------------------------------------------------------- #
# أدوات صغيرة
# --------------------------------------------------------------------------- #


def _quote(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _user_id(user):
    value = getattr(user, "id", None)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _user_name(user) -> str:
    return str(getattr(user, "display_name", "") or getattr(user, "username", "") or "")


def _active_user():
    premium = sys.modules.get("hossgaming.premium")
    return getattr(premium, "_active_user", None) if premium is not None else None


def _loads(text):
    try:
        return json.loads(text) if text else None
    except (TypeError, ValueError):
        return None


def _dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def _int_or_none(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _table_exists(db, name: str) -> bool:
    try:
        row = db._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (str(name),)
        ).fetchone()
    except Exception:
        return False
    return row is not None


def _columns(db, name: str) -> list[tuple[str, str]]:
    try:
        rows = db._conn.execute(f"PRAGMA table_info({_quote(name)})").fetchall()
    except Exception:
        return []
    return [(str(row[1]), str(row[2] or "")) for row in rows]


def _setting(db, key: str, default: str) -> str:
    try:
        row = db._conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
    except Exception:
        return default
    if row is None or row[0] in (None, ""):
        return default
    return str(row[0])


def tenant_of(db) -> str:
    return _setting(db, SETTING_TENANT, DEFAULT_TENANT)


def branch_of(db) -> str:
    return _setting(db, SETTING_BRANCH, DEFAULT_BRANCH)


# --------------------------------------------------------------------------- #
# الترحيل: الجداول + الـ triggers
# --------------------------------------------------------------------------- #


def _journal_trigger(table: str, columns: list[tuple[str, str]], event: str) -> str:
    action = {"INSERT": "insert", "UPDATE": "update", "DELETE": "delete"}[event]
    ref = "OLD" if event == "DELETE" else "NEW"
    names = [name for name, _kind in columns]
    entity_id = f"{ref}.id" if "id" in names else f"{ref}.rowid"
    pairs = ", ".join(f"'{name}', {ref}.{_quote(name)}" for name in names)
    return f"""
    CREATE TRIGGER IF NOT EXISTS op_journal_{table}_{action}
    AFTER {event} ON {_quote(table)}
    WHEN (SELECT op_id FROM op_context WHERE id = 1) IS NOT NULL
    BEGIN
        INSERT INTO op_journal(
            op_id, seq, tenant, branch, kind, entity, entity_id, action, payload, created_at
        )
        SELECT c.op_id,
               COALESCE((SELECT i.seq FROM op_intents i WHERE i.op_id = c.op_id), 0),
               c.tenant, c.branch, c.kind, '{table}', {entity_id}, '{action}',
               json_object({pairs}), strftime('%Y-%m-%dT%H:%M:%S', 'now', 'localtime')
        FROM op_context c WHERE c.id = 1;
    END
    """


def ensure_schema(db, force: bool = False) -> bool:
    """ينشئ جداول السجل والـ triggers. آمن لو اتنادى كل مرة."""
    global _debug_db
    _debug_db = db
    if not force and id(db) in _migrated:
        return False
    connection = db._conn
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS op_intents (
            op_id TEXT PRIMARY KEY,
            tenant TEXT NOT NULL,
            branch TEXT NOT NULL,
            seq INTEGER NOT NULL,
            kind TEXT NOT NULL,
            device_id INTEGER,
            user_id INTEGER,
            user_name TEXT,
            payload TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            result TEXT,
            error TEXT,
            created_at TEXT NOT NULL,
            applied_at TEXT,
            sync_state TEXT NOT NULL DEFAULT 'local'
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_op_intents_seq
            ON op_intents(tenant, branch, seq);
        CREATE INDEX IF NOT EXISTS ix_op_intents_status ON op_intents(status);

        CREATE TABLE IF NOT EXISTS op_journal (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            op_id TEXT NOT NULL,
            seq INTEGER NOT NULL,
            tenant TEXT NOT NULL,
            branch TEXT NOT NULL,
            kind TEXT NOT NULL,
            entity TEXT NOT NULL,
            entity_id INTEGER,
            action TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_op_journal_op ON op_journal(op_id);
        CREATE INDEX IF NOT EXISTS ix_op_journal_seq ON op_journal(branch, seq);

        CREATE TABLE IF NOT EXISTS op_context (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            op_id TEXT NOT NULL,
            tenant TEXT NOT NULL,
            branch TEXT NOT NULL,
            kind TEXT NOT NULL,
            started_at TEXT NOT NULL
        );

        CREATE TRIGGER IF NOT EXISTS op_journal_no_update
        BEFORE UPDATE ON op_journal
        BEGIN SELECT RAISE(ABORT, 'op_journal is append-only'); END;

        CREATE TRIGGER IF NOT EXISTS op_journal_no_delete
        BEFORE DELETE ON op_journal
        BEGIN SELECT RAISE(ABORT, 'op_journal is append-only'); END;

        CREATE TRIGGER IF NOT EXISTS op_intents_final_status
        BEFORE UPDATE OF status ON op_intents
        WHEN OLD.status <> 'pending' AND NEW.status <> OLD.status
        BEGIN SELECT RAISE(ABORT, 'op status is final'); END;

        CREATE TRIGGER IF NOT EXISTS op_intents_no_delete
        BEFORE DELETE ON op_intents
        BEGIN SELECT RAISE(ABORT, 'op_intents is append-only'); END;
        """
    )
    built = 0
    for table in JOURNAL_TABLES:
        if not _table_exists(db, table):
            continue
        columns = [
            (name, kind) for name, kind in _columns(db, table)
            if "BLOB" not in str(kind).upper()
        ]
        if not columns:
            continue
        for event in ("INSERT", "UPDATE", "DELETE"):
            connection.execute(_journal_trigger(table, columns, event))
        built += 1
    connection.commit()
    _migrated.add(id(db))
    return built > 0


# --------------------------------------------------------------------------- #
# النيّة والتنفيذ
# --------------------------------------------------------------------------- #


class Op:
    """عملية واحدة: نيّة مسجّلة + ترتيب + حالة."""

    __slots__ = ("op_id", "tenant", "branch", "seq", "kind", "device_id",
                 "user_id", "user_name", "payload", "status")

    def __init__(self, **values):
        for name in self.__slots__:
            setattr(self, name, values.get(name))

    def __repr__(self) -> str:
        return f"<Op {self.kind} seq={self.seq} {self.status}>"

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}


def intent(db, op_id: str):
    ensure_schema(db)
    return db._conn.execute(
        "SELECT * FROM op_intents WHERE op_id = ?", (str(op_id),)
    ).fetchone()


def journal(db, op_id: str) -> list:
    ensure_schema(db)
    return db._conn.execute(
        "SELECT * FROM op_journal WHERE op_id = ? ORDER BY id", (str(op_id),)
    ).fetchall()


def journal_count(db, op_id: str) -> int:
    return len(journal(db, op_id))


def _op_from_row(row) -> Op:
    return Op(op_id=str(row["op_id"]), tenant=str(row["tenant"]),
              branch=str(row["branch"]), seq=int(row["seq"]), kind=str(row["kind"]),
              device_id=row["device_id"], user_id=row["user_id"],
              user_name=str(row["user_name"] or ""), payload=str(row["payload"] or "{}"),
              status=str(row["status"]))


def begin(db, kind: str, payload=None, user=None, device_id=None,
          tenant: str | None = None, branch: str | None = None,
          op_id: str | None = None) -> Op:
    """بيكتب النيّة قبل أي تنفيذ، وبيرجّع العملية (أو اللي اتسجل قبل كده بنفس المعرّف)."""
    ensure_schema(db)
    op_id = str(op_id or _new_op_id())
    tenant = str(tenant or tenant_of(db))
    branch = str(branch or branch_of(db))
    existing = intent(db, op_id)
    if existing is not None:
        return _op_from_row(existing)
    connection = db._conn
    connection.execute("BEGIN IMMEDIATE")
    try:
        seq = int(connection.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM op_intents WHERE tenant = ? AND branch = ?",
            (tenant, branch),
        ).fetchone()[0])
        connection.execute(
            """INSERT INTO op_intents(
                op_id, tenant, branch, seq, kind, device_id, user_id, user_name,
                payload, status, attempts, created_at, sync_state
            ) VALUES(?,?,?,?,?,?,?,?,?,?,0,?,'local')""",
            (op_id, tenant, branch, seq, str(kind), _int_or_none(device_id),
             _user_id(user), _user_name(user), _dumps(payload or {}),
             STATUS_PENDING, now_iso()),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return Op(op_id=op_id, tenant=tenant, branch=branch, seq=seq, kind=str(kind),
              device_id=_int_or_none(device_id), user_id=_user_id(user),
              user_name=_user_name(user), payload=_dumps(payload or {}),
              status=STATUS_PENDING)


@contextmanager
def context(db, op: Op):
    """بيعلّم الـ triggers إن العملية دي هي اللي شغالة دلوقتي."""
    ensure_schema(db)
    connection = db._conn
    connection.execute(
        """INSERT INTO op_context(id, op_id, tenant, branch, kind, started_at)
           VALUES(1, ?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET
               op_id = excluded.op_id, tenant = excluded.tenant,
               branch = excluded.branch, kind = excluded.kind,
               started_at = excluded.started_at""",
        (op.op_id, op.tenant, op.branch, op.kind, now_iso()),
    )
    connection.commit()
    try:
        yield op
    except BaseException:
        # معاملة مفتوحة سايبها اللي رمى الاستثناء: بنرجّعها قبل ما ننضف السياق،
        # عشان تنظيف السياق بيعمل commit ومياخدش معاه نص شغل.
        try:
            if connection.in_transaction:
                connection.rollback()
        except Exception as exc:  # noqa: BLE001
            _log("rollback on failure failed:", exc)
        raise
    finally:
        try:
            connection.execute("DELETE FROM op_context WHERE id = 1")
            connection.commit()
        except Exception as exc:  # noqa: BLE001 — ما نكسرش التنفيذ عشان السياق
            _log("clear context failed:", exc)


def finish(db, op: Op, result=None) -> Op:
    db._conn.execute(
        """UPDATE op_intents SET status = ?, applied_at = ?, result = ?,
               attempts = attempts + 1
           WHERE op_id = ? AND status = ?""",
        (STATUS_APPLIED, now_iso(), _dumps(result) if result is not None else None,
         op.op_id, STATUS_PENDING),
    )
    db._conn.commit()
    op.status = STATUS_APPLIED
    return op


def fail(db, op: Op, error: str) -> Op:
    db._conn.execute(
        """UPDATE op_intents SET status = ?, error = ?, attempts = attempts + 1
           WHERE op_id = ? AND status = ?""",
        (STATUS_FAILED, str(error)[:500], op.op_id, STATUS_PENDING),
    )
    db._conn.commit()
    op.status = STATUS_FAILED
    return op


@contextmanager
def operation(db, kind: str, payload=None, user=None, device_id=None, **kwargs):
    """نية + سياق + حالة، حوالين نداء واحد."""
    op = begin(db, kind, payload=payload, user=user, device_id=device_id, **kwargs)
    if op.status != STATUS_PENDING:
        yield op
        return
    with context(db, op):
        try:
            yield op
        except Exception as exc:
            # لو التغيير حصل فعلًا ووقع بعديه، السجل بيقول كده: نعلّمها applied
            if journal_count(db, op.op_id):
                finish(db, op, {"recovered": True})
                _wake_sync(db)
            else:
                fail(db, op, f"{type(exc).__name__}: {exc}")
            raise
        else:
            finish(db, op)
            _wake_sync(db)


def record_change(db, kind: str, entity: str, entity_id, action: str,
                  snapshot, payload=None, user=None, device_id=None) -> Op:
    """يسجّل تغييرًا وقع بالفعل خارج ``op_context`` (زي فتح وردية أو جلسة).

    الدوال اللي البرنامج بيعمل commit جوه نفسها ما ينفعش تتلف في ``operation``
    من غير ما نكسر ترتيب premium/remote_apply، فنكتب النيّة والسطر بعد ما
    الدالة الأصلية ترجع. أي فشل هنا بيرمي استثناء للمستدعي اللي بيقرر يكمل ولا لأ.
    """
    ensure_schema(db)
    op = begin(db, kind, payload=payload, user=user, device_id=device_id)
    if op.status != STATUS_PENDING:
        return op
    connection = db._conn
    try:
        connection.execute(
            """INSERT INTO op_journal(
                op_id, seq, tenant, branch, kind, entity, entity_id, action,
                payload, created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (op.op_id, op.seq, op.tenant, op.branch, op.kind, str(entity),
             _int_or_none(entity_id), str(action), _dumps(snapshot or {}), now_iso()),
        )
        connection.commit()
    except Exception as exc:
        try:
            connection.rollback()
        except Exception:
            pass
        fail(db, op, f"{type(exc).__name__}: {exc}")
        raise
    result = finish(db, op)
    _wake_sync(db)
    return result


def _wake_sync(db) -> None:
    """أي عملية جديدة تتبعت للسحابة فورًا بدل انتظار دورة الـ 120 ثانية."""
    try:
        from . import sync_client

        client = sync_client.active_client_for(db)
        if client is not None:
            client.request_sync()
    except Exception:  # noqa: BLE001 — المزامنة مش تتوقف بسبب الإشعار
        pass


# --------------------------------------------------------------------------- #
# الاسترجاع والتطبيق الآمن
# --------------------------------------------------------------------------- #


def recover_pending(db, limit: int = 500) -> list[dict]:
    """بيحسم العمليات اللي فضلت ``pending`` بعد وقوع البرنامج."""
    ensure_schema(db)
    rows = db._conn.execute(
        "SELECT * FROM op_intents WHERE status = ? ORDER BY tenant, branch, seq LIMIT ?",
        (STATUS_PENDING, int(limit)),
    ).fetchall()
    done: list[dict] = []
    for row in rows:
        op_id = str(row["op_id"])
        count = journal_count(db, op_id)
        if count:
            db._conn.execute(
                """UPDATE op_intents SET status = ?, applied_at = ?, result = ?, error = ?
                   WHERE op_id = ? AND status = ?""",
                (STATUS_APPLIED, now_iso(), _dumps({"recovered": count}),
                 "العملية كانت اتنفذت ووقعت قبل تحديث الحالة", op_id, STATUS_PENDING),
            )
            outcome = STATUS_APPLIED
        else:
            db._conn.execute(
                """UPDATE op_intents SET status = ?, error = ?
                   WHERE op_id = ? AND status = ?""",
                (STATUS_FAILED, "اتقفل البرنامج قبل التنفيذ", op_id, STATUS_PENDING),
            )
            outcome = STATUS_FAILED
        db._conn.commit()
        done.append({"op_id": op_id, "outcome": outcome, "journal_rows": count})
    return done


class AlreadyFailed(Exception):
    """العملية دي اتجرّبت قبل كده وفشلت — محتاجة معرّف جديد."""

    def __init__(self, op_id: str, error: str = "") -> None:
        super().__init__(f"{op_id}: {error}")
        self.op_id = op_id
        self.error = error


def apply_operation(db, spec: dict, apply_fn) -> dict:
    """تطبيق عملية جاية من بره بأمان: نفس ``op_id`` ما بيتطبقش مرتين.

    ``apply_fn(db, spec)`` هو اللي بيعمل التغيير (نداء لدالة البرنامج الأصلية)،
    والنتيجة اللي بيرجّعها بتتخزن وبتترجع تاني لو العملية اتطلب إعادتها.
    """
    op_id = str(spec.get("op_id") or "").strip()
    if not op_id:
        raise ValueError("العملية لازم يكون معاها op_id")
    existing = intent(db, op_id)
    if existing is not None:
        status = str(existing["status"])
        if status == STATUS_APPLIED:
            return {"applied": False, "duplicate": True, "op_id": op_id,
                    "seq": int(existing["seq"]), "result": _loads(existing["result"])}
        if status == STATUS_PENDING:
            recover_pending(db)
            existing = intent(db, op_id)
            if existing is not None and str(existing["status"]) == STATUS_APPLIED:
                return {"applied": False, "duplicate": True, "op_id": op_id,
                        "seq": int(existing["seq"]), "result": _loads(existing["result"])}
        if existing is not None:
            raise AlreadyFailed(op_id, str(existing["error"] or ""))
    op = begin(db, spec.get("kind") or "remote", payload=spec.get("payload"),
               device_id=spec.get("device_id"), tenant=spec.get("tenant"),
               branch=spec.get("branch"), op_id=op_id)
    with context(db, op):
        try:
            result = apply_fn(db, spec)
        except Exception as exc:
            if journal_count(db, op.op_id):
                finish(db, op, {"recovered": True})
            else:
                fail(db, op, f"{type(exc).__name__}: {exc}")
            raise
    finish(db, op, result)
    return {"applied": True, "duplicate": False, "op_id": op_id, "seq": op.seq,
            "result": result}


# --------------------------------------------------------------------------- #
# القراءة للسحابة
# --------------------------------------------------------------------------- #


def outbox(db, after_seq: int = 0, limit: int = 500, branch: str | None = None) -> list[dict]:
    """كل سطور السجل بعد رقم معيّن، بترتيب ``seq`` — ده اللي بيتصاعد للسحابة."""
    ensure_schema(db)
    branch = str(branch or branch_of(db))
    rows = db._conn.execute(
        """SELECT j.*, i.status AS op_status, i.sync_state, i.user_name AS op_user
           FROM op_journal j JOIN op_intents i ON i.op_id = j.op_id
           WHERE j.branch = ? AND j.seq > ?
           ORDER BY j.seq, j.id LIMIT ?""",
        (branch, int(after_seq), int(limit)),
    ).fetchall()
    return [dict(row) for row in rows]


def outbox_ops(db, after_seq: int = 0, limit: int = 200,
               branch: str | None = None) -> list[dict]:
    """نفس اللي فوق بس عملية واحدة لكل صف، ومعاها سطورها."""
    rows = outbox(db, after_seq, max(int(limit) * 20, 200), branch)
    grouped: dict[str, dict] = {}
    order: list[str] = []
    for row in rows:
        op_id = str(row["op_id"])
        if op_id not in grouped:
            grouped[op_id] = {
                "op_id": op_id,
                "seq": int(row["seq"]),
                "tenant": str(row["tenant"]),
                "branch": str(row["branch"]),
                "kind": str(row["kind"]),
                "user_name": str(row.get("op_user") or ""),
                "created_at": str(row["created_at"]),
                "entries": [],
            }
            order.append(op_id)
        grouped[op_id]["entries"].append({
            "entity": str(row["entity"]),
            "entity_id": row["entity_id"],
            "action": str(row["action"]),
            "payload": _loads(row["payload"]),
        })
    return [grouped[op_id] for op_id in order][: int(limit)]


def mark_synced(db, op_ids) -> int:
    """بيرفع علامة «اتصاعد للسحابة» على العمليات دي."""
    ids = [str(value) for value in (op_ids or [])]
    if not ids:
        return 0
    placeholders = ",".join("?" * len(ids))
    cursor = db._conn.execute(
        f"UPDATE op_intents SET sync_state = 'synced' WHERE op_id IN ({placeholders})",
        ids,
    )
    db._conn.commit()
    return int(cursor.rowcount or 0)


def last_seq(db, branch: str | None = None) -> int:
    ensure_schema(db)
    branch = str(branch or branch_of(db))
    row = db._conn.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM op_intents WHERE branch = ?", (branch,)
    ).fetchone()
    return int(row[0] or 0)


def pending_count(db) -> int:
    ensure_schema(db)
    return int(db._conn.execute(
        "SELECT COUNT(*) FROM op_intents WHERE status = ?", (STATUS_PENDING,)
    ).fetchone()[0] or 0)


def verify(db) -> list[str]:
    """فحص التماسك اللي بيتشغل في الفحوصات وفي أول تشغيل."""
    ensure_schema(db)
    problems: list[str] = []
    orphan = int(db._conn.execute(
        """SELECT COUNT(*) FROM op_journal j
           LEFT JOIN op_intents i ON i.op_id = j.op_id WHERE i.op_id IS NULL"""
    ).fetchone()[0] or 0)
    if orphan:
        problems.append(f"{orphan} سطر في السجل من غير نيّة")
    pending = pending_count(db)
    if pending:
        problems.append(f"{pending} عملية لسه pending")
    empty_applied = int(db._conn.execute(
        """SELECT COUNT(*) FROM op_intents i WHERE i.status = 'applied'
           AND NOT EXISTS (SELECT 1 FROM op_journal j WHERE j.op_id = i.op_id)"""
    ).fetchone()[0] or 0)
    if empty_applied:
        problems.append(f"{empty_applied} عملية applied من غير أي سطر في السجل")
    return problems


# --------------------------------------------------------------------------- #
# التركيب في البرنامج
# --------------------------------------------------------------------------- #


def _call_payload(name: str, args, kwargs) -> dict:
    return {"method": name,
            "args": [value for value in args
                     if isinstance(value, (int, float, str))][:6],
            "kwargs": {key: value for key, value in kwargs.items()
                       if isinstance(value, (int, float, str))}}


def install_hooks(db_module=None, methods=MONEY_METHODS) -> int:
    """يلف دوال الفلوس بحيث كل نداء يبقى عملية مسجّلة. مش بيغيّر أي ناتج."""
    if db_module is None:
        db_module = sys.modules.get("hossgaming.db")
    if db_module is None:
        return 0
    database = getattr(db_module, "Database", None)
    if database is None:
        return 0
    wrapped_count = 0
    for name in methods:
        original = getattr(database, name, None)
        if original is None or getattr(original, "_oplog", False):
            continue

        def make(original_method, method_name):
            def wrapped(self, *args, **kwargs):
                with operation(self, method_name,
                               payload=_call_payload(method_name, args, kwargs),
                               user=_active_user(),
                               device_id=args[0] if args and isinstance(args[0], int) else None):
                    return original_method(self, *args, **kwargs)

            wrapped._oplog = True
            wrapped.__name__ = getattr(original_method, "__name__", method_name)
            wrapped.__doc__ = getattr(original_method, "__doc__", None)
            return wrapped

        setattr(database, name, make(original, name))
        wrapped_count += 1
    return wrapped_count


def install() -> int:
    """نقطة التركيب كموديول patch: سجل + استرجاع + لف دوال الفلوس."""
    module = sys.modules.get("hossgaming.db")
    database = getattr(module, "Database", None) if module is not None else None
    if database is None:
        _log("Database not loaded yet")
        return 0
    original_initialize = database.initialize
    if not getattr(original_initialize, "_oplog", False):

        def initialize(self) -> None:
            original_initialize(self)
            try:
                ensure_schema(self)
                recovered = recover_pending(self)
                if recovered:
                    _log(f"recovered {len(recovered)} pending operations")
            except Exception as exc:  # noqa: BLE001 — البرنامج يفتح حتى لو السجل تعب
                _log("oplog initialize failed:", exc)

        initialize._oplog = True
        database.initialize = initialize
    return install_hooks(module)

