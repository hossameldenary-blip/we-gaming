from __future__ import annotations

from . import theme_constants

from . import theme

import ctypes
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from . import APP_NAME
from .auth import UserContext
from .db import Database, DatabaseError
from .theme import show_error


_CAIRO_LOADED = False


# Make hossgaming.db.parse_iso tolerant of the space separator so a row stored
# as 'YYYY-MM-DD HH:MM:SS' cannot crash the refresh path. login loads early.
try:
    from . import db as _dbmod_login

    _orig_parse_iso_login = _dbmod_login.parse_iso

    def _tolerant_parse_iso_login(value):
        if isinstance(value, str) and " " in value and "T" not in value:
            value = value.replace(" ", "T", 1)
        return _orig_parse_iso_login(value)

    _dbmod_login.parse_iso = _tolerant_parse_iso_login
    _st = sys.modules.get("hossgaming.sessiontime")
    if _st is not None and hasattr(_st, "parse_iso"):
        _st.parse_iso = _tolerant_parse_iso_login
except Exception:
    pass


def _ensure_cairo_fonts() -> str:
    """Load bundled Cairo Regular & Bold fonts at startup on Windows."""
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

        loaded_paths: set[str] = set()
        for font_name in ("Cairo-Regular.ttf", "Cairo-Bold.ttf"):
            for folder in font_dirs:
                candidate = folder / font_name
                if not candidate.is_file():
                    continue
                resolved = str(candidate.resolve())
                if resolved in loaded_paths:
                    break
                loaded_paths.add(resolved)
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
    app = QApplication.instance()
    if app is not None:
        font = QFont("Cairo")
        font.setPixelSize(13)
        app.setFont(font)
    return "Cairo"


def _write_sync_startup_failure(db, exc) -> None:
    try:
        row = db._conn.execute("PRAGMA database_list").fetchone()
        db_path = str(row[2]) if row and row[2] else None
    except Exception:
        db_path = None
    if not db_path:
        db_path = getattr(db, "path", None) or getattr(db, "db_path", None)
    folder = os.path.dirname(os.path.abspath(str(db_path))) if db_path else os.getcwd()
    log_path = os.path.join(folder, "sync_debug.log")
    config_path = os.path.join(folder, "sync_config.json")
    details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(
                f"{datetime.now().isoformat(timespec='seconds')} sync startup failed\n"
                f"database_path={os.path.abspath(str(db_path)) if db_path else 'unknown'}\n"
                f"config_path={config_path}\n{details}\n"
            )
    except OSError:
        pass


