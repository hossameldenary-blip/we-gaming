from __future__ import annotations

import json
import sqlite3
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
)

from .db import DatabaseError
from .theme import ask_confirm, show_error, show_info

DEVICE_NUMBERS_SETTING = "device_display_numbers"
_inventory_wrapped: set[int] = set()
_settings_wrapped: set[int] = set()


def _delete_allowed(page) -> bool:
    try:
        user = getattr(page.window(), "user", None)
        permission = getattr(user, "can_delete_products", None)
        return bool(permission() if callable(permission) else permission)
    except RuntimeError:
        return False


def _remove_inventory_product(page, product_id: int) -> None:
    if not _delete_allowed(page):
        show_error(page, "صلاحية حذف المنتجات متاحة للمالك فقط.")
        return
    try:
        product = page.db.get_product(product_id)
    except DatabaseError as exc:
        show_error(page, str(exc))
        return
    if not ask_confirm(
        page,
        f"هل تريد إزالة الصنف «{product['name']}» من المخزون؟ ستبقى الفواتير السابقة محفوظة.",
    ):
        return
    try:
        page.db.delete_product(product_id)
        page.refresh()
        show_info(page, "تم إزالة الصنف من المخزون.")
        page.inventory_saved.emit()
    except DatabaseError as exc:
        show_error(page, str(exc))


def _add_inventory_remove_actions(page) -> None:
    table = getattr(page, "table", None)
    if not isinstance(table, QTableWidget):
        return
    action_column = 6
    if table.columnCount() < action_column + 1:
        table.setColumnCount(7)
    table.setHorizontalHeaderItem(action_column, QTableWidgetItem("إزالة الصنف"))
    table.horizontalHeader().setSectionResizeMode(action_column, QHeaderView.ResizeMode.ResizeToContents)

    products = {str(product["name"]): int(product["id"]) for product in page.db.list_products()}
    for row in range(table.rowCount()):
        name_item = table.item(row, 0)
        if name_item is None:
            continue
        product_id = products.get(name_item.text())
        if product_id is None:
            continue
        name_item.setData(Qt.ItemDataRole.UserRole, product_id)
        button = QPushButton("إزالة")
        button.setProperty("kind", "danger")
        button.setEnabled(_delete_allowed(page))
        if not button.isEnabled():
            button.setToolTip("صلاحية إزالة الأصناف متاحة للمالك فقط.")
        button.clicked.connect(
            lambda _checked=False, pid=product_id: _remove_inventory_product(page, pid)
        )
        table.setCellWidget(row, action_column, button)


def _wrap_inventory_page() -> None:
    module = sys.modules.get("hossgaming.pages.inventory")
    cls = getattr(module, "InventoryPage", None)
    if cls is None or id(cls) in _inventory_wrapped:
        return
    original = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        _add_inventory_remove_actions(self)
        return result

    cls.refresh = refresh
    _inventory_wrapped.add(id(cls))


def _device_number_map(page) -> dict[str, int]:
    cached = getattr(page, "_feature_device_numbers", None)
    if cached is not None:
        return cached
    raw = page.db.get_app_setting(DEVICE_NUMBERS_SETTING, "{}")
    try:
        values = json.loads(raw)
    except json.JSONDecodeError as exc:
        show_error(page, f"تعذر قراءة أرقام الأجهزة المحفوظة: {exc}")
        values = {}
    if not isinstance(values, dict):
        show_error(page, "إعداد أرقام الأجهزة غير صالح؛ سيتم استخدام أرقام الأجهزة الحالية.")
        values = {}
    result: dict[str, int] = {}
    for key, value in values.items():
        try:
            number = int(value)
            int(key)
        except (TypeError, ValueError):
            show_error(page, "يوجد رقم جهاز محفوظ بصيغة غير صحيحة؛ سيتم تجاهله.")
            continue
        if isinstance(value, bool) or number < 1:
            show_error(page, "يوجد رقم جهاز محفوظ بصيغة غير صحيحة؛ سيتم تجاهله.")
            continue
        result[str(key)] = number
    page._feature_device_numbers = result
    return result


def _card_number(page, card, known_numbers: dict[str, int]) -> int:
    device_id = card.get("id")
    if device_id is not None:
        try:
            return known_numbers.get(str(int(device_id)), int(device_id))
        except (TypeError, ValueError):
            pass
    numbers = [
        int(item["number"].value())
        for item in page.device_cards
        if item is not card and item.get("number") is not None
    ]
    return max(numbers, default=0) + 1


