"""القائمة الجانبية 2.6.13: هوية، كارت حالة، مجموعات، صفوف، وتذييل.

الطبقة دي بترسم الشريط بس. مفاتيح التابات، والضغط، وتبديل الصفحات، وعدّاد
طلبات الحجز، وحالة المزامنة، وكل البيانات: زي ما هي من البرنامج نفسه.
الألوان كلها من ``hossgaming.theme_constants`` (patch/theme.py).
"""

from __future__ import annotations

import html
import re
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import theme_constants as T

MODULE_NAME = "sidebar"
SIDEBAR_WIDTH = 320
ITEM_HEIGHT = 56
BOOKING_TITLE = "طلبات الحجز"

# ترتيب الصفوف من فوق لتحت. أي تاب مش معروف بيتحط آخر مجموعة «العمليات».
ROW_RANK = {
    "الأجهزة": 10,
    BOOKING_TITLE: 20,
    "الكافيه والصالة": 30,
    "المخزون والمنتجات": 40,
    "طلبات QR": 50,
    "الخزنة": 60,
    "التقارير": 70,
    "الإعدادات": 80,
}
GROUPS = (("العمليات", 0, 55), ("المتابعة", 55, 1000))
GROUP_GAP = 8
_COUNT_SUFFIX = re.compile(r"\s*\(\d+\)\s*$")


def _log(*parts) -> None:
    try:
        print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)
    except Exception:
        pass


def _font(pixels: float, bold: bool = False) -> QFont:
    font = QFont("Cairo")
    font.setPixelSize(max(1, int(round(pixels))))
    font.setBold(bold)
    return font


def _gap(height: int) -> QWidget:
    """مسافة ثابتة ما بتتضغطش مع الـ layout."""
    gap = QWidget()
    gap.setFixedHeight(height)
    gap.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    return gap


def _line(color: str) -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {color}; border: none;")
    return line


def _ui21():
    return sys.modules.get("hossgaming.ui21")


def _label_of(widget) -> str:
    for child in widget.findChildren(QLabel):
        if child.objectName() == "NavText":
            return _COUNT_SUFFIX.sub("", child.text().strip())
    text = getattr(widget, "text", None)
    if callable(text):
        try:
            return _COUNT_SUFFIX.sub("", str(text()).strip())
        except Exception:
            return ""
    return ""


def _rank_of(widget) -> int:
    return ROW_RANK.get(_label_of(widget), 50)


# --------------------------------------------------------------------------
# اللهجات المشتركة
# --------------------------------------------------------------------------


def _tint_icon(label, color: str) -> None:
    try:
        pixmap = label.pixmap()
    except Exception:
        return
    if pixmap is None or pixmap.isNull():
        return
    tinted = QPixmap(pixmap.size())
    tinted.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tinted)
    try:
        painter.drawPixmap(0, 0, pixmap)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(tinted.rect(), QColor(color))
    finally:
        painter.end()
    tinted.setDevicePixelRatio(float(pixmap.devicePixelRatio() or 1.0))
    label.setPixmap(tinted)


def _icon_color(active: bool) -> str:
    return T.ICON_ACTIVE if active else T.ICON


def _text_color(active: bool) -> str:
    return T.ITEM_TEXT_ACTIVE if active else T.ITEM_TEXT


# --------------------------------------------------------------------------
# كتلة الهوية
# --------------------------------------------------------------------------


