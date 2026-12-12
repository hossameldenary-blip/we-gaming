# -*- coding: utf-8 -*-
"""مديونيات العملاء داخل صفحة التقارير: تاب إضافي فقط، بدون تغيير أي تقرير قائم."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

TAB_TITLE = "مديونيات العملاء"


def _log(message: str, exc: BaseException | None = None) -> None:
    try:
        db = getattr(sys.modules.get("hossgaming.premium"), "_active_db", None)
        from hossgaming import sync_client

        sync_client.log_debug(db, f"[debts] {message}", exc)
    except Exception:
        pass


def _rows(db) -> list[tuple]:
    try:
        return db._conn.execute(
            """
            SELECT c.id, c.name,
                   COALESCE(SUM(CASE WHEN cc.kind = 'charge' THEN cc.amount ELSE 0 END), 0) AS charged,
                   COALESCE(SUM(CASE WHEN cc.kind = 'payment' THEN cc.amount ELSE 0 END), 0) AS paid
            FROM customers c
            LEFT JOIN customer_credits cc ON cc.customer_id = c.id
            GROUP BY c.id, c.name
            HAVING charged <> 0 OR paid <> 0
            ORDER BY (charged - paid) DESC, c.name COLLATE NOCASE
            """
        ).fetchall()
    except Exception:
        return []


def _fill(table: QTableWidget, db) -> None:
    rows = _rows(db)
    table.setRowCount(len(rows))
    for index, (customer_id, name, charged, paid) in enumerate(rows):
        balance = round(float(charged or 0) - float(paid or 0), 2)
        values = [str(name), f"{float(charged or 0):.2f}", f"{float(paid or 0):.2f}", f"{balance:.2f}"]
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setData(Qt.ItemDataRole.UserRole, int(customer_id))
            if column:
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(index, column, item)


def _add_tab(page) -> None:
    tabs = page.findChild(QTabWidget)
    if tabs is None:
        return
    for index in range(tabs.count()):
        if tabs.tabText(index) == TAB_TITLE:
            return
    db = getattr(page, "db", None)
    if db is None:
        return
    panel = QWidget(page)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(8)
    hint = QLabel("إجمالي المديونيات = الآجل − المدفوع لكل عميل.", panel)
    hint.setObjectName("PageHint")
    table = QTableWidget(panel)
    table.setColumnCount(4)
    table.setHorizontalHeaderLabels(["العميل", "الآجل", "المدفوع", "الرصيد"])
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setStretchLastSection(False)
    table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    table.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    layout.addWidget(hint)
    layout.addWidget(table, 1)

    def refresh(_index: int | None = None) -> None:
        if tabs.currentWidget() is panel:
            _fill(table, db)

    _fill(table, db)
    tabs.addTab(panel, TAB_TITLE)
    tabs.currentChanged.connect(refresh)


def install() -> None:
    module = sys.modules.get("hossgaming.pages.reports")
    cls = getattr(module, "ReportsPage", None) if module is not None else None
    if cls is None or getattr(cls, "_debts_installed", False):
        return
    cls._debts_installed = True
    original_init = getattr(cls, "__init__", None)
    if not callable(original_init):
        return

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        QTimer.singleShot(0, lambda: _add_tab(self))

    __init__.__name__ = "__init__"
    __init__._debts_init = True
    cls.__init__ = __init__
