"""أسماء التصنيفات الأساسية قابلة للتعديل والحذف من صفحة الجرد.

The shipped app hard-codes ``hossgaming.PRODUCT_CATEGORIES`` (شاي، قهوة، …، أخرى)
into the category bar of the stock, inventory and cafe screens.  This layer keeps
the list in ``app_settings`` instead, syncs it back into that constant before any
of those pages is built, and adds a table on the الجرد tab where the owner can
rename a classification or remove it.  Renaming rewrites ``products.category``;
past sales keep the name they were sold under because they store their own copy.
"""

from __future__ import annotations

import json
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .db import DatabaseError
from .theme import ask_confirm, show_error, show_info
from .widgets import CategoryFilter, configure_table, stretch_first_column

CATEGORIES_SETTING = "product_categories"
SPECIAL_KEYS = ("all", "out_of_stock")
OTHER_CATEGORY = "أخرى"

_inventory_wrapped: set[int] = set()
_pages_synced: set[int] = set()
_dbs_synced: set[int] = set()
_rebuilding = False


def _names() -> list[str]:
    return list(sys.modules["hossgaming"].PRODUCT_CATEGORIES)


def _set_names(db, names: list[str]) -> None:
    db.update_app_settings({CATEGORIES_SETTING: json.dumps(names, ensure_ascii=False)})
    sys.modules["hossgaming"].PRODUCT_CATEGORIES[:] = names


def _saved_names(db) -> list[str]:
    raw = db.get_app_setting(CATEGORIES_SETTING, "")
    if not str(raw).strip():
        return _names()
    try:
        values = json.loads(raw)
    except json.JSONDecodeError:
        return _names()
    if not isinstance(values, list):
        return _names()
    names: list[str] = []
    for value in values:
        name = str(value).strip()
        if name and name.lower() not in SPECIAL_KEYS and name not in names:
            names.append(name)
    return names or _names()


def _sync_constant(db) -> None:
    if id(db) in _dbs_synced:
        return
    _dbs_synced.add(id(db))
    current = sys.modules["hossgaming"].PRODUCT_CATEGORIES
    names = _saved_names(db)
    if list(current) != names:
        current[:] = names


def _is_owner(page) -> bool:
    try:
        user = getattr(page, "user", None) or getattr(page.window(), "user", None)
        owner = getattr(user, "is_owner", False)
        return bool(owner() if callable(owner) else owner)
    except RuntimeError:
        return False


def _counts(db) -> dict[str, int]:
    counts: dict[str, int] = {}
    for product in db.list_products():
        category = str(product["category"] or "").strip()
        if category:
            counts[category] = counts.get(category, 0) + 1
    return counts


def _fallback_target(names: list[str], removed: str) -> str:
    remaining = [name for name in names if name != removed]
    return OTHER_CATEGORY if OTHER_CATEGORY in remaining else remaining[0]


def _move_products(db, old: str, new: str) -> int:
    moved = 0
    for product in db.list_products():
        if str(product["category"]) != old:
            continue
        db.update_product(
            int(product["id"]),
            str(product["name"]),
            float(product["purchase_price"]),
            float(product["selling_price"]),
            int(product["quantity"]),
            new,
        )
        moved += 1
    return moved


def _rebuild_filters(page) -> None:
    """Rebuild every live category bar so renamed names show without a restart."""
    window = page.window()
    if window is None:
        return
    names = _names()
    refreshed: list = []
    for old in window.findChildren(CategoryFilter):
        container = old.parentWidget()
        layout = container.layout() if container is not None else None
        if container is None or layout is None:
            continue
        # The filter's parent widget is not always the page that owns it: the stock
        # tab puts it in a plain QWidget and the cafe in a QFrame.
        owners = [
            owner
            for owner in window.findChildren(QWidget) + [window]
            if getattr(owner, "category_filter", None) is old
        ]
        keep = old.current_key()
        categories = [(label, key) for label, key in old._categories if key in SPECIAL_KEYS]
        categories += [(name, name) for name in names]
        if categories == list(old._categories):
            continue
        replacement = CategoryFilter(categories, old._max_columns, container)
        index = layout.indexOf(old)
        if index >= 0:
            layout.insertWidget(index, replacement)
        else:
            layout.addWidget(replacement)
        for owner in owners:
            owner.category_filter = replacement
            refresh = getattr(owner, "refresh", None)
            if callable(refresh):
                replacement.category_changed.connect(refresh)
        old.hide()
        old.setParent(None)
        old.deleteLater()
        keys = [key for _label, key in categories]
        replacement.set_current_key(keep if keep in keys else keys[0])
        for owner in owners:
            refresh = getattr(owner, "refresh", None)
            if callable(refresh) and owner is not page and owner not in refreshed:
                refreshed.append(owner)
                refresh()


