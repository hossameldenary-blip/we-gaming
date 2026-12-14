"""Cafe / lounge screen restyle (2.6.15).

Builds on the shipped ``hossgaming.pages.cafe.CafePage``: keeps every widget
alive and every handler bound, only reorders the three cards and restyles them.
"""

import sys

from PySide6.QtWidgets import QWidget, QFrame, QLabel, QPushButton, QLineEdit, QSpinBox, QTableWidget, QSizePolicy
from PySide6.QtCore import QTimer


class _NoHover:
    def eventFilter(self, *args, **kwargs):
        return False


_NO_HOVER = _NoHover()


def _log(*args):
    try:
        print("[cafe]", *args)
    except Exception:
        pass


def fix(page) -> bool:
    if getattr(page, "_cafe_fixed", False):
        return False
    try:
        page.setStyleSheet("QWidget { background-color: #070D1A; font-family: Cairo; }")
    except Exception:
        pass
    # remove shadows and disable premium hover feedback on this screen
    try:
        from PySide6.QtWidgets import QWidget as _QWidget
        for w in page.findChildren(_QWidget):
            try:
                w.setGraphicsEffect(None)
            except Exception:
                pass
            try:
                w._premium_hover_feedback = _NO_HOVER
            except Exception:
                pass
    except Exception:
        pass
    # reorder panels: account, menu, tables (left -> right)
    try:
        root = page._content_layout
        panels = list(getattr(page, "panels", []))
        _log("panels", len(panels), [getattr(p, 'objectName', lambda: '')() for p in panels])
        for p in panels:
            try:
                root.removeWidget(p)
            except Exception as exc:
                _log("remove failed", exc)
        if len(panels) == 3:
            root.addWidget(panels[2])          # account (left)
            root.addWidget(panels[1], 1)       # menu (middle, flexible)
            root.addWidget(panels[0])          # tables (right)
            _log("reordered")
    except Exception as exc:
        _log("reorder failed:", exc)
    # widths
    try:
        panels = list(getattr(page, "panels", []))
        if len(panels) == 3:
            panels[0].setFixedWidth(214)   # tables
            panels[2].setFixedWidth(352)   # account
    except Exception:
        pass
    # card styles
    try:
        for p in getattr(page, "panels", []):
            p.setObjectName("Card")
            p.setStyleSheet(
                "background-color: #0D1626; border: 1px solid #1C2A44; "
                "border-radius: 14px;"
            )
            lay = p.layout()
            if lay is not None:
                lay.setContentsMargins(14, 14, 14, 14)
                lay.setSpacing(12)
    except Exception:
        pass
    # manage button
    try:
        b = page.manage_btn
        b.setFixedHeight(36)
        b.setStyleSheet(
            "QPushButton { background-color: #12203C; border: 1px solid #24406E; "
            "border-radius: 10px; color: #DCE8FF; font-size: 12.5px; font-weight: 600; }"
        )
    except Exception:
        pass
    # selected label chip
    try:
        lbl = page.selected_label
        lbl.setFixedHeight(28)
        lbl.setStyleSheet(
            "QLabel { background-color: #0D1626; border: 1px solid #1C2A44; "
            "border-radius: 8px; color: #8FA6C6; font-size: 10.5px; padding: 0 8px; }"
        )
    except Exception:
        pass
    # search box
    try:
        e = page.search_edit
        e.setFixedHeight(36)
        e.setStyleSheet(
            "QLineEdit { background-color: #0A1424; border: 1px solid #17253D; "
            "border-radius: 9px; color: #EAF2FF; font-size: 11.5px; padding: 0 10px; }"
        )
    except Exception:
        pass
    # qty stepper
    try:
        s = page.qty_spin
        s.setFixedSize(104, 32)
        s.setStyleSheet(
            "QSpinBox { background-color: #0A1424; border: 1px solid #17253D; "
            "border-radius: 9px; color: #EAF2FF; font-size: 13px; font-weight: bold; }"
        )
    except Exception:
        pass
    # account table
    try:
        t = page.account_table
        t.setStyleSheet(
            "QTableWidget { background-color: #0A1424; border: 1px solid #17253D; "
            "border-radius: 10px; color: #C9DAF2; font-size: 11.5px; }"
        )
    except Exception:
        pass
    # total label
    try:
        page.total_label.setStyleSheet(
            "QLabel { color: #EAF2FF; font-size: 15px; font-weight: bold; }"
        )
    except Exception:
        pass
    # paid entry
    try:
        pe = page.paid_edit
        pe.setFixedSize(104, 28)
        pe.setStyleSheet(
            "QLineEdit { background-color: #070D1A; border: 1px solid #24406E; "
            "border-radius: 7px; color: #EAF2FF; font-size: 13px; }"
        )
    except Exception:
        pass
    # change box (tinted)
    try:
        cl = page.change_label
        cl.setStyleSheet(
            "QLabel { color: #A7F3D0; font-size: 15px; font-weight: bold; "
            "background-color: #0F2A32; border: 1px solid #1E5A63; "
            "border-radius: 10px; padding: 9px 11px; }"
        )
    except Exception:
        pass
    # close / clear buttons
    try:
        cb = page.close_btn
        cb.setFixedHeight(46)
        cb.setStyleSheet(
            "QPushButton { background-color: #0E9F6E; border: 1px solid #34D399; "
            "border-radius: 10px; color: #FFFFFF; font-size: 13px; font-weight: bold; }"
        )
    except Exception:
        pass
    try:
        clb = page.clear_btn
        clb.setFixedHeight(38)
        clb.setStyleSheet(
            "QPushButton { background-color: #2A1620; border: 1px solid #5A2430; "
            "border-radius: 10px; color: #FCA5A5; font-size: 12px; }"
        )
    except Exception:
        pass
    # category filter buttons base style
    try:
        cf = page.category_filter
        for btn in getattr(cf, "buttons", {}).values():
            btn.setFixedHeight(28)
            btn.setStyleSheet(
                "QPushButton { background-color: #0A1424; border: 1px solid #1C2A44; "
                "border-radius: 14px; color: #A8BCD8; font-size: 11px; padding: 0 13px; }"
            )
    except Exception:
        pass
    # tables scroll
    try:
        page.tables_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
    except Exception:
        pass
    # product scroll
    try:
        page.product_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
    except Exception:
        pass

    # account card: 38px rows, 8px gaps, no overlap; keep the order table from
    # swallowing the rows below it (shipped code adds it with stretch=1).
    try:
        panels = list(getattr(page, "panels", []))
        if len(panels) == 3:
            account_panel = panels[2]
            alay = account_panel.layout()
            if alay is not None:
                alay.setSpacing(8)
                # find the account table item and drop its stretch factor
                for i in range(alay.count()):
                    item = alay.itemAt(i)
                    w = item.widget() if item is not None else None
                    if w is page.account_table:
                        try:
                            alay.setStretch(i, 0)
                        except Exception:
                            pass
            page.account_table.setMaximumHeight(150)
            page.account_table.setMinimumHeight(120)
            page.account_table.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            page.total_label.setFixedHeight(38)
            page.total_label.setStyleSheet(
                "color: #EAF2FF; font-size: 15px; font-weight: bold; "
                "background: transparent; border: none;"
            )
            page.paid_edit.setMinimumHeight(38)
            page.change_label.setFixedHeight(38)
            page.change_label.setStyleSheet(
                "color: #EAF2FF; font-size: 15px; font-weight: bold; "
                "background: transparent; border: none;"
            )
            # label styling for the two row captions
            try:
                from PySide6.QtWidgets import QLabel
                for w in page.findChildren(QLabel):
                    if w.text() in ("الإجمالي", "المدفوع"):
                        w.setFixedHeight(38)
                        w.setStyleSheet(
                            "color: #6B80A0; font-size: 10px; font-weight: 400; "
                            "background: transparent; border: none;"
                        )
            except Exception:
                pass
    except Exception:
        pass

    page._cafe_fixed = True
    _style_dynamic(page)
    return True


