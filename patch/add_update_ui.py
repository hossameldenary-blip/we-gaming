"""Add the startup update-check + update bar to premium_new.py.

Run:  py patch/add_update_ui.py
"""

from pathlib import Path

PATH = Path(__file__).with_name("premium_new.py")
source = PATH.read_text(encoding="utf-8")

# 1) Standard-library imports used by the updater.
old_imports = "import json\nimport sqlite3\nimport sys\n"
new_imports = (
    "import json\n"
    "import os\n"
    "import shutil\n"
    "import sqlite3\n"
    "import subprocess\n"
    "import sys\n"
    "import tempfile\n"
    "import threading\n"
    "import urllib.request\n"
)
assert old_imports in source, "import block not found"
source = source.replace(old_imports, new_imports, 1)

# 2) WhatsNew dialog follows the live version instead of a stale literal.
old_title = '        self.setWindowTitle("ما الجديد في WE Gaming 2.5.7 beta")'
new_title = '        self.setWindowTitle(f"ما الجديد في WE Gaming {VERSION}")'
assert old_title in source, "whats-new title not found"
source = source.replace(old_title, new_title, 1)

old_heading = '        title = QLabel("WE Gaming · تحديث 2.5.7 beta")'
new_heading = '        title = QLabel(f"WE Gaming · تحديث {VERSION}")'
assert old_heading in source, "whats-new heading not found"
source = source.replace(old_heading, new_heading, 1)

old_body_start = '            "إصدار 2.5.7 beta\\n"\n            "\\n"\n'
new_body_start = (
    '            f"إصدار {VERSION}\\n"\n'
    '            "\\n"\n'
    '            "• فحص تحديث تلقائي عند التشغيل: البرنامج بيقرأ آخر إصدار من السيرفر، ولو فيه جديد بيظهر شريط «فيه تحديث جديد» مع زرار تحديث بينزّل المثبت ويثبته فوق القديم من غير ما يلمس بياناتك.\\n"\n'
    '            "• إصلاحات المثبت: مسارات التثبيت والتشغيل بقت مضمونة، والتحديث بيحافظ على قاعدة البيانات والإعدادات في AppData.\\n"\n'
    '            "\\n"\n'
    '            "إصدار 2.5.7 beta\\n"\n'
    '            "\\n"\n'
)
assert old_body_start in source, "whats-new body start not found"
source = source.replace(old_body_start, new_body_start, 1)