def _rebuild_card_table(page) -> None:
    card = page._feature_categories_card
    table = card["table"]
    db = page.db
    names = _names()
    counts = _counts(db)
    owner = _is_owner(page)

    table.setRowCount(len(names))
    for row, name in enumerate(names):
        item = QTableWidgetItem(name)
        item.setData(Qt.ItemDataRole.UserRole, name)
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if owner:
            flags |= Qt.ItemFlag.ItemIsEditable
        item.setFlags(flags)
        table.setItem(row, 0, item)
        count = QTableWidgetItem(str(counts.get(name, 0)))
        count.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        table.setItem(row, 1, count)
        button = QPushButton("حذف")
        button.setProperty("kind", "danger")
        button.setEnabled(owner)
        if not owner:
            button.setToolTip("تعديل أسماء التصنيفات وحذفها متاح للمالك فقط.")
        button.clicked.connect(lambda _checked=False, target=name: _remove_category(page, target))
        table.setCellWidget(row, 2, button)

        order = QWidget(table)
        order_layout = QHBoxLayout(order)
        order_layout.setContentsMargins(2, 0, 2, 0)
        order_layout.setSpacing(4)
        up = QPushButton("▲", order)
        down = QPushButton("▼", order)
        for arrow, delta in ((up, -1), (down, 1)):
            arrow.setProperty("kind", "ghost")
            # Qt بيقلّص الحاوية 16 بكسل تحت عرض العمود، فالسهم الاتنين لازم
            # يفضلوا بعرض نصهم وإلا بيتقطعوا عند حجم النافذة الصغير.
            arrow.setMinimumWidth(arrow.sizeHint().width())
            arrow.setEnabled(owner and 0 <= row + delta < len(names))
            if not owner:
                arrow.setToolTip("ترتيب التصنيفات متاح للمالك فقط.")
            arrow.clicked.connect(
                lambda _checked=False, target=name, step=delta: _move_category(page, target, step)
            )
            order_layout.addWidget(arrow)
        table.setCellWidget(row, 3, order)
    card["shown"] = tuple(names)
    card["owner"] = owner

    table.setEditTriggers(
        QAbstractItemView.EditTrigger.NoEditTriggers
        if not owner
        else QAbstractItemView.EditTrigger.DoubleClicked
        | QAbstractItemView.EditTrigger.SelectedClicked
        | QAbstractItemView.EditTrigger.AnyKeyPressed
    )
    card["add_edit"].setEnabled(owner)
    card["add_btn"].setEnabled(owner)


def _refresh_card(page) -> None:
    global _rebuilding
    card = getattr(page, "_feature_categories_card", None)
    if card is None:
        return
    table = card["table"]
    # The card is built inside InventoryPage.__init__, before MainWindow parents the
    # page and exposes ``user`` — so the owner state can only be trusted later.
    owner = _is_owner(page)
    names = tuple(_names())
    if card.get("shown") != names or card.get("owner") != owner:
        _rebuilding = True
        try:
            _rebuild_card_table(page)
        finally:
            _rebuilding = False
        return
    counts = _counts(page.db)
    for row in range(table.rowCount()):
        name = str(table.item(row, 0).data(Qt.ItemDataRole.UserRole))
        table.item(row, 1).setText(str(counts.get(name, 0)))


def _restore_card(page) -> None:
    page._feature_categories_card["shown"] = None
    _refresh_card(page)


def _renamed_ok(page, old: str, new: str) -> bool:
    if new.lower() in SPECIAL_KEYS:
        show_error(page, "هذا الاسم محجوز لفلتر الأصناف، اختار اسم تاني.")
        return False
    names = _names()
    if new.lower() in {name.lower() for name in names if name != old}:
        show_error(page, f"يوجد تصنيف بنفس الاسم: «{new}».")
        return False
    return True


