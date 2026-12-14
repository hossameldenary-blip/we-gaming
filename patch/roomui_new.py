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

from . import theme_constants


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
    QWidget,
)

MODULE_NAME = "roomui"

# --- dashboard -----------------------------------------------------------
# الكارت بقى 4 سطور بس: أيقونة + اسم + حالة / شارات / ساعة + فلوس / أزرار.
CARD_HEIGHT = 192
CARD_SPACING = 12
CARD_MARGIN_H = 16
CARD_MARGIN_V = 16
CARD_BLOCK_SPACING = 6
CARD_INNER_SPACING = 8
CARD_ICON = 26
CARD_TIMER_ICON = 20
CARD_HEADER_HEIGHT = 24
CARD_PILL_HEIGHT = 22
CARD_CHIP_HEIGHT = 22
CARD_TIMER_HEIGHT = 48
CARD_META_HEIGHT = 17
CARD_START_NAME = "RoomCardStart"
CARD_BUTTON_HEIGHT = 34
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
# أربع مستويات على عرض المحتوى. 900 هو أقل عرض بيدخل مستوى 0، وكل ما العرض
# يكبر بيطلع مستوى. كل رقم في الشاشة (هامش، مسافة، ارتفاع سطر، حد أدنى لعمود)
# بيتقرا من الجدول ده بس — فمافيش رقم مكتوب مرتين ولا حسابين لنفس القيمة.
LEVEL_MIN_WIDTH = 900
LEVEL_WIDTHS = (900, 1000, 1200, 1400)

LEVELS = (
    # مستوى 0 — أضيق محتوى (900)
    {"device": 204, "actions": 232, "pad_h": 14, "pad_v": 14, "gap": 4,
     "row": 22, "hero": 60, "hero_font": 22, "button": 34, "caption": 15,
     "action_gap": 2, "title": 24, "table_header": 28, "table_row": 32},
    # مستوى 1 — نافذة المحل العادية (~1050 من المحتوى)
    {"device": 220, "actions": 252, "pad_h": 14, "pad_v": 14, "gap": 5,
     "row": 23, "hero": 68, "hero_font": 24, "button": 36, "caption": 15,
     "action_gap": 3, "title": 26, "table_header": 29, "table_row": 33},
    # مستوى 2
    {"device": 236, "actions": 276, "pad_h": 14, "pad_v": 14, "gap": 6,
     "row": 24, "hero": 74, "hero_font": 26, "button": 38, "caption": 16,
     "action_gap": 3, "title": 28, "table_header": 30, "table_row": 34},
    # مستوى 3 — شاشة واسعة
    {"device": 248, "actions": 288, "pad_h": 14, "pad_v": 14, "gap": 8,
     "row": 26, "hero": 82, "hero_font": 28, "button": 40, "caption": 17,
     "action_gap": 4, "title": 30, "table_header": 32, "table_row": 36},
)

# الأسماء القديمة محفوظة: كود تاني في المشروع بيسأل عليها.
DEVICE_COLUMN = LEVELS[2]["device"]
ACTIONS_COLUMN = LEVELS[2]["actions"]
ACTION_SPACING = LEVELS[2]["action_gap"]
ACTION_BUTTON_HEIGHT = LEVELS[2]["button"]
ACTION_CAPTION_HEIGHT = LEVELS[2]["caption"]
ACTION_MARGIN_V = LEVELS[2]["pad_v"]
INFO_ROW_HEIGHT = LEVELS[2]["row"]
SESSION_ROW_HEIGHT = LEVELS[2]["row"]
HERO_HEIGHT = LEVELS[2]["hero"]
DEPOSIT_TABLE_MIN = 48
ORDERS_TABLE_MIN = 92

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
    "available": theme_constants.SUCCESS,
    "running": theme_constants.ACCENT,
    "paused": "#F59E0B",
    "maintenance": theme_constants.DANGER,
}
STATUS_GLOW = {
    "available": theme_constants.SUCCESS,
    "running": theme_constants.ACCENT,
    "paused": "#F59E0B",
    "maintenance": theme_constants.DANGER,
}