def _refresh_device_card_label(card) -> None:
    number = card.get("number")
    frame = card.get("frame")
    if number is None or frame is None:
        return
    for label in frame.findChildren(QLabel):
        if label.text().startswith("الجهاز رقم "):
            label.setText(f"الجهاز رقم {number.value()}")


def _attach_device_number(page, card) -> None:
    if card.get("number") is not None:
        return
    fields = card.get("fields")
    if not isinstance(fields, QBoxLayout):
        return
    known_numbers = _device_number_map(page)
    number = QSpinBox(card.get("frame"))
    number.setRange(1, 9999)
    number.setPrefix("رقم ")
    number.setFixedWidth(130)
    number.setToolTip("رقم العرض لا يغيّر معرّف الجهاز أو سجلاته.")
    number.setValue(_card_number(page, card, known_numbers))
    fields.addWidget(number)
    card["number"] = number
    number.valueChanged.connect(lambda _value, item=card: _refresh_device_card_label(item))
    _refresh_device_card_label(card)


def _active_device_count(page) -> int:
    devices = page.db.list_devices(include_inactive=True)
    return sum(1 for device in devices if device["is_active"] and not device["is_archived"])


def _refresh_device_count(page) -> None:
    control = getattr(page, "_feature_device_count", None)
    if control is None:
        return
    control.setValue(
        sum(1 for card in page.device_cards if card["active"] and not card["archived"])
    )


def _apply_device_count(page) -> None:
    permission = getattr(page.user, "can_edit_devices", None)
    if not callable(permission) or not permission():
        show_error(page, "لا تملك صلاحية إدارة الأجهزة.")
        return

    try:
        all_devices = [
            device
            for device in page.db.list_devices(include_inactive=True)
            if not device["is_archived"]
        ]
        active = [device for device in all_devices if device["is_active"]]
        target = int(page._feature_device_count.value())
        difference = target - len(active)
        if difference == 0:
            show_info(page, "عدد الأجهزة مضبوط بالفعل.")
            return

        page.save_devices()
        if not getattr(page, "_feature_last_save_succeeded", False):
            _refresh_device_count(page)
            return
        all_devices = [
            device
            for device in page.db.list_devices(include_inactive=True)
            if not device["is_archived"]
        ]
        active = [device for device in all_devices if device["is_active"]]
        difference = target - len(active)
        if difference == 0:
            show_info(page, "عدد الأجهزة مضبوط بالفعل.")
            return

        if difference < 0:
            candidates = sorted(active, key=lambda device: int(device["id"]), reverse=True)[: -difference]
            busy = [
                int(device["id"])
                for device in candidates
                if page.db.get_open_session(int(device["id"])) is not None
            ]
            if busy:
                show_error(
                    page,
                    "لا يمكن تقليل العدد الآن؛ توجد جلسات مفتوحة على الأجهزة: "
                    + "، ".join(map(str, busy)),
                )
                _refresh_device_count(page)
                return
            if not ask_confirm(
                page,
                f"سيتم تعطيل {len(candidates)} جهاز من القائمة الجديدة، مع الاحتفاظ بسجلاتها. هل تريد المتابعة؟",
            ):
                _refresh_device_count(page)
                return
            for device in candidates:
                page.db.set_device_active(int(device["id"]), False)
            page.refresh()
            page.devices_changed.emit()
            show_info(page, f"تم ضبط عدد الأجهزة إلى {target}.")
            return

        inactive = sorted(
            (device for device in all_devices if not device["is_active"]),
            key=lambda device: int(device["id"]),
        )
        to_activate = inactive[:difference]
        for device in to_activate:
            page.db.set_device_active(int(device["id"]), True)
        remaining = difference - len(to_activate)
        if remaining:
            existing_names = {str(device["name"]) for device in all_devices}
            next_device_number = (
                max((int(device["id"]) for device in all_devices), default=0) + 1
            )
            for _ in range(remaining):
                page.add_device_card()
                card = page.device_cards[-1]
                while f"جهاز {next_device_number}" in existing_names:
                    next_device_number += 1
                device_name = f"جهاز {next_device_number}"
                card["name"].setText(device_name)
                existing_names.add(device_name)
                next_device_number += 1
            page.save_devices()
            return
        page.refresh()
        page.devices_changed.emit()
        show_info(page, f"تم ضبط عدد الأجهزة إلى {target}.")
    except DatabaseError as exc:
        page.refresh()
        show_error(page, str(exc))


def _persist_device_numbers(page, numbers: dict[str, int]) -> None:
    page.db.update_app_settings(
        {
            DEVICE_NUMBERS_SETTING: json.dumps(
                numbers, ensure_ascii=False, sort_keys=True
            )
        }
    )
    page._feature_device_numbers = {
        str(device_id): int(number) for device_id, number in numbers.items()
    }


