"""تحديث 2.0: سعر الكونسول (PS5) كخيار رابع في شاشة الأسعار.

شاشة «إعدادات الطلبات والحجوزات» كان فيها 3 أسعار بس — المالتي والمباراة والفردي —
وسعر حجز «PS5 — بالساعة» بيتقرا من ``hourly_rate`` بتاع كل غرفة لوحدها، فتغيير
سعر الكونسول معناه تعدّل كل غرفة بإيدها. الخيار الرابع ``console_hourly_rate``
اتضاف في نفس الشاشة وبنفس زرار «حفظ أسعار الحجز»:

- الرقم بيتخزن سطر واحد في ``app_settings`` الموجودة؛ مفيش جدول جديد ولا عمود
  جديد ولا أي ترحيل.
- بيشتغل على حجز «PS5 — بالساعة» (``booking_type == 'hourly'``) بس، وهو نفس
  الفرع اللي الكود الأصلي بياخد منه سعر الجهاز.
- صفر = الخيار محلولش، فالسلوك يرجّع سعر الغرفة زي الأول بالظبط.
- السعر بيتصور في ``sessions.hourly_rate`` وقت البدء — نفس العمود ونفس اللحظة —
  ومن هناك الفاتورة بتتحسب بمنطق البرنامج الأصلي. لا ``session_charge`` ولا
  ``end_session`` ولا أي جلسة شغالة أو فاتورة قديمة اتلمست.
"""

from __future__ import annotations

from . import theme_constants

from . import theme

import sys

from PySide6.QtWidgets import QBoxLayout, QDoubleSpinBox, QLabel

from .db import Database
from .widgets import money

MODULE_NAME = "rates"
SETTING_KEY = "console_hourly_rate"
HOURLY_BOOKING = "hourly"
FIELD_LABEL = "سعر الكونسول"
SPIN_NAME = "console_rate_spin"
MAX_RATE = 10000.0


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def _carry_marks(wrapped, original) -> None:
    """بنقل علامات الملفات التانية (``_sessiontime`` وما شابه) بعد اللف."""
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


# --------------------------------------------------------------------------
# القراءة والكتابة


def console_rate(db) -> float:
    try:
        row = db._conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (SETTING_KEY,)
        ).fetchone()
    except Exception as exc:
        _log("read failed:", exc)
        return 0.0
    if row is None:
        return 0.0
    try:
        return max(0.0, float(row[0]))
    except (TypeError, ValueError):
        return 0.0


def set_console_rate(db, value: float) -> None:
    amount = max(0.0, min(MAX_RATE, float(value or 0.0)))
    db._conn.execute(
        "INSERT INTO app_settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SETTING_KEY, str(amount)),
    )
    db._conn.commit()


def applies(booking_type, rate: float) -> bool:
    return str(booking_type) == HOURLY_BOOKING and rate > 0.0


def rate_for(db, device_rate: float, booking_type: str) -> float:
    """السعر اللي الجلسة دي هتتحسب بيه — سعر الكونسول لو محدد، وإلا سعر الجهاز."""
    rate = console_rate(db)
    if applies(booking_type, rate):
        return rate
    return float(device_rate or 0.0)


# --------------------------------------------------------------------------
# 1) الخيار الرابع في شاشة الإعدادات


def _pair_layout(page, spin):
    """السطر اللي فيه السبين ده (label + spin) جوه شاشة الإعدادات."""
    if spin is None:
        return None
    for layout in page.findChildren(QBoxLayout):
        for index in range(layout.count()):
            if layout.itemAt(index).widget() is spin:
                return layout
    return None


def _rates_slot(page):
    """(القسم اللي فيه سطور الأسعار, ترتيب سطر «سعر الفردي» فيه)."""
    own = _pair_layout(page, getattr(page, "individual_rate_spin", None))
    if own is None:
        return None, -1
    section = own.parent()
    if not isinstance(section, QBoxLayout):
        return None, -1
    for index in range(section.count()):
        if section.itemAt(index).layout() is own:
            return section, index
    return None, -1


def _add_console_field(page) -> bool:
    existing = page.findChild(QDoubleSpinBox, SPIN_NAME)
    if existing is not None:
        page.console_rate_spin = existing
        return False
    section, position = _rates_slot(page)
    if section is None or position < 0:
        return False
    source = page.individual_rate_spin
    own = _pair_layout(page, source)
    row = QBoxLayout(own.direction())
    row.setSpacing(own.spacing())
    sibling = own.itemAt(0).widget() if own.count() > 0 else None
    title = QLabel(FIELD_LABEL)
    if sibling is not None:
        title.setObjectName(sibling.objectName())
        title.setStyleSheet(sibling.styleSheet())
        _font = sibling.font()
        _font.setFamily("Cairo")
        title.setFont(_font)
        title.setWordWrap(sibling.wordWrap())
        title.setSizePolicy(sibling.sizePolicy())
        title.setAlignment(sibling.alignment())
        title.setMinimumWidth(sibling.minimumWidth())
    spin = QDoubleSpinBox()
    spin.setObjectName(SPIN_NAME)
    spin.setRange(0.0, MAX_RATE)
    spin.setDecimals(source.decimals())
    spin.setSuffix(source.suffix())
    spin.setSizePolicy(source.sizePolicy())
    spin.setMinimumWidth(source.minimumWidth())
    spin.setAlignment(source.alignment())
    spin.setValue(console_rate(page.db))
    row.addWidget(title)
    row.addWidget(spin, 1)
    section.insertLayout(position + 1, row)
    page.console_rate_spin = spin
    return True