def _style_brand(brand, pill) -> QWidget:
    brand.setStyleSheet("QFrame#BrandMark { background: transparent; border: none; }")
    logo = brand.findChild(QLabel, "BrandLogo")
    if logo is not None:
        logo.setFixedSize(34, 34)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setFont(_font(11, True))
        logo.setStyleSheet(
            f"QLabel#BrandLogo {{ color: {T.ITEM_TEXT_ACTIVE};"
            f" background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            f" stop:0 {T.LOGO_DEEP}, stop:0.6 {T.LOGO_BLUE}, stop:1 {T.LOGO_LIGHT});"
            " border: none; border-radius: 9px; }"
        )
    title = brand.findChild(QLabel, "BrandTitle")
    if title is not None:
        title.setFont(_font(15, True))
        title.setStyleSheet(f"color: {T.TEXT_MAIN};")
    subtitle = brand.findChild(QLabel, "BrandSubtitle")
    if subtitle is not None:
        subtitle.setFont(_font(10))
        subtitle.setStyleSheet(f"color: {T.SUBTLE};")
    inner = brand.layout()
    if inner is not None:
        inner.setContentsMargins(0, 0, 0, 0)
        inner.setSpacing(10)

    if pill is not None:
        pill.setFont(_font(10))
        pill.setFixedHeight(20)
        pill.setCursor(Qt.CursorShape.PointingHandCursor)
        pill.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        pill.setStyleSheet(
            f"QPushButton#VersionPill {{ background: {T.CARD_BG};"
            f" color: {T.VERSION_TEXT}; border: 1px solid {T.VERSION_BORDER};"
            " border-radius: 6px; padding: 2px 7px; }"
            f"QPushButton#VersionPill:hover {{ color: {T.TEXT_MAIN};"
            f" border-color: {T.CHIP_TEXT}; }}"
        )

    holder = QWidget()
    holder.setFixedHeight(70)
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    row = QHBoxLayout(holder)
    row.setContentsMargins(14, 19, 14, 16)
    row.setSpacing(0)
    row.addWidget(brand)
    row.addStretch(1)
    if pill is not None:
        row.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
    return holder


# --------------------------------------------------------------------------
# كارت الحالة
# --------------------------------------------------------------------------


def _status_card(window) -> QWidget:
    holder = QWidget()
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    holder.setFixedHeight(116)
    outer = QVBoxLayout(holder)
    outer.setContentsMargins(13, 0, 13, 0)
    outer.setSpacing(0)
    outer.addWidget(_gap(15))

    card = QFrame(holder)
    card.setObjectName("SidebarStatusCard")
    card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    card.setFixedHeight(101)
    card.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    column = QVBoxLayout(card)
    column.setContentsMargins(12, 11, 12, 10)
    column.setSpacing(0)

    first = QHBoxLayout()
    first.setSpacing(5)
    date = QLabel(card)
    date.setFont(_font(12, True))
    date.setStyleSheet(f"color: {T.DATE_TEXT};")
    date.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    dot = QLabel(card)
    dot.setFixedSize(5, 5)
    dot.setStyleSheet(f"background: {T.OK_GREEN}; border: none; border-radius: 2px;")
    online = QLabel(card)
    online.setFont(_font(10))
    online.setStyleSheet(f"color: {T.OK_TEXT};")
    first.addWidget(date)
    first.addStretch(1)
    first.addWidget(dot)
    first.addWidget(online)
    column.addLayout(first)

    column.addSpacing(9)
    hairline = _line(T.HAIRLINE)
    column.addWidget(hairline)
    column.addSpacing(8)

    summary_row = QHBoxLayout()
    summary_row.setSpacing(0)
    parts = []
    for text, strong in (
        ("الفرع ", False),
        ("—", True),
        (" · آخر عملية ", False),
        ("—", True),
        (" · منتظر ", False),
        ("0", True),
    ):
        part = QLabel(text, card)
        part.setFont(_font(10, strong))
        part.setStyleSheet(
            f"color: {T.MUTED_STRONG if strong else T.SIDEBAR_MUTED};"
            " background: transparent;"
        )
        part.setFixedHeight(14)
        summary_row.addWidget(part)
        parts.append(part)
    summary_row.addStretch(1)
    column.addLayout(summary_row)

    column.addSpacing(7)

    switch = getattr(window, "_sidebar_sync_switch", None)
    if switch is not None:
        switch.setParent(card)
        switch.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        switch.setFont(_font(10, True))
        switch.setFixedHeight(20)
        switch.setCursor(Qt.CursorShape.PointingHandCursor)
        switch.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        chip_row = QHBoxLayout()
        chip_row.setSpacing(0)
        chip_row.addWidget(switch)
        chip_row.addStretch(1)
        column.addLayout(chip_row)

    outer.addWidget(card)
    window._sidebar_date = date
    window._sidebar_online = online
    window._sidebar_online_dot = dot
    window._sidebar_summary_parts = parts
    return holder


