"""Frameless glass shell for every window in the app.

``install()`` wraps the ``__init__`` of each WE Gaming window class so that,
once the class has finished building its own UI, the whole window is re-dressed
in the same translucent card as the login screen: no Windows title bar, custom
caption with drag / minimise / maximise / close, and a transparent band that
resizes the window from its edges.
"""

from __future__ import annotations

from . import theme_constants

from . import theme

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MARGIN = 16
TITLE_HEIGHT = 40
RADIUS = 14
EDGE_BAND = 8

GLASS_DARK = {
    "card": theme_constants.BG,
    "edge": "rgba(108, 92, 231, 0.40)",
    "glow": (108, 92, 231, 72),
    "title": "#F8FAFC",
    "muted": theme_constants.MUTED,
    "caption": theme_constants.CARD,
    "button": "rgba(255, 255, 255, 0.06)",
    "button_hover": "rgba(108, 92, 231, 0.25)",
    "button_text": "#F8FAFC",
    "close_hover": theme_constants.DANGER,
    "rule": "#2A3150",
}

GLASS_LIGHT = {
    "card": "rgba(255, 255, 255, 0.88)",
    "edge": "rgba(37, 99, 235, 0.34)",
    "glow": (37, 99, 235, 60),
    "title": "#0f172a",
    "muted": "#64748b",
    "caption": "rgba(15, 23, 42, 0.04)",
    "button": "rgba(15, 23, 42, 0.06)",
    "button_hover": "rgba(15, 23, 42, 0.13)",
    "button_text": "#1e293b",
    "close_hover": "#dc2626",
    "rule": "rgba(37, 99, 235, 0.22)",
}

_SHELL_KEY = "glassShell"
_SKIP_KEY = "glassSkip"
_wrapped: set[int] = set()
errors: list[str] = []


def palette_for(widget_mode: str | None = None) -> dict:
    app = QApplication.instance()
    if widget_mode is None:
        mode = str(app.property("themeMode") or "") if app is not None else ""
        if mode not in {"dark", "light"} and app is not None:
            base = app.palette().color(QPalette.ColorRole.Window)
            mode = "light" if base.lightnessF() > 0.6 else "dark"
        widget_mode = mode or "dark"
    return GLASS_LIGHT if widget_mode == "light" else GLASS_DARK


def _shell_qss(g: dict) -> str:
    return f"""
QMainWindow, QDialog {{
    background-color: transparent;
}}
QWidget#GlassHolder, QFrame#GlassRoot, QWidget#GlassBody {{
    background-color: transparent;
    border: none;
}}
QFrame#GlassCard {{
    background-color: {g["card"]};
    border: 1px solid {g["edge"]};
    border-radius: {RADIUS}px;
}}
QFrame#GlassCard[glassFlat="1"],
QFrame#GlassTitleBar[glassFlat="1"] {{
    border-radius: 0px;
    border-top-left-radius: 0px;
    border-top-right-radius: 0px;
}}
QFrame#GlassTitleBar {{
    background-color: {g["caption"]};
    border: none;
    border-top-left-radius: {RADIUS}px;
    border-top-right-radius: {RADIUS}px;
}}
QLabel#GlassTitleText {{
    background-color: transparent;
    border: none;
    color: {g["title"]};
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
}}
QLabel#GlassBrand {{
    background-color: transparent;
    border: none;
    color: {g["muted"]};
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
}}
QFrame#GlassRule {{
    background-color: {g["rule"]};
    border: none;
    min-height: 1px;
    max-height: 1px;
}}
QPushButton#GlassCaptionButton, QPushButton#GlassCloseButton {{
    background-color: {g["button"]};
    border: none;
    border-radius: 10px;
    color: {g["button_text"]};
    font-family: "Cairo", "Noto Sans Arabic", "Segoe UI", "Tahoma", "Arial";
    font-size: 13px;
    font-weight: 700;
    /* قواعد QPushButton العامة (min-height 38 + padding 8) كانت بتغلّب
       setFixedSize فالأزرار بتطلع 56 بكسل جوّه شريط 40 بكسل، و min-width: 0
       خلّت الشريط يضغط زر القفل لـ16 بكسل في الديالوجات؛ فالمقاس صريح هنا.
       زر القفل اسمه GlassCloseButton فالقاعدة لازم تغطي الاتنين. */
    min-height: 32px;
    max-height: 32px;
    min-width: 38px;
    max-width: 38px;
    padding: 0px;
}}
QPushButton#GlassCaptionButton:hover {{
    background-color: {g["button_hover"]};
}}
QPushButton#GlassCloseButton:hover {{
    background-color: {g["close_hover"]};
    color: #ffffff;
}}
"""


