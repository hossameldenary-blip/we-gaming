"""تحديث 1.6.6: نقل الجلسة بين الغرف، تثبيت جدول الطلبات، وقائمة طلبات زي المخزون.

تلاث مشاكل من الاستخدام الفعلي:

1. مفيش طريقة تنقل زبون من غرفة لغرفة من غير ما تقفل الحساب — كان الكاشير
   يقفل الجلسة (وفاتورتها تتعمل) ويعمل واحدة جديدة، فالتاريخ والطلبات والدفعات
   كانت بتتقطع. ``transfer_session`` بتنقل سطر الجلسة المفتوح وسطر الحساب
   المفتوح (tab) للغرفة الهدف في معاملة واحدة: ``started_at`` و
   ``accumulated_seconds`` و``hourly_rate`` والمدة المحددة واسم العميل وكل
   الطلبات والدفعات بتفضل زي ما هي، والرقم بيتسجل في ``session_transfer_log``
   (جدول جديد بالكامل) وفي سجل النشاط.

2. شاشة الغرفة كانت بتتهز: تايمر البرنامج بيجري كل ثانية و``refresh`` الأصلية
   بتعيد بناء جدول الطلبات وجدول الدفعات من الصفر. القياس الحقيقي على البناء
   المنشور: 12 إعادة بناء في 7 ثواني، ارتفاع الصف بيرجع 40 بعد ما كان 34،
   وعرض عمود «إجراء» بين 53 و73 (لأنه ``ResizeToContents`` والـ widget بيتعمل
   بعد العرض). الطبقة دي بتتخطى إعادة البناء لما السطور ما اتغيرتش، وبتثبّت
   ارتفاع الصف وأعراض الأعمدة، فأي إعادة بناء حقيقية بتحصل بنفس الشكل بالظبط.

3. شاشة «إضافة طلب» كانت بتعرض تصنيفات مكتوبة في الكود (مشروبات/سناكس/أطعمة/
   أخرى) وبتطابق أسماء التصنيفات الافتراضية، فأي تصنيف معرّف في المحل (COLUD/
   HOT/…) ما بيطلعش حاجة، وبتعرض كمان أصناف رصيدها صفر. بقت بتاخدها من نفس
   مصدر شاشة المخزون: تصنيفات المحل الحقيقية، والأصناف اللي ليها رصيد فعل بس،
   مع المتوفر في السطر وتقييد الكمية بيه.

منطق الفاتورة والنقود ما اتلمسش: النقل بيغيّر ``device_id`` بس، والطلبات لسه
بتتحول لـ ``sales`` عن طريق ``_close_device_tab_with_sale`` الأصلية.
"""

from __future__ import annotations

import sys
from datetime import datetime

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from .db import Database, DatabaseError, elapsed_seconds
from .theme import show_error, show_info
from .widgets import CategoryFilter, money

MODULE_NAME = "roomflow"
LOG_TABLE = "session_transfer_log"

TRANSFER_TEXT = "نقل لغرفة أخرى"
ACTION_BUTTON_HEIGHT = 38
TABLE_ROW_HEIGHT = 34
ORDERS_WIDTHS = (None, 70, 92, 100, 88)
DEPOSIT_WIDTHS = (None, 120)


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# 1) نقل الجلسة بين الغرف — طبقة قاعدة البيانات


