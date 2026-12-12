"""حجز أوضة من كارت الغرفة في برنامج الكمبيوتر.

«بدء» بيفتح ``StartSessionDialog`` وبعدها بينادي
``db.start_session(device_id, booking_type, duration, customer_name)``.
الزرار الجديد بيعمل نفس النداء بالظبط — نفس الدالة ونفس الحقول ونفس سجل
العملية اللي المزامنة بتبعت — والفرق الوحيد إن وقت البداية هو الوقت اللي
الكاشير اختاره، عن طريق نفس مسار «تحديد وقت البداية» اللي في sessiontime
(``_pending`` في ``Database.start_session``).

مافيش أي كتابة غير لما يتدوس «تأكيد الحجز»، ومافيش عملية سحابة جديدة:
كل حاجة بتعدي على ``Database.start_session`` زي «بدء».
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
)

from .db import Database, DatabaseError
from .theme import show_error, show_info
from .widgets import money

MODULE_NAME = "bookflow"
BUTTON_NAME = "RoomBookButton"
BOOK_TEXT = "حجز"
RESERVED_TEXT = "محجوزة"
CONFIRM_TEXT = "تأكيد الحجز"
MAX_BACKDATE = timedelta(hours=24)

BOOK_QSS = """
QPushButton#RoomBookButton {
    min-height: 0px;
    background-color: #6C5CE7;
    border: 1px solid #6C5CE7;
    border-radius: 10px;
    color: #FFFFFF;
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
}
QPushButton#RoomBookButton:hover {
    background-color: #7D6FF0;
    border-color: #8B7DF2;
}
QPushButton#RoomBookButton:disabled {
    background-color: #14182B;
    border-color: #242A44;
    color: #5E6884;
}
"""

RESERVED_QSS = """
QPushButton#RoomBookButton:disabled {
    min-height: 0px;
    background-color: rgba(108, 92, 231, 0.14);
    border: 1px solid #2A3150;
    border-radius: 10px;
    color: #9AA3BD;
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
}
"""


def _log(*parts: object) -> None:
    if "--bookflow-log" in sys.argv:
        print("[bookflow]", *parts, file=sys.stderr, flush=True)


def _walk_layouts(root):
    stack = [root]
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


def _button_box(card):
    """الحاوية اللي فيها أزرار الكارت — نفس المكان اللي جنب «بدء»."""
    primary = getattr(card, "primary_btn", None)
    if primary is None:
        return None
    for layout in _walk_layouts(card.layout()):
        if layout.indexOf(primary) >= 0:
            return layout
    return None


def _ensure_button(card):
    button = card.findChild(QPushButton, BUTTON_NAME)
    if button is not None:
        return button
    box = _button_box(card)
    if box is None:
        return None
    primary = card.primary_btn
    button = QPushButton(BOOK_TEXT, card)
    button.setObjectName(BUTTON_NAME)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setToolTip("حجز الأوضة باسم العميل ووقت البداية")
    button.clicked.connect(lambda _checked=False, target=card: _open_booking(target))
    position = box.indexOf(primary)
    box.insertWidget(position + 1 if position >= 0 else box.count(), button)
    box.setStretchFactor(button, 1)
    return button


def _session_of(card):
    try:
        return card.db.get_open_session(int(card.device_id))
    except Exception:
        return None


def _sync(card) -> None:
    button = _ensure_button(card)
    if button is None:
        return
    session = _session_of(card)
    busy = session is not None
    text = RESERVED_TEXT if busy else BOOK_TEXT
    if button.text() != text:
        button.setText(text)
    sheet = RESERVED_QSS if busy else BOOK_QSS
    if getattr(button, "_bookflow_sheet", None) != sheet:
        button._bookflow_sheet = sheet
        button.setStyleSheet(sheet)
    button.setEnabled(not busy)
    primary = getattr(card, "primary_btn", None)
    if primary is not None:
        height = int(primary.maximumHeight())
        if 0 < height < 200 and button.maximumHeight() != height:
            button.setMinimumHeight(height)
            button.setMaximumHeight(height)


def _wrap_card(card_class) -> None:
    original_refresh = card_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _sync(self)
        except Exception as exc:                                    # pragma: no cover
            _log("sync failed:", exc)
        return result

    card_class.refresh = refresh
    card_class._bookflow_card = True


def _user_of(card):
    candidate = getattr(card, "user", None)
    if candidate is not None and hasattr(candidate, "id"):
        return candidate
    return None


def _open_booking(card) -> None:
    if _session_of(card) is not None:
        show_info(card, "الأوضة دي محجوزة بالفعل.", "حجز أوضة")
        return
    try:
        room = str(card.db.get_device(int(card.device_id))["name"] or "")
    except Exception:
        room = ""
    rate = 0.0
    try:
        rate = float(card.db.get_device(int(card.device_id))["hourly_rate"] or 0.0)
    except Exception:
        rate = 0.0

    dialog = QDialog(card)
    dialog.setWindowTitle("حجز أوضة")
    dialog.setMinimumWidth(380)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(16, 16, 16, 16)
    layout.setSpacing(12)

    title = QLabel(f"{room or 'الأوضة'}  ·  {money(rate)} / ساعة")
    title.setObjectName("RoomSectionTitle")
    layout.addWidget(title)

    form = QFormLayout()
    form.setSpacing(8)
    customer_edit = QLineEdit(dialog)
    customer_edit.setObjectName("BookingCustomer")
    customer_edit.setPlaceholderText("اختياري")
    form.addRow("اسم العميل", customer_edit)

    when_edit = QDateTimeEdit(QDateTime.currentDateTime(), dialog)
    when_edit.setObjectName("BookingFrom")
    when_edit.setDisplayFormat("yyyy-MM-dd  HH:mm")
    when_edit.setCalendarPopup(True)
    when_edit.setMinimumDateTime(QDateTime(datetime.now() - MAX_BACKDATE))
    when_edit.setMaximumDateTime(QDateTime.currentDateTime())
    form.addRow("محجوزة من الساعة", when_edit)
    layout.addLayout(form)

    hint = QLabel("الوقت الافتراضي هو الوقت الحالي. مفيش أي كتابة قبل «تأكيد الحجز».")
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    layout.addWidget(hint)

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    ok.setText(CONFIRM_TEXT)
    ok.setProperty("kind", "success")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("إلغاء")
    buttons.rejected.connect(dialog.reject)

    def confirm() -> None:
        problem = _problem(when_edit.dateTime().toPython())
        if problem:
            show_error(dialog, problem, "حجز أوضة")
            return
        dialog.accept()

    buttons.accepted.connect(confirm)
    layout.addWidget(buttons)

    try:
        from . import glass

        glass.decorate(dialog)
    except Exception:
        pass

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    _book(card, when_edit.dateTime().toPython(), customer_edit.text().strip())


def _problem(when: datetime) -> str:
    now = datetime.now()
    if when > now:
        return "وقت البداية لا يمكن أن يكون في المستقبل."
    if now - when > MAX_BACKDATE:
        return "وقت البداية أقدم من 24 ساعة — اختار وقت أقرب."
    return ""


def _book(card, when: datetime, customer: str) -> bool:
    """نفس نداء «بدء» بالظبط — الفرق: وقت البداية واسم العميل."""
    db = card.db
    if _session_of(card) is not None:
        show_info(card, "الأوضة دي محجوزة بالفعل.", "حجز أوضة")
        card.refresh()
        return False
    sessiontime = sys.modules.get("hossgaming.sessiontime")
    schedule = getattr(sessiontime, "schedule_start", None)
    cancel = getattr(sessiontime, "cancel_start", None)
    if schedule is None:
        show_error(card, "مسار «تحديد وقت البداية» مش محمّل.", "حجز أوضة")
        return False
    schedule(int(card.device_id), when, _user_of(card))
    try:
        db.start_session(int(card.device_id), "hourly", None, customer)
    except DatabaseError as exc:
        if callable(cancel):
            cancel(int(card.device_id))
        show_error(card, str(exc), "حجز أوضة")
        return False
    except Exception as exc:                                        # pragma: no cover
        if callable(cancel):
            cancel(int(card.device_id))
        show_error(card, str(exc), "حجز أوضة")
        return False
    card.refresh()
    try:
        card.changed.emit()
    except Exception:
        pass
    return True


_deferred: set[int] = set()


def _defer_until_pages_exist() -> None:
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


def install() -> int:
    """يضيف «حجز» على كارت الأوضة. آمن لو اتنادى أكتر من مرة."""
    sessions = sys.modules.get("hossgaming.pages.sessions")
    card_class = getattr(sessions, "DeviceCard", None) if sessions else None
    if card_class is None:
        _defer_until_pages_exist()
        return 0
    if not getattr(card_class, "_bookflow_card", False):
        _wrap_card(card_class)
    _log("installed")
    return 1