class _CaptionButton(QPushButton):
    def __init__(self, glyph: str, object_name: str, tip: str) -> None:
        super().__init__(glyph)
        self.setObjectName(object_name)
        self.setFixedSize(38, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tip)


class _TitleBar(QFrame):
    """Caption strip: drag to move, double-click to maximise, window buttons."""

    def __init__(self, window: QWidget, show_minmax: bool = True) -> None:
        super().__init__(window)
        self._window = window
        self._drag: QPoint | None = None
        self.setObjectName("GlassTitleBar")
        self.setFixedHeight(TITLE_HEIGHT)
        self.setMouseTracking(True)

        row = QHBoxLayout(self)
        row.setContentsMargins(18, 0, 12, 0)
        row.setSpacing(6)

        self.brand = QLabel("")
        self.brand.setObjectName("GlassBrand")
        self.brand.setVisible(False)
        self.title = QLabel(window.windowTitle())
        self.title.setObjectName("GlassTitleText")
        row.addWidget(self.title)
        row.addStretch(1)

        self.minimise = _CaptionButton("–", "GlassCaptionButton", "تصغير")
        self.maximise = _CaptionButton("□", "GlassCaptionButton", "تكبير / تصغير")
        self.close = _CaptionButton("✕", "GlassCaptionButton", "إغلاق")
        self.close.setObjectName("GlassCloseButton")
        self.minimise.setVisible(show_minmax)
        self.maximise.setVisible(show_minmax)
        for button in (self.minimise, self.maximise, self.close):
            row.addWidget(button)

        self.minimise.clicked.connect(window.showMinimized)
        self.maximise.clicked.connect(lambda: _toggle_maximised(window))
        self.close.clicked.connect(window.close)

    def refresh_title(self) -> None:
        text = self._window.windowTitle()
        self.title.setText(text)
        self.setVisible(bool(text))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            window = self._window
            # التكبير هنا ``setGeometry`` مش ``showMaximized``، فـ isMaximized()
            # دايمًا False؛ العلامة الحقيقية هي وجود نقطة الرجوع.
            if window.property("glassRestore") is not None:
                _restore(window)
                self._drag = QPoint(event.globalPosition().toPoint().x() - window.width() // 2, 20)
            window.move(event.globalPosition().toPoint() - self._drag)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        _toggle_maximised(self._window)
        super().mouseDoubleClickEvent(event)


class _EdgeResizeFilter(QObject):
    """The transparent band around the card resizes the window like a frame."""

    CURSORS = {
        Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
        Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
        Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
        Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
        Qt.Edge.LeftEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeFDiagCursor,
        Qt.Edge.RightEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
        Qt.Edge.RightEdge | Qt.Edge.TopEdge: Qt.CursorShape.SizeBDiagCursor,
        Qt.Edge.LeftEdge | Qt.Edge.BottomEdge: Qt.CursorShape.SizeBDiagCursor,
    }

    def __init__(self, window: QWidget, card: QFrame) -> None:
        super().__init__(window)
        self._window = window
        self._card = card
        self._edges: Qt.Edge = Qt.Edge(0)
        self._busy = False
        card.setMouseTracking(True)

    def _edges_at(self, point: QPoint) -> Qt.Edge:
        rect = self._window.rect()
        edges = Qt.Edge(0)
        if point.x() <= EDGE_BAND:
            edges |= Qt.Edge.LeftEdge
        if point.x() >= rect.width() - EDGE_BAND:
            edges |= Qt.Edge.RightEdge
        if point.y() <= EDGE_BAND:
            edges |= Qt.Edge.TopEdge
        if point.y() >= rect.height() - EDGE_BAND:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _set_edge_cursor(self, edges: Qt.Edge) -> None:
        if edges == self._edges:
            return
        self._edges = edges
        if not edges:
            self._card.unsetCursor()
        else:
            self._card.setCursor(self.CURSORS.get(edges, Qt.CursorShape.ArrowCursor))

    def eventFilter(self, watched, event) -> bool:
        if self._busy:
            return False
        window = self._window
        try:
            if window.isMaximized() or not _is_resizable(window):
                return False
        except RuntimeError:  # the window is already gone while Qt shuts down
            return False
        if not _has_position(event):
            return False
        self._busy = True
        try:
            kind = event.type()
            if kind == QEvent.Type.MouseMove:
                self._set_edge_cursor(self._edges_at(window.mapFromGlobal(event.globalPosition().toPoint())))
            elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                edges = self._edges_at(window.mapFromGlobal(event.globalPosition().toPoint()))
                handle = window.windowHandle()
                if edges and handle is not None:
                    handle.startSystemResize(edges)
                    return True
            elif kind == QEvent.Type.Leave:
                self._set_edge_cursor(Qt.Edge(0))
        finally:
            self._busy = False
        return False


def _is_resizable(window: QWidget) -> bool:
    maximum = window.maximumSize()
    return maximum.width() < 16777215 or maximum.height() < 16777215


def _has_position(event) -> bool:
    return hasattr(event, "globalPosition")


def _set_flat(window: QWidget, flat: bool) -> None:
    """التكبير المالي للشاشة: نشيل الهامش الشفاف (``MARGIN``) والدراير.

    القشرة بتلصق الكارت جوه إطار شفاف حوله 16px، فـ``setGeometry`` لوحده كان
    سيّب شريط من سطح المكتب حول النافذة و«التكبير» ما كانش يخفي اللي وراها.
    بنصفر الهامش وبنقفل ``glassFlat`` عشان الـ QSS يسيب الدائره، وبنرجّع
    الاتنين في ``_restore``.
    """
    root = window.findChild(QFrame, "GlassRoot")
    if root is not None:
        value = 0 if flat else MARGIN
        root.layout().setContentsMargins(value, value, value, value)
    for name in ("GlassCard", "GlassTitleBar"):
        part = window.findChild(QFrame, name)
        if part is None:
            continue
        part.setProperty("glassFlat", "1" if flat else "0")
        style = part.style()
        style.unpolish(part)
        style.polish(part)


def _toggle_maximised(window: QWidget) -> None:
    if window.property("glassRestore") is not None:
        _restore(window)
        return
    window.setProperty("glassRestore", (window.x(), window.y(), window.width(), window.height()))
    screen = window.screen() or QApplication.primaryScreen()
    # geometry() مش availableGeometry(): التكبير بيشيل التاتسبار كمان عشان
    # مافيش حاجة تبان ورا البرنامج، وزرار شريط العنوان يرجّعها.
    window.setGeometry(screen.geometry())
    _set_flat(window, True)


def _restore(window: QWidget) -> None:
    saved = window.property("glassRestore")
    if saved is None:
        return
    window.setProperty("glassRestore", None)
    x, y, width, height = saved
    _set_flat(window, False)
    window.setGeometry(x, y, width, height)


def _build_card(window: QWidget, show_minmax: bool = True) -> tuple[QFrame, _TitleBar, QFrame]:
    g = palette_for()
    root = QFrame(window)
    root.setObjectName("GlassRoot")
    outer = QVBoxLayout(root)
    outer.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
    outer.setSpacing(0)

    card = QFrame(root)
    card.setObjectName("GlassCard")
    inner = QVBoxLayout(card)
    inner.setContentsMargins(0, 0, 0, 0)
    inner.setSpacing(0)

    bar = _TitleBar(window, show_minmax)
    inner.addWidget(bar)
    rule = QFrame(card)
    rule.setObjectName("GlassRule")
    inner.addWidget(rule)

    outer.addWidget(card, 1)

    glow = QGraphicsDropShadowEffect(card)
    glow.setBlurRadius(46)
    glow.setOffset(0, 10)
    glow.setColor(QColor(*g["glow"]))
    card.setGraphicsEffect(glow)
    return root, bar, card


def _attach_main_window(window: QMainWindow, root: QFrame, bar: _TitleBar) -> None:
    holder = QWidget(window)
    holder.setObjectName("GlassHolder")
    lay = QVBoxLayout(holder)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addWidget(root)
    window.setCentralWidget(holder)
    _install_shell(window, holder, bar)


def _attach_dialog(window: QDialog, root: QFrame, bar: _TitleBar) -> None:
    body = QWidget(root)
    body.setObjectName("GlassBody")
    old = window.layout()
    if old is None:
        old = QVBoxLayout(body)
        old.setContentsMargins(24, 18, 24, 22)
        body.setLayout(old)
    else:
        # PySide has no QWidget.takeLayout(): detaching the layout makes Qt move
        # the managed widgets across when it is installed on the glass body.
        window.setLayout(None)
        body.setLayout(old)
    pad = old.contentsMargins()
    old.setContentsMargins(max(pad.left(), 24), max(pad.top(), 18), max(pad.right(), 24), max(pad.bottom(), 22))
    card = root.findChild(QFrame, "GlassCard")
    card.layout().addWidget(body, 1)
    window.setLayout(_dialog_outer(window, root))
    _install_shell(window, root, bar)


def _dialog_outer(window: QWidget, root: QFrame) -> QVBoxLayout:
    outer = QVBoxLayout(window)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    outer.addWidget(root)
    return outer


def _install_shell(window: QWidget, root: QWidget, bar: _TitleBar) -> None:
    was_visible = window.isVisible()
    flags = window.windowFlags()
    flags |= Qt.WindowType.FramelessWindowHint
    flags &= ~Qt.WindowType.WindowTitleHint
    flags &= ~Qt.WindowType.WindowSystemMenuHint
    flags &= ~Qt.WindowType.WindowContextHelpButtonHint
    window.setWindowFlags(flags)
    window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    window.setProperty(_SHELL_KEY, True)
    window.setStyleSheet(_shell_qss(palette_for()))
    window._glass_bar = bar
    window._glass_resize = _EdgeResizeFilter(window, root)
    root.installEventFilter(window._glass_resize)
    bar.refresh_title()
    if was_visible:
        window.show()


def decorate(window: QWidget) -> None:
    """Re-dress a finished window in the glass shell. Safe to call twice."""
    if window.property(_SHELL_KEY) or window.property(_SKIP_KEY):
        return
    if window.objectName() in {"LoginDialog"}:
        return
    if isinstance(window, QMainWindow):
        central = window.takeCentralWidget()
        root, bar, card = _build_card(window)
        if central is not None:
            card.layout().addWidget(central, 1)
        _attach_main_window(window, root, bar)
        window.resize(window.width() + 2 * MARGIN, window.height() + TITLE_HEIGHT + 2 * MARGIN)
        _fit_to_screen(window)
    elif isinstance(window, QDialog):
        root, bar, card = _build_card(window, False)
        _attach_dialog(window, root, bar)
        minimum, maximum = window.minimumSize(), window.maximumSize()
        if minimum == maximum and minimum.width() > 0:
            # a hard-fixed dialog would lose its body to the caption strip
            window.setFixedSize(minimum.width() + 2 * MARGIN, minimum.height() + TITLE_HEIGHT + 2 * MARGIN)
        # the dialog only knows its final size once the layout has been shown
        QTimer.singleShot(0, lambda w=window: _fit_to_screen(w))
    window.setProperty(_SHELL_KEY, True)


def _fit_to_screen(window: QWidget) -> None:
    """A frameless window that is taller than the work area loses its footer."""
    screen = window.screen() or QApplication.primaryScreen()
    if screen is None:
        return
    area = screen.availableGeometry()
    limit_w = int(area.width() * 0.94)
    limit_h = int(area.height() * 0.94)
    if window.width() > limit_w or window.height() > limit_h:
        window.resize(min(window.width(), limit_w), min(window.height(), limit_h))
    window.move(area.center() - QPoint(window.width() // 2, window.height() // 2))


def restyle_all() -> None:
    g = palette_for()
    for widget in QApplication.topLevelWidgets():
        if widget.property(_SHELL_KEY):
            widget.setStyleSheet(_shell_qss(g))


def _wrap_class(cls: type) -> None:
    if id(cls) in _wrapped:
        return
    original = cls.__dict__.get("__init__")
    if original is None:
        return

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            decorate(self)
        except Exception:  # a broken shell must never stop the app
            import traceback

            errors.append(f"{type(self).__name__}: {traceback.format_exc()}")

    cls.__init__ = __init__  # type: ignore[method-assign]
    _wrapped.add(id(cls))


def _modules():
    import sys

    return [m for name, m in list(sys.modules.items()) if name.startswith("hossgaming") and m is not None]


def install() -> None:
    """Apply the glass shell to every WE Gaming window created from now on."""
    import sys

    for name, module in list(sys.modules.items()):
        if not name.startswith("hossgaming") or module is None:
            continue
        for value in list(vars(module).values()):
            if isinstance(value, type) and issubclass(value, (QMainWindow, QDialog)):
                if value.__module__.startswith("hossgaming"):
                    _wrap_class(value)

    from . import theme

    theme_replacements = {
        "show_error": _make_message_box("خطأ"),
        "show_info": _make_message_box("تم"),
        "ask_confirm": _ask_confirm,
    }
    for attr, replacement in theme_replacements.items():
        if getattr(theme, attr, None) is None:
            continue
        setattr(theme, attr, replacement)
        for module in _modules():
            if attr in vars(module):
                vars(module)[attr] = replacement

    original_apply_theme = getattr(theme, "apply_theme", None)
    if original_apply_theme is not None and not getattr(original_apply_theme, "glass_wrapped", False):
        def apply_theme(app, mode="dark", _orig=original_apply_theme):
            result = _orig(app, mode)
            app.setProperty("themeMode", mode)
            restyle_all()
            return result

        apply_theme.glass_wrapped = True
        theme.apply_theme = apply_theme
        for module in _modules():
            if "apply_theme" in vars(module):
                vars(module)["apply_theme"] = apply_theme


class _GlassMessage(QDialog):
    """Glass replacement for the native message boxes."""

    def __init__(self, parent, title: str, message: str, icon: str) -> None:
        super().__init__(parent)
        self.setProperty(_SKIP_KEY, True)
        self.setObjectName("GlassMessage")
        self.setWindowTitle(title or "WE Gaming")
        self.setModal(True)
        if parent is not None:
            self.resize(max(360, min(520, parent.width() - 80)), 210)
        else:
            self.resize(420, 210)

        root, bar, card = _build_card(self, False)
        bar.title.setText(title or "WE Gaming")

        body = QWidget(card)
        body.setObjectName("GlassBody")
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(24, 18, 24, 20)
        body_lay.setSpacing(14)

        text = QLabel(message)
        text.setObjectName("GlassMessageText")
        text.setWordWrap(True)
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body_lay.addWidget(text, 1)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        if icon == "question":
            deny = QPushButton("إلغاء")
            deny.setObjectName("GlassSecondary")
            deny.setFixedSize(110, 40)
            deny.clicked.connect(self.reject)
            row.addWidget(deny)
        accept = QPushButton("موافق" if icon != "question" else "تأكيد")
        accept.setObjectName("GlassPrimary")
        accept.setFixedSize(110, 40)
        accept.clicked.connect(self.accept)
        row.addWidget(accept)
        row.addStretch(1)
        body_lay.addLayout(row)

        card.layout().addWidget(body, 1)
        _dialog_outer(self, root)
        _install_shell(self, root, bar)
        accept.setDefault(True)


def _make_message_box(default_title: str):
    def show(parent, message, title=default_title):
        box = _GlassMessage(parent, title, message, "error" if default_title == "خطأ" else "info")
        return box.exec()

    show.glass = True
    return show


def _ask_confirm(parent, message, title="تأكيد"):
    box = _GlassMessage(parent, title, message, "question")
    return box.exec() == QDialog.DialogCode.Accepted
