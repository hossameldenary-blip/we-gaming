"""لوحة المخزون الذكية: حدود التنبيه، حالات الأصناف، وتسجيل حركة الجرد.

اللي اتلقاه الفحص في البايتات المشحونة:

* ``pages.products.ProductsPage.refresh`` بيحط ``Σ الكمية × سعر الشراء`` في كارت
  «قيمة المخزون»، وعمود «سعر التكلفة» في الجدول، و``pages.inventory.InventoryPage``
  عندها عمود «قيمة الشراء» — يعني سعر الشراء ظاهر في كل شاشة مخزون.
* الحالة في الجدول اختيارين بس (``متوفر`` / ``نفد``) ومفيش أي عمود لحد التنبيه،
  فمفيش طريقة تقول «الصنف ده بقى ناقص لما يوصل ١٠».
* جدول ``stock_adjustments`` موجود في الترحيل (``reason DEFAULT 'جرد'``) بس فاضي:
  ``InventoryPage.save_counts`` بيعدّل الكميات من غير ما يسجل الحركة.
* الخصم عند البيع موجود أصلاً في ``Database.complete_sale``: بيفحص الكمية، بيرمي
  ``DatabaseError("الكمية غير كافية للمنتج: …")`` وبيعامل البيع كله كـ transaction
  واحدة (``rollback`` عند أي خطأ) — فمفيش خصم ناقص أو مكرر ولا سالب.

الحل هنا إضافي بالكامل: عمود ``min_quantity`` جديد بافتراضي ٥ (الأصناف القديمة
معناها مااتغيرش)، ولوحة من أربع كروت، وشارات حالة، وتاب «النواقص والتنبيهات»
فيه تعديل حد التنبيه وآخر حركات الجرد، ودايلوج «تكلفة الشراء» للمالك فقط بدل
الحقول اللي اتخفت من فورمة المنتج. عمود ``purchase_price`` نفسه وكل حسابات
التكلفة والأرباح ماسهمناش فيهم — اللي اتشال هو الظهور في شاشات المخزون بس.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import units, widgets
from .db import DatabaseError, now_iso
from .widgets import money

MIN_COLUMN = "min_quantity"
DEFAULT_MIN = 5

PRODUCT_COST_COLUMN = 2
PRODUCT_QTY_COLUMN = 4
PRODUCT_STATUS_COLUMN = 5
INVENTORY_COST_COLUMN = 4

PILLS = {
    "ok": ("available", "متوفر"),
    "low": ("paused", "منخفض"),
    "out": ("maintenance", "نفد"),
}
LOW_COLOR = QColor("#fbbf24")
OUT_COLOR = QColor("#fca5a5")

ALERT_TAB_TITLE = "النواقص والتنبيهات"
LOW_SUFFIX = " — أصناف تحت الحد:"
SALE_SUFFIX = " — قيمة البيع المتوقعة:"
HISTORY_LIMIT = 25

_migrated_dbs: set[int] = set()
_wrapped_db: set[int] = set()
_wrapped_dialog: set[int] = set()
_wrapped_products: set[int] = set()
_wrapped_inventory: set[int] = set()

# آخر حد تنبيه خرج من حوار المنتج، بتستهلكه أول كتابة للصف (add/update).
_pending_min: int | None = None


# --------------------------------------------------------------------------- #
# حالة الصنف
# --------------------------------------------------------------------------- #


def threshold(row) -> int:
    """حد التنبيه: الكمية اللي عندها أو أقل منها الصنف يبقى «منخفض»."""
    try:
        value = int(row[MIN_COLUMN])
    except Exception:  # العمود لسه مااتعملش أو القيمة بايظة
        return DEFAULT_MIN
    return value if value >= 0 else DEFAULT_MIN


def status_key(row) -> str:
    quantity = int(row["quantity"])
    if quantity <= 0:
        return "out"
    if quantity <= threshold(row):
        return "low"
    return "ok"


def ensure_min_column(db) -> None:
    if id(db) in _migrated_dbs:
        return
    _migrated_dbs.add(id(db))
    connection = db._conn
    existing = {str(row[1]) for row in connection.execute("PRAGMA table_info(products)")}
    if MIN_COLUMN in existing:
        return
    connection.execute(
        f"ALTER TABLE products ADD COLUMN {MIN_COLUMN} INTEGER NOT NULL DEFAULT {DEFAULT_MIN}"
    )
    connection.commit()


def set_min_quantity(db, product_id, value) -> None:
    ensure_min_column(db)
    db._conn.execute(
        f"UPDATE products SET {MIN_COLUMN} = ? WHERE id = ?",
        (max(int(value), 0), int(product_id)),
    )
    db._conn.commit()


def record_adjustments(db, before: dict[int, int], reason: str = "جرد") -> int:
    """يسجل كل كمية اتغيرت عن اللقطة اللي قبلها في ``stock_adjustments``."""
    connection = db._conn
    stamp = now_iso()
    written = 0
    for product in db.list_products():
        pid = int(product["id"])
        old = before.get(pid)
        new = int(product["quantity"])
        if old is None or old == new:
            continue
        connection.execute(
            "INSERT INTO stock_adjustments"
            " (created_at, product_id, product_name, old_qty, new_qty, reason)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (stamp, pid, str(product["name"]), old, new, reason),
        )
        written += 1
    if written:
        connection.commit()
    return written


def _is_owner(page) -> bool:
    try:
        user = getattr(page, "user", None) or getattr(page.window(), "user", None)
        owner = getattr(user, "is_owner", False)
        return bool(owner() if callable(owner) else owner)
    except RuntimeError:
        return False


def _consume_pending_min(db, product_id) -> None:
    global _pending_min
    pending, _pending_min = _pending_min, None
    if pending is None or product_id is None:
        return
    try:
        set_min_quantity(db, int(product_id), int(pending))
    except Exception as exc:  # الصف اتكتب خلاص؛ الحد يتظبط من تاب النواقص
        print(f"[stock] set_min_quantity failed: {exc}", file=sys.stderr)


def _wrap_database() -> None:
    from .db import Database

    if id(Database) in _wrapped_db:
        return
    _wrapped_db.add(id(Database))

    original_init = Database.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            ensure_min_column(self)
        except Exception as exc:
            print(f"[stock] migration skipped: {exc}", file=sys.stderr)

    Database.__init__ = __init__

    original_add = Database.add_product

    def add_product(self, *args, **kwargs):
        result = original_add(self, *args, **kwargs)
        _consume_pending_min(self, result)
        return result

    Database.add_product = add_product

    original_update = Database.update_product

    def update_product(self, product_id, *args, **kwargs):
        result = original_update(self, product_id, *args, **kwargs)
        _consume_pending_min(self, product_id)
        return result

    Database.update_product = update_product


# --------------------------------------------------------------------------- #
# لوحة المؤشرات
# --------------------------------------------------------------------------- #


def _set_accent(card, accent: str) -> None:
    card.setProperty("accent", accent)
    widgets.polish(card)


def _build_dashboard(page) -> None:
    """أربع كروت: المنتجات، القطع المتاحة، مخزون منخفض، أصناف نفدت."""
    grid = getattr(page, "summary_grid", None)
    if grid is None:
        return

    available_card = page.card_stock_value
    out_card = page.card_shortages
    available_card.title_label.setText("إجمالي القطع المتاحة")
    available_card.setToolTip("مجموع الكميات الموجودة فعليًا في المخزون.")
    out_card.title_label.setText("أصناف نفدت")
    out_card.setToolTip("أصناف كميتها صفر — البيع منها مرفوض.")

    low_card = widgets.StatCard("مخزون منخفض", "gold", grid.parentWidget())
    low_card.setToolTip("أصناف كميتها وصلت لحد التنبيه أو أقل.")

    _set_accent(page.card_products, "blue")
    _set_accent(available_card, "green")
    _set_accent(low_card, "gold")
    _set_accent(out_card, "red")

    page.card_low_stock = low_card
    page.summary_cards = (page.card_products, available_card, low_card, out_card)
    grid.addWidget(low_card)
    page._adapt_layout()


def _apply_dashboard(page) -> None:
    rows = list(page.db.list_products())
    keys = [status_key(row) for row in rows]
    page.card_products.set_value(str(len(rows)))
    page.card_stock_value.set_value(str(sum(max(int(row["quantity"]), 0) for row in rows)))
    page.card_low_stock.set_value(str(keys.count("low")))
    page.card_shortages.set_value(str(keys.count("out")))


def _apply_summary(page) -> None:
    rows = list(page.db.list_products())
    base = page.summary.text().split(SALE_SUFFIX)[0]
    page.summary.setText(f"{base}{SALE_SUFFIX} {money(units.sale_value(rows))}")


def _decorate_rows(page) -> None:
    """شارات الحالة بدل كلمة «متوفر/نفد»، وسعر التكلفة يتخفى من الجدول."""
    table = page.table
    table.setColumnHidden(PRODUCT_COST_COLUMN, True)
    index = {int(row["id"]): row for row in page.db.list_products()}
    for number in range(table.rowCount()):
        item = table.item(number, 0)
        if item is None:
            continue
        pid = item.data(Qt.ItemDataRole.UserRole)
        product = index.get(int(pid)) if pid is not None else None
        if product is None:
            continue
        key = status_key(product)
        pill = widgets.StatusPill(table)
        pill.set_status(*PILLS[key])
        table.setCellWidget(number, PRODUCT_STATUS_COLUMN, pill)
        if key == "low":
            qty_item = table.item(number, PRODUCT_QTY_COLUMN)
            if qty_item is not None:
                qty_item.setForeground(LOW_COLOR)


# --------------------------------------------------------------------------- #
# تاب النواقص والتنبيهات
# --------------------------------------------------------------------------- #


def _build_alerts_tab(page) -> None:
    tab = QWidget(page)
    layout = QVBoxLayout(tab)
    layout.setContentsMargins(0, 12, 0, 0)
    layout.setSpacing(10)

    hint = QLabel(
        "كل صنف وصلت كميته لحد التنبيه أو أقل — عدّل الحد من الجدول ويتحفظ على طول.", tab
    )
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)

    table = QTableWidget(0, 5, tab)
    table.setHorizontalHeaderLabels(["المنتج", "التصنيف", "الكمية", "حد التنبيه", "الحالة"])
    widgets.configure_table(table)
    widgets.stretch_first_column(table)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().setDefaultSectionSize(44)

    empty = QLabel("مفيش أصناف تحت الحد — المخزون كفاية.", tab)
    empty.setObjectName("PageHint")
    empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
    empty.hide()

    note = QLabel("", tab)
    note.setObjectName("PageHint")
    note.setWordWrap(True)

    history_title = widgets.SectionTitle("آخر حركات الجرد", tab)
    history = QTableWidget(0, 5, tab)
    history.setHorizontalHeaderLabels(["التاريخ", "المنتج", "من", "إلى", "السبب"])
    widgets.configure_table(history)
    widgets.stretch_first_column(history)
    history.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    history.verticalHeader().setDefaultSectionSize(40)

    layout.addWidget(hint)
    layout.addWidget(table, 3)
    layout.addWidget(empty)
    layout.addWidget(note)
    layout.addWidget(history_title)
    layout.addWidget(history, 2)

    page.tabs.addTab(tab, ALERT_TAB_TITLE)
    page._stock_alerts = {
        "widget": tab,
        "table": table,
        "empty": empty,
        "note": note,
        "history": history,
    }


def _refresh_alerts(page) -> None:
    state = getattr(page, "_stock_alerts", None)
    if state is None:
        return
    rows = [row for row in page.db.list_products() if status_key(row) != "ok"]
    table = state["table"]
    table.setRowCount(0)
    for row in rows:
        number = table.rowCount()
        table.insertRow(number)
        table.setItem(number, 0, QTableWidgetItem(str(row["name"])))
        table.setItem(number, 1, QTableWidgetItem(str(row["category"])))
        quantity = int(row["quantity"])
        qty_item = QTableWidgetItem(str(quantity))
        qty_item.setForeground(OUT_COLOR if quantity <= 0 else LOW_COLOR)
        table.setItem(number, 2, qty_item)

        spin = QSpinBox(table)
        spin.setRange(0, 1_000_000)
        spin.setValue(threshold(row))
        spin.setToolTip("أقل كمية يعتبر عندها الصنف «منخفض».")
        if not _is_owner(page):  # حد التنبيه سياسة مخزون — للمالك بس زي تكلفة الشراء
            spin.setReadOnly(True)
            spin.setToolTip("تعديل حد التنبيه للمالك فقط.")
        spin.editingFinished.connect(
            lambda p=page, pid=int(row["id"]), s=spin: _save_threshold(p, pid, s)
        )
        table.setCellWidget(number, 3, spin)

        pill = widgets.StatusPill(table)
        pill.set_status(*PILLS[status_key(row)])
        table.setCellWidget(number, 4, pill)

    table.setVisible(bool(rows))
    state["empty"].setVisible(not rows)
    _refresh_history(page)


def _save_threshold(page, pid, spin) -> None:
    if not _is_owner(page):
        return
    try:
        product = page.db.get_product(pid)
    except DatabaseError:
        return
    value = int(spin.value())
    if value == threshold(product):
        return
    set_min_quantity(page.db, pid, value)
    page._stock_alerts["note"].setText(f"حد التنبيه لـ «{product['name']}» بقى {value}.")
    # الجداول بتتبنى من جديد: التأجيل بيحمي السبينبوكس اللي لسه بيطلع الإشارة
    QTimer.singleShot(0, page.refresh)


def _refresh_history(page) -> None:
    state = getattr(page, "_stock_alerts", None)
    if state is None:
        return
    history = state["history"]
    history.setRowCount(0)
    entries = page.db._conn.execute(
        "SELECT created_at, product_name, old_qty, new_qty, reason"
        " FROM stock_adjustments ORDER BY id DESC LIMIT ?",
        (HISTORY_LIMIT,),
    ).fetchall()
    for entry in entries:
        number = history.rowCount()
        history.insertRow(number)
        stamp = str(entry[0] or "")[:16].replace("T", " ")
        for column, value in enumerate(
            (stamp, str(entry[1]), str(entry[2]), str(entry[3]), str(entry[4]))
        ):
            history.setItem(number, column, QTableWidgetItem(value))


# --------------------------------------------------------------------------- #
# تكلفة الشراء — للمالك فقط
# --------------------------------------------------------------------------- #


def _decorate_dialog(dialog) -> None:
    try:
        from . import glass

        glass.decorate(dialog)
    except Exception as exc:  # الحوار يشتغل من غير الغلاف الزجاجي
        print(f"[stock] glass decorate skipped: {exc}", file=sys.stderr)


class CostDialog(QDialog):
    """سعر الشراء ووحداته — اتنقل هنا عشان فورمة المنتج بقت بسعر البيع بس."""

    def __init__(self, parent, product):
        super().__init__(parent)
        self.product = product
        self.setWindowTitle(f"تكلفة الشراء — {product['name']}")
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(12)
        form = QFormLayout()
        form.setSpacing(10)

        self.carton_edit = QDoubleSpinBox(self)
        self.carton_edit.setRange(0.0, 1_000_000.0)
        self.carton_edit.setDecimals(2)
        self.carton_edit.setSuffix(" ج.م")
        self.carton_edit.setValue(units.purchase_unit_price(product))
        self.carton_edit.setToolTip("الكرتونة اتشتريت بـ ١٠٠؟ اكتب ١٠٠.")

        self.pack_spin = QDoubleSpinBox(self)
        self.pack_spin.setRange(0.01, 1_000_000.0)
        self.pack_spin.setDecimals(2)
        self.pack_spin.setSingleStep(1.0)
        self.pack_spin.setSuffix(" وحدة بيع")
        self.pack_spin.setValue(units.pack_of(product))
        self.pack_spin.setToolTip("الكرتونة فيها ٢٠ قطعة؟ اكتب ٢٠. لو بتشتري وتبيع بنفس الوحدة سيبها ١.")

        self.purchase_unit_edit = QLineEdit(self)
        self.purchase_unit_edit.setPlaceholderText("كرتونة / كيلو / لتر")
        self.purchase_unit_edit.setText(units.unit_text(product, units.PURCHASE_UNIT_COLUMN))

        self.sale_unit_edit = QLineEdit(self)
        self.sale_unit_edit.setPlaceholderText("قطعة / جرام / مل")
        self.sale_unit_edit.setText(units.unit_text(product, units.SALE_UNIT_COLUMN))

        self.hint = QLabel(self)
        self.hint.setObjectName("PageHint")
        self.hint.setWordWrap(True)

        form.addRow("سعر شراء الوحدة الكبيرة", self.carton_edit)
        form.addRow("عدد وحدات البيع في الوحدة الكبيرة", self.pack_spin)
        form.addRow("وحدة الشراء", self.purchase_unit_edit)
        form.addRow("وحدة البيع", self.sale_unit_edit)
        form.addRow(self.hint)
        layout.addLayout(form)

        note = QLabel(
            "التكلفة بتتحفظ على وحدة البيع، فحسابات الربح والتقارير والمخزون تفضل زي ما هي.",
            self,
        )
        note.setObjectName("PageHint")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self
        )
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        if save_button is not None:
            save_button.setText("حفظ")
            save_button.setProperty("kind", "success")
        if cancel_button is not None:
            cancel_button.setText("إلغاء")
            cancel_button.setProperty("kind", "danger")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        for field in (self.carton_edit, self.pack_spin):
            field.valueChanged.connect(lambda _value=0.0: self._update_hint())
        self._update_hint()
        _decorate_dialog(self)

    def _pack(self) -> float:
        value = float(self.pack_spin.value())
        return value if value > 0 else 1.0

    def _update_hint(self) -> None:
        pack = self._pack()
        per_unit = round(float(self.carton_edit.value()) / pack, 4)
        quantity = int(self.product["quantity"])
        selling = float(self.product["selling_price"])
        self.hint.setText(
            f"تكلفة وحدة البيع = {money(per_unit)}"
            f" — قيمة شراء الكمية ({quantity}) = {money(per_unit * quantity)}"
            f" — قيمة بيعها المتوقعة = {money(selling * quantity)}"
        )

    def save(self, db) -> None:
        global _pending_min
        _pending_min = None  # الحوار ده ما بيمسش حد التنبيه
        pack = self._pack()
        per_unit = round(float(self.carton_edit.value()) / pack, 4)
        product = db.get_product(int(self.product["id"]))
        db.update_product(
            int(product["id"]),
            str(product["name"]),
            per_unit,
            float(product["selling_price"]),
            int(product["quantity"]),
            str(product["category"]),
        )
        units.set_product_units(
            db,
            int(product["id"]),
            self.purchase_unit_edit.text().strip(),
            pack,
            self.sale_unit_edit.text().strip(),
        )


def _add_cost_button(page) -> None:
    owner = _is_owner(page)
    button = QPushButton("تكلفة الشراء", page)
    button.setProperty("kind", "primary")
    button.setToolTip("سعر الشراء ووحداته — للمالك فقط، ومش ظاهر في جدول المخزون.")
    button.setVisible(owner)
    button.setEnabled(owner)
    button.clicked.connect(lambda _checked=False, p=page: _open_cost_dialog(p))
    page.toolbar.insertWidget(1, button)
    page._stock_cost_button = button


def _selected_product(page):
    table = page.table
    model = table.selectionModel()
    rows = model.selectedRows() if model is not None else []
    number = rows[0].row() if rows else table.currentRow()
    if number < 0:
        return None
    item = table.item(number, 0)
    if item is None:
        return None
    pid = item.data(Qt.ItemDataRole.UserRole)
    if pid is None:
        return None
    try:
        return page.db.get_product(int(pid))
    except DatabaseError:
        return None


def _open_cost_dialog(page) -> None:
    from . import theme

    if not _is_owner(page):
        theme.show_error(page, "صلاحية تعديل تكلفة الشراء متاحة للمالك فقط.")
        return
    product = _selected_product(page)
    if product is None:
        theme.show_info(page, "اختر المنتج من الجدول الأول، وبعدين اضغط «تكلفة الشراء».")
        return
    dialog = CostDialog(page, product)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    try:
        dialog.save(page.db)
    except DatabaseError as exc:
        theme.show_error(page, str(exc))
        return
    theme.show_info(page, "تم حفظ تكلفة الشراء.")
    page.refresh()
    page.products_changed.emit()


# --------------------------------------------------------------------------- #
# حوار المنتج: حد التنبيه
# --------------------------------------------------------------------------- #


def _row_of(form: QFormLayout, field: QWidget) -> int:
    for row in range(form.rowCount()):
        item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
        if item is not None and item.widget() is field:
            return row
    return -1


def _extend_dialog(dialog, product) -> None:
    form = dialog.findChild(QFormLayout)
    if form is None:
        return
    spin = QSpinBox(dialog)
    spin.setRange(0, 1_000_000)
    spin.setValue(threshold(product) if product is not None else DEFAULT_MIN)
    spin.setToolTip("لما الكمية توصل للرقم ده أو أقل، الصنف يتعتبر «منخفض» ويظهر في تاب النواقص.")
    row = _row_of(form, dialog.qty_edit)
    form.insertRow(row + 1 if row >= 0 else form.rowCount(), "حد التنبيه (أقل كمية)", spin)
    dialog._stock_min = spin


def _wrap_dialog() -> None:
    module = sys.modules.get("hossgaming.pages.products")
    cls = getattr(module, "ProductDialog", None)
    if cls is None or id(cls) in _wrapped_dialog:
        return
    _wrapped_dialog.add(id(cls))

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        global _pending_min
        _pending_min = None
        original_init(self, *args, **kwargs)
        product = args[1] if len(args) > 1 else kwargs.get("product")
        try:
            _extend_dialog(self, product)
        except Exception as exc:  # الحوار يفضل شغال من غير حد التنبيه
            self._stock_min = None
            print(f"[stock] dialog field failed: {exc}", file=sys.stderr)

    cls.__init__ = __init__

    original_values = cls.values

    def values(self):
        global _pending_min
        result = original_values(self)
        spin = getattr(self, "_stock_min", None)
        _pending_min = int(spin.value()) if spin is not None else None
        return result

    cls.values = values


# --------------------------------------------------------------------------- #
# الربط بالصفحات
# --------------------------------------------------------------------------- #


def _build_stock_ui(page) -> None:
    if getattr(page, "_stock_alerts", None) is not None:
        return
    _build_dashboard(page)
    _build_alerts_tab(page)
    _add_cost_button(page)


def _wrap_products_page() -> None:
    module = sys.modules.get("hossgaming.pages.products")
    cls = getattr(module, "ProductsPage", None)
    if cls is None or id(cls) in _wrapped_products:
        return
    _wrapped_products.add(id(cls))

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        db = args[0] if args else kwargs.get("db")
        if db is not None:
            try:
                ensure_min_column(db)
            except Exception as exc:
                print(f"[stock] migration skipped: {exc}", file=sys.stderr)
        original_init(self, *args, **kwargs)
        try:
            _build_stock_ui(self)
        except Exception as exc:  # الصفحة تشتغل بشكلها الأصلي أحسن ما تقع
            print(f"[stock] dashboard failed: {exc}", file=sys.stderr)

    cls.__init__ = __init__

    original_refresh = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            # أول refresh بيحصل جوه __init__ نفسه، قبل ما تلحق تبني اللوحة
            _build_stock_ui(self)
            _apply_dashboard(self)
            _decorate_rows(self)
            _apply_summary(self)
            _refresh_alerts(self)
        except Exception as exc:
            print(f"[stock] refresh extras failed: {exc}", file=sys.stderr)
        return result

    cls.refresh = refresh

    original_adapt = cls._adapt_layout

    def _adapt_layout(self, *args, **kwargs):
        original_adapt(self, *args, **kwargs)
        if getattr(self, "card_low_stock", None) is None:
            return
        # أربع كروت في سطر واحد أحسن من ثلاثة وواحد نازل تحت
        width = self.width()
        columns = 4 if width >= 1180 else 3 if width >= 900 else 2 if width >= 520 else 1
        for index, card in enumerate(self.summary_cards):
            self.summary_grid.addWidget(card, index // columns, index % columns)

    cls._adapt_layout = _adapt_layout


def _wrap_inventory_page() -> None:
    module = sys.modules.get("hossgaming.pages.inventory")
    cls = getattr(module, "InventoryPage", None)
    if cls is None or id(cls) in _wrapped_inventory:
        return
    _wrapped_inventory.add(id(cls))

    original_refresh = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            self.table.setColumnHidden(INVENTORY_COST_COLUMN, True)
            rows = list(self.db.list_products())
            low = sum(1 for row in rows if status_key(row) == "low")
            base = self.summary.text().split(LOW_SUFFIX)[0]
            self.summary.setText(f"{base}{LOW_SUFFIX} {low}")
        except Exception as exc:
            print(f"[stock] inventory extras failed: {exc}", file=sys.stderr)
        return result

    cls.refresh = refresh

    original_save = cls.save_counts

    def save_counts(self, *args, **kwargs):
        before = {int(row["id"]): int(row["quantity"]) for row in self.db.list_products()}
        result = original_save(self, *args, **kwargs)
        try:
            record_adjustments(self.db, before)
        except Exception as exc:  # الحفظ تم؛ سجل الحركة يتعوض في المرة الجاية
            print(f"[stock] adjustments failed: {exc}", file=sys.stderr)
        return result

    cls.save_counts = save_counts


def install() -> None:
    import importlib

    _wrap_database()
    importlib.import_module("hossgaming.pages.products")
    importlib.import_module("hossgaming.pages.inventory")
    _wrap_dialog()
    _wrap_products_page()
    _wrap_inventory_page()
