"""hossgaming.ui21 — هوية WE GAMING 2.5.7 beta والشريط العلوي والإحصائيات والسبلاش.

أربع حاجات بس، وكلها عرض محض:

1. **طبقة الألوان**: أسود كحلي غامق بتدرج، بنفسجي نيون + أزرق كهربائي كلونين
   أساسيين، سماوي وبنفسجي فاتح كلّمسة، زجاج هادي، زوايا أنعم، وتوهج خارجي خفيف.
   بتلزق في آخر stylesheet (بعد ``skin``) عشان تكسب نفس المحددات من غير ما
   تلمس قواعد الأزرار بالنوع اللي بتاعت ``skin``.

2. **الشريط العلوي والقائمة الجانبية**: كبسولة الإصدار ``UPDATE 2.5.7 BETA``،
   حالة الاتصال من آخر محاولة مزامنة ناجحة، الساعة بصيغة عربية، وتذييل القائمة
   الجانبية بنقطة الحالة والسطر التعريفي.
   مفيش أي زر اتشيل أو اتغيرت وظيفته — الإضافة بتحصل في نفس الـ layouts.

3. **شريط إحصائيات حقيقي**: ست كروت (إجمالي الغرف / متاحة / قيد الاستخدام /
   متوقفة / إيرادات اليوم / الجلسات الحالية) كل أرقامها من
   ``Database.dashboard_stats()`` بتاع البرنامج نفسه — نفس الدالة اللي الشاشة
   بتستند عليها. مفيش رقم ثابت ولا بيانات تجريبية.

4. **سبلاش التحميل + الحركة**: شاشة «WE GAMING — UPDATE 2.5.7 BETA» بشريط تحميل
   وعبارة «جاري تجهيز عالم الألعاب...» وقت الإقلاع بس (البرنامج المحزوم)،
   وحركات خفيفة: تلاشٍ مع انزلاق اتجاهي للصفحة عند التنقل (مقدمة من تحت،
   رجوع من فوق) بيتشيل أول ما يخلص، وhover/press على الكروت والأزرار من طبقة
   premium. كروت الغرف بتسيب خانة ``setGraphicsEffect`` للتوهج بتاعها — التلاشي
   عليها كان بياكل التوهج، فمش بتتعمل.
5. **زرار «تفعيل الحركة»**: كل الحركة بتسأل ``hossgaming.motion`` أول ما تبدأ
   (ولو الطبقة مش موجودة الاشتغال هو الافتراضي)، فالزرار في الإعدادات بيطفي
   التلاشي والانزلاق فورًا من غير إعادة تشغيل.

الجلسة والفواتير والأسعار وقاعدة البيانات: ما اتلمسش خالص.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import (
    QPoint,
    QEasingCurve,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

MODULE_NAME = "ui21"
MARK = "/* WE Gaming 2.5 layer */"

BRAND = "WE GAMING"
VERSION_TAG = "UPDATE 2.6.17"
# النص اللي جوه الكبسولة: نسخة قصيرة تدخل في عرض الكارت في سطر واحد.
PILL_LABEL = "2.6.17"
SPLASH_CAPTION = "جاري تجهيز عالم الألعاب..."
# أقل وقت السبلاش يبان فيه: شريط التقدم بيكمل 9 خطوات × 90ms، والشاشة لو
# اتقفلت مع شاشة الدخول (≈300ms) مابنحسش إنها موجودة أصلاً.
MIN_SPLASH_MS = 900
PRODUCT_LINE = "WE GAMING — Gaming Management System"
TAGLINE = "Game On & Stay Legendary!"

STAT_BAND = "StatBand"
STAT_CARD = "SessionStatCard"
STAT_TITLE = "SessionStatTitle"
STAT_VALUE = "SessionStatValue"
STAT_ICON = "SessionStatIcon"
SIDEBAR_CHROME = "SidebarChrome"
SIDEBAR_DATE = "SidebarDate"
VERSION_PILL = "VersionPill"
CONNECTION_CHIP = "ConnectionChip"
SIDEBAR_FOOTER = "SidebarFooter"
SPLASH_ROOT = "SplashRoot"

BAND_HEIGHT = 68
BAND_GAP = 12
CARD_MIN_WIDTH = 148

# --- لوحة الألوان -------------------------------------------------------
PALETTE = {
    "bg_top": "#0F1220",
    "bg_mid": "#0F1220",
    "bg_bottom": "#0F1220",
    "panel": "#1A1F35",
    "panel_soft": "#1A1F35",
    "edge": "#2A3150",
    "edge_soft": "#6C5CE7",
    "purple": "#6C5CE7",
    "purple_soft": "#8B7DF2",
    "blue": "#6C5CE7",
    "blue_deep": "#5848D6",
    "cyan": "#6C5CE7",
    "text": "#F8FAFC",
    "muted": "#9AA3BD",
    "available": "#22C55E",
    "running": "#6C5CE7",
    "paused": "#F59E0B",
    "money": "#22C55E",
    "sessions": "#6C5CE7",
}

QSS_21 = MARK + """
/* --- النظام التصميمي الموحد لكل الشاشات --- */
* {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}
QWidget {
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    color: #F8FAFC;
}
QLabel {
    background-color: transparent;
    border: none;
    font-size: 13px;
}
QMainWindow, QDialog, QScrollArea, QStackedWidget, QTabWidget, QTabWidget::pane,
QWidget#ContentPane, QScrollArea#SettingsDevicesScroll,
QScrollArea#CafeTablesScroll, QWidget#CafeTablesViewport, QWidget#CafeTablesContent,
QMessageBox {
    background-color: #0F1220;
}
QFrame#GlassRoot {
    background-color: #0F1220;
}
QFrame#GlassCard {
    background-color: #0F1220;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#GlassTitleBar { background-color: #1A1F35; }
QLabel#GlassTitleText { color: #F8FAFC; font-size: 13px; font-weight: 700; }

/* --- القائمة الجانبية --- */
QFrame#Sidebar {
    background-color: #0F1220;
    border: none;
    border-left: 1px solid #2A3150;
    border-radius: 0px;
}
QFrame#BrandMark {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QLabel#BrandLogo {
    background-color: #6C5CE7;
    color: #FFFFFF;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
}
QLabel#BrandTitle { color: #F8FAFC; font-size: 15px; font-weight: 700; }
QLabel#BrandSubtitle, QLabel#SidebarNote { color: #9AA3BD; font-size: 13px; }
QPushButton#VersionPill {
    background-color: rgba(108, 92, 231, 0.18);
    border: 1px solid #6C5CE7;
    border-radius: 10px;
    color: #E2DEFF;
    font-size: 13px;
    font-weight: 700;
    padding: 2px 8px;
    min-height: 22px;
}
QPushButton#VersionPill:hover {
    background-color: #6C5CE7;
    border-color: #8B7DF2;
    color: #FFFFFF;
}
QLabel#SidebarTagline { color: #9AA3BD; font-size: 13px; }
QLabel#SidebarProduct { color: #9AA3BD; font-size: 13px; font-weight: 700; }

QFrame#SidebarChrome {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#SidebarChrome QLabel {
    font-size: 13px;
    padding: 0px;
    background: transparent;
    border: none;
}
QLabel#SidebarDate { color: #F8FAFC; font-size: 13px; font-weight: 700; }
QLabel#SyncSummary { color: #9AA3BD; font-size: 13px; }
QPushButton#OnlineSwitch {
    background-color: rgba(34, 197, 94, 0.14);
    border: 1px solid #22C55E;
    border-radius: 10px;
    color: #86EFAC;
    font-size: 13px;
    font-weight: 700;
    padding: 4px 10px;
    min-height: 24px;
}
QPushButton#OnlineSwitch:hover { border-color: #4ADE80; }
QPushButton#OnlineSwitch:checked {
    background-color: rgba(34, 197, 94, 0.22);
    border-color: #22C55E;
    color: #BBF7D0;
}
QPushButton#OnlineSwitch:!checked {
    background-color: rgba(154, 163, 189, 0.12);
    border-color: #2A3150;
    color: #9AA3BD;
}

