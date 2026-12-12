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

from . import theme_constants

from . import theme

import ctypes
import os
import sys
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette
from PySide6.QtWidgets import QApplication

ICON_IDLE = theme_constants.MUTED
ICON_ACTIVE = theme_constants.ACCENT
ICON_HOT = "#F8FAFC"

# Make hossgaming.db.parse_iso tolerant of the space separator so a row stored
# as 'YYYY-MM-DD HH:MM:SS' (instead of 'YYYY-MM-DDTHH:MM:SS') cannot crash
# the refresh path. Patch at import time because this module loads early.
try:
    from . import db as _dbmod

    _orig_parse_iso = _dbmod.parse_iso

    def _tolerant_parse_iso(value):
        if isinstance(value, str) and " " in value and "T" not in value:
            value = value.replace(" ", "T", 1)
        return _orig_parse_iso(value)

    _dbmod.parse_iso = _tolerant_parse_iso
    # sessiontime binds parse_iso by name at its own import time; if it is
    # already loaded, patch it too.
    _st = sys.modules.get("hossgaming.sessiontime")
    if _st is not None and hasattr(_st, "parse_iso"):
        _st.parse_iso = _tolerant_parse_iso
except Exception:
    pass
ICON_SIZE = 20
TOPBAR_BUTTON_H = 30  # الكبسولات النصية في الشريط العلوي
TOPBAR_CHIP_H = 26  # الشارين (المالك / إيراد اليوم)
STROKE = 1.7
EXTRA_MARK = "/* WE-Gaming skin layer */"

_CAIRO_LOADED = False


def load_cairo_fonts() -> str:
    """Load Cairo-Regular.ttf and Cairo-Bold.ttf on Windows via gdi32 and Qt."""
    global _CAIRO_LOADED
    if not _CAIRO_LOADED:
        font_dirs = [
            Path(sys.executable).parent / "_internal" / "hossgaming" / "assets" / "fonts",
            Path(__file__).parent / "assets" / "fonts",
        ]
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            font_dirs.insert(1, Path(bundle) / "hossgaming" / "assets" / "fonts")
        override = os.environ.get("WEGAMING_ASSETS")
        if override:
            font_dirs.insert(0, Path(override) / "fonts")

        loaded: set[str] = set()
        for font_name in ("Cairo-Regular.ttf", "Cairo-Bold.ttf"):
            for folder in font_dirs:
                candidate = folder / font_name
                if not candidate.is_file():
                    continue
                resolved = str(candidate.resolve())
                if resolved in loaded:
                    break
                loaded.add(resolved)
                if sys.platform == "win32":
                    try:
                        gdi32 = ctypes.windll.gdi32
                        gdi32.AddFontResourceExW.argtypes = [
                            ctypes.c_wchar_p,
                            ctypes.c_uint,
                            ctypes.c_void_p,
                        ]
                        gdi32.AddFontResourceExW.restype = ctypes.c_int
                        gdi32.AddFontResourceExW(resolved, 0x10, None)
                    except Exception:
                        pass
                try:
                    if QApplication.instance() is not None:
                        QFontDatabase.addApplicationFont(resolved)
                except Exception:
                    pass
                break
        _CAIRO_LOADED = True
    return "Cairo"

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
    "bookings": (
        '<rect x="3.5" y="5" width="17" height="15.5" rx="2.5"/>'
        '<path d="M8 3.2v3.6M16 3.2v3.6M3.5 9.5h17"/>'
        '<path d="M9 14.5l2 2 4-4"/>'
    ),
}

# البرنامج بيستخدم نفس نوع الأيقونة لصفحتين مختلفتين، فالاسم بيفصل بينهم
KIND_BY_LABEL = {
    "الكافيه والصالة": "cafe",
}

