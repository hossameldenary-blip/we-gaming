"""قسم «QR Live Orders» جوّا البرنامج (``hossgaming.qrorders``) — المرحلة ٤.

اللي بيتعمل هنا:
* شاشة طلبات QR فيها كل الأعمدة المطلوبة: رقم الطلب، الأوضة، رقم الجلسة، وقت
  الطلب، الأصناف بكميات وأسعارها، الإجمالي، ملاحظة العميل، والحالة.
* تغيير الحالة (جديد ← مقبول ← بيتحضر ← جاهز ← اتسلّم، أو رفض/إلغاء) بيمشي
  بالكامل على ``qrdata.set_order_status`` — وده نفس المسار اللي بترحّل الطلب
  لحساب الأوضة عن ``add_device_tab_item`` بتاعة البرنامج، بخصم المخزون مرة
  واحدة وبيفرض على نفس الفاتورة الموجودة أصلاً. مافيش نظام فواتير أو مخزون تاني.
* وضع القبول Manual / Auto من الإعدادات؛ الـ auto بيقبل من غير ما يكرّر السطر.
* قفل أوضة وفيها طلبات معلقة = تنبيه للموظف قبل الإغلاق، والمعلق بيلغى نفسه
  بعد الإغلاق من غير أي شحن ومن غير أي حذف.
* الشاشة دي جزء من إدارة QR: المفتاح الرئيسي مطفي → الزرار والصفحة مختفيين.
"""

from __future__ import annotations

import sys
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

MODULE_NAME = "qrorders"
PAGE_ID = "qr"
PAGE_LABEL = "طلبات QR"
NAV_ICON = "store"
REFRESH_MS = 2000
TABLE_LIMIT = 300
CLOSE_REASON = "room_closed"

_status_names: dict[str, str] = {}
_action_names: dict[str, str] = {}


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def data():
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            from . import qrdata as module
        except Exception:
            return None
    return module


def flow():
    module = sys.modules.get("hossgaming.qrflow")
    if module is None:
        try:
            from . import qrflow as module
        except Exception:
            return None
    return module


def net():
    module = sys.modules.get("hossgaming.qrnet")
    if module is None:
        try:
            from . import qrnet as module
        except Exception:
            return None
    return module


def _labels() -> tuple[dict[str, str], dict[str, str]]:
    """تسمية الحالات وأزرار الإجراءات من طبقة البيانات نفسها."""
    module = data()
    if not _status_names and module is not None:
        _status_names.update({
            module.ORDER_NEW: "جديد",
            module.ORDER_ACCEPTED: "مقبول",
            module.ORDER_PREPARING: "بيتحضر",
            module.ORDER_READY: "جاهز",
            module.ORDER_DELIVERED: "اتسلّم",
            module.ORDER_REJECTED: "مرفوض",
            module.ORDER_CANCELLED: "ملغي",
        })
        _action_names.update({
            module.ORDER_ACCEPTED: "قبول",
            module.ORDER_PREPARING: "بيتحضر",
            module.ORDER_READY: "جاهز",
            module.ORDER_DELIVERED: "تسليم",
            module.ORDER_REJECTED: "رفض",
            module.ORDER_CANCELLED: "إلغاء",
        })
    return _status_names, _action_names


def _title(text: str) -> QLabel:
    try:
        from .widgets import SectionTitle

        return SectionTitle(text)
    except Exception:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label


def _confirm(parent, message: str, title: str) -> bool:
    try:
        from .theme import ask_confirm

        return bool(ask_confirm(parent, message, title))
    except Exception as exc:
        _log("ask_confirm unavailable:", exc)
        return True


def _error(parent, message: str) -> None:
    try:
        from .theme import show_error

        show_error(parent, message, "طلب QR")
    except Exception as exc:
        _log("show_error failed:", exc)


def _short_time(stamp: str) -> str:
    text = str(stamp or "")
    try:
        return datetime.fromisoformat(text).strftime("%d/%m %H:%M")
    except ValueError:
        return text[:16]


