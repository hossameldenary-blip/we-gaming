"""Premium, data-safe features layered onto the existing WE Gaming app."""

from __future__ import annotations

from . import theme_constants

from . import theme

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import urllib.request
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPointF, QPropertyAnimation, QSize, QTimer, Qt
from PySide6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QAbstractButton,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTextEdit,
    QTableView,
    QVBoxLayout,
    QWidget,
)

VERSION = "2.6.17"
RELEASE_DATE = "2026-12-13"
UPDATE_MANIFEST_URL = "https://we-play.we-gaming.workers.dev/desktop/latest.json"
UPDATE_INSTALLER_NAME = "WE-Gaming-2.6.17-Setup.exe"
DEFAULT_ACCENT = theme_constants.ACCENT
BACKUP_INTERVAL_DAYS = 7
_installed = False
_theme_wrapped = False
_db_hooked: set[int] = set()
_main_hooked: set[int] = set()
_active_db = None
_active_user = None
_active_window = None
_original_show_info = None
_original_show_error = None
_original_show_warning = None
_accent_color = DEFAULT_ACCENT
_PREMIUM_STYLE_MARKER = "/* WE Gaming premium accents */"
_BUTTON_FILTER = None
_button_filter_installed = False


def _read_setting(db, key: str, default: str = "") -> str:
    row = db._conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    return str(row[0]) if row is not None else default


def _write_settings(db, values: dict[str, str]) -> None:
    db._conn.executemany(
        "INSERT INTO app_settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [(str(key), str(value)) for key, value in values.items()],
    )
    db._conn.commit()


def _record_migration(db, name: str) -> None:
    db._conn.execute(
        "INSERT OR IGNORE INTO schema_migrations(name, applied_at) VALUES(?, ?)",
        (name, datetime.now().isoformat(timespec="seconds")),
    )


