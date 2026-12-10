"""Install the unified shop-link panel in the existing desktop settings page."""

from __future__ import annotations

import json
import sys
from pathlib import Path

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

from . import cloud
from .sync_panel import SyncPanel
from .theme import show_error, show_info

CLOUD_FILE = "cloud.json"
SYNC_FILE = "sync.json"
PHONE_HINT = "مثال: https://we-gaming-cloud.qoder.site"

_wrapped: set[int] = set()
_attached: set[int] = set()


def _title(text):
    try:
        from .widgets import SectionTitle

        return SectionTitle(text)
    except Exception:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label


def _data_dir(page) -> Path | None:
    try:
        row = page.db._conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return Path(row[2]).parent if row and row[2] else None


def _read(path: Path, defaults: dict) -> dict:
    raw = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw = loaded
        except Exception:
            raw = {}
    merged = {**defaults, **{k: v for k, v in raw.items() if k in defaults}}
    merged.update({k: v for k, v in raw.items() if k not in defaults})
    return merged


def _locked(page) -> bool:
    """Only whoever owns the till's settings may change where data is sent."""
    flag = getattr(getattr(page, "user", None), "can_edit_devices", None)
    try:
        return not bool(flag() if callable(flag) else flag)
    except Exception:
        return True


class _Card(QFrame):
    def __init__(self, page) -> None:
        super().__init__()
        self.page = page
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)

        layout.addWidget(_title("المتابعة من الموبايل (أون لاين)"))
        intro = QLabel(
            "الكمبيوتر يفضل هو اللي بيكتب وبيبعث ملخص للبيانات كل فترة؛ الصفحة على "
            "الموبايل للعرض فقط. مفيش بيانات بتترفع غير اللي هنا: الأجهزة، الجلسات، "
            "الفواتير، المخزون والوردية — من غير باسوردات ولا رواتب."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        # -------------------------------------------------------------- cloud
        cloud_form = QFormLayout()
        cloud_form.setSpacing(8)
        self.cloud_enabled = QCheckBox("تفعيل البعث للسحابة")
        self.cloud_url = QLineEdit()
        self.cloud_url.setPlaceholderText(PHONE_HINT)
        self.cloud_url.setClearButtonEnabled(True)
        self.cloud_key = QLineEdit()
        self.cloud_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.cloud_key.setPlaceholderText("مفتاح الفرع — 48 حرف من صفحة الإدارة")
        self.cloud_branch = QLineEdit()
        self.cloud_branch.setPlaceholderText("الفرع الرئيسي")
        self.cloud_interval = QSpinBox()
        self.cloud_interval.setRange(10, 3600)
        self.cloud_interval.setSuffix(" ثانية")
        cloud_form.addRow(self.cloud_enabled, QLabel(""))
        cloud_form.addRow("رابط الموقع:", self.cloud_url)
        cloud_form.addRow("مفتاح الفرع:", self.cloud_key)
        cloud_form.addRow("اسم الفرع:", self.cloud_branch)
        cloud_form.addRow("الفاصل بين كل إرسال:", self.cloud_interval)
        layout.addLayout(cloud_form)

        # ------------------------------------------------------- folder sync
        layout.addWidget(_title("المتابعة عبر فولدر مشترك (بدون إنترنت)"))
        sync_intro = QLabel(
            "جهاز واحد يكتب والتاني يفتح نفس الملف ويتفرج. اختار فولدر على OneDrive "
            "أو مشاركة على الشبكة. ده بيشتغل لوحده ومالوش علاقة بالسحابة."
        )
        sync_intro.setWordWrap(True)
        layout.addWidget(sync_intro)

        sync_form = QFormLayout()
        sync_form.setSpacing(8)
        self.sync_enabled = QCheckBox("تفعيل السنك بين الأجهزة")
        self.sync_role = QComboBox()
        self.sync_role.addItem("الجهاز ده بيكتب (رئيسي)", "master")
        self.sync_role.addItem("الجهاز ده للمتابعة فقط", "viewer")
        self.sync_folder = QLineEdit()
        self.sync_folder.setPlaceholderText("C:/Users/you/OneDrive/WE Gaming")
        self.sync_folder.setClearButtonEnabled(True)
        self.sync_interval = QSpinBox()
        self.sync_interval.setRange(5, 3600)
        self.sync_interval.setSuffix(" ثانية")
        sync_form.addRow(self.sync_enabled, QLabel(""))
        sync_form.addRow("النوع:", self.sync_role)
        sync_form.addRow("الفولدر المشترك:", self.sync_folder)
        sync_form.addRow("الفاصل:", self.sync_interval)
        layout.addLayout(sync_form)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        self.save = QPushButton("حفظ وتفعيل أون لاين")
        self.save.setObjectName("primary")
        self.reload = QPushButton("استرجاع المحفوظ")
        row.addWidget(self.save)
        row.addWidget(self.reload)
        layout.addLayout(row)

        self.save.clicked.connect(self.on_save)
        self.reload.clicked.connect(self.load)

        locked = _locked(page)
        for widget in (
            self.cloud_enabled, self.cloud_url, self.cloud_key, self.cloud_branch,
            self.cloud_interval, self.sync_enabled, self.sync_role, self.sync_folder,
            self.sync_interval, self.save,
        ):
            widget.setEnabled(not locked)
        if locked:
            self.status.setText("صلاحياتك لا تسمح بتغيير إعدادات الإرسال.")

        self.load()

    # ------------------------------------------------------------------ state

    def load(self) -> None:
        folder = _data_dir(self.page)
        if folder is None:
            self.status.setText("مقدرناش نوصل لفولدر البيانات.")
            return
        cloud_raw = _read(folder / CLOUD_FILE, {
            "enabled": False, "url": "", "key": "", "intervalSeconds": 20,
            "branchName": "الفرع الرئيسي",
        })
        sync_raw = _read(folder / SYNC_FILE, {
            "enabled": False, "role": "master", "folder": "", "intervalSeconds": 20,
        })
        self.cloud_enabled.setChecked(bool(cloud_raw.get("enabled")))
        self.cloud_url.setText(str(cloud_raw.get("url") or ""))
        self.cloud_key.setText(str(cloud_raw.get("key") or ""))
        self.cloud_branch.setText(str(cloud_raw.get("branchName") or "الفرع الرئيسي"))
        self.cloud_interval.setValue(max(10, int(cloud_raw.get("intervalSeconds") or 20)))
        self.sync_enabled.setChecked(bool(sync_raw.get("enabled")))
        index = self.sync_role.findData(str(sync_raw.get("role") or "master"))
        self.sync_role.setCurrentIndex(index if index >= 0 else 0)
        self.sync_folder.setText(str(sync_raw.get("folder") or ""))
        self.sync_interval.setValue(max(5, int(sync_raw.get("intervalSeconds") or 20)))
        self.status.setText(self._cloud_status(folder))

    def _cloud_status(self, folder: Path) -> str:
        log = folder / cloud.LOG
        if not log.is_file():
            return "الحالة: لسه مفيش إرسال."
        try:
            last = log.read_text(encoding="utf-8").splitlines()[-1]
        except (OSError, IndexError):
            return "الحالة: لسه مفيش إرسال."
        return f"آخر نشاط: {last}"

    # ------------------------------------------------------------------ save

    def on_save(self) -> None:
        folder = _data_dir(self.page)
        if folder is None:
            show_error(self.page, "فولدر البيانات مش متاح.")
            return

        url = self.cloud_url.text().strip().rstrip("/")
        key = self.cloud_key.text().strip()
        if self.cloud_enabled.isChecked():
            if not url.startswith("https://"):
                show_error(self.page, "الرابط لازم يبدأ بـ https://")
                return
            if len(key) < 24:
                show_error(self.page, "مفتاح الفرع ناقص — خده كامل من صفحة الإدارة.")
                return
        sync_folder = self.sync_folder.text().strip()
        if self.sync_enabled.isChecked() and not sync_folder:
            show_error(self.page, "اختار الفولدر المشترك الأول.")
            return

        cloud_path = folder / CLOUD_FILE
        cloud_payload = _read(cloud_path, {})
        cloud_payload.update({
            "enabled": self.cloud_enabled.isChecked(),
            "url": url,
            "key": key,
            "intervalSeconds": self.cloud_interval.value(),
            "branchName": self.cloud_branch.text().strip()[:80] or "الفرع الرئيسي",
        })
        sync_path = folder / SYNC_FILE
        sync_payload = _read(sync_path, {})
        sync_payload.update({
            "enabled": self.sync_enabled.isChecked(),
            "role": self.sync_role.currentData() or "master",
            "folder": sync_folder,
            "intervalSeconds": self.sync_interval.value(),
        })
        try:
            cloud_path.write_text(
                json.dumps(cloud_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            sync_path.write_text(
                json.dumps(sync_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            show_error(self.page, f"مقدرناش نحفظ: {exc}")
            return

        try:
            cloud.restart(self.page.window())
        except Exception as exc:
            show_error(self.page, f"اتحفظ، بس الإرسال مبتشغلش: {exc}")
            return
        self.status.setText(self._cloud_status(folder))
        if self.sync_enabled.isChecked():
            show_info(
                self.page,
                "تم الحفظ. السنك بين الأجهزة بيشتغل بعد ما تقفل البرنامج وتفتحه تاني.",
            )
        else:
            show_info(self.page, "تم الحفظ." if not self.cloud_enabled.isChecked()
                      else "تم الحفظ والإرسال شغال دلوقتي.")


def _wrap_settings_class() -> None:
    """Cover a settings page that is built later, on first navigation."""
    module = sys.modules.get("hossgaming.pages.settings")
    cls = getattr(module, "SettingsPage", None)
    if cls is None or id(cls) in _wrapped or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            _append(self)
        except Exception:
            pass

    cls.__init__ = __init__  # type: ignore[method-assign]
    _wrapped.add(id(cls))


def _append(page) -> None:
    if id(page) in _attached:
        return
    _attached.add(id(page))
    area = next(iter(page.findChildren(QScrollArea)), None)
    host = area.widget() if area is not None else page
    layout = host.layout()
    if layout is None:
        return
    # the page ends with a stretch; sit above it so the card is not pushed off
    index = layout.count()
    if index and layout.itemAt(index - 1).spacerItem() is not None:
        index -= 1
    layout.insertWidget(index, SyncPanel(page.db, page))


def install() -> None:
    """Hook the main window: by then the settings module is definitely imported."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _wrapped or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            _wrap_settings_class()
            for page in self.findChildren(QWidget):
                if type(page).__name__ == "SettingsPage":
                    _append(page)
        except Exception:
            pass

    cls.__init__ = __init__  # type: ignore[method-assign]
    _wrapped.add(id(cls))