def _device_id_of(args, kwargs):
    for key in ("device_id", "from_device_id"):
        if key in kwargs and kwargs[key] is not None:
            try:
                return int(kwargs[key])
            except (TypeError, ValueError):
                return None
    if args:
        try:
            return int(args[0])
        except (TypeError, ValueError):
            return None
    return None


class QrOrdersPage(QWidget):
    """لوحة الطلبات الحيّة: فلترة + جدول + أزرار حالة لكل طلب."""

    COLUMNS = ("رقم الطلب", "الأوضة", "الجلسة", "وقت الطلب", "الأصناف",
               "الإجمالي", "ملاحظة العميل", "الحالة", "إجراء")

    def __init__(self, db, user=None) -> None:
        super().__init__()
        self.db = db
        self.user = user
        self.setObjectName("QrOrdersPage")
        self._signature: tuple = ()
        self._status_filter = QComboBox()
        self._room_filter = QComboBox()
        self._summary = QLabel("—")
        self._connection = QLabel("—")
        self._table = QTableWidget(0, len(self.COLUMNS))
        self._build()
        self.reload(True)

    # -- البناء --------------------------------------------------------------

    def _build(self) -> None:
        module = data()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        layout.addWidget(_title("QR Live Orders — الطلبات الواردّة من الموبايل"))

        hint = QLabel("كل طلب بيظهر هنا بأوضته ورقم جلسته. «قبول» هو اللي بينزّله "
                      "على حساب الأوضة ويخصم من المخزون — مرة واحدة بس.")
        hint.setObjectName("QrOrdersHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(QLabel("الحالة:"))
        names, _ = _labels()
        self._status_filter.addItem("المعلقة (جديد)", (module.ORDER_NEW,)
                                    if module else ())
        self._status_filter.addItem("كل الطلبات", ())
        if module is not None:
            for status in module.ORDER_STATUSES[1:]:
                self._status_filter.addItem(names.get(status, status), (status,))
        self._status_filter.currentIndexChanged.connect(lambda _=None: self.reload(True))
        row.addWidget(self._status_filter)

        row.addWidget(QLabel("الأوضة:"))
        self._room_filter.addItem("كل الأوض", 0)
        self._room_filter.currentIndexChanged.connect(lambda _=None: self.reload(True))
        row.addWidget(self._room_filter)

        refresh = QPushButton("تحديث")
        refresh.clicked.connect(lambda _=None: self.reload(True))
        row.addWidget(refresh)
        row.addStretch(1)
        layout.addLayout(row)

        table = self._table
        table.setObjectName("QrOrdersTable")
        table.setColumnCount(len(self.COLUMNS))
        table.setHorizontalHeaderLabels(list(self.COLUMNS))
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectRows)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.setWordWrap(True)
        header = table.horizontalHeader()
        header.setSectionResizeMode(4, QHeaderView.Stretch)
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        for column in (0, 1, 2, 3, 5, 7, 8):
            header.setSectionResizeMode(column, QHeaderView.ResizeToContents)
        layout.addWidget(table, 1)

        footer = QHBoxLayout()
        footer.addWidget(self._summary)
        footer.addStretch(1)
        footer.addWidget(self._connection)
        layout.addLayout(footer)

    # -- البيانات ------------------------------------------------------------

    def _rooms(self) -> list[tuple[int, str]]:
        try:
            rows = self.db._conn.execute(
                "SELECT id, name FROM devices WHERE is_active = 1 "
                "AND is_archived = 0 ORDER BY name COLLATE NOCASE").fetchall()
        except Exception:
            return []
        return [(int(row[0]), str(row[1])) for row in rows]

    def _sync_rooms(self) -> None:
        rooms = self._rooms()
        current = self._room_filter.currentData()
        self._room_filter.blockSignals(True)
        self._room_filter.clear()
        self._room_filter.addItem("كل الأوض", 0)
        for device_id, name in rooms:
            self._room_filter.addItem(name, device_id)
        if current:
            index = self._room_filter.findData(current)
            if index >= 0:
                self._room_filter.setCurrentIndex(index)
        self._room_filter.blockSignals(False)

    def _signature_of(self, orders: list[dict], statuses, room_id) -> tuple:
        return (tuple((int(order["id"]), str(order["status"]),
                       str(order["updated_at"])) for order in orders),
                tuple(statuses), int(room_id or 0), len(orders))

    def reload(self, force: bool = False) -> int:
        module = data()
        if module is None:
            self._summary.setText("نظام الطلب مش مركّب")
            return 0
        try:
            statuses = self._status_filter.currentData() or ()
            room_id = self._room_filter.currentData() or 0
            self._sync_rooms()
            orders = module.list_orders(self.db, statuses=tuple(statuses),
                                        limit=TABLE_LIMIT)
            if room_id:
                orders = [o for o in orders if int(o["device_id"]) == int(room_id)]
            signature = self._signature_of(orders, statuses, room_id)
            if not force and signature == self._signature:
                self._update_footer(module, orders)
                return len(orders)
            self._signature = signature
            self._populate(module, orders)
            self._update_footer(module, orders)
            return len(orders)
        except Exception as exc:
            _log("reload failed:", exc)
            self._summary.setText(f"تعذّر تحديث الطلبات: {exc}")
            return 0

    def _populate(self, module, orders: list[dict]) -> None:
        names, actions = _labels()
        table = self._table
        table.setRowCount(len(orders))
        for row, order in enumerate(orders):
            order_id = int(order["id"])
            items = module.order_items(self.db, order_id)
            lines = "، ".join(f"{item['product_name']} ×{int(item['quantity'])} "
                              f"@ {float(item['unit_price']):.2f}" for item in items)
            values = (
                f"#{order_id}",
                module.device_name(self.db, int(order["device_id"])),
                str(order["session_id"] if order["session_id"] is not None
                    else order["qr_session_id"]),
                _short_time(order["created_at"]),
                lines or "—",
                f"{money(order['total']):.2f}",
                str(order["note"] or "—"),
                names.get(str(order["status"]), str(order["status"])),
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter
                                      if column in (4, 6) else
                                      Qt.AlignCenter)
                table.setItem(row, column, cell)
            table.setCellWidget(row, len(self.COLUMNS) - 1,
                                self._actions_cell(module, order, actions))

    def _actions_cell(self, module, order: dict, actions: dict) -> QWidget:
        holder = QWidget()
        layout = QHBoxLayout(holder)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(4)
        current = str(order["status"])
        for status in module.TRANSITIONS.get(current, ()):
            button = QPushButton(actions.get(status, status))
            button.setObjectName("QrActionButton")
            button.setFixedHeight(26)
            button.clicked.connect(
                lambda _=None, order_id=int(order["id"]), to=status: self.act(order_id, to))
            layout.addWidget(button)
        if not layout.count():
            layout.addWidget(QLabel("—"))
        layout.addStretch(1)
        return holder

    def _update_footer(self, module, orders: list[dict]) -> None:
        pending = [o for o in orders if str(o["status"]) == module.ORDER_NEW]
        value = sum(money(o["total"]) for o in pending)
        self._summary.setText(f"المعلق: {len(pending)} طلب — {value:.2f} ج")
        network = net()
        if network is None:
            self._connection.setText("الشبكة: مش متاحة")
            return
        try:
            self._connection.setText(f"الشبكة: {network.connection_message(self.db)}")
        except Exception as exc:
            self._connection.setText(f"الشبكة: — ({exc})")

    # -- الإجراءات -----------------------------------------------------------

    def act(self, order_id: int, status: str) -> bool:
        module = data()
        if module is None:
            return False
        try:
            module.set_order_status(self.db, order_id, status, user=self.user)
        except module.OrderError as exc:
            _error(self, exc.message)
            self.reload(True)
            return False
        except Exception as exc:
            _log("set_order_status failed:", exc)
            _error(self, f"تعذّر تحديث الطلب: {exc}")
            self.reload(True)
            return False
        hooks = flow()
        if hooks is not None:
            try:
                hooks.hooks().order_posted.emit({"order_id": order_id,
                                                 "status": status})
            except Exception as exc:
                _log("order_posted emit failed:", exc)
        self.reload(True)
        return True