/* --- أزرار التنقل في القائمة الجانبية --- */
QPushButton[nav="true"] {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    color: #9AA3BD;
    font-size: 13px;
    font-weight: 700;
    text-align: right;
    padding: 0 12px;
    min-height: 42px;
}
QPushButton[nav="true"]:hover {
    background-color: rgba(108, 92, 231, 0.14);
    border-color: #2A3150;
    color: #F8FAFC;
}
QPushButton[nav="true"]:checked,
QPushButton[nav="true"][active="true"] {
    background-color: #6C5CE7;
    border-color: #6C5CE7;
    color: #FFFFFF;
}
QLabel#NavText {
    color: #CBD5E1;
    font-size: 13px;
    font-weight: 700;
    background: transparent;
}
QPushButton[nav="true"]:checked QLabel#NavText,
QPushButton[nav="true"][active="true"] QLabel#NavText {
    color: #FFFFFF;
}

/* --- الشريط العلوي --- */
QFrame#TopBar {
    background-color: #0F1220;
    border: none;
    border-bottom: 1px solid #2A3150;
}
QLabel#TopBarTitle { color: #F8FAFC; font-size: 15px; font-weight: 700; }
QLabel#TopChip {
    background-color: rgba(108, 92, 231, 0.16);
    border: 1px solid #6C5CE7;
    border-radius: 13px;
    color: #E2DEFF;
    font-size: 13px;
    font-weight: 700;
    padding: 4px 12px;
}
QLabel#ConnectionChip {
    background-color: rgba(34, 197, 94, 0.14);
    border: 1px solid #22C55E;
    border-radius: 12px;
    color: #86EFAC;
    font-size: 13px;
    font-weight: 700;
    padding: 4px 10px;
}
QLabel#ClockLabel {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 13px;
    color: #F8FAFC;
    font-size: 13px;
    font-weight: 700;
    padding: 4px 12px;
}

/* --- العناوين الموحدة --- */
QLabel#PageTitle, QLabel#WelcomeTitle {
    color: #F8FAFC;
    font-size: 22px;
    font-weight: 700;
}
QLabel#SectionTitle, QLabel#OrderSectionTitle, QLabel#RoomSectionTitle,
QLabel#CafeProductName, QLabel#LiveRowName, QLabel#MotionSettingsTitle,
QLabel#BookingCustomerName {
    color: #F8FAFC;
    font-size: 15px;
    font-weight: 700;
}
QLabel#PageHint, QLabel#SessionStatTitle, QLabel#SessionSummaryTitle,
QLabel#CafeProductInventory, QLabel#CafeAccountUnitPrice,
QLabel#BookingMeta, QLabel#BookingEmptyText, QLabel#MotionSettingsIntro,
QLabel#MotionSettingsStatus, QLabel[cardLabel="true"] {
    color: #9AA3BD;
    font-size: 13px;
}

/* --- الكروت الموحدة (#1A1F35, radius 14) --- */
QFrame#Card, QFrame#StatCard, QFrame#LiveRow, QFrame#SessionSummaryCard,
QFrame#SettingsDeviceCard, QFrame#DeviceDetailCard, QFrame#CafeProductCard,
QFrame#OrderCard, QFrame#BookingRequestCard, QFrame#MotionSettingsCard,
QFrame#QrSettingsCard, QFrame#WelcomeCard, QFrame#SidebarFooter, QFrame#PayBar {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#Card:hover, QFrame#StatCard:hover, QFrame#SessionSummaryCard:hover,
QFrame#SettingsDeviceCard:hover, QFrame#CafeProductCard:hover,
QFrame#BookingRequestCard:hover {
    border-color: #6C5CE7;
}
QGroupBox {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
    margin-top: 14px;
    padding: 16px;
    font-size: 15px;
    font-weight: 700;
    color: #F8FAFC;
}
QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top right;
    padding: 0 8px;
    color: #F8FAFC;
    font-size: 15px;
    font-weight: 700;
}

/* --- شريط الإحصائيات --- */
QFrame#StatBand { background: transparent; border: none; }
QFrame#SessionStatCard {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 14px;
}
QFrame#SessionStatCard:hover {
    border-color: #6C5CE7;
}
QFrame#SessionStatCard[accent="green"] { border-right: 3px solid #22C55E; }
QFrame#SessionStatCard[accent="violet"] { border-right: 3px solid #6C5CE7; }
QFrame#SessionStatCard[accent="orange"] { border-right: 3px solid #F59E0B; }
QFrame#SessionStatCard[accent="cyan"] { border-right: 3px solid #22C55E; }
QFrame#SessionStatCard[accent="blue"] { border-right: 3px solid #6C5CE7; }
QFrame#SessionStatCard[accent="purple"] { border-right: 3px solid #6C5CE7; }
QLabel#SessionStatValue, QLabel[cardValue="true"] {
    color: #F8FAFC;
    font-size: 15px;
    font-weight: 700;
}
QLabel#SessionStatIcon {
    background-color: rgba(108, 92, 231, 0.16);
    border: 1px solid rgba(108, 92, 231, 0.45);
    border-radius: 10px;
}

/* --- الأزرار والمدخلات والتبويبات --- */
QPushButton {
    background-color: #1A1F35;
    color: #F8FAFC;
    border: 1px solid #2A3150;
    border-radius: 12px;
    padding: 7px 14px;
    min-height: 36px;
    font-size: 13px;
    font-weight: 700;
}
QPushButton:hover {
    background-color: #232946;
    border-color: #6C5CE7;
}
QPushButton[kind="primary"], QPushButton[premiumRole="info"] {
    background-color: #6C5CE7;
    border: 1px solid #6C5CE7;
    color: #FFFFFF;
}
QPushButton[kind="primary"]:hover, QPushButton[premiumRole="info"]:hover {
    background-color: #7D6FF0;
    border-color: #8B7DF2;
}
QPushButton[kind="success"], QPushButton[premiumRole="positive"] {
    background-color: #22C55E;
    border: 1px solid #22C55E;
    color: #FFFFFF;
}
QPushButton[kind="success"]:hover, QPushButton[premiumRole="positive"]:hover {
    background-color: #16A34A;
    border-color: #4ADE80;
}
QPushButton[kind="danger"], QPushButton[premiumRole="danger"] {
    background-color: #EF4444;
    border: 1px solid #EF4444;
    color: #FFFFFF;
}
QPushButton[kind="danger"]:hover, QPushButton[premiumRole="danger"]:hover {
    background-color: #DC2626;
    border-color: #F87171;
}
QPushButton[kind="ghost"] {
    background-color: transparent;
    border: 1px solid #2A3150;
    color: #E2E8F0;
}
QPushButton[kind="ghost"]:hover {
    background-color: rgba(108, 92, 231, 0.16);
    border-color: #6C5CE7;
}
QLineEdit, QDoubleSpinBox, QSpinBox, QComboBox, QTextEdit, QDateEdit, QAbstractSpinBox {
    background-color: #0F1220;
    border: 1px solid #2A3150;
    border-radius: 12px;
    padding: 7px 12px;
    min-height: 36px;
    color: #F8FAFC;
    font-size: 13px;
    selection-background-color: #6C5CE7;
}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus,
QTextEdit:focus, QDateEdit:focus {
    border-color: #6C5CE7;
}
QCheckBox {
    spacing: 10px;
    color: #F8FAFC;
    font-size: 13px;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
}
QCheckBox::indicator:unchecked {
    background-color: #0F1220;
    border: 1px solid #2A3150;
    border-radius: 5px;
}
QCheckBox::indicator:checked {
    background-color: #6C5CE7;
    border: 1px solid #6C5CE7;
    border-radius: 5px;
}
QTabBar::tab {
    background-color: #1A1F35;
    color: #9AA3BD;
    border: 1px solid #2A3150;
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 700;
}
QTabBar::tab:selected {
    background-color: #6C5CE7;
    border-color: #6C5CE7;
    color: #FFFFFF;
}
QProgressBar {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 4px;
}
QProgressBar::chunk {
    background-color: #6C5CE7;
    border-radius: 4px;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2A3150;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #6C5CE7;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 16px;
    margin: -5px 0;
    background: #F8FAFC;
    border: 2px solid #6C5CE7;
    border-radius: 8px;
}