CARD_QSS = """
* {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}
QFrame#GamingDeviceCard {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#GamingDeviceCard:hover {
    background-color: #202640;
    border: 1px solid #6C5CE7;
}
QFrame#GamingDeviceCard[deviceStatus="available"] { border-right: 3px solid #22C55E; }
QFrame#GamingDeviceCard[deviceStatus="running"] { border-right: 3px solid #6C5CE7; }
QFrame#GamingDeviceCard[deviceStatus="paused"] { border-right: 3px solid #F59E0B; }
QFrame#GamingDeviceCard[deviceStatus="maintenance"] { border-right: 3px solid #EF4444; }
QLabel { background-color: transparent; border: none; font-size: 13px; }
QLabel#RoomCardArt { background-color: transparent; border: none; }
QLabel#DeviceIconTile {
    background-color: rgba(108, 92, 231, 0.16);
    border: 1px solid rgba(108, 92, 231, 0.40);
    border-radius: 10px;
}
QLabel#DeviceName { color: #F8FAFC; font-size: 15px; font-weight: 700; }
QLabel#DeviceRoom { color: #9AA3BD; font-size: 13px; }
QLabel#DeviceCategory, QLabel#DeviceRate, QLabel#DevicePlayers {
    background-color: rgba(108, 92, 231, 0.14);
    border: 1px solid #2A3150;
    border-radius: 8px;
    color: #E2E8F0;
    font-size: 13px;
    font-weight: 700;
    padding: 0 8px;
}
QLabel#StatusPill {
    border-radius: 8px;
    padding: 1px 8px;
    font-size: 13px;
    font-weight: 700;
}
QLabel#StatusPill[kind="available"] {
    color: #86EFAC; background-color: rgba(34, 197, 94, 0.16);
    border: 1px solid #22C55E;
}
QLabel#StatusPill[kind="running"] {
    color: #D8D2FF; background-color: rgba(108, 92, 231, 0.18);
    border: 1px solid #6C5CE7;
}
QLabel#StatusPill[kind="paused"] {
    color: #FDE68A; background-color: rgba(245, 158, 11, 0.16);
    border: 1px solid #F59E0B;
}
QLabel#StatusPill[kind="maintenance"] {
    color: #FCA5A5; background-color: rgba(239, 68, 68, 0.16);
    border: 1px solid #EF4444;
}
QFrame#DeviceTimerPanel {
    background-color: #0F1220;
    border: 1px solid #2A3150;
    border-radius: 12px;
}
QLabel#DeviceTime {
    color: #F8FAFC;
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 16px;
    font-weight: 700;
}
QLabel#DeviceCharge { color: #F8FAFC; font-size: 13px; font-weight: 700; }
QLabel#DeviceOrders { color: #9AA3BD; font-size: 13px; }
QLabel#RoomCardStart { color: #9AA3BD; font-size: 13px; font-weight: 400; }
QPushButton {
    min-height: 34px;
    max-height: 34px;
    border-radius: 10px;
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
    padding: 0 10px;
}
QPushButton[kind="success"] {
    background-color: #22C55E;
    border: 1px solid #22C55E;
    color: #FFFFFF;
}
QPushButton[kind="success"]:hover {
    background-color: #16A34A;
    border-color: #4ADE80;
}
QPushButton[kind="danger"] {
    background-color: #EF4444;
    border: 1px solid #EF4444;
    color: #FFFFFF;
}
QPushButton[kind="danger"]:hover {
    background-color: #DC2626;
    border-color: #F87171;
}
QPushButton[kind="primary"] {
    background-color: #6C5CE7;
    border: 1px solid #6C5CE7;
    color: #FFFFFF;
}
QPushButton[kind="primary"]:hover {
    background-color: #7D6FF0;
    border-color: #8B7DF2;
}
QPushButton[kind="ghost"] {
    background-color: #0F1220;
    border: 1px solid #2A3150;
    color: #E2E8F0;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(108, 92, 231, 0.16);
    border-color: #6C5CE7;
    color: #FFFFFF;
}
QPushButton:disabled {
    background-color: #14182B;
    border-color: #242A44;
    color: #5E6884;
}
"""

DASH_QSS = """
QFrame#SessionSummaryCard {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QLabel#SessionSummaryTitle { color: #9AA3BD; font-size: 13px; font-weight: 400; }
QLabel#SessionSummaryValue {
    color: #F8FAFC;
    font-size: 15px;
    font-weight: 700;
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}
QPushButton[cat="true"] {
    min-height: 32px;
    max-height: 32px;
    padding: 0 12px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
}
"""

