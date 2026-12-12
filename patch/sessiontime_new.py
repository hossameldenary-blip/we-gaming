"""وقت بداية الجلسة يدويًا.

أحيانًا العميل يبدأ لعب والكاشير يفتتح الجلسة بعده بنص ساعة. الموديول ده بيضيف
اختيار «تحديد وقت البداية» جوه شاشة بدء الحجز نفسها اللي في البرنامج عشان الوقت
المنسي يحسب، وبيضيف زرار منفصل للمالك يصحح بداية جلسة شغالة بالفعل.

البرنامج بيحسب الجلسة من ``accumulated_seconds`` + الوقت من ``resumed_at``
(الدالة الأصلية ``db.elapsed_seconds``) وما بيقرأش ``started_at`` في الحساب خالص.
فـ تعديل البداية بيحرّك نفس الساعة بنفس القدر بدل ما يبني ساعة تانية: الإيقاف
والاستئناف، السعر الثابت، المدة المحددة، الدفعات المقدمة، الوردية والتقارير كلها
لسه بتشتغل بكودها الأصلي من غير أي تعديل.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, QTime, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .db import (
    ISO_FORMAT,
    Database,
    DatabaseError,
    elapsed_seconds,
    format_duration,
    parse_iso,
    session_charge,
)
from .theme import ask_confirm, show_error, show_info
from .widgets import money

MAX_BACKDATE = timedelta(hours=24)
LOG_TABLE = "session_time_log"

_pending: dict[int, datetime] = {}
_pending_user: dict[int, object] = {}
_manual_cache: dict[int, bool] = {}


def now() -> datetime:
    return datetime.now()


def iso(moment: datetime) -> str:
    return moment.strftime(ISO_FORMAT)


def pretty(moment: datetime) -> str:
    return iso(moment).replace("T", "  ")


# --------------------------------------------------------------------------
# billing math — always through the shipped helpers, never a second copy


def rate_for(db: Database, device_rate: float, booking_type: str) -> tuple[float, float]:
    """The same (hourly, fixed) pair ``Database.start_session`` would store."""
    rates: dict[str, float] = {}
    try:
        rates = db.get_booking_rates()
    except Exception:
        rates = {}
    hourly = float(device_rate or 0.0)
    fixed = 0.0
    if booking_type == "multi":
        hourly = float(rates.get("multi_hourly_rate", hourly) or hourly)
    elif booking_type == "individual":
        hourly = float(rates.get("individual_hourly_rate", hourly) or hourly)
    elif booking_type == "per_visit":
        fixed = float(rates.get("per_visit_rate", 0.0) or 0.0)
    return hourly, fixed


def shifted(session, when: datetime) -> tuple[int, datetime | None]:
    """Where ``accumulated_seconds``/``resumed_at`` must sit so the session starts at ``when``."""
    delta = int((when - parse_iso(session["started_at"])).total_seconds())
    accumulated = int(session["accumulated_seconds"] or 0)
    if session["status"] == "running" and session["resumed_at"]:
        return accumulated, parse_iso(session["resumed_at"]) + timedelta(seconds=delta)
    return accumulated - delta, None


def projected_seconds(session, when: datetime) -> int:
    """Seconds the shipped clock would bill for ``session`` if it started at ``when``.
    ``-1`` means the time would break the clock (negative or stopped at zero)."""
    accumulated, resumed = shifted(session, when)
    if accumulated < 0 or (resumed is not None and resumed > now()):
        return -1
    view = dict(session)
    view["accumulated_seconds"] = accumulated
    view["resumed_at"] = iso(resumed) if resumed is not None else None
    return elapsed_seconds(view, now())


def charge_of(session, seconds: int) -> float:
    return session_charge(
        seconds,
        float(session["hourly_rate"] or 0.0),
        str(session["booking_type"]),
        float(session["fixed_charge"] or 0.0),
    )


def validate(session, when: datetime) -> str:
    if when > now():
        return "وقت البداية لا يمكن أن يكون في المستقبل."
    if now() - when > MAX_BACKDATE:
        return "وقت البداية أقدم من 24 ساعة — اختار وقت أقرب."
    if session is not None:
        if projected_seconds(session, when) < 0:
            return "الوقت الجديد بعد آخر نشاط للجلسة، وهيخلي المدة سالبة."
        if when < parse_iso(session["started_at"]) - MAX_BACKDATE:
            return "الوقت الجديد أبعد من 24 ساعة من بداية الجلسة الحالية."
    return ""


# --------------------------------------------------------------------------
# operations log


def ensure_log(db: Database) -> None:
    db._conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {LOG_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            device_id INTEGER NOT NULL,
            action TEXT NOT NULL,
            old_started_at TEXT,
            new_started_at TEXT NOT NULL,
            delta_seconds INTEGER NOT NULL DEFAULT 0,
            user_id INTEGER,
            username TEXT,
            note TEXT,
            created_at TEXT NOT NULL
        )
        """
    )