def _style_dynamic(page) -> None:
    try:
        from PySide6.QtWidgets import QWidget as _QWidget
        for w in page.findChildren(_QWidget):
            try:
                w.setGraphicsEffect(None)
            except Exception:
                pass
            try:
                w._premium_hover_feedback = _NO_HOVER
            except Exception:
                pass
    except Exception:
        pass
    try:
        for btn in getattr(page, "table_buttons", []):
            btn.setStyleSheet(
                "QPushButton { background-color: #0E2E24; border: 1px solid #1E5540; "
                "border-radius: 11px; color: #A7F3D0; font-size: 12px; font-weight: bold; "
                "padding: 9px 11px; text-align: right; }"
            )
    except Exception:
        pass
    try:
        for card in getattr(page, "product_cards", []):
            card.setStyleSheet(
                "QFrame { background-color: #0A1424; border: 1px solid #17253D; "
                "border-radius: 12px; }"
            )
            card.layout().setContentsMargins(12, 12, 12, 12)
    except Exception:
        pass
    try:
        for btn in getattr(page, "product_buttons", []):
            btn.setFixedHeight(34)
            btn.setStyleSheet(
                "QPushButton { background-color: #0E9F6E; border-radius: 9px; "
                "color: #FFFFFF; font-size: 12.5px; font-weight: bold; }"
            )
    except Exception:
        pass


