"""hossgaming.userdelete — خانه «مسح المستخدم» في الإعدادات → إدارة المستخدمين.

الشاشة الأصلية تعرف توقف حساب بس («إيقاف»/«تفعيل»)، فالحسابات بتتراكم في
القائمة للأبد. المسح النهائي مش آمن هنا: ``cash_movements`` و``shifts``
و``session_deposits`` و``employee_product_withdrawals`` كلها تشير لـ
``users.id``، وكل تقارير الصندوق والورديات تعمل ``JOIN users`` — يعني حذف
مستخدم عنده سجلات كان هيشيل سجلاته من التقارير في صمت (وقاعدة البيانات هنا
مفعّلة ``PRAGMA foreign_keys = ON`` فالحذف نفسه بيرفض).

فالزر بيعمل الحاجة اللي ما بتضرش داتا السنتر:

* مستخدم ملوش أي سجل  → الحذف نهائي والصف بيطلع من الجدول ومن قاعدة البيانات.
* مستخدم عنده سجلات    → بيتحول لمحذوفين: بيختفي من القائمة، مش قادر يدخل،
  وكل حركاته ووردياته وفواتيره بتفضل مكانها بالظبط، وفيه زر يسترجعه.

الأضافة الوحيدة على القاعدة: عمود ``is_deleted`` على ``users`` وجدول
``user_delete_log`` — additive بالكامل، ولا صف موجود بيتغير أو بيتمسح.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

MODULE_NAME = "userdelete"

# the shipped table ends at «الصلاحيات» (index 8), so the new column sits right
# next to the other two action buttons.
ACTION_COLUMN = 9
ACTION_HEADER = "مسح"
COLUMN_FLOOR = 40
ADD_BUTTON_TEXT = "إضافة مستخدم"
ENTRY_TEXT = "المستخدمون المحذوفون"
ROLE_OWNER = "owner"

# (table, column, ما يمثله السجل للسنتر) — أي عدد غير صفري هنا يمنع الحذف
# النهائي لأن التقارير الأصلية تعمل JOIN مع users على الأعمدة دي.
HISTORY = (
    ("cash_movements", "user_id", "حركة في صندوق يوم"),
    ("cash_movements", "beneficiary_id", "سلفة أو صنف مسجل له"),
    ("shifts", "user_id", "وردية"),
    ("session_deposits", "user_id", "دفعة على جلسة"),
    ("employee_product_withdrawals", "employee_id", "تسليم أصناف له"),
    ("employee_product_withdrawals", "actor_id", "تسليم أصناف سجله"),
    ("session_time_log", "user_id", "تسجيل تعديل وقت بداية"),
)

LIST_SQL = ("SELECT id, username, display_name, role, is_active, phone, salary "
            "FROM users WHERE is_deleted = 0 ORDER BY id")

ARCHIVE_TEXT = (
    "المستخدم ده عليه سجلات (%s)، والسجلات دي مرتبطة باسمه في تقارير الصندوق "
    "والورديات.\n\n"
    "هيختفي من قائمة المستخدمين ومش هيقدر يدخل البرنامج، وكل سجلاته السابقة هتفضل "
    "محفوظة زي ما هي زي ما بتظهر في التقارير. يقدر يرجع من زر «%s».\n\n"
    "هل تريد المتابعة؟"
)
HARD_TEXT = (
    "المستخدم ده ملوش أي حركة أو وردية أو تسليم أصناف، فمسحه لن يغيّر أي رقم في "
    "التقارير.\n\n"
    "هيُحذف الحساب نهائياً مع كلمة مروره وصلاحياته ولن يمكن استرجاعه. "
    "هل تريد المتابعة؟"
)


def _log(*parts: object) -> None:
    if "--userdelete-log" in sys.argv:
        print("[userdelete]", *parts, file=sys.stderr, flush=True)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def _pretty_date(value) -> str:
    text = str(value or "")
    try:
        return datetime.strptime(text[:19], "%Y-%m-%dT%H:%M:%S").strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return text or "—"


def _settings():
    return sys.modules.get("hossgaming.pages.settings")


def _db_error(text: str) -> Exception:
    db_mod = sys.modules.get("hossgaming.db")
    error = getattr(db_mod, "DatabaseError", None)
    return error(text) if error is not None else RuntimeError(text)


# ---------------------------------------------------------------------------
# قاعدة البيانات


def _has_flag(db) -> bool:
    try:
        return "is_deleted" in {row[1] for row in db._conn.execute("PRAGMA table_info(users)")}
    except Exception:
        return False


def ensure_schema(db) -> None:
    """Add the archive flag and the audit table; never rewrites an existing row."""
    if not _has_flag(db):
        db._conn.execute("ALTER TABLE users ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0")
    db._conn.execute(
        """CREATE TABLE IF NOT EXISTS user_delete_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            display_name TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT '',
            operator_id INTEGER,
            operator_name TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL)"""
    )
    db._conn.commit()


def history(db, user_id: int) -> list[tuple[str, int]]:
    """Which shop records still point at this account, and how many."""
    found: list[tuple[str, int]] = []
    for table, column, label in HISTORY:
        try:
            count = db._conn.execute(
                f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", (int(user_id),)
            ).fetchone()[0]
        except sqlite3.Error:
            # a table this shop never created must not freeze the button
            continue
        if count:
            found.append((label, int(count)))
    return found


def active_owner_count(db) -> int:
    sql = "SELECT COUNT(*) FROM users WHERE role = ? AND is_active = 1"
    if _has_flag(db):
        sql += " AND is_deleted = 0"
    try:
        return int(db._conn.execute(sql, (ROLE_OWNER,)).fetchone()[0])
    except sqlite3.Error:
        return 0


def _audit(db, row, mode: str, detail: str, operator) -> None:
    db._conn.execute(
        "INSERT INTO user_delete_log ("
        " user_id, username, display_name, role, mode, detail, operator_id, operator_name, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (int(row["id"]), str(row["username"] or ""), str(row["display_name"] or ""),
         str(row["role"] or ""), mode, detail,
         int(operator.id) if operator is not None and getattr(operator, "id", None) is not None else None,
         str(getattr(operator, "display_name", "") or ""), _now()),
    )


def _schema(db, action: str) -> None:
    """``ensure_schema`` for a write path, with the viewer's refusal spelled out."""
    try:
        ensure_schema(db)
    except sqlite3.OperationalError as exc:
        raise _write_error(exc, action) from exc