def money(value) -> float:
    return round(float(value or 0.0), 2)


class Coordinator(QObject):
    """يستمع لإشارات سيرفر الطلبات ويطبّق سياسة القبول في خيط الواجهة."""

    def __init__(self) -> None:
        super().__init__()
        self.pages: list[QrOrdersPage] = []
        self.db = None
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.tick)
        self._installed_hook = False

    def bind_db(self, db) -> None:
        """القاعدة بتتبعت أول ما الصفحة تتعمل: القبول التلقائي شغال حتى لو
        الموظف على شاشة تانية والصفحة مختفية."""
        self.db = db

    def attach(self, page: QrOrdersPage) -> None:
        if page not in self.pages:
            self.pages.append(page)
        self.db = page.db
        self._timer.start()

    def detach(self, page: QrOrdersPage) -> None:
        self.pages = [item for item in self.pages if item is not page]
        if not self.pages:
            try:
                self._timer.stop()
            except RuntimeError:  # كيوت هدّ المؤقت قبلنا
                pass

    def tick(self) -> None:
        for page in list(self.pages):
            if page.isVisible():
                try:
                    page.reload()
                except RuntimeError:  # الصفحة اتهدّت
                    self.detach(page)

    def on_order(self, payload: dict) -> None:
        """طلب وصل من الموبايل: القبول التلقائي لو الوضع auto، وبعدين تحديث."""
        module = data()
        if module is None or self.db is None:
            return
        order_id = int(payload.get("order_id") or 0)
        if not order_id:
            return
        try:
            result = module.apply_approval_policy(self.db, order_id)
            if result.get("auto"):
                _log(f"auto-approved order {order_id}")
        except Exception as exc:
            _log("auto approval failed:", exc)
        for page in list(self.pages):
            try:
                page.reload(page.isVisible())
            except RuntimeError:  # الصفحة اتهدّت
                self.detach(page)
            except Exception as exc:
                _log("page refresh failed:", exc)

    def bind_hooks(self) -> bool:
        if self._installed_hook:
            return True
        hooks = flow()
        if hooks is None:
            return False
        try:
            hooks.hooks().order_arrived.connect(self.on_order)
        except Exception as exc:
            _log("hook bind failed:", exc)
            return False
        self._installed_hook = True
        return True