def _sync_console_field(page) -> None:
    spin = getattr(page, "console_rate_spin", None)
    if spin is None:
        return
    spin.blockSignals(True)
    spin.setValue(console_rate(page.db))
    spin.blockSignals(False)


def _record(page, value: float) -> None:
    try:
        from . import premium

        premium.record_activity(
            page.db, "settings", f"سعر الكونسول: {money(value)}", "setting", None,
            getattr(page, "user", None),
        )
    except Exception as exc:
        _log("activity record failed:", exc)


def _patch_settings(page_class) -> None:
    original_refresh = page_class.refresh

    def refresh(self, *args, **kwargs):
        result = original_refresh(self, *args, **kwargs)
        try:
            _add_console_field(self)
            _sync_console_field(self)
        except Exception as exc:
            _log("settings field failed:", exc)
        return result

    _carry_marks(refresh, original_refresh)
    page_class.refresh = refresh

    original_save = page_class.save_booking_rates

    def save_booking_rates(self, *args, **kwargs):
        result = original_save(self, *args, **kwargs)
        try:
            spin = getattr(self, "console_rate_spin", None)
            if spin is not None:
                value = float(spin.value())
                set_console_rate(self.db, value)
                _record(self, value)
                _log(f"console rate saved: {value}")
        except Exception as exc:
            _log("save failed:", exc)
        return result

    _carry_marks(save_booking_rates, original_save)
    page_class.save_booking_rates = save_booking_rates


# --------------------------------------------------------------------------
# 2) السعر المعروض قبل البدء، ونفس السعر اللي بيتخزن


def _patch_start_dialog(sessions) -> None:
    cls = sessions.StartSessionDialog

    original_init = cls.__init__

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            rates = getattr(self, "rates", None)
            if isinstance(rates, dict):
                rates[SETTING_KEY] = console_rate(self.db)
            update = getattr(self, "_update_rate", None)
            if callable(update):
                update()
        except Exception as exc:
            _log("start dialog rates failed:", exc)

    _carry_marks(__init__, original_init)
    cls.__init__ = __init__

    original_update = cls._update_rate

    def _update_rate(self, *args, **kwargs):
        # الكود الأصلي بيتنادى من ``currentIndexChanged``، والدالة نفسها مبتستناش
        # وسائط — فبنناديها وحدها وبنرمي الرقم اللي جه من الإشارة.
        result = original_update(self)
        try:
            combo = getattr(self, "booking_type_combo", None)
            booking = combo.currentData() if combo is not None else HOURLY_BOOKING
            rates = getattr(self, "rates", None)
            rate = float((rates or {}).get(SETTING_KEY, 0.0) or 0.0)
            label = getattr(self, "rate_label", None)
            if label is not None and applies(booking, rate):
                label.setText(f"{money(rate)} / ساعة")
        except Exception as exc:
            _log("rate preview failed:", exc)
        return result

    _carry_marks(_update_rate, original_update)
    cls._update_rate = _update_rate


def _patch_database() -> None:
    original = Database.start_session
    if getattr(original, "_rates", False):
        return

    def start_session(self, device_id, *args, **kwargs):
        if args:
            chosen = args[0]
        else:
            chosen = kwargs.get("booking_type")
        rate = console_rate(self)
        row = original(self, device_id, *args, **kwargs)
        if row is None or not applies(chosen, rate):
            return row
        try:
            self._conn.execute(
                "UPDATE sessions SET hourly_rate = ? WHERE id = ?",
                (float(rate), int(row["id"])),
            )
            self._conn.commit()
            by_id = getattr(self, "_session_by_id", None)
            fresh = by_id(int(row["id"])) if callable(by_id) else None
            _log(f"session {row['id']} started at console rate {rate}")
            return fresh if fresh is not None else row
        except Exception as exc:
            _log("console rate write failed:", exc)
            return row

    _carry_marks(start_session, original)
    start_session._rates = True
    Database.start_session = start_session


def _patch_sessiontime() -> None:
    """معاينة «تعديل وقت البداية» لازم تقول نفس الرقم اللي هيتخزن."""
    module = sys.modules.get("hossgaming.sessiontime")
    if module is None:
        return
    original = getattr(module, "rate_for", None)
    if original is None or getattr(original, "_rates", False):
        return

    def rate_for(db, device_rate, booking_type):
        hourly, fixed = original(db, device_rate, booking_type)
        rate = console_rate(db)
        if applies(booking_type, rate):
            hourly = rate
        return hourly, fixed

    _carry_marks(rate_for, original)
    rate_for._rates = True
    module.rate_for = rate_for


def install() -> int:
    """بيضيف الخيار الرابع وبيربطه بالسعر المخزن. آمن لو اتنادى أكتر من مرة."""
    _patch_database()
    _patch_sessiontime()
    done = 0
    try:
        settings = sys.modules.get("hossgaming.pages.settings")
    except Exception:
        settings = None
    if settings is not None and hasattr(settings, "SettingsPage"):
        if not getattr(settings.SettingsPage, "_rates_patched", False):
            _patch_settings(settings.SettingsPage)
            settings.SettingsPage._rates_patched = True
            done += 1
    try:
        sessions = sys.modules.get("hossgaming.pages.sessions")
    except Exception:
        sessions = None
    if sessions is not None and hasattr(sessions, "StartSessionDialog"):
        if not getattr(sessions.StartSessionDialog, "_rates_patched", False):
            _patch_start_dialog(sessions)
            sessions.StartSessionDialog._rates_patched = True
            done += 1
    _log("installed")
    return done


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