DETAIL_QSS = """
* {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}
QWidget {
    background-color: #070D1A;
}
QFrame#DeviceDetailCard {
    background-color: #0D1626;
    border: 1px solid #1C2A44;
    border-radius: 14px;
    padding: 14px;
}
QLabel#RoomSectionTitle {
    color: %(text_main)s;
    font-size: 15px;
    font-weight: 700;
    padding-bottom: 2px;
}
QLabel#RoomActionCaption {
    color: %(accent_soft)s;
    background-color: %(active_fill)s;
    border: none;
    border-right: 3px solid %(accent_soft)s;
    border-radius: 8px;
    padding: 0 8px;
    font-size: 13px;
    font-weight: 700;
}
QLabel#RoomInfoRow {
    color: %(row_text)s;
    font-size: 13px;
    padding: 0 2px;
}
QTableWidget {
    background-color: %(table_bg)s;
    alternate-background-color: %(table_alt)s;
    border: 1px solid %(card_border)s;
    border-radius: 12px;
    gridline-color: transparent;
    color: %(text_main)s;
    font-size: 13px;
}
QTableWidget::item { padding: 4px 8px; border: none; }
QTableWidget::item:selected {
    background-color: %(active_fill)s;
    color: %(text_main)s;
}
QHeaderView::section {
    background-color: %(table_alt)s;
    border: none;
    border-bottom: 1px solid %(card_border)s;
    padding: 5px 8px;
    color: %(header_text)s;
    font-size: 13px;
    font-weight: 700;
}
QTableWidget QPushButton {
    min-height: 28px;
    max-height: 30px;
    padding: 0 10px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 700;
}
QFrame#RoomFigureCell {
    background-color: #0A1424;
    border: 1px solid #17253D;
    border-radius: 10px;
}
QFrame#RoomFigureCell[tinted="true"] {
    background-color: #0F2A32;
    border: 1px solid #1E5A63;
}
QLabel#RoomFigureLabel {
    color: #6B80A0;
    font-size: 10px;
    font-weight: 400;
    background: transparent;
    border: none;
}
QLabel#RoomFigureLabel[tinted="true"] { color: #7DD3FC; }
QLabel#RoomFigureValue {
    color: #EAF2FF;
    font-size: 15px;
    font-weight: 700;
    background: transparent;
    border: none;
}
QLabel#RoomFigureValue[tinted="true"] {
    color: #A7F3D0;
    font-size: 19px;
    font-weight: 700;
}
""" % {
    "card_bg": theme_constants.CARD_BG,
    "card_border": theme_constants.CARD_BORDER,
    "radius": theme_constants.CARD_RADIUS,
    "text_main": theme_constants.TEXT_MAIN,
    "accent_soft": theme_constants.ICON_ACTIVE,
    "active_fill": theme_constants.ACTIVE_FILL,
    "row_text": theme_constants.MUTED_STRONG,
    "table_bg": theme_constants.TRAY_FILL,
    "table_alt": theme_constants.CAPSULE_FILL,
    "header_text": theme_constants.VERSION_TEXT,
}


def _hero_qss(metrics) -> str:
    """لوحة الوقت: خط ثابت العرض، ولون الساعة #38BDF8، بدون لوحة زرقاء."""
    return (
        "QLabel#DeviceTime {"
        " color: #38BDF8;"
        " background-color: transparent;"
        " border: none;"
        " font-family: \"Consolas\", \"Cairo\", monospace;"
        " font-size: 50px;"
        " font-weight: 700;"
        " padding: 2px 10px;"
        "}"
    )

ACTION_QSS = """
QPushButton {
    min-height: 0px;
    padding-top: 2px;
    padding-bottom: 2px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
}
"""