_coordinator: Coordinator | None = None


def coordinator() -> Coordinator:
    global _coordinator
    if _coordinator is None:
        _coordinator = Coordinator()
    return _coordinator


# --------------------------------------------------------------------------
# التركيب في الواجهة


_pages: dict[int, QrOrdersPage] = {}


def _make_page(window) -> QrOrdersPage | None:
    db = getattr(window, "db", None)
    user = getattr(window, "user", None)
    if db is None:
        return None
    page = QrOrdersPage(db, user)
    coordinator().bind_db(db)
    page.destroyed.connect(lambda *_: coordinator().detach(page))
    _pages[id(window)] = page
    window.qr_orders = page
    return page


def _allowed(window) -> bool:
    """صلاحيات البرنامج نفسه: شاشة الطلبات مش للموظف المقفول عن الصفحات دي."""
    user = getattr(window, "user", None)
    check = getattr(user, "can_open_page", None)
    if not callable(check):
        return True
    try:
        return bool(check(PAGE_ID))
    except Exception:
        return True


def _open_page(window, index: int) -> int:
    """الزرار himself: المفتاح مطفي أو الصلاحية ممنوعة = الشاشة ما تتفتحش."""
    module = data()
    if module is None:
        return 0
    try:
        if not bool(module.qr_enabled(window.db)):
            return 0
    except Exception:
        return 0
    if not _allowed(window):
        return 0
    try:
        window.show_page(int(index))
    except Exception as exc:
        _log("open page failed:", exc)
        return 0
    return 1