def _rename_category(page, old: str, new: str) -> None:
    if not _is_owner(page):
        _restore_card(page)
        return
    db = page.db
    names = _names()
    if old not in names:
        show_error(page, "الاسم الأصلي للتصنيف لم يعد موجوداً.")
        _restore_card(page)
        return
    if not _renamed_ok(page, old, new):
        _restore_card(page)
        return
    try:
        # ``Database.update_product`` falls back to «أخرى» for any category missing
        # from PRODUCT_CATEGORIES, so the new name must be live before the items move.
        names[names.index(old)] = new
        _set_names(db, names)
        moved = _move_products(db, old, new)
    except DatabaseError as exc:
        show_error(page, str(exc))
        _restore_card(page)
        return
    _restore_card(page)
    _rebuild_filters(page)
    page.refresh()
    show_info(page, f"تم تعديل اسم التصنيف إلى «{new}»، ونُقلت {moved} صنف إليه.")


def _move_category(page, name: str, delta: int) -> None:
    if not _is_owner(page):
        return
    names = _names()
    index = names.index(name)
    target = index + delta
    if not 0 <= target < len(names):
        return
    names[index], names[target] = names[target], names[index]
    try:
        _set_names(page.db, names)
    except DatabaseError as exc:
        show_error(page, str(exc))
        _restore_card(page)
        return
    _restore_card(page)
    _rebuild_filters(page)
    page.refresh()


def _delete_target(page, name: str, count: int, remaining: list[str]) -> str | None:
    """Ask the owner where the category's products go; None means cancel."""
    dialog = QDialog(page.window())
    dialog.setWindowTitle("حذف تصنيف")
    dialog.setObjectName("CategoryDeleteDialog")
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(12)

    note = QLabel(
        f"تصنيف «{name}» فيه {count} صنف. اختار التصنيف اللي هتنقلهم له قبل الحذف — "
        "الفواتير السابقة ما بتتغيرش لأنها بتحتفظ باسم الصنف وقت البيع."
    )
    note.setObjectName("PageHint")
    note.setWordWrap(True)
    layout.addWidget(note)

    combo = QComboBox(dialog)
    combo.addItems(remaining)
    fallback = _fallback_target(remaining + [name], name)
    if fallback in remaining:
        combo.setCurrentText(fallback)
    layout.addWidget(combo)

    bar = QHBoxLayout()
    bar.addStretch(1)
    cancel = QPushButton("إلغاء", dialog)
    cancel.setProperty("kind", "ghost")
    cancel.clicked.connect(dialog.reject)
    accept = QPushButton("حذف ونقل الأصناف", dialog)
    accept.setProperty("kind", "danger")
    accept.clicked.connect(dialog.accept)
    bar.addWidget(cancel)
    bar.addWidget(accept)
    layout.addLayout(bar)

    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    chosen = combo.currentText().strip()
    return chosen if chosen in remaining else None


def _remove_category(page, name: str) -> None:
    if not _is_owner(page):
        return
    db = page.db
    names = _names()
    if name not in names:
        _restore_card(page)
        return
    if len(names) <= 1:
        show_error(page, "لا يمكن حذف التصنيف الوحيد؛ عدّل اسمه بدل ذلك.")
        return
    count = _counts(db).get(name, 0)
    remaining = [other for other in names if other != name]
    if count:
        target = _delete_target(page, name, count, remaining)
        if target is None:
            return
    else:
        if not ask_confirm(page, f"حذف تصنيف «{name}»؟"):
            return
        target = None
    try:
        if count:
            _move_products(db, name, target)
        names.remove(name)
        _set_names(db, names)
    except DatabaseError as exc:
        show_error(page, str(exc))
        return
    _restore_card(page)
    _rebuild_filters(page)
    page.refresh()
    show_info(
        page,
        f"تم حذف تصنيف «{name}»" + (f" ونقل أصنافه ({count}) إلى «{target}»." if count else "."),
    )


def _add_category(page) -> None:
    card = getattr(page, "_feature_categories_card", None)
    if card is None or not _is_owner(page):
        return
    name = card["add_edit"].text().strip()
    if not name:
        show_error(page, "اكتب اسم التصنيف أولاً.")
        return
    if name.lower() in SPECIAL_KEYS:
        show_error(page, "هذا الاسم محجوز لفلتر الأصناف، اختار اسم تاني.")
        return
    names = _names()
    if name.lower() in {existing.lower() for existing in names}:
        show_error(page, "هذا التصنيف موجود بالفعل.")
        return
    try:
        names.append(name)
        _set_names(page.db, names)
    except DatabaseError as exc:
        show_error(page, str(exc))
        return
    card["add_edit"].clear()
    _restore_card(page)
    _rebuild_filters(page)
    page.refresh()
    show_info(page, f"تمت إضافة تصنيف «{name}».")


