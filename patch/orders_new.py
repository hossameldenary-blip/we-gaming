"""تعديل طلبات الغرفة — إرجاع صنف أو تغيير كميته.

البرنامج بيسجل مشتريات الجلسة في ``device_tab_items`` تابعة لـ ``device_tabs``
المفتوحة، و``add_device_tab_item`` بيخصم الكمية من ``products`` لحظة الإضافة.
شاشة الغرفة كانت بتعرض الطلبات بس من غير أي طريقة للرجوع فيها — الكاشير كان
مجبور يقفل الحساب أو يسيب الغلط. الموديول ده بيضيف عمود «تعديل» في جدول
«طلبات الغرفة» نفسه، والكمية الجديدة بتتطبق على السطر بنفس سعر الوحدة المسجّل
وقت الطلب، والفرق بيرجع للمخزون أو بيخصم منه في نفس المعاملة، وكل تعديل بيتسجل
في ``order_edit_log`` (الجديد) وفي سجل النشاط بتاع البرنامج.

تسجل طبقة البيانات أيضًا إنشاء الطلبات وتعديلها وإلغاءها في غرف الأجهزة
وطاولات الكافيه عبر ``oplog``، وتكمل العملية الأصلية إذا تعذر التسجيل.

منطق الفاتورة ما اتلمسش: الطلبات لسه بتتحول لـ ``sales`` و``sale_items`` لما
الجلسة تُقفل عن طريق ``_close_device_tab_with_sale`` الأصلية.
"""

from __future__ import annotations

import sys
from datetime import datetime

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from .db import Database, DatabaseError
from .theme import show_error, show_info
from .widgets import money

LOG_TABLE = "order_edit_log"


def _log_oplog_failure(db, kind: str, exc: BaseException) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, f"oplog {kind} failed; running original operation", exc)
    except Exception:
        pass


def _log_hook_fired(db, kind: str) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, f"hook fired: {kind}")
    except Exception:
        pass


def _run_logged_operation(db, kind: str, payload: dict, action):
    _log_hook_fired(db, kind)
    try:
        from hossgaming import oplog
    except Exception as exc:
        _log_oplog_failure(db, kind, exc)
        return action()

    action_started = False
    action_error = None
    result = None
    try:
        with oplog.operation(db, kind, payload):
            action_started = True
            try:
                result = action()
            except Exception as exc:
                action_error = exc
                raise
        return result
    except Exception as exc:
        if action_error is exc:
            raise
        _log_oplog_failure(db, kind, exc)
        if action_error is not None:
            raise action_error
        if action_started:
            return result
        return action()


def _argument(args, kwargs, index: int, name: str):
    return args[index] if len(args) > index else kwargs.get(name)


def _order_operation(method: str, args, kwargs) -> tuple[str, dict]:
    if method == "add_device_tab_item":
        return "order_add", {
            "device": _argument(args, kwargs, 0, "device_id"),
            "product": _argument(args, kwargs, 1, "product_id"),
            "quantity": _argument(args, kwargs, 2, "quantity"),
        }
    if method == "add_table_tab_item":
        return "order_add", {
            "table_id": _argument(args, kwargs, 0, "table_id"),
            "product": _argument(args, kwargs, 1, "product_id"),
            "quantity": _argument(args, kwargs, 2, "quantity"),
        }
    if method == "remove_device_tab_item":
        return "order_cancel", {"item_id": _argument(args, kwargs, 0, "item_id")}
    if method == "remove_table_tab_item":
        return "order_cancel", {"item_id": _argument(args, kwargs, 0, "item_id")}

    quantity = _argument(args, kwargs, 1, "new_quantity")
    try:
        kind = "order_cancel" if int(quantity) == 0 else "order_update"
    except (TypeError, ValueError):
        kind = "order_update"
    return kind, {
        "item_id": _argument(args, kwargs, 0, "item_id"),
        "new_quantity": quantity,
        "reason": _argument(args, kwargs, 3, "reason"),
    }


def _wrap_database_operation(method: str) -> None:
    original = getattr(Database, method, None)
    if (
        not callable(original)
        or getattr(original, "_orders_oplog", False)
        or getattr(original, "_premium_activity", False)
    ):
        return

    def wrapped(self, *args, **kwargs):
        kind, payload = _order_operation(method, args, kwargs)
        return _run_logged_operation(
            self, kind, payload, lambda: original(self, *args, **kwargs)
        )

    wrapped._orders_oplog = True
    setattr(Database, method, wrapped)


# --------------------------------------------------------------------------
# database layer


