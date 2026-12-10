"""تقارير الطلب بالكود جوه شاشة التقارير الموجودة (``hossgaming.qrreport``) — المرحلة ٨.

شاشة التقارير الأصلية (``pages.reports``) بتشتغل بـ ``QThread`` يقرا من مسار
القاعدة، وبتحسب إيراد الجلسة من جدول ``sales``. طلبات الكود المقبولة بتترحل
أصلاً على حساب الأوضة (``qrorders`` → ``add_device_tab_item``) وبتدخل فاتورة
قفل الأوضة، فالمبلغ محسوب في التقارير القديمة مرة واحدة. اللي ناقص هو
**التفصيل**: قد إيه من ده جه من الكود، وأنهي أوضة، وأنهي أصناف، ومين عمل إيه.

الطبقة دي بتزوّد خامس تبويب «طلبات QR» جوّه نفس الـ ``QTabWidget`` بتاع
الشاشة، وتعبّيه من ``qrdata.qr_stats`` + ``qrdata.qr_activity`` (نفس القاعدة،
مافيش جدول جديد، مافيش احتساب تاني للمبلغ).

* المفتاح الرئيسي مقفول → التبويب بيختفي (وشاشة التقارير الأصلية زي ما هي).
* التبويب بياخد نفس «الفترة» اللي مختارها الموظف (يومي/شهري/مخصصة).
* الأرقام = الطلبات اللي نزلت فعلياً على حساب الأوضة؛ المرفوض والملغي مش مبيعات.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import (
    QGridLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

MODULE_NAME = "qrreport"
PANEL_NAME = "QrReportPanel"
TAB_LABEL = "طلبات QR"
AUDIT_LIMIT = 200
DATE_FORMAT = "yyyy-MM-dd"

ROOM_COLUMNS = ("الأوضة", "عدد الطلبات", "الإجمالي")
ITEM_COLUMNS = ("الصنف", "الكمية", "الإجمالي")
AUDIT_COLUMNS = ("الوقت", "العملية", "الموظف")

#: (مفتاح من qr_stats، العنوان، لون الكارت)
SUMMARY_CARDS = (
    ("orders", "طلبات منفّذة", "blue"),
    ("revenue", "مبيعات الكود", "purple"),
    ("average", "متوسط الطلب", "green"),
    ("rejected", "مرفوضة", "orange"),
    ("cancelled", "ملغية", "red"),
    ("active_sessions", "أكواد نشطة", "gold"),
    ("print_failures", "طباعة فاشلة", "red"),
)
HINT = ("الأرقام دي تفصيل لجوه فواتير الجلسات الموجودة — مش مصدر تاني للإيراد: "
        "كل طلب مقبول اتسجّل على حساب الأوضة واتفاتورة معاه مرة واحدة. "
        "المرفوض والملغى مش مبيعات.")
LOCKED_MESSAGE = "نظام الطلب بالكود مقفول من الإعدادات: مافيش بيانات."


def _log(*parts) -> None:
    print("[qrreport]", *parts)


def data():
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            module = __import__("hossgaming.qrdata", fromlist=["qrdata"])
        except Exception:
            return None
    return module


def _widgets():
    try:
        from . import widgets
    except Exception:
        return None
    return widgets


def _title(text: str) -> QLabel:
    widgets = _widgets()
    maker = getattr(widgets, "SectionTitle", None) if widgets else None
    if callable(maker):
        try:
            return maker(text)
        except Exception as exc:
            _log("section title failed:", exc)
    label = QLabel(text)
    label.setObjectName("SectionTitle")
    return label


def _money(value) -> str:
    widgets = _widgets()
    formatter = getattr(widgets, "money", None) if widgets else None
    if callable(formatter):
        try:
            return str(formatter(float(value or 0.0)))
        except Exception as exc:
            _log("money format failed:", exc)
    return f"{float(value or 0.0):.2f} ج.م"


def _tuned(table: QTableWidget) -> QTableWidget:
    widgets = _widgets()
    configure = getattr(widgets, "configure_table", None) if widgets else None
    if callable(configure):
        try:
            configure(table)
        except Exception as exc:
            _log("configure_table failed:", exc)
    return table


def _fill(table: QTableWidget, rows: list[tuple]) -> None:
    table.clearContents()
    table.setRowCount(len(rows))
    for position, values in enumerate(rows):
        for column, value in enumerate(values):
            table.setItem(position, column, QTableWidgetItem(str(value)))


def period_of(page) -> tuple[str, str]:
    """نفس الفترة اللي مختارها الموظف في شاشة التقارير."""
    try:
        start = page.from_date.date().toString(DATE_FORMAT)
        end = page.to_date.date().toString(DATE_FORMAT)
    except Exception:
        return ("", "")
    return (str(start), str(end))


class QrReportPanel(QWidget):
    """تبويب «طلبات QR»: كروت ملخص + أعلى الأوض + أعلى الأصناف + سجل العمليات."""

    def __init__(self, db, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.db = db
        self.setObjectName(PANEL_NAME)
        self.last: dict = {}
        self.period: tuple[str, str] = ("", "")
        self.cards: dict[str, QLabel] = {}
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 10, 4, 4)
        layout.setSpacing(12)
        layout.addWidget(_title(TAB_LABEL))
        self.hint = QLabel(HINT)
        self.hint.setObjectName("PageHint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        widgets = _widgets()
        maker = getattr(widgets, "StatCard", None) if widgets else None
        for position, (key, caption, accent) in enumerate(SUMMARY_CARDS):
            card = None
            if callable(maker):
                try:
                    card = maker(caption, accent, self)
                except Exception as exc:
                    _log("stat card failed:", exc)
                    card = None
            if card is None:
                card = QLabel(f"{caption}: —")
                card.setObjectName("QrStatCard")
            card.setToolTip(caption)
            self.cards[key] = card
            grid.addWidget(card, position // 4, position % 4)
        grid.setColumnStretch(4, 1)
        layout.addLayout(grid)

        layout.addWidget(_title("أعلى الأوض"))
        self.rooms_table = _tuned(_make_table(ROOM_COLUMNS))
        layout.addWidget(self.rooms_table)
        layout.addWidget(_title("أعلى الأصناف"))
        self.items_table = _tuned(_make_table(ITEM_COLUMNS))
        layout.addWidget(self.items_table)
        layout.addWidget(_title("سجل عمليات الكود"))
        self.audit_table = _tuned(_make_table(AUDIT_COLUMNS))
        layout.addWidget(self.audit_table)
        layout.addStretch(1)

    # -- البيانات ------------------------------------------------------------

    def reload(self, start_day: str = "", end_day: str = "") -> dict:
        module = data()
        self.period = (str(start_day or ""), str(end_day or ""))
        if module is None or self.db is None:
            self.hint.setText("طبقة بيانات الكود مش مركّبة.")
            return {}
        try:
            enabled = bool(module.qr_enabled(self.db))
        except Exception as exc:
            _log("master read failed:", exc)
            enabled = False
        if not enabled:
            self.last = {}
            self.hint.setText(LOCKED_MESSAGE)
            self._show({}, [])
            return {}
        try:
            stats = dict(module.qr_stats(self.db, *self.period))
            activity = list(module.qr_activity(self.db, *self.period,
                                               limit=AUDIT_LIMIT))
        except Exception as exc:
            _log("stats failed:", exc)
            self.hint.setText(f"تعذّر حساب أرقام الكود: {exc}")
            return {}
        self.last = stats
        self.hint.setText(HINT)
        self._show(stats, activity)
        return stats

    def _show(self, stats: dict, activity: list[dict]) -> None:
        values = {
            "orders": str(int(stats.get("orders") or 0)),
            "revenue": _money(stats.get("revenue")),
            "average": _money(stats.get("average")),
            "rejected": str(int(stats.get("rejected") or 0)),
            "cancelled": str(int(stats.get("cancelled") or 0)),
            "active_sessions": str(int(stats.get("active_sessions") or 0)),
            "print_failures": str(int(stats.get("print_failures") or 0)),
        }
        for key, card in self.cards.items():
            text = values.get(key, "—")
            setter = getattr(card, "set_value", None)
            if callable(setter):
                try:
                    setter(text)
                    continue
                except Exception as exc:
                    _log("stat value failed:", exc)
            card.setText(f"{card.toolTip()}: {text}")
        _fill(self.rooms_table, [
            (row.get("name") or row.get("device_id"), row.get("orders"),
             _money(row.get("total"))) for row in stats.get("top_rooms") or []])
        _fill(self.items_table, [
            (row.get("name"), row.get("qty"), _money(row.get("total")))
            for row in stats.get("top_products") or []])
        _fill(self.audit_table, [
            (_clock(row.get("created_at")), row.get("description"),
             row.get("username") or "—") for row in activity])


def _make_table(columns: tuple[str, ...]) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(list(columns))
    table.verticalHeader().setVisible(False)
    table.setWordWrap(True)
    return table


def _clock(stamp) -> str:
    text = str(stamp or "")
    return text[11:19] if len(text) >= 19 else text


# --------------------------------------------------------------------------
# التركيب


_panels: "dict[int, QrReportPanel]" = {}


def panel_of(page) -> QrReportPanel | None:
    return _panels.get(id(page))


def panels() -> list[QrReportPanel]:
    return [panel for panel in _panels.values() if panel is not None]


def _attach(page) -> int:
    tabs = getattr(page, "tabs", None)
    if tabs is None or id(page) in _panels:
        return 0
    panel = QrReportPanel(getattr(page, "db", None), tabs)
    index = int(tabs.addTab(panel, TAB_LABEL))
    _panels[id(page)] = panel
    page._qr_report_index = index
    _sync(page)
    panel.reload(*period_of(page))
    return 1


def _set_visible(tabs, index: int, visible: bool) -> None:
    """يخفي التبويب كله (العنوان كمان) من غير ما يمسح باقية التبويبات."""
    try:
        if hasattr(tabs, "setTabVisible"):
            tabs.setTabVisible(int(index), bool(visible))
            return
    except Exception as exc:
        _log("setTabVisible failed:", exc)
    widget = tabs.widget(int(index)) if hasattr(tabs, "widget") else None
    if widget is not None:
        widget.setVisible(bool(visible))


def _sync(page) -> int:
    module = data()
    tabs = getattr(page, "tabs", None)
    index = getattr(page, "_qr_report_index", None)
    panel = panel_of(page)
    if module is None or tabs is None or index is None or panel is None:
        return 0
    try:
        enabled = bool(module.qr_enabled(page.db))
    except Exception as exc:
        _log("master read failed:", exc)
        enabled = False
    _set_visible(tabs, int(index), enabled)
    return 1 if enabled else 0


def refresh_page(page) -> dict:
    """يحدّث التبويب بنفس الفترة المختارة (بتستعملها الفحوصات)."""
    panel = panel_of(page)
    if panel is None:
        return {}
    _sync(page)
    return panel.reload(*period_of(page))


def _wrap_reports_class() -> int:
    module = sys.modules.get("hossgaming.pages.reports")
    cls = getattr(module, "ReportsPage", None) if module is not None else None
    if cls is None or getattr(cls, "_qrreport", False):
        return 0
    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _attach(self)
        except Exception as exc:
            _log("attach failed:", exc)

    original_refresh = getattr(cls, "refresh", None)

    __init__.__qualname__ = getattr(original_init, "__qualname__",
                                    "ReportsPage.__init__")
    cls.__init__ = __init__  # type: ignore[method-assign]

    if callable(original_refresh):
        def refresh(self, *args, **kwargs):
            result = original_refresh(self, *args, **kwargs)
            try:
                _sync(self)
                panel = panel_of(self)
                if panel is not None:
                    panel.reload(*period_of(self))
            except Exception as exc:
                _log("refresh failed:", exc)
            return result

        refresh.__name__ = "refresh"
        refresh.__qualname__ = getattr(original_refresh, "__qualname__",
                                       "ReportsPage.refresh")
        cls.refresh = refresh  # type: ignore[assignment]

    cls._qrreport = True
    return 1


def attach_existing(window) -> int:
    """لو شاشة التقارير اتعملت قبل التركيب (بتتبني أول ما يتنقل ليها)."""
    done = 0
    if window is None:
        return 0
    for widget in window.findChildren(QWidget):
        if type(widget).__name__ == "ReportsPage":
            done += _attach(widget)
    return done


def install(window=None) -> int:
    """يركّب تبويب الكود. آمن لو اتنادى أكتر من مرة."""
    if data() is None:
        _log("qrdata missing — the QR tab stays off")
        return 0
    done = _wrap_reports_class()
    if window is not None:
        done += attach_existing(window)
    _log("installed")
    return done


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
