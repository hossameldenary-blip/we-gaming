"""الشريط العلوي: ثلاث مناطق بدل الشريط القديم.

مفيش أي زرار جديد ولا أي وظيفة جديدة: كل الودجت اللي كانت في الشريط بتتنقل
بنتها (reparent) لنفس النافذة، فالـ handlers والمؤقتات اللي بتحدّث الساعة
والوردية واسم المستخدم بتفضل شغّالة زي ما هي. اللي بيتغيّر: الشكل والترتيب
ومقاسات الشاشة الضيقة.
"""

from __future__ import annotations

import re
import sys

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import theme_constants as T

MODULE_NAME = "topbar"
BAR_HEIGHT = 70
# الشريط بياخد النافذة ناقص 354px للقائمة الجانبية. أقل عرض يقدر
# يستوعب كل عناصر المستوى 4 (من غير قص) هو حوالي 1000، فده الحد الأدنى.
MIN_WINDOW_WIDTH = 1000
_ROLE = re.compile(r"\s*\([^)]*\)\s*$")


def _log(*parts) -> None:
    try:
        print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)
    except Exception:
        pass


def _font(px: float, bold: bool = False) -> QFont:
    font = QFont("Cairo")
    font.setPixelSize(max(1, int(round(px))))
    font.setBold(bold)
    return font


def _divider() -> QWidget:
    holder = QWidget()
    holder.setFixedWidth(33)
    holder.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
    column = QVBoxLayout(holder)
    column.setContentsMargins(16, 0, 16, 0)
    column.setSpacing(0)
    line = QFrame(holder)
    line.setFixedWidth(1)
    line.setFixedHeight(34)
    line.setStyleSheet(f"background: {T.TOPBAR_DIVIDER}; border: none;")
    column.addWidget(line, 0, Qt.AlignmentFlag.AlignVCenter)
    return holder


def _skin_icon(kind: str, color: str):
    skin = sys.modules.get("hossgaming.skin")
    maker = getattr(skin, "_color_pixmap", None) if skin is not None else None
    if maker is None:
        return None
    try:
        return maker(kind, color, 2.0)
    except Exception:
        return None


def _build_style(tight: bool = False) -> str:
    pad_button = 8 if tight else 16
    pad_capsule = 8 if tight else 14
    pad_chip = 9 if tight else 13
    pad_logout = 8 if tight else 12
    pad_tools = 6 if tight else 10
    return f"""
QFrame#TopBar {{
    background: {T.TOPBAR_BG};
    border: none;
    border-bottom: 1px solid {T.TOPBAR_BORDER};
}}
QFrame#TopBar QLabel {{ background: transparent; border: none; padding: 0; }}
QFrame#TopBar QLabel#TopBarTitle {{ color: {T.TITLE_TEXT}; font-weight: 700; }}
QFrame#TopBar QLabel#TopBarCaption {{ color: {T.CAPTION}; }}
QFrame#TopBar QLabel#PageHint {{ color: {T.CAPTION}; font-size: 10px; }}
QFrame#TopBar QLabel#TopChip {{ background: transparent; border: none; padding: 0; }}
QFrame#TopBar QLabel#TopChip[barrole="session"] {{ color: {T.CAPSULE_NAME}; font-size: 11px; }}
QFrame#TopBar QLabel#TopChip[barrole="user"] {{ color: {T.USER_TEXT}; font-size: 12px; }}
QFrame#TopBar QLabel#ClockLabel {{ color: {T.CLOCK}; font-size: 13px; font-weight: 700; }}
QFrame#TopBar QFrame#TopBarChip {{
    background: {T.USER_FILL};
    border: 1px solid {T.USER_BORDER};
    border-radius: 17px;
}}
QFrame#TopBar QFrame#TopBarCapsule {{
    background: {T.CAPSULE_FILL};
    border: 1px solid {T.CAPSULE_BORDER};
    border-radius: 11px;
}}
QPushButton#QuickEmployeeAdvance, QPushButton#QuickProductWithdrawal {{
    background: {T.BAR_BUTTON_FILL};
    border: 1px solid {T.BAR_BUTTON_BORDER};
    border-radius: 9px;
    color: {T.BAR_BUTTON_TEXT};
    font-size: 12px;
    padding: 0 {pad_button}px;
}}
QPushButton#QuickEmployeeAdvance:hover, QPushButton#QuickProductWithdrawal:hover {{
    background: {T.BAR_BUTTON_HOVER};
}}
QFrame#TopBarTray {{
    background: {T.TRAY_FILL};
    border: 1px solid {T.TRAY_BORDER};
    border-radius: 10px;
}}
QFrame#TopBarTray QPushButton {{
    background: transparent;
    border: none;
    border-radius: 8px;
}}
QFrame#TopBarTray QPushButton:hover {{ background: {T.CELL_HOVER}; }}
QToolButton#TopBarToolsButton {{
    background: {T.TRAY_FILL};
    border: 1px solid {T.TRAY_BORDER};
    border-radius: 10px;
    color: {T.ICON_TINT};
    padding: 0 {pad_tools}px;
}}
QToolButton#TopBarToolsButton:hover {{ color: {T.ICON_HOVER}; }}
"""