def _install_page(window) -> int:
    """يضيف صفحة طلبات QR لزجاج القائمة من غير ما يغيّر ترتيب الصفحات الموجودة."""
    module = data()
    if module is None:
        return 0
    stack = getattr(window, "stack", None)
    if stack is None or getattr(window, "_qr_orders_index", None) is not None:
        return 0
    try:
        from .main_window import NavButton
    except Exception as exc:
        _log("nav button class unavailable:", exc)
        return 0
    page = _make_page(window)
    if page is None:
        return 0
    index = int(stack.count())
    stack.addWidget(page)
    ids = getattr(window, "page_ids_by_index", None)
    labels = getattr(window, "page_labels_by_index", None)
    if isinstance(ids, dict):
        ids[index] = PAGE_ID
    if isinstance(labels, dict):
        labels[index] = PAGE_LABEL

    button = NavButton(NAV_ICON, PAGE_LABEL, window)
    button.clicked.connect(lambda _=None: _open_page(window, index))
    sidebar = window.findChild(QFrame, "Sidebar")
    if sidebar is not None and sidebar.layout() is not None:
        layout = sidebar.layout()
        last = -1
        for position in range(layout.count()):
            item = layout.itemAt(position)
            if item is not None and isinstance(item.widget(), NavButton):
                last = position
        layout.insertWidget(last + 1 if last >= 0 else layout.count(), button)
    if isinstance(getattr(window, "nav_buttons", None), list):
        window.nav_buttons.append(button)
    picker = getattr(window, "mobile_page_picker", None)
    if picker is not None:
        try:
            picker.addItem(PAGE_LABEL, index)
        except Exception as exc:
            _log("mobile picker item failed:", exc)
    window._qr_orders_index = index
    _sync_visibility(window)
    return 1


def _sync_visibility(window) -> int:
    """المفتاح مطفي؟ الزرار بيختفي والشاشة مش بتتفتح."""
    module = data()
    index = getattr(window, "_qr_orders_index", None)
    if module is None or index is None:
        return 0
    try:
        enabled = bool(module.qr_enabled(window.db))
    except Exception:
        enabled = False
    buttons = getattr(window, "nav_buttons", None) or []
    if index < len(buttons):
        buttons[index].setVisible(enabled)
    picker = getattr(window, "mobile_page_picker", None)
    if picker is not None:
        position = picker.findData(index)
        if enabled and position < 0:
            picker.addItem(PAGE_LABEL, index)
        elif not enabled and position >= 0:
            picker.removeItem(position)
    return 1 if enabled else 0


def _patch_main_window() -> None:
    try:
        from . import main_window as shell
    except Exception:
        return
    cls = getattr(shell, "MainWindow", None)
    if cls is None or getattr(cls, "_qrorders", False):
        return
    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _install_page(self)
        except Exception as exc:
            _log("page install failed:", exc)

    _carry(__init__, original_init)
    __init__.__doc__ = original_init.__doc__

    original_show = getattr(cls, "show_page", None)
    if original_show is not None:

        def show_page(self, *args, **kwargs):
            result = original_show(self, *args, **kwargs)
            try:
                _sync_visibility(self)
                index = getattr(self, "_qr_orders_index", None)
                page = _pages.get(id(self))
                if index is not None and page is not None \
                        and self.stack.currentIndex() == index:
                    title = getattr(self, "top_title", None)
                    if isinstance(title, QLabel):
                        title.setText(PAGE_LABEL)
                    page.user = getattr(self, "user", page.user)
                    coordinator().attach(page)
                    page.reload(True)
                elif page is not None:
                    coordinator().detach(page)
            except Exception as exc:
                _log("show_page sync failed:", exc)
            return result

        _carry(show_page, original_show)
        cls.show_page = show_page

    cls.__init__ = __init__
    cls._qrorders = True


