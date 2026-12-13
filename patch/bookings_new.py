# -*- coding: utf-8 -*-
"""طلبات حجز العملاء: تاب مستقل في الديسكتوب + إشعار ويندوز + موافقة/رفض."""

from __future__ import annotations

import sys
from datetime import datetime
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

TAB_TITLE = "طلبات الحجز"
_WATCHER = None
_MAIN_CLASS = None


def _is_main(widget) -> bool:
    if _MAIN_CLASS is not None:
        try:
            return isinstance(widget, _MAIN_CLASS)
        except Exception:
            pass
    return widget.__class__.__name__ == "MainWindow"


def _log(message: str, exc: BaseException | None = None) -> None:
    try:
        from . import sync_client

        sync_client.log_debug(getattr(sys.modules.get("hossgaming.premium"), "_active_db", None),
                              f"[bookings] {message}", exc)
    except Exception:
        pass
    try:
        import os

        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.getcwd()
        with open(os.path.join(base, "bookings_debug.log"), "a", encoding="utf-8") as handle:
            handle.write(f"[bookings] {message}\n")
            if exc is not None:
                handle.write(f"{type(exc).__name__}: {exc}\n")
    except Exception:
        pass


def _client(db):
    from . import sync_client

    return sync_client.active_client_for(db) or sync_client.SyncClient(db)


def _rpc(db, name: str, payload: dict[str, Any]):
    client = _client(db)
    client.ensure_token()
    if not client.activated:
        client.activate()
    status, body = client._call(f"/rest/v1/rpc/{name}", payload)
    if status not in (200, 201, 204):
        text = json_text(body)
        raise RuntimeError(f"السحابة رفضت الطلب ({status}): {text}")
    if isinstance(body, dict):
        error = body.get("message") or body.get("error") or body.get("hint")
        if error:
            raise RuntimeError(str(error))
    return body


def json_text(value) -> str:
    try:
        import json

        return json.dumps(value, ensure_ascii=False)[:300]
    except Exception:
        return str(value)[:300]


def _local_time(value: str) -> str:
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def notifications_disabled() -> tuple[bool, str]:
    """(مقفولة؟, شرح للمستخدم)."""
    if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
        return True, "إشعارات النظام غير متاحة. شغّل التطبيق من سطح المكتب وتأكد أن أيقونته ظاهرة."
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\PushNotifications",
        ) as key:
            try:
                enabled, _ = winreg.QueryValueEx(key, "ToastEnabled")
                if int(enabled) == 0:
                    return True, (
                        "إشعارات ويندوز مقفولة. افتح: الإعدادات ← النظام ← الإشعارات، "
                        "وشغّل إشعارات «WE Gaming»."
                    )
            except FileNotFoundError:
                pass
    except Exception:
        pass
    return False, ""


