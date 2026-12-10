"""كود QR جوه كارت الأوضة + شاشة العرض الكبيرة (``hossgaming.qrcard``) — المرحلة ٦.

الكارت المفتوح بيطلع عليه زرار «كود الأوضة» — نفس مكان زرار «تفاصيل» اللي بيبنيه
``hossgaming.roomui``، بنفس أسلوب البرنامج. الزرار بيفتح شاشة فيها الكود كبير،
رقم الأوضة، الفرع، وقت إنشاء الجلسة، حالة التوكن، وعدد الطلبات المعلقة، مع
«اطبع» و«معاينة» و«تحديث». الطباعة نفسها كلها بتتعمل عن طريق
``hossgaming.qrprint`` — مافيش نظام طباعة تاني هنا.

القواعد:
* المفتاح الرئيسي مطفي → الزرار مخفي، لكن النظام نفسه لسه شغال في الخلفية.
* إعداد «إظهار الكود في الكارت» مطفي → الزرار مخفي بس؛ الطباعة التلقائية والطلبات
  ما بيتأثروش.
* الأوضة مقفولة أو الجلسة اتقفلت → مافيش كود بيتعرض ولا بيتطبع (الشاشة بتمنع
  نفسها وتقول «انتهت الجلسة»).
* الزرار ما بيولّدش توكن: بيقرأ الجلسة النشطة للأوضة بس.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime

MODULE_NAME = "qrcard"
BUTTON_TEXT = "كود الأوضة"
BUTTON_TOOLTIP = "الكود بتاع الجلسة الحالية — المسح بيطلب من الموبايل"
OBJECT_NAME = "RoomCardQrCode"
VIEWER_TITLE = "كود الطلب"
SESSION_CACHE_S = 2.0
QR_SIDE = 420
REFRESH_MS = 10_000


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def data():
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            from . import qrdata as module
        except Exception:
            return None
    return module


def flow():
    module = sys.modules.get("hossgaming.qrflow")
    if module is None:
        try:
            from . import qrflow as module
        except Exception:
            return None
    return module


def printing():
    module = sys.modules.get("hossgaming.qrprint")
    if module is None:
        try:
            from . import qrprint as module
        except Exception:
            return None
    return module


def theme():
    module = sys.modules.get("hossgaming.theme")
    if module is None:
        try:
            from . import theme as module
        except Exception:
            return None
    return module


def _info(text: str, title: str = BUTTON_TEXT) -> None:
    module = theme()
    if module is None:
        _log(f"{title}: {text}")
        return
    try:
        module.show_info(None, text, title)
    except Exception as exc:
        _log("info failed:", exc)


def _error(text: str) -> None:
    module = theme()
    if module is None:
        _log("error:", text)
        return
    try:
        module.show_error(None, text, BUTTON_TEXT)
    except Exception as exc:
        _log("error dialog failed:", exc)


def _time_of(value: str) -> str:
    try:
        return datetime.fromisoformat(str(value)).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(value or "")


# --------------------------------------------------------------------------
# قرار الإظهار


_cache: dict[int, tuple[float, object]] = {}


def active_session(db, device_id: int, cache: bool = True):
    """الجلسة النشطة للأوضة — بقراءة القاعدة نفسها، مش بحدس من الواجهة."""
    module = data()
    if module is None or db is None:
        return None
    key = int(device_id)
    if cache:
        hit = _cache.get(key)
        if hit is not None and (time.monotonic() - hit[0]) < SESSION_CACHE_S:
            return hit[1]
    try:
        found = module.current_session(db, key)
    except Exception as exc:
        _log("session lookup failed:", exc)
        found = None
    if found is not None and str(found.get("state")) != module.SESSION_ACTIVE:
        found = None
    if cache:
        _cache[key] = (time.monotonic(), found)
    return found


def forget_cache() -> None:
    """بيستعمله الفحص لما يفتح/يقفل أوضة ويريد الإظهار يتظبط فوراً."""
    _cache.clear()


def card_visible(db, device_id: int) -> bool:
    """هل الزرار يظهر؟ المفتاح + إظهار الكارت + فيه جلسة نشطة."""
    module = data()
    if module is None or db is None:
        return False
    try:
        if not module.qr_enabled(db):
            return False
        if not module.qr_bool(db, "qr_show_in_card"):
            return False
    except Exception as exc:
        _log("settings read failed:", exc)
        return False
    return active_session(db, device_id) is not None


# --------------------------------------------------------------------------
# شاشة الكود الكبيرة


def viewer(parent, db, device_id: int, user=None):
    """شاشة الكود الكبير؛ بتمنع نفسها لو الجلسة اتقفلت وهي مفتوحة."""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
    )

    qr = data()
    prn = printing()
    if qr is None or db is None:
        return None
    module_flow = flow()

    dialog = QDialog(parent)
    dialog.setObjectName("QrCodeViewer")
    dialog.setStyleSheet(prn.dialog_qss() if prn is not None else "")
    dialog.setWindowTitle(f"{VIEWER_TITLE} — #{int(device_id)}")
    dialog.resize(520, 720)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(18, 16, 18, 14)
    layout.setSpacing(8)

    head = QLabel(dialog)
    head.setObjectName("QrViewerHead")
    head.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(head)

    sub = QLabel(dialog)
    sub.setObjectName("QrViewerSub")
    sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
    sub.setWordWrap(True)
    layout.addWidget(sub)

    code = QLabel(dialog)
    code.setObjectName("QrViewerCode")
    code.setAlignment(Qt.AlignmentFlag.AlignCenter)
    code.setMinimumSize(QR_SIDE, QR_SIDE)
    layout.addWidget(code, 1)

    status = QLabel(dialog)
    status.setObjectName("QrViewerStatus")
    status.setAlignment(Qt.AlignmentFlag.AlignCenter)
    status.setWordWrap(True)
    layout.addWidget(status)

    pending = QLabel(dialog)
    pending.setObjectName("QrViewerPending")
    pending.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(pending)

    hint = QLabel(str(getattr(prn, "HELP_LINE", "")) if prn else "", dialog)
    hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
    hint.setWordWrap(True)
    layout.addWidget(hint)

    state = {"session_id": None}

    def print_now(reprint_mode: str = "manual") -> None:
        if state["session_id"] is None:
            _error("مافيش كود للعرض: الأوضة مقفولة أو الجلسة خلصت.")
            return
        if prn is None:
            _error("طباعة الكود مش متاحة.")
            return
        result = prn.print_session(db, int(state["session_id"]), user=user,
                                   mode=reprint_mode, parent=dialog)
        if result["ok"]:
            _info(result["message"])
        else:
            _error(result.get("message") or "الطباعة ما اتعملتش.")
        refresh()

    def preview_now() -> None:
        if state["session_id"] is None or prn is None:
            _error("مافيش كود للعرض: الأوضة مقفولة أو الجلسة خلصت.")
            return
        box = prn.preview_dialog(dialog, db, int(state["session_id"]))
        if box is None:
            return

        def decided():
            if box._qr_will_print():
                print_now("manual")
            box.deleteLater()

        box.finished.connect(decided)

    buttons = QHBoxLayout()
    buttons.setSpacing(8)
    print_btn = QPushButton("اطبع", dialog)
    print_btn.setObjectName("QrViewerPrint")
    print_btn.clicked.connect(lambda _=False: print_now("manual"))
    preview_btn = QPushButton("معاينة قبل الطباعة", dialog)
    preview_btn.setObjectName("QrViewerPreview")
    preview_btn.clicked.connect(lambda _=False: preview_now())
    reload_btn = QPushButton("تحديث", dialog)
    reload_btn.setObjectName("QrViewerReload")
    reload_btn.clicked.connect(lambda _=False: refresh())
    close_btn = QPushButton("إغلاق", dialog)
    close_btn.setObjectName("QrViewerClose")
    close_btn.clicked.connect(dialog.reject)
    for one_btn in (print_btn, preview_btn, reload_btn, close_btn):
        buttons.addWidget(one_btn, 1)
    layout.addLayout(buttons)

    def refresh() -> None:
        session = active_session(db, device_id, cache=False)
        state["session_id"] = None if session is None else int(session["id"])
        room = str(qr.device_name(db, int(device_id)))
        branch = ""
        if module_flow is not None:
            try:
                branch = module_flow.branch_name(db)
            except Exception:
                branch = ""
        head.setText(f"WE GAMING — {room}")
        if session is None:
            # جلسة اتقفلت: مافيش كود بيتعرض تاني إطلاقاً.
            code.setPixmap(QPixmap())
            code.setText("انتهت الجلسة\nافتح الأوضة من جديد وهيولد كود جديد.")
            sub.setText("")
            status.setText("مافيش كود شغّال على الأوضة دي دلوقتي.")
            pending.setText("")
            for btn in (print_btn, preview_btn):
                btn.setEnabled(False)
            return
        for btn in (print_btn, preview_btn):
            btn.setEnabled(True)
        url = str(session["url"])
        try:
            if prn is not None:
                code.setPixmap(prn.qr_pixmap(url, QR_SIDE))
            else:
                raise RuntimeError("qrprint مش متاحة")
            code.setText("")
        except Exception as exc:
            _log("pixmap failed:", exc)
            code.setPixmap(QPixmap())
            code.setText(f"تعذّر رسم الكود: {exc}")
        sub.setText(f"جلسة #{int(session['id'])} — "
                    f"{('فرع: ' + branch + ' — ') if branch else ''}"
                    f"بدأت {_time_of(session['created_at'])}")
        status.setText("الكود شغّال للجلسة دي بس؛ قفل الأوضة بيبطّلنه نهائياً.")
        count = 0
        if module_flow is not None:
            try:
                count = len(module_flow.pending_orders(db, int(device_id)))
            except Exception as exc:
                _log("pending failed:", exc)
        pending.setText(f"طلبات معلقة: {count}" if count else "")

    dialog.refresh = refresh
    dialog._qr_session_id = lambda: state["session_id"]
    refresh()

    timer = QTimer(dialog)
    timer.setInterval(REFRESH_MS)
    timer.timeout.connect(refresh)
    timer.start()
    dialog.show()
    return dialog


def open_viewer(parent, db, device_id: int, user=None) -> "object":
    """بيستدعيه الكارت؛ بيرجع None لو مافيش جلسة (الأوضة مقفولة)."""
    session = active_session(db, device_id, cache=False)
    if session is None:
        _error("الأوضة دي مقفولة: مافيش كود للعرض. افتحها وهيحصلها كود جديد.")
        return None
    return viewer(parent, db, int(device_id), user=user)


# --------------------------------------------------------------------------
# الزرار جوه الكارت


def _button_box(card):
    """نفس السطر اللي فيه «تفاصيل» و«طلب +» (شغله roomui)."""
    from PySide6.QtWidgets import QPushButton

    outer = card.layout()
    if outer is None:
        return None
    for index in range(outer.count()):
        box = outer.itemAt(index).layout()
        if box is None:
            continue
        for position in range(box.count()):
            widget = box.itemAt(position).widget()
            if isinstance(widget, QPushButton):
                return box
    return None


def _make_button(card, box):
    from PySide6.QtWidgets import QPushButton

    button = card.findChild(QPushButton, OBJECT_NAME)
    if button is not None:
        return button
    button = QPushButton(BUTTON_TEXT, card)
    button.setObjectName(OBJECT_NAME)
    button.setProperty("kind", "ghost")
    button.setToolTip(BUTTON_TOOLTIP)
    button.clicked.connect(lambda _=False, target=card: open_viewer(
        target, getattr(target, "db", None), int(target.device_id),
        user=getattr(target, "user", None)))
    if box.count() and box.itemAt(box.count() - 1).spacerItem() is not None:
        box.insertWidget(box.count() - 1, button)
    else:
        box.addWidget(button)
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QSizePolicy

    button.setMinimumHeight(26)
    button.setMaximumHeight(30)
    button.setIconSize(QSize(14, 14))
    button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    button.setVisible(False)            # sync_card هيقرر يظهره ولا لأ
    return button


def sync_card(card) -> bool:
    """يضيف/يخفي زرار الكود حسب المفتاح وحالة الجلسة — آمن على كل refresh."""
    from PySide6.QtWidgets import QPushButton

    qr = data()
    db = getattr(card, "db", None)
    device_id = int(getattr(card, "device_id", 0) or 0)
    if qr is None or db is None or device_id <= 0:
        return False
    box = _button_box(card)
    if box is None:
        return False
    button = card.findChild(QPushButton, OBJECT_NAME)
    try:
        enabled_master = bool(qr.qr_enabled(db))
        show = card_visible(db, device_id)
    except Exception as exc:
        _log("sync failed:", exc)
        return False
    if button is None:
        if not enabled_master:
            return False                 # المفتاح مطفي: مافيش واجهات QR خالص
        button = _make_button(card, box)
    if button is None:
        return False
    # isHidden() هو الحالة اللي إحنا قررناها فعلاً؛ isVisible() بتdepend على
    # الكارت نفسه (والكارت بيتبني/بيتخفي وقت التحديث) فبتدي False كاذبة.
    if button.isHidden() == show:
        button.setVisible(show)
    if show:
        session = active_session(db, device_id)
        button.setToolTip(f"{BUTTON_TOOLTIP} — جلسة #{int(session['id'])}"
                          if session else BUTTON_TOOLTIP)
    return True


# --------------------------------------------------------------------------
# اللف على كارت البرنامج


def _wrap_card(card_class) -> None:
    original = card_class.refresh

    def refresh(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        try:
            sync_card(self)
        except Exception as exc:
            _log("refresh hook failed:", exc)
        return result

    refresh.__qrcard__ = True
    card_class.refresh = refresh


def install() -> int:
    """يربط الزرار بكارتات الأوض. آمن لو اتنادى أكتر من مرة."""
    try:
        sessions = sys.modules.get("hossgaming.pages.sessions")
    except Exception:
        sessions = None
    card_class = getattr(sessions, "DeviceCard", None) if sessions else None
    if card_class is None:
        _defer()
        return 0
    if getattr(card_class, "_qrcard_patched", False):
        return 1
    _wrap_card(card_class)
    card_class._qrcard_patched = True
    _log("installed")
    return 1


def sync_page(page) -> int:
    """ينفع للفحص يحدّث كارتات شاشة موجودة بعد تغيير الإعدادات."""
    done = 0
    for card in list(getattr(page, "cards", []) or []):
        if sync_card(card):
            done += 1
    return done


def _defer() -> None:
    """``pages.sessions`` بيبان بعد استيراد ``main_window`` بس."""
    try:
        from PySide6.QtCore import QTimer
    except Exception:
        return
    attempts = {"n": 0}

    def retry():
        attempts["n"] += 1
        if install() or attempts["n"] >= 40:
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