def _write_error(exc: Exception, action: str) -> Exception:
    text = str(exc).lower()
    if "readonly" in text or "query_only" in text or "read only" in text:
        return _db_error(f"لا يمكن {action} من جهاز المتابعة؛ البيانات للقراءة فقط.")
    return _db_error(f"تعذر {action}: {exc}")


def delete_user(self, user_id, operator=None) -> dict:
    """Remove an account — permanently when it has no history, archived when it does."""
    _schema(self, "مسح المستخدم")
    uid = int(user_id)
    row = self._conn.execute(
        "SELECT id, username, display_name, role, is_active, is_deleted FROM users WHERE id = ?",
        (uid,),
    ).fetchone()
    if row is None:
        raise _db_error("المستخدم غير موجود.")
    if int(row["is_deleted"] or 0) == 1:
        raise _db_error("المستخدم مسحون بالفعل.")

    counts = history(self, uid)
    detail = "؛ ".join(f"{label} ×{n}" for label, n in counts)
    try:
        self._conn.execute("BEGIN IMMEDIATE")
        if counts:
            mode = "archive"
            self._conn.execute("UPDATE users SET is_deleted = 1, is_active = 0 WHERE id = ?", (uid,))
        else:
            mode = "hard"
            # employee_permissions cascades, but an old database may not have the
            # constraint — clear it explicitly so nothing is left pointing here.
            self._conn.execute("DELETE FROM employee_permissions WHERE user_id = ?", (uid,))
            self._conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        _audit(self, row, mode, detail, operator)
        self._conn.commit()
    except sqlite3.IntegrityError as exc:
        self._conn.rollback()
        raise _db_error(f"تعذر مسح المستخدم لأن سجلاته مرتبطة ببيانات أخرى: {exc}") from exc
    except sqlite3.OperationalError as exc:
        self._conn.rollback()
        raise _write_error(exc, "مسح المستخدم") from exc
    _log("deleted", uid, mode, detail)
    return {"mode": mode, "user": dict(row), "history": counts, "detail": detail}