/* --- سبلاش التحميل --- */
QFrame#SplashRoot {
    background-color: #0F1220;
    border: 1px solid #6C5CE7;
    border-radius: 14px;
}
QLabel#SplashBrand { color: #F8FAFC; font-size: 28px; font-weight: 700; }
QLabel#SplashVersion { color: #6C5CE7; font-size: 13px; font-weight: 700; }
QLabel#SplashCaption { color: #9AA3BD; font-size: 13px; }
QLabel#SplashFooter { color: #9AA3BD; font-size: 13px; }
QProgressBar#SplashBar {
    background-color: #1A1F35;
    border: 1px solid #2A3150;
    border-radius: 5px;
    color: transparent;
}
QProgressBar#SplashBar::chunk {
    border-radius: 4px;
    background-color: #6C5CE7;
}

/* --- شريط الحالة --- */
QLabel#ConnectionChip[link="online"] {
    background-color: rgba(34, 197, 94, 0.14);
    border-color: #22C55E;
    color: #86EFAC;
}
QLabel#ConnectionChip[link="sync"] {
    background-color: rgba(245, 158, 11, 0.14);
    border-color: #F59E0B;
    color: #FCD34D;
}
QLabel#ConnectionChip[link="offline"] {
    background-color: rgba(239, 68, 68, 0.14);
    border-color: #EF4444;
    color: #FCA5A5;
}
QLabel#DeviceStatusActive { color: #22C55E; font-weight: 700; font-size: 13px; }
QLabel#DeviceStatusInactive { color: #F59E0B; font-weight: 700; font-size: 13px; }
QLabel#DeviceStatusArchived { color: #EF4444; font-weight: 700; font-size: 13px; }
"""

# كل كارت: (المفتاح في dashboard_stats، العنوان، الأيقونة، اللون)
STATS_SPEC = (
    ("total_devices", "إجمالي الغرف", "room", "purple"),
    ("available_devices", "متاحة", "verify", "green"),
    ("running_sessions", "قيد الاستخدام", "activity", "violet"),
    ("paused_sessions", "متوقفة", "clock", "orange"),
    ("revenue_today", "إيرادات اليوم", "cashbox", "cyan"),
    ("active_sessions", "الجلسات الحالية", "users", "blue"),
)

_splash: QWidget | None = None
_splash_done = False
_splash_shown_at = 0.0


def _log(*parts: object) -> None:
    print("[ui21]", *parts, file=sys.stderr, flush=True)


def _carry_marks(wrapped, original) -> None:
    """بنقل علامات الملفات التانية (``_sessiontime`` وما شابه) بعد اللف."""
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


def _money(value) -> str:
    return f"{float(value or 0.0):,.2f} ج.م"


# --------------------------------------------------------------------------
# 1) الطبقة
# --------------------------------------------------------------------------
def apply_layer(app) -> bool:
    """بنلزق طبقة 2.1 في آخر الـ stylesheet دايمًا.

    ``premium.apply_accent()`` و``skin._apply_extra()`` بيضيفوا بلوكات بعدهم،
    فالتقديم هو اللي بيحدد الكسبان في نفس المحدد — مش الترتيب اللي حصل مرة
    واحدة. بنشيل بلوكنا القديم بالنص (``replace``) مش بقصّ من العلامة، عشان
    أي بلوك اتضاف بعدنا ما يضيعش.
    """
    if app is None:
        return False
    sheet = app.styleSheet() or ""
    base = sheet.replace(QSS_21, "", 1).rstrip()
    app.setStyleSheet(base + "\n" + QSS_21)
    return True


# --------------------------------------------------------------------------
# 2) الأيقونات: بنستورد عائلة SVG بتاعت skin (مفيش أيقونات تانية في البرنامج)
# --------------------------------------------------------------------------
def icon(kind: str, color: str, widget: QWidget | None = None, side: int = 20):
    try:
        from . import skin
    except Exception:
        return None
    scale = 2.0
    if widget is not None:
        try:
            scale = max(2.0, float(widget.devicePixelRatioF() or 1.0))
        except Exception:
            scale = 2.0
    try:
        return skin._color_pixmap(kind, color, scale)
    except Exception as exc:  # مفيش أيقونة أحسن من شاشة مكسورة
        _log("icon", kind, exc)
        return None


# --------------------------------------------------------------------------
# 3) كارت إحصائية واحد
# --------------------------------------------------------------------------
class StatCard(QFrame):
    def __init__(self, title: str, icon_kind: str, accent: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName(STAT_CARD)
        self.setProperty("accent", accent)
        self.setAccessibleName(title)
        # Qt بيرسم خلفية الـ stylesheet على subclasses الـ QFrame بس لما
        # ``WA_StyledBackground`` يكون متفعّل — من غير الكارت بيبان نص بلاطش.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setMinimumWidth(CARD_MIN_WIDTH)
        self.setFixedHeight(BAND_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 16, 10)
        row.setSpacing(12)

        self.icon_label = QLabel(self)
        self.icon_label.setObjectName(STAT_ICON)
        self.icon_label.setFixedSize(34, 34)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = icon(icon_kind, PALETTE[accent if accent in PALETTE else "purple"])
        if pixmap is not None:
            self.icon_label.setPixmap(pixmap)

        column = QVBoxLayout()
        column.setSpacing(2)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName(STAT_TITLE)
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.value_label = QLabel("—", self)
        self.value_label.setObjectName(STAT_VALUE)
        self.value_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        column.addWidget(self.title_label)
        column.addWidget(self.value_label)

        row.addWidget(self.icon_label)
        row.addLayout(column, 1)

    def set_value(self, text: str) -> None:
        if self.value_label.text() != text:
            self.value_label.setText(text)


# --------------------------------------------------------------------------
# 4) الأرقام الحقيقية
# --------------------------------------------------------------------------
def stats_of(db) -> dict:
    """كل الأرقام من ``Database.dashboard_stats()`` — نفس مصدر الشاشة."""
    try:
        raw = dict(db.dashboard_stats() or {})
    except Exception as exc:
        _log("dashboard_stats failed:", exc)
        return {}
    revenue = float(raw.get("today_session_revenue") or 0.0) + float(
        raw.get("today_product_revenue") or 0.0
    )
    raw["revenue_today"] = revenue
    raw.setdefault("total_devices", 0)
    raw.setdefault("available_devices", 0)
    raw.setdefault("running_sessions", 0)
    raw.setdefault("paused_sessions", 0)
    raw.setdefault("active_sessions", 0)
    return raw


def format_stat(key: str, values: dict) -> str:
    if key == "revenue_today":
        return _money(values.get("revenue_today"))
    if key == "total_devices":
        return str(int(values.get("total_devices") or 0))
    if key == "available_devices":
        return str(int(values.get("available_devices") or 0))
    if key == "running_sessions":
        return str(int(values.get("running_sessions") or 0))
    if key == "paused_sessions":
        return str(int(values.get("paused_sessions") or 0))
    if key == "active_sessions":
        return str(int(values.get("active_sessions") or 0))
    return "—"


def _sync_status(db) -> dict:
    try:
        module = sys.modules.get("hossgaming.sync_client")
        client = module.active_client_for(db) if module else None
        if client is not None:
            return client.status()
        rows = db._conn.execute(
            "SELECT key, value FROM sync_meta "
            "WHERE key IN ('tenant_id', 'branch_id', 'branch_name', "
            "'last_pull_at', 'last_pull_received')"
        ).fetchall()
        values = {str(item[0]): str(item[1] or "") for item in rows}
        try:
            pending = db._conn.execute(
                "SELECT COUNT(*) FROM op_intents WHERE status = 'applied' "
                "AND COALESCE(sync_state, '') <> 'synced'"
            ).fetchone()[0]
        except Exception:
            pending = 0
        return {
            **values,
            "bound": bool(values.get("tenant_id") and values.get("branch_id")),
            "pending": pending,
        }
    except Exception:
        return {}


# --------------------------------------------------------------------------
# الاتصال: مفتاح تشغيل/إيقاف محفوظ + فحص إنترنت في الخلفية
# --------------------------------------------------------------------------
_NET = {"ok": True, "at": 0.0}
_NET_STARTED = False
_NET_LOCK = threading.Lock()


def _sync_config(db) -> dict:
    """إعدادات المزامنة الحالية بدون ما نلمس قاعدة البيانات لو مش موجودة."""
    module = sys.modules.get("hossgaming.sync_client")
    if module is None:
        return {}
    try:
        client = module.active_client_for(db)
        if client is not None:
            return dict(getattr(client, "config", None) or {})
        return dict(module.load_config(db) or {})
    except Exception as exc:  # noqa: BLE001 — العرض ميقفش بسبب الإعدادات
        _log("sync config:", exc)
        return {}


def _probe_host(db) -> str:
    try:
        host = urlparse(str(_sync_config(db).get("project_url") or "")).hostname
    except Exception:  # noqa: BLE001
        host = None
    return host or "supabase.co"


def _start_net_probe(host: str) -> None:
    """فحص إنترنت في ثريد منفصل كل 8 ثواني — الشاشة ما بتستناش."""
    global _NET_STARTED
    with _NET_LOCK:
        if _NET_STARTED:
            return
        _NET_STARTED = True

    def work() -> None:
        while True:
            try:
                socket.create_connection((host, 443), timeout=2.0).close()
                _NET["ok"] = True
            except OSError:
                _NET["ok"] = False
            _NET["at"] = time.monotonic()
            time.sleep(8)

    threading.Thread(target=work, name="net-probe", daemon=True).start()


def internet_ready(db) -> bool:
    """هل فيه نت فعلاً؟ آخر نتيجة فحص، مش مجرد وجود كود ربط."""
    _start_net_probe(_probe_host(db))
    return bool(_NET["ok"])


def sync_switch_on(db) -> bool:
    return bool(_sync_config(db).get("online", True))


def connection_state(db) -> tuple[str, str]:
    """(نص الكارت، الحالة).

    Online = مربوط + المفتاح شغّال + فيه إنترنت فعلاً.
    """
    status = _sync_status(db)
    if not status.get("tenant_id") or not status.get("branch_id"):
        return "غير مربوط", "unbound"
    if not sync_switch_on(db):
        return "المزامنة متوقفة", "off"
    if not internet_ready(db):
        return "يعمل بدون إنترنت", "offline"
    branch_id = str(status.get("branch_id") or "")
    branch = str(status.get("branch_name") or branch_id[:8])
    pending = int(status.get("pending") or 0)
    suffix = f" ({pending})" if pending else ""
    return f"Online · {branch}{suffix}", "online"


def connection_note(state: str) -> str:
    """السطر اللي تحت الكارت — بيقول الحقيقة بس."""
    if state == "online":
        return "البيانات متزامنة"
    if state == "off":
        return "المزامنة متوقفة — شغّلها من الزرار"
    if state == "unbound":
        return "غير مربوط — أدخل كود الربط"
    return "يعمل بدون إنترنت — البيانات محفوظة محليًا"


def _short_time(value) -> str:
    """وقت قصير للكارت: 06:18 بدل 2026-12-11T06:18:06."""
    text = str(value or "")
    if not text or text == "لسه":
        return "لسه"
    try:
        return text.split("T", 1)[1][:5] if "T" in text else text[:16]
    except Exception:  # noqa: BLE001
        return text[:16]


def _sync_summary(status: dict) -> str:
    """ملخص قصير: كل سطر يدخل في عرض الكارت من غير قص."""
    if not status.get("tenant_id") or not status.get("branch_id"):
        return "غير مربوط — أدخل كود الربط"
    branch_id = str(status.get("branch_id") or "")
    branch = str(status.get("branch_name") or branch_id[:8])
    pulled = _short_time(status.get("last_pull_at"))
    received = int(status.get("last_pull_received") or 0)
    pending = int(status.get("pending") or 0)
    return (
        f"الفرع: {branch}\n"
        f"آخر pull {pulled} · {received} عملية\n"
        f"منتظر: {pending}"
    )


# --------------------------------------------------------------------------
# 5) شريط الإحصائيات جوه شاشة الأجهزة
# --------------------------------------------------------------------------
def _item_holds(item, widget) -> bool:
    """عنوان الصفحة جوه تخطيط مُعشّش، فبنقارن العنصر نفسه مش أبوه الـ QObject."""
    if item is None or widget is None:
        return False
    direct = item.widget()
    if direct is not None and (direct is widget or direct.findChild(type(widget), widget.objectName()) is widget):
        return True
    sub = item.layout()
    if sub is None:
        return False
    for index in range(sub.count()):
        child = sub.itemAt(index)
        if child is not None and child.widget() is widget:
            return True
    return False


def _header_position(layout, title_label) -> int:
    """الفاصل اللي بعد رأس الصفحة (العنوان + الشرح) في تخطيط الداشبورد."""
    for index in range(layout.count()):
        if _item_holds(layout.itemAt(index), title_label):
            return index + 1
    return 0


def build_band(page) -> bool:
    """شريط الإحصائيات تحت عنوان الصفحة مباشرة (مفيش أي قسم اتشيل).

    تخطيط ``dashboard_page`` بيكبر بعد الـ ``__init__``: كارت «ملخص اليوم»
    بيُضاف في الفاصل 1 بعده، فلو اكتفينا بإدراج الشريط وقت البناء بيطلع تحت
    الكارت. بنعيد موضعة الشريط كل مرة بيتنادى فيها ``build_band`` (من
    ``refresh`` كمان) فالترتيب يظل: رأس الصفحة ← الشريط ← ملخص اليوم ← الفئات.
    """
    holder = getattr(page, "dashboard_page", None)
    layout = holder.layout() if holder is not None else None
    if layout is None:
        return False

    band = getattr(page, "_ui21_band", None)
    if band is None:
        band = QFrame(holder)
        band.setObjectName(STAT_BAND)
        band.setFixedHeight(BAND_HEIGHT)
        row = QGridLayout(band)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(BAND_GAP)
        cards = {}
        for key, title, kind, accent in STATS_SPEC:
            card = StatCard(title, kind, accent, band)
            cards[key] = card
        page._ui21_band = band
        page._ui21_cards = cards
        # أول مرة بنرصّهم في سطر واحد: arrange_band بيصلّح على قد العرض الحقيقي
        # أول ما يبقى فيه عرض حقيقي، فالشريط ما بيشوفش الكروت من غير layout.
        _place_band(band, list(cards[key] for key, *_ in STATS_SPEC), len(cards))

    title_label = holder.findChild(QLabel, "PageTitle")
    position = _header_position(layout, title_label)
    if layout.indexOf(band) != position:
        current = layout.indexOf(band)
        if current >= 0:
            layout.takeAt(current)
        layout.insertWidget(position, band, 0, Qt.AlignmentFlag.AlignTop)
    if layout.spacing() != 12:
        layout.setSpacing(12)

    # «ملخص اليوم» بقى مكرر: الشريط اللي فوقه بياخد نفس الأرقام من
    # ``Database.dashboard_stats()``، والطلب إن الشاشة الرئيسية تفتح من غيره.
    # بنخفيه بس — الكارت والدالة و``refresh`` بتاع premium شغالين زي ما هما،
    # فأي شاشة تانية أو زر محتاجه يرجّعه بـ ``show()`` من غير ما حد يلمس الحساب.
    summary = getattr(holder, "_premium_summary_frame", None)
    if summary is not None:
        summary.hide()

    arrange_band(page)
    sync_band(page)
    return True


def _band_columns(width: int, count: int) -> int:
    """أكبر عدد أعمدة يقسّم الكروت بالتساوي (6، أو 3+3، أو 2+2+2) من غير ما تخرج عن الشريط.

    الأعداد اللي ما تقسّمش الـ 6 بتسيب كارت وحيد في سطر — شكلها أسوأ من الشريط نفسه.
    """
    for columns in (c for c in range(count, 1, -1) if count % c == 0):
        if width >= columns * CARD_MIN_WIDTH + (columns - 1) * BAND_GAP:
            return columns
    return 1


def _place_band(band, order, columns: int) -> None:
    grid = band.layout()
    for card in order:
        grid.removeWidget(card)
    for index, card in enumerate(order):
        grid.addWidget(card, index // columns, index % columns)
        grid.setColumnStretch(index % columns, 1)
    rows = -(-len(order) // columns)
    band.setFixedHeight(rows * BAND_HEIGHT + (rows - 1) * BAND_GAP)


def arrange_band(page) -> None:
    """الشريط بيعيد ترتيب نفسه حسب العرض: سطر واحد، وبعدين 3+3 أو 2+2+2.

    من غير ده كان آخر كارت بيتعدّى على حافة الشريط بـ 10px عند نافذة 1180
    (6×148 + المسافات = 938 في عرض 874) — أي عنصر خارج أبوه.
    """
    band = getattr(page, "_ui21_band", None)
    cards = getattr(page, "_ui21_cards", None)
    if band is None or not cards:
        return
    width = band.width()
    if width < CARD_MIN_WIDTH:
        return  # لسه ما اتعمله layout
    order = [cards[key] for key, *_ in STATS_SPEC]
    columns = _band_columns(width, len(order))
    if getattr(page, "_ui21_band_columns", None) == columns:
        return
    page._ui21_band_columns = columns
    _place_band(band, order, columns)


def sync_band(page) -> None:
    band = getattr(page, "_ui21_band", None)
    cards = getattr(page, "_ui21_cards", None)
    if band is None or not cards:
        return
    arrange_band(page)
    values = stats_of(page.db)
    if not values:
        return
    for key, card in cards.items():
        card.set_value(format_stat(key, values))


# --------------------------------------------------------------------------
# 6) الشريط العلوي والقائمة الجانبية: الإصدار + التاريخ + حالة الاتصال
#
#    ``_dump_chrome.py`` بيقيس إن الحد الأدنى لتخطيط ``#TopBar`` (1199px) أكبر
#    من عرضه نفسه (1042px) عند نافذة 1312 — أي إن الشيبسات اللي فيه متضغوطة
#    بالفعل. فأي زر جديد بنضيفه في ``#Sidebar`` (اللي فيها ~290px فراغ
#    شاقولي) مش في الشريط العلوي، عشان ما نزيدش القصّ الموجود.
#    الساعة في ``#ClockLabel`` بنخليها مختصرة (يوم + ساعة) عشان تدخل في الـ 96px
#    المتاحين لها، والتاريخ الكامل بيظهر في الشريط الجانبي.
# --------------------------------------------------------------------------
def _toggle_online(window, checked: bool) -> None:
    """زرار الاتصال: يوقف المزامنة فورًا أو يرجّعها، ويحفظ الحالة في الإعدادات."""
    module = sys.modules.get("hossgaming.sync_client")
    db = getattr(window, "db", None)
    if module is None or db is None:
        return
    try:
        client = module.active_client_for(db) or module.SyncClient(db)
        config = dict(getattr(client, "config", None) or module.load_config(db) or {})
        if bool(config.get("online", True)) == bool(checked):
            return
        config["online"] = bool(checked)
        module.save_config(config, db)
        client.config = config
        if checked:
            if config.get("enabled"):
                client.request_sync()
        else:
            client.stop()
        module.log_debug(db, f"online switch set to {bool(checked)}")
    except Exception as exc:  # noqa: BLE001 — الزرار ميقفش البرنامج
        _log("online switch:", exc)
    refresh_chrome(window)


def dress_sidebar(window) -> int:
    """كتلة هوية تحت لوجو القائمة الجانبية: الإصدار + التاريخ + حالة الاتصال."""
    sidebar = window.findChild(QFrame, "Sidebar")
    if sidebar is None:
        return 0
    layout = sidebar.layout()
    if layout is None or window.findChild(QFrame, SIDEBAR_CHROME) is not None:
        return 0
    brand_index = layout.indexOf(sidebar.findChild(QFrame, "BrandMark"))
    if brand_index < 0:
        return 0

    chrome = QFrame(sidebar)
    chrome.setObjectName(SIDEBAR_CHROME)
    # الكارت بيكبر على قد كتابته — مش ارتفاع ثابت ولا قصّ.
    chrome.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    column = QVBoxLayout(chrome)
    column.setContentsMargins(8, 7, 8, 8)
    column.setSpacing(5)
    column.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    date_label = QLabel(chrome)
    date_label.setObjectName(SIDEBAR_DATE)
    date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    date_label.setWordWrap(True)

    # كل عنصر في سطر لوحده، بعرض الكارت كله، عشان مفيش نص يتزحم ويتقص.
    pill = QPushButton(PILL_LABEL, chrome)
    pill.setObjectName(VERSION_PILL)
    pill.setCursor(Qt.PointingHandCursor)
    pill.setFlat(True)
    pill.setToolTip(f"{BRAND} — {VERSION_TAG}")
    pill.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    pill.clicked.connect(lambda _=False: _show_release(window))

    chip = QLabel(chrome)
    chip.setObjectName(CONNECTION_CHIP)
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    chip.setWordWrap(True)
    chip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    detail = QLabel(chrome)
    detail.setObjectName("SyncSummary")
    detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
    detail.setWordWrap(True)
    detail.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    switch = QPushButton("المزامنة: شغّالة", chrome)
    switch.setObjectName("OnlineSwitch")
    switch.setCheckable(True)
    switch.setCursor(Qt.PointingHandCursor)
    switch.setToolTip("شغّل أو أوقف المزامنة مع السحابة. الحالة بتتحفظ بعد الإفلاق.")
    switch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    switch.toggled.connect(lambda checked: _toggle_online(window, checked))

    column.addWidget(date_label)
    column.addWidget(pill)
    column.addWidget(chip)
    column.addWidget(detail)
    column.addWidget(switch)

    # بنلزّقها بعد البلوك مباشرة (قبل الفاصل الشاقولي) فمفيش قسم اتشيل ولا
    # زرار اتغيّر — القائمة الجانبية كلها زي ما هي.
    layout.insertWidget(brand_index + 1, chrome)
    window._ui21_date = date_label
    window._ui21_chip = chip
    window._ui21_sync_detail = detail
    window._ui21_chrome = chrome
    window._ui21_switch = switch
    refresh_chrome(window)
    if getattr(window, "_ui21_sync_timer", None) is None:
        timer = QTimer(window)
        timer.timeout.connect(lambda: refresh_chrome(window))
        timer.start(5000)
        window._ui21_sync_timer = timer
    return 1


def _show_release(window) -> None:
    try:
        from . import premium

        premium.WhatsNewDialog(window).exec()
    except Exception as exc:
        _log("release dialog:", exc)


def _repolish(widget) -> None:
    """الخاصيات (``[link=...]``) بتحتاج unpolish/polish من الـ QStyle مش من الودجت."""
    try:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
    except Exception as exc:
        _log("polish:", exc)


def refresh_chrome(window) -> None:
    sidebar = window.findChild(QFrame, "Sidebar")
    note = sidebar.findChild(QLabel, "SidebarNote") if sidebar else None
    chip = getattr(window, "_ui21_chip", None)
    sync_status = _sync_status(window.db)
    if chip is not None:
        try:
            text, state = connection_state(window.db)
        except Exception as exc:
            _log("connection:", exc)
            text, state = "غير مربوط", "offline"
        if chip.text() != f"● {text}":
            chip.setText(f"● {text}")
        if chip.property("link") != state:
            chip.setProperty("link", state)
            _repolish(chip)
        if note is not None:
            subline = connection_note(state)
            if note.text() != subline:
                note.setText(subline)
        chip.setToolTip(_sync_summary(sync_status))
        switch = getattr(window, "_ui21_switch", None)
        if switch is not None:
            try:
                is_on = sync_switch_on(window.db)
                if switch.isChecked() != is_on:
                    switch.setChecked(is_on)
                label = "المزامنة: شغّالة" if is_on else "المزامنة: موقوفة"
                if switch.text() != label:
                    switch.setText(label)
            except Exception as exc:  # noqa: BLE001
                _log("switch:", exc)
        holder = getattr(window, "_ui21_chrome", None)
        if holder is not None:
            need = holder.sizeHint().height()
            if holder.minimumHeight() != need:
                holder.setMinimumHeight(need)
    detail = getattr(window, "_ui21_sync_detail", None)
    if detail is not None:
        summary = _sync_summary(sync_status)
        if detail.text() != summary:
            detail.setText(summary)
    date_label = getattr(window, "_ui21_date", None)
    if date_label is not None:
        stamp = format_date(datetime.now())
        if date_label.text() != stamp:
            date_label.setText(stamp)


DAY_NAMES = (
    "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد",
)
MONTH_NAMES = (
    "يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
    "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر",
)


def _clock_text(now: datetime) -> str:
    hour = now.hour % 12 or 12
    return f"{hour:02d}:{now.minute:02d} {'ص' if now.hour < 12 else 'م'}"


def format_date(now: datetime) -> str:
    """التاريخ الكامل للشريط الجانبي: «الأحد 4 نوفمبر 2026»."""
    return f"{DAY_NAMES[now.weekday()]} {now.day} {MONTH_NAMES[now.month - 1]} {now.year}"


def format_clock(label: QLabel) -> None:
    """ساعة الشريط العلوي: الساعة بالدقايق بس (\"٠٧:١٩ م\").

    ``_dump_chrome.py`` بيقيس إن الـ ClockLabel بيأخخد 96px بس من 1177px محتاجين
    في نفس الشريط، فأي تاريخ مضاف للنص بيتقص. التاريخ الكامل بإسم اليوم العربي
    بيظهر في ``#SidebarDate`` تحت اللوجو.
    """
    if label is None:
        return
    label.setText(_clock_text(datetime.now()))


def dress_footer(window) -> bool:
    """تذييل القائمة الجانبية: السطر التعريفي + الشعار، في الفراغ الفاضي تحتها."""
    sidebar = window.findChild(QFrame, "Sidebar")
    if sidebar is None:
        return False
    note = sidebar.findChild(QLabel, "SidebarNote")
    if note is None:
        return False
    if sidebar.findChild(QFrame, SIDEBAR_FOOTER) is not None:
        return True

    footer = QFrame(sidebar)
    footer.setObjectName(SIDEBAR_FOOTER)
    column = QVBoxLayout(footer)
    column.setContentsMargins(10, 7, 10, 7)
    column.setSpacing(3)

    status = QLabel(PRODUCT_LINE, footer)
    status.setObjectName("SidebarProduct")
    status.setAlignment(Qt.AlignmentFlag.AlignCenter)
    status.setWordWrap(True)
    column.addWidget(status)

    tagline = QLabel(TAGLINE, footer)
    tagline.setObjectName("SidebarTagline")
    tagline.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tagline.setWordWrap(True)
    column.addWidget(tagline)

    layout = sidebar.layout()
    if layout is not None:
        layout.insertWidget(layout.indexOf(note), footer)
    window._ui21_footer = footer
    return True


# --------------------------------------------------------------------------
# 7) الحركة: تلاشٍ وانزلاق قصير ثم إزالة التأثير
# --------------------------------------------------------------------------
PAGE_MOTION_DURATION = 180
PAGE_MOTION_OFFSET = 12


def _motion_on() -> bool:
    """زرار «تفعيل الحركة» في شاشة الإعدادات — وهو مطفي، مافيش حركة خالص."""
    module = sys.modules.get("hossgaming.motion")
    return True if module is None else bool(module.enabled())


def fade_in(widget, duration: int = PAGE_MOTION_DURATION, delay: int = 0,
            from_value: float = 0.35, offset: int = 0) -> None:
    """تلاشٍ (وانزلاق لو ``offset``) مرة واحدة على ودجت، وبعدين بنشيل التأثير.

    ``QGraphicsOpacityEffect`` بيخلّي Qt يرسم الودجت في pixmap كل فريم، فلو
    سِبناه مركّب على صفحة فيها جداول وسكرول دايمًا بيأثر على الوضوح والأداء.
    بنستورده لحال اللحظة وبنفصله أول ما الحركة تخلص.
    """
    if widget is None or not _motion_on():
        return
    # ودجت عندها effect موجود (الظل/التوهج اللي البرنامج بيعمله على كارت الغرفة)
    # ما بتتحملش واحد تاني: ``setGraphicsEffect`` بيمسح اللي قبلها نهائياً، فالتلاشي
    # كان بياكل توهج الكارت ومش بيرجّعه. بنسيب المكان للظل والحركة تتعمل على الصفحة.
    try:
        if widget.graphicsEffect() is not None:
            return
    except RuntimeError:
        return
    try:
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        rest = widget.pos()
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(from_value)
        widget.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", widget)
        animation.setDuration(duration)
        animation.setStartValue(from_value)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        # الـ animation أبوه الـ widget، فبيفضل محفوظ لحد ما الحركة تخلص.
        widget._ui21_fade = animation

        slide = None
        if offset:
            # الانزلاق على ``pos`` بيشتغل لأن الـ QStackedLayout ما بيعيدش
            # تحديد الـ geometry وقت الـ tick (متقاسة في run_anim)، بس في كل
            # الأحوال بنرجّع الودجت لمكانها الأصلي في النهاية عشان ما يفضلش
            # مزاح لو الحركة اتقطعت.
            slide = QPropertyAnimation(widget, b"pos", widget)
            slide.setDuration(duration)
            slide.setStartValue(rest + QPoint(0, offset))
            slide.setEndValue(rest)
            slide.setEasingCurve(QEasingCurve.Type.OutCubic)
            widget._ui21_slide = slide

        def detach() -> None:
            try:
                animation.stop()
                if widget.graphicsEffect() is effect:
                    widget.setGraphicsEffect(None)
                widget._ui21_fade = None
                if slide is not None:
                    slide.stop()
                    widget.move(rest)
                    widget._ui21_slide = None
            except Exception:
                pass

        animation.finished.connect(detach)

        def start() -> None:
            # الـ timer بيندّي بعد ``delay``، وفي الفترات الطويلة (tick تقيل أو
            # شغل سينك) ``page.refresh()`` ممكن تكون شيلت الويدجت نفسها — بنهرب
            # بهدوء بدل ما ندوس على C++ اتهد.
            try:
                if not widget.isVisible():
                    detach()
                    return
                if slide is not None:
                    slide.start()
                animation.start()
            except RuntimeError:
                return
            except Exception as exc:
                _log("fade start:", exc)

        QTimer.singleShot(delay, start)
    except Exception as exc:
        _log("fade:", exc)


# كروت الغرف ما بتتحركش بالتلاشي: ``premium._install_hover_feedback`` بيركّب
# التوهج بـ ``setGraphicsEffect`` — نفس الخانة اللي بياخدها التلاشي — فأي fade
# على الكارت بيخلص على توهجه. الحركة هنا بتاعت الصفحة كلها (الكروت جواها)،
# والكارت نفسه بيتحرك بالـ hover/الضغط بتاع premium.


# --------------------------------------------------------------------------
# 8) سبلاش التحميل
# --------------------------------------------------------------------------
class Splash(QFrame):
    def __init__(self, app) -> None:
        super().__init__(None)
        self.setObjectName(SPLASH_ROOT)
        self.setWindowFlags(
            Qt.WindowType.SplashScreen
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setFixedSize(420, 240)

        column = QVBoxLayout(self)
        column.setContentsMargins(26, 24, 26, 20)
        column.setSpacing(8)

        brand = QLabel(BRAND, self)
        brand.setObjectName("SplashBrand")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(brand)

        version = QLabel(VERSION_TAG, self)
        version.setObjectName("SplashVersion")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(version)

        column.addSpacing(14)

        caption = QLabel(SPLASH_CAPTION, self)
        caption.setObjectName("SplashCaption")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(caption)

        self.bar = QProgressBar(self)
        self.bar.setObjectName("SplashBar")
        self.bar.setRange(0, 100)
        self.bar.setValue(6)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        column.addWidget(self.bar)

        footer = QLabel(PRODUCT_LINE, self)
        footer.setObjectName("SplashFooter")
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        column.addWidget(footer)

        screen = app.primaryScreen()
        if screen is not None:
            center = screen.availableGeometry().center()
            self.move(QPoint(center.x() - self.width() // 2, center.y() - self.height() // 2))

        self._step = 0
        self.timer = QTimer(self)
        self.timer.setInterval(90)
        self.timer.timeout.connect(self._advance)

    def _advance(self) -> None:
        self._step += 1
        self.bar.setValue(min(96, 6 + self._step * 11))
        if self._step >= 9:
            self.timer.stop()

    def start(self) -> None:
        self.show()
        self.raise_()
        self.timer.start()

    def finish(self) -> None:
        try:
            self.bar.setValue(100)
            self.timer.stop()
            self.close()
        except Exception:
            pass


def show_splash(app) -> None:
    global _splash, _splash_done, _splash_shown_at
    if _splash_done or _splash is not None:
        return
    try:
        _splash = Splash(app)
        _splash.start()
        _splash_shown_at = time.monotonic()
        # أمان: السبلاش ما يخليش البرنامج معلّق لو حاجة حصلت قبل شاشة الدخول.
        QTimer.singleShot(2600, close_splash)
    except Exception as exc:
        _log("splash:", exc)
        _splash = None


def close_splash() -> None:
    global _splash, _splash_done
    _splash_done = True
    splash, _splash = _splash, None
    if splash is not None:
        splash.finish()
        splash.deleteLater()


# --------------------------------------------------------------------------
# 9) التركيب
# --------------------------------------------------------------------------
def _patch_theme(modules) -> None:
    theme = modules["theme"]
    if getattr(theme, "_ui21_theme", False):
        return
    original = theme.apply_theme

    def apply_theme(app, mode="dark", *args, **kwargs):
        result = original(app, mode, *args, **kwargs)
        try:
            if str(mode) != "light":
                apply_layer(app)
                # السبلاش للإقلاع الحقيقي بس (البرنامج المحزوم)، مش لفحوصات الـ probe.
                if getattr(sys, "frozen", False) and not _splash_done:
                    show_splash(app)
        except Exception as exc:
            _log("theme layer:", exc)
        return result

    _carry_marks(apply_theme, original)
    apply_theme.__name__ = "apply_theme"
    apply_theme._ui21 = True
    theme.apply_theme = apply_theme
    theme._ui21_theme = True


_PAGE_SUBTITLES = {
    "SessionsPage": "إدارة الغرف والأجهزة ومتابعة الجلسات النشطة.",
    "DeviceDetailPage": "بيانات الغرفة وإدارة الجلسة والطلبات.",
}


def unify_page_chrome(root: QWidget) -> None:
    """Enforce consistent right-aligned header + card padding (16) + gap (12)."""
    if root is None:
        return
    try:
        root.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    except Exception:
        pass

    pages: list[QWidget] = []
    if type(root).__name__.endswith("Page"):
        pages.append(root)
    pages.extend(
        w for w in root.findChildren(QWidget)
        if type(w).__name__.endswith("Page")
    )

    for page in pages:
        page_type = type(page).__name__
        holder = getattr(page, "dashboard_page", None) if page_type == "SessionsPage" else page
        if holder is None:
            holder = page
        layout = holder.layout()
        if layout is not None and layout.spacing() != 12:
            layout.setSpacing(12)

        # Ensure every page has right-aligned PageTitle + small muted PageHint under it
        title = holder.findChild(QLabel, "PageTitle")
        if title is not None:
            title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            hint = holder.findChild(QLabel, "PageHint")
            if hint is None and page_type in _PAGE_SUBTITLES:
                hint = QLabel(_PAGE_SUBTITLES[page_type], holder)
                hint.setObjectName("PageHint")
                hint.setWordWrap(True)
                hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                parent_layout = title.parentWidget().layout() if title.parentWidget() else None
                if parent_layout is not None:
                    idx = parent_layout.indexOf(title)
                    if idx >= 0:
                        if parent_layout.__class__.__name__ == "QHBoxLayout":
                            # Wrap title + subtitle vertically inside the header row
                            parent_layout.takeAt(idx)
                            vbox = QVBoxLayout()
                            vbox.setContentsMargins(0, 0, 0, 0)
                            vbox.setSpacing(4)
                            vbox.addWidget(title)
                            vbox.addWidget(hint)
                            parent_layout.insertLayout(idx, vbox)
                        else:
                            parent_layout.insertWidget(idx + 1, hint)
            elif hint is not None:
                hint.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Normalize card padding (16) and gap (12) on non-room-grid cards (Settings, Cafe, Cashbox, etc.)
        for card in page.findChildren(QFrame):
            name = card.objectName()
            if name in {
                "Card", "SettingsDeviceCard", "DeviceDetailCard",
                "CafeProductCard", "OrderCard", "BookingRequestCard",
                "MotionSettingsCard", "QrSettingsCard",
            }:
                c_lay = card.layout()
                if c_lay is not None:
                    c_lay.setContentsMargins(16, 16, 16, 16)
                    if c_lay.spacing() < 10:
                        c_lay.setSpacing(12)
        for lbl in page.findChildren(QLabel):
            if lbl.objectName() in {"SectionTitle", "PageTitle", "PageHint"}:
                lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # Ensure settings devices scroll list has 12px gap between device cards
    for sub in root.findChildren(QWidget):
        if type(sub).__name__ == "SettingsPage":
            dev_lay = getattr(sub, "devices_layout", None)
            if dev_lay is not None:
                dev_lay.setSpacing(12)


def _patch_main_window(modules) -> None:
    mw = modules["main_window"]
    cls = mw.MainWindow
    if getattr(cls, "_ui21_window", False):
        return
    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            dress_sidebar(self)
            dress_footer(self)
            unify_page_chrome(self)
        except Exception as exc:
            _log("chrome:", exc)

    original_show_page = cls.show_page

    def show_page(self, *args, **kwargs):
        previous = getattr(self, "_ui21_page_index", -1)
        result = original_show_page(self, *args, **kwargs)
        try:
            stack = self.findChild(QStackedWidget, "ContentPane")
            if stack is not None:
                current = stack.currentWidget()
                index = stack.currentIndex()
                # للأمام الشاشة تطلع من تحت، وللرجوع تنزل من فوق.
                offset = (PAGE_MOTION_OFFSET if index >= previous
                          else -PAGE_MOTION_OFFSET)
                self._ui21_page_index = index
                fade_in(current, PAGE_MOTION_DURATION, 0, 0.35, offset)
                if type(current).__name__ == "SessionsPage":
                    # كارت «ملخص اليوم» بيُضاف بعد بناء SessionsPage، فبتعيد
                    # موضعة الشريط عند كل فتح للشاشة بدل ما يستنى الـ tick.
                    build_band(current)
                unify_page_chrome(current)
            refresh_chrome(self)
        except Exception as exc:
            _log("page fade:", exc)
        return result

    original_clock = cls.update_clock

    def update_clock(self, *args, **kwargs):
        result = original_clock(self, *args, **kwargs)
        try:
            format_clock(self.findChild(QLabel, "ClockLabel"))
            refresh_chrome(self)
        except Exception as exc:
            _log("clock:", exc)
        return result

    _carry_marks(__init__, original_init)
    _carry_marks(show_page, original_show_page)
    _carry_marks(update_clock, original_clock)
    cls.__init__ = __init__
    cls.show_page = show_page
    cls.update_clock = update_clock
    cls._ui21_window = True


def _patch_sessions() -> bool:
    """``pages.sessions`` بيظهر بعد استيراد ``main_window``، فبنرجّع المحاولة."""
    sessions = sys.modules.get("hossgaming.pages.sessions")
    cls = getattr(sessions, "SessionsPage", None) if sessions is not None else None
    if cls is None:
        return False
    if getattr(cls, "_ui21_page", False):
        return True

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            build_band(self)
        except Exception as exc:
            _log("band init:", exc)

    original_refresh = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            # build_band herself بتعمل sync وبتعيد موضعة الشريط لو التخطيط
            # اتبني بعد الـ __init__ (كارت ملخص اليوم بيُضاف متأخر).
            build_band(self)
        except Exception as exc:
            _log("band refresh:", exc)
        return result

    _carry_marks(__init__, original_init)
    _carry_marks(refresh, original_refresh)

    original_resize = cls.resizeEvent

    def resizeEvent(self, event):
        result = original_resize(self, event)
        try:
            # العرض وقت resizeEvent لسه القديم، فبنأجّل دورة واحدة عشان الشريط
            # ياخد العرض الحقيقي وما يطرش آخر كارت برة أبوه عند النوافذ الضيقة.
            QTimer.singleShot(0, lambda: arrange_band(self))
        except Exception as exc:
            _log("band resize:", exc)
        return result

    _carry_marks(resizeEvent, original_resize)
    cls.__init__ = __init__
    cls.refresh = refresh
    cls.resizeEvent = resizeEvent
    cls._ui21_page = True
    return True


def _defer_sessions() -> None:
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if _patch_sessions() or attempts["n"] >= 40:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


def _patch_premium(modules) -> None:
    """التمييز (accent) بيتعاد تطبيقه بعد الدخول — بنعيد طبقتنا وراه مباشرة."""
    premium = modules["premium"]
    if getattr(premium.apply_accent, "_ui21_accent", False):
        return
    original = premium.apply_accent

    def apply_accent(accent, db=None, persist=False, *args, **kwargs):
        result = original(accent, db, persist, *args, **kwargs)
        try:
            app = QApplication.instance()
            if app is not None and MARK in app.styleSheet():
                apply_layer(app)
        except Exception as exc:
            _log("accent layer:", exc)
        return result

    _carry_marks(apply_accent, original)
    apply_accent.__name__ = "apply_accent"
    apply_accent._ui21_accent = True
    premium.apply_accent = apply_accent

    # «ملخص اليوم» بيتبني بعد الشريط، فلو سيبناه لحد أول refresh بيلمع ثانية في
    # الشاشة الرئيسية قبل ما يخفى. بنخفيه لحظة ما الكارت يتلغّق في التخطيط —
    # الدالة والكارت والحساب ما اتغيرش خالص، الاختفاء عرض بس.
    attach = getattr(premium, "_attach_dashboard", None)
    if attach is None or getattr(attach, "_ui21_summary", False):
        return

    def attach_dashboard(main, *args, **kwargs):
        result = attach(main, *args, **kwargs)
        try:
            holder = getattr(main, "dashboard", None) or getattr(
                getattr(main, "sessions", None), "dashboard_page", None)
            frame = getattr(holder, "_premium_summary_frame", None)
            if frame is not None:
                frame.hide()
        except Exception as exc:
            _log("hide daily summary:", exc)
        return result

    _carry_marks(attach_dashboard, attach)
    attach_dashboard.__name__ = "_attach_dashboard"
    attach_dashboard._ui21_summary = True
    premium._attach_dashboard = attach_dashboard


def _patch_login(modules) -> None:
    login = modules["login"]
    cls = getattr(login, "LoginDialog", None)
    if cls is None or getattr(cls, "_ui21_login", False):
        return
    original_show_event = cls.showEvent

    def showEvent(self, event):
        result = original_show_event(self, event)
        if not _splash_done:
            waited = int((time.monotonic() - _splash_shown_at) * 1000)
            QTimer.singleShot(max(120, MIN_SPLASH_MS - waited), close_splash)
        return result

    _carry_marks(showEvent, original_show_event)
    cls.showEvent = showEvent
    cls._ui21_login = True


def install() -> int:
    from . import login, main_window, premium, theme

    modules = {
        "theme": theme,
        "main_window": main_window,
        "login": login,
        "premium": premium,
    }
    _patch_theme(modules)
    _patch_main_window(modules)
    _patch_login(modules)
    _patch_premium(modules)
    if not _patch_sessions():
        _defer_sessions()
    return 1
