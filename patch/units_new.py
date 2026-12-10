"""وحدات الشراء والبيع + تقييم المخزون بسعر البيع.

المعادلات في البرنامج الأصلي (منفذة على البايتات المشحونة في الـ exe):

* ``pages.products.ProductsPage.refresh`` — كارت «قيمة المخزون» كان
  ``Σ الكمية × سعر الشراء``، وده اللي بيخلي كرتونة البسكوت (شراء ١٠٠، فيها ٢٠
  قطعة، بيع القطعة ٧) تظهر بـ ١٠٠ بدل ١٤٠.
* ``products.purchase_price`` هو تكلفة **وحدة البيع** الواحدة، ومفيش أي عمود
  لوحدة الشراء، فمفيش طريقة تسجل بيها «كرتونة بـ ١٠٠ فيها ٢٠ قطعة».

الحل هنا:

1. أعمدة جديدة في ``products``: ``purchase_unit`` و``units_per_purchase``
   و``sale_unit``. الافتراضي ١ وحدة بيع في وحدة الشراء، فالأصناف القديمة
   معانيها ماتغيرتش ولا رقم فيها اتعدّل.
2. ``purchase_price`` يفضل زي ما هو: تكلفة وحدة البيع. الحوار بياخد سعر وحدة
   الشراء الكبيرة وعدد وحدات البيع فيها ويخزّن ``purchase_price = السعر ÷ العدد``،
   فكل حسابات التكلفة الموجودة (``cost_price`` في ``sale_items`` و``cost_total``
   في ``sales`` والربح في التقارير) تفضل صح من غير أي تعديل فيها.
3. كارت «قيمة المخزون البيعية» = ``Σ الكمية × سعر البيع``، وكارت مستقل
   «قيمة الشراء» = ``Σ الكمية × تكلفة وحدة البيع``. الاتنين بيتحسبوا من
   نفس الصفوف، ومفيش واحد داخل في التاني.
4. ملخص الجرد بيزيد عليه الإجماليين، وعمود «سعر التكلفة» في جدول المنتجات
   بيقول في الـ tooltip سعر وحدة الشراء الكبيرة وقسمتها.

البيع نفسه مااتلمسش: خصم قطعة بـ ``UPDATE products SET quantity = quantity - ?``
وتسجيل الإيراد بـ ``selling_price`` زي ما هو.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

from .widgets import money

PURCHASE_UNIT_COLUMN = "purchase_unit"
PACK_COLUMN = "units_per_purchase"
SALE_UNIT_COLUMN = "sale_unit"

COLUMNS = (
    (PURCHASE_UNIT_COLUMN, "TEXT NOT NULL DEFAULT ''"),
    (PACK_COLUMN, "REAL NOT NULL DEFAULT 1"),
    (SALE_UNIT_COLUMN, "TEXT NOT NULL DEFAULT ''"),
)

_migrated_dbs: set[int] = set()
_wrapped_db: set[int] = set()
_wrapped_dialog: set[int] = set()
_wrapped_products: set[int] = set()
_wrapped_inventory: set[int] = set()

# آخر وحدات خرجت من حوار المنتج، بتستهلكها أول كتابة للصف (add/update).
_pending_units: tuple[str, float, str] | None = None


# --------------------------------------------------------------------------- #
# المعادلات
# --------------------------------------------------------------------------- #


def pack_of(row) -> float:
    """عدد وحدات البيع داخل وحدة الشراء الواحدة."""
    try:
        value = float(row[PACK_COLUMN])
    except Exception:  # العمود لسه مااتعملش أو القيمة بايظة
        return 1.0
    return value if value > 0 else 1.0


def unit_text(row, column: str) -> str:
    try:
        return str(row[column] or "").strip()
    except Exception:
        return ""


def unit_cost(row) -> float:
    """تكلفة وحدة البيع الواحدة (العمود الموجود أصلاً)."""
    return float(row["purchase_price"])


def purchase_unit_price(row) -> float:
    """سعر وحدة الشراء الكبيرة = تكلفة وحدة البيع × عددها فيها."""
    return round(unit_cost(row) * pack_of(row), 2)


def sale_value(rows) -> float:
    """قيمة البيع المتوقعة = الكمية الفعلية × سعر بيع الوحدة."""
    return sum(int(row["quantity"]) * float(row["selling_price"]) for row in rows)


def purchase_value(rows) -> float:
    """قيمة الشراء = الكمية الفعلية × تكلفة وحدة البيع."""
    return sum(int(row["quantity"]) * unit_cost(row) for row in rows)


# --------------------------------------------------------------------------- #
# الترحيل
# --------------------------------------------------------------------------- #


def ensure_columns(db) -> None:
    if id(db) in _migrated_dbs:
        return
    _migrated_dbs.add(id(db))
    connection = db._conn
    existing = {str(row[1]) for row in connection.execute("PRAGMA table_info(products)")}
    added = False
    for column, definition in COLUMNS:
        if column in existing:
            continue
        connection.execute(f"ALTER TABLE products ADD COLUMN {column} {definition}")
        added = True
    if added:
        connection.commit()


def set_product_units(db, product_id, purchase_unit: str, pack: float, sale_unit: str) -> None:
    ensure_columns(db)
    db._conn.execute(
        f"UPDATE products SET {PURCHASE_UNIT_COLUMN} = ?, {PACK_COLUMN} = ?, "
        f"{SALE_UNIT_COLUMN} = ? WHERE id = ?",
        (str(purchase_unit).strip(), float(pack), str(sale_unit).strip(), int(product_id)),
    )
    db._conn.commit()


def _consume_pending(db, product_id) -> None:
    global _pending_units
    pending, _pending_units = _pending_units, None
    if pending is None or product_id is None:
        return
    try:
        set_product_units(db, int(product_id), *pending)
    except Exception as exc:  # الصف اتكتب خلاص؛ الوحدات تتصلح من الحوار تاني
        print(f"[units] set_product_units failed: {exc}", file=sys.stderr)


def _wrap_database() -> None:
    from .db import Database

    if id(Database) in _wrapped_db:
        return
    _wrapped_db.add(id(Database))

    original_init = Database.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            ensure_columns(self)
        except Exception as exc:
            print(f"[units] migration skipped: {exc}", file=sys.stderr)

    Database.__init__ = __init__

    original_add = Database.add_product

    def add_product(self, *args, **kwargs):
        result = original_add(self, *args, **kwargs)
        _consume_pending(self, result)
        return result

    Database.add_product = add_product

    original_update = Database.update_product

    def update_product(self, product_id, *args, **kwargs):
        result = original_update(self, product_id, *args, **kwargs)
        _consume_pending(self, product_id)
        return result

    Database.update_product = update_product


# --------------------------------------------------------------------------- #
# حوار المنتج
# --------------------------------------------------------------------------- #


def _form(dialog) -> QFormLayout | None:
    return dialog.findChild(QFormLayout)


def _row_of(form: QFormLayout, field: QWidget) -> int:
    for row in range(form.rowCount()):
        if form.itemAt(row, QFormLayout.ItemRole.FieldRole) is not None:
            if form.itemAt(row, QFormLayout.ItemRole.FieldRole).widget() is field:
                return row
    return -1


def _relabel(form: QFormLayout, field: QWidget, text: str) -> None:
    row = _row_of(form, field)
    if row < 0:
        return
    item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
    label = item.widget() if item is not None else None
    if label is not None:
        label.setText(text)


def _extend_dialog(dialog, product) -> None:
    form = _form(dialog)
    if form is None:
        return

    pack = pack_of(product) if product is not None else 1.0
    purchase_unit = unit_text(product, PURCHASE_UNIT_COLUMN) if product is not None else ""
    sale_unit = unit_text(product, SALE_UNIT_COLUMN) if product is not None else ""

    _relabel(form, dialog.purchase_edit, "سعر شراء الوحدة الكبيرة")
    _relabel(form, dialog.selling_edit, "سعر بيع الوحدة")
    _relabel(form, dialog.qty_edit, "الكمية (وحدات البيع)")

    purchase_row = _row_of(form, dialog.purchase_edit)
    if purchase_row >= 0:
        # سعر الكرتونة كان معروض كـ «سعر الشراء»؛ حوّله لسعر الوحدة الكبيرة
        dialog.purchase_edit.setValue(round(float(dialog.purchase_edit.value()) * pack, 2))

    pack_spin = QDoubleSpinBox(dialog)
    pack_spin.setRange(0.01, 1_000_000.0)
    pack_spin.setDecimals(2)
    pack_spin.setSingleStep(1.0)
    pack_spin.setSuffix(" وحدة بيع")
    pack_spin.setValue(pack)
    pack_spin.setToolTip("الكرتونة فيها ٢٠ قطعة؟ اكتب ٢٠. لو بتشتري وتبيع بنفس الوحدة سيبها ١.")

    hint = QLabel(dialog)
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)

    units_row = QWidget(dialog)
    units_layout = QHBoxLayout(units_row)
    units_layout.setContentsMargins(0, 0, 0, 0)
    units_layout.setSpacing(6)
    purchase_unit_edit = QLineEdit(units_row)
    purchase_unit_edit.setPlaceholderText("كرتونة / كيلو / لتر")
    purchase_unit_edit.setText(purchase_unit)
    sale_unit_edit = QLineEdit(units_row)
    sale_unit_edit.setPlaceholderText("قطعة / جرام / مل")
    sale_unit_edit.setText(sale_unit)
    units_layout.addWidget(QLabel("وحدة الشراء:", units_row))
    units_layout.addWidget(purchase_unit_edit, 1)
    units_layout.addWidget(QLabel("وحدة البيع:", units_row))
    units_layout.addWidget(sale_unit_edit, 1)

    insert_at = purchase_row + 1 if purchase_row >= 0 else form.rowCount()
    form.insertRow(insert_at, "عدد وحدات البيع في الوحدة الكبيرة", pack_spin)
    form.insertRow(insert_at + 1, "وحدات الشراء والبيع", units_row)
    form.insertRow(insert_at + 2, hint)

    dialog._units_pack = pack_spin
    dialog._units_hint = hint
    dialog._units_purchase_unit = purchase_unit_edit
    dialog._units_sale_unit = sale_unit_edit

    for widget in (dialog.purchase_edit, pack_spin, dialog.selling_edit, dialog.qty_edit):
        widget.valueChanged.connect(lambda _value=0.0, d=dialog: _update_hint(d))
    _update_hint(dialog)
    _hide_cost_rows(form, dialog, pack_spin, hint, units_row)


def _hide_cost_rows(form, dialog, pack_spin, hint, units_row) -> None:
    """سعر الشراء ووحداته مالهمش مكان في فورمة المنتج — دايلوج التكلفة بس للمالك."""
    row = _row_of(form, dialog.purchase_edit)
    if row >= 0:
        item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
        if item is not None and item.widget() is not None:
            item.widget().hide()
    for widget in (dialog.purchase_edit, pack_spin, hint, units_row):
        widget.hide()


def _dialog_pack(dialog) -> float:
    spin = getattr(dialog, "_units_pack", None)
    if spin is None:
        return 1.0
    value = float(spin.value())
    return value if value > 0 else 1.0


def _update_hint(dialog) -> None:
    hint = getattr(dialog, "_units_hint", None)
    if hint is None:
        return
    pack = _dialog_pack(dialog)
    per_unit = round(float(dialog.purchase_edit.value()) / pack, 4)
    quantity = int(dialog.qty_edit.value())
    selling = float(dialog.selling_edit.value())
    hint.setText(
        f"تكلفة وحدة البيع = {money(per_unit)}"
        f" — قيمة شراء الكمية ({quantity}) = {money(per_unit * quantity)}"
        f" — قيمة بيعها المتوقعة = {money(selling * quantity)}"
    )


def _wrap_dialog() -> None:
    module = sys.modules.get("hossgaming.pages.products")
    cls = getattr(module, "ProductDialog", None)
    if cls is None or id(cls) in _wrapped_dialog:
        return
    _wrapped_dialog.add(id(cls))

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        global _pending_units
        _pending_units = None
        original_init(self, *args, **kwargs)
        product = args[1] if len(args) > 1 else kwargs.get("product")
        try:
            _extend_dialog(self, product)
        except Exception as exc:  # الحوار لازم يفضل شغال من غير حقول الوحدات
            self._units_pack = None
            print(f"[units] dialog fields failed: {exc}", file=sys.stderr)

    cls.__init__ = __init__

    original_values = cls.values

    def values(self):
        global _pending_units
        name, purchase, selling, quantity, category = original_values(self)
        pack = _dialog_pack(self)
        purchase_unit = ""
        sale_unit = ""
        unit_fields = getattr(self, "_units_purchase_unit", None)
        if unit_fields is not None:
            purchase_unit = unit_fields.text().strip()
            sale_unit = self._units_sale_unit.text().strip()
        _pending_units = (purchase_unit, pack, sale_unit)
        return name, round(float(purchase) / pack, 4), selling, quantity, category

    cls.values = values


# --------------------------------------------------------------------------- #
# ملخص الجرد
# --------------------------------------------------------------------------- #


def _apply_inventory_summary(page) -> None:
    rows = list(page.db.list_products())
    base = (page.summary.text()
            .split(" — قيمة الشراء:")[0]
            .split(" — قيمة البيع المتوقعة:")[0])
    page.summary.setText(f"{base} — قيمة البيع المتوقعة: {money(sale_value(rows))}")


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
            _apply_inventory_summary(self)
        except Exception as exc:
            print(f"[units] inventory summary failed: {exc}", file=sys.stderr)
        return result

    cls.refresh = refresh


def _wrap_products_page() -> None:
    """Migration only — the inventory dashboard lives in ``hossgaming.stock``."""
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
                ensure_columns(db)
            except Exception as exc:
                print(f"[units] migration skipped: {exc}", file=sys.stderr)
        original_init(self, *args, **kwargs)

    cls.__init__ = __init__


def install() -> None:
    import importlib

    _wrap_database()
    importlib.import_module("hossgaming.pages.products")
    importlib.import_module("hossgaming.pages.inventory")
    _wrap_dialog()
    _wrap_products_page()
    _wrap_inventory_page()