def restore_user(self, user_id, operator=None) -> dict:
    """Bring an archived account back; it stays stopped until the owner enables it."""
    _schema(self, "استرجاع المستخدم")
    uid = int(user_id)
    row = self._conn.execute(
        "SELECT id, username, display_name, role, is_active, is_deleted FROM users "
        "WHERE id = ? AND is_deleted = 1",
        (uid,),
    ).fetchone()
    if row is None:
        raise _db_error("المستخدم غير موجود في قائمة المحذوفين.")
    try:
        self._conn.execute("BEGIN IMMEDIATE")
        self._conn.execute("UPDATE users SET is_deleted = 0 WHERE id = ?", (uid,))
        _audit(self, row, "restore", "استرجاع من قائمة المحذوفين", operator)
        self._conn.commit()
    except sqlite3.OperationalError as exc:
        self._conn.rollback()
        raise _write_error(exc, "استرجاع المستخدم") from exc
    return dict(row)


def list_deleted(self) -> list:
    try:
        ensure_schema(self)
    except sqlite3.Error:
        pass  # a viewer on an unmigrated snapshot simply has nothing to show
    return self._conn.execute(
        "SELECT id, username, display_name, role, phone, salary, deleted_at FROM ("
        " SELECT u.*, (SELECT l.created_at FROM user_delete_log l"
        "             WHERE l.user_id = u.id AND l.mode = 'archive'"
        "             ORDER BY l.id DESC LIMIT 1) AS deleted_at"
        " FROM users u WHERE u.is_deleted = 1) ORDER BY id"
    ).fetchall()


def _install_db_methods(db_mod) -> bool:
    cls = db_mod.Database
    if hasattr(cls, "delete_user"):
        return False
    original_list = cls.list_users

    def list_users(self):
        # the shipped screen only ever lists this; hide the archived accounts
        if _has_flag(self):
            try:
                return self._conn.execute(LIST_SQL).fetchall()
            except sqlite3.Error:
                pass
        return original_list(self)

    cls.list_users = list_users
    cls.delete_user = delete_user
    cls.restore_user = restore_user
    cls.list_deleted = list_deleted
    cls.user_history = history
    return True


# ---------------------------------------------------------------------------
# الواجهة


def _block_reason(page, uid: int, role: str, owners: int) -> str:
    user = getattr(page, "user", None)
    if user is None or not _may_manage(user):
        return "لا تملك صلاحية مسح المستخدمين."
    if int(uid) == int(getattr(user, "id", -1)):
        return "لا يمكنك مسح حسابك الحالي."
    if role == ROLE_OWNER and owners <= 1:
        return "لا يمكن مسح آخر مالك نشط في النظام."
    return ""


def _may_manage(user) -> bool:
    """``can_manage_users`` is a method, ``is_owner`` a property — accept both."""
    for name in ("can_manage_users", "is_owner"):
        flag = getattr(user, name, None)
        if callable(flag):
            flag = flag()
        if flag is not None:
            return bool(flag)
    return False


def _ensure_column(table) -> None:
    header = table.horizontalHeader()
    if table.columnCount() <= ACTION_COLUMN:
        table.insertColumn(ACTION_COLUMN)
        table.setHorizontalHeaderItem(ACTION_COLUMN, QTableWidgetItem(ACTION_HEADER))
        neighbour = table.horizontalHeaderItem(ACTION_COLUMN - 1)
        if neighbour is not None:
            table.horizontalHeaderItem(ACTION_COLUMN).setTextAlignment(neighbour.textAlignment())
        header.setSectionResizeMode(ACTION_COLUMN, QHeaderView.ResizeMode.ResizeToContents)
    # The shipped table pins every column to 141px, so ten of them overflow the
    # card and «مسح» lands off-screen behind a scrollbar.  ResizeToContents is
    # already on for every column but cannot go below the section floor; with a
    # normal floor the whole row of ten hugs its own content instead.
    if header.minimumSectionSize() > COLUMN_FLOOR:
        header.setMinimumSectionSize(COLUMN_FLOOR)


