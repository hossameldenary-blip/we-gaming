"""طبقة الوردية على الديسكتوب.

البرنامج الأصلي كان بيحسب إيراد «اليوم» من التاريخ، وكانت الجلسات والورديات
نفسها مش بتتسجل في ``op_journal`` فأي جهاز تاني (الموبايل) ما يعرفش مين فتح
الوردية ولا إمتى. الموديول ده بيعمل ٣ حاجات من غير ما يلمس منطق الفواتير
أو المواعيد:

* **قيد**: كل عملية بتغيّر فلوس أو جلسة أو طلب بترفض برسالة
  «افتح وردية الأول» لو مفيش وردية مفتوحة. الفحص بيحصل قبل نداء البرنامج
  الأصلي، فالعمليات اللي بتتلف في ``oplog`` ما بتسجّلش نيّة أصلًا لما تتقفل.
* **ربط**: أول ما تفتح وردية، الجلسات اللي بتبدأ بعدها بتاخد ``shift_id``،
  وفتح/قفل الوردية بيتسجلوا في السجل بالسجل الكامل (مع اسم صاحبها) عشان
  الموبايل يقراهم من السحابة.
* **حساب**: ``dashboard_stats`` بقت تحسب إيراد الوردية الحالية مش إيراد اليوم،
  وهيدر البرنامج بيعرض اسم صاحب الوردية ووقت فتحها، وتقرير الورديات بياخد
  عمود «المحصل» ويتفلتر على الفترة المعروضة.

كل الأرقام المالية لسه بتيجي من نفس دوال البرنامج — مفيش نسخة تانية للحساب.
"""

from __future__ import annotations

import sys
from datetime import datetime

from .db import Database, DatabaseError
from .widgets import money

MESSAGE = "افتح وردية الأول"
BACKFILL_LIMIT = 30
CASH_IN_KINDS = ("in", "deposit", "sale", "session")


# --------------------------------------------------------------------------- #
# أدوات


def _log(db, text: str, exc=None) -> None:
    try:
        from . import sync_client

        sync_client.log_debug(db, f"[shiftops] {text}", exc)
    except Exception:
        pass


def _dict(row) -> dict:
    return dict(row) if row is not None else {}


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _carry(wrapper, original) -> None:
    for key, value in getattr(original, "__dict__", {}).items():
        try:
            setattr(wrapper, key, value)
        except Exception:
            pass
    wrapper.__name__ = getattr(original, "__name__", getattr(wrapper, "__name__", ""))
    wrapper.__doc__ = getattr(original, "__doc__", None)


def open_shift_row(db):
    """أحدث وردية مفتوحة على الفرع (بغض النظر عن الخزنة)."""
    try:
        return db._conn.execute(
            "SELECT sh.*, u.display_name, u.username FROM shifts sh "
            "LEFT JOIN users u ON u.id = sh.user_id "
            "WHERE sh.status = 'open' ORDER BY sh.id DESC LIMIT 1"
        ).fetchone()
    except Exception:
        return None


def shift_owner(shift) -> str:
    if not shift:
        return ""
    try:
        return str(shift["display_name"] or shift["username"] or "")
    except (KeyError, IndexError):
        return ""


def _require(db):
    shift = open_shift_row(db)
    if shift is None:
        raise DatabaseError(MESSAGE)
    return shift


def _has_journal(db, entity: str, entity_id) -> bool:
    value = _int(entity_id)
    if value is None:
        return False
    try:
        row = db._conn.execute(
            "SELECT 1 FROM op_journal WHERE entity = ? AND entity_id = ? LIMIT 1",
            (str(entity), value),
        ).fetchone()
    except Exception:
        return False
    return row is not None


def _record(db, kind, entity, entity_id, action, snapshot, payload=None, user=None):
    from . import oplog

    return oplog.record_change(
        db, kind, entity, entity_id, action, snapshot,
        payload=payload, user=user or _active_user(),
    )