def log_change(db, session_id, device_id, action, old, new, user) -> None:
    ensure_log(db)
    db._conn.execute(
        f"""
        INSERT INTO {LOG_TABLE} (
            session_id, device_id, action, old_started_at, new_started_at,
            delta_seconds, user_id, username, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(session_id),
            int(device_id),
            action,
            iso(old) if old else None,
            iso(new),
            int((new - old).total_seconds()) if old else 0,
            int(user.id) if user is not None else None,
            str(getattr(user, "username", "") or ""),
            "بداية يدوية عند فتح الجلسة" if action == "manual_start"
            else "تعديل بداية جلسة مفتوحة",
            iso(now()),
        ),
    )


def was_manual(db: Database, session_id: int) -> bool:
    session_id = int(session_id)
    if session_id in _manual_cache:
        return _manual_cache[session_id]
    ensure_log(db)
    found = db._conn.execute(
        f"SELECT 1 FROM {LOG_TABLE} WHERE session_id = ? LIMIT 1", (session_id,)
    ).fetchone() is not None
    _manual_cache[session_id] = found
    return found


def apply_start(db: Database, session, when: datetime, user, action: str) -> int:
    """Move a session's start to ``when``; returns the seconds added to its clock."""
    old = parse_iso(session["started_at"])
    if when > now():
        raise DatabaseError("وقت البداية لا يمكن أن يكون في المستقبل.")
    if projected_seconds(session, when) < 0:
        raise DatabaseError("الوقت الجديد هيخلي مدة الجلسة سالبة أو صفر.")
    accumulated, resumed = shifted(session, when)
    stamp = iso(when)
    db._conn.execute(
        "UPDATE sessions SET started_at = ?, accumulated_seconds = ?, resumed_at = ?"
        " WHERE id = ?",
        (stamp, int(accumulated), iso(resumed) if resumed else None, int(session["id"])),
    )
    db._conn.execute(
        "UPDATE device_tabs SET opened_at = ? WHERE session_id = ? AND status = 'open'",
        (stamp, int(session["id"])),
    )
    log_change(db, int(session["id"]), int(session["device_id"]), action, old, when, user)
    db._conn.commit()
    _manual_cache[int(session["id"])] = True
    return int((old - when).total_seconds())


def schedule_start(device_id: int, when: datetime, user=None) -> None:
    """يخلي أول ``Database.start_session`` على الجهاز يبدأ الساعة ``when``.

    نفس المسار اللي «تحديد وقت البداية» في شاشة بدء الحجز بيمشي فيه: القيمة
    بتتقرأ جوه الـ wrapper وتتطبق على الجلسة اللي لسه اتفتحت.
    """
    _pending[int(device_id)] = when
    _pending_user[int(device_id)] = user


def cancel_start(device_id: int) -> None:
    _pending.pop(int(device_id), None)
    _pending_user.pop(int(device_id), None)


def user_of(widget):
    node = widget
    while node is not None:
        candidate = getattr(node, "user", None)
        if candidate is not None and hasattr(candidate, "id"):
            return candidate
        node = node.parent() if hasattr(node, "parent") else None
    return None


def _dress(window) -> None:
    try:
        from . import glass

        glass.decorate(window)
    except Exception:
        pass


# --------------------------------------------------------------------------
# «تحديد وقت البداية» inside the shipped start-session dialog


def _chosen(dialog):
    check = getattr(dialog, "_time_check", None)
    edit = getattr(dialog, "_time_edit", None)
    if check is None or edit is None or not check.isChecked():
        return None
    return edit.dateTime().toPython()


def _find_form(dialog):
    """The app's own form inside the dialog — the glass shell wraps the content
    in extra frames, so walk widgets as well as nested layouts."""
    best = None
    stack = [dialog.layout()]
    seen: set[int] = set()
    while stack:
        layout = stack.pop()
        if layout is None or id(layout) in seen:
            continue
        seen.add(id(layout))
        if isinstance(layout, QFormLayout) and (best is None or layout.rowCount() > best.rowCount()):
            best = layout
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is None:
                continue
            if item.layout() is not None:
                stack.append(item.layout())
            if item.widget() is not None and item.widget().layout() is not None:
                stack.append(item.widget().layout())
    return best


def _refresh_hint(dialog) -> None:
    hint = getattr(dialog, "_time_hint", None)
    if hint is None:
        return
    when = _chosen(dialog)
    if when is None:
        hint.setText("الافتراضي: البدء دلوقتي — نفس طريقتك المعتادة.")
        return
    problem = validate(None, when)
    if problem:
        hint.setText(problem)
        return
    seconds = max(0, int((now() - when).total_seconds()))
    combo = getattr(dialog, "booking_type_combo", None)
    booking = combo.currentData() if combo is not None else "hourly"
    hourly, fixed = rate_for(dialog.db, getattr(dialog, "device_rate", 0.0), booking)
    label = "السعر ثابت — الحجز بالمباراة" if booking == "per_visit" else money(session_charge(seconds, hourly, booking, fixed))
    hint.setText(
        f"هيتم احتساب {format_duration(seconds)} من وقت البداية  ·  {label}"
    )


class _PaddedSpinBox(QSpinBox):
    def textFromValue(self, value: int) -> str:
        return f"{int(value):02d}"


class StartPicker(QWidget):
    """ساعة وجمبها دقايق وبعدهم التاريخ — بدل سطر QDateTimeEdit واحد ترقيمله ملخبط.

    بيدي نفس الواجهة اللي الكود مستخدمها: ``dateTime()`` و``setDateTime()`` وإشارة
    ``dateTimeChanged`` وحدود ``setMinimumDateTime`` / ``setMaximumDateTime``.
    """

    dateTimeChanged = Signal()

    def __init__(self, value: QDateTime | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._min: QDateTime | None = None
        self._max: QDateTime | None = None
        self._busy = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)

        self.hour_edit = _PaddedSpinBox(self)
        self.hour_edit.setRange(0, 23)
        self.hour_edit.setSuffix(" ساعة")
        self.hour_edit.setMinimumWidth(96)
        self.minute_edit = _PaddedSpinBox(self)
        self.minute_edit.setRange(0, 59)
        self.minute_edit.setSuffix(" دقيقة")
        self.minute_edit.setMinimumWidth(104)
        self.date_edit = QDateEdit(self)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setMinimumWidth(124)

        row.addWidget(self.hour_edit)
        row.addWidget(self.minute_edit)
        row.addWidget(self.date_edit)
        row.addStretch(1)

        self.hour_edit.valueChanged.connect(self._changed)
        self.minute_edit.valueChanged.connect(self._changed)
        self.date_edit.dateChanged.connect(self._changed)

        if value is not None:
            self.setDateTime(value)

    def dateTime(self) -> QDateTime:
        return QDateTime(self.date_edit.date(), QTime(self.hour_edit.value(), self.minute_edit.value()))

    def setDateTime(self, value: QDateTime) -> None:
        before = self.dateTime()
        self._busy = True
        try:
            self.date_edit.setDate(value.date())
            self.hour_edit.setValue(value.time().hour())
            self.minute_edit.setValue(value.time().minute())
        finally:
            self._busy = False
        if before != self.dateTime():
            self.dateTimeChanged.emit()

    def setMinimumDateTime(self, value: QDateTime) -> None:
        self._min = value
        self.date_edit.setMinimumDate(value.date())
        self._clamp()

    def setMaximumDateTime(self, value: QDateTime) -> None:
        self._max = value
        self.date_edit.setMaximumDate(value.date())
        self._clamp()

    def _changed(self, *_ignored) -> None:
        if self._busy:
            return
        self._clamp()
        self.dateTimeChanged.emit()

    def _clamp(self) -> None:
        value = self.dateTime()
        if self._max is not None and value > self._max:
            self.setDateTime(self._max)
        elif self._min is not None and value < self._min:
            self.setDateTime(self._min)


def _add_time_row(dialog) -> None:
    form = _find_form(dialog)
    if form is None:
        return

    row = QWidget(dialog)
    column = QVBoxLayout(row)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(4)

    line = QHBoxLayout()
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    check = QCheckBox("تحديد وقت البداية")
    check.setObjectName("SessionTimeManual")
    edit = StartPicker(QDateTime.currentDateTime(), row)
    edit.setObjectName("SessionTimeStart")
    edit.setMinimumDateTime(QDateTime(now() - MAX_BACKDATE))
    edit.setMaximumDateTime(QDateTime.currentDateTime())
    edit.setEnabled(False)
    edit.setMinimumWidth(330)
    line.addWidget(check)
    line.addWidget(edit, 1)
    line.addStretch(1)
    column.addLayout(line)

    hint = QLabel("")
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    column.addWidget(hint)

    form.addRow("بداية الجلسة", row)
    dialog._time_check = check
    dialog._time_edit = edit
    dialog._time_hint = hint

    check.toggled.connect(lambda on: (edit.setEnabled(on), _refresh_hint(dialog)))
    edit.dateTimeChanged.connect(lambda _=None: _refresh_hint(dialog))
    combo = getattr(dialog, "booking_type_combo", None)
    if combo is not None:
        combo.currentIndexChanged.connect(lambda _=None: _refresh_hint(dialog))
    _refresh_hint(dialog)


def _patch_start_dialog(sessions) -> None:
    cls = sessions.StartSessionDialog
    if getattr(cls, "_sessiontime_patched", False):
        return
    original_init = cls.__init__
    original_accept = cls._accept_booking

    def __init__(self, *args, **kwargs) -> None:
        original_init(self, *args, **kwargs)
        try:
            _add_time_row(self)
        except Exception:
            pass

    def _accept_booking(self) -> None:
        when = _chosen(self)
        if when is not None:
            problem = validate(None, when)
            if problem:
                show_error(self, problem, "وقت البداية")
                return
            try:
                shift = self.db.get_open_shift()
            except Exception:
                shift = None
            if shift is not None and when < parse_iso(shift["opened_at"]):
                if not ask_confirm(
                    self,
                    "وقت البداية المختار قبل بداية الوردية الحالية، فهيتم احتسابه على"
                    " الوردية دي.\n\nتكمل؟",
                    "تأكيد وقت البداية",
                ):
                    return
        device_id = int(self.device_id)
        _pending.pop(device_id, None)
        _pending_user.pop(device_id, None)
        original_accept(self)
        if when is not None and self.result() == QDialog.DialogCode.Accepted:
            _pending[device_id] = when
            _pending_user[device_id] = user_of(self)

    __init__._sessiontime = True
    _accept_booking._sessiontime = True
    cls.__init__ = __init__
    cls._accept_booking = _accept_booking
    cls._sessiontime_patched = True


# --------------------------------------------------------------------------
# correcting a start that is already running (owner only, separate action)


def _edit_start(page) -> None:
    session = page.db.get_open_session(page.device_id)
    if session is None:
        show_info(page, "لا توجد جلسة مفتوحة على الجهاز ده.", "تعديل وقت البداية")
        return
    user = getattr(page, "user", None) or user_of(page)
    if user is None or not user.can_edit_devices():
        show_error(page, "تعديل بداية جلسة شغالة للمالك فقط.", "تعديل وقت البداية")
        return

    current = parse_iso(session["started_at"])
    dialog = QDialog(page)
    dialog.setWindowTitle("تعديل وقت البداية")
    dialog.setMinimumWidth(400)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)
    form = QFormLayout()
    form.setSpacing(8)
    edit = StartPicker(QDateTime(current), dialog)
    edit.setMinimumDateTime(QDateTime(max(now() - MAX_BACKDATE, current - MAX_BACKDATE)))
    edit.setMaximumDateTime(QDateTime.currentDateTime())
    form.addRow("البداية الحالية", QLabel(pretty(current)))
    form.addRow("البداية الجديدة", edit)
    layout.addLayout(form)
    hint = QLabel("")
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("تأكيد")
    buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("kind", "success")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("إلغاء")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    def preview() -> None:
        when = edit.dateTime().toPython()
        problem = validate(session, when)
        if problem:
            hint.setText(problem)
            return
        seconds = projected_seconds(session, when)
        extra = "  ·  السعر ثابت (حجز بالمباراة)" if session["booking_type"] == "per_visit" else ""
        hint.setText(
            f"المدة هتبقى {format_duration(seconds)}"
            f"  ·  تكلفة اللعب {money(charge_of(session, seconds))}{extra}"
        )

    edit.dateTimeChanged.connect(lambda _=None: preview())
    preview()
    _dress(dialog)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return

    when = edit.dateTime().toPython()
    problem = validate(session, when)
    if problem:
        show_error(page, problem, "تعديل وقت البداية")
        return
    seconds = projected_seconds(session, when)
    if not ask_confirm(
        page,
        f"من {pretty(current)}  ←  إلى {pretty(when)}\n"
        f"المدة بعد التعديل: {format_duration(seconds)}\n"
        f"تكلفة اللعب: {money(charge_of(session, seconds))}\n\n"
        "التعديل بيتسجل في سجل العمليات. تأكيد؟",
        "تعديل وقت البداية",
    ):
        return
    try:
        apply_start(page.db, session, when, user, "edit_start")
    except DatabaseError as exc:
        show_error(page, str(exc), "تعديل وقت البداية")
        return
    page.refresh()
    page.changed.emit()