def _wrap_settings_page() -> None:
    module = sys.modules.get("hossgaming.pages.settings")
    cls = getattr(module, "SettingsPage", None)
    if cls is None or id(cls) in _settings_wrapped:
        return

    original_add_card = cls._add_device_card

    def add_device_card_row(self, *args, **kwargs):
        result = original_add_card(self, *args, **kwargs)
        if self.device_cards:
            _attach_device_number(self, self.device_cards[-1])
        _refresh_device_count(self)
        return result

    cls._add_device_card = add_device_card_row

    original_refresh = cls.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        for card in self.device_cards:
            _attach_device_number(self, card)
        _refresh_device_count(self)
        return result

    cls.refresh = refresh

    original_save = cls.save_devices

    def save_devices(self, *args, **kwargs):
        self._feature_last_save_succeeded = False
        cards = [
            card
            for card in self.device_cards
            if not card["archived"] and card.get("number") is not None
        ]
        numbers = [int(card["number"].value()) for card in cards]
        if len(numbers) != len(set(numbers)):
            show_error(self, "رقم كل جهاز يجب أن يكون مختلفاً.")
            return

        old_ids = {
            int(device["id"])
            for device in self.db.list_devices(include_inactive=True)
        }
        new_cards = [card for card in cards if card.get("id") is None]
        card_numbers = [
            (int(card["id"]), int(card["number"].value()))
            for card in cards
            if card.get("id") is not None
        ]
        new_card_numbers = [
            int(card["number"].value())
            for card in cards
            if card.get("id") is None
        ]
        original_db_save = self.db.save_device_settings
        saved = False

        def tracked_save(updates, additions):
            nonlocal saved
            result = original_db_save(updates, additions)
            saved = True
            return result

        self.db.save_device_settings = tracked_save
        try:
            result = original_save(self, *args, **kwargs)
        finally:
            self.db.save_device_settings = original_db_save
        if not saved:
            return result

        all_devices = self.db.list_devices(include_inactive=True)
        new_ids = sorted(
            int(device["id"])
            for device in all_devices
            if int(device["id"]) not in old_ids
        )
        numbers_by_id = {str(device_id): number for device_id, number in card_numbers}
        if len(new_ids) < len(new_cards):
            show_error(
                self,
                "تم حفظ إعدادات الأجهزة، لكن تعذر ربط أرقام بعض الأجهزة الجديدة. أعد فتح الإعدادات وتحقق من أرقامها.",
            )
            return result
        for device_id, number in zip(new_ids, new_card_numbers):
            numbers_by_id[str(device_id)] = number
        try:
            _persist_device_numbers(self, numbers_by_id)
        except (DatabaseError, sqlite3.Error) as exc:
            show_error(self, f"تم حفظ الأجهزة لكن تعذر حفظ أرقامها: {exc}")
            self.refresh()
            return result
        self._feature_last_save_succeeded = True
        self.refresh()
        return result

    cls.save_devices = save_devices

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        self._feature_device_numbers = None
        self._feature_last_save_succeeded = False
        original_init(self, *args, **kwargs)
        add_button = next(
            (
                button
                for button in self.findChildren(QPushButton)
                if "إضافة جهاز" in button.text()
            ),
            None,
        )
        if add_button is not None and add_button.parentWidget() is not None:
            toolbar = add_button.parentWidget().layout()
            if isinstance(toolbar, QBoxLayout):
                title = QLabel("عدد الأجهزة:")
                count = QSpinBox(self)
                count.setRange(0, 9999)
                count.setObjectName("DeviceCountSpin")
                count.setToolTip("عدد الأجهزة النشطة في قائمة الأجهزة.")
                apply_button = QPushButton("تطبيق العدد", self)
                apply_button.setProperty("kind", "primary")
                apply_button.clicked.connect(lambda: _apply_device_count(self))
                editable = bool(self.user.can_edit_devices())
                title.setEnabled(editable)
                count.setEnabled(editable)
                apply_button.setEnabled(editable)
                toolbar.addWidget(title)
                toolbar.addWidget(count)
                toolbar.addWidget(apply_button)
                self._feature_device_count = count
                _refresh_device_count(self)
        self._feature_numbered_device_page = True

    cls.__init__ = __init__
    _settings_wrapped.add(id(cls))


def install() -> None:
    import importlib

    importlib.import_module("hossgaming.pages.inventory")
    importlib.import_module("hossgaming.pages.settings")
    _wrap_inventory_page()
    _wrap_settings_page()
