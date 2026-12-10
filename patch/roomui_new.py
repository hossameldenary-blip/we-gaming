"""hossgaming.roomui — the room screens, compact and modern.

Two jobs.  Nothing about the shipped app's behaviour is replaced: no session,
booking, billing or handler code is touched, and the only widget added to a
card is a «تفاصيل» button that re-emits the card's own ``clicked`` signal, i.e.
exactly what clicking the card already did.

* the dashboard.  ``SessionsPage._build_cards`` puts the vendor ``DeviceCard``
  in a grid that ``_adapt_dashboard`` hard-caps at two columns, so every card
  was 576px wide and 271px tall and only four rooms fit on screen.  Since 2.0
  the card is its own compact design: one status line, one chip line, a
  horizontal timer strip and a 30px button line — 158px tall — and the grid
  picks 1..4 columns from the width the cards actually have.  A card can never
  get narrower than ``CARD_MIN_WIDTH`` (312px), so the shop's usual 1312px
  window — whose card area is ~996px — puts three rooms side by side, and a
  maximised 1536px window keeps at least three and goes to four when the cards
  fit.  Colours, glass gradient, per-status edge and glow are all here too;
  ``hossgaming.skin`` and ``hossgaming.premium`` deliberately dropped their own
  ``GamingDeviceCard`` rules so this file is the only owner of how a room card
  looks.
* the detail page.  The shipped «الإجراءات» column is eight buttons in the
  order the vendor happened to create them, the session timer is one label
  among eleven, and the device card stretches its six labels to 79px each.
  Actions are grouped under captions, the timer becomes a hero panel, rows are
  capped, and the two tables are restyled.

Everything here is layout: widths, heights, spacing, order, and QSS scoped to
the widget being dressed.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
)

MODULE_NAME = "roomui"

# --- dashboard -----------------------------------------------------------
# الكارت بقى 4 سطور بس: أيقونة + اسم + حالة / شارات / ساعة + فلوس / أزرار.
CARD_HEIGHT = 158
CARD_SPACING = 10
CARD_MARGIN_H = 10
CARD_MARGIN_V = 8
CARD_BLOCK_SPACING = 5
CARD_INNER_SPACING = 6
CARD_ICON = 26
CARD_TIMER_ICON = 20
CARD_HEADER_HEIGHT = 20
CARD_PILL_HEIGHT = 20
CARD_CHIP_HEIGHT = 20
CARD_TIMER_HEIGHT = 44
CARD_META_HEIGHT = 15
CARD_START_NAME = "RoomCardStart"
CARD_BUTTON_HEIGHT = 30
# أقل عرض مريح للكارت: بيحدّد كام عمود اللي بيقعوا في العرض المتاح.
# 312 ≈ الـ minimumSizeHint الفعلي لشريط الوقت (أيقونة + ساعة + تكلفة/طلبات)
# + هامش الكارت، فالأعمدة بزيادة بس لما البيانات نفسها ليها مكان.
# على شاشة المحل (نافذة 1312 → الحاوية 996) ده بيرضّع 3 غرف جنب بعض.
CARD_MIN_WIDTH = 312
CARD_MAX_COLUMNS = 4

SUMMARY_TILE_HEIGHT = 48
SUMMARY_TILE_MIN_WIDTH = 148
CATEGORY_CHIP_HEIGHT = 28
CATEGORY_CHIP_WIDTH = 120

# --- detail page ---------------------------------------------------------
DEVICE_COLUMN = 236
ACTIONS_COLUMN = 276
# ميزانية عمود الإجراءات: 10 أزرار + 4 عناوين لازم يقعدوا في ~500 بكسل، لأن
# صفحة التفاصيل كلها متاح لها 699 في نافذة المحل 1312x824.
ACTION_SPACING = 3
ACTION_BUTTON_HEIGHT = 36
ACTION_CAPTION_HEIGHT = 15
ACTION_MARGIN_V = 6
INFO_ROW_HEIGHT = 22
SESSION_ROW_HEIGHT = 22
HERO_HEIGHT = 60
DEPOSIT_TABLE_MIN = 48
DEPOSIT_TABLE_MAX = 96
ORDERS_TABLE_MIN = 92
TABLE_ROW_HEIGHT = 34
TABLE_HEADER_HEIGHT = 30

# Session control first, then money, then the close-out, then maintenance.
# Matched by substring because the vendor rewrites some captions at run time
# («وضع صيانة» ⇄ «إلغاء الصيانة»).
ACTION_GROUPS = (
    ("الجلسة", ("بدء الجلسة", "إيقاف", "استئناف")),
    ("الطلبات والدفع", ("إضافة طلب", "دفعة", "وقت البداية")),
    # النقل اتحط مع الإغلاق في نفس المجموعة: عمود الإجراءات بيclip في النوافذ
    # الصغيرة لو اتحل عودين وكابشن زيادة.
    ("الإغلاق والنقل", ("إنهاء ودفع", "نقل لغرفة")),
    ("الصيانة", ("صيانة",)),
)

# الحالة بتلوّن الحافة اللي قدام الكارت + الحبّة + التوهج اللي حواليه.
# «متاحة» أخضر نيون، «قيد الاستخدام» بنفسجي، «إيقاف مؤقت» برتقالي، صيانة أحمر.
# السماوي هو لون اللمسة العامة (الـ hover والوقت) مش حالة بحد ذاته — البرنامج
# ملوش حالة «محجوزة» أصلاً (مافيش جدول حجوزات في قاعدة البيانات).
STATUS_EDGE = {
    "available": "#22e07f",
    "running": "#a78bfa",
    "paused": "#fbbf24",
    "maintenance": "#f43f5e",
}
STATUS_GLOW = {
    "available": "#16a34a",
    "running": "#7c3aed",
    "paused": "#d97706",
    "maintenance": "#dc2626",
}

CARD_QSS = """
QFrame#GamingDeviceCard {
    background: qlineargradient(x1:0, y1:0, x2:0.85, y2:1,
        stop:0 rgba(30, 44, 88, 0.95),
        stop:0.52 rgba(15, 23, 45, 0.96),
        stop:1 rgba(41, 27, 74, 0.92));
    border: 1px solid #2c3a63;
    border-top: 1px solid rgba(150, 186, 255, 0.34);
    border-radius: 14px;
}
QFrame#GamingDeviceCard:hover {
    background: qlineargradient(x1:0, y1:0, x2:0.85, y2:1,
        stop:0 rgba(38, 56, 108, 0.97),
        stop:0.52 rgba(19, 30, 58, 0.97),
        stop:1 rgba(52, 34, 92, 0.95));
    border: 1px solid #22d3ee;
    border-top: 1px solid rgba(180, 236, 255, 0.55);
}
QFrame#GamingDeviceCard[deviceStatus="available"] { border-right: 3px solid #22e07f; }
QFrame#GamingDeviceCard[deviceStatus="running"] { border-right: 3px solid #a78bfa; }
QFrame#GamingDeviceCard[deviceStatus="paused"] { border-right: 3px solid #fbbf24; }
QFrame#GamingDeviceCard[deviceStatus="maintenance"] { border-right: 3px solid #f43f5e; }
QLabel { background-color: transparent; border: none; }
QLabel#DeviceIconTile {
    background-color: rgba(34, 211, 238, 0.10);
    border: 1px solid #2f4573; border-radius: 9px;
}
QLabel#DeviceName { color: #f2f7ff; font-size: 14px; font-weight: 800; }
QLabel#DeviceRoom { color: #8aa4c8; font-size: 11px; }
QLabel#DeviceCategory, QLabel#DeviceRate, QLabel#DevicePlayers {
    background-color: rgba(59, 130, 246, 0.13);
    border: 1px solid #2f4573;
    border-radius: 7px;
    color: #b3c8ea;
    font-size: 11px;
    font-weight: 700;
    padding: 0 7px;
}
QLabel#StatusPill {
    border-radius: 7px;
    padding: 1px 8px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#StatusPill[kind="available"] {
    color: #6ff5b4; background-color: rgba(34, 224, 127, 0.14);
    border: 1px solid #24a365;
}
QLabel#StatusPill[kind="running"] {
    color: #cbb4ff; background-color: rgba(167, 139, 250, 0.16);
    border: 1px solid #6d54c4;
}
QLabel#StatusPill[kind="paused"] {
    color: #ffdd9b; background-color: rgba(251, 191, 36, 0.14);
    border: 1px solid #b8862c;
}
QLabel#StatusPill[kind="maintenance"] {
    color: #ffb0ba; background-color: rgba(244, 63, 94, 0.15);
    border: 1px solid #b8455c;
}
QFrame#DeviceTimerPanel {
    background-color: rgba(7, 15, 32, 0.82);
    border: 1px solid #24365c;
    border-radius: 10px;
}
QLabel#DeviceTime {
    color: #67e8f9;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 17px;
    font-weight: 700;
    letter-spacing: 1px;
}
QLabel#DeviceCharge { color: #d6e4fb; font-size: 11px; }
QLabel#DeviceOrders { color: #8aa4c8; font-size: 11px; }
QLabel#RoomCardStart { color: #7f93b6; font-size: 10px; font-weight: 700; }
QPushButton {
    min-height: 0px;
    max-height: 30px;
    border-radius: 8px;
    font-size: 11px;
    font-weight: 800;
    padding: 0 8px;
}
QPushButton[kind="success"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #21c463, stop:1 #12804a);
    border: 1px solid #4ade80; color: #ffffff;
}
QPushButton[kind="success"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #2fdc74, stop:1 #169457);
    border-color: #86efac;
}
QPushButton[kind="danger"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #e3384f, stop:1 #9f1c30);
    border: 1px solid #f87171; color: #ffffff;
}
QPushButton[kind="danger"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #f04a60, stop:1 #b32438);
    border-color: #fca5a5;
}
QPushButton[kind="ghost"] {
    background-color: rgba(28, 44, 80, 0.85);
    border: 1px solid #33477a; color: #cfe0fb;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(38, 60, 106, 0.95);
    border-color: #22d3ee; color: #f2f7ff;
}
QPushButton:disabled {
    background-color: #131f36; border-color: #233252; color: #5d6c88;
}
"""

DASH_QSS = """
QFrame#SessionSummaryCard {
    background: qlineargradient(x1:0, y1:0, x2:0.9, y2:1,
        stop:0 #101c38, stop:1 #0a1224);
    border: 1px solid #24365c;
    border-radius: 11px;
}
QLabel#SessionSummaryTitle { color: #8aa4c8; font-size: 10px; font-weight: 700; }
QLabel#SessionSummaryValue {
    color: #eef4ff;
    font-size: 13px;
    font-weight: 800;
    font-family: "Consolas", "Cascadia Mono", monospace;
}
QPushButton[cat="true"] {
    min-height: 28px;
    max-height: 28px;
    padding: 0 10px;
    border-radius: 9px;
    font-size: 11px;
    font-weight: 700;
}
"""

# Applied to the detail page itself, so it reaches the three cards and both
# tables without touching any other screen.
DETAIL_QSS = """
QFrame#DeviceDetailCard {
    background-color: #0d1a31;
    border: 1px solid #223354;
    border-radius: 16px;
}
QLabel#RoomSectionTitle {
    color: #eef4ff;
    font-size: 13px;
    font-weight: 800;
    padding-bottom: 2px;
}
QLabel#RoomActionCaption {
    color: #f59e0b;
    background-color: rgba(245, 158, 11, 0.10);
    border: none;
    border-right: 3px solid #f59e0b;
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 11px;
    font-weight: 800;
}
QLabel#RoomInfoRow {
    color: #cfe0fb;
    font-size: 12px;
    padding: 0 2px;
}
QLabel#DeviceTime {
    color: #eaf2ff;
    background-color: #0b172e;
    border: 1px solid #2b3d63;
    border-radius: 14px;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: 34px;
    font-weight: 700;
    letter-spacing: 2px;
    padding: 6px 10px;
}
QTableWidget {
    background-color: #0b172e;
    alternate-background-color: #0e1c33;
    border: 1px solid #1f2f52;
    border-radius: 12px;
    gridline-color: transparent;
    color: #dbe7fa;
    font-size: 12px;
}
QTableWidget::item { padding: 3px 8px; border: none; }
QTableWidget::item:selected { background-color: #14305e; color: #eef4ff; }
QHeaderView::section {
    background-color: #101f3a;
    border: none;
    border-bottom: 1px solid #1f2f52;
    padding: 3px 8px;
    color: #8ec5ff;
    font-size: 11px;
    font-weight: 800;
}
QTableWidget QPushButton {
    min-height: 24px;
    max-height: 26px;
    padding: 0 10px;
    border-radius: 8px;
    font-size: 11px;
    font-weight: 800;
}
"""

# The theme's own padding gives an action button a 56px minimumSizeHint, and the
# app stylesheet carries QPushButton{min-height:40px} which beats
# setMaximumHeight — so this sheet has to cancel the min-height as well, else
# ACTION_BUTTON_HEIGHT never applies and the column overflows the page.
ACTION_QSS = """
QPushButton {
    min-height: 0px;
    padding-top: 2px;
    padding-bottom: 2px;
    border-radius: 10px;
    font-size: 12px;
    font-weight: 800;
}
"""

# The app's own primary palette (#2457df / #60a5fa from hossgaming.theme), just
# with a heavier border and weight so the correction reads as a separate action.
ACCENT_QSS = """
QPushButton#SessionTimeEdit {
    min-height: 0px;
    background-color: #2457df;
    border: 2px solid #60a5fa;
    border-radius: 11px;
    color: #ffffff;
    font-weight: 800;
    padding-top: 4px;
    padding-bottom: 4px;
}
QPushButton#SessionTimeEdit:hover { background-color: #4338ca; }
QPushButton#SessionTimeEdit:pressed { background-color: #1d44b8; }
QPushButton#SessionTimeEdit:disabled {
    background-color: #1a2440;
    border-color: #2b3550;
    color: #6d7a94;
}
"""


def _log(*parts: object) -> None:
    if "--roomui-log" in sys.argv:
        print("[roomui]", *parts, file=sys.stderr, flush=True)


def _card(page, heading: str):
    """Return the card whose first label is ``heading``."""
    for frame in page.findChildren(QFrame):
        if frame.objectName() != "DeviceDetailCard":
            continue
        layout = frame.layout()
        if layout is None or layout.count() == 0:
            continue
        first = layout.itemAt(0).widget()
        if isinstance(first, QLabel) and first.text() == heading:
            return frame
    return None


def _widgets(layout):
    found = []
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is not None:
            found.append(widget)
    return found


# --------------------------------------------------------------------------
# dashboard
# --------------------------------------------------------------------------
def _card_columns(width: int, cards=()) -> int:
    """كام عمود بيقعوا في العرض المتاح، من غير ما أي كارت ينضغط أو يتقطع.

    الحد الأدنى بيُقاس من الـ minimumSizeHint الحقيقي للكروت نفسها، مش رقم
    ثابت: لو سطر الطلبات طال، عدد الأعمدة بيرجع تلاتة من نفسه بدل ما
    البيانات تختفي.
    """
    if width <= 0:
        return 1
    needed = CARD_MIN_WIDTH
    for card in cards:
        layout = card.layout()
        if layout is not None:
            layout.activate()
        needed = max(needed, card.minimumSizeHint().width())
    return max(1, min(CARD_MAX_COLUMNS,
                      int((width + CARD_SPACING) // (needed + CARD_SPACING))))


def _boxes(layout):
    found = []
    for index in range(layout.count()):
        sub = layout.itemAt(index).layout()
        if sub is not None:
            found.append(sub)
    return found


def _has_spacer(layout) -> bool:
    for index in range(layout.count()):
        if layout.itemAt(index).spacerItem() is not None:
            return True
    return False


def _box_with(card, names=(), buttons=False):
    """الـ QHBoxLayout الفرعي اللي فيه الشوية دي — الكارت بيبنيهم بالاسم ده."""
    outer = card.layout()
    if outer is None:
        return None
    for index in range(outer.count()):
        box = outer.itemAt(index).layout()
        if box is None:
            continue
        widgets = _widgets(box)
        if not widgets:
            continue
        if buttons and any(isinstance(w, QPushButton) for w in widgets):
            return box
        if names and {w.objectName() for w in widgets} & set(names):
            return box
    return None


def _icon_pixmap(kind: str, color: str, widget, side: int):
    """أيقونة من نفس عائلة أيقونات البرنامج (hossgaming.skin)، من غير ملفات."""
    skin = sys.modules.get("hossgaming.skin")
    renderer = getattr(skin, "_color_pixmap", None)
    if renderer is None:
        return None
    try:
        scale = 2.0
        if widget is not None:
            scale = max(2.0, float(widget.devicePixelRatioF() or 1.0))
        pixmap = renderer(kind, color, scale)
        if pixmap is None:
            return None
        return pixmap.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    except Exception:
        return None


def _badge(kind: str, color: str, name: str, parent, side: int) -> QLabel:
    label = QLabel(parent)
    label.setObjectName(name)
    label.setFixedSize(side, side)
    label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter)
    pixmap = _icon_pixmap(kind, color, parent, side)
    if pixmap is not None:
        label.setPixmap(pixmap)
    return label


def _fix(label, height: int) -> None:
    if label is None:
        return
    label.setFixedHeight(height)
    label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)


def _dress_header(card) -> None:
    header = _box_with(card, names=("StatusPill",))
    if header is None:
        return
    tile = card.findChild(QLabel, "DeviceIconTile")
    if tile is not None:
        tile.setFixedSize(CARD_ICON, CARD_ICON)
        if header.indexOf(tile) != 0:
            header.removeWidget(tile)
            header.insertWidget(0, tile)
    if not getattr(card, "_roomui_header_flat", False):
        card._roomui_header_flat = True
        _flatten_name_row(card, header)
        pill = card.findChild(QLabel, "StatusPill")
        if pill is not None and header.indexOf(pill) == header.count() - 1:
            header.insertStretch(header.indexOf(pill), 1)
    for name in ("DeviceName", "DeviceRoom"):
        _fix(card.findChild(QLabel, name), CARD_HEADER_HEIGHT)
    _fix(card.findChild(QLabel, "StatusPill"), CARD_PILL_HEIGHT)
    header.setSpacing(CARD_INNER_SPACING)


def _flatten_name_row(card, header) -> None:
    """الاسم ورقم الأوضة في سطر واحد.

    PySide6 بيلغي ``setOrientation`` على QVBoxLayout، فبدل قلب الحاوية بنفكها
    ونرجّع السطرين مكانها في نفس الـ hbox بنفس الترتيب — ولا ويدجت اتنقلت
    لغير أب ولا إشارة اتقطعت.
    """
    names_box = next((sub for sub in _boxes(header)
                      if any(w.objectName() == "DeviceName" for w in _widgets(sub))), None)
    if names_box is None:
        return
    position = header.indexOf(names_box)
    name = card.findChild(QLabel, "DeviceName")
    room = card.findChild(QLabel, "DeviceRoom")
    for widget in (name, room):
        if widget is not None:
            names_box.removeWidget(widget)
    while names_box.count():
        names_box.takeAt(0)
    names_box.deleteLater()
    if name is not None:
        header.insertWidget(position, name)
    if room is not None:
        header.insertWidget(position + 1, room)


def _start_text(session) -> str:
    """«بدأت 8:47 م» من ``started_at`` بتاع الجلسة — عرض بس، مافيش إعادة حساب."""
    if session is None:
        return ""
    try:
        raw = str(session["started_at"] or "")
    except Exception:
        return ""
    if len(raw) < 16:
        return ""
    try:
        hour = int(raw[11:13])
        minute = int(raw[14:16])
    except ValueError:
        return ""
    return "بدأت %d:%02d %s" % (hour % 12 or 12, minute, "ص" if hour < 12 else "م")


def _sync_start_line(card) -> None:
    label = card.findChild(QLabel, CARD_START_NAME)
    if label is None:
        return
    try:
        session = card.db.get_open_session(int(card.device_id))
    except Exception:
        session = None
    text = _start_text(session)
    if label.text() != text:
        label.setText(text)
    visible = bool(text)
    if label.isVisibleTo(card) != visible:
        label.setVisible(visible)


def _dress_timer(card) -> None:
    panel = card.findChild(QFrame, "DeviceTimerPanel")
    if panel is None:
        return
    panel.setMinimumHeight(CARD_TIMER_HEIGHT)
    panel.setMaximumHeight(CARD_TIMER_HEIGHT + 4)
    layout = panel.layout()
    if layout is None:
        return
    if not getattr(panel, "_roomui_strip", False):
        panel._roomui_strip = True
        _build_timer_strip(panel, layout)
    time_label = card.findChild(QLabel, "DeviceTime")
    if time_label is not None:
        time_label.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    for name in ("DeviceCharge", "DeviceOrders"):
        _fix(card.findChild(QLabel, name), CARD_META_HEIGHT)
    _sync_start_line(card)


def _build_timer_strip(panel, layout) -> None:
    """شريط أفقي: أيقونة + الوقت على اليمين، والتكلفة فوق الطلبات على الشمال.

    نفس الـ labels بتاعة الـ vendor، نفس النصوص، بس في حاوية أفقية: العرض
    بيوصل ~310 بكسل — وده اللي بيخلّي 3 غرف يقعدوا جنب بعض في نافذة 1312.
    """
    time_label = panel.findChild(QLabel, "DeviceTime")
    meta_labels = [panel.findChild(QLabel, name) for name in ("DeviceCharge", "DeviceOrders")]
    for widget in [time_label] + meta_labels:
        if widget is not None:
            layout.removeWidget(widget)
    while layout.count():
        layout.takeAt(0)
    layout.setContentsMargins(6, 3, 6, 3)
    layout.setSpacing(0)

    strip = QHBoxLayout()
    strip.setContentsMargins(0, 0, 0, 0)
    strip.setSpacing(CARD_INNER_SPACING)
    badge = _badge("clock", "#67e8f9", "DeviceClockIcon", panel, CARD_TIMER_ICON)
    if badge is not None:
        strip.addWidget(badge)
    start_label = panel.findChild(QLabel, CARD_START_NAME)
    if start_label is None:
        start_label = QLabel(panel)
        start_label.setObjectName(CARD_START_NAME)
    start_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeading)
    if time_label is not None or start_label is not None:
        # الوقت اللي فات فوق وقت البداية: سطر جوه سطر بيخلي شريط الوقت أعرض
        # وبيسقط الشبكة لعمودين بدل تلاتة — والتكبير ده مش مطلوب من المستخدم.
        column = QVBoxLayout()
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        if time_label is not None:
            column.addWidget(time_label)
        if start_label is not None:
            start_label.setVisible(False)
            column.addWidget(start_label)
        strip.addLayout(column)
    strip.addStretch(1)
    meta = QVBoxLayout()
    meta.setContentsMargins(0, 0, 0, 0)
    meta.setSpacing(1)
    for widget in meta_labels:
        if widget is not None:
            meta.addWidget(widget)
    strip.addLayout(meta)
    layout.addLayout(strip)


def _dress_chips(card) -> None:
    chips = _box_with(card, names=("DeviceCategory",))
    if chips is None:
        return
    chips.setSpacing(4)
    for name in ("DeviceCategory", "DeviceRate", "DevicePlayers"):
        chip = card.findChild(QLabel, name)
        if chip is None:
            continue
        chip.setFixedHeight(CARD_CHIP_HEIGHT)
        chip.setMinimumWidth(0)
    if not _has_spacer(chips):
        chips.addStretch(1)


def _dress_buttons(card) -> None:
    box = _box_with(card, buttons=True)
    if box is None:
        return
    box.setSpacing(4)
    details = card.findChild(QPushButton, "RoomCardDetails")
    if details is None:
        # نفس مسار الضغط على الكارت بالظبط: اشارة clicked بتاعت الـ vendor.
        details = QPushButton("تفاصيل", card)
        details.setObjectName("RoomCardDetails")
        details.setProperty("kind", "ghost")
        details.setToolTip("تفاصيل الغرفة وإدارة الجلسة")
        details.clicked.connect(
            lambda _checked=False, target=card: target.clicked.emit(target.device_id)
        )
        box.addWidget(details)
    primary = getattr(card, "primary_btn", None)
    for widget in _widgets(box):
        if not isinstance(widget, QPushButton):
            continue
        widget.setMinimumHeight(CARD_BUTTON_HEIGHT)
        widget.setMaximumHeight(CARD_BUTTON_HEIGHT)
        widget.setIconSize(QSize(14, 14))
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        # الزرار الأساسي ليه الضعف: من غيره «بدء» بيبلع سطر الأزرار كله
        # و«طلب +» و«تفاصيل» بيدقّوا في نص الكارت.
        box.setStretchFactor(widget, 2 if widget is primary else 1)


def _set_card_glow(card) -> None:
    """التوهج حوالين الكارت بلون الحالة — نفس الـ effect اللي بيعمل الـ hover."""
    effect = card.graphicsEffect()
    if not isinstance(effect, QGraphicsDropShadowEffect):
        return
    color = QColor(STATUS_GLOW.get(str(card.property("deviceStatus") or ""), "#22d3ee"))
    color.setAlpha(64)
    if effect.color().rgba() != color.rgba():
        effect.setColor(color)


def _dress_card(card) -> bool:
    """الكارت المضغوط: سطر حالة، سطر شارات، شريط وقت، وسطر أزرار."""
    card.setStyleSheet(CARD_QSS)
    card.setMaximumHeight(CARD_HEIGHT)
    card.setMinimumWidth(0)
    outer = card.layout()
    if outer is None:
        return False
    outer.setContentsMargins(CARD_MARGIN_H, CARD_MARGIN_V, CARD_MARGIN_H, CARD_MARGIN_V)
    outer.setSpacing(CARD_BLOCK_SPACING)
    _dress_header(card)
    _dress_chips(card)
    _dress_timer(card)
    _dress_buttons(card)
    _set_card_glow(card)
    return True


def _balance_grid(page) -> int:
    """شبكة ديناميكية: عدد الأعمدة بيتبع العرض الحقيقي اللي الكروت قاعدين فيه."""
    grid = getattr(page, "grid", None)
    cards = getattr(page, "cards", None)
    if grid is None or not cards:
        return 0
    holder = grid.parentWidget()
    width = holder.width() if holder is not None else page.width()
    columns = _card_columns(max(int(width), 1), cards)
    arrangement = (columns, grid.columnCount(), grid.spacing())
    if getattr(page, "_roomui_arrangement", None) == arrangement and all(
        grid.getItemPosition(grid.indexOf(card))[0] == index // columns
        and grid.getItemPosition(grid.indexOf(card))[1] == index % columns
        for index, card in enumerate(cards)
    ):
        # مافيش حاجة اتغيّرت: إعادة الترتيب كل ثانية هي نفسها اللي بتخليه
        # يحس إن الجدول «بيتهز»، فبنسيب الشبكة زي ما هي.
        for card in cards:
            _set_card_glow(card)
        return columns
    page._roomui_arrangement = arrangement
    grid.setSpacing(CARD_SPACING)
    for index, card in enumerate(cards):
        grid.removeWidget(card)
        grid.addWidget(card, index // columns, index % columns)
    for column in range(grid.columnCount()):
        grid.setColumnStretch(column, 1 if column < columns else 0)
        grid.setColumnMinimumWidth(column, 0)
    for card in cards:
        _set_card_glow(card)
    return columns


def _balance_chips(page) -> int:
    """سطر واحد من شارات الأقسام وتايلات الملخص لما العرض يسمح."""
    bar = getattr(page, "category_bar", None)
    buttons = list(getattr(page, "category_buttons", {}).values())
    if bar is not None and buttons and hasattr(bar, "columnCount"):
        for button in buttons:
            # الـQSS بيخلي ارتفاع النص 30؛ لو ثبّتّاه أقل من كده بيتقص حرفين
            button.setFixedHeight(max(CATEGORY_CHIP_HEIGHT,
                                      button.minimumSizeHint().height()))
            button.setMinimumWidth(0)
        holder = bar.parentWidget()
        width = max(int(holder.width() if holder is not None else page.width()), 320)
        columns = min(len(buttons), max(1, width // (CATEGORY_CHIP_WIDTH + 8)))
        for index, button in enumerate(buttons):
            bar.removeWidget(button)
            bar.addWidget(button, index // columns, index % columns)
        for column in range(bar.columnCount()):
            bar.setColumnStretch(column, 1 if column < columns else 0)

    tiles = getattr(page, "summary_tiles", None) or []
    for tile in tiles:
        tile.setMaximumHeight(SUMMARY_TILE_HEIGHT)
        title = tile.findChild(QLabel, "SessionSummaryTitle")
        if title is not None:
            title.setMaximumHeight(15)
        value = tile.findChild(QLabel, "SessionSummaryValue")
        if value is not None:
            value.setMaximumHeight(20)
    grid = getattr(page, "summary_grid", None)
    if grid is not None and hasattr(grid, "columnCount") and tiles:
        holder = grid.parentWidget()
        width = max(int(holder.width() if holder is not None else page.width()), 320)
        columns = min(len(tiles), max(1, width // (SUMMARY_TILE_MIN_WIDTH + 8)))
        for index, tile in enumerate(tiles):
            grid.removeWidget(tile)
            grid.addWidget(tile, index // columns, index % columns)
        for column in range(grid.columnCount()):
            grid.setColumnStretch(column, 1 if column < columns else 0)
            grid.setColumnMinimumWidth(column, 0)
    return len(buttons)


def _dress_dashboard(page) -> None:
    if getattr(page, "_roomui_dash", False):
        return
    page.setStyleSheet(DASH_QSS)
    for card in getattr(page, "cards", []):
        _dress_card(card)
    _balance_grid(page)
    _balance_chips(page)
    page._roomui_dash = True
    try:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda target=page: _rebalance_late(target))
    except Exception:
        pass


# --------------------------------------------------------------------------
# detail page
# --------------------------------------------------------------------------
def _balance_columns(page) -> None:
    grid = getattr(page, "info_grid", None)
    if grid is None:
        return
    # The session card keeps the slack; the two side columns get a floor.
    grid.setColumnStretch(0, 0)
    grid.setColumnStretch(1, 1)
    grid.setColumnStretch(2, 0)
    grid.setColumnMinimumWidth(0, DEVICE_COLUMN)
    grid.setColumnMinimumWidth(2, ACTIONS_COLUMN)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(10)


def _stack_orders(page) -> None:
    """كارت الطلبات بينزل في نفس الـ grid، وعمود الإجراءات يتمدّد على السطرين.

    قبل كده: سطر فيه 3 كارت (أطولهم الإجراءات ~500) وتحته كارت الطلبات 172
    بالمجموع — 778 بكسل في صفحة عرضها 699، فآخر أزرار الإجراءات كان بيتقص.
    بعد التوزيع: الارتفاع بقى max(الإجراءات، الجلسة + الطلبات) مش مجموعهم.
    نقل container بس جوه نفس الصفحة؛ ولا ويدجت اتخلقت ولا اتحذفت ولا إشارة اتغيّرت.

    إعادة الترتيب بتحصل في مسار واحد: بنفرّغ الـ grid الأول وبعدين بنحط
    الأربعة بخلايا صريحة. نقلتين متتاليتين على widgets موجودة بالفعل بيلغوا
    بعض في PySide6 (اتجرب) — فمفيش نقلات، فيه بناء من الصفر لنفس الحاوية.
    """
    grid = getattr(page, "info_grid", None)
    root = page.layout()
    if grid is None or root is None:
        return
    table = getattr(page, "orders_table", None)
    orders_card = None
    widget = table.parent() if table is not None else None
    while widget is not None and widget is not page:
        if widget.objectName() == "DeviceDetailCard":
            orders_card = widget
            break
        widget = widget.parent()
    cards = {
        "orders": orders_card,
        "actions": _card(page, "الإجراءات"),
        "device": _card(page, "معلومات الجهاز"),
        "session": _card(page, "معلومات الجلسة"),
    }
    if any(card is None for card in cards.values()):
        return
    index = next((i for i in range(root.count())
                  if root.itemAt(i).widget() is orders_card), None)
    if index is not None:
        root.removeWidget(orders_card)
        root.takeAt(index)
    for name in ("device", "session", "actions"):
        grid.removeWidget(cards[name])
    while grid.count():
        if grid.itemAt(0).widget() is not None or grid.itemAt(0).layout() is not None:
            break
        grid.takeAt(0)
    grid.addWidget(cards["device"], 0, 0)
    grid.addWidget(cards["session"], 0, 1)
    grid.addWidget(cards["orders"], 1, 0, 1, 2)
    grid.addWidget(cards["actions"], 0, 2, 2, 1)
    grid.setRowStretch(0, 0)
    grid.setRowStretch(1, 1)
    page._roomui_span = True


def _group_of(button) -> int:
    text = button.text()
    for index, _group in enumerate(ACTION_GROUPS):
        if any(key in text for key in _group[1]):
            return index
    return len(ACTION_GROUPS)


def _caption(card, text: str) -> QLabel:
    captions = getattr(card, "_roomui_captions", None)
    if captions is None:
        captions = {}
        card._roomui_captions = captions
    label = captions.get(text)
    if label is None:
        label = QLabel(text, card)
        label.setObjectName("RoomActionCaption")
        captions[text] = label
    label.setFixedHeight(ACTION_CAPTION_HEIGHT)
    return label


def _style_action(button) -> None:
    button.setStyleSheet(ACTION_QSS)
    button.setMinimumHeight(ACTION_BUTTON_HEIGHT)
    button.setMaximumHeight(ACTION_BUTTON_HEIGHT)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setIconSize(QSize(16, 16))


def _regroup_actions(card, buttons) -> None:
    layout = card.layout()
    title = layout.itemAt(0).widget()
    for widget in _widgets(layout):
        if widget is not title:
            layout.removeWidget(widget)
    while layout.count() > 1:
        layout.takeAt(layout.count() - 1)

    layout.setSpacing(ACTION_SPACING)
    layout.setContentsMargins(12, ACTION_MARGIN_V, 12, ACTION_MARGIN_V)
    title.setObjectName("RoomSectionTitle")
    title.setFixedHeight(28)

    buckets: list[list] = [[] for _ in range(len(ACTION_GROUPS) + 1)]
    for button in buttons:
        buckets[_group_of(button)].append(button)

    for index, group in enumerate(ACTION_GROUPS):
        bucket = buckets[index]
        if not bucket:
            continue
        caption = _caption(card, group[0])
        layout.removeWidget(caption)
        layout.addWidget(caption)
        for button in bucket:
            _style_action(button)
            layout.addWidget(button)
    for button in buckets[len(ACTION_GROUPS)]:
        _style_action(button)
        layout.addWidget(button)
    layout.addStretch(1)

    # A box layout will happily compress fixed-height items past each other
    # when the window is short; the floor turns that into plain clipping at the
    # bottom of the page, which is what the shipped screen already did.
    captioned = sum(1 for bucket in buckets[:len(ACTION_GROUPS)] if bucket)
    total = len(buttons)
    needed = (ACTION_MARGIN_V * 2 + 28 + captioned * ACTION_CAPTION_HEIGHT
              + total * ACTION_BUTTON_HEIGHT
              + ACTION_SPACING * (1 + captioned + total - 1))
    card.setMinimumHeight(needed)


def _dress_actions(page) -> int:
    """Session control, then money, then close-out, then maintenance."""
    card = _card(page, "الإجراءات")
    if card is None:
        return 0
    card.setMinimumWidth(ACTIONS_COLUMN)
    buttons = [w for w in _widgets(card.layout()) if isinstance(w, QPushButton)]
    signature = tuple(id(button) for button in buttons)
    if signature != getattr(page, "_roomui_action_signature", None):
        page._roomui_action_signature = signature
        _regroup_actions(card, buttons)
    else:
        for button in buttons:
            _style_action(button)
    return len(buttons)


def _dress_session_card(page) -> None:
    card = _card(page, "معلومات الجلسة")
    if card is None:
        return
    layout = card.layout()
    layout.setSpacing(4)
    layout.setContentsMargins(14, 12, 14, 12)

    hero = card.findChild(QLabel, "DeviceTime")
    title = _widgets(layout)[0] if layout.count() else None
    if title is not None:
        title.setObjectName("RoomSectionTitle")
        title.setFixedHeight(28)
    for widget in _widgets(layout):
        if widget is hero or widget is title:
            continue
        if isinstance(widget, QLabel):
            widget.setObjectName("RoomInfoRow")
            widget.setMinimumHeight(SESSION_ROW_HEIGHT)
            widget.setMaximumHeight(SESSION_ROW_HEIGHT + 2)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    if hero is not None:
        # The shipped page buries the running clock in the middle of the list;
        # it is the one number that changes every second, so it goes on top.
        if layout.indexOf(hero) != 1:
            layout.removeWidget(hero)
            layout.insertWidget(1, hero)
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero.setMinimumHeight(HERO_HEIGHT)
        hero.setMaximumHeight(HERO_HEIGHT + 6)

    table = card.findChild(QTableWidget, "SessionDepositTable")
    if table is not None:
        _tidy_table(table, DEPOSIT_TABLE_MIN)


def _dress_device_card(page) -> None:
    """Six key/value rows instead of six labels stretched over the card."""
    card = _card(page, "معلومات الجهاز")
    if card is None:
        return
    layout = card.layout()
    layout.setSpacing(5)
    layout.setContentsMargins(14, 12, 14, 12)
    widgets = _widgets(layout)
    title = widgets[0] if widgets else None
    for widget in widgets:
        if widget is title:
            widget.setObjectName("RoomSectionTitle")
            widget.setFixedHeight(28)
            continue
        if not isinstance(widget, QLabel):
            continue
        widget.setObjectName("RoomInfoRow")
        widget.setMinimumHeight(INFO_ROW_HEIGHT)
        widget.setMaximumHeight(INFO_ROW_HEIGHT + 2)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    last = layout.itemAt(layout.count() - 1)
    if last is not None and last.widget() is not None:
        layout.addStretch(1)


def _tidy_table(table, minimum_height: int) -> None:
    table.setMinimumHeight(minimum_height)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(TABLE_ROW_HEIGHT)
    table.horizontalHeader().setFixedHeight(TABLE_HEADER_HEIGHT)
    table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)


def _trim_orders(page) -> None:
    table = getattr(page, "orders_table", None)
    if table is None:
        return
    _tidy_table(table, ORDERS_TABLE_MIN)
    table.horizontalHeader().setMinimumSectionSize(52)


def _mark_manual_button(page) -> None:
    button = page.findChild(QPushButton, "SessionTimeEdit")
    if button is None:
        return
    button.setStyleSheet(ACCENT_QSS)
    button.setMinimumHeight(ACTION_BUTTON_HEIGHT + 6)
    button.setMaximumHeight(ACTION_BUTTON_HEIGHT + 6)
    button.setToolTip("تصحيح وقت بداية جلسة شغّالة — للمالك أو المدير فقط")


def fix(page) -> bool:
    if getattr(page, "_roomui_fixed", False):
        return False
    page.setStyleSheet(DETAIL_QSS)
    _balance_columns(page)
    _dress_actions(page)
    _dress_session_card(page)
    _dress_device_card(page)
    _trim_orders(page)
    _mark_manual_button(page)
    _stack_orders(page)
    page._roomui_fixed = True
    _log("fixed", type(page).__name__, page.width(), "x", page.height())
    return True


# --------------------------------------------------------------------------
# installation
# --------------------------------------------------------------------------
def _wrap_detail(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            fix(self)
        except Exception as exc:  # never break the screen over geometry
            _log("fix failed:", exc)

    page_class.__init__ = __init__

    original_load = page_class.load

    def load(self, *args, **kwargs):
        result = original_load(self, *args, **kwargs)
        # The action column is only complete after the first refresh — the
        # manual-start button and the pause/resume pair appear there.
        try:
            _dress_actions(self)
            _dress_session_card(self)
            _trim_orders(self)
            _mark_manual_button(self)
            # الـ grid بيتبني أول مرة وهو فاضي، وفيه إعادة توزيع بتحصل جوه
            # حلقة الأحداث بعد load — فبنعيد التثبيت دلوقتي وكمان مرة تانية
            # بعد ما الحلقة تستقر. الدالة idempotent: لو الخلايا مظبوطة بترجع.
            _stack_orders(self)
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda target=self: _stack_orders(target))
        except Exception as exc:
            _log("re-dress failed:", exc)
        return result

    page_class.load = load

    # الـ vendor بيعيد توزيع الـ info_grid جوه resizeEvent، وده كان بيرجّع
    # كارت الطلبات فوق ويخلي الإجراءات تحت — فكل تغيير حجم بيبطل الترتيب.
    # بنعيد التثبيت بعد ما resize يستقر، بنفس فكرة الـ dashboard.
    original_resize = page_class.resizeEvent

    def resizeEvent(self, event):
        result = original_resize(self, event)
        try:
            from PySide6.QtCore import QTimer
            # إعادة توزيع الـ vendor بتاعة resizeEvent مؤجَّلة هي كمان، فبنعيد
            # التثبيت مرتين: مرة الحال ومرة بعد ما مؤجلته تخلص.
            _stack_orders(self)
            QTimer.singleShot(0, lambda target=self: _stack_orders(target))
            QTimer.singleShot(120, lambda target=self: _stack_orders(target))
        except Exception as exc:
            _log("resize re-stack failed:", exc)
        return result

    page_class.resizeEvent = resizeEvent


def _wrap_dashboard(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _dress_dashboard(self)
        except Exception as exc:
            _log("dashboard fix failed:", exc)

    page_class.__init__ = __init__

    original_adapt = page_class._adapt_dashboard

    def _adapt_dashboard(self, *args, **kwargs):
        result = original_adapt(self, *args, **kwargs)
        try:
            for card in getattr(self, "cards", []):
                _dress_card(card)
            _balance_grid(self)
            _balance_chips(self)
        except Exception as exc:
            _log("grid re-balance failed:", exc)
        # resizeEvent بييجي قبل الـ layout ما يوسّع الحاويات، فالحجم اللي
        # بنقراه دلوقتي هو حجم النافذة القديمة. بمرّة تانية بعد ما يستقر.
        try:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda target=self: _rebalance_late(target))
        except Exception:
            pass
        return result

    page_class._adapt_dashboard = _adapt_dashboard

    original_cards = page_class.refresh_cards

    def refresh_cards(self, *args, **kwargs):
        result = original_cards(self, *args, **kwargs)
        # النصوص الجديدة (زي «• المقدم») بتغيّر الحد الأدنى للكارت،
        # فعدد الأعمدة لازم يعيد حساب نفسه — بعد ما الـ layout يستقر.
        try:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda target=self: _rebalance_late(target))
        except Exception:
            pass
        return result

    page_class.refresh_cards = refresh_cards


def _rebalance_late(page) -> None:
    try:
        _balance_grid(page)
        _balance_chips(page)
    except Exception as exc:
        _log("late re-balance failed:", exc)


def _wrap_card_class(card_class) -> None:
    """كل refresh بيغيّر deviceStatus — فالتوهج لازم يمشي وراه."""
    original_refresh = card_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _set_card_glow(self)
            _sync_start_line(self)
        except Exception as exc:
            _log("glow failed:", exc)
        return result

    card_class.refresh = refresh


def install() -> int:
    """Wrap the shipped room screens so every instance is laid out correctly."""
    try:
        sessions = sys.modules.get("hossgaming.pages.sessions")
    except Exception:
        sessions = None
    page_class = getattr(sessions, "DeviceDetailPage", None) if sessions else None
    dash_class = getattr(sessions, "SessionsPage", None) if sessions else None
    card_class = getattr(sessions, "DeviceCard", None) if sessions else None
    if page_class is None or dash_class is None:
        # ``pages.sessions`` only exists after hossgaming.main_window is imported.
        _defer_until_pages_exist()
        return 0
    if not getattr(page_class, "_roomui_patched", False):
        _wrap_detail(page_class)
        page_class._roomui_patched = True
    if not getattr(dash_class, "_roomui_patched", False):
        _wrap_dashboard(dash_class)
        dash_class._roomui_patched = True
    if card_class is not None and not getattr(card_class, "_roomui_glow", False):
        _wrap_card_class(card_class)
        card_class._roomui_glow = True
    _log("installed")
    return 1


def _defer_until_pages_exist() -> None:
    """``pages.sessions`` only exists once hossgaming.main_window is imported."""
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install() or attempts["n"] >= 40:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)