def _ensure_schema(db) -> None:
    connection = db._conn
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS customer_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                author_name TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS customer_note_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                note_id INTEGER,
                action TEXT NOT NULL,
                content TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                author_name TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(customer_id) REFERENCES customers(id) ON DELETE CASCADE
            )"""
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS activity_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                reference_type TEXT NOT NULL DEFAULT '',
                reference_id INTEGER,
                user_id INTEGER,
                username TEXT NOT NULL DEFAULT ''
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_events(created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_customer_notes_customer "
            "ON customer_notes(customer_id, updated_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_customer_note_history_customer "
            "ON customer_note_history(customer_id, changed_at DESC)"
        )

        stamp = datetime.now().isoformat(timespec="seconds")
        # Older sessions and deposits stored names as text; keep those rows intact
        # while making the existing names selectable as stable customer records.
        names = connection.execute(
            """SELECT customer_name FROM sessions
               WHERE trim(COALESCE(customer_name, '')) <> ''
               UNION
               SELECT customer_name FROM session_deposits
               WHERE trim(COALESCE(customer_name, '')) <> ''"""
        ).fetchall()
        connection.executemany(
            "INSERT OR IGNORE INTO customers(name, created_at, updated_at) VALUES(?, ?, ?)",
            [(str(row[0]).strip(), stamp, stamp) for row in names if str(row[0]).strip()],
        )
        _record_migration(db, "premium-1.1-customers-activity")
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _user_name(user=None) -> str:
    selected = user or _active_user
    if selected is None:
        return ""
    return str(getattr(selected, "display_name", "") or getattr(selected, "username", ""))


def _show_database_error(parent, message: str) -> None:
    from .theme import show_error

    target = parent or _active_window
    handler = show_error if target is not None else (_original_show_error or show_error)
    handler(target, "تعذّر تسجيل العملية في سجل النشاط.\n\n" + message)


def record_activity(
    db,
    category: str,
    description: str,
    reference_type: str = "",
    reference_id: int | None = None,
    user=None,
) -> None:
    try:
        db._conn.execute(
            """INSERT INTO activity_events(
                created_at, category, description, reference_type, reference_id,
                user_id, username
            ) VALUES(?, ?, ?, ?, ?, ?, ?)""",
            (
                datetime.now().isoformat(timespec="seconds"),
                category,
                description,
                reference_type,
                reference_id,
                getattr(user or _active_user, "id", None),
                _user_name(user),
            ),
        )
        db._conn.commit()
    except sqlite3.Error as exc:
        _show_database_error(None, f"{type(exc).__name__}: {exc}")


def _wrap_database_method(name: str, describe) -> None:
    from .db import Database

    original = getattr(Database, name, None)
    if original is None or getattr(original, "_premium_activity", False):
        return

    def wrapped(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        try:
            category, description, reference_type, reference_id = describe(
                self, args, kwargs, result
            )
            if description:
                record_activity(
                    self, category, description, reference_type, reference_id
                )
        except Exception as exc:
            _show_database_error(None, f"{type(exc).__name__}: {exc}")
        if name == "open_shift":
            # Mobile money rows parked as «مستني وردية» apply immediately.
            try:
                from . import remote_apply
                remote_apply.retry_waiting(self, None)
            except Exception as exc:  # noqa: BLE001 — must not block opening a shift
                try:
                    from . import sync_client
                    sync_client.log_debug(
                        self, "retry waiting operations after open_shift failed", exc
                    )
                except Exception:  # noqa: BLE001
                    pass
        return result

    wrapped._premium_activity = True
    wrapped._sessiontime = getattr(original, "_sessiontime", False)
    setattr(Database, name, wrapped)


def _install_database_hooks() -> None:
    from .db import Database

    if id(Database) in _db_hooked:
        return
    _db_hooked.add(id(Database))
    def describe_start(db, args, kwargs, row):
        device_id = int(args[0] if args else kwargs["device_id"])
        customer = str(
            args[3] if len(args) > 3 else kwargs.get("customer_name", "")
        ).strip()
        if customer:
            stamp = datetime.now().isoformat(timespec="seconds")
            db._conn.execute(
                "INSERT OR IGNORE INTO customers(name, created_at, updated_at) VALUES(?, ?, ?)",
                (customer, stamp, stamp),
            )
            db._conn.commit()
        device = db.get_device(device_id)
        return (
            "session",
            f"بدأت جلسة على {device['name']}",
            "session",
            int(row["id"]),
        )

    _wrap_database_method("start_session", describe_start)
    for method, verb in (("pause_session", "إيقاف مؤقت"), ("resume_session", "استئناف")):
        def describe_session_change(db, args, kwargs, row, action=verb):
            device_id = int(args[0] if args else kwargs["device_id"])
            session = db.get_open_session(device_id)
            device = db.get_device(device_id)
            return (
                "session",
                f"{action} جلسة الجهاز {device['name']}",
                "session",
                int(session["id"] if session is not None else row["id"]),
            )

        _wrap_database_method(method, describe_session_change)
    _wrap_database_method(
        "end_session",
        lambda db, args, kwargs, row: (
            "session",
            f"انتهت جلسة الجهاز {row['device_name_snapshot'] or row['device_id']}",
            "session",
            int(row["id"]),
        ),
    )
    _wrap_database_method(
        "add_user",
        lambda db, args, kwargs, result: (
            "user",
            f"تم إنشاء المستخدم {str(args[1] if len(args) > 1 else kwargs.get('display_name', ''))}",
            "user",
            int(result),
        ),
    )
    for method, category, label, reference_type in (
        ("complete_sale", "sale", "تم تسجيل عملية بيع", "sale"),
        ("add_product", "inventory", "تمت إضافة منتج", "product"),
        ("update_product", "inventory", "تم تعديل منتج", "product"),
        ("update_device", "device", "تم تعديل بيانات جهاز", "device"),
        ("set_device_maintenance", "device", "تم تحديث حالة صيانة جهاز", "device"),
        ("save_device_settings", "device", "تم حفظ إعدادات جهاز", "device"),
        ("set_device_active", "device", "تم تحديث إتاحة جهاز", "device"),
        ("delete_device", "device", "تم حذف أو أرشفة جهاز", "device"),
        ("add_session_deposit", "session", "تم تسجيل دفعة جلسة", "session_deposit"),
        ("add_device_tab_item", "order", "تمت إضافة طلب للجهاز", "device_tab_item"),
        ("remove_device_tab_item", "order", "تم حذف طلب من الجهاز", "device_tab_item"),
        ("edit_device_tab_item", "order", "تم تعديل طلب في الجهاز", "device_tab_item"),
        ("set_user_active", "user", "تم تحديث حالة مستخدم", "user"),
        ("delete_user", "user", "تم حذف أو أرشفة مستخدم", "user"),
        ("restore_user", "user", "تمت استعادة مستخدم", "user"),
        ("add_cash_movement", "cashbox", "تم تسجيل حركة خزنة", "cash_movement"),
        ("open_shift", "cashbox", "تم فتح وردية", "shift"),
        ("close_shift", "cashbox", "تم إغلاق وردية", "shift"),
        ("add_cafe_table", "management", "تمت إضافة ترابيزة", "table"),
    ):
        def describe(db, args, kwargs, result, c=category, text=label, ref=reference_type):
            reference = result["id"] if hasattr(result, "keys") and "id" in result.keys() else None
            if reference is None and isinstance(result, int):
                reference = result
            if reference is None and args and isinstance(args[0], int):
                reference = int(args[0])
            return c, text, ref, reference

        _wrap_database_method(method, describe)

    # ربط الأجهزة بالـ oplog (device_add / device_update / device_delete)
    try:
        from . import oplog

        oplog.install_device_hooks()
        oplog.install_cafe_hooks()
        oplog.install_customer_hook()
        oplog.install_settings_hooks()
    except Exception:
        pass


def customer_rows(db, search: str = "") -> list:
    needle = search.strip()
    if needle:
        return db._conn.execute(
            "SELECT id, name, created_at, updated_at FROM customers "
            "WHERE name LIKE ? ESCAPE '\\' ORDER BY name COLLATE NOCASE",
            ("%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",),
        ).fetchall()
    return db._conn.execute(
        "SELECT id, name, created_at, updated_at FROM customers ORDER BY name COLLATE NOCASE"
    ).fetchall()


def add_customer(db, name: str, user=None) -> int:
    name = name.strip()
    if not name:
        raise ValueError("اكتب اسم العميل.")
    stamp = datetime.now().isoformat(timespec="seconds")
    try:
        db._conn.execute(
            "INSERT INTO customers(name, created_at, updated_at) VALUES(?, ?, ?)",
            (name, stamp, stamp),
        )
        customer_id = int(db._conn.execute("SELECT last_insert_rowid()").fetchone()[0])
        db._conn.commit()
    except sqlite3.IntegrityError as exc:
        db._conn.rollback()
        raise ValueError("هذا العميل مسجل بالفعل.") from exc
    record_activity(db, "customer", f"تم تسجيل العميل {name}", "customer", customer_id, user)
    return customer_id


def customer_notes(db, customer_id: int) -> list:
    return db._conn.execute(
        "SELECT id, content, created_at, updated_at, author_name FROM customer_notes "
        "WHERE customer_id = ? ORDER BY updated_at DESC, id DESC",
        (int(customer_id),),
    ).fetchall()


def customer_note_history(db, customer_id: int) -> list:
    return db._conn.execute(
        "SELECT action, content, changed_at, author_name FROM customer_note_history "
        "WHERE customer_id = ? ORDER BY changed_at DESC, id DESC LIMIT 100",
        (int(customer_id),),
    ).fetchall()


def save_customer_note(db, customer_id: int, content: str, user=None, note_id=None) -> int:
    content = content.strip()
    if not content:
        raise ValueError("الملاحظة لا يمكن أن تكون فارغة.")
    author = _user_name(user)
    stamp = datetime.now().isoformat(timespec="seconds")
    connection = db._conn
    connection.execute("BEGIN IMMEDIATE")
    try:
        customer = connection.execute(
            "SELECT name FROM customers WHERE id = ?", (int(customer_id),)
        ).fetchone()
        if customer is None:
            raise ValueError("العميل المطلوب لم يعد موجودًا.")
        if note_id is None:
            cursor = connection.execute(
                "INSERT INTO customer_notes(customer_id, content, created_at, updated_at, author_name) "
                "VALUES(?, ?, ?, ?, ?)",
                (int(customer_id), content, stamp, stamp, author),
            )
            note_id = int(cursor.lastrowid)
            action = "إضافة"
        else:
            old = connection.execute(
                "SELECT content FROM customer_notes WHERE id = ? AND customer_id = ?",
                (int(note_id), int(customer_id)),
            ).fetchone()
            if old is None:
                raise ValueError("الملاحظة المطلوبة لم تعد موجودة.")
            action = "تعديل"
            connection.execute(
                "UPDATE customer_notes SET content = ?, updated_at = ?, author_name = ? "
                "WHERE id = ? AND customer_id = ?",
                (content, stamp, author, int(note_id), int(customer_id)),
            )
            connection.execute(
                "INSERT INTO customer_note_history(customer_id, note_id, action, content, changed_at, author_name) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                (int(customer_id), int(note_id), "قبل التعديل", old["content"], stamp, author),
            )
        connection.execute(
            "INSERT INTO customer_note_history(customer_id, note_id, action, content, changed_at, author_name) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (int(customer_id), int(note_id), action, content, stamp, author),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    verb = "إضافة" if action == "إضافة" else "تعديل"
    record_activity(
        db, "customer_note", f"تمت {verb} ملاحظة للعميل {customer['name']}",
        "customer", int(customer_id), user
    )
    return int(note_id)


def delete_customer_note(db, customer_id: int, note_id: int, user=None) -> None:
    connection = db._conn
    stamp = datetime.now().isoformat(timespec="seconds")
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute(
            "SELECT content FROM customer_notes WHERE id = ? AND customer_id = ?",
            (int(note_id), int(customer_id)),
        ).fetchone()
        if row is None:
            raise ValueError("الملاحظة المطلوبة لم تعد موجودة.")
        connection.execute(
            "INSERT INTO customer_note_history(customer_id, note_id, action, content, changed_at, author_name) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (int(customer_id), int(note_id), "حذف", row["content"], stamp, _user_name(user)),
        )
        connection.execute(
            "DELETE FROM customer_notes WHERE id = ? AND customer_id = ?",
            (int(note_id), int(customer_id)),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    customer = connection.execute(
        "SELECT name FROM customers WHERE id = ?", (int(customer_id),)
    ).fetchone()
    customer_name = str(customer["name"]) if customer else str(customer_id)
    record_activity(
        db, "customer_note", f"تم حذف ملاحظة للعميل {customer_name}",
        "customer", int(customer_id), user
    )


def backup_folder(db) -> Path:
    row = db._conn.execute("PRAGMA database_list").fetchone()
    if row is None or not row[2]:
        raise RuntimeError("مسار قاعدة البيانات غير متاح.")
    folder = Path(row[2]).parent / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def create_backup(db, user=None) -> Path:
    folder = backup_folder(db)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target_path = folder / f"hossgaming-{stamp}.db"
    source = db._conn
    destination = sqlite3.connect(str(target_path), timeout=30)
    try:
        source.backup(destination)
        check = destination.execute("PRAGMA integrity_check").fetchone()
        if check is None or check[0] != "ok":
            raise RuntimeError(f"فشل فحص سلامة النسخة: {check[0] if check else 'نتيجة فارغة'}")
        _write_settings(
            db,
            {
                "premium_last_backup_path": str(target_path),
                "premium_last_backup_at": datetime.now().isoformat(timespec="seconds"),
            },
        )
        destination.close()
    except Exception:
        try:
            destination.close()
        except sqlite3.Error:
            pass
        try:
            target_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    has_activity_log = db._conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'activity_events'"
    ).fetchone()
    if has_activity_log:
        record_activity(
            db, "backup", "تم إنشاء نسخة احتياطية والتحقق من سلامتها",
            "backup", None, user
        )
    return target_path


def verify_backup(path: Path) -> tuple[bool, str]:
    if not path.is_file():
        return False, "ملف النسخة الاحتياطية غير موجود."
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            row = connection.execute("PRAGMA integrity_check").fetchone()
            if row is None or row[0] != "ok":
                return False, str(row[0] if row else "نتيجة فحص فارغة")
            return True, "قاعدة البيانات سليمة."
        finally:
            connection.close()
    except sqlite3.Error as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _daily_summary(db) -> dict:
    today = date.today()
    today_key = today.isoformat()
    previous_key = (today - timedelta(days=1)).isoformat()
    current_stats = db.dashboard_stats()
    previous_sessions = db.list_ended_sessions_on(previous_key)
    previous_sales = db.list_sales_on(previous_key)
    from .money import dec, money_float
    previous_revenue = money_float(
        sum((dec(row["charge"] or 0) for row in previous_sessions), Decimal("0"))
        + sum((dec(row["total"] or 0) for row in previous_sales), Decimal("0"))
    )
    revenue = money_float(
        dec(current_stats["today_session_revenue"])
        + dec(current_stats["today_product_revenue"])
    )
    completed = db.list_ended_sessions_on(today_key)
    total_seconds = sum(int(row["accumulated_seconds"] or 0) for row in completed)
    frequency = {}
    for session in completed:
        name = str(session["device_name"])
        frequency[name] = frequency.get(name, 0) + 1
    from .db import elapsed_seconds

    for session in db.list_open_sessions():
        started = str(session["started_at"] or "")
        try:
            is_today = datetime.fromisoformat(started).date() == today
        except ValueError:
            is_today = False
        if not is_today:
            continue
        total_seconds += elapsed_seconds(session)
        device = db.get_device(int(session["device_id"]))
        name = str(device["name"])
        frequency[name] = frequency.get(name, 0) + 1
    most_used = min(frequency, key=lambda item: (-frequency[item], item)) if frequency else "—"
    return {
        "revenue": revenue,
        "previous_revenue": previous_revenue,
        "completed": len(completed),
        "active": int(current_stats["active_sessions"]),
        "seconds": total_seconds,
        "most_used": most_used,
    }


class _Toast(QFrame):
    def __init__(self, parent, title: str, message: str, kind: str) -> None:
        super().__init__(parent)
        self.setObjectName("PremiumToast")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(
            "QFrame#PremiumToast { background:#1A1F35; border:1px solid "
            f"{_accent_color if kind == 'info' else {'success':'#22C55E','warning':'#F59E0B','error':'#EF4444'}.get(kind, _accent_color)};"
            " border-radius:14px; } QLabel { background:transparent; color:#F8FAFC; font-size:13px; }"
            " QPushButton { min-width:28px; max-width:28px; min-height:28px; max-height:28px;"
            " padding:0; border-radius:8px; }"
        )
        self.setMinimumWidth(280)
        self.setMaximumWidth(420)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 12, 12, 12)
        body = QVBoxLayout()
        heading = QLabel(title)
        heading.setStyleSheet("font-size:15px;font-weight:700;")
        detail = QLabel(message)
        detail.setWordWrap(True)
        detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(heading)
        body.addWidget(detail)
        close = QPushButton("×")
        close.setToolTip("إغلاق الإشعار")
        close.clicked.connect(self.close)
        row.addLayout(body, 1)
        row.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        if _motion_on():
            self._opacity = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(self._opacity)
            self._fade = QPropertyAnimation(self._opacity, b"opacity", self)
            self._fade.setDuration(160)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        QTimer.singleShot(5000, self.close)
        self.adjustSize()
        self.move(max(10, parent.width() - self.width() - 24), 64)
        self.show()
        self.raise_()

    def closeEvent(self, event) -> None:
        parent = self.parentWidget()
        if parent is not None:
            parent._premium_toasts = [
                toast for toast in getattr(parent, "_premium_toasts", [])
                if toast is not self
            ]
            _reflow_toasts(parent)
        super().closeEvent(event)


def _reflow_toasts(window) -> None:
    visible = []
    for toast in getattr(window, "_premium_toasts", []):
        try:
            if toast.isVisible():
                visible.append(toast)
        except RuntimeError:
            continue
    window._premium_toasts = visible
    for index, toast in enumerate(visible):
        toast.move(
            max(10, window.width() - toast.width() - 24),
            64 + index * (toast.height() + 10),
        )


def _toast(parent, title: str, message: str, kind: str) -> None:
    if QApplication.instance() is None or parent is None:
        return
    window = parent.window()
    if not window.isVisible():
        return
    toast = _Toast(window, title, message, kind)
    if not hasattr(window, "_premium_toasts"):
        window._premium_toasts = []
    window._premium_toasts.append(toast)
    _reflow_toasts(window)


def _motion_on() -> bool:
    """زرار «تفعيل الحركة» في شاشة الإعدادات — مفيش حركة وهو مطفي.

    من غير الطبقة دي (بناء قديم أو فحص ما حملش ``motion``) الحركة شغّالة زي
    ما كانت، فمافيش سلوك بيتغير لو المفتاح مش موجود.
    """
    module = sys.modules.get("hossgaming.motion")
    return True if module is None else bool(module.enabled())


class _HoverFeedback(QObject):
    def __init__(self, widget: QWidget, accent: str) -> None:
        super().__init__(widget)
        self.widget = widget
        effect = QGraphicsDropShadowEffect(widget)
        effect.setOffset(0, 3)
        effect.setBlurRadius(7)
        is_card = widget.objectName() == "GamingDeviceCard"
        color = QColor("#22d3ee" if is_card else accent)
        color.setAlpha(58 if is_card else 48)
        effect.setColor(color)
        if is_card:
            effect.setBlurRadius(11)
            effect.setOffset(0, 4)
        widget.setGraphicsEffect(effect)
        self.blur_animation = QPropertyAnimation(effect, b"blurRadius", self)
        self.blur_animation.setDuration(160)
        self.offset_animation = QPropertyAnimation(effect, b"yOffset", self)
        self.offset_animation.setDuration(160)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.Enter, QEvent.Type.Leave):
            if not _motion_on():
                return False
            effect = self.widget.graphicsEffect()
            if isinstance(effect, QGraphicsDropShadowEffect):
                hovered = event.type() == QEvent.Type.Enter
                self.blur_animation.stop()
                self.blur_animation.setStartValue(effect.blurRadius())
                self.blur_animation.setEndValue(18 if hovered else 7)
                self.offset_animation.stop()
                self.offset_animation.setStartValue(effect.yOffset())
                self.offset_animation.setEndValue(1 if hovered else 3)
                self.blur_animation.start()
                self.offset_animation.start()
        return False


def _install_hover_feedback(window: QWidget) -> None:
    for widget in window.findChildren(QFrame):
        if widget.objectName() not in {
            "Card", "DeviceCard", "StatCard", "LiveRow", "GamingDeviceCard"
        } or widget.graphicsEffect() is not None:
            continue
        feedback = _HoverFeedback(widget, _accent_color)
        widget._premium_hover_feedback = feedback


def _feedback_target(widget: QWidget) -> bool:
    if isinstance(widget, QFrame) and hasattr(widget, "_premium_hover_feedback"):
        return True
    if isinstance(widget, QAbstractButton):
        ancestor = widget.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, QTableView):
                return False
            ancestor = ancestor.parentWidget()
        return widget.objectName() not in {
            "GlassCaptionButton", "GlassCloseButton", "LoginLangPill",
            "LoginPasswordToggle", "LoginSubmit", "LoginTopButton",
        }
    return (
        isinstance(widget, QLabel)
        and widget.cursor().shape() == Qt.CursorShape.PointingHandCursor
    )


def _animate_hover(widget: QWidget, event: QEvent) -> None:
    if not widget.isEnabled() or not _feedback_target(widget):
        return
    feedback = getattr(widget, "_premium_hover_feedback", None)
    if feedback is None:
        if widget.graphicsEffect() is not None:
            return
        feedback = _HoverFeedback(widget, _accent_color)
        widget._premium_hover_feedback = feedback
    feedback.eventFilter(widget, event)


def _premium_stylesheet(accent: str) -> str:
    color = QColor(accent)
    hover = color.lighter(118).name()
    deep = color.darker(155).name()
    positive = theme_constants.SUCCESS
    positive_hover = "#16A34A"
    positive_pressed = "#15803D"
    danger = theme_constants.DANGER
    danger_hover = "#DC2626"
    danger_pressed = "#B91C1C"
    info = theme_constants.ACCENT
    info_hover = "#7D6FF0"
    neutral = theme_constants.CARD
    neutral_hover = "#232946"
    return (
        _PREMIUM_STYLE_MARKER
        + f"""