# --------------------------------------------------------------------------
# مجموعات وصفوف
# --------------------------------------------------------------------------


def _group_row(title: str) -> QWidget:
    holder = QWidget()
    holder.setFixedHeight(14)
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    row = QHBoxLayout(holder)
    row.setContentsMargins(13, 0, 13, 0)
    row.setSpacing(9)
    label = QLabel(title, holder)
    label.setFont(_font(10, True))
    label.setStyleSheet(f"color: {T.GROUP_LABEL};")
    label.setFixedHeight(14)
    row.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)
    row.addWidget(_line(T.GROUP_RULE), 1, Qt.AlignmentFlag.AlignVCenter)
    return holder


def _badge() -> QLabel:
    badge = QLabel()
    badge.setObjectName("SidebarCountBadge")
    badge.setFont(_font(10, True))
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setFixedHeight(18)
    badge.setVisible(False)
    return badge


class _Row(QFrame):
    """صف بيفتح التاب الأصلي من غير ما نلمس أي زر أو منطق تبديل."""

    def __init__(self, target) -> None:
        super().__init__()
        self._target = target

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            try:
                self._target.click()
            except Exception as exc:
                _log("row click:", exc)
        super().mouseReleaseEvent(event)


def _tinted(pixmap, color: str):
    if pixmap is None or pixmap.isNull():
        return None
    target = QPixmap(20, 20)
    target.fill(Qt.GlobalColor.transparent)
    painter = QPainter(target)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.drawPixmap(0, 0, pixmap.scaled(
        20, 20,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ))
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.fillRect(target.rect(), QColor(color))
    painter.end()
    return target


def _item_icon(widget, active: bool = False):
    source = getattr(widget, "icon_label", None)
    pixmap = None
    if source is not None:
        try:
            pixmap = source.pixmap()
        except Exception:
            pixmap = None
    if pixmap is None or pixmap.isNull():
        kind = "bookings" if _label_of(widget) == BOOKING_TITLE else "room"
        pixmap = _skin_icon(kind, active)
        if pixmap is None:
            return None
    return _tinted(pixmap, _icon_color(active))


