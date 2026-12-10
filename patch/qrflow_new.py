"""تحديث 2.3: دورة حياة جلسة QR مربوط بفتح الأوضة وقفلها (hossgaming.qrflow).

الطبقة دي مفيش فيها أي واجهة ولا سيرفر ولا طباعة — هي وصلة بس بين وظائف
البرنامج اللي بتفتح/تقفل الأوضة (``Database.start_session`` و``end_session``
و``transfer_session`` و``delete_device``) وبين طبقة البيانات ``hossgaming.qrdata``.
اللفّ بيحصل حول الدوال الأصلية نفسها، فأي حساب أو وقت أو فاتورة بتفضل بمنطق
البرنامج الأصلي حرفياً.

القواعد اللي هنا:

* **المفتاح الرئيسي**: ``qr_enabled`` مقفول = مافيش جلسة QR اتعملت خالص،
  والدوال الأصلية بتشتغل زي الأول بالظبط — مفيش سطر بيتكتب ولا طباعة ولا خدمة.
* **فتح = جلسة جديدة**: بعد ما الجلسة تتسجل في ``sessions``، بنعمل جلسة QR
  بتوكن عشوائي جديد مربوطة برقم الجلسة ده وبالفرع، وبنبطل أي جلسة قديمة
  للأوضة.
* **قفل = إبطال فوري**: بعد ما ``end_session`` بتاعة البرنامج تخلص الفاتورة،
  كل جلسة QR نشطة للأوضة بتتحول ``expired``. مافيش حذف: الطلبات والسجل المالي
  يفضلوا زي ما هما، والتوكن القديم بيرجع «SESSION EXPIRED».
* **نقل بين الأوض**: الجلسة المصدر بتبطل، والأوضة الهدف بتاخد توكن جديد —
  لأن الرابط مربوط بأوضة وجلسة معينتين.
* **أي فشل في QR ما يكسرش الأوضة**: الاستثناء بيتسجل بس؛ الفتح والقفل
  بيكملوا.
"""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .db import Database

MODULE_NAME = "qrflow"
DEFAULT_BRANCH = "الفرع الرئيسي"
CLOUD_FILE = "cloud.json"

_branch_cache: dict[str, str] = {}
_debug_db = None


def _log(*parts) -> None:
    if _debug_db is not None:
        exc = next((part for part in reversed(parts) if isinstance(part, BaseException)), None)
        _sync_debug(_debug_db, f"[{MODULE_NAME}] " + " ".join(map(str, parts)), exc)


def _sync_debug(db, message: str, exc=None) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, message, exc)
    except Exception:
        pass


def _carry_marks(wrapped, original) -> None:
    """بنقل علامات الملفات التانية (``_premium`` و``_rates``) بعد اللف."""
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


def qr():
    """طبقة البيانات؛ بترجع ``None`` لو اتراكبتش (الميزة ساعتها بتنام)."""
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            from . import qrdata as module
        except Exception as exc:
            _log("qrdata unavailable:", exc)
            return None
    return module


class Hooks(QObject):
    """إشارات لأعلي الطبقات: الطباعة التلقائية، كروت الأوض، الإشعارات."""

    session_created = Signal(dict)
    session_expired = Signal(dict)
    order_arrived = Signal(dict)
    order_posted = Signal(dict)
    print_failed = Signal(dict)


_hooks: Hooks | None = None


def hooks() -> Hooks:
    global _hooks
    if _hooks is None:
        _hooks = Hooks()
    return _hooks


# --------------------------------------------------------------------------
# الفرع


def _db_folder(db) -> Path | None:
    try:
        row = db._conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return Path(row[2]).parent if row and row[2] else None