ACCENT_QSS = """
QPushButton#SessionTimeEdit {
    min-height: 0px;
    background-color: #12203C;
    border: 1px solid #24406E;
    border-radius: 10px;
    color: #DCE8FF;
    font-size: 12.5px;
    font-weight: 700;
    padding-top: 4px;
    padding-bottom: 4px;
}
QPushButton#SessionTimeEdit:disabled {
    background-color: #14182B;
    border-color: #242A44;
    color: #5E6884;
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
def _level(width: int) -> int:
    """مستوى الشاشة من عرض المحتوى: 0 لأقل من 1000، و3 من 1400 وطالع."""
    level = 0
    for index, minimum in enumerate(LEVEL_WIDTHS):
        if width >= minimum:
            level = index
    return level


def _metrics(page) -> dict:
    return LEVELS[_level(int(page.width()))]


def _balance_columns(page, metrics) -> None:
    grid = getattr(page, "info_grid", None)
    if grid is None:
        return
    # The session card keeps the slack; the two side columns get a floor.
    grid.setColumnStretch(0, 0)
    grid.setColumnStretch(1, 1)
    grid.setColumnStretch(2, 0)
    grid.setColumnMinimumWidth(0, metrics["device"])
    grid.setColumnMinimumWidth(2, metrics["actions"])
    grid.setHorizontalSpacing(metrics["gap"] + 4)
    grid.setVerticalSpacing(metrics["gap"] + 4)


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


def _caption(card, text: str, metrics) -> QLabel:
    captions = getattr(card, "_roomui_captions", None)
    if captions is None:
        captions = {}
        card._roomui_captions = captions
    label = captions.get(text)
    if label is None:
        label = QLabel(text, card)
        label.setObjectName("RoomActionCaption")
        captions[text] = label
    # ارتفاع السطر من خط الليبل نفسه: لو الخط أكبر من رقم الجدول بيتوسّع،
    # والا النص بيتقص ويبان كأن الكابشن مش موجود.
    label.setFixedHeight(max(metrics["caption"], label.fontMetrics().height() + 2))
    label.setStyleSheet(
        "color: #8ECBFF; background-color: #0E1D3B; border: none;"
        " border-right: 3px solid #8ECBFF; border-radius: 8px;"
        " padding: 0 8px; font-size: 13px; font-weight: 700;"
    )
    label.setGraphicsEffect(None)
    label.show()
    return label


def _button_height(text: str) -> int:
    return 70 if "بدء" in (text or "") else 40


def _button_qss(text: str, height: int) -> str:
    t = text or ""
    if "بدء" in t:
        fill, border, color, font = "#0E9F6E", "#34D399", "#FFFFFF", 15
    elif "إضافة طلب" in t:
        fill, border, color, font = "#0E2E24", "#1E5540", "#6EE7A8", 12.5
    elif "إيقاف" in t or "صيانة" in t:
        fill, border, color, font = "#2A2213", "#5A4620", "#FBBF24", 12.5
    elif "إنهاء" in t:
        fill, border, color, font = "#2A1620", "#5A2430", "#FCA5A5", 12.5
    else:
        fill, border, color, font = "#12203C", "#24406E", "#DCE8FF", 12.5
    return (
        "QPushButton {"
        " min-height: %dpx; max-height: %dpx;"
        " border-radius: 10px;"
        " background-color: %s;"
        " border: 1px solid %s;"
        " color: %s;"
        " font-size: %spx;"
        " font-weight: 700;"
        " padding: 0 10px;"
        "}"
    ) % (height, height, fill, border, color, font)


def _style_action(button, metrics) -> None:
    text = button.text()
    height = _button_height(text)
    button.setStyleSheet(_button_qss(text, height))
    button.setMinimumHeight(height)
    button.setMaximumHeight(height)
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setIconSize(QSize(16, 16))
    button.setGraphicsEffect(None)
    button.setCursor(Qt.CursorShape.ArrowCursor)
    button._premium_hover_feedback = _NO_HOVER


class _NoHover:
    def eventFilter(self, *args, **kwargs):
        return False


_NO_HOVER = _NoHover()


def _regroup_actions(card, buttons, metrics) -> None:
    layout = card.layout()
    title = layout.itemAt(0).widget()
    # Delete stale primary captions from previous passes completely.
    for stale in list(card.findChildren(QLabel, "RoomPrimaryCaption")):
        stale.hide()
        stale.setParent(None)
        stale.deleteLater()
    card._roomui_primary_caption = None
    for widget in _widgets(layout):
        if widget is not title:
            widget.hide()
            widget.setGraphicsEffect(None)
            layout.removeWidget(widget)
    while layout.count() > 1:
        layout.takeAt(layout.count() - 1)

    layout.setSpacing(metrics["action_gap"])
    layout.setContentsMargins(metrics["pad_h"], metrics["pad_v"],
                              metrics["pad_h"], metrics["pad_v"])
    title.setObjectName("RoomSectionTitle")
    title.setFixedHeight(metrics["title"])
    title.setStyleSheet(
        "color: #F4F8FF; font-size: 15px; font-weight: 700;"
        " background: transparent; border: none;"
    )
    title.setGraphicsEffect(None)

    caption_height = 0
    buckets: list[list] = [[] for _ in range(len(ACTION_GROUPS) + 1)]
    for button in buttons:
        buckets[_group_of(button)].append(button)

    for index, group in enumerate(ACTION_GROUPS):
        bucket = buckets[index]
        if not bucket:
            continue
        caption = _caption(card, group[0], metrics)
        caption_height = caption.height()
        caption.show()
        layout.removeWidget(caption)
        layout.addWidget(caption)
        for button in bucket:
            _style_action(button, metrics)
            button.show()
            layout.addWidget(button)
            if "بدء" in (button.text() or ""):
                pcaption = getattr(card, "_roomui_primary_caption", None)
                if pcaption is None:
                    pcaption = QLabel("الإجراء الأساسي الآن — يبدأ حساب الوقت فورًا", card)
                    card._roomui_primary_caption = pcaption
                pcaption.setObjectName("RoomPrimaryCaption")
                pcaption.setWordWrap(True)
                pcaption.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
                pcaption.setContentsMargins(0, 4, 0, 4)
                pcaption.setStyleSheet(
                    "color: #5B7191; font-size: 9.5px; font-weight: 400;"
                    " background: transparent; border: none;"
                )
                pcaption.setMinimumHeight(20)
                pcaption.setMaximumHeight(28)
                pcaption.setGraphicsEffect(None)
                pcaption.show()
                layout.addWidget(pcaption)
    for button in buckets[len(ACTION_GROUPS)]:
        _style_action(button, metrics)
        layout.addWidget(button)
    layout.addStretch(1)

    # A box layout will happily compress fixed-height items past each other
    # when the window is short; the floor turns that into plain clipping at the
    # bottom of the page, which is what the shipped screen already did.
    captioned = sum(1 for bucket in buckets[:len(ACTION_GROUPS)] if bucket)
    total = len(buttons)
    has_primary = any("بدء" in (b.text() or "") for b in buttons)
    extra_caption = 30 if has_primary else 0
    extra_gap = 1 if has_primary else 0
    button_heights = sum(_button_height(b.text()) for b in buttons)
    needed = (metrics["pad_v"] * 2 + metrics["title"]
              + captioned * caption_height + button_heights + extra_caption
              + metrics["action_gap"] * (1 + captioned + total - 1 + extra_gap))
    card.setMinimumHeight(needed)


def _dress_actions(page, metrics) -> int:
    """Session control, then money, then close-out, then maintenance."""
    card = _card(page, "الإجراءات")
    if card is None:
        return 0
    card.setStyleSheet(
        "background-color: #0D1626; border: 1px solid #1C2A44;"
        " border-radius: 14px;"
    )
    card.setGraphicsEffect(None)
    card.setMinimumWidth(metrics["actions"])
    buttons = [w for w in _widgets(card.layout()) if isinstance(w, QPushButton)]
    # البصمة فيها الأزرار نفسها والمستوى الحالي: مستوى جديد = إعادة ترتيب
    # بالقياسات الجديدة، وبدون كده الأزرار بتفضل على ارتفاع المستوى القديم.
    signature = (tuple(id(button) for button in buttons),
                 metrics["button"], metrics["caption"], metrics["action_gap"],
                 metrics["pad_h"], metrics["pad_v"], metrics["title"])
    if signature != getattr(page, "_roomui_action_signature", None):
        page._roomui_action_signature = signature
        _regroup_actions(card, buttons, metrics)
    else:
        for button in buttons:
            _style_action(button, metrics)
        pc = getattr(card, "_roomui_primary_caption", None)
        if pc is not None:
            pc.setStyleSheet(
                "color: #5B7191; font-size: 9.5px; font-weight: 400;"
                " background: transparent; border: none;"
            )
            pc.setContentsMargins(0, 4, 0, 4)
            pc.setGraphicsEffect(None)
            pc.show()
    return len(buttons)


def _dress_session_card(page, metrics) -> None:
    card = _card(page, "معلومات الجلسة")
    if card is None:
        return
    card.setStyleSheet(
        "background-color: #0D1626; border: 1px solid #1C2A44;"
        " border-radius: 14px;"
    )
    card.setGraphicsEffect(None)
    layout = card.layout()
    layout.setSpacing(metrics["gap"])
    layout.setContentsMargins(metrics["pad_h"], metrics["pad_v"],
                              metrics["pad_h"], metrics["pad_v"])

    hero = card.findChild(QLabel, "DeviceTime")
    if hero is not None:
        hero.setVisible(True)
        hero.setGraphicsEffect(None)
    title = _widgets(layout)[0] if layout.count() else None
    if title is not None:
        title.setObjectName("RoomSectionTitle")
        title.setFixedHeight(metrics["title"])
        title.setStyleSheet(
            "color: #F4F8FF; font-size: 15px; font-weight: 700;"
            " background: transparent; border: none;"
        )
        title.setGraphicsEffect(None)
    for widget in _widgets(layout):
        if widget is hero or widget is title:
            continue
        if isinstance(widget, QLabel):
            if not widget.isVisible():
                widget.setMinimumHeight(0)
                widget.setMaximumHeight(0)
                widget.setGraphicsEffect(None)
                continue
            widget.setObjectName("RoomInfoRow")
            widget.setMinimumHeight(metrics["row"])
            widget.setMaximumHeight(metrics["row"] + 2)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            widget.setStyleSheet(
                "color: #A8BCD8; font-size: 13px; background: transparent;"
                " border: none; padding: 0 2px;"
            )
            widget.setGraphicsEffect(None)
            widget.setCursor(Qt.CursorShape.ArrowCursor)
            widget._premium_hover_feedback = _NO_HOVER

    if hero is not None:
        # The shipped page buries the running clock in the middle of the list;
        # it is the one number that changes every second, so it goes on top.
        if layout.indexOf(hero) != 1:
            layout.removeWidget(hero)
            layout.insertWidget(1, hero)
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hero.setMinimumHeight(metrics["hero"])
        hero.setMaximumHeight(metrics["hero"] + 6)
        hero.setStyleSheet(_hero_qss(metrics))
        hero.setGraphicsEffect(None)
        hero.setCursor(Qt.CursorShape.ArrowCursor)
        hero._premium_hover_feedback = _NO_HOVER

    table = card.findChild(QTableWidget, "SessionDepositTable")
    if table is not None:
        _tidy_table(table, DEPOSIT_TABLE_MIN, metrics)


def _dress_device_card(page, metrics) -> None:
    """Six key/value rows instead of six labels stretched over the card."""
    card = _card(page, "معلومات الجهاز")
    if card is None:
        return
    card.setStyleSheet(
        "background-color: #0D1626; border: 1px solid #1C2A44;"
        " border-radius: 14px;"
    )
    card.setGraphicsEffect(None)
    layout = card.layout()
    layout.setSpacing(metrics["gap"])
    layout.setContentsMargins(metrics["pad_h"], metrics["pad_v"],
                              metrics["pad_h"], metrics["pad_v"])
    widgets = _widgets(layout)
    title = widgets[0] if widgets else None
    for widget in widgets:
        if widget is title:
            widget.setObjectName("RoomSectionTitle")
            widget.setFixedHeight(metrics["title"])
            continue
        if not isinstance(widget, QLabel):
            continue
        widget.setObjectName("RoomInfoRow")
        widget.setMinimumHeight(metrics["row"])
        widget.setMaximumHeight(metrics["row"] + 2)
        widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        widget.setStyleSheet(
            "color: #A8BCD8; font-size: 13px; background: transparent;"
            " border: none; padding: 0 2px;"
        )
        widget.setGraphicsEffect(None)
        widget.setCursor(Qt.CursorShape.ArrowCursor)
        widget._premium_hover_feedback = _NO_HOVER
    if not getattr(card, "_roomui_stretch", False):
        card._roomui_stretch = True
        layout.addStretch(1)


def _tidy_table(table, minimum_height: int, metrics) -> None:
    table.setMinimumHeight(minimum_height)
    table.setShowGrid(False)
    table.setAlternatingRowColors(True)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(metrics["table_row"])
    table.horizontalHeader().setFixedHeight(metrics["table_header"])
    table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)


def _orders_card(page):
    table = getattr(page, "orders_table", None)
    widget = table.parent() if table is not None else None
    while widget is not None and widget is not page:
        if widget.objectName() == "DeviceDetailCard":
            return widget
        widget = widget.parent()
    return None


def _trim_orders(page, metrics) -> None:
    table = getattr(page, "orders_table", None)
    if table is None:
        return
    _tidy_table(table, ORDERS_TABLE_MIN, metrics)
    table.horizontalHeader().setMinimumSectionSize(52)
    card = _orders_card(page)
    if card is None:
        return
    # كارت الطلبات كان الوحيد اللي لسه على الهامش والخط القديم.
    layout = card.layout()
    if layout is None:
        return
    layout.setSpacing(metrics["gap"])
    layout.setContentsMargins(metrics["pad_h"], metrics["pad_v"],
                              metrics["pad_h"], metrics["pad_v"])
    for widget in _widgets(layout):
        if isinstance(widget, QLabel):
            widget.setObjectName("RoomSectionTitle")
            widget.setFixedHeight(metrics["title"])
            widget.setStyleSheet(
                "color: #F4F8FF; font-size: 15px; font-weight: 700;"
                " background: transparent; border: none;"
            )
            widget.setGraphicsEffect(None)


def _mark_manual_button(page, metrics) -> None:
    button = page.findChild(QPushButton, "SessionTimeEdit")
    if button is None:
        return
    button.setStyleSheet(ACCENT_QSS)
    button.setMinimumHeight(40)
    button.setMaximumHeight(40)
    button.setGraphicsEffect(None)
    button.setCursor(Qt.CursorShape.ArrowCursor)
    button._premium_hover_feedback = _NO_HOVER
    button.setToolTip("تصحيح وقت بداية جلسة شغّالة — للمالك أو المدير فقط")


def _figure_source(page, name: str):
    """Extract the value part from a session row label like 'تكلفة اللعب: 0.00'."""
    label = getattr(page, name, None)
    if label is None:
        return ""
    try:
        text = label.text() or ""
    except Exception:
        return ""
    if ":" in text:
        return text.split(":", 1)[-1].strip()
    return text.strip()


def _ensure_figure_cells(page) -> None:
    card = _card(page, "معلومات الجلسة")
    if card is None:
        return
    if getattr(card, "_roomui_figures", False):
        return
    card._roomui_figures = True

    from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QFontMetrics

    container = QWidget(card)
    container.setObjectName("RoomFigureRow")
    row = QHBoxLayout(container)
    row.setContentsMargins(0, 4, 0, 4)
    row.setSpacing(6)

    specs = (
        ("تكلفة اللعب", "sess_gaming", False),
        ("طلبات", "sess_orders", False),
        ("إجمالي الحساب", "sess_total", False),
        ("المدفوع مقدمًا", "sess_deposit_total", False),
        ("المتبقي", "sess_due", True),
    )
    cells = []
    labels = []
    for label_text, source, tinted in specs:
        cell = QFrame(container)
        cell.setObjectName("RoomFigureCell")
        cell.setProperty("tinted", True if tinted else False)
        if tinted:
            cell.setStyleSheet(
                "background-color: #0F2A32; border: 1px solid #1E5A63;"
                " border-radius: 10px;"
            )
        else:
            cell.setStyleSheet(
                "background-color: #0A1424; border: 1px solid #17253D;"
                " border-radius: 10px;"
            )
        cell.setGraphicsEffect(None)
        v = QVBoxLayout(cell)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(2)
        lbl = QLabel(label_text, cell)
        lbl.setObjectName("RoomFigureLabel")
        lbl.setProperty("tinted", True if tinted else False)
        lbl.setWordWrap(False)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if tinted:
            lbl.setStyleSheet(
                "color: #7DD3FC; font-size: 10px; font-weight: 400;"
                " background: transparent; border: none;"
            )
        else:
            lbl.setStyleSheet(
                "color: #6B80A0; font-size: 10px; font-weight: 400;"
                " background: transparent; border: none;"
            )
        lbl.setGraphicsEffect(None)
        lbl.setCursor(Qt.CursorShape.ArrowCursor)
        lbl._premium_hover_feedback = _NO_HOVER
        val = QLabel("", cell)
        val.setObjectName("RoomFigureValue")
        val.setProperty("tinted", True if tinted else False)
        val.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if tinted:
            val.setStyleSheet(
                "color: #A7F3D0; font-size: 19px; font-weight: 700;"
                " background: transparent; border: none;"
            )
        else:
            val.setStyleSheet(
                "color: #EAF2FF; font-size: 15px; font-weight: 700;"
                " background: transparent; border: none;"
            )
        val.setGraphicsEffect(None)
        val.setCursor(Qt.CursorShape.ArrowCursor)
        val._premium_hover_feedback = _NO_HOVER
        v.addWidget(lbl)
        v.addWidget(val)
        row.addWidget(cell, 1)
        cells.append((source, val))
        labels.append(lbl)

    # Size every cell from the widest label + 22px padding.
    widest = 0
    for lbl in labels:
        fm = QFontMetrics(lbl.font())
        widest = max(widest, fm.horizontalAdvance(lbl.text()))
    cell_width = widest + 22
    for source, val in cells:
        # find the cell parent of val
        pass
    for i in range(container.layout().count()):
        cell = container.layout().itemAt(i).widget()
        if cell is not None:
            cell.setMinimumWidth(cell_width)
            cell.setMaximumWidth(10**9)

    card._roomui_figure_cells = cells

    # Hide the now-duplicated figure rows; cells are the visible source.
    for attr in ("sess_elapsed", "sess_gaming", "sess_orders", "sess_total",
                 "sess_deposit_total", "sess_due"):
        w = getattr(page, attr, None)
        if w is not None:
            w.setVisible(False)
            w.setMinimumHeight(0)
            w.setMaximumHeight(0)
            w.setGraphicsEffect(None)

    # Insert container into session card layout after the timer hero.
    layout = card.layout()
    hero = page.findChild(__import__("PySide6.QtWidgets", fromlist=["QLabel"]).QLabel, "DeviceTime")
    pos = 2
    if hero is not None:
        pos = max(2, layout.indexOf(hero) + 1)
    layout.insertWidget(pos, container)
    container.show()


def _sync_figure_cells(page) -> None:
    card = _card(page, "معلومات الجلسة")
    if card is None or not getattr(card, "_roomui_figures", False):
        return
    for source, val in getattr(card, "_roomui_figure_cells", []):
        val.setText(_figure_source(page, source))


def _clear_shadows(page) -> None:
    """Remove any drop-shadow/graphics effect from every widget on the detail page."""
    for widget in page.findChildren(QWidget):
        try:
            widget.setGraphicsEffect(None)
        except Exception:
            pass
        try:
            widget.setCursor(Qt.CursorShape.ArrowCursor)
        except Exception:
            pass
        try:
            widget._premium_hover_feedback = _NO_HOVER
        except Exception:
            pass


def _apply(page) -> None:
    """مستوى واحد بيتطبّق في المرة — كل قياس جاي من جدول المستويات."""
    _clear_shadows(page)
    metrics = _metrics(page)
    page._roomui_level = _level(int(page.width()))
    _balance_columns(page, metrics)
    _dress_actions(page, metrics)
    _dress_session_card(page, metrics)
    _ensure_figure_cells(page)
    _sync_figure_cells(page)
    _dress_device_card(page, metrics)
    _trim_orders(page, metrics)
    _mark_manual_button(page, metrics)
    _stack_orders(page)


def fix(page) -> bool:
    if getattr(page, "_roomui_fixed", False):
        return False
    page.setStyleSheet(DETAIL_QSS)
    page.setGraphicsEffect(None)
    _apply(page)
    page._roomui_fixed = True
    _log("fixed", type(page).__name__, page.width(), "x", page.height(),
         "level", _level(page.width()))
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
            _apply(self)
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda target=self: _apply(target))
        except Exception as exc:
            _log("re-dress failed:", exc)
        return result

    page_class.load = load

    # Keep figure cells in sync with the (hidden) source rows after every refresh.
    if hasattr(page_class, "refresh"):
        original_refresh = page_class.refresh

        def refresh(self, *args, **kwargs):
            result = original_refresh(self, *args, **kwargs)
            try:
                _sync_figure_cells(self)
            except Exception as exc:
                _log("figure sync failed:", exc)
            return result

        page_class.refresh = refresh

    # الـ vendor بيعيد توزيع الـ info_grid جوه resizeEvent، وده كان بيرجّع
    # كارت الطلبات فوق ويخلي الإجراءات تحت — فكل تغيير حجم بيبطل الترتيب.
    # بنعيد التثبيت بعد ما resize يستقر، بنفس فكرة الـ dashboard.
    original_resize = page_class.resizeEvent

    def resizeEvent(self, event):
        result = original_resize(self, event)
        try:
            from PySide6.QtCore import QTimer
            # المستوى بيتحسب من عرض المحتوى الجديد، ثم ترتيب الخلايا بيتثبّت
            # مرة دلوقتي ومرة بعد ما إعادة توزيع الـ vendor المؤجَّلة تخلص.
            _apply(self)
            QTimer.singleShot(0, lambda target=self: _apply(target))
            QTimer.singleShot(120, lambda target=self: _apply(target))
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
        # The room detail page is created during SessionsPage init; dress it now.
        detail = getattr(self, "detail_page", None)
        if detail is not None:
            try:
                fix(detail)
            except Exception as exc:
                _log("detail fix via dashboard failed:", exc)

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