EXTRA_QSS = EXTRA_MARK + """
* {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}
QWidget {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
}
QFrame#StatCard[accent="red"] { border-top: 3px solid #EF4444; }
QFrame#StatCard[accent="orange"] { border-top: 3px solid #f59e0b; }

QFrame#Card, QFrame#StatCard, QFrame#LiveRow {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#StatCard:hover, QFrame#Card:hover { border-color: #6C5CE7; }

QPushButton {
    border-radius: 12px;
    font-size: 13px;
}
QPushButton:disabled {
    background-color: #14182B;
    border-color: #242A44;
    color: #5E6884;
}
QPushButton[kind="success"] {
    background-color: #22C55E;
    border: 1px solid #22C55E;
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="success"]:hover {
    background-color: #16A34A;
    border-color: #4ADE80;
}
QPushButton[kind="success"]:pressed { background-color: #15803D; border-color: #22C55E; }
QPushButton[kind="success"]:disabled { background-color: #152D24; border-color: #1E4633; color: #5B856E; }
QPushButton[kind="danger"] {
    background-color: #EF4444;
    border: 1px solid #EF4444;
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="danger"]:hover {
    background-color: #DC2626;
    border-color: #F87171;
}
QPushButton[kind="danger"]:pressed { background-color: #B91C1C; border-color: #EF4444; }
QPushButton[kind="danger"]:disabled { background-color: #2E1924; border-color: #4D2430; color: #8A616C; }
QPushButton[kind="primary"] {
    background-color: #6C5CE7;
    border: 1px solid #6C5CE7;
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="primary"]:hover {
    background-color: #7D6FF0;
    border-color: #8F83F5;
}
QPushButton[kind="primary"]:pressed { background-color: #5848D6; border-color: #6C5CE7; }
QPushButton[kind="primary"]:disabled { background-color: #1E213A; border-color: #2E3454; color: #6B7394; }
QPushButton[kind="warning"] {
    background-color: #D97706;
    border: 1px solid #F59E0B;
    color: #ffffff;
    font-weight: 700;
}
QPushButton[kind="warning"]:hover {
    background-color: #F59E0B;
    border-color: #FBBF24;
}
QPushButton[kind="warning"]:pressed { background-color: #B45309; border-color: #F59E0B; }
QPushButton[kind="ghost"] {
    background-color: rgba(255, 255, 255, 0.04);
    border: 1px solid #2A3150;
    color: #E2E8F0;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(108, 92, 231, 0.16);
    border-color: #6C5CE7;
    color: #F8FAFC;
}
QPushButton[kind="ghost"]:pressed { background-color: rgba(108, 92, 231, 0.28); }

QPushButton[nav="true"] { border: 1px solid transparent; border-radius: 12px; }
#Sidebar QPushButton[nav="true"]:hover {
    background-color: rgba(108, 92, 231, 0.16);
    border-color: rgba(108, 92, 231, 0.55);
}

#TopBar QPushButton {
    min-height: 20px;
    max-height: 20px;
    padding: 4px 14px;
    font-size: 13px;
    border-radius: 12px;
}
#TopBar QPushButton[kind="danger"] {
    background-color: rgba(239, 68, 68, 0.16);
    border: 1px solid rgba(239, 68, 68, 0.55);
    color: #FCA5A5;
    font-weight: 700;
}
#TopBar QPushButton[kind="danger"]:hover {
    background-color: #EF4444;
    border-color: #EF4444;
    color: #ffffff;
}
#TopBar QPushButton[kind="danger"]:pressed { background-color: #DC2626; }
#TopBar QPushButton[kind="primary"] {
    background-color: rgba(108, 92, 231, 0.18);
    border: 1px solid rgba(108, 92, 231, 0.55);
    color: #D8D2FF;
    font-weight: 700;
}
#TopBar QPushButton[kind="primary"]:hover {
    background-color: #6C5CE7;
    border-color: #6C5CE7;
    color: #ffffff;
}
#TopBar QPushButton[kind="primary"]:pressed { background-color: #5848D6; }
#TopBar QLabel#TopChip {
    min-height: 14px;
    max-height: 14px;
    font-size: 13px;
    padding: 5px 14px;
    border: 1px solid rgba(108, 92, 231, 0.45);
    border-radius: 13px;
    background-color: rgba(108, 92, 231, 0.14);
}
#TopBar QLabel#ClockLabel { font-size: 13px; }

#TopBar QPushButton#PremiumToolbarButton {
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
    padding: 0;
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid #2A3150;
    border-radius: 16px;
}
#TopBar QPushButton#PremiumToolbarButton:hover {
    background-color: rgba(108, 92, 231, 0.22);
    border-color: #6C5CE7;
}
#TopBar QPushButton#PremiumToolbarButton:pressed {
    background-color: rgba(108, 92, 231, 0.35);
    border-color: #8F83F5;
}

QPushButton[categoryFilter="true"] { border-radius: 14px; font-size: 13px; }

QTabBar::tab {
    border-radius: 10px;
    padding: 8px 18px;
    margin-left: 4px;
    font-size: 13px;
}
QTabBar::tab:selected {
    background-color: #6C5CE7;
    border-color: #6C5CE7;
    color: #ffffff;
}
QTabBar::tab:hover:!selected { background-color: #1A1F35; color: #F8FAFC; }

QTableWidget {
    background-color: #1A1F35;
    alternate-background-color: #151A2E;
    border: 1px solid #2A3150;
    border-radius: 14px;
    gridline-color: #242A44;
    font-size: 13px;
}
QTableWidget::item { border: none; padding: 6px 8px; }
QTableWidget::item:hover { background-color: rgba(108, 92, 231, 0.14); }
QTableWidget::item:selected { background-color: rgba(108, 92, 231, 0.28); color: #F8FAFC; }
QHeaderView::section {
    background-color: #151A2E;
    color: #9AA3BD;
    border: none;
    border-bottom: 1px solid #2A3150;
    padding: 9px 8px;
    font-size: 13px;
    font-weight: 700;
}

QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {
    border-color: #6C5CE7;
    background-color: #14182B;
}
QComboBox QAbstractItemView {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 10px;
    selection-background-color: #6C5CE7;
    color: #F8FAFC;
}

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background-color: #2A3150;
    border-radius: 5px;
    min-height: 32px;
    min-width: 32px;
}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background-color: #6C5CE7;
}
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }

QMenu {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 12px;
    padding: 6px;
}
QMenu::item { padding: 7px 22px; border-radius: 8px; color: #F8FAFC; font-size: 13px; }
QMenu::item:selected { background-color: #6C5CE7; color: #ffffff; }

QToolTip {
    background-color: #1A1F35;
    border: 1px solid #6C5CE7;
    border-radius: 8px;
    color: #F8FAFC;
    padding: 6px 10px;
    font-size: 13px;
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

    load_cairo_fonts()
    if getattr(theme, "load_arabic_font", None) is not None and not getattr(
        theme.load_arabic_font, "cairo_wrapped", False
    ):
        def _cairo_font():
            return load_cairo_fonts()

        _cairo_font.cairo_wrapped = True
        theme.load_arabic_font = _cairo_font

    original = theme.apply_theme
    if original is None or getattr(original, "skin_wrapped", False):
        return

    def apply_theme(app, mode="dark", _orig=original):
        load_cairo_fonts()
        result = _orig(app, mode)
        try:
            if app is not None:
                font = QFont("Cairo")
                font.setPixelSize(13)
                app.setFont(font)
                pal = app.palette()
                pal.setColor(QPalette.ColorRole.Window, QColor(theme_constants.BG))
                pal.setColor(QPalette.ColorRole.WindowText, QColor("#F8FAFC"))
                pal.setColor(QPalette.ColorRole.Base, QColor(theme_constants.CARD))
                pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#151A2E"))
                pal.setColor(QPalette.ColorRole.Button, QColor(theme_constants.CARD))
                pal.setColor(QPalette.ColorRole.ButtonText, QColor("#F8FAFC"))
                pal.setColor(QPalette.ColorRole.Highlight, QColor(theme_constants.ACCENT))
                pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
                pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme_constants.MUTED))
                app.setPalette(pal)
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