def ensure_log(db: Database) -> None:
    db._conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {LOG_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tab_id INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            device_id INTEGER NOT NULL,
            product_id INTEGER,
            product_name TEXT NOT NULL,
            old_quantity INTEGER NOT NULL,
            new_quantity INTEGER NOT NULL,
            old_line_total REAL NOT NULL,
            new_line_total REAL NOT NULL,
            unit_price REAL NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            user_id INTEGER,
            created_at TEXT NOT NULL
        )
        """
    )
    db._conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{LOG_TABLE}_tab ON {LOG_TABLE}(tab_id)"
    )
    db._conn.commit()


def edit_device_tab_item(
    self: Database,
    item_id: int,
    new_quantity: int,
    user_id: int | None = None,
    reason: str = "",
) -> None:
    """يغيّر كمية سطر في حساب غرفة مفتوح — صفر يعني إرجاع كامل."""
    item_id = int(item_id)
    new_quantity = int(new_quantity)
    if new_quantity < 0:
        raise DatabaseError("الكمية لا يمكن أن تكون سالبة.")

    item = self._conn.execute(
        "SELECT * FROM device_tab_items WHERE id = ?", (item_id,)
    ).fetchone()
    if item is None:
        raise DatabaseError("العنصر غير موجود.")
    tab = self._conn.execute(
        "SELECT * FROM device_tabs WHERE id = ?", (int(item["tab_id"]),)
    ).fetchone()
    if tab is None or str(tab["status"]) != "open":
        raise DatabaseError("حساب الغرفة مقفل — الطلبات دي اتحسبت في فاتورة.")

    old_quantity = int(item["quantity"])
    delta = new_quantity - old_quantity
    if delta == 0:
        return
    product = self._conn.execute(
        "SELECT * FROM products WHERE id = ?", (int(item["product_id"]),)
    ).fetchone()
    if delta > 0:
        available = int(product["quantity"]) if product is not None else 0
        if available < delta:
            name = str(item["product_name"])
            raise DatabaseError(
                f"الكمية غير كافية للمنتج: {name} — المتاح في المخزون {available}."
            )

    from .money import money_float, multiply
    unit_price = float(item["unit_price"])
    new_line_total = money_float(multiply(unit_price, new_quantity))
    old_line_total = float(item["line_total"])
    try:
        self._conn.execute("BEGIN")
        self._conn.execute(
            "UPDATE products SET quantity = quantity - ? WHERE id = ?",
            (delta, int(item["product_id"])),
        )
        if new_quantity == 0:
            self._conn.execute("DELETE FROM device_tab_items WHERE id = ?", (item_id,))
        else:
            self._conn.execute(
                "UPDATE device_tab_items SET quantity = ?, line_total = ? WHERE id = ?",
                (new_quantity, new_line_total, item_id),
            )
        self._conn.execute(
            f"""
            INSERT INTO {LOG_TABLE} (
                tab_id, item_id, device_id, product_id, product_name,
                old_quantity, new_quantity, old_line_total, new_line_total,
                unit_price, reason, user_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(tab["id"]),
                item_id,
                int(tab["device_id"]),
                int(item["product_id"]),
                str(item["product_name"]),
                old_quantity,
                new_quantity,
                old_line_total,
                new_line_total,
                unit_price,
                str(reason or "").strip(),
                int(user_id) if user_id is not None else None,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        self._conn.commit()
    except Exception:
        self._conn.rollback()
        raise


def edit_rows(db: Database, tab_id: int) -> list:
    return db._conn.execute(
        f"SELECT * FROM {LOG_TABLE} WHERE tab_id = ? ORDER BY id", (int(tab_id),)
    ).fetchall()


# --------------------------------------------------------------------------
# the room screen


def _dress(window) -> None:
    try:
        from . import glass

        glass.decorate(window)
    except Exception:
        pass


def _prepare_table(table) -> None:
    if table.columnCount() >= 5:
        return
    table.setColumnCount(5)
    table.setHorizontalHeaderLabels(["المنتج", "الكمية", "السعر", "المجموع", "إجراء"])
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.Stretch)
    for column in (1, 2, 3, 4):
        header.setSectionResizeMode(column, QHeaderView.ResizeToContents)


def _stock_note(product_row, delta: int) -> str:
    if product_row is None:
        return "  ·  المنتج اتشال من المخزون، الكمية مش هتتظبط"
    if delta > 0:
        return f"  ·  هيخصم من المخزون: {delta}"
    if delta < 0:
        return f"  ·  هيترجع للمخزون: {-delta}"
    return ""


