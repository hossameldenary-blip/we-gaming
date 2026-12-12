"""hossgaming.layout — إصلاح مشترك للتزاحم في كل الشاشات (هندسة بس).

الفحص (``probe\\audit_layout.py`` + ``probe\\measure_tables.py``) طلع بأسباب
واحدة مشتركة بتظهر في أكتر من شاشة، فالاتصلحت في مصدرها بدل شاشة شاشة:

1. ``QHeaderView`` بيحمل حد أدنى لعرض العمود = 141 بكسل (افتراضي الستايل مع خط
   العربية 14px). أي جدول من 5-8 أعمدة بيطلع 705-1128 بكسل جوّه عرض 614-638،
   فالأعمدة بتتقطع و«اسكرول» أفقي بيظهر في المخزون والصندوق والتقارير.
2. أزرار داخل صفوف الجداول: ``QPushButton`` الأساسي ``min-height: 38px`` مع
   ``padding: 8px 14px`` = 56 بكسل ارتفاع، بينما ``configure_table`` بتثبّت
   ارتفاع الصف على 44 → الزر بيتقص. وعرض العمود بيحسب من *النص* مش من الزر
   (``ResizeToContents`` ماقيسش ``setCellWidget``) فـ«إيقاف» محتاج 64 وليه 46.
3. ``textElideMode`` الافتراضي ``ElideRight`` على كل جداول البرنامج → أي نص
   عربي أطول من العمود بيتقطع بـ«…».
4. جداول اتضغطت لارتفاع 10 و1 بكسل جوّه صفحة المخزون لأن مفيش حد أدنى للجدول،
   فـ3 صفوف (132 بكسل) مش باين منهم أي حاجة.
5. هوامش الصفحات (24,20) والمسافة 14 بتاكل من الرصيد الرأسي، فاللي تحت الجدول
   (زرار/سطر معلومة) بيطلع برّه الشاشة من غير ما الصفحة تعمل اسكرول.

مفيش أي تغيير في الألوان أو الخطوط أو المنطق أو قاعدة البيانات: العرض والارتفاع
والمسافات بس، وكل القواعد في مكان واحد مشترك.
"""

from __future__ import annotations

from . import theme_constants

from . import theme

import sys
from weakref import WeakSet

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (  # noqa: E402
    QFrame, QHeaderView, QLayout, QPushButton, QScrollArea, QTableWidget,
    QVBoxLayout, QWidget,
)

MODULE_NAME = "layout"

# عرض عمود معقول بالنسبة لجدول عربي: «الحالة»=56، «تاريخ»≈110، وزرار صغير ≈60.
SECTION_FLOOR = 44
# ``QTableWidget::item { padding: 6px 8px }`` الأصلي بيخصم 16 بكسل من عرض الخلية
# قبل ما يديها للـ widget اللي جوّاها، فزيادة العرض لازم تعوّضها.
CELL_INSET = 20
# ونفس الحاجة بيخصم 12 بكسل من ارتفاع الصف.
CELL_INSET_V = 14
# جدول من غير حد أدنى بيتضغط لأقل من صف واحد (10 و1 بكسل في المخزون/الصندوق).
MIN_VISIBLE_ROWS = 3
ROW_HEIGHT = 44
FIT_INTERVAL_MS = 400

# قواعد هندسية بس — مفيش لون ولا حجم خط بيتغير هنا.
EXTRA_QSS = """
/* الأزرار اللي جوه صفوف الجداول: نفس الخط ونفس اللون، بس من غير ما تفرض
   ارتفاع أكبر من 34 بكسل اللي الكود الأصلي بيحطّه للأزرار دي بنفسه
   (setMinimumHeight(34) + setMaximumHeight(46)) — وإلا الزر بيتقص من تحت. */
QTableWidget QPushButton, QTableView QPushButton {
    min-height: 22px;
    padding: 2px 10px;
}
QTableWidget QToolButton, QTableView QToolButton {
    min-height: 24px;
    padding: 2px 8px;
}
/*شرطة الفئات (CategoryFilter): نفس الزرار بس أصغر، عشان الأعمدة تكتفي بسطر أو
  اتنين والصفحة كلها تدخل الشاشة من غير ما العناصر تتداخل*/
QWidget#CategoryFilter QPushButton {
    min-height: 18px;
    padding: 1px 10px;
}
/* راس العمود كان 10 بكسل من كل الجهات = 40+ للصف، وده كان بياكل ارتفاع الجدول */
QHeaderView::section {
    padding: 7px 8px;
}
/* الاسكرول الأفقي ما كانش ليه أي قاعدة أصلًا (العمودي بس) */
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px 4px;
}
QScrollBar::handle:horizontal {
    background: palette(mid);
    min-width: 28px;
    border-radius: 5px;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}
"""