def ensure_log(db: Database) -> None:
    db._conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {LOG_TABLE} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER,
            tab_id INTEGER,
            from_device_id INTEGER NOT NULL,
            to_device_id INTEGER NOT NULL,
            from_name TEXT NOT NULL,
            to_name TEXT NOT NULL,
            started_at TEXT,
            elapsed_seconds INTEGER NOT NULL DEFAULT 0,
            hourly_rate REAL NOT NULL DEFAULT 0,
            orders_total REAL NOT NULL DEFAULT 0,
            deposits_total REAL NOT NULL DEFAULT 0,
            user_id INTEGER,
            created_at TEXT NOT NULL
        )
        """
    )
    db._conn.execute(
        f"CREATE INDEX IF NOT EXISTS idx_{LOG_TABLE}_session ON {LOG_TABLE}(session_id)"
    )
    db._conn.commit()


def transfer_session(
    self: Database, from_device_id: int, to_device_id: int, user_id: int | None = None
) -> dict:
    """ينقل الجلسة المفتوحة وحسابها من غرفة لغرفة من غير ما يقفل حاجة."""
    from_device_id = int(from_device_id)
    to_device_id = int(to_device_id)
    if from_device_id == to_device_id:
        raise DatabaseError("الغرفة الهدف هي نفسها الغرفة الحالية.")

    source = self.get_device(from_device_id)
    target = self.get_device(to_device_id)
    if source is None or target is None:
        raise DatabaseError("الغرفة غير موجودة.")
    if int(target["is_active"] or 0) != 1 or int(target["is_archived"] or 0) == 1:
        raise DatabaseError(f"غرفة {target['name']} مش متاحة للنقل.")
    if int(target["maintenance"] or 0) == 1:
        raise DatabaseError(f"غرفة {target['name']} عليها وضع صيانة — شيلها الأول.")

    if self.get_open_session(to_device_id) is not None:
        raise DatabaseError(f"في جلسة شغالة فعلًا في غرفة {target['name']}.")
    if self.get_open_device_tab(to_device_id) is not None:
        raise DatabaseError(f"في حساب مفتوح فعلًا في غرفة {target['name']}.")

    session = self.get_open_session(from_device_id)
    tab = self.get_open_device_tab(from_device_id)
    if session is None and tab is None:
        raise DatabaseError("مفيش جلسة مفتوحة في الغرفة دي عشان تنقلها.")

    started_at = str(session["started_at"]) if session is not None else None
    elapsed = int(elapsed_seconds(session)) if session is not None else 0
    rate = float(session["hourly_rate"]) if session is not None else 0.0
    orders_total = (
        round(float(self.device_tab_total(int(tab["id"])) or 0.0), 2)
        if tab is not None
        else 0.0
    )
    deposits_total = (
        round(float(self.session_deposits_total(int(session["id"])) or 0.0), 2)
        if session is not None
        else 0.0
    )
    name = str(target["name"])

    try:
        self._conn.execute("BEGIN")
        if session is not None:
            self._conn.execute(
                "UPDATE sessions SET device_id = ?, device_name_snapshot = ? WHERE id = ?",
                (to_device_id, name, int(session["id"])),
            )
        if tab is not None:
            self._conn.execute(
                "UPDATE device_tabs SET device_id = ?, device_name_snapshot = ? WHERE id = ?",
                (to_device_id, name, int(tab["id"])),
            )
        self._conn.execute(
            f"""
            INSERT INTO {LOG_TABLE} (
                session_id, tab_id, from_device_id, to_device_id, from_name, to_name,
                started_at, elapsed_seconds, hourly_rate, orders_total, deposits_total,
                user_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(session["id"]) if session is not None else None,
                int(tab["id"]) if tab is not None else None,
                from_device_id,
                to_device_id,
                str(source["name"]),
                name,
                started_at,
                elapsed,
                rate,
                orders_total,
                deposits_total,
                int(user_id) if user_id is not None else None,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        self._conn.commit()
    except Exception:
        self._conn.rollback()
        raise

    return {
        "session_id": int(session["id"]) if session is not None else None,
        "tab_id": int(tab["id"]) if tab is not None else None,
        "from_name": str(source["name"]),
        "to_name": name,
        "elapsed": elapsed,
        "rate": rate,
        "orders_total": orders_total,
        "deposits_total": deposits_total,
    }


def transfer_rows(db: Database, session_id: int) -> list:
    return db._conn.execute(
        f"SELECT * FROM {LOG_TABLE} WHERE session_id = ? ORDER BY id", (int(session_id),)
    ).fetchall()


def _available_targets(db: Database, from_device_id: int) -> list:
    rows: list = []
    for device in db.list_devices(False):
        if int(device["id"]) == from_device_id:
            continue
        if int(device["maintenance"] or 0) == 1:
            continue
        if db.get_open_session(int(device["id"])) is not None:
            continue
        if db.get_open_device_tab(int(device["id"])) is not None:
            continue
        rows.append(device)
    return rows


# --------------------------------------------------------------------------
# 1) نقل الجلسة بين الغرف — الواجهة


def _summary_label(db: Database, device_id: int) -> str:
    parts: list[str] = []
    session = db.get_open_session(device_id)
    if session is not None:
        parts.append(f"المدة: {int(elapsed_seconds(session)) // 60} دقيقة")
        parts.append(f"سعر الساعة: {money(float(session['hourly_rate']))}")
    tab = db.get_open_device_tab(device_id)
    if tab is not None:
        parts.append(f"طلبات: {money(float(db.device_tab_total(int(tab['id'])) or 0.0))}")
    if session is not None:
        parts.append(
            f"مدفوع مقدماً: {money(float(db.session_deposits_total(int(session['id'])) or 0.0))}"
        )
    return "   •   ".join(parts)


def _do_transfer(page, target_id: int, source_id: int, source_name: str) -> bool:
    db = page.db
    try:
        result = db.transfer_session(source_id, target_id, user_id=int(page.user.id))
    except DatabaseError as exc:
        show_error(page, str(exc), "نقل الجلسة")
        return False
    except Exception as exc:  # noqa: BLE001 — never lose the session over a UI bug
        _log("transfer failed:", exc)
        show_error(page, f"مش قادر ينقل الجلسة: {exc}", "نقل الجلسة")
        return False

    try:
        from . import premium

        premium.record_activity(
            db,
            "session",
            f"نقل جلسة من {result['from_name']} إلى {result['to_name']} "
            f"بمدة {result['elapsed'] // 60} دقيقة وطلبات {money(result['orders_total'])}",
            "session",
            result["session_id"],
            page.user,
        )
    except Exception as exc:
        _log("activity log failed:", exc)

    show_info(
        page,
        f"تم نقل الجلسة من {result['from_name']} إلى {result['to_name']}. "
        f"الوقت والطلبات والدفعات كلها كمّلت زي ما هي.",
        "تم النقل",
    )
    page.changed.emit()
    page.load(target_id)
    return True


def _open_transfer(page) -> None:
    db = page.db
    source_id = int(page.device_id)
    source = db.get_device(source_id)
    targets = _available_targets(db, source_id)
    if not targets:
        show_info(
            page,
            "مفيش غرفة فاضية دلوقتي — كل الغرف عليها جلسات شغالة أو حسابات مفتوحة.",
            "نقل الجلسة",
        )
        return

    dialog = QDialog(page)
    dialog.setWindowTitle("نقل الجلسة لغرفة تانية")
    dialog.setMinimumWidth(420)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(10)

    title = QLabel(f"نقل من {source['name']}")
    title.setObjectName("RoomSectionTitle")
    layout.addWidget(title)

    form = QFormLayout()
    form.setSpacing(8)
    picker = QComboBox(dialog)
    picker.setObjectName("RoomTransferTarget")
    for device in targets:
        picker.addItem(
            f"{device['name']}  —  {str(device['category']).upper()}  —  "
            f"{money(float(device['hourly_rate']))}/ساعة",
            int(device["id"]),
        )
    form.addRow("الغرفة الجديدة", picker)
    carried = QLabel(_summary_label(db, source_id))
    carried.setObjectName("PageHint")
    carried.setWordWrap(True)
    form.addRow("اللي هيتنقل معاك", carried)
    layout.addLayout(form)

    note = QLabel(
        "الوقت هيكمّل من نفس لحظة البداية، والسعر يفضل سعر الجلسة الحالية حتى لو "
        "الغرفة الجديدة سعرها مختلف. الحساب والطلبات والدفعات بتتنقل معاه."
    )
    note.setObjectName("PageHint")
    note.setWordWrap(True)
    layout.addWidget(note)

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText("نقل")
    buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("kind", "success")
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("إلغاء")
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    try:
        from . import glass

        glass.decorate(dialog)
    except Exception:
        pass

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    target_id = int(picker.currentData())
    _do_transfer(page, target_id, source_id, str(source["name"]))


def _add_transfer_button(page) -> None:
    card = None
    layout = None
    for frame in page.findChildren(QFrame):
        box = frame.layout()
        if box is None or box.count() == 0:
            continue
        first = box.itemAt(0).widget()
        if first is not None and first.text() == "الإجراءات":
            card = frame
            layout = box
            break
    if card is None:
        return
    existing = page.findChild(QPushButton, "SessionTransfer")
    if existing is not None:
        return
    button = QPushButton(TRANSFER_TEXT, card)
    button.setObjectName("SessionTransfer")
    button.setToolTip("نقل الجلسة دي لغرفة فاضية من غير ما تقفل الحساب")
    button.setProperty("kind", "ghost")
    layout.addWidget(button)
    button.clicked.connect(lambda _=False, target=page: _open_transfer(target))


def _sync_transfer_button(page) -> None:
    button = page.findChild(QPushButton, "SessionTransfer")
    if button is None:
        return
    try:
        busy = page.db.get_open_session(int(page.device_id)) is not None or (
            page.db.get_open_device_tab(int(page.device_id)) is not None
        )
        editable = bool(getattr(page.user, "can_edit_devices", False))
        button.setEnabled(busy and editable)
        button.setVisible(editable)
    except Exception as exc:
        _log("transfer button state failed:", exc)


# --------------------------------------------------------------------------
# 2) ما نعيدش بناء الجداول كل ثانية


class _FrozenTable:
    """بيمرر القراءات للجدول الحقيقي وبيبلع أي إعادة بناء — لمّا المحتوى ما اتغيرش."""

    def __init__(self, table) -> None:
        self._table = table
        self._rows = table.rowCount()

    def rowCount(self) -> int:
        return self._rows

    def columnCount(self) -> int:
        return self._table.columnCount()

    def setRowCount(self, rows: int) -> None:
        self._rows = int(rows)

    def insertRow(self, *args) -> None:
        self._rows += 1

    def removeRow(self, *args) -> None:
        self._rows = max(0, self._rows - 1)

    def clear(self) -> None:
        self._rows = 0

    def setItem(self, *args, **kwargs) -> None:
        pass

    def setCellWidget(self, *args, **kwargs) -> None:
        pass

    def setHorizontalHeaderLabels(self, *args, **kwargs) -> None:
        pass

    def item(self, row: int, column: int):
        return self._table.item(row, column)

    def cellWidget(self, row: int, column: int):
        return self._table.cellWidget(row, column)

    def __getattr__(self, name):
        return getattr(self._table, name)


def _pin_table(table, widths) -> None:
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    fixed = [width for width in widths[: table.columnCount()] if width]
    if fixed:
        header.setMinimumSectionSize(min(fixed))
    for column in range(table.columnCount()):
        width = widths[column] if column < len(widths) else None
        if width is None:
            header.setSectionResizeMode(column, QHeaderView.Stretch)
            continue
        header.setSectionResizeMode(column, QHeaderView.Fixed)
        header.resizeSection(column, width)
    rows = table.verticalHeader()
    rows.setSectionResizeMode(QHeaderView.Fixed)
    rows.setDefaultSectionSize(TABLE_ROW_HEIGHT)
    for row in range(table.rowCount()):
        table.setRowHeight(row, TABLE_ROW_HEIGHT)
    # الجدول ده هندسته في إيده هنا: ``layout._fit_cells`` بيوسّع السطر كل 400ms
    # فلو لمسوه الاتنين الأرقام بتتبادل والجدول بيتهز.
    table._roomflow_pinned = True


def _orders_signature(db: Database, tab_id: int) -> tuple:
    rows: list[tuple] = []
    for item in db.device_tab_items(tab_id):
        rows.append(
            (
                int(item["id"]),
                str(item["product_name"]),
                int(item["quantity"]),
                round(float(item["unit_price"]), 2),
                round(float(item["line_total"]), 2),
            )
        )
    return tuple(rows)


def _deposit_signature(db: Database, session_id: int) -> tuple:
    rows: list[tuple] = []
    for row in db.list_session_deposits(session_id):
        rows.append(
            (int(row["id"]), str(row["customer_name"]), round(float(row["amount"]), 2))
        )
    return tuple(rows)


def _wrap_render_orders(cls) -> None:
    original = cls._render_orders

    def _render_orders(self, *args):
        table = getattr(self, "orders_table", None)
        if table is None:
            return original(self, *args)
        tab_id = None
        try:
            tab_id = int(args[0]) if args else int(
                self.db.get_open_device_tab(self.device_id)["id"]
            )
        except Exception:
            tab_id = None
        if tab_id is None:
            signature: tuple = ()
        else:
            try:
                signature = _orders_signature(self.db, tab_id)
            except Exception:
                signature = None
        if signature and table.rowCount() == len(signature):
            stored = getattr(self, "_roomflow_orders_signature", None)
            if stored == signature:
                # نفس السطور بالظبط — مفيش أي داعي إن الجدول يتعمل من جديد.
                return None
        self._roomflow_orders_signature = signature
        result = original(self, *args)
        # التثبيت بعد البناء: الأصل بيفرض 40 بكسل للسطر بعد أي insertRow.
        _pin_table(table, ORDERS_WIDTHS)
        return result

    _render_orders.__name__ = "_render_orders"
    cls._render_orders = _render_orders


def _wrap_refresh(cls) -> None:
    original = cls.refresh

    def refresh(self, *args):
        table = getattr(self, "deposit_table", None)
        swap = None
        pin = False
        if table is not None and table.columnCount() >= 2:
            session = None
            try:
                session = self.db.get_open_session(int(self.device_id))
            except Exception:
                session = None
            if session is not None:
                try:
                    signature = _deposit_signature(self.db, int(session["id"]))
                except Exception:
                    signature = None
                if signature is not None and table.rowCount() == len(signature):
                    if getattr(self, "_roomflow_deposit_signature", None) == signature:
                        swap = _FrozenTable(table)
                    self._roomflow_deposit_signature = signature
                else:
                    pin = True
                    self._roomflow_deposit_signature = signature
        if swap is not None:
            self.deposit_table = swap
        try:
            return original(self, *args)
        finally:
            if swap is not None:
                self.deposit_table = swap._table
            if table is not None and (pin or swap is None):
                # نفس سبب الطلبات: الأصل بيفرض 40 بكسل للسطر بعد إعادة البناء.
                _pin_table(table, DEPOSIT_WIDTHS)

    refresh.__name__ = "refresh"
    cls.refresh = refresh


# --------------------------------------------------------------------------
# 3) شاشة الطلبات تاخد أصنافها من المخزون زي ما هو


def _category_names() -> list[str]:
    root = sys.modules.get("hossgaming")
    names = list(getattr(root, "PRODUCT_CATEGORIES", []) or [])
    return [str(name).strip() for name in names if str(name).strip()]


def _stock_products(db: Database) -> list:
    rows: list = []
    for product in db.list_products():
        if int(product["is_active"] or 0) != 1:
            continue
        if int(product["quantity"] or 0) <= 0:
            continue
        rows.append(product)
    return rows


def _matches_category(self, product_category, tab_category) -> bool:
    key = str(tab_category or "").strip()
    if not key or key == "all":
        return True
    return str(product_category or "").strip().lower() == key.lower()


def _rebuild_filter(dialog) -> None:
    old = getattr(dialog, "category_filter", None)
    if old is None:
        return
    names = _category_names()
    specials = [(label, key) for label, key in old._categories if key == "all"]
    wanted = specials + [(name, name) for name in names]
    if wanted == list(old._categories):
        return
    parent = old.parentWidget()
    layout = parent.layout() if parent is not None else None
    if parent is None or layout is None:
        return
    keep = old.current_key()
    replacement = CategoryFilter(wanted, old._max_columns, parent)
    index = layout.indexOf(old)
    if index >= 0:
        layout.insertWidget(index, replacement)
    else:
        layout.addWidget(replacement)
    dialog.category_filter = replacement
    try:
        replacement.category_changed.disconnect()
    except (RuntimeError, TypeError):
        pass
    replacement.category_changed.connect(dialog._populate_combo)
    old.setParent(None)
    old.deleteLater()
    keys = [key for _label, key in wanted]
    replacement.set_current_key(keep if keep in keys else keys[0])


def _annotate_stock(dialog) -> None:
    combo = dialog.product_combo
    by_id = {int(product["id"]): product for product in dialog.products}
    for index in range(combo.count()):
        data = combo.itemData(index)
        product = by_id.get(int(data)) if data is not None else None
        if product is None:
            continue
        text = combo.itemText(index)
        marker = "  ·  المتوفر "
        if marker in text:
            continue
        combo.setItemText(index, f"{text}{marker}{int(product['quantity'])}")


def _wrap_order_dialog(sessions) -> None:
    cls = sessions.AddOrderDialog
    if getattr(cls, "_roomflow_patched", False):
        return

    original_populate = cls._populate_combo

    def _populate_combo(self, *args, **kwargs):
        try:
            _rebuild_filter(self)
            self.products = _stock_products(self.db)
        except Exception as exc:
            _log("product filter failed:", exc)
        result = original_populate(self, *args, **kwargs)
        try:
            _annotate_stock(self)
        except Exception as exc:
            _log("stock label failed:", exc)
        return result

    cls._populate_combo = _populate_combo
    cls._matches_category = _matches_category

    original_stock = cls._update_stock

    def _update_stock(self, *args, **kwargs):
        result = original_stock(self, *args, **kwargs)
        try:
            data = self.product_combo.currentData()
            if data is None:
                return result
            available = int(self.db.get_product(int(data))["quantity"])
            spin = self.quantity_spin
            if spin.maximum() != available:
                spin.setMaximum(max(1, available))
            if spin.value() > available:
                spin.setValue(max(1, available))
            spin.setToolTip(f"المتاح في المخزون: {available}")
        except Exception as exc:
            _log("quantity clamp failed:", exc)
        return result

    _update_stock.__name__ = "_update_stock"
    cls._update_stock = _update_stock

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            self._populate_combo()
        except Exception as exc:
            _log("dialog refresh failed:", exc)

    cls.__init__ = __init__
    cls._roomflow_patched = True


# --------------------------------------------------------------------------
# installation


def _patch_database() -> None:
    if not hasattr(Database, "transfer_session"):
        Database.transfer_session = transfer_session

    bootstrap = Database.initialize
    if not getattr(bootstrap, "_roomflow", False):

        def initialize(self) -> None:
            bootstrap(self)
            try:
                ensure_log(self)
                self._conn.commit()
            except Exception as exc:
                _log("log table failed:", exc)

        initialize._roomflow = True
        Database.initialize = initialize


def _wrap_detail(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _add_transfer_button(self)
        except Exception as exc:
            _log("transfer button failed:", exc)

    page_class.__init__ = __init__

    original_load = page_class.load

    def load(self, *args, **kwargs):
        result = original_load(self, *args, **kwargs)
        try:
            _sync_transfer_button(self)
        except Exception as exc:
            _log("button state failed:", exc)
        return result

    page_class.load = load

    _wrap_render_orders(page_class)
    _wrap_refresh(page_class)


_deferred: set[int] = set()


def _defer_until_pages_exist() -> None:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _deferred or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        install()

    cls.__init__ = __init__
    _deferred.add(id(cls))


def install() -> int:
    """يركب النقل وتثبيت الجداول وقائمة الطلبات. آمن لو اتنادى أكتر من مرة."""
    _patch_database()
    try:
        sessions = sys.modules.get("hossgaming.pages.sessions")
    except Exception:
        sessions = None
    if sessions is None or not hasattr(sessions, "DeviceDetailPage"):
        _defer_until_pages_exist()
        return 0
    page_class = sessions.DeviceDetailPage
    if not getattr(page_class, "_roomflow_patched", False):
        _wrap_detail(page_class)
        page_class._roomflow_patched = True
    try:
        _wrap_order_dialog(sessions)
    except Exception as exc:
        _log("order dialog hook failed:", exc)
    _log("installed")
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit("hossgaming.roomflow is injected into the exe by patch_exe.py")
