"""طبقة المظهر: تدرجات، توهج، وأيقونات SVG لشريط التنقل.

البرنامج الأصلي ثيمه كحلي غامق متماسك بالفعل (``theme.apply_theme``)، فالمطلوب
مش استبداله إنما رفع مستواه: تدرجات وحالات للأزرار حسب نوع الفعل، عمق للكروت
وكروت الغرف، إضاءة عند المرور على شريط التنقل، وأيقونات متجانسة من عائلة SVG
واحدة بدل الأيقونات المرسومة بالكود.

كل ده بيتركب فوق الـ QSS الموجود: ``theme.apply_theme`` بيتلف، والطبقة بتتلزق
في آخر الـ stylesheet فبتكسب نفس المحددات. وفي الوضع الفاتح الطبقة بتتجاهل
خالص عشان ما تبوظش الثيم التاني.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject, QSize
from PySide6.QtGui import QIcon

ICON_IDLE = "#8fa6c4"
ICON_ACTIVE = "#7fb7ff"
ICON_HOT = "#e8f1ff"
ICON_SIZE = 20
TOPBAR_BUTTON_H = 30  # الكبسولات النصية في الشريط العلوي
TOPBAR_CHIP_H = 26  # الشارين (المالك / إيراد اليوم)
STROKE = 1.7
EXTRA_MARK = "/* WE-Gaming skin layer */"

_wrapped_theme: set[int] = set()
_wrapped_nav: set[int] = set()
_wrapped_topbar: set[int] = set()
_wrapped_window: set[int] = set()
_PIXMAPS: dict = {}
_GLOW = None

# عائلة أيقونات واحدة: خطوط 24×24 بنفس السماكة والاستدارة
ICON_PATHS = {
    "devices": (
        '<rect x="2.5" y="7.5" width="19" height="10" rx="5"/>'
        '<path d="M7 10.5v4M5 12.5h4"/>'
        '<circle cx="16" cy="11" r="1.1"/><circle cx="18.5" cy="13.5" r="1.1"/>'
    ),
    "store": (
        '<path d="M6 8.5h12l-1.1 11a1.6 1.6 0 0 1-1.6 1.5H8.7a1.6 1.6 0 0 1-1.6-1.5z"/>'
        '<path d="M9.2 8.5V7a2.8 2.8 0 0 1 5.6 0v1.5"/>'
    ),
    "cafe": (
        '<path d="M5 10h10v5.5a4.5 4.5 0 0 1-4.5 4.5h-1A4.5 4.5 0 0 1 5 15.5z"/>'
        '<path d="M15 11.5h1.8a2.4 2.4 0 0 1 0 4.8H15"/>'
        '<path d="M8 7.2c0-1 .8-1.2.8-2.2M11.5 7.2c0-1 .8-1.2.8-2.2"/>'
    ),
    "inventory": (
        '<path d="M12 3.5 20 7.5v9L12 20.5 4 16.5v-9z"/>'
        '<path d="M4 7.5 12 11.5l8-4M12 11.5v9"/>'
    ),
    "cashbox": (
        '<rect x="3" y="6.5" width="18" height="12" rx="3"/>'
        '<path d="M3 10.5h18"/>'
        '<circle cx="16.5" cy="14.5" r="1.2"/>'
    ),
    "reports": (
        '<path d="M4.5 4.5v15h15"/>'
        '<path d="M8.5 16v-4M12.5 16V8.5M16.5 16v-6"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3.2"/>'
        '<path d="M12 3.8v2.4M12 17.8v2.4M3.8 12h2.4M17.8 12h2.4"/>'
        '<path d="M6.2 6.2l1.7 1.7M16.1 16.1l1.7 1.7M17.8 6.2l-1.7 1.7M7.9 16.1l-1.7 1.7"/>'
    ),
    "home": (
        '<path d="M4.5 10.5 12 4.5l7.5 6"/>'
        '<path d="M6.5 9.5v10h11v-10"/>'
        '<path d="M10.5 19.5v-5h3v5"/>'
    ),
    "cashier": (
        '<path d="M6.5 3.5h11v17l-1.8-1.4-1.8 1.4-1.9-1.4-1.9 1.4-1.8-1.4-1.8 1.4z"/>'
        '<path d="M9 8h6M9 11.5h6M9 15h4"/>'
    ),
    "search": (
        '<circle cx="11" cy="11" r="6.5"/>'
        '<path d="M15.9 15.9 20 20"/>'
    ),
    "favorites": (
        '<path d="M12 4.3l2.3 4.7 5.2.8-3.7 3.6.9 5.1-4.7-2.5-4.7 2.5.9-5.1-3.7-3.6 5.2-.8z"/>'
    ),
    "activity": (
        '<path d="M3.5 12.5h3.6l2.4-6.5 4 12 2.4-6.5h4.6"/>'
    ),
    "accent": (
        '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.4 0 2.1-.8 2.1-1.7 0-.9-.7-1.4-.7-2.3'
        ' 0-1 .8-1.8 1.9-1.8h1.8c1.9 0 3.4-1.4 3.4-3.2 0-4.9-3.8-8-8.5-8z"/>'
        '<circle cx="8.2" cy="10.2" r="1.1"/><circle cx="12" cy="7.7" r="1.1"/><circle cx="15.8" cy="10.2" r="1.1"/>'
    ),
    "backup": (
        '<ellipse cx="12" cy="6" rx="7.5" ry="2.7"/>'
        '<path d="M4.5 6v12c0 1.5 3.4 2.7 7.5 2.7s7.5-1.2 7.5-2.7V6"/>'
        '<path d="M4.5 12c0 1.5 3.4 2.7 7.5 2.7s7.5-1.2 7.5-2.7"/>'
    ),
    "verify": (
        '<path d="M12 3.5 19 6v6c0 4.4-3 7.6-7 8.5-4-.9-7-4.1-7-8.5V6z"/>'
        '<path d="M9 12l2.2 2.2 4.3-4.4"/>'
    ),
    "whats_new": (
        '<path d="M11 4l1.6 4.2 4.2 1.6-4.2 1.6L11 15.6 9.4 11.4 5.2 9.8 9.4 8.2z"/>'
        '<path d="M17.6 14.6l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/>'
    ),
    "clock": (
        '<circle cx="12" cy="12" r="8.2"/>'
        '<path d="M12 7.4V12l3.2 2"/>'
    ),
    "users": (
        '<circle cx="9.2" cy="8.6" r="3.4"/>'
        '<path d="M3.6 19.4c0-3.1 2.5-5.2 5.6-5.2s5.6 2.1 5.6 5.2"/>'
        '<path d="M16.2 6.2a3 3 0 0 1 0 5.6M17.4 14.6c2 .6 3.4 2.3 3.4 4.4"/>'
    ),
    "room": (
        '<rect x="4.2" y="3.6" width="15.6" height="16.8" rx="2.6"/>'
        '<path d="M8.4 8.4h3.6"/>'
        '<circle cx="14.6" cy="12" r="0.9"/>'
    ),
}

# البرنامج بيستخدم نفس نوع الأيقونة لصفحتين مختلفتين، فالاسم بيفصل بينهم
KIND_BY_LABEL = {
    "الكافيه والصالة": "cafe",
}

EXTRA_QSS = EXTRA_MARK + """
QFrame#StatCard[accent="red"] { border-top: 3px solid #ef4444; }
QFrame#StatCard[accent="orange"] { border-top: 3px solid #f97316; }