def _mark_manual(page) -> None:
    label = getattr(page, "sess_start", None)
    session = page.db.get_open_session(page.device_id)
    if label is None or session is None:
        return
    text = f"بداية الجلسة: {str(session['started_at']).replace('T', '  ')}"
    if was_manual(page.db, int(session["id"])):
        text += "  (بداية يدوية)"
    label.setText(text)


def _patch_detail_page(sessions) -> None:
    cls = sessions.DeviceDetailPage
    if getattr(cls, "_sessiontime_patched", False):
        return
    original_init = cls.__init__
    original_refresh = cls.refresh

    def __init__(self, *args, **kwargs) -> None:
        original_init(self, *args, **kwargs)
        self._time_button = None
        try:
            layout = self.btn_start.parentWidget().layout()
            button = QPushButton("تعديل وقت البداية")
            button.setObjectName("SessionTimeEdit")
            button.setProperty("kind", "primary")
            button.clicked.connect(lambda: _edit_start(self))
            index = layout.indexOf(self.btn_end)
            layout.insertWidget(layout.count() if index < 0 else index + 1, button)
            self._time_button = button
        except Exception:
            pass

    def refresh(self) -> None:
        original_refresh(self)
        try:
            open_session = self.db.get_open_session(self.device_id)
            if self._time_button is not None:
                self._time_button.setVisible(open_session is not None)
            if open_session is not None:
                _mark_manual(self)
        except Exception:
            pass

    __init__._sessiontime = True
    refresh._sessiontime = True
    cls.__init__ = __init__
    cls.refresh = refresh
    cls._sessiontime_patched = True