def _item(widget) -> QWidget:
    row = _Row(widget)
    row.setObjectName("SidebarItemRow")
    row.setFixedHeight(ITEM_HEIGHT)
    # LTR هنا مقصود: الأيقونة على اليمين والنص جنبها والباج على الشمال.
    row.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    line = QHBoxLayout(row)
    line.setDirection(QBoxLayout.Direction.RightToLeft)
    line.setContentsMargins(10, 0, 10, 0)
    line.setSpacing(11)

    icon = QLabel(row)
    icon.setFixedSize(20, 20)
    pixmap = _item_icon(widget, False)
    if pixmap is not None:
        icon.setPixmap(pixmap)
    label = QLabel(_label_of(widget), row)
    label.setObjectName("NavText")
    label.setFont(_font(13))
    label.setStyleSheet(f"color: {T.ITEM_TEXT}; background: transparent;")

    body = QHBoxLayout()
    body.setDirection(QBoxLayout.Direction.RightToLeft)
    body.setSpacing(11)
    body.addWidget(icon)
    body.addWidget(label)
    body.addStretch(1)
    line.addLayout(body, 1)

    badge = _badge()
    line.addWidget(badge, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    holder = QWidget()
    holder.setFixedHeight(ITEM_HEIGHT + 2)
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    outer = QVBoxLayout(holder)
    outer.setContentsMargins(9, 1, 9, 1)
    outer.setSpacing(0)
    outer.addWidget(row)

    # الزر الأصلي مخفي: بيفضل هو اللي بيرد على الضغط ويبدّل الشاشة.
    widget.hide()
    widget._sidebar_row = row
    widget._sidebar_badge = badge
    widget._sidebar_holder = holder
    widget._sidebar_icon = icon
    widget._sidebar_text = label
    return holder


def _right_to_left_icon(widget, icon) -> None:
    """NavButton بيرتّب الأيقونة على الشمال؛ هنا بنقدّمها على النص من اليمين."""
    layout = widget.layout()
    if layout is None:
        return
    text = next((l for l in widget.findChildren(QLabel) if l.objectName() == "NavText"), None)
    if text is None:
        return
    try:
        layout.removeWidget(icon)
        layout.removeWidget(text)
        layout.insertWidget(0, icon)
        layout.insertWidget(1, text)
    except Exception as exc:
        _log("icon order:", exc)


def _skin_icon(kind: str, active: bool):
    skin = sys.modules.get("hossgaming.skin")
    maker = getattr(skin, "_nav_pixmap", None) if skin is not None else None
    if maker is None:
        return None
    try:
        return maker(kind, active, 2.0)
    except Exception:
        return None


def _plain_row_body(widget) -> None:
    """التاب اللي مالوش أيقونة ولا Label داخلي (زي «طلبات الحجز») بياخد نفس الشكل."""
    if not hasattr(widget, "setText"):
        return
    title = _label_of(widget)
    try:
        widget.setText("")
    except Exception:
        return
    inner = QHBoxLayout(widget)
    inner.setContentsMargins(0, 0, 0, 0)
    inner.setSpacing(11)
    icon = QLabel(widget)
    icon.setFixedSize(20, 20)
    pixmap = _skin_icon("bookings" if title == BOOKING_TITLE else "room", False)
    if pixmap is not None:
        icon.setPixmap(pixmap)
    label = QLabel(title, widget)
    label.setObjectName("NavText")
    label.setFont(_font(13))
    label.setStyleSheet(f"color: {T.ITEM_TEXT};")
    inner.addWidget(icon)
    inner.addWidget(label)
    inner.addStretch(1)
    widget.icon_label = icon
    widget._sidebar_plain = True


def _set_active(widget, active: bool) -> None:
    row = getattr(widget, "_sidebar_row", None)
    if row is None:
        return
    row.setProperty("active", "true" if active else "false")
    try:
        row.style().unpolish(row)
        row.style().polish(row)
    except Exception:
        pass
    label = getattr(widget, "_sidebar_text", None)
    if label is not None:
        label.setFont(_font(13, active))
        label.setStyleSheet(f"color: {_text_color(active)}; background: transparent;")
    icon = getattr(widget, "_sidebar_icon", None)
    if icon is not None:
        pixmap = _item_icon(widget, active)
        if pixmap is not None:
            icon.setPixmap(pixmap)


def _activate(window, widget) -> None:
    for other in list(getattr(window, "nav_buttons", []) or []):
        if other is not widget:
            _set_active(other, False)
    _set_active(widget, True)


SIDEBAR_QSS = f"""
QFrame#Sidebar {{
    background: {T.SIDEBAR_BG};
    border: none;
    border-left: 1px solid {T.HAIRLINE};
}}
QFrame#Sidebar QFrame#SidebarStatusCard {{
    background: {T.CARD_BG};
    border: 1px solid {T.CARD_BORDER};
    border-radius: 12px;
}}
QFrame#Sidebar QFrame#SidebarItemRow {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 10px;
}}
QFrame#Sidebar QFrame#SidebarItemRow[active="true"] {{
    background: {T.ACTIVE_FILL};
    border: 1px solid {T.ACTIVE_BORDER};
}}
QFrame#Sidebar QPushButton {{
    background: transparent;
    border: none;
}}
QFrame#Sidebar QPushButton#VersionPill {{
    background: {T.CARD_BG};
    color: {T.VERSION_TEXT};
    border: 1px solid {T.VERSION_BORDER};
    border-radius: 6px;
    padding: 2px 7px;
}}
QFrame#Sidebar QPushButton#OnlineSwitch {{
    background: {T.CHIP_BG};
    color: {T.CHIP_TEXT};
    border: 1px solid {T.CHIP_BORDER};
    border-radius: 6px;
    padding: 0px 8px;
}}
QFrame#Sidebar QLabel#SidebarCountBadge {{
    background: {T.BADGE_BG};
    color: {T.BADGE_TEXT};
    border-radius: 10px;
    padding: 1px 7px;
}}
"""


# --------------------------------------------------------------------------
# التذييل
# --------------------------------------------------------------------------


def _chip(text: str) -> QLabel:
    chip = QLabel(text)
    chip.setFont(_font(9))
    chip.setFixedHeight(16)
    chip.setStyleSheet(
        f"color: {T.FOOT_FREE}; border: 1px solid {T.FOOT_FREE_BORDER};"
        " border-radius: 5px; padding: 0px 6px;"
    )
    return chip


def _footer(version_text: str) -> QWidget:
    holder = QWidget()
    holder.setFixedHeight(62)
    holder.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    column = QVBoxLayout(holder)
    column.setContentsMargins(14, 12, 14, 13)
    column.setSpacing(0)

    first = QHBoxLayout()
    first.setSpacing(5)
    brand = QLabel("WE Gaming", holder)
    brand.setFont(_font(10, True))
    brand.setStyleSheet(f"color: {T.FOOT_BRAND};")
    tag = QLabel("· Game On & Stay Legendary", holder)
    tag.setFont(_font(9))
    tag.setStyleSheet(f"color: {T.FOOT_TAG};")
    first.addWidget(brand)
    first.addWidget(tag)
    first.addStretch(1)
    column.addLayout(first)

    column.addSpacing(7)

    second = QHBoxLayout()
    second.setSpacing(0)
    second.addWidget(_chip("Free Edition"))
    second.addStretch(1)
    version = QLabel(version_text, holder)
    version.setFont(_font(9))
    version.setStyleSheet(f"color: {T.FOOT_VER};")
    second.addWidget(version)
    column.addLayout(second)
    return holder


# --------------------------------------------------------------------------
# البناء والتركيب
# --------------------------------------------------------------------------


def _nav_widgets(window) -> list:
    items = [w for w in (getattr(window, "nav_buttons", None) or []) if w is not None]
    items.sort(key=_rank_of)
    return items


def dress(window) -> int:
    sidebar = window.findChild(QFrame, "Sidebar")
    if sidebar is None:
        return 0
    if getattr(window, "_sidebar_built", False):
        return 1
    layout = sidebar.layout()
    brand = sidebar.findChild(QFrame, "BrandMark")
    if layout is None or brand is None:
        return 0

    pill = sidebar.findChild(QPushButton, "VersionPill")
    switch = sidebar.findChild(QPushButton, "OnlineSwitch")
    note = sidebar.findChild(QLabel, "SidebarNote")
    old_chrome = sidebar.findChild(QFrame, "SidebarChrome")
    old_footer = sidebar.findChild(QFrame, "SidebarFooter")

    for widget in (pill, switch):
        if widget is not None:
            widget.setParent(sidebar)
    # ui21 بتحدّث الكارت القديم كل 5 ثواني؛ بنفضّي مراجعها قبل الحذف
    # عشان ما تلمسش ودجت متمسوح.
    window._ui21_date = None
    window._ui21_chip = None
    window._ui21_sync_detail = None
    window._ui21_switch = None
    window._ui21_chrome = None
    window._ui21_footer = None
    for widget in (old_chrome, old_footer):
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
    if note is not None:
        note.setParent(None)
        note.hide()

    while layout.count():
        layout.takeAt(0)

    sidebar.setFixedWidth(SIDEBAR_WIDTH)
    sidebar.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    sidebar.setStyleSheet(SIDEBAR_QSS)

    window._sidebar_sync_switch = switch
    layout.addWidget(_style_brand(brand, pill))
    layout.addWidget(_line(T.DIVIDER))
    layout.addWidget(_status_card(window))

    rows: list[tuple[int, QWidget]] = []
    # 8 صفوف في البرنامج الحقيقي (فيه تاب «طلبات QR» كمان)، فالمسافة بين
    # المجموعات اتقصّت من 25 لـ 8 بكسل عشان الشريط كله يبان من غير ضغط.
    for title, low, high in GROUPS:
        layout.addWidget(_gap(GROUP_GAP))
        layout.addWidget(_group_row(title))
        for widget in _nav_widgets(window):
            rank = _rank_of(widget)
            if not (low <= rank < high) or getattr(widget, "_sidebar_holder", None) is not None:
                continue
            holder = _item(widget)
            widget._sidebar_rank = rank
            _wire(window, widget)
            layout.addWidget(holder)
            rows.append((rank, holder))

    layout.addStretch(1)
    layout.addWidget(_line(T.DIVIDER))
    version_text = pill.text().strip() if pill is not None else ""
    layout.addWidget(_footer(version_text))

    window._sidebar_layout = layout
    window._sidebar_rows = rows
    window._sidebar_built = True

    for widget in getattr(window, "nav_buttons", []) or []:
        if getattr(widget, "_sidebar_holder", None) is None:
            _place(window, widget)

    _refresh(window)
    _start_timer(window)
    return 1


def _wire(window, widget) -> None:
    try:
        widget.clicked.connect(lambda _=False, w=widget: _activate(window, w))
    except Exception as exc:
        _log("click wiring:", exc)
    checked = False
    try:
        checked = bool(widget.isChecked())
    except Exception:
        pass
    _set_active(widget, checked)


def _place(window, widget) -> int:
    """بيضيف صف تاب لسه مكانه فاضي (زي «طلبات الحجز» لو ظهر متأخر)."""
    layout = getattr(window, "_sidebar_layout", None)
    rows = getattr(window, "_sidebar_rows", None)
    if layout is None or rows is None or widget is None:
        return 0
    if getattr(widget, "_sidebar_holder", None) is not None:
        return 1
    rank = _rank_of(widget)
    holder = _item(widget)
    widget._sidebar_rank = rank
    _wire(window, widget)

    target = None
    for other_rank, other in rows:
        if other_rank > rank:
            target = other
            break
    if target is not None:
        layout.insertWidget(layout.indexOf(target), holder)
    else:
        spacer = None
        for index in range(layout.count()):
            item = layout.itemAt(index)
            if item is not None and item.spacerItem() is not None:
                spacer = index
                break
        position = spacer if spacer is not None else max(0, layout.count() - 2)
        layout.insertWidget(position, holder)
    rows.append((rank, holder))
    rows.sort(key=lambda pair: pair[0])
    _refresh(window)
    return 1


def _add_missing(window) -> None:
    if not getattr(window, "_sidebar_built", False):
        return
    for widget in list(getattr(window, "nav_buttons", []) or []):
        if getattr(widget, "_sidebar_holder", None) is None:
            _place(window, widget)
    _refresh(window)


def _booking_count(window) -> int:
    page = getattr(window, "_booking_page", None)
    if page is None:
        return 0
    try:
        return len(getattr(page, "rows", None) or [])
    except Exception:
        return 0


def _refresh(window) -> None:
    ui = _ui21()
    db = getattr(window, "db", None)
    date_label = getattr(window, "_sidebar_date", None)
    online = getattr(window, "_sidebar_online", None)
    dot = getattr(window, "_sidebar_online_dot", None)
    parts = getattr(window, "_sidebar_summary_parts", None)
    switch = getattr(window, "_sidebar_sync_switch", None)
    if ui is None or db is None:
        return

    from datetime import datetime

    try:
        if date_label is not None:
            date_label.setText(ui.format_date(datetime.now()))
    except Exception as exc:
        _log("date:", exc)

    try:
        text, state = ui.connection_state(db)
    except Exception as exc:
        _log("connection:", exc)
        text, state = "غير مربوط", "unbound"
    live = state == "online"
    if online is not None:
        online.setText("Online" if live else text)
        online.setStyleSheet(f"color: {T.OK_TEXT if live else T.SIDEBAR_MUTED};")
    if dot is not None:
        dot.setStyleSheet(
            f"background: {T.OK_GREEN if live else T.SIDEBAR_MUTED};"
            " border: none; border-radius: 2px;"
        )

    try:
        status = ui._sync_status(db) or {}
    except Exception:
        status = {}
    bound = bool(status.get("tenant_id") and status.get("branch_id"))
    branch = str(status.get("branch_name") or str(status.get("branch_id") or "")[:8] or "—")
    if not bound:
        branch = "—"
    try:
        when = ui._short_time(status.get("last_pull_at"))
    except Exception:
        when = "—"
    pending = int(status.get("pending") or 0)

    if parts is not None and len(parts) >= 6:
        parts[1].setText(branch)
        parts[3].setText(str(when))
        parts[5].setText(str(pending))

    if switch is not None:
        try:
            on = bool(ui.sync_switch_on(db))
        except Exception:
            on = True
        was_blocked = switch.blockSignals(True)
        switch.setChecked(on)
        switch.blockSignals(was_blocked)
        switch.setText("متزامن ✓" if on else "موقوف ✕")

    count = _booking_count(window)
    for widget in getattr(window, "nav_buttons", []) or []:
        badge = getattr(widget, "_sidebar_badge", None)
        if badge is None:
            continue
        is_booking = getattr(widget, "_booking_nav", False) or _label_of(widget) == BOOKING_TITLE
        badge.setText(str(count))
        badge.setVisible(bool(is_booking and count > 0))


def _start_timer(window) -> None:
    if getattr(window, "_sidebar_timer", None) is not None:
        return
    from PySide6.QtCore import QTimer

    timer = QTimer(window)
    timer.timeout.connect(lambda: _refresh(window))
    timer.start(5000)
    window._sidebar_timer = timer


def install() -> int:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module is not None else None
    if cls is None or getattr(cls, "_sidebar_wrapped", False):
        return 0
    cls._sidebar_wrapped = True
    original = cls.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            from PySide6.QtCore import QTimer

            for delay in (900, 1800, 3000):
                QTimer.singleShot(delay, lambda: dress(self))
            for delay in (1600, 2400, 3600, 5200, 8000):
                QTimer.singleShot(delay, lambda: _add_missing(self))
        except Exception as exc:
            _log("schedule:", exc)

    cls.__init__ = __init__

    bookings = sys.modules.get("hossgaming.bookings")
    page = getattr(bookings, "BookingsPage", None) if bookings is not None else None
    if page is not None and not getattr(page, "_sidebar_badge_wrapped", False):
        page._sidebar_badge_wrapped = True
        original_badge = page._set_nav_badge

        def _set_nav_badge(self, count):
            original_badge(self, count)
            try:
                for button in getattr(self.window, "nav_buttons", []) or []:
                    if getattr(button, "_booking_nav", False) and hasattr(button, "setText"):
                        button.setText("" if getattr(button, "_sidebar_plain", False) else BOOKING_TITLE)
                _refresh(self.window)
            except Exception as exc:
                _log("booking badge:", exc)

        page._set_nav_badge = _set_nav_badge
    return 1