# هوامش/مسافات موحّدة لصفحات المحتوى
PAGE_MARGINS = (16, 16, 16, 16)
PAGE_SPACING = 12
# ``widgets.CategoryFilter`` بيحسب عدد الأعمدة من فتحة 104 بكسل للشرطة،
# لكن القواعد العامة بتدي الشرطة ارتفاع 52 — آخر سطر بيطلع برّه الحاوية.
CATEGORY_FILTER = "CategoryFilter"
CHIP_FLOOR = 260

_TABLES = WeakSet()
_patched: set[str] = set()


def _log(*parts) -> None:
    print("[layout]", *parts, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- stylesheet
def _wrap_apply_theme(theme_mod) -> None:
    original = theme_mod.apply_theme

    def apply_theme(app, mode="dark"):
        result = original(app, mode)
        try:
            sheet = app.styleSheet()
            if EXTRA_QSS.strip() not in sheet:
                app.setStyleSheet(sheet + "\n" + EXTRA_QSS)
        except Exception as exc:  # pragma: no cover
            _log("stylesheet:", exc)
        return result

    apply_theme.__name__ = "apply_theme"
    theme_mod.apply_theme = apply_theme
    _rebind("apply_theme", original, apply_theme)


# ------------------------------------------------------------------- tables
def _fit_cells(table: QTableWidget) -> int:
    """ResizeToContents ignores cell widgets, so grown columns must become Interactive."""
    if getattr(table, "_roomflow_pinned", False):
        return 0  # جداول الأوضة هندستها ثابتة في roomflow — تحريكها هنا يعني تهويز
    header = table.horizontalHeader()
    growable = (
        QHeaderView.ResizeMode.Interactive,
        QHeaderView.ResizeMode.ResizeToContents,
    )
    changed = 0
    for row in range(table.rowCount()):
        wanted_height = table.verticalHeader().defaultSectionSize()
        for col in range(table.columnCount()):
            cell = table.cellWidget(row, col)
            if cell is not None:
                if not cell.isVisible():
                    continue
                hint = cell.minimumSizeHint()
                wanted_height = max(wanted_height, hint.height() + CELL_INSET_V)
                need = max(hint.width(), cell.sizeHint().width()) + CELL_INSET
            else:
                item = table.item(row, col)
                if item is None:
                    continue
                need = table.fontMetrics().horizontalAdvance(item.text()) + CELL_INSET
            title = table.horizontalHeaderItem(col)
            if title is not None:
                need = max(need, table.fontMetrics().horizontalAdvance(title.text()) + CELL_INSET)
            if header.sectionResizeMode(col) not in (*growable, QHeaderView.ResizeMode.Stretch):
                continue
            if need > table.columnWidth(col):
                if header.sectionResizeMode(col) != QHeaderView.ResizeMode.Interactive:
                    header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
                table.setColumnWidth(col, need)
                changed += 1
        if table.rowHeight(row) < wanted_height:
            table.setRowHeight(row, wanted_height)
            changed += 1
    return changed


def _tune_table(table: QTableWidget) -> None:
    header = table.horizontalHeader()
    if header.minimumSectionSize() > SECTION_FLOOR:
        header.setMinimumSectionSize(SECTION_FLOOR)
    table.setTextElideMode(Qt.TextElideMode.ElideNone)
    table.setWordWrap(False)
    table._layout_tuned = True
    _TABLES.add(table)


def _unstick_chips(flt) -> None:
    """الحاوية لازم تبقى أطول من آخر سطر الشرطة، وإلا السطر الأخير بيتقطع."""
    lay = flt.layout()
    if lay is None:
        return
    margins = lay.contentsMargins()
    bottom = 0
    for i in range(lay.count()):
        child = lay.itemAt(i).widget()
        if child is None or not child.isVisible():
            continue
        # min-height في الـQSS بيبقى حد أدنى صريح، فالجريد بيضغط الزرار تحت ارتفاع نصه
        need = child.minimumSizeHint().height()
        if child.minimumHeight() < need:
            child.setMinimumHeight(need)
        bottom = max(bottom, child.y() + max(child.height(), need))
    if bottom <= 0:
        return
    wanted = min(bottom + margins.bottom(), CHIP_FLOOR)
    if flt.minimumHeight() < wanted:
        flt.setMinimumHeight(wanted)


def _sweep() -> None:
    """في جداول بتتبني بإيد من غير configure_table (زي جدول الوديات في الجلسات)
    — أي جدول لسه ما اتظبطش يلحق بنفس القواعد المشتركة."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return
    for top in app.topLevelWidgets():
        try:
            children = top.findChildren(QTableWidget)
            filters = top.findChildren(QWidget)
        except RuntimeError:  # a glass shell left over from the login dialog
            continue
        for table in children:
            if not getattr(table, "_layout_tuned", False):
                try:
                    _tune_table(table)
                except RuntimeError:
                    continue
        for widget in filters:
            if type(widget).__name__ == CATEGORY_FILTER:
                try:
                    _unstick_chips(widget)
                except RuntimeError:
                    continue


def _rebind(name: str, original, wrapper) -> int:
    """``from ..widgets import configure_table`` بيربط الدالة القديمة في كل صفحة،
    فلفّ ``widgets.configure_table`` لوحده ما بيأثرش — لازم يتبدل الاسم في
    الموديولات اللي استوردته برضه."""
    fixed = 0
    for mod in list(sys.modules.values()):
        if mod is None:
            continue
        module_name = getattr(mod, "__name__", "")
        if not module_name.startswith("hossgaming"):
            continue
        try:
            if getattr(mod, name, None) is original:
                setattr(mod, name, wrapper)
                fixed += 1
        except Exception:
            continue
    return fixed


def _wrap_configure_table(widgets_mod) -> None:
    original = widgets_mod.configure_table

    def configure_table(table, *args, **kwargs):
        result = original(table, *args, **kwargs)
        try:
            _tune_table(table)
        except Exception as exc:  # pragma: no cover
            _log("configure_table:", exc)
        return result

    configure_table.__name__ = "configure_table"
    widgets_mod.configure_table = configure_table
    _log("configure_table rebound in", _rebind("configure_table", original, configure_table))


def _in_dialog(widget) -> bool:
    """``QWidget.ancestor()`` مش موجود في PySide6 — السلالم بتتلف يدويًا."""
    from PySide6.QtWidgets import QDialog

    parent = widget.parent()
    while parent is not None:
        if isinstance(parent, QDialog):
            return True
        parent = parent.parent()
    return False


def _unstick_collapsed(table: QTableWidget) -> None:
    """جدول باين ومفيه صفوف بس ارتفاعه أقل من صفين = الصفحة كلها اتضغطت."""
    if _in_dialog(table):
        return  # الديالوجات حجمها ثابت والمقصود منها كده
    if table.rowCount() < 2:
        return  # صف واحد أو جدول فاضي: الارتفاع الحالي كفاية
    row = max(table.verticalHeader().defaultSectionSize(), ROW_HEIGHT)
    visible = max(2, min(MIN_VISIBLE_ROWS, table.rowCount()))
    floor = row * visible + 40 + 8
    if table.viewport().height() < row * 2 and table.minimumHeight() < floor:
        table.setMinimumHeight(min(floor, 240))


def _ensure_window_fits(window, stack) -> None:
    """الصفحة محتاجة ارتفاع أكتر من اللي موجود؟ النافذة تتوسع لحد المتاح على الشاشة."""
    from PySide6.QtWidgets import QApplication

    screen = QApplication.primaryScreen()
    if screen is None or stack is None:
        return
    available = screen.availableGeometry().height()
    want = stack.minimumSizeHint().height()
    if want <= stack.height():
        return
    room = available - (window.height() - stack.height())
    target = min(want, max(room, stack.height()))
    # بيطالب مرة واحدة لكل طلب جديد: لو المحتوى مش قادر يدخل على الشاشة
    # مفيش معنى إن كل نص ثانية نوسّع تاني.
    if target > stack.height() and getattr(window, "_fit_wanted", -1) != want:
        window._fit_wanted = want
        window.resize(window.width(), window.height() + (target - stack.height()))
        QTimer.singleShot(300, lambda: _ensure_window_fits(window, stack))


def _ensure_fitter() -> None:
    """يبدأ المؤقّت أو يعيد تشغيله.

    ``login`` بيستورد الموديول ده قبل ما ``QApplication`` يتعمل، فـ
    ``QTimer.start()`` أول مرة بيفشل في صمت (``isActive()`` بيفضل False).
    لازم كل نداء ``install()`` يحاول تشغيله تاني.
    """
    if not _fitter_timer:
        timer = QTimer()
        timer.setInterval(FIT_INTERVAL_MS)

        def tick():
            try:
                _sweep()
                tables = list(_TABLES)
                alive = []
                for table in tables:
                    try:
                        if table.isVisible():
                            _unstick_collapsed(table)
                            _fit_cells(table)
                        alive.append(table)
                    except RuntimeError:  # the page was destroyed
                        continue
                    except Exception as exc:  # one bad table must not stop the rest
                        _log("table:", type(table).__name__, exc)
                        alive.append(table)
                _TABLES.clear()
                _TABLES.update(alive)
            except Exception as exc:  # never let a layout pass break the app
                _log("tick:", exc)

        timer.timeout.connect(tick)
        _fitter_timer.append(timer)
    timer = _fitter_timer[0]
    if not timer.isActive():
        timer.start()
    _log("fitter active:", timer.isActive())


_fitter_timer: list = []


# -------------------------------------------------------------------- pages
def _tune_page(page) -> None:
    layout = page.layout()
    if not isinstance(layout, QVBoxLayout):
        return
    margins = layout.contentsMargins()
    if margins.left() >= 24 or margins.top() >= 20:
        layout.setContentsMargins(*PAGE_MARGINS)
    if layout.spacing() > PAGE_SPACING:
        layout.setSpacing(PAGE_SPACING)
    if type(page).__name__ not in ("ProductsPage", "CashboxPage"):
        return
    content = QWidget()
    page.setLayout(None)
    content.setLayout(layout)
    layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    area = QScrollArea(page)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    content.setAutoFillBackground(False)
    area.viewport().setAutoFillBackground(False)
    outer = QVBoxLayout(page)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    outer.addWidget(area)


def _wrap_main_window(mw_mod) -> None:
    page_names = ("SessionsPage", "CafePage", "ProductsPage", "CashboxPage",
                  "ReportsPage", "SettingsPage", "DeviceDetailPage")

    original = mw_mod.MainWindow.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            from PySide6.QtWidgets import QStackedWidget, QWidget

            _ensure_fitter()  # هنا الـ QApplication موجود أكيد
            for name in page_names:
                for page in self.findChildren(QWidget):
                    if type(page).__name__ == name:
                        _tune_page(page)
            stack = next((w for w in self.findChildren(QStackedWidget)
                          if w.count() >= len(page_names) - 1), None)
            if stack is not None:
                _ensure_window_fits(self, stack)
        except Exception as exc:  # pragma: no cover
            _log("pages:", exc)

    __init__.__name__ = "__init__"
    mw_mod.MainWindow.__init__ = __init__


# -------------------------------------------------------------------- entry
def install() -> int:
    """يشتغل من ``login`` مرتين (وقت استيراد الموديول ووقت بناء شاشة الدخول)."""
    done = 0
    theme_mod = sys.modules.get("hossgaming.theme")
    if theme_mod is not None and "theme" not in _patched:
        _wrap_apply_theme(theme_mod)
        _patched.add("theme")
        done += 1
    widgets_mod = sys.modules.get("hossgaming.widgets")
    if widgets_mod is not None and "widgets" not in _patched:
        _wrap_configure_table(widgets_mod)
        _patched.add("widgets")
        done += 1
    mw_mod = sys.modules.get("hossgaming.main_window")
    if mw_mod is not None and "window" not in _patched:
        _wrap_main_window(mw_mod)
        _patched.add("window")
        done += 1
    if not _fitter_timer or not _fitter_timer[0].isActive():
        _ensure_fitter()
        _patched.add("timer")
        done += 1
    if "applied" not in _patched:
        # apply_theme ممكن يكون اتنادى قبل الـ hook ده في نفس التشغيل
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            sheet = app.styleSheet()
            if sheet and EXTRA_QSS.strip() not in sheet:
                app.setStyleSheet(sheet + "\n" + EXTRA_QSS)
            _patched.add("applied")
            done += 1
    return done