QPushButton {{
    background-color: {neutral};
    color: #e7edf7;
    border: 1px solid #30405a;
    border-radius: 10px;
    padding: 6px 13px;
    min-height: 34px;
    font-size: 13px;
    font-weight: 650;
}}
QPushButton:hover {{
    background-color: {neutral_hover};
    border-color: #50627d;
}}
QPushButton:pressed {{
    background-color: #10192a;
    border-color: #71819a;
    padding-top: 7px;
}}
QPushButton:disabled {{
    color: #768398;
    background-color: #111a29;
    border-color: #263248;
}}
QPushButton[premiumRole="positive"], QPushButton[kind="success"] {{
    color: #ffffff;
    background-color: {positive};
    border-color: #35a878;
}}
QPushButton[premiumRole="positive"]:hover, QPushButton[kind="success"]:hover {{
    background-color: {positive_hover};
    border-color: #4bc28d;
}}
QPushButton[premiumRole="positive"]:pressed, QPushButton[kind="success"]:pressed {{
    background-color: {positive_pressed};
}}
QPushButton[premiumRole="danger"], QPushButton[kind="danger"] {{
    color: #ffffff;
    background-color: {danger};
    border-color: #d2606c;
}}
QPushButton[premiumRole="danger"]:hover, QPushButton[kind="danger"]:hover {{
    background-color: {danger_hover};
    border-color: #e57983;
}}
QPushButton[premiumRole="danger"]:pressed, QPushButton[kind="danger"]:pressed {{
    background-color: {danger_pressed};
}}
QPushButton[premiumRole="info"] {{
    color: #ffffff;
    background-color: {info};
    border-color: #527bd0;
}}
QPushButton[premiumRole="info"]:hover {{
    background-color: {info_hover};
    border-color: #7596e2;
}}
QPushButton[kind="warning"] {{
    color: #fff8e7;
    background-color: #76551e;
    border-color: #a77a2b;
}}
QPushButton[kind="warning"]:hover {{
    background-color: #896322;
    border-color: #c49337;
}}
QPushButton[kind="ghost"] {{
    background-color: transparent;
    border-color: #394a64;
}}
QPushButton[kind="ghost"]:hover {{
    background-color: #17243a;
    border-color: #61728b;
}}
QPushButton[premiumRole]:disabled {{
    color: #768398;
    background-color: #111a29;
    border-color: #263248;
}}
QToolButton {{
    background-color: transparent;
    color: #cbd5e1;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 4px;
}}
QToolButton:hover {{
    color: #ffffff;
    background-color: #1a2a3c;
    border-color: #426d69;
}}
QToolButton:pressed {{
    color: #d1fae5;
    background-color: #102b28;
    border-color: #35a878;
}}
QToolButton:disabled {{
    color: #657187;
    background-color: transparent;
    border-color: transparent;
}}
QTabBar::tab {{
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:hover {{
    color: #f8fafc;
    background-color: #17243a;
    border-color: #3c5a70;
}}
QTabBar::tab:selected {{
    border-bottom: 2px solid {accent};
}}
QMenu {{
    background-color: #111a29;
    color: #e7edf7;
    border: 1px solid #30445e;
    border-radius: 10px;
    padding: 5px;
}}
QMenu::item {{
    padding: 7px 22px;
    border-radius: 6px;
}}
QMenu::item:selected {{
    color: #ffffff;
    background-color: #21364a;
}}
QMenu::item:disabled {{
    color: #69758a;
}}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover,
QDateEdit:hover, QTextEdit:hover, QPlainTextEdit:hover {{
    border-color: #496879;
}}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QDoubleSpinBox:disabled, QDateEdit:disabled, QTextEdit:disabled,
QPlainTextEdit:disabled {{
    color: #768398;
    border-color: #263248;
}}
QCheckBox:hover, QRadioButton:hover {{
    color: #e7fff3;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: #4bc28d;
}}
QScrollBar::handle:hover {{
    background-color: #4a6680;
}}
QTableView::item:hover {{
    background-color: #1a2940;
}}
QLabel[interactive="true"]:hover {{
    color: #d1fae5;
}}
QFrame[clickable="true"]:hover {{
    border-color: #426d69;
}}
QPushButton[nav="true"] {{
    background-color: transparent;
    border-color: transparent;
    border-radius: 11px;
    padding: 0 12px;
    min-height: 42px;
}}
QPushButton[nav="true"]:hover {{
    background-color: #111d31;
    border-color: #2b3a54;
}}
QPushButton[nav="true"]:checked, QPushButton[nav="true"][active="true"] {{
    background-color: {deep};
    border-color: {accent};
}}
QPushButton[nav="true"]:checked:hover {{
    background-color: {color.darker(138).name()};
    border-color: {hover};
}}
QLineEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus,
QTextEdit:focus, QDateEdit:focus {{ border-color: {accent}; }}
QLabel#ClockLabel, QLabel#TopChip {{ color: {hover}; }}
QLabel#TopChip {{ border-color: {accent}; background-color: {deep}; }}
QFrame#BrandMark {{ border-color: {accent}; }}
/* كروت الأوضة: الشكل كله في hossgaming.roomui (CARD_QSS). هنا بنسيب غير
   ظل الـ hover بس (تحت، في _HoverFeedback) عشان ما يزاحمش تصميم الكارت. */
QPushButton#PremiumToolbarButton {{
    min-width: 36px;
    max-width: 36px;
    min-height: 34px;
    max-height: 34px;
    padding: 0;
    border-radius: 10px;
    border-color: transparent;
    background-color: transparent;
}}
QPushButton#PremiumToolbarButton:hover {{
    background-color: {deep};
    border-color: {accent};
}}
QPushButton#PremiumToolbarButton:pressed {{
    background-color: {color.darker(175).name()};
}}
QPushButton#PremiumToolbarButton:disabled {{
    background-color: transparent;
    border-color: transparent;
}}
"""
    )


def _button_role(button: QPushButton) -> str:
    text = " ".join(button.text().split()).casefold()
    if "إيقاف مؤقت" in text or "ايقاف مؤقت" in text:
        return ""
    danger_terms = ("حذف", "مسح", "إلغاء", "الغاء", "إيقاف", "ايقاف", "إنهاء", "انهاء")
    positive_terms = (
        "إضافة", "اضافة", "حفظ", "تأكيد", "تاكيد", "موافق", "بدء", "دخول",
        "إتمام", "اتمام", "استئناف", "تفعيل", "فتح وردية", "استلام",
    )
    info_terms = ("تعديل", "تفاصيل", "عرض", "تحديث", "طباعة", "بحث", "تقرير")
    if any(term in text for term in danger_terms):
        return "danger"
    if any(term in text for term in positive_terms):
        return "positive"
    if any(term in text for term in info_terms):
        return "info"
    kind = str(button.property("kind") or "")
    return {
        "success": "positive",
        "danger": "danger",
        "primary": "info",
    }.get(kind, "")


def _style_button_roles(root: QWidget) -> None:
    buttons = [root] if isinstance(root, QPushButton) else []
    buttons.extend(root.findChildren(QPushButton))
    for button in buttons:
        if button.objectName() in {
            "GlassCaptionButton", "GlassCloseButton", "LoginLangPill",
            "LoginPasswordToggle", "LoginSubmit", "LoginTopButton",
            "PremiumToolbarButton",
        }:
            continue
        role = _button_role(button)
        if role and button.property("premiumRole") != role:
            button.setProperty("premiumRole", role)
            button.style().unpolish(button)
            button.style().polish(button)
            button.update()


class _ButtonStyleFilter(QObject):
    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QPushButton):
            _style_button_roles(watched)
        elif (
            event.type() == QEvent.Type.DynamicPropertyChange
            and isinstance(watched, QPushButton)
        ):
            _style_button_roles(watched)
        elif (
            event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
            and watched.isWindow()
        ):
            QTimer.singleShot(0, lambda widget=watched: _style_button_roles(widget))
        elif event.type() in (QEvent.Type.Enter, QEvent.Type.Leave) and isinstance(
            watched, QWidget
        ):
            _animate_hover(watched, event)
        return False


def _harden_sound_filter() -> None:
    """الفلتر العام اللي في ``sounds`` بيتنادى على أي هدف، مش ودجت بس.

    ``QSpacerItem`` وبقية عناصر الـ layout بياخدوا أحداث من QApplication،
    والفلتر بيقول ``watched.property("soundInteractive")`` من غير أي تحقق —
    يعني ``AttributeError`` جوه حلقة الأحداث، والباقي اللي بعده في السلسلة
    بيوقف. أي حركة إضافية (تلاشٍ/انزلاق) بتزود عدد الأحداث، فالمسار ده بقى
    يتلمس فعلاً. بنحوّل أي هدف مش ودجت لـ ``False`` على طول.
    """
    sounds = sys.modules.get("hossgaming.sounds")
    cls = getattr(sounds, "UiSoundManager", None)
    if cls is None or getattr(cls.eventFilter, "__premium_guard__", False):
        return
    original = cls.eventFilter

    def eventFilter(self, watched, event) -> bool:
        if not isinstance(watched, QWidget):
            return False
        try:
            return original(self, watched, event)
        except Exception as exc:  # pragma: no cover — لا نكسر الأحداث أبداً
            print(f"[premium] sound filter: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
            return False

    eventFilter.__premium_guard__ = True
    cls.eventFilter = eventFilter


def _install_button_role_filter() -> None:
    global _BUTTON_FILTER, _button_filter_installed
    app = QApplication.instance()
    if app is None:
        return
    if _BUTTON_FILTER is None:
        _BUTTON_FILTER = _ButtonStyleFilter(app)
    if not _button_filter_installed:
        app.installEventFilter(_BUTTON_FILTER)
        _button_filter_installed = True
    for widget in app.topLevelWidgets():
        _style_button_roles(widget)


def _toolbar_icon(kind: str, color: str | None = None, size: int = 20) -> QIcon:
    stroke = color or "#c4b5fd"
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(stroke), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    center = size / 2
    if kind == "search":
        painter.drawEllipse(2.5, 2.5, 11, 11)
        painter.drawLine(12, 12, size - 2, size - 2)
    elif kind == "favorites":
        painter.drawPolygon(
            [
                QPointF(center, 1.5),
                QPointF(size * 0.62, size * 0.36),
                QPointF(size - 1.5, size * 0.39),
                QPointF(size * 0.70, size * 0.61),
                QPointF(size * 0.80, size - 1.5),
                QPointF(center, size * 0.74),
                QPointF(size * 0.20, size - 1.5),
                QPointF(size * 0.30, size * 0.61),
                QPointF(1.5, size * 0.39),
                QPointF(size * 0.38, size * 0.36),
            ]
        )
    elif kind == "activity":
        painter.drawLine(1.5, center, size * 0.30, center)
        painter.drawLine(size * 0.30, center, size * 0.43, size * 0.28)
        painter.drawLine(size * 0.43, size * 0.28, size * 0.58, size * 0.72)
        painter.drawLine(size * 0.58, size * 0.72, size * 0.72, center)
        painter.drawLine(size * 0.72, center, size - 1.5, center)
    elif kind == "accent":
        painter.drawEllipse(2, 2, size - 4, size - 4)
        painter.drawEllipse(size * 0.27, size * 0.24, 2.3, 2.3)
        painter.drawEllipse(size * 0.57, size * 0.20, 2.3, 2.3)
        painter.drawEllipse(size * 0.65, size * 0.50, 2.3, 2.3)
        painter.drawEllipse(size * 0.31, size * 0.62, 2.3, 2.3)
    elif kind == "backup":
        painter.drawArc(2, 5, size - 4, size - 5, 25 * 16, 250 * 16)
        painter.drawLine(5, 3, 2.5, 5.5)
        painter.drawLine(5, 3, 7.5, 5.5)
        painter.drawLine(center, size * 0.42, center, size - 2)
        painter.drawLine(center, size - 2, size * 0.32, size * 0.70)
        painter.drawLine(center, size - 2, size * 0.68, size * 0.70)
    elif kind == "verify":
        painter.drawEllipse(2, 2, size - 4, size - 4)
        painter.drawLine(size * 0.28, center, size * 0.44, size * 0.66)
        painter.drawLine(size * 0.44, size * 0.66, size * 0.74, size * 0.34)
    elif kind == "whats_new":
        painter.drawEllipse(2, 2, size - 4, size - 4)
        painter.drawLine(center, size * 0.42, center, size * 0.70)
        painter.drawPoint(QPointF(center, size * 0.27))
    painter.end()
    return QIcon(pixmap)


def apply_accent(accent: str, db=None, persist: bool = False) -> None:
    global _accent_color
    color = QColor(accent)
    if not color.isValid():
        raise ValueError("لون التمييز غير صالح.")
    _accent_color = color.name()
    app = QApplication.instance()
    if app is not None:
        stylesheet = app.styleSheet()
        if _PREMIUM_STYLE_MARKER in stylesheet:
            stylesheet = stylesheet.split(_PREMIUM_STYLE_MARKER, 1)[0].rstrip()
        app.setStyleSheet(stylesheet + "\n" + _premium_stylesheet(_accent_color))
    login = sys.modules.get("hossgaming.login")
    for key in ("GLASS_DARK", "GLASS_LIGHT"):
        palette = getattr(login, key, None) if login else None
        if isinstance(palette, dict):
            palette["accent"] = _accent_color
            palette["primary_a"] = _accent_color
            palette["primary_b"] = color.darker(135).name()
            palette["hero_a"] = _accent_color
            palette["hero_b"] = color.darker(155).name()
    glass = sys.modules.get("hossgaming.glass")
    for key in ("GLASS_DARK", "GLASS_LIGHT"):
        palette = getattr(glass, key, None) if glass else None
        if isinstance(palette, dict):
            palette["edge"] = _accent_color
            palette["rule"] = _accent_color
            palette["glow"] = (color.red(), color.green(), color.blue(), 72)
    if persist and db is not None:
        _write_settings(db, {"premium_accent": _accent_color})


def _wrap_theme_notifications() -> None:
    global _theme_wrapped, _original_show_info, _original_show_error
    global _original_show_warning
    from . import theme

    current_info = theme.show_info
    current_error = theme.show_error
    current_warning = getattr(theme, "show_warning", None)
    if not getattr(current_info, "_premium_notification", False):
        _original_show_info = current_info
    if not getattr(current_error, "_premium_notification", False):
        _original_show_error = current_error
    if not getattr(current_warning, "_premium_notification", False):
        _original_show_warning = current_warning
    fallback_info = _original_show_info
    fallback_error = _original_show_error
    fallback_warning = _original_show_warning

    def show_info(parent, message, title="تم"):
        target = parent or _active_window
        if target is not None:
            _toast(target, str(title), str(message), "success")
        else:
            fallback_info(parent, message, title)

    def show_error(parent, message, title="خطأ"):
        target = parent or _active_window
        if target is not None:
            _toast(target, str(title), str(message), "error")
        else:
            fallback_error(parent, message, title)

    def show_warning(parent, message, title="تنبيه"):
        target = parent or _active_window
        if target is not None:
            _toast(target, str(title), str(message), "warning")
        elif fallback_warning is not None:
            fallback_warning(parent, message, title)
        else:
            fallback_info(parent, message, title)

    show_info._premium_notification = True
    show_error._premium_notification = True
    show_warning._premium_notification = True
    theme.show_info = show_info
    theme.show_error = show_error
    theme.show_warning = show_warning
    _theme_wrapped = True


class ActivityDialog(QDialog):
    QR_FILTER = "qr"

    def __init__(self, db, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("النشاط اليومي")
        self.resize(650, 540)
        layout = QVBoxLayout(self)
        title = QLabel("سجل النشاط")
        title.setObjectName("PageTitle")
        self.subtitle = QLabel("")
        self.subtitle.setObjectName("PageHint")
        self.filter_box = QComboBox()
        self.filter_box.addItem("كل عمليات اليوم", "")
        self.filter_box.addItem("الطلبات بالكود (QR)", self.QR_FILTER)
        self.filter_box.currentIndexChanged.connect(lambda *_: self.refresh())
        picker = QHBoxLayout()
        picker.addWidget(self.filter_box)
        picker.addStretch(1)
        self.events = QListWidget()
        close = QPushButton("إغلاق")
        close.clicked.connect(self.accept)
        layout.addWidget(title)
        layout.addWidget(self.subtitle)
        layout.addLayout(picker)
        layout.addWidget(self.events, 1)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignLeft)
        self.refresh()

    def refresh(self) -> None:
        today = date.today().isoformat()
        only_qr = self.filter_box.currentData() == self.QR_FILTER
        # «qr*» تغطي كل categories اللي بكتبها طبقات الكود (order/print/session/…)
        sql = ("SELECT created_at, category, description, username FROM activity_events "
               "WHERE substr(created_at, 1, 10) = ?")
        if only_qr:
            sql += " AND category GLOB 'qr*'"
        rows = self.db._conn.execute(
            sql + " ORDER BY created_at DESC, id DESC LIMIT 300", (today,)
        ).fetchall()
        self.events.clear()
        scope = "عملية بالكود" if only_qr else "عملية"
        self.subtitle.setText(f"{len(rows)} {scope} مسجلة اليوم")
        for row in rows:
            time = str(row["created_at"])[11:19]
            user = f" — {row['username']}" if row["username"] else ""
            self.events.addItem(QListWidgetItem(f"{time}  ·  {row['description']}{user}"))


class CustomerManagerDialog(QDialog):
    def __init__(self, db, user=None, parent=None, selected_customer_id=None) -> None:
        super().__init__(parent)
        self.db = db
        self.user = user or _active_user
        self._selected_note_id: int | None = None
        self.setWindowTitle("العملاء والملاحظات")
        self.resize(850, 560)
        root = QVBoxLayout(self)
        header = QLabel("العملاء")
        header.setObjectName("PageTitle")
        root.addWidget(header)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        self.search = QLineEdit()
        self.search.setPlaceholderText("ابحث عن عميل...")
        self.names = QListWidget()
        add_row = QHBoxLayout()
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("اسم عميل جديد")
        add = QPushButton("إضافة")
        add.setProperty("kind", "primary")
        add_row.addWidget(self.name_input, 1)
        add_row.addWidget(add)
        left_layout.addWidget(self.search)
        left_layout.addWidget(self.names, 1)
        left_layout.addLayout(add_row)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        self.customer_title = QLabel("اختر عميلاً")
        self.customer_title.setObjectName("SectionTitle")
        self.notes = QListWidget()
        note_row = QHBoxLayout()
        self.note_input = QTextEdit()
        self.note_input.setPlaceholderText("أضف ملاحظة جديدة أو اختر ملاحظة لتعديلها")
        save_note = QPushButton("حفظ الملاحظة")
        save_note.setProperty("kind", "primary")
        delete_note = QPushButton("حذف الملاحظة")
        delete_note.setProperty("kind", "danger")
        note_row.addWidget(save_note)
        note_row.addWidget(delete_note)
        history_button = QPushButton("سجل الملاحظات")
        right_layout.addWidget(self.customer_title)
        right_layout.addWidget(self.notes, 1)
        right_layout.addWidget(self.note_input, 1)
        right_layout.addLayout(note_row)
        right_layout.addWidget(history_button)
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        buttons.accepted.connect(self.accept)
        root.addWidget(buttons)
        self.search.textChanged.connect(self.refresh_customers)
        self.names.currentItemChanged.connect(self._select_customer)
        self.notes.currentItemChanged.connect(self._select_note)
        add.clicked.connect(self._add_customer)
        self.name_input.returnPressed.connect(self._add_customer)
        save_note.clicked.connect(self._save_note)
        delete_note.clicked.connect(self._delete_note)
        history_button.clicked.connect(self._show_history)
        self.refresh_customers()
        if selected_customer_id is not None:
            for index in range(self.names.count()):
                item = self.names.item(index)
                if item.data(Qt.ItemDataRole.UserRole) == int(selected_customer_id):
                    self.names.setCurrentItem(item)
                    break

    def refresh_customers(self) -> None:
        selected = self._customer_id()
        self.names.clear()
        for row in customer_rows(self.db, self.search.text()):
            item = QListWidgetItem(str(row["name"]))
            item.setData(Qt.ItemDataRole.UserRole, int(row["id"]))
            self.names.addItem(item)
            if int(row["id"]) == selected:
                self.names.setCurrentItem(item)
        if self.names.count() and self.names.currentItem() is None:
            self.names.setCurrentRow(0)
        if not self.names.count():
            self.customer_title.setText("لا يوجد عميل بهذا الاسم")
            self.notes.clear()
            self.note_input.clear()

    def _customer_id(self):
        item = self.names.currentItem()
        return int(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _select_customer(self, current, previous=None) -> None:
        self._selected_note_id = None
        self.note_input.clear()
        if current is None:
            self.customer_title.setText("اختر عميلاً")
            self.notes.clear()
            return
        self.customer_title.setText(str(current.text()))
        self.refresh_notes()

    def refresh_notes(self) -> None:
        customer_id = self._customer_id()
        self.notes.clear()
        if customer_id is None:
            return
        for row in customer_notes(self.db, customer_id):
            stamp = str(row["updated_at"]).replace("T", " ")
            item = QListWidgetItem(f"{stamp}  ·  {row['content']}")
            item.setData(Qt.ItemDataRole.UserRole, int(row["id"]))
            item.setData(Qt.ItemDataRole.UserRole + 1, str(row["content"]))
            self.notes.addItem(item)

    def _select_note(self, current, previous=None) -> None:
        self._selected_note_id = (
            int(current.data(Qt.ItemDataRole.UserRole)) if current else None
        )
        self.note_input.setPlainText(
            str(current.data(Qt.ItemDataRole.UserRole + 1)) if current else ""
        )

    def _add_customer(self) -> None:
        try:
            customer_id = add_customer(self.db, self.name_input.text(), self.user)
            self.name_input.clear()
            self.refresh_customers()
            for index in range(self.names.count()):
                item = self.names.item(index)
                if int(item.data(Qt.ItemDataRole.UserRole)) == customer_id:
                    self.names.setCurrentItem(item)
                    break
        except ValueError as exc:
            _toast(self, "تعذّر إضافة العميل", str(exc), "warning")

    def _save_note(self) -> None:
        customer_id = self._customer_id()
        if customer_id is None:
            _toast(self, "اختر عميلاً", "حدّد عميلاً قبل حفظ الملاحظة.", "warning")
            return
        try:
            self._selected_note_id = save_customer_note(
                self.db, customer_id, self.note_input.toPlainText(),
                self.user, self._selected_note_id,
            )
            self.refresh_notes()
        except ValueError as exc:
            _toast(self, "تعذّر حفظ الملاحظة", str(exc), "warning")

    def _delete_note(self) -> None:
        customer_id = self._customer_id()
        if customer_id is None or self._selected_note_id is None:
            _toast(self, "اختر ملاحظة", "حدّد الملاحظة التي تريد حذفها.", "warning")
            return
        from .theme import ask_confirm

        if not ask_confirm(self, "سيتم حذف الملاحظة الحالية مع الاحتفاظ بسجلها. هل تريد المتابعة؟"):
            return
        delete_customer_note(
            self.db, customer_id, self._selected_note_id, self.user
        )
        self._selected_note_id = None
        self.note_input.clear()
        self.refresh_notes()

    def _show_history(self) -> None:
        customer_id = self._customer_id()
        if customer_id is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("سجل ملاحظات العميل")
        dialog.resize(600, 420)
        layout = QVBoxLayout(dialog)
        history = QListWidget()
        for row in customer_note_history(self.db, customer_id):
            label = f"{str(row['changed_at']).replace('T', ' ')}  ·  {row['action']}"
            if row["author_name"]:
                label += f" — {row['author_name']}"
            item = QListWidgetItem(label + "\n" + str(row["content"]))
            history.addItem(item)
        close = QPushButton("إغلاق")
        close.clicked.connect(dialog.accept)
        layout.addWidget(history, 1)
        layout.addWidget(close)
        dialog.exec()


class QuickSearchDialog(QDialog):
    def __init__(self, main, parent=None) -> None:
        super().__init__(parent or main)
        self.main = main
        self._commands: list[tuple[str, str, object]] = []
        self.setWindowTitle("بحث سريع")
        self.setMinimumWidth(600)
        self.resize(680, 520)
        layout = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("ابحث عن صفحة أو جهاز أو عميل أو إجراء...")
        self.results = QListWidget()
        self.hint = QLabel("Enter لفتح الاختيار · Esc للإغلاق")
        self.hint.setObjectName("PageHint")
        layout.addWidget(self.query)
        layout.addWidget(self.results, 1)
        layout.addWidget(self.hint)
        self.query.textChanged.connect(self._filter)
        self.query.returnPressed.connect(self._run_selected)
        self.results.itemActivated.connect(lambda _item: self._run_selected())
        self._build_commands()
        self._filter("")
        self.query.setFocus()

    def _add(self, label: str, kind: str, action) -> None:
        self._commands.append((label, kind, action))

    def _build_commands(self) -> None:
        main = self.main
        page_ids = getattr(main, "page_ids_by_index", None)
        page_labels = getattr(main, "page_labels_by_index", {})
        if isinstance(page_ids, dict):
            for index, page_key in page_ids.items():
                label = page_labels.get(index, str(page_key))
                self._add(
                    str(label), "صفحة",
                    lambda stack_index=int(index): main.show_page(stack_index),
                )
        else:
            pages = (
                (0, "الأجهزة", "devices"),
                (1, "الرئيسية", "dashboard"),
                (2, "الكاشير", "cashier"),
                (3, "الكافيه والصالة", "cafe"),
                (4, "المخزن", "store"),
                (5, "الجرد", "inventory"),
                (6, "الخزنة", "cashbox"),
                (7, "التقارير", "reports"),
                (8, "الإعدادات", "settings"),
            )
            for original_index, label, _page_key in pages:
                stack_index = getattr(main, "page_index_map", {}).get(original_index)
                if stack_index is not None:
                    self._add(label, "صفحة", lambda index=stack_index: main.show_page(index))
        if getattr(main.user, "can_open_page", lambda _page: False)("devices"):
            for device in main.db.list_devices():
                device_id = int(device["id"])
                self._add(
                    f"جهاز: {device['name']}",
                    "جهاز",
                    lambda did=device_id: self._open_device(did),
                )
        for customer in customer_rows(main.db):
            customer_id = int(customer["id"])
            self._add(
                f"عميل: {customer['name']}",
                "عميل",
                lambda cid=customer_id: CustomerManagerDialog(
                    main.db, main.user, main, cid
                ).exec(),
            )
        self._add("إدارة العملاء والملاحظات", "إجراء", lambda: self._open_customers())
        self._add("سجل النشاط اليومي", "إجراء", lambda: ActivityDialog(main.db, main).exec())
        self._add("إنشاء نسخة احتياطية", "إجراء", lambda: _create_backup_from(main))
        self._add("فحص آخر نسخة احتياطية", "إجراء", lambda: _verify_latest_backup(main))
        self._add("اختيار لون التمييز", "إجراء", lambda: AccentDialog(main.db, main).exec())
        self._add("إدارة المفضلة", "إجراء", lambda: FavoritesDialog(main).exec())
        self._add("ما الجديد في 2.5", "إجراء", lambda: WhatsNewDialog(main).exec())

    def _open_device(self, device_id: int) -> None:
        stack_index = _available_page_indices(self.main).get("devices")
        if stack_index is None:
            return
        self.main.show_page(stack_index)
        self.main.sessions._open_device(device_id)

    def _open_customers(self) -> None:
        CustomerManagerDialog(self.main.db, self.main.user, self.main).exec()

    def _filter(self, text: str) -> None:
        needle = text.strip().casefold()
        self.results.clear()
        for label, kind, action in self._commands:
            if needle and needle not in label.casefold():
                continue
            item = QListWidgetItem(f"{label}     ·     {kind}")
            item.setData(Qt.ItemDataRole.UserRole, action)
            self.results.addItem(item)
        if self.results.count():
            self.results.setCurrentRow(0)

    def _run_selected(self) -> None:
        item = self.results.currentItem()
        if item is None:
            return
        action = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        QTimer.singleShot(0, action)


class FavoritesDialog(QDialog):
    OPTIONS = [
        ("page:devices", "صفحة الأجهزة"),
        ("page:dashboard", "الصفحة الرئيسية"),
        ("page:cashier", "صفحة الكاشير"),
        ("page:cafe", "صفحة الكافيه والصالة"),
        ("page:store", "صفحة المخزن"),
        ("page:inventory", "صفحة الجرد"),
        ("page:cashbox", "صفحة الخزنة"),
        ("page:reports", "صفحة التقارير"),
        ("page:settings", "صفحة الإعدادات"),
        ("action:customers", "العملاء والملاحظات"),
        ("action:activity", "سجل النشاط اليومي"),
        ("action:backup", "إنشاء نسخة احتياطية"),
        ("action:verify_backup", "فحص آخر نسخة احتياطية"),
        ("action:whats_new", "ما الجديد"),
    ]

    def __init__(self, main, parent=None) -> None:
        super().__init__(parent or main)
        self.main = main
        self.setWindowTitle("المفضلة والإجراءات السريعة")
        self.resize(480, 430)
        layout = QVBoxLayout(self)
        self.available = QComboBox()
        for key, label in self.OPTIONS:
            if key.startswith("page:") and not self._page_available(key.split(":", 1)[1]):
                continue
            self.available.addItem(label, key)
        self.items = QListWidget()
        controls = QHBoxLayout()
        for text, callback in (
            ("إضافة", self._add),
            ("أعلى", lambda: self._move(-1)),
            ("أسفل", lambda: self._move(1)),
            ("إزالة", self._remove),
        ):
            button = QPushButton(text)
            button.clicked.connect(callback)
            controls.addWidget(button)
        save = QPushButton("حفظ الترتيب")
        save.setProperty("kind", "primary")
        save.clicked.connect(self._save)
        layout.addWidget(self.available)
        layout.addLayout(controls)
        layout.addWidget(self.items, 1)
        layout.addWidget(save)
        self._load()

    def _page_available(self, page_key: str) -> bool:
        page_ids = getattr(self.main, "page_ids_by_index", None)
        if isinstance(page_ids, dict):
            return page_key in page_ids.values()
        orig = {
            "devices": 0, "dashboard": 1, "cashier": 2, "cafe": 3,
            "store": 4, "inventory": 5, "cashbox": 6, "reports": 7,
            "settings": 8,
        }.get(page_key)
        return orig is not None and orig in self.main.page_index_map

    def _load(self) -> None:
        try:
            keys = json.loads(_read_setting(self.main.db, "premium_favorites", "[]"))
            if not isinstance(keys, list):
                keys = []
        except (json.JSONDecodeError, TypeError):
            keys = []
        labels = dict(self.OPTIONS)
        for key in keys:
            if key in labels and (not key.startswith("page:") or self._page_available(key[5:])):
                item = QListWidgetItem(labels[key])
                item.setData(Qt.ItemDataRole.UserRole, key)
                self.items.addItem(item)

    def _add(self) -> None:
        key = self.available.currentData()
        if not key:
            return
        existing = {
            self.items.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.items.count())
        }
        if key in existing:
            return
        item = QListWidgetItem(self.available.currentText())
        item.setData(Qt.ItemDataRole.UserRole, key)
        self.items.addItem(item)

    def _move(self, delta: int) -> None:
        row = self.items.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < self.items.count():
            return
        item = self.items.takeItem(row)
        self.items.insertItem(target, item)
        self.items.setCurrentRow(target)

    def _remove(self) -> None:
        row = self.items.currentRow()
        if row >= 0:
            self.items.takeItem(row)

    def _save(self) -> None:
        keys = [
            self.items.item(index).data(Qt.ItemDataRole.UserRole)
            for index in range(self.items.count())
        ]
        _write_settings(self.main.db, {"premium_favorites": json.dumps(keys, ensure_ascii=False)})
        _toast(self, "تم الحفظ", "تم تحديث ترتيب المفضلة.", "success")
        self.accept()


class AccentDialog(QDialog):
    SWATCHES = [
        ("بنفسجي", "#8b5cf6"),
        ("أزرق ملكي", "#3b82f6"),
        ("فيروزي", "#14b8a6"),
        ("عنّابي", "#e11d48"),
        ("ذهبي", "#d97706"),
    ]

    def __init__(self, db, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("لون الواجهة")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        title = QLabel("لون التمييز")
        title.setObjectName("PageTitle")
        layout.addWidget(title)
        self.preview = QFrame()
        self.preview.setMinimumHeight(64)
        self.preview_label = QLabel("معاينة اللون")
        preview_layout = QHBoxLayout(self.preview)
        preview_layout.addWidget(self.preview_label)
        layout.addWidget(self.preview)
        self.choice = QComboBox()
        for name, value in self.SWATCHES:
            self.choice.addItem(name, value)
        self.choice.currentIndexChanged.connect(self._preview)
        custom = QPushButton("اختيار لون مخصص…")
        reset = QPushButton("استعادة اللون الافتراضي")
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("حفظ اللون")
        buttons.button(QDialogButtonBox.Cancel).setText("إلغاء")
        layout.addWidget(self.choice)
        layout.addWidget(custom)
        layout.addWidget(reset)
        layout.addWidget(buttons)
        custom.clicked.connect(self._pick)
        reset.clicked.connect(self._reset)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        current = _read_setting(db, "premium_accent", DEFAULT_ACCENT)
        index = self.choice.findData(current)
        if index >= 0:
            self.choice.setCurrentIndex(index)
        else:
            self.choice.addItem("مخصص", current)
            self.choice.setCurrentIndex(self.choice.count() - 1)
        self._preview()

    def _preview(self, *_args) -> None:
        value = str(self.choice.currentData() or DEFAULT_ACCENT)
        self.preview.setStyleSheet(
            f"QFrame {{ background:{value}; border-radius:12px; }}"
        )
        self.preview_label.setStyleSheet("background:transparent;color:white;font-weight:800")
        apply_accent(value)

    def _pick(self) -> None:
        selected = QColorDialog.getColor(QColor(str(self.choice.currentData() or DEFAULT_ACCENT)), self)
        if selected.isValid():
            index = self.choice.findData(selected.name())
            if index < 0:
                self.choice.addItem("مخصص", selected.name())
                index = self.choice.count() - 1
            self.choice.setCurrentIndex(index)

    def _reset(self) -> None:
        index = self.choice.findData(DEFAULT_ACCENT)
        self.choice.setCurrentIndex(index if index >= 0 else 0)

    def _save(self) -> None:
        apply_accent(str(self.choice.currentData()), self.db, persist=True)
        self.accept()

    def reject(self) -> None:
        apply_accent(_read_setting(self.db, "premium_accent", DEFAULT_ACCENT))
        super().reject()


class WhatsNewDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"ما الجديد في WE Gaming {VERSION}")
        self.setMinimumSize(520, 460)
        layout = QVBoxLayout(self)
        title = QLabel(f"WE Gaming · تحديث {VERSION}")
        title.setObjectName("PageTitle")
        date_label = QLabel(f"تاريخ التحديث: {RELEASE_DATE}  ·  الإصدار {VERSION}")
        date_label.setObjectName("PageHint")
        body = QTextEdit()
        body.setReadOnly(True)
        body.setPlainText(
            f"إصدار {VERSION}\n"
            "\n"
            "• فحص تحديث تلقائي عند التشغيل: البرنامج بيقرأ آخر إصدار من السيرفر، ولو فيه جديد بيظهر شريط «فيه تحديث جديد» مع زرار تحديث بينزّل المثبت ويثبته فوق القديم من غير ما يلمس بياناتك.\n"
            "• إصلاحات المثبت: مسارات التثبيت والتشغيل بقت مضمونة، والتحديث بيحافظ على قاعدة البيانات والإعدادات في AppData.\n"
            "\n"
            "إصدار 2.5.7 beta\n"
            "\n"
            "• موقع الفرع بقى سحابي: البرنامج بيسأل عليه كل مرة تفتح، وبيتبعت للموبايل أوتوماتيك بعد المزامنة، والتليفون بيعرضه في الهيدر.\n"
            "• لو المكان اتغيّر، عدّل اللوكيشن من شاشة الدخول أو من الإعدادات ← «موقع الفرع»، وكل الأجهزة بتاخد آخر قيمة.\n"
            "\n"
            "إصدار 2.5.6 beta\n"
            "\n"
            "• الحساب بقى على الوردية: الأرقام تبدأ من صفر عند فتح الوردية وتفضل مكمّلة بعد نص الليل، وتتصفّر وتتسجل في تقفيل الأيام لما تقفلها.\n"
            "• مفيش وردية مفتوحة = مفيش عمليات: فتح جلسة أو حجز أو أوردر أو تعديل أو دفع أو إغلاق. الأزرار معطّلة والرسالة «افتح وردية الأول».\n"
            "• الوردية بتتسجل باسم صاحبها ووقت الفتح مع user_id وshift_id، والاسم ظاهر في الهيدر طول ما الوردية مفتوحة، وكل جلسة وطلب ودفعة مربوطة بيها.\n"
            "• تقفيل الأيام بيعرض كل وردية بتاريخها ووقت فتحها وقفلها والمحصّل فيها.\n"
            "\n"
            "التحديث السابق 2.5.5: الربط بكود واحد زي الموبايل\n"
            "مزامنة سحابية للعمليات\n"
            "\n"
            "• تسجيل فتح الجلسة وإغلاقها محليًا أولًا، ثم إرسالها في الخلفية عند توفر الاتصال.\n"
            "• انقطاع الإنترنت لا يوقف البرنامج؛ تظل العمليات المحلية محفوظة للمزامنة لاحقًا.\n"
            "\n"
            "التحديث السابق 2.5: حركة لطيفة في التنقل + زرار يطفيها من الإعدادات\n"
            "\n"
            "هوية WE GAMING الجديدة للشاشة الرئيسية (Beta)\n"
            "\n"
            "• أول ما تفتح أي صفحة من القائمة الجانبية، الصفحة الجديدة بتدخل بتلاشٍ ناعم مع انزلاق 12 بكسل في 180 مللي ثانية؛ المقدمة بتنزل من تحت والرجوع بيطالع من فوق — فالانتقال بيفرّق بين إنك رايح قدام أو راجع.\n"
            "• زرار جديد في صفحة الإعدادات: «تفعيل الحركة» مع «حفظ إعدادات الحركة» (المفتاح ui_motion_enabled). أول ما تطفيه، كل تلاشٍ وانزلاق بيقف في نفس اللحظة من غير إعادة تشغيل، والسلوك يرجع لسلوك 2.4 بالحرف؛ وأول ما تشغّله يشتغل على طول.\n"
            "• لما الحركة مطفية، كروت الغرف والأزرار بتفضل في موضعها الثابت: تأثير مرور الماوس (الانزلاق الخفيف والتوهج المرتبط بيه) بيتجمّد، والفاتورة والشاشات بتظهر على طول.\n"
            "• الحركة عرض خالص: مفيش وظيفة اتغيرت ولا رقم اتلمس ولا منطق جلسة ولا فاتورة؛ وكل أزرار القائمة الجانبية شغالة زي ما هي.\n"
            "• التأثير بيتفصل أول ما الحركة تخلص — مفيش QGraphicsOpacityEffect بيفضل موصّل بعد الانتقال، فمفيش رسم زايد ولا بطء، وتحديث الشاشة كل ثانية ما بيكلّف حاجة زيادة مع الحركة أو بدونها.\n"
            "• كارت الغرفة اللي ليه توهج خاص ما بتتركّش فوقه طبقة تلاشٍ (كانت بياكل التوهج)، فتوهج الحالة بيفضل زي ما هو؛ والسبلاش وشريطه شغالين كعادة.\n"
            "\n"
            "ومن تحديث 2.4: الإعدادات بقى مضمون + تنسيق الشاشات اتظبط\n"
            "\n"
            "• كل إعداد بتحفظه بيتقري فعلاً: اتعمل فحص بيمشي على كل زرار حفظ في صفحة الإعدادات واحد واحد، ويتأكد إن المفتاح وصل القاعدة وفيه حد بيقوله وبيغيّر سلوك البرنامج — مفيش إعداد بيتحفظ ومفيش حد بيقوله.\n"
            "• المظهر المحفوظ (داكن / فاتح) بقى بيتطبق أول ما تفتح البرنامج: كان بيتحفظ في القاعدة بس البرنامج بيرجع للداكن كل مرة لحد ما تدوس الزرار تاني.\n"
            "• إعدادات الصوت بتروح لمدير الصوت بنفس القيم المحفوظة (تشغيل/إيقاف ومستوى الصوت)، وإعدادات الفاتورة (اسم المحل، التليفون، الرسالة، خط اليد، مقاس الورق، عرض اللوجو) بتبان في ورقة الفاتورة نفسها، وكل مقاس ورق ليه صفحة مختلفة فعلاً.\n"
            "• شريط فئات الشاشة الرئيسية بقى بياخد ارتفاع نصه الكامل: الأزرار (الكل / PS5 / بلايستيشن 4…) كانت متقفلة على 28 بكسل فالنص كان بيتقص من تحت.\n"
            "• أسهم ترتيب التصنيفات في شاشة الجرد (▲ ▼) بقت بعرضها الصحيح: العمود كان 76 بكسل وQt بيدي الحاوية 60 بس، فكل سهم كان بياخد 26 من 34 — العمود بقى 92 والسهم بقى ليه حد أدنى بعرض نصه.\n"
            "• فحص التنسيق بقى أخضر بالكامل من غير أي استثناء: كان فيه أعطال متورطة من 2.1 (نص متقص في جدول المنتجات عند تصغير النافذة، وعمود متحساب غلط وهو متعمّد إنه مخبي زي «سعر التكلفة»).\n"
            "• تحديث الشاشة كل ثانية ما بقاش بيكلّف حاجة زيادة: نفس الوقت بالحركة وبدونها (الفرق 0.1 مللي ثانية)، ومفيش تأثير بيوبى موصولة بعد ما الحركة تخلص.\n"
            "\n"
            "ومن تحديث 2.3: نظام طلبات QR للجلسات (اختياري بالكامل)\n"
            "\n"
            "• قسم «Smart QR Ordering System» في الإعدادات فيه المفتاح الرئيسي: أول ما تطفيه، مافيش QR بيتعمل، مافيش طباعة تلقائية، مافيش شاشة طلبات، والسيرفر المحلي بيقف — وكل وظائف البرنامج القديمة زي ما هي حرفياً.\n"
            "• مع كل فتح أوضة بيتعمل Session ID جديد وتوكن عشوائي آمن مربوط بالأوضة والجلسة والفرع؛ الكود القديم ما بيرجعش بيتستخدم، وإعادة الفتح = كود ورابط جدد خالص.\n"
            "• الزبون بيمسح الكود من الموبايل على نفس شبكة الواي فاي (اللابتوب هو السيرفر، من غير إنترنت)، والصفحة بتجيب الأوضة والفرع والأسعار من السيرفر ومن قاعدة البيانات — الرقم اللي المتصفح بيبعتوش ما لوش أي قيمة.\n"
            "• شاشة «طلبات QR» فيها رقم الطلب والأوضة والجلسة والوقت والأصناف بكمياتها وأسعارها والإجمالي وملاحظة العميل والحالة (جديد/مقبول/قيد التحضير/جاهز/تم التسليم/مرفوض/ملغي)، مع وضع قبول يدوي أو تلقائي.\n"
            "• الطلب المقبول بيروح على حساب الأوضة في نفس الفاتورة الموجودة (لعب + مشروبات + قهوة في نفس الإجمالي) وبنفس النقصان في المخزون — مافيش جدول مخزون ولا مصدر إيراد جديد.\n"
            "• قفل الأوضة ويبطل الكود فوراً (الصفحة بتقول SESSION EXPIRED)، والطلبات المعلقة بتظهر للموظف قبل القفل، والسجل والفواتير القديمة ما بيتحذفش حاجة منهم.\n"
            "• الطباعة: ورق حراري أو عادي، تلقائي/يدوي/من غير طباعة، نسخة ومعاينة وإعادة طباعة لنفس التوكن، ولو الطابعة متقطعة الشغل بيروح في طابور لإعادة المحاولة.\n"
            "• الإشعارات الصوتية والمنبثقة عند وصول طلب، وسجل تدقيق كامل باسم الموظف والوقت لكل طلب وإعداد ومحاولة دخول مرفوضة، وتبويب الكود في صفحة التقارير بيحسب من نفس الفواتير.\n"
            "• الحماية: توكن 22 بايت عشوائي، حد لمعدل الطلبات، رفض الأجسم الكبيرة ونوع البيانات الغلط، وتسجيل المحاولات غير المصرّح بها — من غير ما أي بيانات إدارية تبان لصفحة الزبون.\n"
            "• قاعدة البيانات اتزادت بترحيل آمن (جداول qr_ بس) وفيه رجوع للخلف لو أي حاجة فشلَت؛ كل الوظائف القديمة وطريقة تشغيل الأوض ما اتغيرتش.\n"
            "\n"
            "ومن تحديث 2.2:\n"
            "\n"
            "• كارت كل غرفة بقى لوحة نيون: خلفية كحلي غامق زجاجية، حافة ملوّنة حسب حالة الجهاز (أخضر = متاح، بنفسجي = شغال، أحمر = صيانة)، وتوهج سماوي خفيف عند مرور الماوس.\n"
            "• صورة نوع الجهاز (بلايستيشن / كمبيوتر / بلياردو) بقت جوه الكارت: شريط فن واضح على الشمال في الشاشة الكبيرة، وخلفية شفافة ورا البيانات في نافذة المحل، ولو الصورة مش موجودة فيه بديل فيكتوري بنفس الألوان — وفي العرض الضيق الكارت يرجع لشكله المضغوط من غير فن.\n"
            "• عدد الأعمدة بيتهيأ حسب عرض الشاشة لوحده: عمودين على الشاشة الكاملة، وتلاتة في نافذة المحل.\n"
            "• عدّاد الوقت بقى أكبر وأوضح جوه لوحة زجاجية، وتحته تكلفة الجلسة والطلبات، وزرارا «بدء» و«طلبات» بأيقونات تشغيل وسلة.\n"
            "• كل الأرقام والحالات من قاعدة بيانات المحل نفسها: مافيش وظيفة اتحذفت، ومنطق بدء/إنهاء الجلسة وحساب التكلفة والأرباح والطلبات زي ما هم بالحرف، وكل زرار لسه مربوط بشغله الأصلي.\n"
            "\n"
            "ومن تحديث 2.1:\n"
            "\n"
            "• ثيم داكن موحّد لكل الشاشات: خلفية كحلي غامق، بنفسجي نيون وأزرق كهربائي، زجاج هادي، حواف ناعمة وتوهج خفيف — من غير ما أي وظيفة تتغير.\n"
            "• الشريط الجانبي بقى فيه الهوية كاملة: اسم WE GAMING، شارة الإصدار، تاريخ اليوم، وحالة الاتصال الحقيقية (متصل / مزامنة / محلي من ملفات السحابة والمزامنة).\n"
            "• شريط إحصائيات تحت عنوان الصفحة مباشرة: إجمالي الغرف، متاحة، قيد الاستخدام، متوقفة، إيرادات اليوم، عدد الجلسات الحالية — كل الأرقام بتتقرا من قاعدة البيانات بتتعتع كل ثانية، ومافيش رقم تجريبي.\n"
            "• كروت الغرف بقت تعرض وقت بدء الجلسة الحقيقي تحت عدّاد الوقت، مع الحفاظ على الحجم المضغوط (تلات غرف جنب بعض في نافذة المحل).\n"
            "• حركة خفيفة: تلاشٍ ناعم للصفحة عند التنقل، وتأثيرات hover/press على الكروت والأزرار — الحركة بتنفصل أول ما تخلص عشان ما تاكلش repaint، وتوهج الكارت نفسه ما بيتلمّش.\n"
            "• شاشة تحميل جديدة باسم WE GAMING مع شارة الإصدار وشريط تقدم و«جاري تجهيز عالم الألعاب...».\n"
            "\n"
            "ومن تحديث 2.0: شكل الكروت الجديد، عدد اللاعبين مع كل جلسة، موعد قفل الغرفة للمالك، وسعر الكونسول بالساعة.\n"
            "\n"
            "التحديث ده مضاف فوق البرنامج من غير ما يغيّره: طريقة حساب الوقت والأسعار،"
            " تشغيل وإيقاف الجلسات، الطلبات والحجوزات، الفواتير والمخزون، الربط بين الشاشات"
            " وقاعدة البيانات — كلها زي ما هي حرفياً، والكود كله اختيارية بمفتاح واحد،"
            " والبرنامج بيفضل يشتغل أوفلاين."
        )
        close = QPushButton("متابعة")
        close.setProperty("kind", "primary")
        close.clicked.connect(self.accept)
        layout.addWidget(title)
        layout.addWidget(date_label)
        layout.addWidget(body, 1)
        layout.addWidget(close)


def _create_backup_from(main) -> None:
    try:
        path = create_backup(main.db, main.user)
    except Exception as exc:
        from .theme import show_error

        show_error(main, f"تعذّر إنشاء النسخة الاحتياطية.\n\n{type(exc).__name__}: {exc}")
        return
    status = getattr(main, "_premium_backup_label", None)
    if status is not None:
        status.setText(_backup_status(main.db))
    from .theme import show_info

    show_info(main, f"تم إنشاء نسخة احتياطية سليمة:\n{path}", "اكتمل النسخ الاحتياطي")


def _verify_latest_backup(main) -> None:
    path_text = _read_setting(main.db, "premium_last_backup_path", "")
    if not path_text:
        _toast(main, "لا توجد نسخة احتياطية", "أنشئ نسخة احتياطية أولاً.", "warning")
        return
    valid, message = verify_backup(Path(path_text))
    status = getattr(main, "_premium_backup_label", None)
    if status is not None:
        status.setToolTip(message)
    _toast(main, "فحص النسخة الاحتياطية", message,
           "success" if valid else "error")


def _backup_status(db) -> str:
    path_text = _read_setting(db, "premium_last_backup_path", "")
    when = _read_setting(db, "premium_last_backup_at", "")
    if not path_text or not when:
        return "لم تُنشأ نسخة احتياطية بعد"
    path = Path(path_text)
    if not path.is_file():
        return "آخر نسخة مسجلة غير موجودة"
    try:
        created = datetime.fromisoformat(when)
    except ValueError:
        return "تاريخ النسخة المسجل غير صالح"
    age = datetime.now() - created
    if age > timedelta(days=BACKUP_INTERVAL_DAYS):
        return f"النسخة الأخيرة منذ {age.days} يوم — حان موعد النسخ"
    return f"آخر نسخة: {created:%Y-%m-%d %H:%M}"


def _execute_favorite(main, key: str) -> None:
    if key.startswith("page:"):
        target = key.split(":", 1)[1]
        stack_index = _available_page_indices(main).get(target)
        if stack_index is None and target == "dashboard":
            stack_index = _available_page_indices(main).get("devices")
        if stack_index is not None:
            main.show_page(stack_index)
    else:
        actions = {
            "action:customers": lambda: CustomerManagerDialog(main.db, main.user, main).exec(),
            "action:activity": lambda: ActivityDialog(main.db, main).exec(),
            "action:backup": lambda: _create_backup_from(main),
            "action:verify_backup": lambda: _verify_latest_backup(main),
            "action:whats_new": lambda: WhatsNewDialog(main).exec(),
        }
        action = actions.get(key)
        if action:
            action()


def _available_page_indices(main) -> dict[str, int]:
    page_ids = getattr(main, "page_ids_by_index", None)
    if isinstance(page_ids, dict):
        return {str(page_id): int(index) for index, page_id in page_ids.items()}
    original_indices = {
        "devices": 0, "dashboard": 1, "cashier": 2, "cafe": 3,
        "store": 4, "inventory": 5, "cashbox": 6, "reports": 7,
        "settings": 8,
    }
    page_index_map = getattr(main, "page_index_map", {})
    return {
        key: int(page_index_map[original])
        for key, original in original_indices.items()
        if original in page_index_map
    }


def _show_favorites(main) -> None:
    keys = []
    try:
        value = json.loads(_read_setting(main.db, "premium_favorites", "[]"))
        keys = value if isinstance(value, list) else []
    except (json.JSONDecodeError, TypeError):
        keys = []
    if not keys:
        FavoritesDialog(main).exec()
        return
    from PySide6.QtWidgets import QMenu

    menu = QMenu(main)
    labels = dict(FavoritesDialog.OPTIONS)
    for key in keys:
        if key not in labels:
            continue
        action = menu.addAction(labels[key])
        action.triggered.connect(lambda _checked=False, target=key: _execute_favorite(main, target))
    menu.addSeparator()
    manage = menu.addAction("إدارة المفضلة…")
    manage.triggered.connect(lambda: FavoritesDialog(main).exec())
    button = getattr(main, "_premium_favorites_button", None)
    if button is not None:
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))


def _open_customers(main) -> None:
    CustomerManagerDialog(main.db, main.user, main).exec()


def _open_activity(main) -> None:
    ActivityDialog(main.db, main).exec()


def _open_search(main) -> None:
    QuickSearchDialog(main).exec()


def _choose_accent(main) -> None:
    AccentDialog(main.db, main).exec()


def _open_whats_new(main) -> None:
    WhatsNewDialog(main).exec()


def _install_shortcuts(main) -> None:
    page_indices = _available_page_indices(main)
    if "dashboard" in page_indices:
        first_page = "dashboard"
        second_page = "devices"
    else:
        first_page = next(iter(page_indices), "")
        second_page = list(page_indices)[1] if len(page_indices) > 1 else ""
    requested = [
        ("Ctrl+K", _open_search),
        ("Ctrl+3", _open_customers),
        ("Ctrl+B", _create_backup_from),
        ("F1", _open_whats_new),
    ]
    if first_page:
        requested.append(
            ("Ctrl+1", lambda app: _execute_favorite_page(app, first_page))
        )
    if second_page:
        requested.append(
            ("Ctrl+2", lambda app: _execute_favorite_page(app, second_page))
        )
    existing = {}
    for shortcut in main.findChildren(QShortcut):
        sequence = shortcut.key().toString()
        if sequence:
            existing[sequence.casefold()] = shortcut
    for action in main.findChildren(QAction):
        for sequence in action.shortcuts():
            text = sequence.toString()
            if text:
                existing[text.casefold()] = action
    for key, callback in requested:
        if key.casefold() in existing:
            continue
        shortcut = QShortcut(QKeySequence(key), main)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(lambda fn=callback: fn(main))
        if not hasattr(main, "_premium_shortcuts"):
            main._premium_shortcuts = []
        main._premium_shortcuts.append(shortcut)


def _execute_favorite_page(main, key: str) -> None:
    _execute_favorite(main, "page:" + key)


def _attach_dashboard(main) -> None:
    dashboard = getattr(main, "dashboard", None)
    refresh_owner = dashboard
    if dashboard is None:
        sessions = getattr(main, "sessions", None)
        dashboard = getattr(sessions, "dashboard_page", None)
        refresh_owner = sessions
    if dashboard is None or getattr(dashboard, "_premium_summary", False):
        return
    frame = QFrame(dashboard)
    frame.setObjectName("Card")
    frame.setStyleSheet(
        "QFrame#Card { background:#1A1F35; border:1px solid #2A3150; border-radius:14px; }"
    )
    row = QHBoxLayout(frame)
    row.setContentsMargins(14, 8, 14, 8)
    row.setSpacing(14)
    title = QLabel("ملخص اليوم")
    title.setObjectName("SectionTitle")
    row.addWidget(title)
    fields = {}
    for key, caption in (
        ("revenue", "الإيراد"),
        ("change", "مقارنة بأمس"),
        ("completed", "جلسات مكتملة"),
        ("active", "نشطة"),
        ("seconds", "وقت اللعب"),
        ("most_used", "الأكثر استخداماً"),
    ):
        label = QLabel("—")
        label.setToolTip(caption)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("background:transparent;font-weight:700;")
        row.addWidget(label, 1)
        fields[key] = label
    fields["seconds"].setToolTip(
        "إجمالي مدد الجلسات المنتهية اليوم، مع مدد الجلسات النشطة التي بدأت اليوم."
    )
    layout = dashboard.layout()
    layout.insertWidget(1, frame)
    dashboard._premium_summary = True
    dashboard._premium_summary_frame = frame
    dashboard._premium_summary_fields = fields

    def refresh():
        summary = _daily_summary(main.db)
        revenue = summary["revenue"]
        previous = summary["previous_revenue"]
        if previous == 0:
            change = "جديد" if revenue else "0%"
        else:
            percent = round((revenue - previous) / previous * 100)
            change = f"{percent:+d}%"
        hours, remainder = divmod(summary["seconds"], 3600)
        minutes = remainder // 60
        fields["revenue"].setText(f"الإيراد\n{revenue:.2f} ج.م")
        fields["change"].setText(f"مقارنة بأمس\n{change}")
        fields["completed"].setText(f"مكتملة\n{summary['completed']}")
        fields["active"].setText(f"نشطة\n{summary['active']}")
        fields["seconds"].setText(f"وقت اللعب\n{hours:02d}:{minutes:02d}")
        fields["most_used"].setText(f"الأكثر استخداماً\n{summary['most_used']}")

    dashboard._premium_refresh_summary = refresh
    old_refresh = getattr(refresh_owner, "refresh", None)
    if old_refresh is None:
        return

    def refresh_dashboard(*args, **kwargs):
        old_refresh(*args, **kwargs)
        refresh()

    refresh_owner.refresh = refresh_dashboard
    refresh()


def _add_toolbar_button(main, layout, icon: str, tooltip: str, callback):
    button = QPushButton()
    button.setObjectName("PremiumToolbarButton")
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setIcon(_toolbar_icon(icon))
    button.setIconSize(QSize(18, 18))
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(callback)
    layout.addWidget(button)
    return button



UPDATE_POLL_MS = 400


def _version_tuple(value: str) -> tuple:
    parts = []
    for chunk in str(value).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _version_is_newer(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _update_manifest_url() -> str:
    override = os.environ.get("WE_GAMING_UPDATE_URL", "").strip()
    return override or UPDATE_MANIFEST_URL


def _fetch_update_manifest(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Cache-Control": "no-cache", "User-Agent": "WE-Gaming-Desktop"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = response.read(65536)
    data = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("invalid update manifest")
    return data


def _resolve_update_url(manifest: dict, manifest_url: str) -> str:
    url = str(manifest.get("url") or "").strip()
    base = manifest_url.rsplit("/", 1)[0] + "/"
    if not url:
        version = str(manifest.get("version") or "").strip() or "update"
        url = base + f"WE-Gaming-Setup-{version}.exe"
    if not url.lower().startswith(("http://", "https://")):
        url = base + url.lstrip("/")
    return url


def _install_update_bar(main) -> None:
    if getattr(main, "_update_bar", None) is not None:
        return
    anchor = main.findChild(QFrame, "TopBar")
    parent = anchor.parentWidget() if anchor is not None else (main.centralWidget() or main)
    layout = parent.layout() if parent is not None else None
    if layout is None:
        layout = main.layout()
    if layout is None:
        return

    bar = QFrame(parent)
    bar.setObjectName("UpdateBar")
    bar.setVisible(False)
    bar.setStyleSheet(
        "QFrame#UpdateBar { background-color: #1A1F35; border: 1px solid #6C5CE7;"
        " border-radius: 14px; }"
        "QFrame#UpdateBar QLabel { color: #F8FAFC; background: transparent; font-size: 13px; }"
        "QLabel#UpdateBarTitle { font-size: 15px; font-weight: 700; }"
        "QLabel#UpdateBarHint { color: #9AA3BD; font-size: 13px; }"
        "QPushButton#UpdateBarAction { background-color: #6C5CE7; color: #FFFFFF;"
        " border: none; border-radius: 10px; padding: 6px 18px; font-size: 13px; font-weight: 700; }"
        "QPushButton#UpdateBarAction:hover { background-color: #7D6FF0; }"
        "QPushButton#UpdateBarAction:pressed { background-color: #5848D6; }"
        "QPushButton#UpdateBarAction:disabled { background-color: #232946;"
        " color: #9AA3BD; }"
        "QPushButton#UpdateBarClose { background: transparent; color: #9AA3BD;"
        " border: none; font-size: 15px; padding: 2px 8px; }"
        "QPushButton#UpdateBarClose:hover { color: #FFFFFF; }"
    )

    row = QHBoxLayout(bar)
    row.setContentsMargins(14, 8, 10, 8)
    row.setSpacing(10)

    title = QLabel("فيه تحديث جديد")
    title.setObjectName("UpdateBarTitle")
    hint = QLabel("")
    hint.setObjectName("UpdateBarHint")
    action = QPushButton("تحديث")
    action.setObjectName("UpdateBarAction")
    action.setCursor(Qt.CursorShape.PointingHandCursor)
    close = QPushButton("×")
    close.setObjectName("UpdateBarClose")
    close.setCursor(Qt.CursorShape.PointingHandCursor)
    close.setToolTip("إخفاء التنبيه")

    row.addWidget(title)
    row.addWidget(hint, 1)
    row.addWidget(action)
    row.addWidget(close)

    index = 0
    if anchor is not None:
        try:
            index = max(0, layout.indexOf(anchor))
        except Exception:
            index = 0
    layout.insertWidget(index, bar)

    state = {
        "manifest": None,
        "manifest_url": _update_manifest_url(),
        "done": False,
        "checking": False,
        "busy": False,
        "error": "",
        "installer": "",
    }
    main._update_bar = bar
    main._update_state = state
    main._update_labels = {"title": title, "hint": hint, "action": action}
    action.clicked.connect(lambda: _begin_update(main))
    close.clicked.connect(bar.hide)

    timer = QTimer(main)
    timer.setInterval(UPDATE_POLL_MS)
    timer.timeout.connect(lambda: _poll_update_state(main))
    timer.start()
    main._update_timer = timer
    QTimer.singleShot(1500, lambda: _check_for_updates(main))


def _check_for_updates(main) -> None:
    state = getattr(main, "_update_state", None)
    if state is None or state.get("checking"):
        return
    state["checking"] = True
    state["done"] = False
    state["error"] = ""
    url = state.get("manifest_url") or UPDATE_MANIFEST_URL

    def worker():
        try:
            state["manifest"] = _fetch_update_manifest(url)
        except Exception as exc:
            state["error"] = str(exc)
        finally:
            state["checking"] = False
            state["done"] = True

    threading.Thread(target=worker, name="we-gaming-update-check", daemon=True).start()


def _poll_update_state(main) -> None:
    state = getattr(main, "_update_state", None)
    bar = getattr(main, "_update_bar", None)
    labels = getattr(main, "_update_labels", None)
    if state is None or bar is None or labels is None:
        return

    if state.get("busy"):
        if not state.get("done"):
            return
        if state.get("error"):
            state["busy"] = False
            state["done"] = False
            labels["action"].setEnabled(True)
            labels["action"].setText("إعادة المحاولة")
            labels["hint"].setText("تعذر تنزيل التحديث: " + state["error"])
            bar.show()
            return
        installer = state.get("installer") or ""
        state["busy"] = False
        state["done"] = False
        if installer:
            labels["hint"].setText("تم التنزيل — جاري تثبيت التحديث...")
            labels["action"].setEnabled(False)
            bar.show()
            _launch_update_installer(main, installer)
        return

    if not state.get("done"):
        return
    state["done"] = False
    if state.get("error"):
        bar.setToolTip("تعذر فحص التحديث: " + state["error"])
        return

    manifest = state.get("manifest") or {}
    remote = str(manifest.get("version") or "").strip()
    if not remote or not _version_is_newer(remote, VERSION):
        return
    labels["title"].setText("فيه تحديث جديد")
    labels["hint"].setText(f"النسخة {remote} جاهزة — النسخة الحالية {VERSION}")
    labels["action"].setText("تحديث")
    labels["action"].setEnabled(True)
    bar.show()


def _begin_update(main) -> None:
    state = getattr(main, "_update_state", None)
    labels = getattr(main, "_update_labels", None)
    bar = getattr(main, "_update_bar", None)
    if state is None or labels is None or bar is None or state.get("busy"):
        return
    manifest = state.get("manifest") or {}
    url = _resolve_update_url(manifest, state.get("manifest_url") or UPDATE_MANIFEST_URL)
    version = str(manifest.get("version") or "update").strip()
    safe = "".join(ch for ch in version if ch.isalnum() or ch in ".-_") or "update"
    target = Path(tempfile.gettempdir()) / f"WE-Gaming-Setup-{safe}.exe"

    state["busy"] = True
    state["done"] = False
    state["error"] = ""
    state["installer"] = ""
    labels["hint"].setText("جاري تنزيل التحديث...")
    labels["action"].setEnabled(False)
    bar.show()

    def worker():
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "WE-Gaming-Desktop"})
            with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as handle:
                shutil.copyfileobj(response, handle, 1024 * 256)
            with open(target, "rb") as check:
                signature = check.read(2)
            if target.stat().st_size < 1024 or signature != b"MZ":
                raise ValueError("الملف الذي تم تنزيله ليس مثبتًا صالحًا")
            state["installer"] = str(target)
        except Exception as exc:
            state["error"] = str(exc)
            try:
                target.unlink(missing_ok=True)
            except Exception:
                pass
        finally:
            state["done"] = True

    threading.Thread(target=worker, name="we-gaming-update-download", daemon=True).start()


def _launch_update_installer(main, installer: str) -> None:
    try:
        subprocess.Popen(
            [installer, "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS"],
            cwd=str(Path(installer).parent),
            close_fds=True,
        )
    except Exception as exc:
        labels = getattr(main, "_update_labels", None)
        if labels is not None:
            labels["hint"].setText("تعذر تشغيل المثبت: " + str(exc))
            labels["action"].setEnabled(True)
        return

    def quit_for_update():
        try:
            main.close()
        finally:
            app = QApplication.instance()
            if app is not None:
                app.exit(0)

    QTimer.singleShot(1200, quit_for_update)


def _attach_main_window(main) -> None:
    if getattr(main, "_premium_attached", False):
        return
    main._premium_attached = True
    _active_user_local = getattr(main, "user", None)
    global _active_user, _active_window
    _active_user = _active_user_local
    _active_window = main
    _install_hover_feedback(main)
    _install_button_role_filter()
    _style_button_roles(main)
    _attach_dashboard(main)
    _install_update_bar(main)
    top = main.findChild(QFrame, "TopBar")
    top_layout = top.layout() if top else None
    if top_layout is not None:
        _add_toolbar_button(main, top_layout, "search", "بحث سريع  Ctrl+K", lambda: _open_search(main))
        fav = _add_toolbar_button(main, top_layout, "favorites", "المفضلة", lambda: _show_favorites(main))
        main._premium_favorites_button = fav
        _add_toolbar_button(main, top_layout, "activity", "سجل النشاط اليومي", lambda: _open_activity(main))
        _add_toolbar_button(main, top_layout, "accent", "تخصيص لون الواجهة", lambda: _choose_accent(main))
        _add_toolbar_button(main, top_layout, "backup", "إنشاء نسخة احتياطية  Ctrl+B", lambda: _create_backup_from(main))
        _add_toolbar_button(main, top_layout, "verify", "فحص سلامة آخر نسخة احتياطية", lambda: _verify_latest_backup(main))
        _add_toolbar_button(main, top_layout, "whats_new", "ما الجديد  F1", lambda: _open_whats_new(main))
        backup = QLabel(_backup_status(main.db))
        backup.setObjectName("PageHint")
        backup.setToolTip("حالة النسخ الاحتياطي — تذكير كل 7 أيام")
        top_layout.addWidget(backup)
        main._premium_backup_label = backup
    _install_shortcuts(main)
    QTimer.singleShot(0, lambda: _maybe_show_release(main))


def _maybe_show_release(main) -> None:
    last_seen = _read_setting(main.db, "premium_last_seen_version", "")
    if last_seen != VERSION:
        dialog = WhatsNewDialog(main)
        dialog.exec()
        _write_settings(main.db, {"premium_last_seen_version": VERSION})
    last_backup = _read_setting(main.db, "premium_last_backup_at", "")
    if not last_backup:
        _toast(main, "تذكير النسخ الاحتياطي", "لم تُنشأ نسخة بعد. أنشئ نسخة للحفاظ على بياناتك.", "warning")
        return
    try:
        overdue = datetime.now() - datetime.fromisoformat(last_backup) > timedelta(days=BACKUP_INTERVAL_DAYS)
    except ValueError:
        overdue = True
    if overdue:
        _toast(main, "حان موعد النسخ الاحتياطي", _backup_status(main.db), "warning")


def _install_main_window_hook() -> None:
    module = sys.modules.get("hossgaming.main_window")
    if module is None:
        try:
            import importlib

            module = importlib.import_module("hossgaming.main_window")
        except ImportError:
            return
    cls = getattr(module, "MainWindow", None) if module else None
    if cls is None or id(cls) in _main_hooked:
        return
    original = cls.__init__

    def __init__(self, db, user, *args, **kwargs):
        original(self, db, user, *args, **kwargs)
        # مدير الصوت بيتركّب مع أول نافذة؛ بنلف فلاتره من هنا كمان لو
        # ``premium.install`` عدّى قبل ما ``sounds`` يتستورد.
        _harden_sound_filter()
        _attach_main_window(self)

    cls.__init__ = __init__
    _main_hooked.add(id(cls))


def install(db=None) -> None:
    global _installed, _active_db
    _wrap_theme_notifications()
    _harden_sound_filter()
    _install_button_role_filter()
    _install_database_hooks()
    _install_main_window_hook()
    _installed = True
    if db is None:
        return
    migration = db._conn.execute(
        "SELECT 1 FROM schema_migrations WHERE name = ?",
        ("premium-1.1-customers-activity",),
    ).fetchone()
    required_tables = {
        "customers", "customer_notes", "customer_note_history", "activity_events"
    }
    existing_tables = {
        str(row[0])
        for row in db._conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }
    if migration is None or not required_tables.issubset(existing_tables):
        create_backup(db)
    _ensure_schema(db)
    _active_db = db
    accent = _read_setting(db, "premium_accent", DEFAULT_ACCENT)
    apply_accent(accent)

# تركيب صفحة طلبات الحجز داخل عملية البرنامج الرئيسية أيضًا.
try:
    from . import bookings

    bookings.install()
except Exception:
    pass