def branch_name(db) -> str:
    """اسم الفرع من نفس ملف Cloud Mode (``cloud.json``) — إعداد واحد مش اتنين."""
    folder = _db_folder(db)
    if folder is None:
        return DEFAULT_BRANCH
    key = str(folder)
    cached = _branch_cache.get(key)
    if cached is not None:
        return cached
    branch = DEFAULT_BRANCH
    try:
        raw = json.loads((folder / CLOUD_FILE).read_text(encoding="utf-8"))
        text = str(raw.get("branchName") or "").strip()
        if text:
            branch = text[:80]
    except FileNotFoundError:
        pass
    except Exception as exc:
        _log("branch lookup failed:", exc)
    _branch_cache[key] = branch
    return branch


# --------------------------------------------------------------------------
# دورة الحياة


def is_enabled(db) -> bool:
    data = qr()
    return data is not None and bool(_has_tables(db)) and data.qr_enabled(db)


def _has_tables(db) -> bool:
    data = qr()
    return data is not None and data.has_qr_tables(db)


def open_session_for_device(db, device_id: int, session_id: int | None = None,
                            user=None) -> dict | None:
    """بتترجل بس لما المفتاح شغال — مفيش QR بيتعمل لوحده."""
    data = qr()
    if data is None or not data.qr_enabled(db):
        return None
    user = user if user is not None else _actor(db, None)
    try:
        session = data.create_session(db, int(device_id), session_id=session_id,
                                     user=user, branch=branch_name(db))
    except Exception as exc:
        _log(f"QR session for device {device_id} failed:", exc)
        return None
    hooks().session_created.emit(dict(session))
    _log(f"device {device_id} session {session_id} -> QR {session['token'][:6]}…")
    return session


def close_sessions_for_device(db, device_id: int, user=None,
                              reason: str = "closed") -> int:
    data = qr()
    if data is None or not _has_tables(db):
        return 0
    user = user if user is not None else _actor(db, None)
    try:
        before = data.active_sessions_for_device(db, int(device_id))
        closed = data.expire_device_sessions(db, int(device_id), reason=reason,
                                            user=user)
    except Exception as exc:
        _log(f"QR expiry for device {device_id} failed:", exc)
        return 0
    for session in before[:closed]:
        gone = data.session_by_id(db, int(session["id"])) or session
        hooks().session_expired.emit(dict(gone))
    if closed:
        _log(f"device {device_id}: {closed} QR session(s) revoked")
    return closed


def pending_orders(db, device_id: int) -> list[dict]:
    """طلبات لسه ``new`` — اللي لازم تنبّه الموظف قبل القفل النهائي."""
    data = qr()
    if data is None or not _has_tables(db):
        return []
    try:
        return data.pending_orders_for_device(db, int(device_id))
    except Exception as exc:
        _log("pending lookup failed:", exc)
        return []


def current_for_device(db, device_id: int) -> dict | None:
    data = qr()
    if data is None or not _has_tables(db):
        return None
    try:
        return data.current_session(db, int(device_id))
    except Exception as exc:
        _log("current session lookup failed:", exc)
        return None


# --------------------------------------------------------------------------
# لف دوال البرنامج


def _device_of(args, kwargs):
    if args:
        return args[0]
    for name in ("device_id", "from_device_id"):
        if name in kwargs:
            return kwargs[name]
    return None


def _active_user():
    """الموظف اللي داخل دلوقتي — نفس المصدر اللي بيستخدمه سجل النشاط."""
    premium = sys.modules.get("hossgaming.premium")
    return getattr(premium, "_active_user", None) if premium is not None else None


def _actor(db, user_id) -> object | None:
    """``user_id`` بتاع الدوال الأصلية → كائن خفيف للسجل (id + اسم)."""
    if user_id is None:
        return _active_user()
    try:
        row = db._conn.execute(
            "SELECT id, username, display_name FROM users WHERE id = ?",
            (int(user_id),),
        ).fetchone()
    except Exception:
        return _active_user()
    if row is None:
        return _active_user()
    return types.SimpleNamespace(id=int(row[0]), username=str(row[1] or ""),
                                 display_name=str(row[2] or row[1] or ""))