def _fill(page, table) -> None:
    try:
        roles = {int(r[0]): str(r[1] or "") for r in page.db._conn.execute(
            "SELECT id, role FROM users")}
    except sqlite3.Error:
        roles = {}
    owners = active_owner_count(page.db)
    for index in range(table.rowCount()):
        item = table.item(index, 0)
        if item is None:
            continue
        try:
            uid = int(item.text())
        except ValueError:
            continue
        button = QPushButton(ACTION_HEADER)
        button.setProperty("kind", "danger")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        reason = _block_reason(page, uid, roles.get(uid, ""), owners)
        if reason:
            button.setEnabled(False)
            button.setToolTip(reason)
        else:
            button.clicked.connect(lambda checked=False, p=page, u=uid: _confirm_and_delete(p, u))
        table.setCellWidget(index, ACTION_COLUMN, button)


def _confirm_and_delete(page, uid: int) -> None:
    settings = _settings()
    db = getattr(page, "db", None)
    if settings is None or db is None:
        return
    role = ""
    try:
        found = db._conn.execute("SELECT role FROM users WHERE id = ?", (int(uid),)).fetchone()
        role = str(found[0]) if found is not None else ""
    except sqlite3.Error:
        pass
    blocked = _block_reason(page, uid, role, active_owner_count(db))
    if blocked:
        settings.show_error(page, blocked, "تعذر مسح المستخدم")
        return
    try:
        counts = db.user_history(uid)
    except sqlite3.Error:
        counts = []
    detail = "، ".join(f"{label} ×{n}" for label, n in counts)
    message = (ARCHIVE_TEXT % (detail, ENTRY_TEXT)) if counts else HARD_TEXT
    if not settings.ask_confirm(page, message, "تأكيد مسح المستخدم"):
        return
    try:
        result = db.delete_user(uid, getattr(page, "user", None))
    except Exception as exc:  # DatabaseError and anything the driver raises
        settings.show_error(page, str(exc), "تعذر مسح المستخدم")
        return
    page._refresh_users()
    name = result["user"]["display_name"] or result["user"]["username"]
    if result["mode"] == "archive":
        settings.show_info(
            page,
            f"تم مسح {name} من القائمة مع الاحتفاظ بكل سجلاته السابقة "
            f"({result['detail']}). يمكن استرجاعه من زر «{ENTRY_TEXT}» ثم تفعيله.",
            "تم المسح",
        )
    else:
        settings.show_info(page, f"تم مسح {name} نهائياً؛ لم تكن له أي سجلات سابقة.", "تم المسح")
    _log("ui delete", uid, result["mode"])


def _archived_dialog(page) -> None:
    settings = _settings()
    db = getattr(page, "db", None)
    if settings is None or db is None:
        return
    try:
        rows = db.list_deleted()
    except Exception as exc:
        settings.show_error(page, str(exc), "تعذر فتح قائمة المحذوفين")
        return

    dialog = QDialog(page.window())
    dialog.setWindowTitle(ENTRY_TEXT)
    dialog.setObjectName("UserDeleteArchivedDialog")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(12)

    note = QLabel("الحسابات الممسوحة لا تدخل البرنامج وتظهر في التقارير باسمها كما هي. "
                  "الاسترجاع يعيدها موقوفة حتى تفعّلها.")
    note.setWordWrap(True)
    layout.addWidget(note)

    table = QTableWidget(len(rows), 5)
    table.setHorizontalHeaderLabels(["الاسم الظاهر", "اسم المستخدم", "الدور", "تاريخ المسح", "إجراء"])
    for index, row in enumerate(rows):
        role = "مالك" if row["role"] == ROLE_OWNER else "موظف"
        for column, text in enumerate((row["display_name"], row["username"], role,
                                       _pretty_date(row["deleted_at"]))):
            table.setItem(index, column, QTableWidgetItem(str(text or "")))
        button = QPushButton("استرجاع")
        button.setProperty("kind", "primary")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, u=int(row["id"]): _restore(page, dialog, u))
        table.setCellWidget(index, 4, button)
    layout.addWidget(table)
    widgets = sys.modules.get("hossgaming.widgets")
    configure = getattr(widgets, "configure_table", None)
    if configure is not None:
        try:
            configure(table)  # the app's own table styling, nothing invented here
        except Exception as exc:
            _log("configure_table skipped:", exc)
    table.horizontalHeader().setMinimumSectionSize(COLUMN_FLOOR)
    for column in range(table.columnCount()):
        table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
    # ResizeToContents measures cell items, not the buttons put in a cell
    table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
    table.setColumnWidth(4, 120)

    close = QPushButton("إغلاق")
    close.setProperty("kind", "ghost")
    close.clicked.connect(dialog.accept)
    bar = QHBoxLayout()
    bar.addStretch(1)
    bar.addWidget(close)
    layout.addLayout(bar)

    dialog.resize(820, 420)
    try:  # the glass shell is what makes every window of the app look alike
        from . import glass

        glass.decorate(dialog)
    except Exception as exc:
        _log("glass decorate skipped:", exc)
    dialog.exec()