# 3) Updater helpers, inserted just before _attach_main_window.
UPDATER = r'''
UPDATE_POLL_MS = 400


def _version_tuple(value: str) -> tuple:
    parts = []
    for chunk in str(value).strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _version_is_newer(candidate: str, current: str) -> bool:
    return _version_tuple(candidate) > _version_tuple(current)


def _update_manifest_url() -> str:
    override = os.environ.get("WE_GAMING_UPDATE_URL", "").strip()
    return override or UPDATE_MANIFEST_URL


def _fetch_update_manifest(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"Cache-Control": "no-cache", "User-Agent": "WE-Gaming-Desktop"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        payload = response.read(65536)
    data = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("invalid update manifest")
    return data


def _resolve_update_url(manifest: dict, manifest_url: str) -> str:
    url = str(manifest.get("url") or "").strip()
    base = manifest_url.rsplit("/", 1)[0] + "/"
    if not url:
        version = str(manifest.get("version") or "").strip() or "update"
        url = base + f"WE-Gaming-Setup-{version}.exe"
    if not url.lower().startswith(("http://", "https://")):
        url = base + url.lstrip("/")
    return url


def _install_update_bar(main) -> None:
    if getattr(main, "_update_bar", None) is not None:
        return
    anchor = main.findChild(QFrame, "TopBar")
    parent = anchor.parentWidget() if anchor is not None else (main.centralWidget() or main)
    layout = parent.layout() if parent is not None else None
    if layout is None:
        layout = main.layout()
    if layout is None:
        return

    bar = QFrame(parent)
    bar.setObjectName("UpdateBar")
    bar.setVisible(False)
    bar.setStyleSheet(
        "QFrame#UpdateBar { background-color: #16283a; border: 1px solid #2F80ED;"
        " border-radius: 10px; }"
        "QFrame#UpdateBar QLabel { color: #EAF2FF; background: transparent; }"
        "QLabel#UpdateBarTitle { font-weight: 700; }"
        "QLabel#UpdateBarHint { color: #9FC2E8; }"
        "QPushButton#UpdateBarAction { background-color: #2F80ED; color: #FFFFFF;"
        " border: none; border-radius: 7px; padding: 6px 18px; font-weight: 700; }"
        "QPushButton#UpdateBarAction:hover { background-color: #4C95F5; }"
        "QPushButton#UpdateBarAction:pressed { background-color: #1F6FD8; }"
        "QPushButton#UpdateBarAction:disabled { background-color: #2A4B6E;"
        " color: #B9CDE4; }"
        "QPushButton#UpdateBarClose { background: transparent; color: #9FC2E8;"
        " border: none; font-size: 16px; padding: 2px 8px; }"
        "QPushButton#UpdateBarClose:hover { color: #FFFFFF; }"
    )

    row = QHBoxLayout(bar)
    row.setContentsMargins(14, 8, 10, 8)
    row.setSpacing(10)

    title = QLabel("فيه تحديث جديد")
    title.setObjectName("UpdateBarTitle")
    hint = QLabel("")
    hint.setObjectName("UpdateBarHint")
    action = QPushButton("تحديث")
    action.setObjectName("UpdateBarAction")
    action.setCursor(Qt.CursorShape.PointingHandCursor)
    close = QPushButton("×")
    close.setObjectName("UpdateBarClose")
    close.setCursor(Qt.CursorShape.PointingHandCursor)
    close.setToolTip("إخفاء التنبيه")

    row.addWidget(title)
    row.addWidget(hint, 1)
    row.addWidget(action)
    row.addWidget(close)

    index = 0
    if anchor is not None:
        try:
            index = max(0, layout.indexOf(anchor))
        except Exception:
            index = 0
    layout.insertWidget(index, bar)

    state = {
        "manifest": None,
        "manifest_url": _update_manifest_url(),
        "done": False,
        "checking": False,
        "busy": False,
        "error": "",
        "installer": "",
    }
    main._update_bar = bar
    main._update_state = state
    main._update_labels = {"title": title, "hint": hint, "action": action}
    action.clicked.connect(lambda: _begin_update(main))
    close.clicked.connect(bar.hide)

    timer = QTimer(main)
    timer.setInterval(UPDATE_POLL_MS)
    timer.timeout.connect(lambda: _poll_update_state(main))
    timer.start()
    main._update_timer = timer
    QTimer.singleShot(1500, lambda: _check_for_updates(main))


def _check_for_updates(main) -> None:
    state = getattr(main, "_update_state", None)
    if state is None or state.get("checking"):
        return
    state["checking"] = True
    state["done"] = False
    state["error"] = ""
    url = state.get("manifest_url") or UPDATE_MANIFEST_URL

    def worker():
        try:
            state["manifest"] = _fetch_update_manifest(url)
        except Exception as exc:
            state["error"] = str(exc)
        finally:
            state["checking"] = False
            state["done"] = True

    threading.Thread(target=worker, name="we-gaming-update-check", daemon=True).start()


def _poll_update_state(main) -> None:
    state = getattr(main, "_update_state", None)
    bar = getattr(main, "_update_bar", None)
    labels = getattr(main, "_update_labels", None)
    if state is None or bar is None or labels is None:
        return

    if state.get("busy"):
        if not state.get("done"):
            return
        if state.get("error"):
            state["busy"] = False
            state["done"] = False
            labels["action"].setEnabled(True)
            labels["action"].setText("إعادة المحاولة")
            labels["hint"].setText("تعذر تنزيل التحديث: " + state["error"])
            bar.show()
            return
        installer = state.get("installer") or ""
        state["busy"] = False
        state["done"] = False
        if installer:
            labels["hint"].setText("تم التنزيل — جاري تثبيت التحديث...")
            labels["action"].setEnabled(False)
            bar.show()
            _launch_update_installer(main, installer)
        return

    if not state.get("done"):
        return
    state["done"] = False
    if state.get("error"):
        bar.setToolTip("تعذر فحص التحديث: " + state["error"])
        return

    manifest = state.get("manifest") or {}
    remote = str(manifest.get("version") or "").strip()
    if not remote or not _version_is_newer(remote, VERSION):
        return
    labels["title"].setText("فيه تحديث جديد")
    labels["hint"].setText(f"النسخة {remote} جاهزة — النسخة الحالية {VERSION}")
    labels["action"].setText("تحديث")
    labels["action"].setEnabled(True)
    bar.show()


def _begin_update(main) -> None:
    state = getattr(main, "_update_state", None)
    labels = getattr(main, "_update_labels", None)
    bar = getattr(main, "_update_bar", None)
    if state is None or labels is None or bar is None or state.get("busy"):
        return
    manifest = state.get("manifest") or {}
    url = _resolve_update_url(manifest, state.get("manifest_url") or UPDATE_MANIFEST_URL)
    version = str(manifest.get("version") or "update").strip()
    safe = "".join(ch for ch in version if ch.isalnum() or ch in ".-_") or "update"
    target = Path(tempfile.gettempdir()) / f"WE-Gaming-Setup-{safe}.exe"

    state["busy"] = True
    state["done"] = False
    state["error"] = ""
    state["installer"] = ""
    labels["hint"].setText("جاري تنزيل التحديث...")
    labels["action"].setEnabled(False)
    bar.show()

    def worker():
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "WE-Gaming-Desktop"})
            with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as handle:
                shutil.copyfileobj(response, handle, 1024 * 256)
            with open(target, "rb") as check:
                signature = check.read(2)
            if target.stat().st_size < 1024 or signature != b"MZ":
                raise ValueError("الملف الذي تم تنزيله ليس مثبتًا صالحًا")
            state["installer"] = str(target)
        except Exception as exc:
            state["error"] = str(exc)
            try:
                target.unlink(missing_ok=True)
            except Exception:
                pass
        finally:
            state["done"] = True

    threading.Thread(target=worker, name="we-gaming-update-download", daemon=True).start()


def _launch_update_installer(main, installer: str) -> None:
    try:
        subprocess.Popen(
            [installer, "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS"],
            cwd=str(Path(installer).parent),
            close_fds=True,
        )
    except Exception as exc:
        labels = getattr(main, "_update_labels", None)
        if labels is not None:
            labels["hint"].setText("تعذر تشغيل المثبت: " + str(exc))
            labels["action"].setEnabled(True)
        return

    def quit_for_update():
        try:
            main.close()
        finally:
            app = QApplication.instance()
            if app is not None:
                app.exit(0)

    QTimer.singleShot(1200, quit_for_update)


'''

anchor = "def _attach_main_window(main) -> None:"
assert anchor in source, "_attach_main_window not found"
source = source.replace(anchor, UPDATER + anchor, 1)

# 4) Hook the bar into the main window attach path.
old_hook = "    _style_button_roles(main)\n    _attach_dashboard(main)\n"
new_hook = "    _style_button_roles(main)\n    _attach_dashboard(main)\n    _install_update_bar(main)\n"
assert old_hook in source, "attach hook not found"
source = source.replace(old_hook, new_hook, 1)

PATH.write_text(source, encoding="utf-8")
print("updated", PATH, "bytes", PATH.stat().st_size)
