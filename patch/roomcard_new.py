"""hossgaming.roomcard — كروت الأوض بشكل Gaming نيون فوق hossgaming.roomui.

القواعد اللي الموديول ده ماشي عليها (نفس قواعد أي موديول تاني هنا):
  * مافيش أي منطق اتلمس: الجلسات، المؤقت، التكلفة، الأرباح وقاعدة البيانات
    زي ما هي بالمللي. الشغل كله رسم وإعادة توزيع بكسل.
  * بيتركّب بعد roomui، فالـ wrappers بتاعته هي الخارجية — أي الـ stylesheet
    والارتفاعات بتاعته هي اللي بتكسب.
  * مافيش widget اتنقل لأب تاني ولا layout اتفك: الفن عبارة عن QLabel ابن
    للكارت متحطوط بـ setGeometry جوه هامش محجوز، فكل إشارات الـ vendor
    والأزرار واستعلامات roomui بالاسم تفضل شغّالة.

الكثافة هجينة حسب العرض (اختيار المستخدم):
  * شاشة كاملة  -> عمودين، والفن في شريط محجوز على الشمال (الـ RTL).
  * نافذة المحل  -> تلات أعمدة، والفن خلفية شفافة ورا البيانات.
  * عرض ضيق      -> نفس قياس roomui بالظبط، من غير فن.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QIcon, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPixmap)
from PySide6.QtWidgets import (QFrame, QGraphicsDropShadowEffect, QLabel,
                               QPushButton, QSizePolicy)

MODULE_NAME = "roomcard"

ART_NAME = "RoomCardArt"
ART_FILES = {
    "ps5": "roomcard_ps.jpg",
    "ps4": "roomcard_ps.jpg",
    "pc": "roomcard_pc.jpg",
    "billiards": "roomcard_billiards.jpg",
}

# --------------------------------------------------------------------------
# مقاسات
# --------------------------------------------------------------------------
WIDE_CARD = 470      # الكارت الأعرض من كده بياخد شريط فن محجوز
MID_CARD = 300       # أقل من كده نرجع لقياس roomui من غير فن
WIDE_PAGE = 1180     # عرض الشبكة اللي يدي عمودين
MID_PAGE = 760       # عرض الشبكة اللي يدي تلات أعمدة

CARD_HEIGHT_WIDE = 244
CARD_HEIGHT_WIDE_MIN = 226
CARD_HEIGHT_MID = 168
CARD_RADIUS = 18
ART_RADIUS = 12
ART_PAD = 7
BAND_RATIO = 0.30
BAND_MIN = 130
BAND_MAX = 240
BAND_GAP = 10
MARGIN_H = 10
MARGIN_V = 8
ART_OPACITY_MID = 0.18

# ارتفاعات roomui الأصلية — بنرجّعها لما الكثافة تنزل عن «واسع».
TIER_HEIGHTS = {
    "wide": {
        "DeviceName": 26, "DeviceRoom": 18,
        "DeviceCategory": 24, "DeviceRate": 24, "DevicePlayers": 24,
        "DeviceTime": 36, "DeviceCharge": 17, "DeviceOrders": 17,
        "RoomCardStart": 16, "timer": 84, "button": 34,
    },
    "mid": {
        "DeviceName": 20, "DeviceRoom": 20,
        "DeviceCategory": 20, "DeviceRate": 20, "DevicePlayers": 20,
        "DeviceTime": 24, "DeviceCharge": 15, "DeviceOrders": 15,
        "RoomCardStart": 14, "timer": 44, "button": 30,
    },
    "narrow": {
        "DeviceName": 20, "DeviceRoom": 20,
        "DeviceCategory": 20, "DeviceRate": 20, "DevicePlayers": 20,
        "DeviceTime": 24, "DeviceCharge": 15, "DeviceOrders": 15,
        "RoomCardStart": 14, "timer": 44, "button": 30,
    },
}

STATUS_EDGE = {
    "available": "#22e07f",
    "running": "#a78bfa",
    "paused": "#fbbf24",
    "maintenance": "#f43f5e",
}

# أيقونتين جديدتين لعائلة أيقونات البرنامج (hossgaming.skin) — إضافة فقط،
# مافيش أي أيقونة موجودة اتغيّرت أو اتشالت.
EXTRA_ICONS = {
    "play": '<path d="M8.4 5.6 18.6 12 8.4 18.4z"/>',
    "cart": (
        '<circle cx="9" cy="19.6" r="1.4"/><circle cx="17" cy="19.6" r="1.4"/>'
        '<path d="M3 4.5h2l2.4 10.6h10.2l2-7.9H6.1"/>'
    ),
}

NEON_QSS = """
QFrame#GamingDeviceCard {
    background: qlineargradient(x1:0, y1:0, x2:0.9, y2:1,
        stop:0 rgba(19, 32, 66, 0.95),
        stop:0.45 rgba(10, 18, 38, 0.96),
        stop:1 rgba(35, 22, 70, 0.93));
    border: 1px solid #2b3f6e;
    border-top: 1px solid rgba(150, 190, 255, 0.32);
    border-radius: __RADIUS__px;
}
QFrame#GamingDeviceCard:hover {
    background: qlineargradient(x1:0, y1:0, x2:0.9, y2:1,
        stop:0 rgba(26, 44, 90, 0.97),
        stop:0.45 rgba(13, 24, 52, 0.97),
        stop:1 rgba(48, 31, 92, 0.95));
    border: 1px solid #38bdf8;
    border-top: 1px solid rgba(186, 230, 253, 0.58);
}
QFrame#GamingDeviceCard[deviceStatus="available"] { border-right: 3px solid #22e07f; }
QFrame#GamingDeviceCard[deviceStatus="running"] { border-right: 3px solid #a78bfa; }
QFrame#GamingDeviceCard[deviceStatus="paused"] { border-right: 3px solid #fbbf24; }
QFrame#GamingDeviceCard[deviceStatus="maintenance"] { border-right: 3px solid #f43f5e; }
QLabel { background-color: transparent; border: none; }
QLabel#RoomCardArt { background-color: transparent; border: none; }
QLabel#DeviceIconTile {
    background-color: rgba(124, 58, 237, 0.18);
    border: 1px solid #3d4486;
    border-radius: 10px;
}
QLabel#DeviceName { color: #f4f8ff; font-size: __NAME_PX__px; font-weight: 800; }
QLabel#DeviceRoom { color: #93a9cf; font-size: __ROOM_PX__px; font-weight: 600; }
QLabel#DeviceCategory, QLabel#DeviceRate, QLabel#DevicePlayers {
    background-color: rgba(59, 130, 246, 0.15);
    border: 1px solid #33487c;
    border-radius: 8px;
    color: #c0d4f6;
    font-size: __META_PX__px;
    font-weight: 700;
    padding: 0 8px;
}
QLabel#StatusPill {
    border-radius: 8px;
    padding: 1px 9px;
    font-size: __META_PX__px;
    font-weight: 800;
}
QLabel#StatusPill[kind="available"] {
    color: #7dffc0; background-color: rgba(34, 224, 127, 0.16);
    border: 1px solid #25b06c;
}
QLabel#StatusPill[kind="running"] {
    color: #d6c2ff; background-color: rgba(167, 139, 250, 0.18);
    border: 1px solid #7a5cd6;
}
QLabel#StatusPill[kind="paused"] {
    color: #ffe2a3; background-color: rgba(251, 191, 36, 0.16);
    border: 1px solid #c48f2e;
}
QLabel#StatusPill[kind="maintenance"] {
    color: #ffb7c1; background-color: rgba(244, 63, 94, 0.17);
    border: 1px solid #c44b62;
}
QFrame#DeviceTimerPanel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(8, 17, 36, 0.90),
        stop:1 rgba(23, 15, 50, 0.88));
    border: 1px solid #2d4f92;
    border-radius: 12px;
}
QLabel#DeviceTime {
    color: #7dd3fc;
    font-family: "Consolas", "Cascadia Mono", monospace;
    font-size: __TIME_PX__px;
    font-weight: 700;
    letter-spacing: __SPACE_PX__px;
}
QLabel#DeviceCharge { color: #e2ebff; font-size: __META_PX__px; font-weight: 700; }
QLabel#DeviceOrders { color: #93a9cf; font-size: __META_PX__px; }
QLabel#RoomCardStart { color: #8b9dc4; font-size: __SMALL_PX__px; font-weight: 700; }
QPushButton {
    min-height: 0px;
    max-height: __BTN_H__px;
    border-radius: 10px;
    font-size: __BTN_TXT__px;
    font-weight: 800;
    padding: 0 9px;
}
QPushButton[kind="success"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #2563eb, stop:1 #7c3aed);
    border: 1px solid #60a5fa; color: #ffffff;
}
QPushButton[kind="success"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #3b82f6, stop:1 #8b5cf6);
    border-color: #a5c8ff;
}
QPushButton[kind="danger"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #f43f5e, stop:1 #b91c3a);
    border: 1px solid #fb7185; color: #ffffff;
}
QPushButton[kind="danger"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #fb5c74, stop:1 #cf2444);
    border-color: #fda4af;
}
QPushButton[kind="primary"] {
    background-color: rgba(124, 58, 237, 0.24);
    border: 1px solid #6d5bd0; color: #e0d5ff;
}
QPushButton[kind="primary"]:hover {
    background-color: rgba(139, 92, 246, 0.36);
    border-color: #a78bfa; color: #f3edff;
}
QPushButton[kind="ghost"] {
    background-color: rgba(22, 36, 68, 0.82);
    border: 1px solid #33477a; color: #cfe0fb;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(34, 54, 98, 0.95);
    border-color: #38bdf8; color: #f2f7ff;
}
QPushButton:disabled {
    background-color: #131f36; border-color: #233252; color: #5d6c88;
}
"""

_IMAGES: dict = {}
_PIXMAPS: dict = {}
_ART_PATHS: dict = {}
_ROOMUI_COLUMNS = None


def _log(*parts: object) -> None:
    if "--roomcard-log" in sys.argv:
        print("[roomcard]", *parts, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# الأصول
# --------------------------------------------------------------------------
def _asset_dirs():
    found = []
    override = os.environ.get("WEGAMING_ASSETS")
    if override:
        found.append(Path(override))
    found.append(Path(sys.executable).parent / "_internal" / "hossgaming" / "assets" / "images")
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        found.append(Path(bundle) / "hossgaming" / "assets" / "images")
    found.append(Path(__file__).parent / "assets" / "images")
    return found


def _art_file(category: str):
    """مسار صورة النوع — متخزّن، لأن ده بيتنادى مع كل tick لكل كارت."""
    key = str(category or "").strip().lower()
    if key in _ART_PATHS:
        return _ART_PATHS[key]
    name = ART_FILES.get(key)
    found = None
    if name:
        for folder in _asset_dirs():
            candidate = folder / name
            if candidate.is_file():
                found = candidate
                break
    _ART_PATHS[key] = found
    return found


def _image(path: Path):
    cached = _IMAGES.get(str(path))
    if cached is None:
        try:
            image = QImage(str(path))
        except Exception as exc:                                    # pragma: no cover
            _log("art read failed:", exc)
            image = QImage()
        cached = image if not image.isNull() else False
        _IMAGES[str(path)] = cached
    return cached or None


# --------------------------------------------------------------------------
# القياسات
# --------------------------------------------------------------------------
def _tier(card_width: int) -> str:
    if card_width >= WIDE_CARD:
        return "wide"
    if card_width >= MID_CARD:
        return "mid"
    return "narrow"


def _band(card_width: int) -> int:
    return max(BAND_MIN, min(BAND_MAX, int(card_width * BAND_RATIO)))


def _columns(width: int, cards=()) -> int:
    """عدد الأعمدة حسب عرض الشبكة — الكروت نفسها هي اللي بتقرر شكلها."""
    cards = tuple(cards or ())
    if width <= 0:
        return 1
    if width >= WIDE_PAGE:
        return 2 if len(cards) >= 2 else max(1, len(cards))
    if width >= MID_PAGE:
        return 3 if len(cards) >= 3 else max(1, len(cards))
    if _ROOMUI_COLUMNS is not None:
        return _ROOMUI_COLUMNS(width, cards)
    return max(1, min(3, width // 320))


def _qss(tier: str) -> str:
    if tier == "wide":
        values = {
            "__RADIUS__": CARD_RADIUS, "__NAME_PX__": 17, "__ROOM_PX__": 12,
            "__META_PX__": 12, "__SMALL_PX__": 11,
            "__TIME_PX__": 27, "__SPACE_PX__": 2,
            "__BTN_H__": 34, "__BTN_TXT__": 13,
        }
    else:
        values = {
            "__RADIUS__": 14, "__NAME_PX__": 14, "__ROOM_PX__": 11,
            "__META_PX__": 11, "__SMALL_PX__": 10,
            "__TIME_PX__": 17, "__SPACE_PX__": 1,
            "__BTN_H__": 30, "__BTN_TXT__": 11,
        }
    sheet = NEON_QSS
    for token, value in values.items():
        sheet = sheet.replace(token, str(value))
    return sheet


# --------------------------------------------------------------------------
# الفن
# --------------------------------------------------------------------------
def _rounded(source: QImage, width: int, height: int, radius: int, dpr: float,
             alpha: float = 1.0) -> QPixmap:
    key = (id(source), width, height, radius, dpr, alpha)
    cached = _PIXMAPS.get(key)
    if cached is not None:
        return cached
    wide = max(1, int(round(width * dpr)))
    tall = max(1, int(round(height * dpr)))
    scaled = source.scaled(wide, tall,
                           Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                           Qt.TransformationMode.SmoothTransformation)
    body = QPixmap.fromImage(scaled)
    body.setDevicePixelRatio(dpr)
    pix = QPixmap(wide, tall)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.0, 0.0, float(width), float(height)),
                        float(radius), float(radius))
    painter.setClipPath(path)
    # الشفافية بتتخبز جوه الصورة نفسها: طبقة QGraphicsOpacityEffect دائمة
    # كانت بتاكل خانة الـ effect بتاعة طبقة الحركة (hossgaming.ui21).
    painter.setOpacity(alpha)
    offset_x = (width - body.width() / dpr) / 2.0
    offset_y = (height - body.height() / dpr) / 2.0
    painter.drawPixmap(QPointF(offset_x, offset_y), body)
    painter.end()
    _PIXMAPS[key] = pix
    return pix


def _fallback(category: str, width: int, height: int, radius: int, dpr: float,
              alpha: float = 1.0) -> QPixmap:
    """لو صورة النوع مش موجودة: بلاطة زجاجية بنفس ألوان الكارت + أيقونة الجهاز."""
    key = ("fallback", category, width, height, radius, dpr, alpha)
    cached = _PIXMAPS.get(key)
    if cached is not None:
        return cached
    wide = max(1, int(round(width * dpr)))
    tall = max(1, int(round(height * dpr)))
    pix = QPixmap(wide, tall)
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setOpacity(alpha)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, float(width) - 1.0, float(height) - 1.0),
                        float(radius), float(radius))
    gradient = QLinearGradient(0.0, 0.0, float(width), float(height))
    gradient.setColorAt(0.0, QColor(37, 99, 235, 64))
    gradient.setColorAt(1.0, QColor(124, 58, 237, 74))
    painter.fillPath(path, gradient)
    painter.setPen(QColor("#3d4486"))
    painter.drawPath(path)
    glyph = _glyph(category, min(width, height) * 0.46, dpr)
    if glyph is not None:
        painter.setClipPath(path)
        painter.drawPixmap(QPointF((width - glyph.width() / dpr) / 2.0,
                                   (height - glyph.height() / dpr) / 2.0), glyph)
    painter.end()
    _PIXMAPS[key] = pix
    return pix


def _glyph(category: str, side: float, dpr: float):
    widgets = sys.modules.get("hossgaming.widgets")
    renderer = getattr(widgets, "device_icon", None)
    if renderer is None:
        return None
    try:
        size = max(8, int(round(side)))
        icon = renderer(str(category or ""), "#a9c6ff", size)
        pixmap = icon.pixmap(QSize(size, size))
        if pixmap.isNull():
            return None
        pixmap.setDevicePixelRatio(dpr)
        return pixmap
    except Exception as exc:                                        # pragma: no cover
        _log("glyph failed:", exc)
        return None


def _ensure_art(card) -> QLabel:
    art = card.findChild(QLabel, ART_NAME)
    if art is None:
        art = QLabel(card)
        art.setObjectName(ART_NAME)
        art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    if not getattr(art, "_roomcard_lowered", False):
        art._roomcard_lowered = True
        art.lower()
    return art


def _place_art(card, tier: str) -> None:
    art = _ensure_art(card)
    if tier == "narrow":
        if art.isVisible():
            art.setVisible(False)
        return
    width = int(card.width())
    height = int(card.height())
    if width <= 1 or height <= 1:
        return
    category = str(getattr(card, "device_category", "") or "")
    dpr = float(art.devicePixelRatioF() or 1.0)
    if tier == "wide":
        band = _band(width)
        rect = QRect(ART_PAD, ART_PAD,
                     max(band - 2 * ART_PAD, 48), max(height - 2 * ART_PAD, 48))
        radius = ART_RADIUS
        alpha = 0.42 if str(card.property("deviceStatus") or "") == "maintenance" else 1.0
    else:
        rect = QRect(0, 0, width, height)
        radius = CARD_RADIUS
        alpha = ART_OPACITY_MID
    if art.geometry() != rect:
        art.setGeometry(rect)
    path = _art_file(category)
    source = _image(path) if path is not None else None
    key = (str(path) if path is not None else "fallback", category,
           rect.width(), rect.height(), radius, dpr, alpha)
    if getattr(art, "_roomcard_key", None) != key:
        art._roomcard_key = key
        if source is not None:
            art.setPixmap(_rounded(source, rect.width(), rect.height(), radius, dpr, alpha))
        else:
            art.setPixmap(_fallback(category, rect.width(), rect.height(), radius, dpr, alpha))
    if not art.isVisible():
        art.setVisible(True)


def _sync_icons(card) -> None:
    skin = sys.modules.get("hossgaming.skin")
    renderer = getattr(skin, "_color_pixmap", None)
    if renderer is None:
        return
    scale = max(2.0, float(card.devicePixelRatioF() or 1.0))
    side = 16 if getattr(card, "_roomcard_tier", "") == "wide" else 14
    primary = getattr(card, "primary_btn", None)
    if isinstance(primary, QPushButton):
        kind = "play" if primary.text() == "بدء" else ""
        if getattr(primary, "_roomcard_icon", None) != (kind, side):
            primary._roomcard_icon = (kind, side)
            if kind:
                pixmap = renderer(kind, "#ffffff", scale)
                primary.setIcon(QIcon(pixmap) if pixmap is not None else QIcon())
            else:
                primary.setIcon(QIcon())
            primary.setIconSize(QSize(side, side))
    order = getattr(card, "add_order_btn", None)
    if isinstance(order, QPushButton):
        if getattr(order, "_roomcard_icon", None) != ("cart", side):
            order._roomcard_icon = ("cart", side)
            pixmap = renderer("cart", "#e0d5ff", scale)
            order.setIcon(QIcon(pixmap) if pixmap is not None else QIcon())
            order.setIconSize(QSize(side, side))


# --------------------------------------------------------------------------
# تلبيس الكارت
# --------------------------------------------------------------------------
def _bump_heights(card, tier: str) -> None:
    heights = TIER_HEIGHTS.get(tier, TIER_HEIGHTS["narrow"])
    for name, height in heights.items():
        if name in ("timer", "button"):
            continue
        label = card.findChild(QLabel, name)
        if label is not None and label.height() != height:
            label.setFixedHeight(height)
            label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    panel = card.findChild(QFrame, "DeviceTimerPanel")
    if panel is not None:
        panel.setMinimumHeight(heights["timer"])
        panel.setMaximumHeight(heights["timer"] + (10 if tier == "wide" else 4))
    for button in card.findChildren(QPushButton):
        button.setMinimumHeight(heights["button"])
        button.setMaximumHeight(heights["button"])


def _owner_page(card):
    """الصفحة اللي الكارت قاعد فيها — عشان نقيس العرض الحقيقي للشبكة."""
    node = card.parentWidget()
    for _ in range(8):
        if node is None:
            return None
        if isinstance(getattr(node, "cards", None), list):
            return node
        node = node.parentWidget()
    return None


def _tier_for(card) -> str:
    """الكثافة قرار صفحة مش قرار كارت: عرض الشبكة هو اللي بيحدد الشكل.

    عرض الكارت لوحده ما ينفعش قبل أول layout (الـ QFrame بيبدأ 640 بكسل)،
    فقراية عرض الشبكة هي اللي بتخلّي الشكل يستقر من أول مرة.
    """
    page = getattr(card, "_roomcard_page", None)
    if page is None:
        page = _owner_page(card)
        if page is not None:
            card._roomcard_page = page
    if page is not None:
        grid = getattr(page, "grid", None)
        holder = grid.parentWidget() if grid is not None else None
        width = int(holder.width() if holder is not None else page.width())
        if width >= WIDE_PAGE:
            return "wide"
        if width >= MID_PAGE:
            return "mid"
        return "narrow"
    return _tier(max(int(card.width()), 1))


def _apply_style(card, tier: str) -> None:
    card._roomcard_tier = tier
    card.setStyleSheet(_qss(tier))
    outer = card.layout()
    if outer is not None:
        if tier == "wide":
            band = _band(max(int(card.width()), 1))
            outer.setContentsMargins(band + BAND_GAP, MARGIN_V, MARGIN_H, MARGIN_V)
        else:
            outer.setContentsMargins(MARGIN_H, MARGIN_V, MARGIN_H, MARGIN_V)
        outer.activate()
    if tier == "wide":
        card._roomcard_band = _band(max(int(card.width()), 1))
        card.setMinimumHeight(CARD_HEIGHT_WIDE_MIN)
        card.setMaximumHeight(CARD_HEIGHT_WIDE)
    elif tier == "mid":
        card._roomcard_band = 0
        card.setMinimumHeight(0)
        card.setMaximumHeight(CARD_HEIGHT_MID)
    else:
        card._roomcard_band = 0
        card.setMinimumHeight(0)
        roomui = sys.modules.get("hossgaming.roomui")
        card.setMaximumHeight(int(getattr(roomui, "CARD_HEIGHT", 158)))
    _bump_heights(card, tier)


def _sync(card) -> None:
    """اللي بيحصل كل refresh — قياسات رخيصة بس، من غير أي setStyleSheet."""
    width = int(card.width())
    if width <= 1:
        return
    state = (width, int(card.height()), str(card.property("deviceStatus") or ""))
    if getattr(card, "_roomcard_state", None) == state:
        return
    card._roomcard_state = state
    tier = _tier_for(card)
    band = _band(width) if tier == "wide" else 0
    if getattr(card, "_roomcard_tier", None) != tier or \
            getattr(card, "_roomcard_band", None) != band:
        _apply_style(card, tier)
    _place_art(card, tier)
    _sync_icons(card)


def _dress(card) -> None:
    tier = _tier_for(card)
    _apply_style(card, tier)
    _place_art(card, tier)
    _sync_icons(card)


def _dress_page(page) -> None:
    for card in getattr(page, "cards", []) or []:
        try:
            card._roomcard_page = page
            _dress(card)
        except Exception as exc:                                    # pragma: no cover
            _log("dress failed:", exc)
    roomui = sys.modules.get("hossgaming.roomui")
    balance = getattr(roomui, "_balance_grid", None)
    if balance is not None:
        try:
            balance(page)
        except Exception as exc:                                    # pragma: no cover
            _log("balance failed:", exc)


def _set_card_glow(card) -> None:
    """التوهج حوالين الكارت بلون الحالة — نفس effect الـ hover، لون أقوى شوية."""
    effect = card.graphicsEffect()
    if not isinstance(effect, QGraphicsDropShadowEffect):
        return
    color = QColor(STATUS_EDGE.get(str(card.property("deviceStatus") or ""), "#38bdf8"))
    color.setAlpha(78)
    if effect.color().rgba() != color.rgba():
        effect.setColor(color)


# --------------------------------------------------------------------------
# الـ wrappers
# --------------------------------------------------------------------------
def _wrap_card_class(card_class) -> None:
    original_refresh = card_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _sync(self)
            _set_card_glow(self)
        except Exception as exc:                                    # pragma: no cover
            _log("sync failed:", exc)
        return result

    card_class.refresh = refresh


def _wrap_dashboard(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _dress_page(self)
        except Exception as exc:                                    # pragma: no cover
            _log("dashboard dress failed:", exc)

    page_class.__init__ = __init__

    original_adapt = page_class._adapt_dashboard

    def _adapt_dashboard(self, *args, **kwargs):
        result = original_adapt(self, *args, **kwargs)
        try:
            _dress_page(self)
        except Exception as exc:                                    # pragma: no cover
            _log("adapt dress failed:", exc)
        # الهوامش بتتغيّر بعد ما الـ layout يستقر، فمرة تانية متأخرة.
        QTimer.singleShot(0, lambda target=self: _late(target))
        return result

    page_class._adapt_dashboard = _adapt_dashboard

    original_cards = page_class.refresh_cards

    def refresh_cards(self, *args, **kwargs):
        result = original_cards(self, *args, **kwargs)
        QTimer.singleShot(0, lambda target=self: _late(target))
        return result

    page_class.refresh_cards = refresh_cards


def _late(page) -> None:
    try:
        _dress_page(page)
        for card in getattr(page, "cards", []) or []:
            _sync(card)
    except Exception as exc:                                        # pragma: no cover
        _log("late dress failed:", exc)


def _register_icons() -> None:
    skin = sys.modules.get("hossgaming.skin")
    paths = getattr(skin, "ICON_PATHS", None)
    if not isinstance(paths, dict):
        return
    for kind, body in EXTRA_ICONS.items():
        paths.setdefault(kind, body)


def _swap_columns() -> None:
    """roomui._balance_grid بيقرا _card_columns كـ global — فاستبدالها يغيّر التقسيم."""
    global _ROOMUI_COLUMNS
    roomui = sys.modules.get("hossgaming.roomui")
    if roomui is None:
        return
    original = getattr(roomui, "_card_columns", None)
    if original is None or getattr(original, "_roomcard_tiered", False):
        return
    _ROOMUI_COLUMNS = original
    tiered = _columns
    tiered._roomcard_tiered = True
    roomui._card_columns = tiered


def install() -> int:
    sessions = sys.modules.get("hossgaming.pages.sessions")
    dash_class = getattr(sessions, "SessionsPage", None) if sessions else None
    card_class = getattr(sessions, "DeviceCard", None) if sessions else None
    if dash_class is None or card_class is None:
        _defer_until_pages_exist()
        return 0
    _register_icons()
    _swap_columns()
    if not getattr(dash_class, "_roomcard_patched", False):
        _wrap_dashboard(dash_class)
        dash_class._roomcard_patched = True
    if not getattr(card_class, "_roomcard_patched", False):
        _wrap_card_class(card_class)
        card_class._roomcard_patched = True
    _log("installed")
    return 1


def _defer_until_pages_exist() -> None:
    """``pages.sessions`` ما بيوجدش غير بعد ما hossgaming.main_window يتعمله import."""
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install() or attempts["n"] >= 40:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)