def _install_addons() -> None:
    """Layer the injected extras onto the app's own window classes."""
    try:
        from . import glass

        glass.install()
    except Exception:
        pass
    try:
        from . import sync

        sync.install()
    except Exception:
        pass
    try:
        from . import cloud

        cloud.install()
    except Exception:
        pass
    try:
        from . import remote

        remote.install()
    except Exception:
        pass
    # Install the receipt hook first so sessiontime can add its start-time row.
    from . import printfix

    printfix.install()
    try:
        from . import sessiontime

        sessiontime.install()
    except Exception:
        pass
    try:
        from . import money

        money.install()
    except Exception:
        pass
    try:
        from . import orders

        orders._patch_database()
        orders.install()
    except Exception:
        pass
    try:
        from . import roomui

        roomui.install()
    except Exception:
        pass
    try:
        from . import roomflow

        roomflow.install()
    except Exception:
        pass
    try:
        from . import roomplus

        roomplus.install()
    except Exception:
        pass
    try:
        from . import rates

        rates.install()
    except Exception:
        pass
    try:
        from . import userdelete

        userdelete.install()
    except Exception:
        pass
    try:
        from . import layout

        layout.install()
    except Exception:
        pass
    from . import premium

    premium.install()
    try:
        from . import debts

        debts.install()
    except Exception:
        pass
    from . import inventory_devices

    inventory_devices.install()
    from . import categories

    categories.install()
    from . import units

    units.install()
    from . import stock

    stock.install()
    from . import fresh

    fresh.install()
    from . import skin

    skin.install()
    from . import ui21

    ui21.install()
    try:
        from . import motion

        motion.install()
    except Exception:
        pass
    try:
        from . import roomcard

        roomcard.install()
    except Exception:
        pass
    # QR ordering layers on top of the existing room/billing hooks. Each layer is
    # optional on its own, so a failure there can never take the desktop core down.
    try:
        from . import qrdata, qrflow, qrnet, qrorders, qrprint, qrcard, qrset, qrnotify, qrreport

        for layer in (qrdata, qrflow, qrnet, qrorders, qrprint, qrcard, qrset,
                      qrnotify, qrreport):
            try:
                layer.install()
            except Exception:
                pass
    except Exception:
        pass
    # Shift discipline sits on top of every earlier layer: no open shift means
    # no session/order/payment/close, and every operation carries its shift_id.
    try:
        from . import shiftops

        shiftops.install()
    except Exception:
        pass
    # موقع الفرع فوقهم كلهم: بيسأل عند الفتح وبيبعت القيمة مع المزامنة.
    try:
        from . import branchloc

        branchloc.install()
    except Exception:
        pass
    # زرار «حجز» على كارت الأوضة: نفس نداء «بدء» بالظبط + وقت بداية مختار.
    try:
        from . import bookflow

        bookflow.install()
    except Exception:
        pass
    try:
        from . import bookings

        bookings.install()
    except Exception:
        pass
    # سائق لقطات الشاشة — الموديول ده مش موجود في نسخ المستخدمين.
    try:
        from . import bookshot

        bookshot.install()
    except Exception:
        pass
    # الترخيص: تبويب «ترخيص أوفلاين» + شاشة «الأكواد» للمالك + القفل عند الفتح.
    try:
        from . import licensing

        licensing.install()
    except Exception:
        pass
    # شكل القائمة الجانبية الجديد (2.6.13): رسم بس، نفس التابات والوظايف.
    try:
        from . import sidebar

        sidebar.install()
    except Exception:
        pass
    try:
        from . import topbar

        topbar.install()
    except Exception:
        pass
    try:
        from . import cafe

        cafe.install()
    except Exception:
        pass


def _saved_theme_mode(db) -> str:
    """المظهر اللي المحل اختاره في الإعدادات، أو الغامق لو مافيش اختيار."""
    try:
        mode = str(db.get_app_setting("theme_mode", "dark") or "dark")
    except Exception:
        return "dark"
    return mode if mode in {"dark", "light"} else "dark"


def _restore_saved_theme(db) -> None:
    """البرنامج كان بيفتح دايمًاً على الغامق مهما كان المظهر المحفوظ:
    ``theme.apply_theme`` بتنادى من زر الإعدادات بس، فقيمة ``theme_mode`` كانت
    بتتخزن بس ما بترجعش. هنا بندوّيها مرة واحدة أول ما أي نافذة تتبني.
    """
    app = QApplication.instance()
    if app is None:
        return
    mode = _saved_theme_mode(db)
    if str(app.property("themeMode") or "") == mode:
        return
    from . import theme

    try:
        theme.apply_theme(app, mode)
    except Exception:
        pass


GLASS_DARK = {
    "card": theme_constants.CARD,
    "edge": "#2A3150",
    "glow": (108, 92, 231, 72),
    "hero_a": theme_constants.ACCENT,
    "hero_b": "#4B3EC4",
    "hero_edge": "rgba(108, 92, 231, 0.55)",
    "field": theme_constants.BG,
    "field_focus": "#14182B",
    "field_line": "#2A3150",
    "accent": theme_constants.ACCENT,
    "primary_a": theme_constants.ACCENT,
    "primary_b": "#5848D6",
    "text": "#F8FAFC",
    "label": "#E2E8F0",
    "muted": theme_constants.MUTED,
    "footer": theme_constants.MUTED,
    "chip": "rgba(108, 92, 231, 0.16)",
    "pill_text": "#F8FAFC",
}