QFrame#Card, QFrame#StatCard, QFrame#LiveRow {
    background: qlineargradient(x1:0, y1:0, x2:0.85, y2:1,
        stop:0 #101c33, stop:1 #0a1223);
    border: 1px solid #1d2b47;
}
QFrame#StatCard:hover { border-color: #2c4370; }

QPushButton { border-radius: 12px; }
QPushButton:disabled {
    background-color: #10182a;
    border-color: #1c2740;
    color: #5d6c86;
}
QPushButton[kind="success"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #16a34a, stop:1 #059669);
    border: 1px solid rgba(74, 222, 128, 0.55);
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="success"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22c55e, stop:1 #10b981);
    border-color: #4ade80;
}
QPushButton[kind="success"]:pressed { background: #047857; border-color: #34d399; }
QPushButton[kind="success"]:disabled { background: #10281f; border-color: #1d4636; color: #557a68; }
QPushButton[kind="danger"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #e11d48, stop:1 #be123c);
    border: 1px solid rgba(251, 113, 133, 0.5);
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="danger"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f43f5e, stop:1 #e11d48);
    border-color: #fb7185;
}
QPushButton[kind="danger"]:pressed { background: #9f1239; border-color: #fb7185; }
QPushButton[kind="danger"]:disabled { background: #2a1420; border-color: #4b2131; color: #8a5f6d; }
QPushButton[kind="primary"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2563eb, stop:1 #4338ca);
    border: 1px solid rgba(96, 165, 250, 0.55);
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="primary"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b82f6, stop:1 #4f46e5);
    border-color: #60a5fa;
}
QPushButton[kind="primary"]:pressed { background: #1e40af; border-color: #93c5fd; }
QPushButton[kind="primary"]:disabled { background: #12203c; border-color: #22345a; color: #5d729a; }
QPushButton[kind="warning"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #d97706, stop:1 #b45309);
    border: 1px solid rgba(251, 191, 36, 0.5);
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="warning"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f59e0b, stop:1 #d97706);
    border-color: #fbbf24;
}
QPushButton[kind="warning"]:pressed { background: #92400e; border-color: #fcd34d; }
QPushButton[kind="ghost"] {
    background-color: rgba(255, 255, 255, 0.04);
    border: 1px solid #2b3c5e;
    color: #c5d2e7;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(59, 130, 246, 0.14);
    border-color: #3b82f6;
    color: #eaf2ff;
}
QPushButton[kind="ghost"]:pressed { background-color: rgba(59, 130, 246, 0.24); }

QPushButton[nav="true"] { border: 1px solid transparent; border-radius: 12px; }
#Sidebar QPushButton[nav="true"]:hover {
    background-color: rgba(59, 130, 246, 0.14);
    border-color: rgba(96, 165, 250, 0.55);
}

/* الشريط العلوي المضغوط — كبسولات صغيرة شبحية زي المرجع.
   أرقام الـ QSS دي بتتحسب على «صندوق المحتوى»: الارتفاع الفعلي = min/max-height + padding + حدود.
   20 + 4*2 + 1*2 = 30px للزر، و14 + 5*2 + 1*2 = 26px للشارين. قواعد #TopBar لازم تفضل
   أعلى تحديدًا من stylesheet بتاع premium اللي بيتلزق بعد طبقة المظهر. */
#TopBar QPushButton {
    min-height: 20px;
    max-height: 20px;
    padding: 4px 14px;
    font-size: 12px;
    border-radius: 15px;
}
#TopBar QPushButton[kind="danger"] {
    background-color: rgba(225, 29, 72, 0.14);
    border: 1px solid rgba(244, 114, 182, 0.55);
    color: #fda4af;
    font-weight: 700;
}
#TopBar QPushButton[kind="danger"]:hover {
    background-color: rgba(225, 29, 72, 0.30);
    border-color: #fb7185;
    color: #ffffff;
}
#TopBar QPushButton[kind="danger"]:pressed { background-color: rgba(225, 29, 72, 0.45); }
#TopBar QPushButton[kind="primary"] {
    background-color: rgba(37, 99, 235, 0.16);
    border: 1px solid rgba(96, 165, 250, 0.55);
    color: #93c5fd;
    font-weight: 700;
}
#TopBar QPushButton[kind="primary"]:hover {
    background-color: rgba(37, 99, 235, 0.32);
    border-color: #60a5fa;
    color: #ffffff;
}
#TopBar QPushButton[kind="primary"]:pressed { background-color: rgba(37, 99, 235, 0.45); }
#TopBar QLabel#TopChip {
    min-height: 14px;
    max-height: 14px;
    font-size: 12px;
    padding: 5px 14px;
    border: 1px solid rgba(96, 165, 250, 0.45);
    border-radius: 13px;
    background-color: rgba(37, 99, 235, 0.10);
}
#TopBar QLabel#ClockLabel { font-size: 12px; }