def _restore(page, dialog, uid: int) -> None:
    settings = _settings()
    try:
        row = page.db.restore_user(uid, getattr(page, "user", None))
    except Exception as exc:
        settings.show_error(page, str(exc), "تعذر الاسترجاع")
        return
    dialog.reject()
    page._refresh_users()
    settings.show_info(page,
                       f"تم استرجاع {row['display_name'] or row['username']}. "
                       "الحساب رجع موقوفاً؛ فعّله من قائمة المستخدمين لو مطلوب يدخل.",
                       "تم الاسترجاع")


def _holder_layout(layout, widget):
    """The layout — nested or not — that actually holds ``widget``."""
    if layout is None:
        return None
    if layout.indexOf(widget) >= 0:
        return layout
    for index in range(layout.count()):
        found = _holder_layout(layout.itemAt(index).layout(), widget)
        if found is not None:
            return found
    return None


def _entry_button(page) -> None:
    """Put «المستخدمون المحذوفون» beside the shipped «إضافة مستخدم»."""
    holder = getattr(page, "_userdelete_entry", None)
    if holder is not None and holder.parent() is not None:
        return
    add_button = next((b for b in page.findChildren(QPushButton) if b.text() == ADD_BUTTON_TEXT), None)
    if add_button is None or add_button.parentWidget() is None:
        return
    layout = _holder_layout(add_button.parentWidget().layout(), add_button)
    if layout is None:
        return
    button = QPushButton(ENTRY_TEXT)
    button.setProperty("kind", "ghost")
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(lambda checked=False, p=page: _archived_dialog(p))
    layout.insertWidget(layout.indexOf(add_button), button)
    page._userdelete_entry = button


def _count_entry(page) -> None:
    button = getattr(page, "_userdelete_entry", None)
    if button is None:
        return
    try:
        count = len(page.db.list_deleted())
    except Exception:
        count = 0
    button.setText(f"{ENTRY_TEXT} ({count})")
    button.setEnabled(hasattr(page.db, "list_deleted"))


def decorate(page) -> None:
    table = getattr(page, "users_table", None)
    if table is None:
        return
    try:
        _ensure_column(table)
        _fill(page, table)
        _entry_button(page)
        _count_entry(page)
    except Exception as exc:  # the shipped screen has to keep working either way
        _log("decorate failed:", exc)


def install() -> int:
    """Wrap the shipped settings page; it only exists after main_window loads."""
    settings = sys.modules.get("hossgaming.pages.settings")
    db_mod = sys.modules.get("hossgaming.db")
    if db_mod is not None:
        try:
            if _install_db_methods(db_mod):
                _log("db methods added")
        except Exception as exc:
            _log("db patch failed:", exc)
    page_class = getattr(settings, "SettingsPage", None) if settings is not None else None
    if page_class is None:
        _defer_until_page_exists()
        return 0
    if getattr(page_class, "_userdelete_patched", False):
        return 0
    if db_mod is None or not hasattr(db_mod.Database, "delete_user"):
        _defer_until_page_exists()
        return 0

    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            ensure_schema(self.db)
        except Exception as exc:
            _log("ensure_schema at build failed:", exc)
        decorate(self)

    page_class.__init__ = __init__
    page_class._userdelete_patched = True

    original_refresh = page_class._refresh_users

    def _refresh_users(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        decorate(self)
        return result

    page_class._refresh_users = _refresh_users
    _log("installed")
    return 1


def _defer_until_page_exists() -> None:
    """``pages.settings`` is only imported by hossgaming.main_window."""
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return
    state = {"tries": 0}

    def retry() -> None:
        state["tries"] += 1
        if install():
            return
        if state["tries"] < 40:
            QTimer.singleShot(250, retry)

    QTimer.singleShot(250, retry)