GLASS_LIGHT = {
    "card": "rgba(255, 255, 255, 0.80)",
    "edge": "rgba(37, 99, 235, 0.34)",
    "glow": (37, 99, 235, 60),
    "hero_a": "#2563eb",
    "hero_b": "#4338ca",
    "hero_edge": "rgba(255, 255, 255, 0.45)",
    "field": "rgba(15, 23, 42, 0.04)",
    "field_focus": "rgba(255, 255, 255, 0.95)",
    "field_line": "rgba(100, 116, 139, 0.30)",
    "accent": "#2563eb",
    "primary_a": "#2563eb",
    "primary_b": "#4338ca",
    "text": "#0f172a",
    "label": "#334155",
    "muted": "#64748b",
    "footer": "#6b7c94",
    "chip": "rgba(15, 23, 42, 0.07)",
    "pill_text": "#1e293b",
}


def _glass_stylesheet(g: dict) -> str:
    return f"""
* {{
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
}}
QDialog#LoginDialog {{
    background-color: transparent;
}}
QFrame#LoginCard {{
    background-color: {g["card"]};
    border: 1px solid {g["edge"]};
    border-radius: 14px;
}}
QFrame#LoginTopBar {{
    background-color: transparent;
    border: none;
}}
QFrame#LoginHero {{
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {g["hero_a"]}, stop:1 {g["hero_b"]});
    border: 1px solid {g["hero_edge"]};
    border-radius: 14px;
}}
QLabel#LoginAvatar {{
    background-color: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 14px;
    color: #ffffff;
    font-size: 15px;
    font-weight: 700;
}}
QLabel#LoginBrand {{
    background-color: transparent;
    border: none;
    color: #ffffff;
    font-size: 22px;
    font-weight: 700;
}}
QLabel#LoginBrandHint {{
    background-color: transparent;
    border: none;
    color: rgba(255, 255, 255, 0.85);
    font-size: 13px;
    font-weight: 400;
}}
QFrame#LoginRule {{
    background-color: {g["edge"]};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}
QLabel#LoginTitle {{
    background-color: transparent;
    border: none;
    color: {g["text"]};
    font-size: 22px;
    font-weight: 700;
}}
QLabel#LoginHint {{
    background-color: transparent;
    border: none;
    color: {g["muted"]};
    font-size: 13px;
}}
QLabel#LoginFieldLabel {{
    background-color: transparent;
    border: none;
    color: {g["label"]};
    font-size: 13px;
    font-weight: 700;
}}
QLabel#LoginFooter {{
    background-color: transparent;
    border: none;
    color: {g["footer"]};
    font-size: 13px;
    font-weight: 400;
}}
QLineEdit#LoginUsername, QLineEdit#LoginPassword, QLineEdit#LoginDisplay, QLineEdit#LoginConfirm {{
    background-color: {g["field"]};
    border: 1px solid {g["field_line"]};
    border-radius: 14px;
    padding: 9px 14px;
    color: {g["text"]};
    font-size: 13px;
    min-height: 22px;
    selection-background-color: {g["primary_a"]};
    selection-color: #ffffff;
}}
QLineEdit#LoginUsername:focus, QLineEdit#LoginPassword:focus, QLineEdit#LoginDisplay:focus, QLineEdit#LoginConfirm:focus {{
    background-color: {g["field_focus"]};
    border: 1px solid {g["accent"]};
}}
QPushButton#LoginLangPill {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 0 12px;
    min-height: 30px;
    max-height: 30px;
    color: {g["muted"]};
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#LoginLangPill:hover {{
    color: {g["pill_text"]};
    background-color: {g["chip"]};
}}
QPushButton#LoginLangPill[active="true"] {{
    background-color: {g["primary_a"]};
    border: 1px solid {g["hero_edge"]};
    color: #ffffff;
}}
QPushButton#LoginPasswordToggle {{
    background-color: {g["field"]};
    border: 1px solid {g["field_line"]};
    border-radius: 14px;
    padding: 0;
    min-width: 64px;
    max-width: 64px;
    min-height: 44px;
    max-height: 44px;
    color: {g["label"]};
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#LoginPasswordToggle:hover,
QPushButton#LoginPasswordToggle:checked {{
    background-color: {g["chip"]};
    border-color: {g["accent"]};
    color: {g["text"]};
}}
QPushButton#LoginSubmit {{
    background-color: {g["primary_a"]};
    border: none;
    border-radius: 14px;
    padding: 0;
    min-height: 48px;
    max-height: 48px;
    color: #ffffff;
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#LoginSubmit:hover {{
    background-color: {g["primary_b"]};
}}
QPushButton#LoginTopButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 0;
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
    color: {g["muted"]};
    font-size: 13px;
    font-weight: 700;
}}
QPushButton#LoginTopButton:hover {{
    background-color: {g["chip"]};
    border-color: {g["field_line"]};
    color: {g["text"]};
}}
"""


