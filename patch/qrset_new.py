"""قسم «Smart QR Settings» جوه صفحة الإعدادات الموجودة (``hossgaming.qrset``) — المرحلة ٧.

مافيش شاشة جديدة ولا إعادة بناء لصفحة الإعدادات: الكارت بيتضاف في آخر نفس
الـ layout اللي الصفحة بتستخدمه (نفس أسلوب ``remote``/``rates``). كل مفتاح هنا
بيقرأ ويكتب في نفس ``app_settings`` عن طريق ``hossgaming.qrdata``، وكل مجموعة
وليه زر «افتراضي» بيرجع قيم ``QR_DEFAULTS`` نفسها — مافيش إعداد شكلاني: أي
قيمة اتحفظت بتتحول لسلوك حقيقي في الطباعة (``qrprint``) أو الكارت (``qrcard``)
أو السيرفر المحلي (``qrnet``) أو صفحة الطلبات (``qrorders``).

القواعد:
* المفتاح الرئيسي مطفي → باقي المجموعات بتتخفي، والسيرفر بيتوقف، وواجهة QR
  بتختفي، ووظائف البرنامج الأساسية ما بتتأثرش.
* الحفظ بيسجل في ``activity_events`` باسم الموظف المسؤول.
* تغيير بورت/العنوان بيعيد تشغيل السيرفر فعلياً لو كان شغال.
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

MODULE_NAME = "qrset"
CARD_OBJECT = "QrSettingsCard"
SECTION_TITLE = "نظام الطلب الذكي بالكود (Smart QR)"
INTRO = ("كل الأكواد بتتعمل لكل جلسة أوضة جديدة وبتلغى أول ما الأوضة تقفل. "
         "الإعدادات دي اختيارية ١٠٠٪: تقدر تقفل النظام كله من المفتاح الرئيسي "
         "والبرنامج يفضل زي الأول بالظبط.")
SAVE_LABEL = "حفظ إعدادات QR"
DEFAULT_LABEL = "افتراضي"
REFRESH_LABEL = "تحديث الحالة"
SERVER_START_LABEL = "تشغيل سيرفر الطلب"
SERVER_STOP_LABEL = "إيقاف سيرفر الطلب"
SUCCESS_MESSAGE = "اتحفظت إعدادات الطلب بالكود."
MASTER_OFF_HINT = "المفتاح الرئيسي مطفي: باقي الإعدادات مقفولة والنظام ما بيشتغلش."

PAPER_OPTIONS = (("58 مم (رول حراري صغير)", "58mm"), ("80 مم (حراري)", "80mm"),
                 ("A4 (طابعة عادية)", "a4"))
MODE_OPTIONS = (("تلقائي مع فتح الأوضة", "auto"), ("يدوي من الموظف", "manual"),
                ("بدون طباعة", "none"))
APPROVAL_OPTIONS = (("الموظف يقبل كل طلب", "manual"), ("القبول التلقائي", "auto"))

NETWORK_KEYS = frozenset({"qr_port", "qr_bind_host", "qr_public_host",
                          "qr_rate_per_minute", "qr_max_body_kb"})
RESTART_KEYS = frozenset({"qr_port", "qr_bind_host", "qr_public_host",
                          "qr_max_body_kb"})
# قيم بتكتبها طبقة الشبكة نفسها (مش المستخدم): بتعرض بس وما تتفوتش كل حفظ.
DERIVED_KEYS = ("qr_public_host",)

# كل مفتاح في ``QR_DEFAULTS`` موجود مرة واحدة بالظبط في مجموعة واحدة.
GROUPS: tuple[dict, ...] = (
    {
        "id": "master",
        "title": "١) تشغيل النظام",
        "hint": "المفتاح الرئيسي: بيطفي كل حاجة بتاعة الكود — توليد، طباعة، "
                "طلبات، وواجهات — من غير ما يلمس أي وظيفة في البرنامج.",
        "controls": (
            {"key": "qr_enabled", "kind": "toggle",
             "label": "تفعيل نظام الطلب بالكود"},
        ),
    },
    {
        "id": "card",
        "title": "٢) الكود داخل كارت الأوضة",
        "hint": "إظهار زرار «كود الأوضة» على الأوض المفتوحة بس؛ الإطفاء يخفي "
                "الزرار فقط، والطباعة التلقائية والطلبات بيفضلوا شغالين.",
        "controls": (
            {"key": "qr_show_in_card", "kind": "toggle",
             "label": "إظهار زرار الكود في كارت الأوضة"},
        ),
    },
    {
        "id": "printing",
        "title": "٣) طباعة الكود",
        "hint": "الطباعة بتستخدم نظام طباعة الفواتير نفسه (printfix) — مافيش "
                "طابعة تانية بتتثبت ولا سطر طباعة بيتلغى لو الطابعة مفصولة.",
        "controls": (
            {"key": "qr_print_enabled", "kind": "toggle",
             "label": "تفعيل طباعة ورقة الكود"},
            {"key": "qr_print_mode", "kind": "choice", "label": "وضع الطباعة",
             "options": MODE_OPTIONS},
            {"key": "qr_print_on_open", "kind": "toggle",
             "label": "الطباعة أوتوماتيك مع فتح الأوضة (في الوضع التلقائي)"},
        ),
    },
    {
        "id": "printer",
        "title": "٤) الطابعة والورق",
        "hint": "اختيار الطابعة والورق وعدد النسخ. سيب الطابعة فاضية تستخدم نفس "
                "طابعة الفاتورة.",
        "controls": (
            {"key": "qr_printer_name", "kind": "choice", "label": "الطابعة",
             "dynamic": "printers"},
            {"key": "qr_print_paper", "kind": "choice", "label": "مقاس الورق",
             "options": PAPER_OPTIONS},
            {"key": "qr_print_copies", "kind": "int", "label": "عدد النسخ",
             "range": (1, 5)},
        ),
    },
    {
        "id": "approval",
        "title": "٥) قبول الطلبات وتسجيلها",
        "hint": "القبول هو اللي بيوصل الطلب لحساب الأوضة وبيخصم من المخزون "
                "الحالي؛ الرفض أو الإلغاء ما بيحاسبوش خالص.",
        "controls": (
            {"key": "qr_approval_mode", "kind": "choice", "label": "طريقة القبول",
             "options": APPROVAL_OPTIONS},
        ),
    },
    {
        "id": "sound",
        "title": "٦) صوت الطلبات",
        "hint": "نفس أصوات البرنامج (hossgaming.sounds) — مافيش ملفات صوت جديدة.",
        "controls": (
            {"key": "qr_sound_enabled", "kind": "toggle", "label": "تفعيل الصوت"},
            {"key": "qr_sound_name", "kind": "choice", "label": "الصوت",
             "dynamic": "sounds"},
        ),
    },
    {
        "id": "alerts",
        "title": "٧) التنبيهات",
        "hint": "إشعار على الشاشة لما ييجي طلب جديد أو شغل طباعة؛ التنبيهات "
                "بتستخدم نفس إشعارات البرنامج.",
        "controls": (
            {"key": "qr_desktop_alerts", "kind": "toggle",
             "label": "إشعارات على سطح الشاشة"},
            {"key": "qr_order_alerts", "kind": "toggle",
             "label": "تنبيه عند وصول طلب جديد"},
            {"key": "qr_print_alerts", "kind": "toggle",
             "label": "تنبيه عند فشل/نجاح الطباعة"},
        ),
    },
    {
        "id": "network",
        "title": "٨) سيرفر الشبكة المحلية",
        "hint": "الكمبيوتر نفسه هو السيرفر: الموبايل على نفس الواي فاي يفتح "
                "الرابط من غير إنترنت. تغيير البورت أو العنوان بيعيد تشغيل "
                "السيرفر فوراً لو كان شغال.",
        "controls": (
            {"key": "qr_port", "kind": "int", "label": "منفذ السيرفر",
             "range": (1024, 65535)},
            {"key": "qr_bind_host", "kind": "text", "label": "عنوان الاستماع",
             "placeholder": "0.0.0.0 لكل الأجهزة"},
            {"key": "qr_public_host", "kind": "text",
             "label": "العنوان اللي في رابط الكود",
             "placeholder": "فاضي = عنوان الجهاز المحلي"},
        ),
    },
    {
        "id": "limits",
        "title": "٩) حدود الطلبات",
        "hint": "حماية السيرفر من السيول والسبام: عدد الطلبات في الدقيقة وحجم "
                "رسالة الطلب الأقصى.",
        "controls": (
            {"key": "qr_rate_per_minute", "kind": "int",
             "label": "أقصى طلبات في الدقيقة (لكل جهاز)", "range": (1, 600)},
            {"key": "qr_max_body_kb", "kind": "int", "label": "حجم رسالة الطلب",
             "range": (8, 1024), "suffix": " KB"},
        ),
    },
    {
        "id": "security",
        "title": "١٠) الحماية والسجل",
        "hint": "تسجيل محاولات الطلب بتوكن غلط أو خارج الحدود في سجل النشاطات "
                "بتاع البرنامج نفسه.",
        "controls": (
            {"key": "qr_log_denials", "kind": "toggle",
             "label": "تسجيل المحاولات المرفوضة في السجل"},
        ),
    },
)

GROUP_IDS = tuple(str(g["id"]) for g in GROUPS)
ALL_KEYS = tuple(c["key"] for g in GROUPS for c in g["controls"])
CONTROL_KINDS = {str(c["key"]): str(c.get("kind"))
                 for g in GROUPS for c in g["controls"]}


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def _module(dotted: str, short: str):
    module = sys.modules.get(dotted)
    if module is None:
        try:
            module = __import__(f"hossgaming.{short}", fromlist=[short])
        except Exception:
            return None
    return module


def data():
    return _module("hossgaming.qrdata", "qrdata")


def net():
    return _module("hossgaming.qrnet", "qrnet")


def printing():
    return _module("hossgaming.qrprint", "qrprint")


def card():
    return _module("hossgaming.qrcard", "qrcard")


def orders():
    return _module("hossgaming.qrorders", "qrorders")


def printing_fix():
    return _module("hossgaming.printfix", "printfix")


def theme():
    return _module("hossgaming.theme", "theme")


def sounds():
    return _module("hossgaming.sounds", "sounds")


def _title(text):
    try:
        from .widgets import SectionTitle

        return SectionTitle(text)
    except Exception:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label


def defaults() -> dict[str, str]:
    """القيم الافتراضية من طبقة البيانات نفسها (مافيش نسخة تانية هنا)."""
    module = data()
    raw = getattr(module, "QR_DEFAULTS", {}) if module is not None else {}
    return {key: str(raw.get(key, "")) for key in ALL_KEYS}


def current_values(db) -> dict[str, str]:
    module = data()
    if module is None or db is None:
        return defaults()
    return {key: str(module.qr_setting(db, key)) for key in ALL_KEYS}


def printer_options() -> list[tuple[str, str]]:
    """نفس طابعات ويندوز + خيار «طابعة الفاتورة» (القيمة الفاضية)."""
    found = [("نفس طابعة الفاتورة (الموصى به)", "")]
    fix = printing_fix()
    if fix is not None:
        try:
            for name in sorted(fix.win_printers()):
                found.append((str(name), str(name)))
        except Exception as exc:
            _log("printer list failed:", exc)
    return found


def sound_options() -> list[tuple[str, str]]:
    module = sounds()
    names = tuple(getattr(module, "SOUND_NAMES", ()) or ()) if module else ()
    return [(str(name), str(name)) for name in names] or [("order", "order")]


def options_for(control: dict) -> list[tuple[str, str]]:
    dynamic = str(control.get("dynamic") or "")
    if dynamic == "printers":
        return printer_options()
    if dynamic == "sounds":
        return sound_options()
    return [tuple(item) for item in (control.get("options") or ())]


def is_truthy(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


# --------------------------------------------------------------------------
# المجموعة الواحدة
class _Group(QFrame):
    """عنوان + وصف + تحكمات + زرار «افتراضي» — بتتطبق على كل المجموعات العشرة."""

    def __init__(self, spec: dict, owner) -> None:
        super().__init__()
        self.spec = spec
        self.owner = owner
        self.widgets: dict[str, QWidget] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(4)

        head = QHBoxLayout()
        title = QLabel(str(spec["title"]), self)
        title.setObjectName("QrGroupTitle")
        head.addWidget(title, 1)
        self.default_btn = QPushButton(DEFAULT_LABEL, self)
        self.default_btn.setObjectName(f"QrGroupDefault-{spec['id']}")
        self.default_btn.setProperty("kind", "ghost")
        head.addWidget(self.default_btn)
        layout.addLayout(head)

        hint = QLabel(str(spec["hint"]), self)
        hint.setObjectName("QrGroupHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(6)
        for control in spec["controls"]:
            self._add_control(form, control)
        layout.addLayout(form)
        self.default_btn.clicked.connect(self.reset_to_default)

    # ------------------------------------------------------------------ بناء
    def _add_control(self, form: QFormLayout, control: dict) -> None:
        kind = str(control.get("kind"))
        key = str(control["key"])
        default = defaults().get(key, "")
        if kind == "toggle":
            widget = QCheckBox(str(control.get("label", key)), self)
            widget.setObjectName(f"QrSetting-{key}")
            widget.setChecked(is_truthy(default))
            form.addRow(widget, QLabel(self._default_text(control), self))
            self.widgets[key] = widget
            return

        label = QLabel(f"{control.get('label', key)} — {self._default_text(control)}",
                       self)
        widget: QWidget
        if kind == "choice":
            box = QComboBox(self)
            for text, value in options_for(control):
                box.addItem(str(text), str(value))
            box.setObjectName(f"QrSetting-{key}")
            widget = box
        elif kind == "int":
            spin = QSpinBox(self)
            low, high = control.get("range", (0, 999999))
            spin.setRange(int(low), int(high))
            spin.setSuffix(str(control.get("suffix", "")))
            spin.setObjectName(f"QrSetting-{key}")
            widget = spin
        else:
            edit = QLineEdit(self)
            edit.setPlaceholderText(str(control.get("placeholder", "")))
            edit.setClearButtonEnabled(True)
            edit.setObjectName(f"QrSetting-{key}")
            widget = edit
        form.addRow(label, widget)
        self.widgets[key] = widget

    def _default_text(self, control: dict) -> str:
        default = defaults().get(str(control["key"]), "")
        if control.get("kind") == "toggle":
            return "الافتراضي: مفتوح" if is_truthy(default) else "الافتراضي: مقفول"
        return f"الافتراضي: {default or 'فاضي'}"

    # ------------------------------------------------------------------ حالة
    def load(self, values: dict[str, str]) -> None:
        base = defaults()
        for key, widget in self.widgets.items():
            value = str(values.get(key, base.get(key, "")))
            if isinstance(widget, QCheckBox):
                widget.setChecked(is_truthy(value))
            elif isinstance(widget, QComboBox):
                position = widget.findData(value)
                if position < 0:
                    # قيمة قديمة/مكتوبة بإيد: نظهرها بدل ما نسكت عليها.
                    widget.addItem(value, value)
                    position = widget.count() - 1
                widget.setCurrentIndex(position)
            elif isinstance(widget, QSpinBox):
                try:
                    widget.setValue(int(float(value)))
                except (TypeError, ValueError):
                    widget.setValue(widget.minimum())
            elif isinstance(widget, QLineEdit):
                widget.setText(value)

    def values(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, widget in self.widgets.items():
            if isinstance(widget, QCheckBox):
                out[key] = "1" if widget.isChecked() else "0"
            elif isinstance(widget, QComboBox):
                data_value = widget.currentData()
                out[key] = str(widget.currentText() if data_value is None
                               else data_value)
            elif isinstance(widget, QSpinBox):
                out[key] = str(widget.value())
            elif isinstance(widget, QLineEdit):
                out[key] = widget.text().strip()
        return out

    def reset_to_default(self) -> None:
        base = defaults()
        self.load({key: base[key] for key in self.widgets})
        self.owner.set_status(
            f"«{self.spec['title']}» رجعت للقيم الافتراضية — دوس «{SAVE_LABEL}» "
            "عشان تتحفظ.")


# --------------------------------------------------------------------------
# الكارت
class QrSettingsCard(QFrame):
    def __init__(self, page) -> None:
        super().__init__()
        self.page = page
        self.setObjectName(CARD_OBJECT)
        self.groups: dict[str, _Group] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)

        layout.addWidget(_title(SECTION_TITLE))
        intro = QLabel(INTRO, self)
        intro.setObjectName("QrSettingsIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        for spec in GROUPS:
            group = _Group(spec, self)
            group.setObjectName(f"QrGroup-{spec['id']}")
            self.groups[str(spec["id"])] = group
            layout.addWidget(group)

        self.master_hint = QLabel(MASTER_OFF_HINT, self)
        self.master_hint.setObjectName("QrMasterHint")
        self.master_hint.setWordWrap(True)
        layout.addWidget(self.master_hint)

        self.status = QLabel("", self)
        self.status.setObjectName("QrSettingsStatus")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.save_btn = QPushButton(SAVE_LABEL, self)
        self.save_btn.setObjectName("QrSettingsSave")
        self.save_btn.setProperty("kind", "primary")
        self.refresh_btn = QPushButton(REFRESH_LABEL, self)
        self.refresh_btn.setObjectName("QrSettingsRefresh")
        self.server_btn = QPushButton(SERVER_START_LABEL, self)
        self.server_btn.setObjectName("QrSettingsServer")
        row.addWidget(self.save_btn)
        row.addWidget(self.refresh_btn)
        row.addWidget(self.server_btn)
        layout.addLayout(row)

        self.save_btn.clicked.connect(self.save)
        self.refresh_btn.clicked.connect(lambda _=False: self.reload(True))
        self.server_btn.clicked.connect(self.toggle_server)
        self.master_of().toggled.connect(lambda _=False: self.apply_master())

        self.reload(False)

    # ------------------------------------------------------------------ أدوات
    def master_of(self) -> QCheckBox:
        return self.groups["master"].widgets["qr_enabled"]

    def db(self):
        return getattr(self.page, "db", None)

    def user(self):
        return getattr(self.page, "user", None)

    def set_status(self, text: str) -> None:
        self.status.setText(str(text))

    # ------------------------------------------------------------------ تحميل
    def reload(self, notify: bool = False) -> dict[str, str]:
        values = current_values(self.db())
        for group in self.groups.values():
            group.load(values)
        self.apply_master()
        self.refresh_status()
        if notify:
            self.set_status("الإعدادات اتحدّثت من القاعدة.")
        return values

    def apply_master(self) -> None:
        """المفتاح مطفي → باقي المجموعات تختفي (الواجهة بس، مش النظام)."""
        enabled = bool(self.master_of().isChecked())
        for group_id, group in self.groups.items():
            if group_id != "master":
                group.setVisible(enabled)
        self.master_hint.setVisible(not enabled)
        self.server_btn.setEnabled(enabled)

    def counts(self) -> tuple[int, int, int] | None:
        db = self.db()
        module = data()
        if db is None or module is None:
            return None
        try:
            module.ensure_schema(db)
            return tuple(int(db._conn.execute(
                f"select count(*) from {table} where {column} = ?", (value,)
            ).fetchone()[0]) for table, column, value in (
                ("qr_sessions", "state", "active"),
                ("qr_orders", "status", "new"),
                ("qr_print_jobs", "state", "failed")))
        except Exception as exc:
            _log("status read failed:", exc)
            return None

    def refresh_status(self) -> None:
        module = data()
        network = net()
        db = self.db()
        if module is None or db is None:
            self.set_status("طبقة بيانات الكود مش مركّبة.")
            return
        found = self.counts()
        if found is None:
            self.set_status("مقدرش يقرا حالة الكود.")
            return
        active, pending, failed = found
        state = network.connection_message(db) if network is not None else "غير مركّب"
        self.server_btn.setText(SERVER_STOP_LABEL if (network is not None
                                                      and network.is_running())
                                else SERVER_START_LABEL)
        self.set_status(f"السيرفر: {state} — أكواد نشطة: {active} — "
                        f"طلبات معلقة: {pending} — طباعة فاشلة: {failed}")

    def widget_for(self, key: str):
        for group in self.groups.values():
            if key in group.widgets:
                return group.widgets[key]
        return None

    def show_derived(self) -> None:
        """اللي طبقة الشبكة كتبته (العنوان المحلي المكتشف) يبان في الخانة:
        المعروض يبقى هو نفسه اللي جوه رابط الكود، والحفظ الجاي ما يمسحهوش."""
        module = data()
        db = self.db()
        if module is None or db is None:
            return
        stored = current_values(db)
        for key in DERIVED_KEYS:
            widget = self.widget_for(key)
            if isinstance(widget, QLineEdit):
                widget.setText(stored.get(key, ""))

    # ------------------------------------------------------------------ حفظ
    def collect(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for group in self.groups.values():
            out.update(group.values())
        return out

    def apply_runtime(self, changed: dict[str, str]) -> dict:
        """تحويل القيم المحفوظة لسلوك فعلي: السيرفر، كروت الأوض، صفحة الطلبات."""
        module = data()
        network = net()
        db = self.db()
        result = {"restarted": False, "started": False, "stopped": False}
        if module is None or db is None:
            return result
        if network is not None and changed:
            if not module.qr_enabled(db):
                if network.is_running():
                    network.stop(db)
                    result["stopped"] = True
            elif network.is_running() and RESTART_KEYS & set(changed):
                result["restarted"] = bool(network.restart(db))
            elif NETWORK_KEYS & set(changed) or (
                    "qr_enabled" in changed and module.qr_enabled(db)):
                result["started"] = bool(network.ensure_running(db))
        target = card()
        if target is not None:
            try:
                target.forget_cache()
                page = next((w for w in self.window().findChildren(QWidget)
                             if type(w).__name__ == "SessionsPage"), None)
                if page is not None:
                    target.sync_page(page)
            except Exception as exc:
                _log("card resync failed:", exc)
        listing = orders()
        if listing is not None:
            try:
                listing._sync_visibility(self.window())
            except Exception as exc:
                _log("orders visibility failed:", exc)
        return result

    def save(self) -> dict:
        module = data()
        db = self.db()
        result = {"saved": False, "values": {}, "message": "",
                  "restarted": False, "started": False, "stopped": False}
        if module is None or db is None:
            result["message"] = "طبقة بيانات الكود مش مركّبة."
            self.set_status(result["message"])
            return result
        values = self.collect()
        before = current_values(db)
        changed = {k: v for k, v in values.items() if before.get(k) != v}
        if not changed:
            result["saved"] = True
            result["message"] = f"{SUCCESS_MESSAGE} (مافيش تغيير)"
            self.set_status(result["message"])
            _notify(SUCCESS_MESSAGE, SECTION_TITLE)
            self.refresh_status()
            return result
        module.set_qr_settings(db, changed)
        result["saved"] = True
        result["values"] = changed
        result.update(self.apply_runtime(changed))
        self.show_derived()

        module.log_event(db, "qr_settings",
                         f"تعديل إعدادات الطلب بالكود ({len(changed)} إعداد)",
                         "app_settings", 0, user=self.user())
        summary = "، ".join(sorted(changed))
        if result["restarted"]:
            extra = " — السيرفر اتعاد تشغيله على البورت الجديد."
        elif result["stopped"]:
            extra = " — السيرفر المحلي اتوقف."
        elif result["started"]:
            extra = " — السيرفر المحلي شغال."
        else:
            extra = ""
        result["message"] = f"{SUCCESS_MESSAGE} ({summary}){extra}"
        self.set_status(result["message"])
        _notify(SUCCESS_MESSAGE + extra, SECTION_TITLE)
        self.refresh_status()
        return result

    def toggle_server(self) -> None:
        network = net()
        module = data()
        db = self.db()
        if network is None or module is None or db is None:
            self.set_status("سيرفر الطلب مش مركّب.")
            return
        if network.is_running():
            network.stop(db)
            self.set_status("سيرفر الطلب متوقف.")
        elif not module.qr_enabled(db):
            # السطر ده أهم من تحديث الحالة: مافيش تشغيل لنظام مقفول.
            self.set_status("المفتاح الرئيسي مطفي: شغّله الأول.")
            return
        else:
            if not network.start(db):
                _notify(f"السيرفر ما اشتغلش: {network.server().last_error}",
                        SECTION_TITLE)
        self.refresh_status()


def _notify(text: str, title: str) -> None:
    module = theme()
    if module is None:
        _log(title, ":", text)
        return
    try:
        module.show_info(None, text, title)
    except Exception as exc:
        _log("notify failed:", exc)


# --------------------------------------------------------------------------
# التركيب على صفحة الإعدادات الموجودة
def _append(page) -> QrSettingsCard | None:
    existing = getattr(page, "_qr_settings_card", None)
    if isinstance(existing, QrSettingsCard):
        return existing
    area = next(iter(page.findChildren(QScrollArea)), None)
    host = area.widget() if area is not None else page
    layout = host.layout() if host is not None else None
    if layout is None:
        _log("مافيش layout في صفحة الإعدادات")
        return None
    # الصفحة بتنتهي بـ stretch: الكارت يقعد فوقه عشان ما يندفعش بره الشاشة.
    index = layout.count()
    if index and layout.itemAt(index - 1).spacerItem() is not None:
        index -= 1
    widget = QrSettingsCard(page)
    layout.insertWidget(index, widget)
    page._qr_settings_card = widget
    _log("appended to settings page")
    return widget


def card_of(page):
    return getattr(page, "_qr_settings_card", None)


def _wrap(cls) -> None:
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            _append(self)
        except Exception as exc:
            _log("append failed:", exc)

    __init__.__qrset__ = True
    cls.__init__ = __init__  # type: ignore[method-assign]


def install() -> int:
    """يركّب القسم على صفحة الإعدادات الموجودة. آمن لو اتعاد."""
    settings = sys.modules.get("hossgaming.pages.settings")
    cls = getattr(settings, "SettingsPage", None) if settings is not None else None
    if cls is None or "__init__" not in cls.__dict__:
        _defer()
        return 0
    if getattr(cls.__dict__["__init__"], "__qrset__", False):
        return 1
    _wrap(cls)
    _log("installed")
    return 1


def attach(window) -> QrSettingsCard | None:
    """يلحق الكارت على أي صفحة إعدادات عاملة فعلاً (للوجر اللي قبل التركيب)."""
    for page in window.findChildren(QWidget):
        if type(page).__name__ == "SettingsPage":
            return _append(page)
    return None


def _defer() -> None:
    """صفحة الإعدادات بتتعمل lazily؛ بنستنى الكلاس يبان."""
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return

    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install():
            return
        if attempts["n"] < 40:
            QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
