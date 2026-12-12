"""تحديث 2.5: حركة للتنقّل، وزرار واحد يوقفها.

الطبقة دي مافيهاش أي وظيفة جديدة: مفتاح واحد ``ui_motion_enabled`` في
``app_settings`` (افتراضياً ``"1"`` = نفس سلوك 2.4 بالظبط)، وزرار
«حفظ إعدادات الحركة» في شاشة الإعدادات. القارئ الوحيد هو
``hossgaming.motion.enabled()``، وبتناديه كل حركة في البرنامج:

- تلاشٍ + انزلاق قصير عند فتح أي شاشة (``hossgaming.ui21.fade_in``)
- توهج الـ hover على الكروت (``hossgaming.premium._HoverFeedback``)
- تلاشٍ الإشعارات (``hossgaming.premium._Toast``)

القيمة بتتقرأ مرة واحدة عند الدخول وبتتحدث فور ما الزرار يتدوس، فإطفاء
الحركة أو تشغيلها ما بيستناش إعادة تشغيل.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

MODULE_NAME = "motion"
KEY = "ui_motion_enabled"
CARD_OBJECT = "MotionSettingsCard"
CHECK_NAME = "motion_enabled_check"
SECTION_TITLE = "حركة التنقّل والإشعارات"
CHECK_LABEL = "تفعيل الحركة"
SAVE_LABEL = "حفظ إعدادات الحركة"
SUCCESS_LABEL = "تم حفظ إعدادات الحركة."
INTRO = ("عند فتح أي شاشة بتظهر الحركة دي مرة واحدة: تلاشٍ قصير مع انزلاق 12 بكسل "
         "لجوه (لأعلى لما تفتح شاشة، ولأسفل لما ترجع)، وتوهج خفيف مع الماوس على "
         "الكروت. اطفيها لو عايز كل حاجة تثبت في مكانها من غير أي حركة.")
ON_HINT = "الحركة شغّالة."
OFF_HINT = "الحركة مطفية: التنقّل بيتبدّل من غير تلاشٍ ولا انزلاق."

_state = {"on": True, "read": False}


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def _carry_marks(wrapped, original) -> None:
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


# --------------------------------------------------------------------------
# 1) القراءة والكتابة


def enabled() -> bool:
    """الحالة الحالية — بتتقرأ من القاعدة عند الدخول وبتتحدث مع كل حفظ."""
    return bool(_state["on"])


def _read(db) -> bool:
    if db is None:
        return True
    try:
        return str(db.get_app_setting(KEY, "1")).strip() != "0"
    except Exception as exc:
        _log("read failed:", exc)
        return True


def attach(db) -> bool:
    """بيقرأ المفتاح بعد ما القاعدة تبان (بعد الدخول)."""
    _state["on"] = _read(db)
    _state["read"] = True
    return _state["on"]


def set_enabled(db, on: bool) -> None:
    value = "1" if on else "0"
    if db is not None:
        try:
            db.update_app_settings({KEY: value})
        except Exception as exc:
            _log("write failed:", exc)
    _state["on"] = bool(on)


# --------------------------------------------------------------------------
# 2) كارت الإعدادات


class MotionCard(QFrame):
    def __init__(self, page) -> None:
        super().__init__(page)
        self.page = page
        self.setObjectName(CARD_OBJECT)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        heading = QLabel(SECTION_TITLE, self)
        heading.setObjectName("MotionSettingsTitle")
        heading.setStyleSheet("font-size:15px;font-weight:700;")
        layout.addWidget(heading)

        intro = QLabel(INTRO, self)
        intro.setObjectName("MotionSettingsIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        self.check = QCheckBox(CHECK_LABEL, self)
        self.check.setObjectName(CHECK_NAME)
        layout.addWidget(self.check)

        self.status = QLabel("", self)
        self.status.setObjectName("MotionSettingsStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.save_btn = QPushButton(SAVE_LABEL, self)
        self.save_btn.setObjectName("MotionSettingsSave")
        self.save_btn.setProperty("kind", "success")
        self.save_btn.clicked.connect(self.save)
        row.addWidget(self.save_btn)
        row.addStretch(1)
        layout.addLayout(row)

        self.sync()

    def db(self):
        return getattr(self.page, "db", None)

    def sync(self) -> None:
        """الويجت بياخد حالته من القاعدة — نفس طريقة قسم الصوت."""
        db = self.db()
        on = _read(db) if db is not None else enabled()
        self.check.setChecked(on)
        self.status.setText(ON_HINT if on else OFF_HINT)

    def save(self) -> None:
        on = bool(self.check.isChecked())
        set_enabled(self.db(), on)
        self.status.setText(f"{SUCCESS_LABEL} {ON_HINT if on else OFF_HINT}")


# --------------------------------------------------------------------------
# 3) التركيب على صفحة الإعدادات


def _host_layout(page):
    area = next(iter(page.findChildren(QScrollArea)), None)
    host = area.widget() if area is not None else page
    return host.layout() if host is not None else None


def _sound_card(page):
    """كارت «حفظ إعدادات الصوت» — كارت الحركة يلحق بعده مباشرة."""
    button = next((b for b in page.findChildren(QPushButton)
                   if b.text().strip() == "حفظ إعدادات الصوت"), None)
    if button is None:
        return None
    layout = _host_layout(page)
    if layout is None:
        return None
    direct = {layout.itemAt(i).widget() for i in range(layout.count())}
    widget = button.parentWidget()
    while widget is not None:
        if widget in direct:
            return widget
        widget = widget.parentWidget()
    return None


def _append(page) -> MotionCard | None:
    existing = getattr(page, "_motion_card", None)
    if isinstance(existing, MotionCard):
        return existing
    layout = _host_layout(page)
    if layout is None:
        _log("مافيش layout في صفحة الإعدادات")
        return None
    card = MotionCard(page)
    page._motion_card = card
    anchor = _sound_card(page)
    index = -1
    if anchor is not None:
        for i in range(layout.count()):
            if layout.itemAt(i).widget() is anchor:
                index = i + 1
                break
    if index < 0:
        # الصفحة بتنتهي بـ stretch: الكارت يقعد فوقه عشان ما يندفعش بره الشاشة.
        index = layout.count()
        if index and layout.itemAt(index - 1).spacerItem() is not None:
            index -= 1
    layout.insertWidget(index, card)
    _log("appended to settings page")
    return card


def _wrap(cls) -> None:
    original_init = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            _append(self)
        except Exception as exc:
            _log("append failed:", exc)

    __init__.__motion__ = True
    cls.__init__ = __init__  # type: ignore[method-assign]

    original_refresh = cls.__dict__.get("refresh")
    if original_refresh is not None and not getattr(original_refresh, "__motion__", False):
        def refresh(self, *args, **kwargs):
            result = original_refresh(self, *args, **kwargs)
            card = getattr(self, "_motion_card", None)
            if isinstance(card, MotionCard):
                card.sync()
            return result

        refresh.__motion__ = True
        _carry_marks(refresh, original_refresh)
        cls.refresh = refresh  # type: ignore[method-assign]


def install() -> int:
    """بيركّب الكارت على صفحة الإعدادات. آمن لو اتنادى أكتر من مرة."""
    settings = sys.modules.get("hossgaming.pages.settings")
    cls = getattr(settings, "SettingsPage", None) if settings is not None else None
    if cls is None or "__init__" not in cls.__dict__:
        _defer()
        return 0
    if getattr(cls.__dict__["__init__"], "__motion__", False):
        return 1
    _wrap(cls)
    _log("installed")
    return 1


def attach_page(page) -> MotionCard | None:
    """يلحق الكارت على أي صفحة إعدادات عاملة فعلاً (للصفحة اللي اتبنت قبل التركيب)."""
    if page is None:
        return None
    for widget in [page, *page.findChildren(QWidget)]:
        if type(widget).__name__ == "SettingsPage":
            return _append(widget)
    return None


def _defer() -> None:
    """صفحة الإعدادات بتتعمل lazily؛ بنستنى الكلاس يبان."""
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install():
            return
        if attempts["n"] < 40:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, retry)

    from PySide6.QtCore import QTimer
    QTimer.singleShot(50, retry)


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