def _on_name_changed(page, item) -> None:
    if _rebuilding or item is None or item.column() != 0:
        return
    old = str(item.data(Qt.ItemDataRole.UserRole) or "")
    new = item.text().strip()
    if not new:
        show_error(page, "اسم التصنيف لا يمكن أن يكون فارغاً.")
        _restore_card(page)
        return
    if new != old:
        _rename_category(page, old, new)


def _build_card(page) -> None:
    card = QFrame(page)
    card.setObjectName("CategoryNamesCard")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(12, 10, 12, 12)
    layout.setSpacing(8)

    title = QLabel("أسماء التصنيفات الأساسية")
    title.setObjectName("SectionTitle")
    hint = QLabel(
        "دوس على الاسم عشان تعدّله، والأسهم بتغيّر ترتيب الظهور في شريط الفئات، "
        "والحذف بينقل أصنافه لتصنيف تختاره أنت. الفواتير القديمة بتفضل باسمها."
    )
    hint.setObjectName("PageHint")
    hint.setWordWrap(True)
    layout.addWidget(title)
    layout.addWidget(hint)

    table = QTableWidget(0, 4, card)
    table.setHorizontalHeaderLabels(["التصنيف", "عدد الأصناف", "حذف", "ترتيب"])
    configure_table(table)
    stretch_first_column(table)
    header = table.horizontalHeader()
    header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
    header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
    header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
    table.setColumnWidth(2, 96)
    table.setColumnWidth(3, 92)
    table.verticalHeader().setVisible(False)
    table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
    table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    table.setSizeAdjustPolicy(QAbstractItemView.SizeAdjustPolicy.AdjustToContents)
    layout.addWidget(table)

    add_row = QHBoxLayout()
    add_edit = QLineEdit(card)
    add_edit.setPlaceholderText("اسم تصنيف جديد…")
    add_btn = QPushButton("إضافة تصنيف", card)
    add_btn.setProperty("kind", "success")
    add_row.addWidget(add_edit)
    add_row.addWidget(add_btn)
    layout.addLayout(add_row)

    page._feature_categories_card = {
        "frame": card,
        "table": table,
        "add_edit": add_edit,
        "add_btn": add_btn,
        "shown": None,
    }
    table.itemChanged.connect(lambda item: _on_name_changed(page, item))
    add_btn.clicked.connect(lambda _checked=False: _add_category(page))
    add_edit.returnPressed.connect(lambda: _add_category(page))

    host_layout = page.layout()
    if host_layout is None:
        return
    index = host_layout.indexOf(page.category_filter)
    if index >= 0:
        host_layout.insertWidget(index + 1, card)
    else:
        host_layout.addWidget(card)
    _refresh_card(page)


def _wrap_inventory_page() -> None:
    module = sys.modules.get("hossgaming.pages.inventory")
    cls = getattr(module, "InventoryPage", None)
    if cls is None or id(cls) in _inventory_wrapped:
        return

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        db = args[0] if args else kwargs.get("db")
        if db is not None:
            _sync_constant(db)
        original_init(self, *args, **kwargs)
        try:
            _build_card(self)
        except Exception as exc:  # the stock page must still open without the editor
            self._feature_categories_card = None
            print(f"[categories] card failed: {exc}", file=sys.stderr)

    cls.__init__ = __init__

    original_refresh = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        if getattr(self, "_feature_categories_card", None) is not None:
            _refresh_card(self)
        return result

    cls.refresh = refresh
    _inventory_wrapped.add(id(cls))


def _sync_pages() -> None:
    """Sync the saved names into the constant before the other category bars build."""
    for module_name, class_name in (
        ("hossgaming.pages.products", "ProductsPage"),
        ("hossgaming.pages.cafe", "CafePage"),
    ):
        cls = getattr(sys.modules.get(module_name), class_name, None)
        if cls is None or id(cls) in _pages_synced:
            continue
        _pages_synced.add(id(cls))

        original = cls.__init__

        def make(original=original):
            def __init__(self, *args, **kwargs):
                db = args[0] if args else kwargs.get("db")
                if db is not None:
                    _sync_constant(db)
                original(self, *args, **kwargs)

            return __init__

        cls.__init__ = make()


def install() -> None:
    import importlib

    importlib.import_module("hossgaming.pages.inventory")
    _wrap_inventory_page()
    importlib.import_module("hossgaming.pages.products")
    importlib.import_module("hossgaming.pages.cafe")
    _sync_pages()