def _edit_line(page, item_id: int) -> None:
    db = page.db
    item = db._conn.execute(
        "SELECT * FROM device_tab_items WHERE id = ?", (item_id,)
    ).fetchone()
    if item is None:
        show_error(page, "العنصر اتحذف بالفعل.", "تعديل الطلب")
        return
    product = db._conn.execute(
        "SELECT * FROM products WHERE id = ?", (int(item["product_id"]),)
    ).fetchone()
    old_quantity = int(item["quantity"])
    available = int(product["quantity"]) if product is not None else 0
    unit_price = float(item["unit_price"])

    dialog = QDialog(page)
    dialog.setWindowTitle("تعديل الطلب")
    dialog.setMinimumWidth(400)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)
    form = QFormLayout()
    form.setSpacing(8)

    quantity = QSpinBox(dialog)
    quantity.setRange(0, old_quantity + available)
    quantity.setValue(old_quantity)
    quantity.setSuffix(" " + ("صنف" if old_quantity + available == 1 else "أصناف"))
    note = QLineEdit(dialog)
    note.setPlaceholderText("سبب التعديل (اختياري) — مثال: العميل رجّع الصنف")

    form.addRow("الصنف", QLabel(str(item["product_name"])))
    form.addRow("سعر الوحدة", QLabel(money(unit_price)))
    form.addRow("الكمية الحالية", QLabel(str(old_quantity)))
    form.addRow("الكمية الجديدة", quantity)
    form.addRow("السبب", note)
    layout.addLayout(form)

    hint = QLabel("")
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    layout.addWidget(hint)

    def preview() -> None:
        delta = int(quantity.value()) - old_quantity
        tab = db.get_open_device_tab(page.device_id)
        others = 0.0
        if tab is not None:
            for row in db.device_tab_items(int(tab["id"])):
                if int(row["id"]) != item_id:
                    others += float(row["line_total"])
        after = round(others + unit_price * int(quantity.value()), 2)
        parts = [f"المجموع بعد التعديل: {money(after)}"]
        stock = _stock_note(product, delta)
        if stock:
            parts.append(stock.strip(" ·"))
        if int(quantity.value()) == 0:
            parts.append("الصنف هيتشال من الطلب كله")
        hint.setText("  ·  ".join(parts))

    quantity.valueChanged.connect(lambda _=None: preview())
    preview()

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("تأكيد")
    buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("kind", "success")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("إلغاء")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    _dress(dialog)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return

    new_quantity = int(quantity.value())
    if new_quantity == old_quantity:
        return
    try:
        db.edit_device_tab_item(
            item_id, new_quantity, user_id=int(page.user.id), reason=note.text()
        )
    except DatabaseError as exc:
        show_error(page, str(exc), "تعديل الطلب")
        return
    show_info(
        page,
        f"تم تعديل طلب {item['product_name']} من {old_quantity} إلى {new_quantity}.",
        "تم",
    )
    page.refresh()
    page.changed.emit()


def _add_action_buttons(page, items) -> None:
    table = page.orders_table
    for row, item in enumerate(items):
        if row >= table.rowCount():
            break
        if table.cellWidget(row, 4) is not None:
            continue
        button = QPushButton("تعديل")
        button.setProperty("kind", "warning")
        button.setMinimumHeight(26)
        button.clicked.connect(
            lambda _=False, target=page, item_id=int(item["id"]): _edit_line(target, item_id)
        )
        table.setCellWidget(row, 4, button)


def _patch_detail_page(sessions) -> None:
    cls = sessions.DeviceDetailPage
    if getattr(cls, "_orders_patched", False):
        return
    original_render = cls._render_orders

    def _render_orders(self, *args) -> None:
        items: list = []
        try:
            tab_id = int(args[0]) if args else int(
                self.db.get_open_device_tab(self.device_id)["id"]
            )
            items = self.db.device_tab_items(tab_id)
        except Exception:
            items = []
        _prepare_table(self.orders_table)
        original_render(self, *args)
        if items:
            _add_action_buttons(self, items)

    cls._render_orders = _render_orders
    cls._orders_patched = True


# --------------------------------------------------------------------------
# install


def _patch_database() -> None:
    # install() runs again once ``pages.sessions`` exists — never overwrite the
    # wrapper that premium puts on top of this method for its activity log.
    if not hasattr(Database, "edit_device_tab_item"):
        Database.edit_device_tab_item = edit_device_tab_item
    for method in (
        "add_device_tab_item",
        "edit_device_tab_item",
        "remove_device_tab_item",
        "add_table_tab_item",
        "remove_table_tab_item",
    ):
        _wrap_database_operation(method)

    bootstrap = Database.initialize
    if not getattr(bootstrap, "_orders", False):

        def initialize(self) -> None:
            bootstrap(self)
            try:
                ensure_log(self)
                self._conn.commit()
            except Exception:
                pass

        initialize._orders = True
        Database.initialize = initialize


_deferred: set[int] = set()


def _defer_until_pages_exist() -> None:
    """``pages.sessions`` is only imported by ``main_window`` — retry once the
    main window is built if we were hooked earlier than that."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _deferred or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs) -> None:
        original(self, *args, **kwargs)
        install()

    cls.__init__ = __init__
    _deferred.add(id(cls))


def install() -> None:
    """Hook the shipped room-order machinery. Safe to call more than once."""
    _patch_database()
    sessions = sys.modules.get("hossgaming.pages.sessions")
    if sessions is None or not hasattr(sessions, "DeviceDetailPage"):
        _defer_until_pages_exist()
        return
    _patch_detail_page(sessions)