def _active_user():
    premium = sys.modules.get("hossgaming.premium")
    return getattr(premium, "_active_user", None) if premium is not None else None


def _wake_sync(db) -> None:
    """يخلي فتح/قفل الوردية يتبعت للسحابة على طول، مش بعد دورة الـ 120 ثانية."""
    try:
        from . import sync_client

        client = sync_client.active_client_for(db)
        if client is not None:
            client.request_sync()
    except Exception as exc:  # noqa: BLE001 — المزامنة التلقائية هتلحقها
        _log(db, "could not wake sync after shift change", exc)


def _shift_snapshot(db, shift_id: int) -> dict:
    row = db._conn.execute(
        "SELECT sh.*, u.display_name, u.username FROM shifts sh "
        "LEFT JOIN users u ON u.id = sh.user_id WHERE sh.id = ?",
        (int(shift_id),),
    ).fetchone()
    return _dict(row)


def _session_snapshot(db, session_id: int):
    row = db._conn.execute(
        "SELECT * FROM sessions WHERE id = ?", (int(session_id),)
    ).fetchone()
    return _dict(row) if row is not None else None


def _tab_snapshot(db, session_id: int):
    row = db._conn.execute(
        "SELECT * FROM device_tabs WHERE session_id = ? ORDER BY id DESC LIMIT 1",
        (int(session_id),),
    ).fetchone()
    return _dict(row) if row is not None else None


# --------------------------------------------------------------------------- #
# القيد: مفيش عملية من غير وردية


GATED_METHODS = (
    "pause_session",
    "resume_session",
    "end_session",
    "complete_sale",
    "close_table_tab",
    "add_device_tab_item",
    "remove_device_tab_item",
    "edit_device_tab_item",
    "add_table_tab_item",
    "remove_table_tab_item",
    "add_session_deposit",
    "add_cash_movement",
)


def _gate(name: str) -> None:
    original = getattr(Database, name, None)
    if not callable(original) or getattr(original, "_shift_gate", False):
        return

    def wrapped(self, *args, **kwargs):
        _require(self)
        return original(self, *args, **kwargs)

    _carry(wrapped, original)
    wrapped._shift_gate = True
    setattr(Database, name, wrapped)


def _wrap_start_session() -> None:
    original = getattr(Database, "start_session", None)
    if not callable(original) or getattr(original, "_shift_gate_start", False):
        return

    def wrapped(self, *args, **kwargs):
        shift = _require(self)
        row = original(self, *args, **kwargs)
        session_id = _int(row["id"]) if row is not None else None
        if session_id is None:
            return row
        try:
            known = _has_journal(self, "sessions", session_id)
            cursor = self._conn.execute(
                "UPDATE sessions SET shift_id = ? WHERE id = ? AND shift_id IS NULL",
                (int(shift["id"]), session_id),
            )
            if cursor.rowcount:
                self._conn.commit()
            if not known:
                snapshot = _session_snapshot(self, session_id)
                if snapshot:
                    _record(self, "session_open", "sessions", session_id, "insert",
                            snapshot, {"device": _int(args[0]) if args else None})
                tab = _tab_snapshot(self, session_id)
                if tab and not _has_journal(self, "device_tabs", tab.get("id")):
                    _record(self, "session_open", "device_tabs", tab.get("id"),
                            "insert", tab, {"device": _int(args[0]) if args else None})
            elif cursor.rowcount:
                snapshot = _session_snapshot(self, session_id)
                if snapshot:
                    _record(self, "session_open", "sessions", session_id, "update",
                            snapshot, {"device": _int(args[0]) if args else None})
        except Exception as exc:  # noqa: BLE001 — الجلسة نفسها مش تتلغى بسبب السجل
            _log(self, "attach shift to session failed", exc)
        return row

    _carry(wrapped, original)
    wrapped._shift_gate_start = True
    Database.start_session = wrapped