class LoginDialog(QDialog):
    def __init__(self, db: Database, parent=None) -> None:
        super().__init__(parent)
        _ensure_cairo_fonts()
        # every app module is imported by now, so the glass shell can hook them
        _install_addons()
        self.db = db
        sync_client_module = None
        sync_stage = "initialization"
        try:
            from . import sync_client as sync_client_module

            database_path = sync_client_module.database_path(db) or "unknown"
            config_path = sync_client_module.config_path(db)
            sync_client_module.log_debug(
                db,
                f"sync startup paths: database_path={database_path}; "
                f"config_path={config_path}",
            )
            sync_stage = "oplog schema"
            from . import oplog

            oplog.ensure_schema(db)
            try:
                oplog.publish_branch_settings(db)
                oplog.publish_missing_rows(db)
            except Exception:
                pass
            sync_client_module.log_debug(db, "oplog.ensure_schema succeeded")
            if not os.path.exists(config_path):
                sync_client_module.save_config(
                    dict(sync_client_module.DEFAULT_CONFIG), db=db
                )
            _sync = sync_client_module.SyncClient(db)
            # لو المستخدم طفى مفتاح الاتصال، ما بنبدأش مزامنة عند الفتح.
            if _sync.config.get("enabled") and _sync.config.get("online", True):
                sync_stage = "activate"
                activation_result = _sync.activate()
                sync_client_module.log_debug(
                    db,
                    "activate result: "
                    + json.dumps(activation_result, ensure_ascii=False, default=str),
                )
                sync_stage = "start"
                _sync.start()
                sync_client_module.log_debug(db, "background sync started")
            else:
                sync_client_module.log_debug(db, "background sync is disabled")
        except Exception as exc:
            if sync_client_module is not None:
                sync_client_module.log_debug(db, f"sync {sync_stage} failed", exc)
            else:
                _write_sync_startup_failure(db, exc)

        from . import premium

        try:
            premium.install(db)
        except Exception as exc:
            show_error(
                self,
                "تعذّر تجهيز تحديث 1.1 بأمان. لم تُكمل قاعدة البيانات الترحيل.\n\n"
                f"{type(exc).__name__}: {exc}",
            )
            raise
        try:
            from . import motion

            motion.attach(db)
        except Exception:
            pass
        self.user: UserContext | None = None
        self._drag_offset: QPoint | None = None
        self._language = "ar"
        self.top_bar: QFrame | None = None
        self.hero: QFrame | None = None
        self.setObjectName("LoginDialog")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMinimumSize(400, 470)
        self.resize(450, 580)
        self.setModal(True)
        # a setup on a new machine must open on "create the manager account",
        # not on a sign-in screen for accounts that do not exist yet
        self._first_run = self._is_first_run()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 22)

        card = QFrame()
        card.setObjectName("LoginCard")
        card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        outer.addWidget(card, 0, Qt.AlignTop)
        self.card = card

        body = QVBoxLayout(card)
        body.setContentsMargins(22, 12, 22, 16)
        body.setSpacing(9)

        top_bar = QFrame()
        top_bar.setObjectName("LoginTopBar")
        top_bar.setFixedHeight(34)
        bar = QHBoxLayout(top_bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        self.arabic_pill = QPushButton("عربي")
        self.arabic_pill.setObjectName("LoginLangPill")
        self.arabic_pill.setCursor(Qt.PointingHandCursor)
        self.arabic_pill.setFocusPolicy(Qt.NoFocus)
        self.arabic_pill.clicked.connect(lambda: self._choose_language("ar"))
        self.english_pill = QPushButton("English")
        self.english_pill.setObjectName("LoginLangPill")
        self.english_pill.setCursor(Qt.PointingHandCursor)
        self.english_pill.setFocusPolicy(Qt.NoFocus)
        self.english_pill.clicked.connect(lambda: self._choose_language("en"))
        self.minimize_button = QPushButton("\u2013")
        self.minimize_button.setObjectName("LoginTopButton")
        self.minimize_button.setFixedSize(32, 32)
        self.minimize_button.setCursor(Qt.PointingHandCursor)
        self.minimize_button.setFocusPolicy(Qt.NoFocus)
        self.minimize_button.clicked.connect(self.showMinimized)
        self.close_button = QPushButton("\u2715")
        self.close_button.setObjectName("LoginTopButton")
        self.close_button.setFixedSize(32, 32)
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.setFocusPolicy(Qt.NoFocus)
        self.close_button.clicked.connect(self.reject)
        bar.addWidget(self.arabic_pill)
        bar.addWidget(self.english_pill)
        bar.addStretch(1)
        bar.addWidget(self.minimize_button)
        bar.addWidget(self.close_button)
        self.top_bar = top_bar
        self.top_bar.installEventFilter(self)
        body.addWidget(top_bar)

        rule = QFrame()
        rule.setObjectName("LoginRule")
        rule.setFixedHeight(1)
        body.addWidget(rule)

        hero = QFrame()
        hero.setObjectName("LoginHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(16, 12, 16, 12)
        hero_layout.setSpacing(12)
        avatar = QLabel("WE")
        avatar.setObjectName("LoginAvatar")
        avatar.setFixedSize(48, 48)
        avatar.setAlignment(Qt.AlignCenter)
        self.brand_avatar = avatar
        hero_text = QVBoxLayout()
        hero_text.setSpacing(2)
        brand = QLabel(APP_NAME)
        brand.setObjectName("LoginBrand")
        brand_hint = QLabel()
        brand_hint.setObjectName("LoginBrandHint")
        brand_hint.setWordWrap(True)
        hero_text.addWidget(brand)
        hero_text.addWidget(brand_hint)
        hero_layout.addWidget(avatar)
        hero_layout.addLayout(hero_text, 1)
        body.addWidget(hero)
        self.brand_hint = brand_hint
        self.hero = hero
        hero.installEventFilter(self)

        self.title = QLabel()
        self.title.setObjectName("LoginTitle")
        self.title.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        self.hint = QLabel()
        self.hint.setObjectName("LoginHint")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignLeading | Qt.AlignVCenter)
        body.addWidget(self.title)
        body.addWidget(self.hint)

        if self._first_run:
            self.display_label = QLabel()
            self.display_label.setObjectName("LoginFieldLabel")
            self.display_edit = QLineEdit()
            self.display_edit.setObjectName("LoginDisplay")
            self.display_edit.setMinimumHeight(44)
            body.addWidget(self.display_label)
            body.addWidget(self.display_edit)

        self.user_label = QLabel()
        self.user_label.setObjectName("LoginFieldLabel")
        self.user_edit = QLineEdit()
        self.user_edit.setObjectName("LoginUsername")
        self.user_edit.setMinimumHeight(44)
        body.addWidget(self.user_label)
        body.addWidget(self.user_edit)
        self.password_label = QLabel()
        self.password_label.setObjectName("LoginFieldLabel")
        self.pass_edit = QLineEdit()
        self.pass_edit.setObjectName("LoginPassword")
        self.pass_edit.setEchoMode(QLineEdit.Password)
        self.pass_edit.setMinimumHeight(44)
        password_row = QHBoxLayout()
        password_row.setSpacing(8)
        password_row.addWidget(self.pass_edit, 1)
        self.show_password_btn = QPushButton("إظهار")
        self.show_password_btn.setObjectName("LoginPasswordToggle")
        self.show_password_btn.setCheckable(True)
        self.show_password_btn.setFixedSize(62, 44)
        self.show_password_btn.setCursor(Qt.PointingHandCursor)
        self.show_password_btn.toggled.connect(self._toggle_password)
        password_row.addWidget(self.show_password_btn)
        body.addWidget(self.password_label)
        body.addLayout(password_row)

        if self._first_run:
            self.confirm_label = QLabel()
            self.confirm_label.setObjectName("LoginFieldLabel")
            self.confirm_edit = QLineEdit()
            self.confirm_edit.setObjectName("LoginConfirm")
            self.confirm_edit.setEchoMode(QLineEdit.Password)
            self.confirm_edit.setMinimumHeight(44)
            body.addWidget(self.confirm_label)
            body.addWidget(self.confirm_edit)

        self.submit_button = QPushButton()
        self.submit_button.setObjectName("LoginSubmit")
        self.submit_button.setProperty("kind", "primary")
        self.submit_button.setDefault(True)
        self.submit_button.setCursor(Qt.PointingHandCursor)
        self.submit_button.clicked.connect(self.try_login)
        body.addSpacing(4)
        body.addWidget(self.submit_button)

        footer = QLabel("WE Gaming — Developed by Hossam Eldenary")
        footer.setObjectName("LoginFooter")
        footer.setAlignment(Qt.AlignCenter)
        body.addSpacing(2)
        body.addWidget(footer)

        self.setTabOrder(self.arabic_pill, self.english_pill)
        first_field = self.display_edit if self._first_run else self.user_edit
        last_field = self.confirm_edit if self._first_run else self.show_password_btn
        self.setTabOrder(self.english_pill, first_field)
        self.setTabOrder(first_field, self.user_edit)
        self.setTabOrder(self.user_edit, self.pass_edit)
        self.setTabOrder(self.pass_edit, self.show_password_btn)
        self.setTabOrder(self.show_password_btn, last_field)
        self.setTabOrder(last_field, self.submit_button)
        if self._first_run:
            # enter in the password box still has the confirmation line to fill
            self.confirm_edit.returnPressed.connect(self.try_login)
        else:
            self.pass_edit.returnPressed.connect(self.try_login)
        saved_language = db.get_app_setting("ui_language", "ar")
        self._language = saved_language if saved_language in {"ar", "en"} else "ar"
        if self._first_run:
            self.setMinimumSize(400, 620)
            self.resize(450, 700)
        self._apply_language()
        _restore_saved_theme(db)
        self._apply_glass()
        self._refresh_brand_logo()
        # ترخيص أوفلاين مش صالح = البرنامج بيقفل قبل الدخول.
        try:
            from . import licensing

            licensing.guard_login(self)
        except Exception:
            pass

    def _refresh_brand_logo(self) -> None:
        """Show the logo picked inside the app on this screen too, not just the
        in-app brand mark."""
        try:
            path = str(self.db.get_app_setting("brand_logo_path", "") or "").strip()
        except Exception:
            path = ""
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            self.brand_avatar.setPixmap(QPixmap())
            self.brand_avatar.setText("WE")
            return
        self.brand_avatar.setText("")
        self.brand_avatar.setPixmap(
            pixmap.scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        icon = QIcon(path)
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)

    def _apply_glass(self) -> None:
        app = QApplication.instance()
        mode = str(app.property("themeMode") or "dark") if app is not None else "dark"
        glass = GLASS_LIGHT if mode == "light" else GLASS_DARK
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(64)
        shadow.setOffset(0, 12)
        shadow.setColor(QColor(*glass["glow"]))
        self.card.setGraphicsEffect(shadow)
        self.setStyleSheet(_glass_stylesheet(glass))

    def _choose_language(self, language: str) -> None:
        if language == self._language:
            return
        try:
            self.db.update_app_settings({"ui_language": language})
        except DatabaseError as exc:
            show_error(
                self,
                str(exc),
                "Language settings error" if language == "en" else "تعذر حفظ اللغة",
            )
            return
        self._language = language
        self._apply_language()

    def eventFilter(self, watched, event):
        if watched in (self.top_bar, self.hero):
            if (
                event.type() == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
            ):
                self._drag_offset = (
                    event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                )
                event.accept()
                return True
            if (
                event.type() == QEvent.MouseMove
                and self._drag_offset is not None
                and event.buttons() & Qt.LeftButton
            ):
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                event.accept()
                return True
            if event.type() == QEvent.MouseButtonRelease:
                self._drag_offset = None
        return super().eventFilter(watched, event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_brand_logo()
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        limit = int(area.height() * 0.94)
        if self.height() > limit:
            self.resize(self.width(), limit)
        self.move(area.center() - QPoint(self.width() // 2, self.height() // 2))

    def _apply_language(self) -> None:
        english = self._language == "en"
        self.arabic_pill.setProperty("active", "" if english else "true")
        self.english_pill.setProperty("active", "true" if english else "")
        for pill in (self.arabic_pill, self.english_pill):
            pill.style().unpolish(pill)
            pill.style().polish(pill)
        self.setLayoutDirection(
            Qt.LayoutDirection.LeftToRight
            if english
            else Qt.LayoutDirection.RightToLeft
        )
        if english:
            self.setWindowTitle(f"Sign in — {APP_NAME}")
            self.brand_hint.setText("Café & gaming centre management")
            self.title.setText("Create the manager account" if self._first_run else "Sign in")
            self.hint.setText(
                "This copy has no accounts yet. Pick the owner login — it is the only "
                "account that can see every setting."
                if self._first_run
                else "Enter your username and password to continue."
            )
            self.user_label.setText("Username")
            self.user_edit.setPlaceholderText("Enter username")
            self.password_label.setText("Password")
            self.pass_edit.setPlaceholderText("At least 4 characters")
            self.show_password_btn.setText("Hide" if self.show_password_btn.isChecked() else "Show")
            self.submit_button.setText("Create and enter" if self._first_run else "Sign in")
        else:
            self.setWindowTitle(f"تسجيل الدخول — {APP_NAME}")
            self.brand_hint.setText("نظام إدارة السنتر والكافيه")
            self.title.setText("إنشاء حساب المدير" if self._first_run else "تسجيل الدخول")
            self.hint.setText(
                "النسخة دي لسه مفيهاش أي حسابات. اختار بيانات دخول المالك — "
                "هو الوحيد اللي يشوف كل الإعدادات."
                if self._first_run
                else "أدخل اسم المستخدم وكلمة المرور للدخول إلى النظام."
            )
            self.user_label.setText("اسم المستخدم")
            self.user_edit.setPlaceholderText("اسم المستخدم")
            self.password_label.setText("كلمة المرور")
            self.pass_edit.setPlaceholderText("٤ حروف على الأقل")
            self.show_password_btn.setText("إخفاء" if self.show_password_btn.isChecked() else "إظهار")
            self.submit_button.setText("إنشاء ودخول" if self._first_run else "دخول")
        if self._first_run:
            if english:
                self.setWindowTitle(f"First run — {APP_NAME}")
                self.display_label.setText("Shop / manager name")
                self.display_edit.setPlaceholderText("Shown on the receipts")
                self.confirm_label.setText("Repeat password")
                self.confirm_edit.setPlaceholderText("Write the password again")
            else:
                self.setWindowTitle(f"أول تشغيل — {APP_NAME}")
                self.display_label.setText("اسم المكان أو المدير")
                self.display_edit.setPlaceholderText("هيظهر على الفواتير")
                self.confirm_label.setText("تأكيد كلمة المرور")
                self.confirm_edit.setPlaceholderText("اكتب كلمة المرور تاني")

    def _toggle_password(self, visible: bool) -> None:
        self.pass_edit.setEchoMode(QLineEdit.Normal if visible else QLineEdit.Password)
        if self._language == "en":
            self.show_password_btn.setText("Hide" if visible else "Show")
        else:
            self.show_password_btn.setText("إخفاء" if visible else "إظهار")

    def _is_first_run(self) -> bool:
        """True when this database has never been set up. Errors read as "no"."""
        try:
            return len(self.db.list_users()) == 0
        except Exception:
            return False

    def try_login(self) -> None:
        if self._first_run:
            self._create_owner()
            return
        try:
            self.user = self.db.authenticate(self.user_edit.text(), self.pass_edit.text())
            self.accept()
            try:
                from . import bookings

                bookings.attach_later()
            except Exception:
                pass
        except DatabaseError as extra:
            self._report(str(extra))

    def _create_owner(self) -> None:
        username = self.user_edit.text().strip()
        password = self.pass_edit.text()
        english = self._language == "en"
        if password != self.confirm_edit.text():
            self._report(
                "The two passwords do not match." if english else "كلمتا المرور غير متطابقتين."
            )
            return
        try:
            self.db.add_user(username, self.display_edit.text(), "owner", password)
        except (DatabaseError, ValueError) as extra:
            self._report(str(extra))
            return
        try:
            self.user = self.db.authenticate(username, password)
        except DatabaseError as extra:  # just created, so this is a real failure
            self._report(str(extra))
            return
        self._first_run = False
        self.accept()
        try:
            from . import bookings

            bookings.attach_later()
        except Exception:
            pass

    def _report(self, message: str) -> None:
        if self._language == "en":
            message = {
                "اسم المستخدم أو كلمة المرور غير صحيحة.": "Incorrect username or password.",
                "كلمة المرور يجب ألا تقل عن 4 أحرف.": "The password must be at least 4 characters.",
                "اكتب اسم المستخدم.": "Type a username.",
                "اسم المستخدم مستخدم بالفعل.": "That username is already taken.",
            }.get(message, message)
            show_error(self, message, "Sign-in failed")
        else:
            show_error(self, message, "فشل الدخول")


class WelcomeDialog(QDialog):
    def __init__(self, user: UserContext, parent=None) -> None:
        super().__init__(parent)
        display_name = user.display_name.strip() or user.username
        role_label = "حساب المالك" if user.role == "owner" else "حساب الموظف"
        self.setObjectName("WelcomeDialog")
        self.setWindowTitle(f"مرحباً بك — {APP_NAME}")
        self.setFixedSize(460, 300)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        card = QFrame()
        card.setObjectName("WelcomeCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 24, 26, 22)
        card_layout.setSpacing(14)

        badge = QLabel("تم تسجيل الدخول بنجاح")
        badge.setObjectName("WelcomeBadge")
        badge.setAlignment(Qt.AlignCenter)
        title = QLabel(f"أهلاً بيك، {display_name}")
        title.setObjectName("WelcomeTitle")
        title.setAlignment(Qt.AlignCenter)
        title.setWordWrap(True)
        message = QLabel(f"نتمنى لك يوماً موفقاً في {APP_NAME}.")
        message.setObjectName("WelcomeMessage")
        message.setAlignment(Qt.AlignCenter)
        message.setWordWrap(True)
        role = QLabel(role_label)
        role.setObjectName("WelcomeBadge")
        role.setAlignment(Qt.AlignCenter)
        continue_button = QPushButton("ابدأ الاستخدام")
        continue_button.setProperty("kind", "primary")
        continue_button.setMinimumHeight(44)
        continue_button.setDefault(True)
        continue_button.clicked.connect(self.accept)

        card_layout.addWidget(badge)
        card_layout.addWidget(title)
        card_layout.addWidget(message)
        card_layout.addWidget(role)
        card_layout.addStretch(1)
        card_layout.addWidget(continue_button)
        layout.addWidget(card)


_install_addons()