def _wrap(page_class) -> None:
    original_init = page_class.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            fix(self)
        except Exception as exc:
            _log("fix failed:", exc)

    page_class.__init__ = __init__

    # wrap refresh paths to restyle dynamic widgets
    for name in ("refresh", "_refresh_menu", "_refresh_tables", "_refresh_account",
                 "_layout_product_cards", "_layout_table_buttons"):
        if not hasattr(page_class, name):
            continue
        original = getattr(page_class, name)

        def _make(orig):
            def wrapper(self, *args, **kwargs):
                result = orig(self, *args, **kwargs)
                try:
                    _style_dynamic(self)
                except Exception as exc:
                    _log("style failed:", exc)
                return result
            return wrapper

        setattr(page_class, name, _make(original))

    # re-apply on resize
    if hasattr(page_class, "resizeEvent"):
        original_resize = page_class.resizeEvent

        def resizeEvent(self, event):
            result = original_resize(self, event)
            try:
                fix(self)
                _style_dynamic(self)
            except Exception as exc:
                _log("resize failed:", exc)
            return result

        page_class.resizeEvent = resizeEvent


def install() -> int:
    try:
        pages = sys.modules.get("hossgaming.pages.cafe")
    except Exception:
        pages = None
    page_class = getattr(pages, "CafePage", None) if pages is not None else None
    if page_class is None:
        _defer_until_pages_exist()
        _start_retry_timer()
        return 0
    if not getattr(page_class, "_cafe_patched", False):
        _wrap(page_class)
        page_class._cafe_patched = True
    # patch any already-created instances
    try:
        from PySide6.QtWidgets import QApplication
        for w in QApplication.allWidgets():
            if type(w).__name__ == "CafePage":
                try:
                    fix(w)
                except Exception:
                    pass
    except Exception:
        pass
    _log("installed")
    return 1


_retry_timer_started = {"v": False}


def _start_retry_timer() -> None:
    if _retry_timer_started["v"]:
        return
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return
    _retry_timer_started["v"] = True
    timer = QTimer()

    def tick():
        try:
            install()
        except Exception:
            pass

    timer.timeout.connect(tick)
    timer.start(3000)


def _defer_until_pages_exist() -> None:
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install() or attempts["n"] >= 1000:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


# Hook imports so the page is patched the moment hossgaming.pages.cafe is loaded.
try:
    import builtins
    _orig_import = builtins.__import__

    def _import_hook(name, *args, **kwargs):
        mod = _orig_import(name, *args, **kwargs)
        if name == "hossgaming.pages.cafe":
            try:
                install()
            except Exception:
                pass
        return mod

    builtins.__import__ = _import_hook
except Exception:
    pass