def _wrap_session_state(name: str, kind: str) -> None:
    original = getattr(Database, name, None)
    if not callable(original) or getattr(original, "_shift_gate", False):
        return

    def journal_marker(db, session_id):
        try:
            row = db._conn.execute(
                "SELECT COALESCE(MAX(id), 0) FROM op_journal "
                "WHERE entity = 'sessions' AND entity_id = ?",
                (session_id,),
            ).fetchone()
            return int(row[0] or 0)
        except Exception:
            return 0

    def wrapped(self, *args, **kwargs):
        _require(self)
        device_id = _int(args[0]) if args else _int(kwargs.get("device_id"))
        session_id = None
        marker = 0
        if device_id is not None:
            try:
                session = self.get_open_session(device_id)
                if session is not None:
                    session_id = _int(session["id"])
                    marker = journal_marker(self, session_id)
            except Exception:
                session_id = None
        row = original(self, *args, **kwargs)
        if session_id is None:
            session_id = _int(row["id"]) if row is not None else None
        if session_id is None or journal_marker(self, session_id) != marker:
            # حد تاني (qrflow/oplog) سجّل التغيير جوّه العملية — مفيش داعي للتكرار.
            return row
        try:
            snapshot = _session_snapshot(self, session_id)
            if snapshot:
                _record(self, kind, "sessions", session_id,
                        "update" if marker else "insert", snapshot)
        except Exception as exc:  # noqa: BLE001
            _log(self, f"journal {kind} failed", exc)
        return row

    _carry(wrapped, original)
    wrapped._shift_gate = True
    setattr(Database, name, wrapped)


def _journal_marker(db, entity: str, entity_id) -> int:
    if entity_id is None:
        return 0
    try:
        row = db._conn.execute(
            "SELECT COALESCE(MAX(id), 0) FROM op_journal "
            "WHERE entity = ? AND entity_id = ?",
            (str(entity), _int(entity_id)),
        ).fetchone()
        return int(row[0] or 0)
    except Exception:
        return 0