def _polish(widget) -> None:
    style = widget.style()
    try:
        style.unpolish(widget)
        style.polish(widget)
    except Exception:
        pass


def dress(window) -> int:
    top = window.findChild(QFrame, "TopBar")
    if top is None or getattr(window, "_topbar_built", False):
        return 0
    layout = top.layout()
    if layout is None:
        return 0

    title = top.findChild(QLabel, "TopBarTitle")
    stamp = top.findChild(QLabel, "PageHint")
    advance = top.findChild(QPushButton, "QuickEmployeeAdvance")
    withdraw = top.findChild(QPushButton, "QuickProductWithdrawal")
    logout = top.findChild(QPushButton, "LogoutButton")
    clock = top.findChild(QLabel, "ClockLabel")
    chips = top.findChildren(QLabel, "TopChip")
    tools = top.findChildren(QPushButton, "PremiumToolbarButton")
    if title is None or clock is None or advance is None or withdraw is None or logout is None:
        _log("missing widgets")
        return 0

    user_chip = chips[0] if chips else None
    shift_chip = chips[1] if len(chips) > 1 else None

    while layout.count():
        layout.takeAt(0)

    top.setFixedHeight(BAR_HEIGHT)
    top.setStyleSheet(_build_style())
    layout.setContentsMargins(18, 0, 18, 0)
    layout.setSpacing(8)
    # الشريط بيتظّم LTR صريح، وبنضيف من الشمال لليمين: الحساب أولًا فيبقى
    # على أقصى الشمال، والعنوان آخر حاجة فبيقع على أقصى اليمين.
    top.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    layout.setDirection(QBoxLayout.Direction.LeftToRight)

    # ---------------- المنطقة أ: الهوية + ختم آخر نسخة ----------------
    title.setFont(_font(21, True))
    # Minimum مش Fixed: عنوان الصفحة بيتغيّر، فلازم اللابل يقدر ياخد عرض النص الجديد.
    title.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    window_title = str(window.windowTitle() or "")
    caption_text = window_title.split("—", 1)[1].strip() if "—" in window_title else ""
    caption = QLabel(caption_text or "إدارة مركز الألعاب")
    caption.setObjectName("TopBarCaption")
    caption.setFont(_font(10))

    title_box = QWidget(top)
    column = QVBoxLayout(title_box)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(3)
    column.addWidget(title)
    column.addWidget(caption)

    if stamp is not None:
        stamp.setFont(_font(10))
        stamp.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    zone_a = QWidget(top)
    row_a = QHBoxLayout(zone_a)
    row_a.setContentsMargins(0, 0, 0, 0)
    row_a.setSpacing(12)
    row_a.addWidget(title_box)
    if stamp is not None:
        row_a.addWidget(stamp, 0, Qt.AlignmentFlag.AlignVCenter)

    # ---------------- المنطقة ب: سلفة + سحب صنف ----------------
    zone_b = QWidget(top)
    row_b = QHBoxLayout(zone_b)
    row_b.setContentsMargins(0, 0, 0, 0)
    row_b.setSpacing(8)
    for button in (advance, withdraw):
        button.setFixedHeight(36)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
    row_b.addWidget(advance)
    row_b.addWidget(withdraw)

    # ---------------- المنطقة ج: صينية الأدوات ----------------
    tray = QFrame(top)
    tray.setObjectName("TopBarTray")
    row_tray = QHBoxLayout(tray)
    row_tray.setContentsMargins(3, 3, 3, 3)
    row_tray.setSpacing(4)
    for button in tools:
        button.setFixedSize(32, 32)
        button.setIconSize(QSize(17, 17))
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        row_tray.addWidget(button)

    tools_button = QToolButton(top)
    tools_button.setObjectName("TopBarToolsButton")
    tools_button.setFont(_font(12, True))
    tools_button.setText("الأدوات 7  ▾")
    tools_button.setFixedHeight(36)
    tools_button.setCursor(Qt.CursorShape.PointingHandCursor)
    tools_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu = QMenu(tools_button)
    for button in tools:
        action = menu.addAction(button.toolTip() or "أداة")
        action.triggered.connect(button.click)
    tools_button.setMenu(menu)
    tools_button.setVisible(False)

    # ---------------- المنطقة د: كبسولة الجلسة ----------------
    capsule = QFrame(top)
    capsule.setObjectName("TopBarCapsule")
    capsule.setFixedHeight(40)
    row_d = QHBoxLayout(capsule)
    row_d.setContentsMargins(14, 0, 14, 0)
    row_d.setSpacing(8)

    if shift_chip is not None:
        shift_chip.setProperty("barrole", "session")
        shift_chip.setFont(_font(11))
        shift_chip.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        shift_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row_d.addWidget(shift_chip, 0, Qt.AlignmentFlag.AlignVCenter)

    separator = QFrame(capsule)
    separator.setFixedSize(1, 16)
    separator.setStyleSheet(f"background: {T.CAPSULE_SEP}; border: none;")
    row_d.addWidget(separator, 0, Qt.AlignmentFlag.AlignVCenter)

    window._topbar_row_d = row_d
    window._topbar_capsule = capsule
    clock.setFont(_font(13, True))
    clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
    clock.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    row_d.addWidget(clock, 0, Qt.AlignmentFlag.AlignVCenter)

    # ---------------- المنطقة هـ: الحساب + الخروج ----------------
    zone_e = QWidget(top)
    row_e = QHBoxLayout(zone_e)
    row_e.setContentsMargins(0, 0, 0, 0)
    row_e.setSpacing(8)

    chip_holder = QFrame(top)
    chip_holder.setObjectName("TopBarChip")
    chip_holder.setFixedHeight(34)
    row_chip = QHBoxLayout(chip_holder)
    row_chip.setContentsMargins(13, 0, 13, 0)
    row_chip.setSpacing(7)
    if user_chip is not None:
        user_chip.setProperty("barrole", "user")
        user_chip.setFont(_font(12))
        user_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        person = QLabel(chip_holder)
        pixmap = _skin_icon("users", T.USER_ICON)
        if pixmap is not None:
            person.setPixmap(pixmap)
            person.setFixedSize(14, 14)
            person.setScaledContents(True)
            row_chip.addWidget(person, 0, Qt.AlignmentFlag.AlignVCenter)
            window._topbar_person = person
        row_chip.addWidget(user_chip, 0, Qt.AlignmentFlag.AlignVCenter)
    row_e.addWidget(chip_holder, 0, Qt.AlignmentFlag.AlignVCenter)

    logout.setFont(_font(12))
    logout.setFixedHeight(34)
    logout.setStyleSheet(
        f"QPushButton {{ background: {T.LOGOUT_FILL}; border: 1px solid {T.LOGOUT_BORDER};"
        f" border-radius: 9px; color: {T.LOGOUT_TEXT}; padding: 0 12px; }}"
        f"QPushButton:hover {{ border-color: {T.LOGOUT_TEXT}; }}"
    )
    logout.setCursor(Qt.CursorShape.PointingHandCursor)
    row_e.addWidget(logout, 0, Qt.AlignmentFlag.AlignVCenter)

    dividers = []
    for zone in (zone_a, zone_b, tray, capsule, zone_e, chip_holder):
        zone.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

    layout.addWidget(zone_e)
    layout.addStretch(1)
    layout.addWidget(capsule)
    divider_three = _divider()
    dividers.append(divider_three)
    layout.addWidget(divider_three)
    layout.addWidget(tray)
    layout.addWidget(tools_button)
    divider_two = _divider()
    dividers.append(divider_two)
    layout.addWidget(divider_two)
    layout.addWidget(zone_b)
    divider_one = _divider()
    dividers.append(divider_one)
    layout.addWidget(divider_one)
    layout.addWidget(zone_a)

    for label in (title, caption, stamp, user_chip, shift_chip, clock):
        if label is not None:
            label.setMinimumWidth(label.sizeHint().width() + 4)

    for widget in (user_chip, shift_chip, clock, title, caption, stamp):
        if widget is not None:
            _polish(widget)

    window._topbar_built = True
    window._topbar_caption = caption
    window._topbar_stamp = stamp
    window._topbar_title = title
    window._topbar_shift = shift_chip
    window._topbar_user = user_chip
    window._topbar_chip_holder = chip_holder
    window._topbar_tray = tray
    window._topbar_tools_button = tools_button
    window._topbar_dividers = dividers
    window._topbar_advance = advance
    window._topbar_withdraw = withdraw
    window._topbar_tools = list(tools)
    window._topbar_level = None

    top.installEventFilter(_ResizeWatch(window, top))
    _apply_level(window, top.width())
    return 1