/* دواير الشريط العلوي: قاعدة الـ QSS بتحدد 32px محتوى + 1px حدود من كل ناحية = 34px فعلي،
   فنصف قطر 17px بالظبط يرسم دائرة كاملة من غير ما Qt يربّع.
   البادئة #TopBar ترفع المحدد فوق قاعدة premium اللي بتتلزق بعد طبقة المظهر. */
#TopBar QPushButton#PremiumToolbarButton {
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
    padding: 0;
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid #2b3c5e;
    border-radius: 17px;
}
#TopBar QPushButton#PremiumToolbarButton:hover {
    background-color: rgba(59, 130, 246, 0.18);
    border-color: rgba(125, 180, 255, 0.85);
}
#TopBar QPushButton#PremiumToolbarButton:pressed {
    background-color: rgba(59, 130, 246, 0.30);
    border-color: #93c5fd;
}

/* Qt بيرسم الزوايا مربعة لو نصف القطر عدّى نص ارتفاع الزر، فالـ 18px هي أقصى استدارة شكلها كبسولة */
QPushButton[categoryFilter="true"] { border-radius: 18px; }

QTabBar::tab {
    border-radius: 10px;
    padding: 8px 18px;
    margin-left: 4px;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1d4ed8, stop:1 #1e40af);
    border-color: #3b82f6;
    color: #ffffff;
}
QTabBar::tab:hover:!selected { background-color: #17233c; color: #dbeafe; }

QTableWidget {
    border-radius: 14px;
    gridline-color: #16233c;
}
QTableWidget::item { border: none; padding: 6px 8px; }
QTableWidget::item:hover { background-color: #12203a; }
QTableWidget::item:selected { background-color: #14305e; color: #eaf2ff; }
QHeaderView::section {
    background-color: #101c33;
    border: none;
    border-bottom: 1px solid #1f2a44;
    padding: 9px 8px;
    font-weight: 700;
}

/* كروت الأوضة بيلبسها hossgaming.roomui (CARD_QSS) — مكان واحد للتصميم. */

QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #3b82f6;
    background-color: rgba(59, 130, 246, 0.10);
}
QComboBox QAbstractItemView {
    background-color: #0d1728;
    border: 1px solid #26365a;
    border-radius: 10px;
    selection-background-color: #1d4ed8;
    color: #eaf2ff;
}

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background-color: #24344f;
    border-radius: 5px;
    min-height: 32px;
    min-width: 32px;
}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background-color: #33507c;
}
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }

QMenu {
    background-color: #0d1728;
    border: 1px solid #26365a;
    border-radius: 10px;
    padding: 6px;
}
QMenu::item { padding: 7px 22px; border-radius: 8px; color: #dbe6f7; }
QMenu::item:selected { background-color: #1d4ed8; color: #ffffff; }

QToolTip {
    background-color: #0d1728;
    border: 1px solid #2b3f68;
    border-radius: 8px;
    color: #dbe6f7;
    padding: 6px 10px;
}
"""


def _svg_bytes(kind: str, color: str) -> bytes | None:
    body = ICON_PATHS.get(kind)
    if body is None:
        return None
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"'
        f' stroke="{color}" stroke-width="{STROKE}" stroke-linecap="round"'
        f' stroke-linejoin="round">{body}</svg>'
    ).encode("utf-8")


def _color_pixmap(kind: str, color: str, scale: float = 2.0):
    """Render one icon straight from memory — no files, no icon-theme lookup."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImageReader, QPixmap

    key = (kind, color, scale)
    cached = _PIXMAPS.get(key)
    if cached is not None:
        return cached
    data = _svg_bytes(kind, color)
    if data is None:
        return None
    blob = QByteArray(data)  # لازم يفضل حيّ لآخر القراءة — الـ QBuffer بيشاور عليه
    buffer = QBuffer(blob)
    if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
        return None
    reader = QImageReader(buffer)
    reader.setFormat(b"svg")
    side = max(1, int(round(ICON_SIZE * scale)))
    reader.setScaledSize(QSize(side, side))
    image = reader.read()
    if image.isNull():  # إضافة الأيقونات ما لازم تكسر الشريط لو دعم svg غاب
        return None
    pixmap = QPixmap.fromImage(image)
    # الرسم بمضاعف الحجم عشان الشاشات عالية الدقة تفضل حادة
    pixmap.setDevicePixelRatio(scale)
    _PIXMAPS[key] = pixmap
    return pixmap


def _nav_pixmap(kind: str, active: bool, scale: float = 2.0):
    return _color_pixmap(kind, ICON_ACTIVE if active else ICON_IDLE, scale)


def _scale_of(widget) -> float:
    return max(2.0, float(widget.devicePixelRatioF() or 1.0))


class _IconGlow(QObject):
    """بيبدّل أيقونة الزر لنسخة أفتح عند المرور ويرجّعها لما الماوس يمشي."""

    def eventFilter(self, obj, event):
        kind = obj.property("skinIconKind")
        if kind:
            etype = event.type()
            if etype == QEvent.Type.Enter:
                pixmap = _color_pixmap(str(kind), ICON_HOT, _scale_of(obj))
                if pixmap is not None:
                    obj.setIcon(QIcon(pixmap))
            elif etype == QEvent.Type.Leave:
                pixmap = _color_pixmap(str(kind), ICON_IDLE, _scale_of(obj))
                if pixmap is not None:
                    obj.setIcon(QIcon(pixmap))
        return False


def _glow_filter() -> _IconGlow:
    global _GLOW
    if _GLOW is None:
        _GLOW = _IconGlow()
    return _GLOW


def _dress_icon_button(button, kind: str) -> None:
    pixmap = _color_pixmap(kind, ICON_IDLE, _scale_of(button))
    if pixmap is None:  # نوع مش معروف → سيب أيقونة premium زي ما هي
        return
    button.setFixedSize(34, 34)  # 32px محتوى + حدود الـ QSS
    button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
    button.setIcon(QIcon(pixmap))
    button.setProperty("skinIconKind", kind)
    button.installEventFilter(_glow_filter())


def _wrap_premium_toolbar() -> None:
    premium = sys.modules.get("hossgaming.premium")
    original = getattr(premium, "_add_toolbar_button", None)
    if original is None or id(original) in _wrapped_topbar:
        return
    _wrapped_topbar.add(id(original))

    def _add_toolbar_button(main, layout, icon, tooltip, callback, _orig=original):
        button = _orig(main, layout, icon, tooltip, callback)
        try:
            _dress_icon_button(button, str(icon))
        except Exception as exc:  # تجميل الشريط ما يكسرش بناء النافذة
            print(f"[skin] toolbar icon skipped: {exc}", file=sys.stderr)
        return button

    premium._add_toolbar_button = _add_toolbar_button


def _compact_topbar(window) -> None:
    """الشريط العلوي بيبن أزراره بارتفاع ثابت في الكود بعد ما الـ QSS بيتطبق،
   فما بيسمع لكلام القاعدة — لازم التقليم من هنا بعد ما النافذة تتبني."""
    from PySide6.QtWidgets import QLabel, QPushButton, QWidget

    top = next((w for w in window.findChildren(QWidget) if w.objectName() == "TopBar"), None)
    if top is None:
        return
    for button in top.findChildren(QPushButton):
        if button.objectName() == "PremiumToolbarButton":
            continue  # دي دواير بنلمسها في مكانها
        button.setFixedHeight(TOPBAR_BUTTON_H)
    for chip in top.findChildren(QLabel):
        if chip.objectName() == "TopChip":
            chip.setFixedHeight(TOPBAR_CHIP_H)
        elif chip.objectName() in ("ClockLabel", "PageHint"):
            chip.setFixedHeight(TOPBAR_CHIP_H)
    inner = max([c.sizeHint().height() for c in top.children() if isinstance(c, QWidget)] or [34])
    top.setFixedHeight(max(46, min(top.height(), inner + 12)))


def _wrap_main_window() -> None:
    main = sys.modules.get("hossgaming.main_window")
    cls = getattr(main, "MainWindow", None)
    original = getattr(cls, "__init__", None) if cls is not None else None
    if original is None or id(original) in _wrapped_window:
        return
    _wrapped_window.add(id(original))

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            _compact_topbar(self)
        except Exception as exc:  # الشريط المضغوط تجميل — ما يقعش البرنامج عشانه
            print(f"[skin] compact topbar skipped: {exc}", file=sys.stderr)

    cls.__init__ = __init__


def _wrap_nav_button() -> None:
    from . import widgets

    cls = getattr(widgets, "NavButton", None)
    if cls is None or id(cls) in _wrapped_nav:
        return
    _wrapped_nav.add(id(cls))

    original = cls._refresh_icon
    orig_enter = cls.enterEvent
    orig_leave = cls.leaveEvent

    def _kind_of(self):
        kind = str(getattr(self, "icon_kind", ""))
        for child in self.children():
            if child.objectName() == "NavText":
                kind = KIND_BY_LABEL.get(child.text(), kind)
                if not self.toolTip():
                    self.setToolTip(child.text())
                break
        return kind

    def _refresh_icon(self, checked=False):
        pixmap = _nav_pixmap(_kind_of(self), bool(checked), _scale_of(self))
        if pixmap is None:  # إضافة الأيقونات ما لازم تكسر الشريط لو النوع مش معروف
            original(self, checked)
            return
        self.icon_label.setPixmap(pixmap)

    def enterEvent(self, event):
        pixmap = _color_pixmap(_kind_of(self), ICON_HOT, _scale_of(self))
        if pixmap is not None:
            self.icon_label.setPixmap(pixmap)
        orig_enter(self, event)

    def leaveEvent(self, event):
        _refresh_icon(self, self.isChecked())
        orig_leave(self, event)

    cls._refresh_icon = _refresh_icon
    cls.enterEvent = enterEvent
    cls.leaveEvent = leaveEvent


def _apply_extra(app, mode) -> None:
    if str(mode) != "dark":
        return
    sheet = app.styleSheet() or ""
    if EXTRA_MARK in sheet:
        return
    app.setStyleSheet(sheet + "\n" + EXTRA_QSS)


def _modules():
    return [m for name, m in list(sys.modules.items())
            if name.startswith("hossgaming") and m is not None]


def install() -> None:
    from . import theme

    original = theme.apply_theme
    if original is None or getattr(original, "skin_wrapped", False):
        return

    def apply_theme(app, mode="dark", _orig=original):
        result = _orig(app, mode)
        try:
            _apply_extra(app, mode)
        except Exception as exc:  # الثيم الأصلي أهم من طبقة التجميل
            print(f"[skin] extra qss failed: {exc}", file=sys.stderr)
        return result

    apply_theme.skin_wrapped = True
    theme.apply_theme = apply_theme
    for module in _modules():
        if "apply_theme" in vars(module):
            vars(module)["apply_theme"] = apply_theme

    try:
        _wrap_nav_button()
    except Exception as exc:
        print(f"[skin] nav icons skipped: {exc}", file=sys.stderr)

    try:
        _wrap_premium_toolbar()
    except Exception as exc:
        print(f"[skin] toolbar icons skipped: {exc}", file=sys.stderr)

    try:
        _wrap_main_window()
    except Exception as exc:
        print(f"[skin] compact topbar skipped to install: {exc}", file=sys.stderr)