def _wrap_end_session() -> None:
    original = getattr(Database, "end_session", None)
    if not callable(original) or getattr(original, "_shift_gate", False):
        return

    def wrapped(self, *args, **kwargs):
        _require(self)
        device_id = _int(args[0]) if args else _int(kwargs.get("device_id"))
        session_id = None
        session_marker = 0
        tab_id = None
        tab_marker = 0
        cash_marker = 0
        if device_id is not None:
            try:
                session = self.get_open_session(device_id)
                if session is not None:
                    session_id = _int(session["id"])
                    session_marker = _journal_marker(self, "sessions", session_id)
                    tab = _tab_snapshot(self, session_id)
                    if tab is not None:
                        tab_id = _int(tab.get("id"))
                        tab_marker = _journal_marker(self, "device_tabs", tab_id)
                    row = self._conn.execute(
                        "SELECT COALESCE(MAX(id), 0) FROM cash_movements "
                        "WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()
                    cash_marker = int(row[0] or 0)
            except Exception:
                session_id = None
        result = original(self, *args, **kwargs)
        if session_id is None:
            return result
        try:
            if _journal_marker(self, "sessions", session_id) == session_marker:
                # qrflow مش مركّب أو ما سجّلش؛ نسجل الإغلاق بنفسنا.
                snapshot = _session_snapshot(self, session_id)
                if snapshot:
                    known = session_marker > 0
                    _record(self, "session_close", "sessions", session_id,
                            "update" if known else "insert", snapshot)
        except Exception as exc:  # noqa: BLE001
            _log(self, "journal end_session failed", exc)
        try:
            if tab_id is not None and _journal_marker(self, "device_tabs", tab_id) == tab_marker:
                tab = _tab_snapshot(self, session_id)
                if tab is not None:
                    _record(self, "session_close", "device_tabs", tab_id,
                            "update" if tab_marker else "insert", tab)
        except Exception as exc:  # noqa: BLE001
            _log(self, "journal end_session tab failed", exc)
        try:
            rows = self._conn.execute(
                "SELECT * FROM cash_movements WHERE session_id = ? AND id > ? ORDER BY id",
                (session_id, cash_marker),
            ).fetchall()
            for row in rows:
                cash_id = _int(row["id"])
                if cash_id is None or _journal_marker(self, "cash_movements", cash_id):
                    continue
                _record(self, "session_close", "cash_movements", cash_id,
                        "insert", _dict(row), {"session": session_id})
        except Exception as exc:  # noqa: BLE001
            _log(self, "journal end_session cash failed", exc)
        return result

    _carry(wrapped, original)
    wrapped._shift_gate = True
    Database.end_session = wrapped


# --------------------------------------------------------------------------- #
# الوردية نفسها


def _wrap_shift_lifecycle() -> None:
    original_open = getattr(Database, "open_shift", None)
    if callable(original_open) and not getattr(original_open, "_shift_journal", False):

        def open_shift(self, *args, **kwargs):
            result = original_open(self, *args, **kwargs)
            shift_id = _int(result["id"]) if result is not None else None
            if shift_id is not None:
                try:
                    _record(self, "shift_open", "shifts", shift_id, "insert",
                            _shift_snapshot(self, shift_id),
                            {"shift": shift_id, "cashbox": _int(args[2]) if len(args) > 2 else None},
                            user=_user_from_id(self, _int(args[0]) if args else None))
                    _wake_sync(self)
                except Exception as exc:  # noqa: BLE001
                    _log(self, "journal open_shift failed", exc)
            return result

        _carry(open_shift, original_open)
        open_shift._shift_journal = True
        Database.open_shift = open_shift

    original_close = getattr(Database, "close_shift", None)
    if callable(original_close) and not getattr(original_close, "_shift_journal", False):

        def close_shift(self, *args, **kwargs):
            result = original_close(self, *args, **kwargs)
            shift_id = _int(result["id"]) if result is not None else None
            if shift_id is not None:
                try:
                    action = "update" if _has_journal(self, "shifts", shift_id) else "insert"
                    _record(self, "shift_close", "shifts", shift_id, action,
                            _shift_snapshot(self, shift_id),
                            {"shift": shift_id},
                            user=_user_from_id(self, _int(args[0]) if args else None))
                    _wake_sync(self)
                except Exception as exc:  # noqa: BLE001
                    _log(self, "journal close_shift failed", exc)
            return result

        _carry(close_shift, original_close)
        close_shift._shift_journal = True
        Database.close_shift = close_shift


def _user_from_id(db, user_id):
    if user_id is None:
        return _active_user()
    try:
        row = db._conn.execute(
            "SELECT id, username, display_name FROM users WHERE id = ?", (int(user_id),)
        ).fetchone()
    except Exception:
        return None
    if row is None:
        return None

    class _User:
        id = int(row["id"])
        username = str(row["username"] or "")
        display_name = str(row["display_name"] or "")

    return _User()


def backfill(db) -> int:
    """يسجل الورديات الموجودة (المفتوحة أو اللي لمست النهارده) لو لسه مش في السجل."""
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        rows = db._conn.execute(
            "SELECT id FROM shifts WHERE status = 'open' "
            "OR substr(opened_at, 1, 10) >= ? "
            "OR substr(COALESCE(closed_at, ''), 1, 10) >= ? "
            "ORDER BY id DESC LIMIT ?",
            (today, today, BACKFILL_LIMIT),
        ).fetchall()
    except Exception:
        return 0
    count = 0
    for row in reversed(rows):
        shift_id = _int(row["id"])
        if shift_id is None or _has_journal(db, "shifts", shift_id):
            continue
        try:
            _record(db, "shift_open" if _is_open(db, shift_id) else "shift_close",
                    "shifts", shift_id, "insert",
                    _shift_snapshot(db, shift_id), {"shift": shift_id, "backfill": True})
            count += 1
        except Exception as exc:  # noqa: BLE001
            _log(db, "backfill shift failed", exc)
    return count


def backfill_sessions(db) -> int:
    """يسجل الجلسات المفتوحة/الموقوفة اللي اتفتحت قبل ما السجل يغطيها."""
    try:
        rows = db._conn.execute(
            "SELECT id FROM sessions WHERE status <> 'ended' ORDER BY id"
        ).fetchall()
    except Exception:
        return 0
    count = 0
    for row in rows:
        session_id = _int(row["id"])
        if session_id is None or _has_journal(db, "sessions", session_id):
            continue
        try:
            snapshot = _session_snapshot(db, session_id)
            if snapshot:
                _record(db, "session_open", "sessions", session_id, "insert",
                        snapshot, {"backfill": True})
                count += 1
        except Exception as exc:  # noqa: BLE001 — الجلسة نفسها مش تتأثر
            _log(db, "backfill open session failed", exc)
    if count:
        _wake_sync(db)
    return count


def _is_open(db, shift_id: int) -> bool:
    try:
        row = db._conn.execute(
            "SELECT status FROM shifts WHERE id = ?", (int(shift_id),)
        ).fetchone()
    except Exception:
        return False
    return row is not None and str(row["status"]) == "open"


# --------------------------------------------------------------------------- #
# الحساب على الوردية


def _shift_revenue(db, shift_id: int) -> tuple[float, float]:
    try:
        session_revenue = db._conn.execute(
            "SELECT COALESCE(SUM(charge), 0) FROM sessions "
            "WHERE status = 'ended' AND shift_id = ?",
            (int(shift_id),),
        ).fetchone()[0]
    except Exception:
        session_revenue = 0
    try:
        product_revenue = db._conn.execute(
            "SELECT COALESCE(SUM(s.total), 0) FROM sales s "
            "WHERE s.shift_id = ? OR EXISTS ("
            "  SELECT 1 FROM cash_movements m "
            "  WHERE m.sale_id = s.id AND m.shift_id = ?"
            ")",
            (int(shift_id), int(shift_id)),
        ).fetchone()[0]
    except Exception:
        product_revenue = 0
    return round(float(session_revenue or 0), 2), round(float(product_revenue or 0), 2)


def _wrap_dashboard_stats() -> None:
    original = getattr(Database, "dashboard_stats", None)
    if not callable(original) or getattr(original, "_shift_scope", False):
        return

    def dashboard_stats(self):
        stats = original(self)
        shift = open_shift_row(self)
        if shift is None:
            stats["today_session_revenue"] = 0.0
            stats["today_product_revenue"] = 0.0
            return stats
        session_revenue, product_revenue = _shift_revenue(self, _int(shift["id"]))
        stats["today_session_revenue"] = session_revenue
        stats["today_product_revenue"] = product_revenue
        return stats

    _carry(dashboard_stats, original)
    dashboard_stats._shift_scope = True
    Database.dashboard_stats = dashboard_stats


# --------------------------------------------------------------------------- #
# الواجهة: الهيدر + تعطيل الأزرار


def _stamp(value) -> str:
    text = str(value or "")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return text[11:16] or text
    if moment.date() == datetime.now().date():
        return moment.strftime("%H:%M")
    return moment.strftime("%d/%m %H:%M")


def _full(value) -> str:
    return str(value or "").replace("T", "  ")


def _set_enabled(widget, value) -> None:
    if widget is None:
        return
    try:
        widget.setEnabled(bool(value))
    except Exception:
        pass


def _each_button(collection):
    if collection is None:
        return []
    if isinstance(collection, dict):
        return [item for item in collection.values() if item is not None]
    try:
        return [item for item in collection if item is not None]
    except TypeError:
        return []


def _apply_buttons(window, has_shift: bool) -> None:
    if has_shift:
        return
    sessions = getattr(window, "sessions", None)
    for card in list(getattr(sessions, "cards", []) or []):
        _set_enabled(getattr(card, "primary_btn", None), False)
        _set_enabled(getattr(card, "add_order_btn", None), False)
    detail = getattr(sessions, "detail_page", None)
    for name in ("btn_start", "btn_pause", "btn_resume", "btn_add_order",
                 "btn_add_deposit", "btn_end"):
        _set_enabled(getattr(detail, name, None), False)
    cafe = getattr(window, "cafe", None)
    for button in _each_button(getattr(cafe, "product_buttons", None)):
        _set_enabled(button, False)
    _set_enabled(getattr(cafe, "close_btn", None), False)
    _set_enabled(getattr(cafe, "clear_btn", None), False)


def _install_main_window() -> None:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module is not None else None
    if cls is None or getattr(cls, "_shiftops_window", False):
        return
    # الطبقات بتتركّب مرتين (استيراد الـ login وبعد الدخول) — القفل على الكلاس
    # بيمنع إن __init__ يتلفّ تاني لو حصل إعادة تحميل للصفحة.
    cls._shiftops_window = True

    original_chip = getattr(cls, "update_top_chip", None)
    if callable(original_chip) and not getattr(original_chip, "_shift_ops", False):

        def update_top_chip(self):
            original_chip(self)
            shift = open_shift_row(self.db)
            has_shift = shift is not None
            try:
                if has_shift:
                    owner = shift_owner(shift)
                    session_revenue, product_revenue = _shift_revenue(
                        self.db, _int(shift["id"])
                    )
                    total = session_revenue + product_revenue
                    self.today_chip.setText(
                        f"وردية {owner} · فتح {_stamp(shift['opened_at'])} · إيراد {money(total)}"
                    )
                    self.today_chip.setToolTip(
                        f"إيراد الوردية من {_full(shift['opened_at'])} — بيتصفّر مع إغلاق الوردية."
                    )
                else:
                    self.today_chip.setText(MESSAGE)
                    self.today_chip.setToolTip(
                        "كل العمليات المالية والجلسات والطلبات محتاجة وردية مفتوحة."
                    )
            except Exception as exc:  # noqa: BLE001 — الهيدر مش يوقف البرنامج
                _log(self.db, "update header chip failed", exc)
            _apply_buttons(self, has_shift)

        _carry(update_top_chip, original_chip)
        update_top_chip._shift_ops = True
        cls.update_top_chip = update_top_chip

    original_init = getattr(cls, "__init__", None)
    if callable(original_init) and not getattr(original_init, "_shift_ops", False):

        def __init__(self, *args, **kwargs):
            original_init(self, *args, **kwargs)
            try:
                # الصفحات بتتحمّل مع بناء النافذة؛ نضمن إنها مغلّفة قبل أول استخدام.
                _install_session_pages()
                _install_band_label()
                _install_reports()
            except Exception as exc:  # noqa: BLE001
                _log(getattr(self, "db", None), "late page patch failed", exc)
            try:
                backfill(self.db)
                backfill_sessions(self.db)
                if callable(getattr(self, "update_top_chip", None)):
                    self.update_top_chip()
                ui21 = sys.modules.get("hossgaming.ui21")
                if ui21 is not None and callable(getattr(ui21, "sync_band", None)):
                    ui21.sync_band(self)
            except Exception as exc:  # noqa: BLE001
                _log(getattr(self, "db", None), "startup shift backfill failed", exc)

        _carry(__init__, original_init)
        __init__._shift_ops = True
        cls.__init__ = __init__


def _install_session_pages() -> None:
    # كل wrapper بيثبت نسخته الأصلية كـ default argument: لو استخدمنا متغير
    # واحد ``original`` في نفس الدالة، آخر إسناد (كافيه) بيستبدل اللي قبله
    # وكل الصفحات تنده على refresh بتاع الكافيه — وده اللي كان بيوقع البرنامج.
    module = sys.modules.get("hossgaming.pages.sessions")
    if module is not None:
        detail_cls = getattr(module, "DeviceDetailPage", None)
        detail_original = (getattr(detail_cls, "refresh", None)
                           if detail_cls is not None else None)
        if callable(detail_original) and not getattr(detail_original, "_shift_ops", False):

            def refresh(self, _original=detail_original):
                _original(self)
                if open_shift_row(getattr(self, "db", None)) is None:
                    for name in ("btn_start", "btn_pause", "btn_resume",
                                 "btn_add_order", "btn_add_deposit", "btn_end"):
                        _set_enabled(getattr(self, name, None), False)

            _carry(refresh, detail_original)
            refresh._shift_ops = True
            detail_cls.refresh = refresh

        card_cls = getattr(module, "DeviceCard", None)
        card_original = (getattr(card_cls, "refresh", None)
                         if card_cls is not None else None)
        if callable(card_original) and not getattr(card_original, "_shift_ops", False):

            def refresh(self, _original=card_original):
                _original(self)
                if open_shift_row(getattr(self, "db", None)) is None:
                    _set_enabled(getattr(self, "primary_btn", None), False)
                    _set_enabled(getattr(self, "add_order_btn", None), False)

            _carry(refresh, card_original)
            refresh._shift_ops = True
            card_cls.refresh = refresh

    module = sys.modules.get("hossgaming.pages.cafe")
    cls = getattr(module, "CafePage", None) if module is not None else None
    cafe_original = getattr(cls, "refresh", None) if cls is not None else None
    if callable(cafe_original) and not getattr(cafe_original, "_shift_ops", False):

        def refresh(self, _original=cafe_original):
            _original(self)
            if open_shift_row(getattr(self, "db", None)) is None:
                for button in _each_button(getattr(self, "product_buttons", None)):
                    _set_enabled(button, False)
                _set_enabled(getattr(self, "close_btn", None), False)
                _set_enabled(getattr(self, "clear_btn", None), False)

        _carry(refresh, cafe_original)
        refresh._shift_ops = True
        cls.refresh = refresh


def _install_band_label() -> None:
    """الشريط بيقول «إيرادات اليوم»، والأرقام بقت على الوردية — نصلّح العنوان."""
    module = sys.modules.get("hossgaming.ui21")
    original = getattr(module, "sync_band", None) if module is not None else None
    if not callable(original) or getattr(original, "_shift_ops", False):
        return

    def sync_band(page):
        result = original(page)
        try:
            card = (getattr(page, "_ui21_cards", None) or {}).get("revenue_today")
            if card is not None and card.title_label.text() != "إيرادات الوردية":
                card.title_label.setText("إيرادات الوردية")
        except Exception:  # noqa: BLE001 — الشريط ما يوقفش الشاشة
            pass
        return result

    _carry(sync_band, original)
    sync_band._shift_ops = True
    module.sync_band = sync_band


def _defer_pages() -> None:
    """``pages.*`` ممكن ما تكونش اتحمّلت وقت التركيب — بنعيد المحاولة."""
    from PySide6.QtCore import QTimer

    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        _install_session_pages()
        _install_band_label()
        try:
            _install_reports()
        except Exception as exc:  # noqa: BLE001
            _log(None, "deferred reports patch failed", exc)
        loaded = all(
            name in sys.modules
            for name in ("hossgaming.pages.sessions", "hossgaming.pages.cafe",
                         "hossgaming.pages.reports")
        )
        if loaded or attempts["n"] >= 40:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


# --------------------------------------------------------------------------- #
# التقارير: عمود «المحصل» + فلترة الورديات على الفترة

def _in_period(row: dict, start: str, end: str) -> bool:
    opened = str(row.get("opened_at") or "")[:10]
    if opened and opened > str(end):
        return False
    closed = str(row.get("closed_at") or "")[:10]
    if closed and str(start) and closed < str(start):
        return False
    return True


def _collected_by_shift(db, shift_ids) -> dict[int, float]:
    ids = [int(value) for value in shift_ids if _int(value) is not None]
    if not ids:
        return {}
    placeholders = ",".join("?" * len(ids))
    kinds = ",".join("?" * len(CASH_IN_KINDS))
    try:
        rows = db._conn.execute(
            f"SELECT shift_id, COALESCE(SUM(amount), 0) FROM cash_movements "
            f"WHERE shift_id IN ({placeholders}) AND kind IN ({kinds}) "
            f"GROUP BY shift_id",
            (*ids, *CASH_IN_KINDS),
        ).fetchall()
    except Exception:
        return {}
    return {int(row[0]): float(row[1] or 0) for row in rows if row[0] is not None}


def _install_reports() -> None:
    from PySide6.QtWidgets import QTableWidgetItem

    module = sys.modules.get("hossgaming.pages.reports")
    cls = getattr(module, "ReportsPage", None) if module is not None else None
    original = getattr(cls, "_populate_report", None) if cls is not None else None
    if not callable(original) or getattr(original, "_shift_ops", False):
        return

    def _populate_report(self, data, start, end):
        shifts = [row for row in (data.get("shifts") or []) if _in_period(row, start, end)]
        filtered = {**data, "shifts": shifts}
        original(self, filtered, start, end)
        table = getattr(self, "shifts_table", None)
        if table is None:
            return
        try:
            headers = []
            for index in range(table.columnCount()):
                item = table.horizontalHeaderItem(index)
                headers.append(item.text() if item is not None else "")
            if "المحصل" not in headers:
                headers.append("المحصل")
                table.setColumnCount(len(headers))
                table.setHorizontalHeaderLabels(headers)
            collected = _collected_by_shift(
                self.db, [row.get("id") for row in shifts]
            )
            for row_index, row in enumerate(shifts):
                if row_index >= table.rowCount():
                    break
                value = collected.get(_int(row.get("id")) or 0, 0.0)
                table.setItem(row_index, len(headers) - 1,
                              QTableWidgetItem(money(value)))
        except Exception as exc:  # noqa: BLE001 — التقرير يظهر حتى لو العمود فشل
            _log(self.db, "shift collected column failed", exc)

    _carry(_populate_report, original)
    _populate_report._shift_ops = True
    cls._populate_report = _populate_report


# --------------------------------------------------------------------------- #
# التركيب


def install() -> None:
    """الـ login بينادي الطبقات مرتين (عند الاستيراد وبعد الدخول).
    كل اللفّات هنا شغّالة أكتر من مرة بأمان، وفتح/قفل الوردية بيتم أول مرة
    تكون فيها ``hossgaming.main_window`` اتحمّلت فعلًا."""
    _wrap_shift_lifecycle()
    _wrap_start_session()
    _wrap_session_state("pause_session", "session_pause")
    _wrap_session_state("resume_session", "session_resume")
    _wrap_end_session()
    for name in GATED_METHODS:
        _gate(name)
    _wrap_dashboard_stats()

    original_initialize = getattr(Database, "initialize", None)
    if callable(original_initialize) and not getattr(original_initialize, "_shift_ops", False):

        def initialize(self):
            original_initialize(self)
            try:
                backfill(self)
                backfill_sessions(self)
            except Exception as exc:  # noqa: BLE001
                _log(self, "initialize backfill failed", exc)

        _carry(initialize, original_initialize)
        initialize._shift_ops = True
        Database.initialize = initialize

    _install_main_window()
    _install_session_pages()
    try:
        _install_reports()
    except Exception as exc:  # noqa: BLE001 — التقارير تتظبط في المحاولة المتأخرة
        _log(None, "reports patch failed", exc)
    _install_band_label()
    if not all(
        name in sys.modules
        for name in ("hossgaming.pages.sessions", "hossgaming.pages.cafe",
                     "hossgaming.pages.reports")
    ):
        _defer_pages()