# --------------------------------------------------------------------------
# the printed invoice keeps the real start time


def _patch_receipt(sessions) -> None:
    original = getattr(sessions, "print_receipt", None)
    if original is None or getattr(original, "_sessiontime", False):
        return

    def print_receipt(parent, db, title, details, items, total, paid):
        try:
            if "جلسة" in str(title) and isinstance(details, list) and details:
                if not any("بداية" in str(entry[0]) for entry in details):
                    session_id = None
                    position = 0
                    for index, entry in enumerate(details):
                        if "رقم الجلسة" in str(entry[0]):
                            digits = "".join(ch for ch in str(entry[1]) if ch.isdigit())
                            session_id = int(digits) if digits else None
                            position = index + 1
                            break
                    if session_id is not None:
                        row = db._conn.execute(
                            "SELECT started_at FROM sessions WHERE id = ?", (session_id,)
                        ).fetchone()
                        if row is not None and row[0]:
                            details = list(details)
                            details.insert(
                                position, ("بداية الجلسة", str(row[0]).replace("T", "  "))
                            )
        except Exception:
            pass
        return original(parent, db, title, details, items, total, paid)

    print_receipt._sessiontime = True
    sessions.print_receipt = print_receipt


# --------------------------------------------------------------------------
# the write path


def _patch_database() -> None:
    original = Database.start_session
    if not getattr(original, "_sessiontime", False):

        def start_session(self, device_id, *args, **kwargs):
            key = int(device_id)
            when = _pending.pop(key, None)
            user = _pending_user.pop(key, None)
            row = original(self, key, *args, **kwargs)
            if when is None or row is None:
                return row
            try:
                apply_start(self, row, when, user, "manual_start")
            except Exception:
                show_info(None, "الجلسة اتفتحت بتوقيت الوقت الحالي — تعديل وقت البداية ما كملش.",
                          "وقت البداية")
            return row

        start_session._sessiontime = True
        Database.start_session = start_session

    bootstrap = Database.initialize
    if not getattr(bootstrap, "_sessiontime", False):

        def initialize(self) -> None:
            bootstrap(self)
            try:
                ensure_log(self)
                self._conn.commit()
            except Exception:
                pass

        initialize._sessiontime = True
        Database.initialize = initialize


_deferred: set[int] = set()


def _defer_until_pages_exist() -> None:
    """``pages.sessions`` is only imported by ``main_window`` — retry once the
    main window is built if we were hooked earlier than that."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _deferred or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs) -> None:
        original(self, *args, **kwargs)
        install()

    cls.__init__ = __init__
    _deferred.add(id(cls))


def install() -> None:
    """Hook the shipped session machinery. Safe to call more than once."""
    _patch_database()
    sessions = sys.modules.get("hossgaming.pages.sessions")
    if sessions is None or not hasattr(sessions, "StartSessionDialog"):
        _defer_until_pages_exist()
        return
    _patch_start_dialog(sessions)
    _patch_detail_page(sessions)
    _patch_receipt(sessions)