class _ResizeWatch(QObject):
    def __init__(self, window, top) -> None:
        super().__init__(top)
        self._window = window

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            _apply_level(self._window, watched.width())
        return False


def _level_for(width: int) -> int:
    # المقاسات دي عرض الشريط نفسه (النافذة ناقص القائمة الجانبية)، ومضبوطة
    # على المحتوى الحقيقي: النص الكامل للوردية محتاج حوالي 1440px.
    if width >= 1420:
        return 0
    if width >= 1270:
        return 1
    if width >= 1040:
        return 2
    if width >= 900:
        return 3
    return 4


def _apply_level(window, width: int) -> None:
    if not getattr(window, "_topbar_built", False):
        return
    level = _level_for(int(width))
    if getattr(window, "_topbar_level", None) == level:
        return
    window._topbar_level = level

    caption = getattr(window, "_topbar_caption", None)
    if caption is not None:
        caption.setVisible(level == 0)

    stamp = getattr(window, "_topbar_stamp", None)
    title = getattr(window, "_topbar_title", None)
    if stamp is not None:
        stamp.setVisible(level == 0)
        if title is not None and level > 0:
            title.setToolTip(stamp.text())

    for divider in getattr(window, "_topbar_dividers", []):
        divider.setFixedWidth(33 if level == 0 else 21)
        divider.setVisible(level < 4)

    shift = getattr(window, "_topbar_shift", None)
    row_d = getattr(window, "_topbar_row_d", None)
    if shift is not None and row_d is not None:
        # نص الوردية واحد بيتحدّث من البرنامج (افتتاح · إيراد)، فبنشيله من
        # التخطيط بدل ما نقصّه؛ الساعة بتفضل. شيله من التخطيط بيمنع أي تداخل
        #لو البرنامج أعاده للعرض.
        if level >= 2:
            row_d.removeWidget(shift)
            shift.hide()
        elif row_d.indexOf(shift) < 0:
            row_d.insertWidget(0, shift, 0, Qt.AlignmentFlag.AlignVCenter)
            shift.show()
        capsule = getattr(window, "_topbar_capsule", None)
        if capsule is not None:
            capsule.updateGeometry()
            row_d.activate()

    tight = level >= 4
    if getattr(window, "_topbar_tight", None) != tight:
        window._topbar_tight = tight
        container = window.findChild(QFrame, "TopBar")
        if container is not None:
            container.setStyleSheet(_build_style(tight))

    user = getattr(window, "_topbar_user", None)
    if user is not None:
        if level >= 3:
            if not getattr(window, "_topbar_user_full", None):
                window._topbar_user_full = user.text()
            user.setText(_ROLE.sub("", window._topbar_user_full))
        elif getattr(window, "_topbar_user_full", None):
            user.setText(window._topbar_user_full)
        user.setMinimumWidth(user.sizeHint().width())

    tray = getattr(window, "_topbar_tray", None)
    tools_button = getattr(window, "_topbar_tools_button", None)
    if tray is not None:
        tray.setVisible(level < 3)
    if tools_button is not None:
        tools_button.setVisible(level >= 3)

    advance = getattr(window, "_topbar_advance", None)
    withdraw = getattr(window, "_topbar_withdraw", None)
    for button, label, kind in ((advance, "سلفة", "cashier"), (withdraw, "سحب صنف", "inventory")):
        if button is None:
            continue
        if level >= 4:
            if button.text():
                button.setProperty("topbar_label", button.text())
            button.setText("")
            button.setFixedSize(36, 36)
            pixmap = _skin_icon(kind, T.ICON_TINT)
            if pixmap is not None:
                button.setIcon(QIcon(pixmap))
                button.setIconSize(QSize(17, 17))
        else:
            button.setText(button.property("topbar_label") or label)
            button.setFixedHeight(36)
            button.setMinimumWidth(0)
            button.setMaximumWidth(16777215)
            button.setIcon(QIcon())


def install() -> int:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module is not None else None
    if cls is None or getattr(cls, "_topbar_wrapped", False):
        return 0
    cls._topbar_wrapped = True
    original = cls.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            if self.minimumWidth() > MIN_WINDOW_WIDTH:
                self.setMinimumWidth(MIN_WINDOW_WIDTH)
            for delay in (400, 1200):
                QTimer.singleShot(delay, lambda: dress(self))
        except Exception as exc:
            _log("schedule:", exc)

    cls.__init__ = __init__
    return 1
