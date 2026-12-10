"""تحديث 2.0: عدد اللاعبين لكل جلسة، وموعد قفل أوتوماتيك للغرفة.

حاجتين ناقصتين من الاستخدام اليومي للمحل:

1. الجلسة ما بتسجلش كام لاعب داخل الغرفة. ``sessions`` بقى فيه عمود جديد
   ``player_count`` (ترحيل مضاف ``ALTER TABLE ... ADD COLUMN`` بس، بعد نسخة
   احتياطية، وعمود NULL-able فأي جلسة قديمة بتفضل زي ما هي). الرقم بيتحدد في
   شاشة «بدء حجز» نفسها جنب اسم العميل، وبيظهر كشارة على كارت الغرفة وفي سطر
   جوه تفاصيل الجلسة. النقل بين الغرف (roomflow) بياخد السطر كله معاه فالرقم
   بيفضل موجود.

2. «ممكن أوضة تطلع وأنا انسي أقفلها ك حساب». الغرفة بتقفل نفسها في موعد بيحدده
   المالك: بنكتب في ``sessions.duration_seconds`` — نفس العمود اللي البرنامج
   بيقراه في ``SessionsPage._expire_fixed_sessions`` ويقفل الجلسة عن طريق
   ``Database.end_session`` ويطلع الفاتورة. أي منطق فاتورة أو وقت أو حساب ما
   اتلمسش؛ إحنا بنحرّك عمود موجود بس. الحوار فيه التلات حالات في نفس الشاشة:
   ساعة معيّنة، مدة من دلوقتي، أو إلغاء الموعد يرجّع الجلسة مفتوحة.

الترحيل والنسخ الاحتياطي آمنين للإعادة: كل دالة بيسأل العمود موجود ولا لأ الأول.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime
from PySide6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .db import Database, elapsed_seconds, format_duration
from .theme import show_error, show_info
from .widgets import money

MODULE_NAME = "roomplus"
PLAYERS_COLUMN = "player_count"
MIN_PLAYERS = 1
MAX_PLAYERS = 8

DEADLINE_BUTTON = "SessionDeadline"
DEADLINE_TEXT = "تحديد موعد"
EXTRAS_ROW = "RoomExtrasRow"
ROW_HEIGHT = 24
CARD_CHIP_NAME = "DevicePlayers"

_pending_players: dict[int, int] = {}
_migrated: set[int] = set()


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def _carry_marks(wrapped, original) -> None:
    """بنقل علامات الملفات التانية (``_sessiontime`` وما شابه) بعد اللف."""
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


def now() -> datetime:
    return datetime.now()


# --------------------------------------------------------------------------
# قاعدة البيانات


def has_players_column(db) -> bool:
    try:
        return PLAYERS_COLUMN in {
            str(row[1]) for row in db._conn.execute("PRAGMA table_info(sessions)")
        }
    except Exception:
        return False


def ensure_columns(db) -> None:
    """عمود ``player_count`` لوحده، بعد نسخة احتياطية — مرة واحدة لكل قاعدة."""
    if id(db) in _migrated or has_players_column(db):
        _migrated.add(id(db))
        return
    _migrated.add(id(db))
    try:
        from . import premium

        premium.create_backup(db)
    except Exception as exc:
        # العمود مضاف وNULL-able، فالمكان ده مسامح: أحسن ما يقفل الميزة كلها.
        _log("backup before migration failed:", exc)
    try:
        db._conn.execute(f"ALTER TABLE sessions ADD COLUMN {PLAYERS_COLUMN} INTEGER")
        db._conn.commit()
        _log(f"added sessions.{PLAYERS_COLUMN}")
    except Exception as exc:
        _log("players column failed:", exc)


def players_of(session) -> int | None:
    if session is None:
        return None
    try:
        value = session[PLAYERS_COLUMN]
    except Exception:
        return None
    if value is None:
        return None
    try:
        count = int(value)
    except (TypeError, ValueError):
        return None
    return count if count > 0 else None


def players_text(count: int | None) -> str:
    if count is None:
        return "غير محدد"
    if count == 1:
        return "لاعب واحد"
    return f"{count} لاعبين"


def set_players(db, session_id: int, count: int) -> None:
    ensure_columns(db)
    if not has_players_column(db):
        return
    db._conn.execute(
        f"UPDATE sessions SET {PLAYERS_COLUMN} = ? WHERE id = ?",
        (max(MIN_PLAYERS, min(MAX_PLAYERS, int(count))), int(session_id)),
    )
    db._conn.commit()


def duration_of(session) -> int | None:
    try:
        value = session["duration_seconds"]
    except Exception:
        return None
    return None if value is None else int(value)


def remaining_seconds(session) -> int | None:
    """كام فاضل على الموعد — بالساعة دي، من غير ما نحتسب وقت الإيقاف."""
    duration = duration_of(session)
    if duration is None:
        return None
    try:
        return int(duration) - int(elapsed_seconds(session))
    except Exception:
        return None


def deadline_moment(session) -> datetime | None:
    remaining = remaining_seconds(session)
    if remaining is None:
        return None
    return now() + timedelta(seconds=remaining)


def deadline_text(session) -> str:
    moment = deadline_moment(session)
    if moment is None:
        return "بدون موعد"
    remaining = int(remaining_seconds(session) or 0)
    if remaining <= 0:
        return "حان موعده الآن"
    return f"{moment.strftime('%H:%M')}  ·  باقي {format_duration(remaining)}"


def extras_text(session) -> str:
    return f"{players_text(players_of(session))}  ·  {deadline_text(session)}"


def set_deadline(db, session_id: int, seconds: int | None) -> None:
    db._conn.execute(
        "UPDATE sessions SET duration_seconds = ? WHERE id = ?",
        (None if seconds is None else max(1, int(seconds)), int(session_id)),
    )
    db._conn.commit()


# --------------------------------------------------------------------------
# أدوات الواجهة


def _walk_layouts(root_layout):
    stack = [root_layout]
    seen: set[int] = set()
    while stack:
        layout = stack.pop()
        if layout is None or id(layout) in seen:
            continue
        seen.add(id(layout))
        yield layout
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is None:
                continue
            if item.layout() is not None:
                stack.append(item.layout())
            if item.widget() is not None and item.widget().layout() is not None:
                stack.append(item.widget().layout())


def _find_form(dialog):
    best = None
    for layout in _walk_layouts(dialog.layout()):
        if isinstance(layout, QFormLayout) and (
            best is None or layout.rowCount() > best.rowCount()
        ):
            best = layout
    return best


def _box_with(card, names=()):
    """ الحاوية الفرعية اللي فيها الشارات — نفس طريقة roomui."""
    outer = card.layout()
    if outer is None:
        return None
    for index in range(outer.count()):
        box = outer.itemAt(index).layout()
        if box is None:
            continue
        found = set()
        for step in range(box.count()):
            widget = box.itemAt(step).widget()
            if widget is not None:
                found.add(widget.objectName())
        if found & set(names):
            return box
    return None


def _session_of(page):
    try:
        return page.db.get_open_session(int(page.device_id))
    except Exception:
        return None


# --------------------------------------------------------------------------
# 1) عدد اللاعبين في شاشة بدء الحجز


def _add_players_row(dialog) -> None:
    form = _find_form(dialog)
    if form is None or not hasattr(dialog, "customer_edit"):
        return
    if getattr(dialog, "players_spin", None) is not None:
        return

    spin = QSpinBox(dialog)
    spin.setObjectName("SessionPlayers")
    spin.setRange(MIN_PLAYERS, MAX_PLAYERS)
    spin.setValue(MIN_PLAYERS)
    spin.setSuffix(" لاعب")
    spin.setToolTip(f"عدد اللاعبين في الغرفة ({MIN_PLAYERS}-{MAX_PLAYERS})")

    position = form.rowCount()
    for row in range(form.rowCount()):
        item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if item is not None and item.widget() is dialog.customer_edit:
            position = row + 1
            break
    form.insertRow(position, "عدد اللاعبين", spin)
    dialog.players_spin = spin


def _patch_start_dialog(sessions) -> None:
    cls = sessions.StartSessionDialog
    if getattr(cls, "_roomplus_patched", False):
        return
    original_init = cls.__init__
    original_values = cls.values

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _add_players_row(self)
        except Exception as exc:
            _log("players row failed:", exc)

    def values(self, *args, **kwargs):
        result = original_values(self, *args, **kwargs)
        try:
            spin = getattr(self, "players_spin", None)
            if spin is not None and getattr(self, "device_id", None) is not None:
                _pending_players[int(self.device_id)] = int(spin.value())
        except Exception as exc:
            _log("players capture failed:", exc)
        return result

    _carry_marks(__init__, original_init)
    _carry_marks(values, original_values)
    cls.__init__ = __init__
    cls.values = values
    cls._roomplus_patched = True


# --------------------------------------------------------------------------
# 2) شارة عدد اللاعبين على كارت الغرفة + تلميح الموعد


def _sync_card(card) -> None:
    try:
        session = card.db.get_open_session(int(card.device_id))
    except Exception:
        return
    box = _box_with(card, names=("DeviceCategory",))
    chip = card.findChild(QLabel, CARD_CHIP_NAME)
    if box is not None and chip is None:
        chip = QLabel(card)
        chip.setObjectName(CARD_CHIP_NAME)
        position = box.count()
        for index in range(box.count()):
            widget = box.itemAt(index).widget()
            if widget is not None and widget.objectName() == "DeviceCategory":
                position = index + 1
                break
        box.insertWidget(position, chip)
    if chip is not None:
        text = players_text(players_of(session))
        if chip.text() != text:
            chip.setText(text)
        chip.setVisible(players_of(session) is not None)
    remaining = remaining_seconds(session)
    hint = ""
    if remaining is not None:
        hint = f"موعد القفل: {deadline_text(session)}"
    if hint and card.toolTip() != hint:
        card.setToolTip(hint)
    elif not hint and card.toolTip():
        card.setToolTip("")


def _wrap_card(card_class) -> None:
    original_refresh = card_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _sync_card(self)
        except Exception as exc:
            _log("card chip failed:", exc)
        return result

    _carry_marks(refresh, original_refresh)
    card_class.refresh = refresh
    card_class._roomplus_card = True


# --------------------------------------------------------------------------
# 3) سطر واحد للاعبين والموعد جوه تفاصيل الجلسة
#
# صفحة التفاصيل متاح لها 699 بكسل في نافذة المحل، وسطر «معلومات الجلسة»
# نفسه مليان labels — فسطرين جدد (52 بكسل) كانوا بيخلّوا أول سطر ورا الساعة
# ينقطع. سطر واحد بطول بقية السطور بيدي نفس المعلومتين من غير ما يزحزح حاجة.


def _session_card(page):
    for frame in page.findChildren(QFrame):
        box = frame.layout()
        if box is None or box.count() == 0:
            continue
        first = box.itemAt(0).widget()
        if first is not None and first.text() == "معلومات الجلسة":
            return frame
    return None


def _extras_row(page, create: bool):
    row = page.findChild(QWidget, EXTRAS_ROW)
    if row is not None or not create:
        return row
    card = _session_card(page)
    if card is None:
        return None
    row = QWidget(card)
    row.setObjectName(EXTRAS_ROW)
    row.setFixedHeight(ROW_HEIGHT)
    line = QHBoxLayout(row)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(6)
    title = QLabel("اللاعبون والموعد", row)
    title.setObjectName("RoomInfoCaption")
    value = QLabel("", row)
    value.setObjectName("RoomInfoValue")
    value.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    value.setStyleSheet("font-size: 12px; color: #dbe7ff;")
    button = QPushButton(DEADLINE_TEXT, row)
    button.setObjectName(DEADLINE_BUTTON)
    button.setProperty("kind", "ghost")
    button.setFixedHeight(ROW_HEIGHT)
    button.setStyleSheet("QPushButton { min-height: 0px; padding: 2px 10px; }")
    button.clicked.connect(lambda _=False, target=page: _open_deadline(target))
    line.addWidget(title)
    line.addWidget(value, 1)
    line.addWidget(button)
    row.value_label = value
    row.action_button = button
    card.layout().addWidget(row)
    return row


def _add_detail_rows(page) -> None:
    _extras_row(page, True)
    _sync_detail(page)


def _sync_detail(page) -> None:
    row = _extras_row(page, False)
    if row is None:
        return
    session = _session_of(page)
    row.value_label.setText(extras_text(session))
    row.setVisible(session is not None)
    button = getattr(row, "action_button", None)
    if button is not None:
        owner = bool(getattr(page.user, "can_edit_devices", lambda: False)())
        button.setEnabled(session is not None and owner)
        button.setVisible(owner)
        button.setText("تغيير الموعد" if duration_of(session) is not None
                       else DEADLINE_TEXT)


# --------------------------------------------------------------------------
# 4) حوار موعد القفل (للمالك فقط)


def _room_name(db, device_id: int, session=None) -> str:
    try:
        if session is not None:
            snapshot = session["device_name_snapshot"]
            if snapshot:
                return str(snapshot)
    except Exception:
        pass
    try:
        return str(db.get_device(int(device_id))["name"])
    except Exception:
        return "الغرفة"


def _deadline_dialog(page, session) -> None:
    dialog = QDialog(page)
    dialog.setWindowTitle("موعد قفل الغرفة")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)

    title = QLabel(
        f"{_room_name(page.db, page.device_id, session)}  ·  {deadline_text(session)}"
    )
    title.setObjectName("RoomSectionTitle")
    layout.addWidget(title)

    form = QFormLayout()
    form.setSpacing(8)
    mode = QComboBox(dialog)
    mode.setObjectName("RoomDeadlineMode")
    mode.addItem("بدون موعد (تفضل مفتوحة)", "none")
    mode.addItem("ساعة معينة", "clock")
    mode.addItem("مدة من دلوقتي", "span")
    form.addRow("طريقة التحديد", mode)

    clock = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600), dialog)
    clock.setObjectName("RoomDeadlineClock")
    clock.setDisplayFormat("yyyy-MM-dd  HH:mm")
    clock.setCalendarPopup(True)
    clock.setMinimumDateTime(QDateTime.currentDateTime().addSecs(60))
    clock.setEnabled(False)
    form.addRow("تقفل الساعة", clock)

    span_row = QWidget(dialog)
    span_line = QHBoxLayout(span_row)
    span_line.setContentsMargins(0, 0, 0, 0)
    span_line.setSpacing(6)
    hours = QSpinBox(span_row)
    hours.setObjectName("RoomDeadlineHours")
    hours.setRange(0, 23)
    hours.setValue(1)
    hours.setSuffix(" ساعة")
    minutes = QSpinBox(span_row)
    minutes.setObjectName("RoomDeadlineMinutes")
    minutes.setRange(0, 59)
    minutes.setSingleStep(5)
    minutes.setSuffix(" دقيقة")
    span_line.addWidget(hours)
    span_line.addWidget(minutes)
    span_line.addStretch(1)
    span_row.setEnabled(False)
    form.addRow("مدة من دلوقتي", span_row)
    layout.addLayout(form)

    hint = QLabel("")
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    layout.addWidget(hint)

    def refresh_hint() -> None:
        chosen = mode.currentData()
        if chosen == "none":
            hint.setText("الموعد اتلغى: الغرفة هتفضل مفتوحة لحد ما تقفلها بنفسك.")
            return
        seconds = _chosen_seconds(mode, clock, hours, minutes)
        if seconds is None:
            hint.setText("لازم تختار وقت في المستقبل.")
            return
        end = now() + timedelta(seconds=seconds)
        played = int(elapsed_seconds(session))
        hint.setText(
            f"الجلسة دي لسه {format_duration(played)}.\n"
            f"هتقفل لوحدها الساعة {end.strftime('%H:%M')} من يوم {end.strftime('%Y-%m-%d')} "
            f"بعد {format_duration(seconds)} من دلوقتي، والفاتورة بتاعتها هتطلع أوتوماتيك "
            f"بالسعر {money(float(session['hourly_rate']))}/ساعة."
        )

    def on_mode(index: int) -> None:
        chosen = mode.currentData()
        clock.setEnabled(chosen == "clock")
        span_row.setEnabled(chosen == "span")
        refresh_hint()

    mode.currentIndexChanged.connect(on_mode)
    clock.dateTimeChanged.connect(refresh_hint)
    hours.valueChanged.connect(refresh_hint)
    minutes.valueChanged.connect(refresh_hint)
    on_mode(0)

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("تأكيد")
    buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("kind", "success")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("إلغاء")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    try:
        from . import glass

        glass.decorate(dialog)
    except Exception:
        pass

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    chosen = mode.currentData()
    if chosen == "none":
        seconds = None
    else:
        seconds = _chosen_seconds(mode, clock, hours, minutes)
        if seconds is None:
            show_error(dialog, "لازم تختار وقت في المستقبل.", "موعد قفل الغرفة")
            return
    _apply_deadline(page, session, seconds)


def _chosen_seconds(mode, clock, hours, minutes) -> int | None:
    """المدة اللي هتتكتب في duration_seconds = اللي فات + اللي فاضل."""
    chosen = mode.currentData()
    if chosen == "none":
        return 0
    if chosen == "span":
        remaining = int(hours.value()) * 3600 + int(minutes.value()) * 60
    else:
        moment = clock.dateTime().toPython()
        remaining = int((moment - now()).total_seconds())
    if remaining <= 0:
        return None
    return remaining


def _apply_deadline(page, session, seconds: int | None) -> None:
    db = page.db
    played = int(elapsed_seconds(session))
    total = None if seconds is None else played + seconds
    try:
        set_deadline(db, int(session["id"]), total)
    except Exception as exc:
        show_error(page, f"مش قادر يحدد الموعد: {exc}", "موعد قفل الغرفة")
        return
    try:
        from . import premium

        room = _room_name(db, page.device_id, session)
        detail = (f"موعد قفل {room}: قفل مفتوح" if total is None else
                  f"موعد قفل {room}: بعد {format_duration(seconds)} من دلوقتي")
        premium.record_activity(db, "session", detail, "session",
                                int(session["id"]), page.user)
    except Exception as exc:
        _log("activity log failed:", exc)
    show_info(
        page,
        "الغرفة هتقفل نفسها في الموعد ده وتطلع فاتورتها."
        if total is not None else
        "اتلغى الموعد — الغرفة هتفضل مفتوحة لحد ما تقفلها.",
        "موعد قفل الغرفة",
    )
    _sync_detail(page)
    try:
        page.changed.emit()
    except Exception:
        pass


def _open_deadline(page) -> None:
    session = _session_of(page)
    if session is None:
        show_info(page, "لا توجد جلسة مفتوحة على الجهاز ده.", "موعد قفل الغرفة")
        return
    user = getattr(page, "user", None)
    if user is None or not user.can_edit_devices():
        show_error(page, "تحديد موعد القفل للمالك فقط.", "موعد قفل الغرفة")
        return
    _deadline_dialog(page, session)


def _wrap_detail(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _add_detail_rows(self)
        except Exception as exc:
            _log("detail rows failed:", exc)

    _carry_marks(__init__, original_init)
    page_class.__init__ = __init__

    original_load = page_class.load

    def load(self, *args, **kwargs):
        result = original_load(self, *args, **kwargs)
        try:
            _add_detail_rows(self)
        except Exception as exc:
            _log("detail rows on load failed:", exc)
        return result

    _carry_marks(load, original_load)
    page_class.load = load

    original_refresh = page_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _sync_detail(self)
        except Exception as exc:
            _log("detail sync failed:", exc)
        return result

    _carry_marks(refresh, original_refresh)
    page_class.refresh = refresh


# --------------------------------------------------------------------------
# installation


def _patch_database() -> None:
    bootstrap = Database.initialize
    if not getattr(bootstrap, "_roomplus", False):

        def initialize(self) -> None:
            bootstrap(self)
            try:
                ensure_columns(self)
            except Exception as exc:
                _log("migration failed:", exc)

        _carry_marks(initialize, bootstrap)
        initialize._roomplus = True
        Database.initialize = initialize

    original = Database.start_session
    if not getattr(original, "_roomplus", False):

        def start_session(self, device_id, *args, **kwargs):
            key = int(device_id)
            players = _pending_players.pop(key, None)
            row = original(self, key, *args, **kwargs)
            if players is None or row is None:
                return row
            try:
                set_players(self, int(row["id"]), players)
            except Exception as exc:
                _log("players write failed:", exc)
            return row

        _carry_marks(start_session, original)
        start_session._roomplus = True
        Database.start_session = start_session


_deferred: set[int] = set()


def _defer_until_pages_exist() -> None:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _deferred or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        install()

    _carry_marks(__init__, original)
    cls.__init__ = __init__
    _deferred.add(id(cls))


def install() -> int:
    """يركّب عدد اللاعبين وموعد القفل. آمن لو اتنادى أكتر من مرة."""
    _patch_database()
    try:
        sessions = sys.modules.get("hossgaming.pages.sessions")
    except Exception:
        sessions = None
    if sessions is None or not hasattr(sessions, "DeviceDetailPage"):
        _defer_until_pages_exist()
        return 0
    if not getattr(sessions.StartSessionDialog, "_roomplus_patched", False):
        _patch_start_dialog(sessions)
    page_class = sessions.DeviceDetailPage
    if not getattr(page_class, "_roomplus_patched", False):
        _wrap_detail(page_class)
        page_class._roomplus_patched = True
    card_class = getattr(sessions, "DeviceCard", None)
    if card_class is not None and not getattr(card_class, "_roomplus_card", False):
        _wrap_card(card_class)
    _log("installed")
    return 1


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