class BookingsPage(QWidget):
    def __init__(self, db, window=None, parent=None) -> None:
        super().__init__(parent)
        self.db = db
        self.window = window
        self.rows: list[dict[str, Any]] = []
        self._seen: set[str] = set()
        self._first_load = True
        self._notify_ok = True
        self._build()
        self._tray = self._make_tray()
        self.refresh()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(12_000)

    # -------- الواجهة --------
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel("طلبات الحجز من العملاء", self)
        title.setObjectName("PageTitle")
        self.badge = QLabel("0 منتظر", self)
        self.badge.setObjectName("BookingBadge")
        self.badge.setStyleSheet(
            "QLabel#BookingBadge{background:#b45309;color:#fff;border-radius:10px;"
            "padding:4px 10px;font-weight:800;}"
        )
        refresh = QPushButton("تحديث", self)
        refresh.setProperty("kind", "ghost")
        refresh.clicked.connect(self.refresh)
        head.addWidget(title)
        head.addWidget(self.badge)
        head.addStretch(1)
        head.addWidget(refresh)
        outer.addLayout(head)

        self.warning = QLabel("", self)
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet(
            "background:#7c2d12;color:#ffedd5;border:1px solid #fb923c;"
            "border-radius:10px;padding:8px;"
        )
        self.warning.hide()
        outer.addWidget(self.warning)

        self.hint = QLabel(
            "الموافقة تنشئ جلسة حقيقية في الديسكتوب. الرفض يقفل الطلب بدون أي جلسة.",
            self,
        )
        self.hint.setWordWrap(True)
        outer.addWidget(self.hint)

        self.table = QTableWidget(self)
        self.table.setColumnCount(6)
        self.table.setHorizontalHeaderLabels(
            ["الاسم", "التليفون", "الأوضة", "وقت الحجز", "المدة", ""]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        outer.addWidget(self.table, 1)

        self.empty = QLabel("لا توجد طلبات منتظرة.", self)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.empty)

    def _make_tray(self):
        try:
            icon = self.window.windowIcon() if self.window is not None else QIcon()
            if icon.isNull():
                app = QApplication.instance()
                icon = app.windowIcon() if app is not None else QIcon()
            tray = QSystemTrayIcon(icon, self)
            tray.setToolTip("WE Gaming — طلبات الحجز")
            tray.show()
            return tray
        except Exception as exc:
            _log("tray unavailable", exc)
            return None

    # -------- البيانات --------
    def refresh(self) -> None:
        client = _client(self.db)
        try:
            branch = client.meta("branch_id")
            if not branch:
                self._show_error("الجهاز غير مربوط بفرع. اربط المزامنة أولًا.")
                return
            body = _rpc(self.db, "branch_booking_requests", {"p_branch_id": branch})
            rows = body if isinstance(body, list) else []
            self._show_error("")
            self.rows = [row for row in rows if isinstance(row, dict)]
            import json

            client.set_meta("booking_requests_cache", json.dumps(self.rows, ensure_ascii=False))
            self._render()
            self._maybe_notify()
        except Exception as exc:
            _log("refresh failed", exc)
            rows = []
            try:
                import json

                cached = client.meta("booking_requests_cache")
                if cached:
                    value = json.loads(cached)
                    if isinstance(value, list):
                        rows = [row for row in value if isinstance(row, dict)]
            except Exception:
                rows = []
            if rows:
                self.rows = rows
                self._render()
                self._show_error(f"آخر طلبات محفوظة. تعذر التحديث: {type(exc).__name__}: {exc}")
            else:
                self._show_error(f"تعذر تحميل الطلبات: {type(exc).__name__}: {exc}")

    def _render(self) -> None:
        self.table.setRowCount(len(self.rows))
        for index, row in enumerate(self.rows):
            values = [
                str(row.get("customer_name") or ""),
                str(row.get("phone") or ""),
                str(row.get("room_name") or ""),
                _local_time(str(row.get("start_at") or "")),
                "مفتوح" if int(row.get('minutes') or 0) == 0
                else f"{int(row.get('minutes') or 60)} دقيقة",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(index, column, item)

            actions = QWidget(self.table)
            layout = QHBoxLayout(actions)
            layout.setContentsMargins(2, 2, 2, 2)
            layout.setSpacing(4)
            approve = QPushButton("موافقة")
            approve.setProperty("kind", "primary")
            approve.clicked.connect(lambda _=False, item=row: self._decide(item, "approved"))
            reject = QPushButton("رفض")
            reject.setProperty("kind", "danger")
            reject.clicked.connect(lambda _=False, item=row: self._decide(item, "rejected"))
            layout.addWidget(approve)
            layout.addWidget(reject)
            self.table.setCellWidget(index, 5, actions)

        count = len(self.rows)
        self.badge.setText(f"{count} منتظر")
        self.empty.setVisible(count == 0)
        self.table.setVisible(count > 0)
        self._set_nav_badge(count)

    def _set_nav_badge(self, count: int) -> None:
        for button in getattr(self.window, "nav_buttons", []) or []:
            if getattr(button, "_booking_nav", False):
                button.setText(f"{TAB_TITLE} ({count})" if count else TAB_TITLE)

    def _show_error(self, message: str) -> None:
        self.warning.setText(message)
        self.warning.setVisible(bool(message))
        if message:
            return
        disabled, explanation = notifications_disabled()
        self._notify_ok = not disabled
        self.warning.setText(explanation)
        self.warning.setVisible(disabled)

    def _maybe_notify(self) -> None:
        current = {str(row.get("id") or row.get("client_ref")) for row in self.rows}
        if not self._first_load:
            fresh = [row for row in self.rows if str(row.get("id") or row.get("client_ref")) not in self._seen]
            if fresh and self._notify_ok and self._tray is not None:
                first = fresh[0]
                title = "طلب حجز جديد"
                body = (
                    f"{first.get('customer_name') or 'عميل'} · "
                    f"{first.get('room_name') or 'أوضة'} · "
                    f"{_local_time(str(first.get('start_at') or ''))}"
                )
                try:
                    self._tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Information, 12_000)
                except Exception as exc:
                    _log("showMessage failed", exc)
                try:
                    import winsound

                    winsound.PlaySound(
                        "SystemNotification",
                        winsound.SND_ALIAS | winsound.SND_ASYNC,
                    )
                except Exception:
                    pass
        self._seen = current
        self._first_load = False

    # -------- القرار --------
    def _decide(self, row: dict[str, Any], decision: str) -> None:
        request_id = str(row.get("id") or "")
        if not request_id:
            return
        try:
            if decision == "approved":
                self._create_session(row)
            _rpc(self.db, "decide_booking_request", {
                "p_request_id": request_id,
                "p_status": decision,
            })
            from . import sync_client

            sync_client.log_debug(
                self.db,
                f"[bookings] request {request_id} {decision}",
            )
        except Exception as exc:
            _log(f"{decision} failed", exc)
            self._show_error(f"تعذر تنفيذ القرار: {type(exc).__name__}: {exc}")
            return
        self.refresh()

    def _create_session(self, row: dict[str, Any]) -> None:
        from . import oplog, sync_client

        local_id = row.get("device_local_id")
        device = self.db._conn.execute(
            "SELECT * FROM devices WHERE id = ?", (local_id,)
        ).fetchone() if local_id is not None else None
        if device is None:
            raise RuntimeError("الأوضة مش موجودة في الديسكتوب. زامن الأوض أولًا.")
        if bool(device["maintenance"]):
            raise RuntimeError("الأوضة في الصيانة.")
        shift = self.db._conn.execute(
            "SELECT id FROM shifts WHERE status = 'open' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if shift is None:
            raise RuntimeError("افتح وردية أولًا عشان الموافقة تنشئ جلسة.")

        start = _local_time(str(row.get("start_at") or ""))
        existing = self.db._conn.execute(
            "SELECT id FROM sessions WHERE device_id = ? AND customer_name = ? "
            "AND started_at = ? AND status = 'running' LIMIT 1",
            (device["id"], str(row.get("customer_name") or ""), start),
        ).fetchone()
        if existing is not None:
            return
        session_id = None
        with oplog.operation(self.db, "session_open", payload={
            "source": "customer_booking",
            "request_id": row.get("id"),
            "device_id": device["id"],
        }):
            cursor = self.db._conn.execute(
                """INSERT INTO sessions(
                    device_id, hourly_rate, started_at, resumed_at,
                    accumulated_seconds, ended_at, status, charge,
                    included_in_sale_id, shift_id, collected, booking_type,
                    duration_seconds, customer_name, fixed_charge,
                    device_name_snapshot, player_count
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    device["id"], device["hourly_rate"], start, start,
                    0, None, "running", 0, None, shift["id"], 0, "hourly",
                    0, str(row.get("customer_name") or ""), 0,
                    device["name"], 1,
                ),
            )
            session_id = int(cursor.lastrowid)
            self.db._conn.execute(
                """INSERT INTO device_tabs(
                    device_id, session_id, opened_at, closed_at, status,
                    sale_id, device_name_snapshot
                ) VALUES(?,?,?,?,?,?,?)""",
                (device["id"], session_id, start, None, "open", None, device["name"]),
            )
        try:
            sync_client.active_client_for(self.db).request_sync()
        except Exception:
            pass
        _log(f"session {session_id} created for booking {row.get('id')}")


def _add_page(window) -> None:
    try:
        if getattr(window, "_booking_page", None) is not None:
            return
        stack = getattr(window, "stack", None)
        if stack is None:
            _log("main window has no stack")
            return
        page = BookingsPage(window.db, window, window)
        index = stack.addWidget(page)
        window._booking_page = page

        try:
            if isinstance(window.page_ids_by_index, list):
                window.page_ids_by_index.append("bookings")
                window.page_labels_by_index.append(TAB_TITLE)
            else:
                window.page_ids_by_index[index] = "bookings"
                window.page_labels_by_index[index] = TAB_TITLE
        except Exception:
            pass

        sidebar = window.findChild(QFrame, "Sidebar")
        if sidebar is not None and sidebar.layout() is not None:
            layout = sidebar.layout()
            button = QPushButton(TAB_TITLE, sidebar)
            button.setProperty("nav", True)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button._booking_nav = True
            button.clicked.connect(lambda: stack.setCurrentIndex(index))
            stack.currentChanged.connect(lambda current: button.setChecked(current == index))
            layout.insertWidget(max(1, layout.count() - 2), button)
            if isinstance(getattr(window, "nav_buttons", None), list):
                window.nav_buttons.append(button)
        _log("booking page added")
        import os

        if os.environ.get("WEG_BOOKINGS_VIEW") == "1":
            QTimer.singleShot(3000, lambda: stack.setCurrentIndex(index))
    except Exception as exc:  # noqa: BLE001
        _log("add booking page failed", exc)


def _scan_existing(tries: int = 300) -> None:
    try:
        app = QApplication.instance()
        if app is not None:
            widgets = app.allWidgets()
            if tries % 10 == 0:
                _log(f"scan {tries}: {sorted({w.__class__.__name__ for w in widgets})}")
            for widget in widgets:
                if _is_main(widget):
                    _add_page(widget)
        if tries > 0:
            QTimer.singleShot(1000, lambda: _scan_existing(tries - 1))
    except Exception as exc:  # noqa: BLE001
        _log("scan existing failed", exc)


class _Watcher(QObject):
    def eventFilter(self, watched, event):
        try:
            if event.type() in (QEvent.Type.Show, QEvent.Type.Polish) \
                    and _is_main(watched):
                _add_page(watched)
        except Exception as exc:  # noqa: BLE001
            _log("watcher failed", exc)
        return False


def _install_watcher() -> None:
    global _WATCHER
    app = QApplication.instance()
    if app is None or _WATCHER is not None:
        return
    _WATCHER = _Watcher()
    app.installEventFilter(_WATCHER)
    _log("watcher installed")


def attach_later() -> None:
    _install_watcher()
    _scan_existing(0)
    QTimer.singleShot(1000, _scan_existing)


def install() -> None:
    module = sys.modules.get("hossgaming.main_window")
    if module is None:
        try:
            from . import main_window as module  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            _log("main_window import failed", exc)
            return
    global _MAIN_CLASS
    cls = getattr(module, "MainWindow", None) if module is not None else None
    _MAIN_CLASS = cls
    _log(f"install called module={module!r} cls={cls!r}")
    if cls is None:
        return

    attach_later()
    _install_watcher()

    # ReportsPage is always built inside MainWindow after login. عند إنشائها
    # تكون نافذة main والـ stack جاهزين، فنضيف الصفحة من غير الاعتماد على timer.
    reports_module = sys.modules.get("hossgaming.pages.reports")
    if reports_module is None:
        try:
            from .pages import reports as reports_module  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            _log("reports import failed", exc)
            reports_module = None
    reports_cls = getattr(reports_module, "ReportsPage", None) if reports_module is not None else None
    _log(f"reports module={reports_module!r} cls={reports_cls!r}")
    if reports_cls is not None and not getattr(reports_cls, "_bookings_hook", False):
        reports_cls._bookings_hook = True
        reports_init = getattr(reports_cls, "__init__", None)
        if callable(reports_init):
            def reports_init_wrapper(self, *args, **kwargs):
                reports_init(self, *args, **kwargs)
                QTimer.singleShot(0, lambda: _add_page(self.window()))

            reports_init_wrapper.__name__ = "__init__"
            reports_cls.__init__ = reports_init_wrapper

    if getattr(cls, "_bookings_installed", False):
        return
    cls._bookings_installed = True
    original_init = getattr(cls, "__init__", None)
    if not callable(original_init):
        return

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        _add_page(self)

    __init__.__name__ = "__init__"
    cls.__init__ = __init__

    original_show = getattr(cls, "showEvent", None)

    def showEvent(self, event):  # noqa: N802
        if callable(original_show):
            original_show(self, event)
        _add_page(self)

    cls.showEvent = showEvent