def _user_id_of(args, kwargs, position: int):
    if len(args) > position:
        return args[position]
    return kwargs.get("user_id")


def _session_operation(db, kind: str, payload: dict, action):
    global _debug_db
    _debug_db = db
    _sync_debug(db, f"session hook called: {kind}; device={payload.get('device')}")
    try:
        from hossgaming import oplog

        with oplog.operation(db, kind, payload) as op:
            result = action()
        _sync_debug(
            db,
            f"session operation completed: {kind}; op_id={op.op_id}; seq={op.seq}",
        )
        return result
    except Exception as exc:
        _sync_debug(db, f"{kind} hook exception", exc)
        raise


def _patch_database() -> None:
    marks = {"start": "_qrflow_start", "end": "_qrflow_end",
             "transfer": "_qrflow_transfer", "delete": "_qrflow_delete"}
    original_start = Database.start_session
    if not getattr(original_start, marks["start"], False):
        def start_session(self, device_id, *args, **kwargs):
            row = _session_operation(
                self,
                "session_open",
                {"device": device_id},
                lambda: original_start(self, device_id, *args, **kwargs),
            )
            if row is None:
                return row
            try:
                session_id = int(row["id"])
            except (TypeError, KeyError, IndexError):
                session_id = None
            open_session_for_device(self, int(device_id), session_id)
            return row

        _carry_marks(start_session, original_start)
        setattr(start_session, marks["start"], True)
        Database.start_session = start_session

    original_end = Database.end_session
    if not getattr(original_end, marks["end"], False):
        def end_session(self, *args, **kwargs):
            device_id = _device_of(args, kwargs)
            user = _actor(self, _user_id_of(args, kwargs, 1))
            result = _session_operation(
                self,
                "session_close",
                {"device": device_id},
                lambda: original_end(self, *args, **kwargs),
            )
            if device_id is not None:
                close_sessions_for_device(self, int(device_id), user)
            return result

        _carry_marks(end_session, original_end)
        setattr(end_session, marks["end"], True)
        Database.end_session = end_session

    original_transfer = getattr(Database, "transfer_session", None)
    if original_transfer is not None and not getattr(original_transfer,
                                                     marks["transfer"], False):
        def transfer_session(self, from_device_id, to_device_id, *args, **kwargs):
            result = original_transfer(self, from_device_id, to_device_id,
                                       *args, **kwargs)
            user = _actor(self, args[0] if args else kwargs.get("user_id"))
            close_sessions_for_device(self, int(from_device_id), user,
                                      reason="transferred")
            running = None
            try:
                open_row = self.get_open_session(int(to_device_id))
                running = int(open_row["id"]) if open_row is not None else None
            except Exception as exc:
                _log("target session lookup failed:", exc)
            open_session_for_device(self, int(to_device_id), running, user)
            return result

        _carry_marks(transfer_session, original_transfer)
        setattr(transfer_session, marks["transfer"], True)
        Database.transfer_session = transfer_session

    original_delete = Database.delete_device
    if not getattr(original_delete, marks["delete"], False):
        def delete_device(self, *args, **kwargs):
            result = original_delete(self, *args, **kwargs)
            device_id = _device_of(args, kwargs)
            if device_id is not None:
                close_sessions_for_device(self, int(device_id),
                                          _actor(self, _user_id_of(args, kwargs, 1)),
                                          reason="device_deleted")
            return result

        _carry_marks(delete_device, original_delete)
        setattr(delete_device, marks["delete"], True)
        Database.delete_device = delete_device


_installed = False


def install() -> int:
    """يركّب دورة حياة QR. آمن لو اتنادى أكتر من مرة."""
    global _installed
    if _installed:
        return 1
    data = qr()
    if data is None:
        _log("qrdata missing — lifecycle stays off")
        return 0
    _patch_database()
    _installed = True
    hooks()
    _log("installed")
    return 1