def _carry(wrapped, original) -> None:
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)
    wrapped.__module__ = getattr(original, "__module__", "")
    wrapped.__qualname__ = getattr(original, "__qualname__", wrapped.__name__)


def _pending_close_guard() -> int:
    """قبل قفل الأوضة: تنبيه بالمعلّق، ولو الموظف كمّل المعلّق بيلغي نفسه."""
    from .db import Database, DatabaseError

    if getattr(Database.end_session, "_qrorders_close", False):
        return 0
    original = Database.end_session

    def end_session(self, *args, **kwargs):
        module = data()
        hooks = flow()
        device_id = _device_id_of(args, kwargs)
        if module is None or device_id is None or hooks is None:
            return original(self, *args, **kwargs)
        if not hooks.is_enabled(self):
            return original(self, *args, **kwargs)
        pending = []
        try:
            pending = hooks.pending_orders(self, device_id)
        except Exception as exc:
            _log("pending lookup failed:", exc)
        if pending:
            names = ", ".join(f"#{int(order['id'])} ({money(order['total']):.2f})"
                              for order in pending[:8])
            message = (f"في {len(pending)} طلب QR لسه ما اتقبلتش على الأوضة دي:\n"
                       f"{names}\n\n"
                       "لو قفلتها دلوقتي الطلبات دي هتتلغي من غير أي شحن "
                       "وهتفضل محفوظة في السجل. سلّم الطلبات المقبولة الأول.\n"
                       "تأكيد القفل؟")
            if not _confirm(None, message, "طلبات QR معلقة"):
                raise DatabaseError("قفل الأوضة اتألّى: في طلبات QR معلقة.")
        result = original(self, *args, **kwargs)
        try:
            user = hooks._actor(self, hooks._user_id_of(args, kwargs, 1))
        except Exception:
            user = None
        for order in pending:
            try:
                module.set_order_status(self, int(order["id"]),
                                        module.ORDER_CANCELLED, user=user,
                                        reason=CLOSE_REASON)
            except Exception as exc:
                _log("pending cancel failed:", exc)
        refresh_all(False)
        return result

    _carry(end_session, original)
    end_session._qrorders_close = True
    Database.end_session = end_session
    return 1


def _grant_employee_page() -> int:
    """يفتح شاشة الطلبات للمالك وللموظف بنفس mechanism الصلاحيات الموجود."""
    try:
        from . import auth
    except Exception:
        return 0
    granted = 0
    for name in ("OWNER_PAGES", "EMPLOYEE_PAGES"):
        pages = getattr(auth, name, None)
        if pages is None or PAGE_ID in pages:
            continue
        if isinstance(pages, set):
            pages.add(PAGE_ID)
        elif isinstance(pages, (frozenset, tuple, list)):
            joined = tuple(pages) + (PAGE_ID,)
            setattr(auth, name, type(pages)(joined) if not isinstance(pages, frozenset)
                    else frozenset(joined))
        else:
            continue
        granted += 1
    return granted


def live_orders_page(window) -> QrOrdersPage | None:
    """الصفحة المركّبة للنافذة دي (لو موجودة) — بتستخدمها طبقات الإشعارات والطباعة."""
    page = _pages.get(id(window))
    if page is None:
        return None
    if getattr(window, "_qr_orders_index", None) is None:
        return None
    return page


def visible_pages() -> list[QrOrdersPage]:
    return [page for page in list(_pages.values()) if page.isVisible()]


def refresh_all(force: bool = True) -> int:
    count = 0
    for page in _pages.values():
        try:
            page.reload(force)
            count += 1
        except Exception as exc:
            _log("reload skipped:", exc)
    return count


def install() -> int:
    """يركّب لوحة الطلبات الحيّة. آمن لو اتنادى أكتر من مرة."""
    module = data()
    if module is None:
        _log("qrdata missing — orders UI stays off")
        return 0
    count = 0
    if _grant_employee_page():
        count += 1
    _patch_main_window()
    count += 1
    if _pending_close_guard():
        count += 1
    coordinator().bind_hooks()
    _log("installed")
    return count


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
