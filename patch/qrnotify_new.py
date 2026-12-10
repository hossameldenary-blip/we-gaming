"""إشعارات نظام الطلب بالكود (``hossgaming.qrnotify``) — المرحلة ٨.

الطبقة دي هي المستهلك الوحيد لخمسة مفاتيح كانت بتتحفظ في ``app_settings`` من
غير ما حد يقراها: ``qr_sound_enabled``، ``qr_sound_name``، ``qr_desktop_alerts``،
``qr_order_alerts``، ``qr_print_alerts``. كل مفتاح هنا بيحوّل لسلوك فعلي:

* **الصوت**: بيستخدم ``hossgaming.sounds.UiSoundManager`` المركّب على
  ``QApplication`` (نفس ملفات البرنامج، مافيش asset جديد). اسم الصوت لازم يكون
  من ``SOUND_NAMES`` وإلا بيرجع لـ``order``.
* **التنبيه على الشاشة**: بيستخدم ``premium._toast`` (نفس البالونة اللي
  البرنامج بيظهرها)، مش ``show_info`` — عشان إشعار كل طلب ما يسرقش التركيز
  بـ dialog مقفول. مافيش tray icon في البرنامج أصلاً، فالتوست هو سطح المكتب
  بتاعه.

القواعد:
* المفتاح الرئيسي ``qr_enabled`` مقفول → مافيش إشعار خالص.
* الحدث بيتلمس مرة واحدة بس (نفس رقم الطلب ما يتكررش).
* لو مافيش صوت أو مافيش توست متاح، الإشعار بيرجع بسبب واضح بدل ما يكذب.
* كل إشعار بيتسجل في ``notify.history`` (آخر ٥٠) للفحص ولل الموظف.
"""

from __future__ import annotations

import sys
from collections import deque

from PySide6.QtCore import QObject

MODULE_NAME = "qrnotify"
DEFAULT_SOUND = "order"
ORDER_KIND = "order"
POSTED_KIND = "posted"
PRINT_KIND = "print"
HISTORY_LIMIT = 50

#: أي إشعار بيحتاج المفتاح الرئيسي + مفتاح نوعه + مفتاح السطح (صوت/توست).
KIND_KEYS = {
    ORDER_KIND: "qr_order_alerts",
    POSTED_KIND: "qr_order_alerts",
    PRINT_KIND: "qr_print_alerts",
}
TOAST_STYLE = {ORDER_KIND: "info", POSTED_KIND: "success", PRINT_KIND: "error"}


def _log(*parts) -> None:
    print("[qrnotify]", *parts)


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


def flow():
    return _module("hossgaming.qrflow", "qrflow")


def premium():
    return _module("hossgaming.premium", "premium")


def sounds():
    return _module("hossgaming.sounds", "sounds")


def orders():
    return _module("hossgaming.qrorders", "qrorders")


def _setting(db, key: str) -> str:
    module = data()
    if module is None or db is None:
        return ""
    try:
        return str(module.qr_setting(db, key))
    except Exception as exc:
        _log("setting read failed:", key, exc)
        return ""


def _truthy(db, key: str) -> bool:
    module = data()
    if module is None or db is None:
        return False
    try:
        return bool(module.qr_bool(db, key))
    except Exception as exc:
        _log("flag read failed:", key, exc)
        return False


def system_enabled(db) -> bool:
    module = data()
    if module is None or db is None:
        return False
    try:
        return bool(module.qr_enabled(db))
    except Exception as exc:
        _log("master read failed:", exc)
        return False


def sound_names() -> tuple[str, ...]:
    module = sounds()
    names = getattr(module, "SOUND_NAMES", ()) if module is not None else ()
    return tuple(str(name) for name in names) or (DEFAULT_SOUND,)


def sound_options() -> list[tuple[str, str]]:
    """(نص معروض، قيمة) لنفس أصوات البرنامج — بتستعملها شاشة الإعدادات."""
    return [(name, name) for name in sound_names()]


def sound_for(db) -> str:
    """اسم الصوت المحفوظ، مقيّد بقائمة البرنامج."""
    wanted = _setting(db, "qr_sound_name").strip()
    allowed = sound_names()
    if wanted in allowed:
        return wanted
    return DEFAULT_SOUND if DEFAULT_SOUND in allowed else allowed[0]


def settings(db) -> dict[str, bool]:
    """الحالة الحية لكل مفاتيح الإشعارات — بتستعملها شاشة الإعدادات والفحص."""
    return {
        "master": system_enabled(db),
        "sound": _truthy(db, "qr_sound_enabled"),
        "desktop": _truthy(db, "qr_desktop_alerts"),
        "orders": _truthy(db, "qr_order_alerts"),
        "prints": _truthy(db, "qr_print_alerts"),
        "sound_name": sound_for(db),
    }


# --------------------------------------------------------------------------
# القنوات


def sound_manager():
    """``UiSoundManager`` بتاع البرنامج، لو البوت بتاع ``main_window`` ركّبه."""
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
    except Exception:
        return None
    if app is None:
        return None
    try:
        manager = app.property("uiSoundManager")
    except Exception as exc:
        _log("sound manager lookup failed:", exc)
        return None
    return manager if hasattr(manager, "play") else None


def play_sound(db, name: str = "") -> str:
    """يلعب الصوت. بيرجع سبب منع التشغيل، أو "" لو اتشغّل فعلاً."""
    if not _truthy(db, "qr_sound_enabled"):
        return "sound_off"
    manager = sound_manager()
    if manager is None:
        return "no_manager"
    try:
        if not bool(getattr(manager, "enabled", True)):
            return "manager_muted"
        manager.play(name or sound_for(db))
    except Exception as exc:
        _log("play failed:", exc)
        return "play_failed"
    return ""


def _window(preferred=None):
    if preferred is not None:
        return preferred
    module = premium()
    found = getattr(module, "_active_window", None) if module else None
    if found is not None:
        return found
    try:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        active = app.activeWindow() if app is not None else None
    except Exception:
        active = None
    if active is not None:
        return active
    window = _notifier.window if _notifier is not None else None
    return window


def show_desktop(db, kind: str, title: str, message: str, parent=None) -> str:
    """يطلع التوست بتاع البرنامج. بيرجع سبب المنع، أو "" لو بان."""
    if not _truthy(db, "qr_desktop_alerts"):
        return "desktop_off"
    if not _truthy(db, KIND_KEYS.get(kind, "")):
        return "kind_off"
    target = _window(parent)
    module = premium()
    toast = getattr(module, "_toast", None) if module is not None else None
    if target is None or not callable(toast):
        return "no_toast"
    try:
        toast(target, title, message, TOAST_STYLE.get(kind, "info"))
    except Exception as exc:
        _log("toast failed:", exc)
        return "toast_failed"
    return ""


# --------------------------------------------------------------------------
# نصوص الإشعارات


def _room_name(db, device_id) -> str:
    module = data()
    if module is None or db is None or device_id is None:
        return ""
    try:
        row = db._conn.execute(
            "SELECT name FROM devices WHERE id = ?", (int(device_id),)).fetchone()
    except Exception as exc:
        _log("room lookup failed:", exc)
        return ""
    return str(row[0]) if row is not None else ""


def _money(value) -> str:
    try:
        return f"{round(float(value or 0.0), 2):.2f}"
    except (TypeError, ValueError):
        return "0.00"


def order_message(db, payload: dict) -> tuple[str, str]:
    order_id = int(payload.get("order_id") or 0)
    room = _room_name(db, payload.get("device_id")) or "أوضة"
    count = int(payload.get("lines") or 0)
    total = _money(payload.get("total"))
    where = f"الأوضة {room}" if room else "طلب"
    items = f" ({count} صنف)" if count else ""
    return (f"طلب جديد بالكود — {where}",
            f"طلب #{order_id}{items} بإجمالي {total} ج.م وصل من الموبايل.")


def posted_message(db, payload: dict) -> tuple[str, str]:
    order_id = int(payload.get("order_id") or 0)
    status = str(payload.get("status") or "")
    module = orders()
    label = status
    if module is not None:
        try:
            names, _ = module._labels()
            label = str(names.get(status, status) or status)
        except Exception as exc:
            _log("status label failed:", exc)
    return (f"تحديث طلب #{order_id}",
            f"حالة الطلب #{order_id} بقت: {label}.")


def print_message(db, payload: dict) -> tuple[str, str]:
    error = str(payload.get("error") or "الطباعة ما تمتش")
    room = _room_name(db, payload.get("device_id"))
    where = f" — الأوضة {room}" if room else ""
    return (f"الكود ما اطبعش{where}",
            f"فشلت طباعة كود الطلب{where}: {error}")


# --------------------------------------------------------------------------
# المنسّق


class Notifier(QObject):
    """بيسمع إشارات ``qrflow`` وبيحوّلها لصوت + تنبيه على الشاشة."""

    def __init__(self) -> None:
        super().__init__()
        self.db = None
        self.window = None
        self.history: deque[dict] = deque(maxlen=HISTORY_LIMIT)
        self._seen: dict[str, set[int]] = {ORDER_KIND: set(), POSTED_KIND: set(),
                                           PRINT_KIND: set()}
        self._bound = False

    # -- ربط -----------------------------------------------------------------

    def bind_db(self, db) -> None:
        self.db = db

    def bind_window(self, window) -> None:
        self.window = window

    def bind_hooks(self) -> bool:
        module = flow()
        if module is None or self._bound:
            return self._bound
        hooks = module.hooks()
        try:
            hooks.order_arrived.connect(self.on_order)
            hooks.order_posted.connect(self.on_posted)
            hooks.print_failed.connect(self.on_print_failed)
        except Exception as exc:
            _log("hook bind failed:", exc)
            return False
        self._bound = True
        return True

    def forget(self, kind: str = "") -> None:
        kinds = [kind] if kind else list(self._seen)
        for item in kinds:
            self._seen[item] = set()

    # -- القرار --------------------------------------------------------------

    def notify(self, kind: str, payload: dict, db=None) -> dict:
        """مصدر الحقيقة الوحيد للإشعار: مفتاح الرئيسي + نوع + سطح."""
        connection = db if db is not None else self.db
        result = {"kind": kind, "title": "", "message": "", "sound": "",
                  "desktop": "", "suppressed": "", "played": False,
                  "shown": False}
        if kind not in KIND_KEYS:
            result["suppressed"] = "unknown_kind"
            return result
        if not system_enabled(connection):
            result["suppressed"] = "system_off"
            return result
        if not _truthy(connection, KIND_KEYS[kind]):
            result["suppressed"] = "kind_off"
            return result
        marker = int(payload.get("order_id") or payload.get("job_id") or 0)
        if marker and marker in self._seen[kind]:
            result["suppressed"] = "duplicate"
            return result
        if marker:
            self._seen[kind].add(marker)

        builders = {ORDER_KIND: order_message, POSTED_KIND: posted_message,
                    PRINT_KIND: print_message}
        title, message = builders[kind](connection, payload)
        result["title"], result["message"] = title, message
        result["sound"] = play_sound(connection, sound_for(connection)
                                     if kind != PRINT_KIND else "error")
        result["played"] = not result["sound"]
        result["desktop"] = show_desktop(connection, kind, title, message)
        result["shown"] = not result["desktop"]
        self.history.append(dict(result))
        return result

    # -- الإشارات ------------------------------------------------------------

    def on_order(self, payload: dict) -> dict:
        return self.notify(ORDER_KIND, dict(payload or {}))

    def on_posted(self, payload: dict) -> dict:
        return self.notify(POSTED_KIND, dict(payload or {}))

    def on_print_failed(self, payload: dict) -> dict:
        return self.notify(PRINT_KIND, dict(payload or {}))

    # -- للفحص ---------------------------------------------------------------

    def last(self) -> dict:
        return self.history[-1] if self.history else {}

    def clear(self) -> None:
        self.history.clear()


_notifier: Notifier | None = None


def notifier() -> Notifier:
    global _notifier
    if _notifier is None:
        _notifier = Notifier()
    return _notifier


def notify(kind: str, payload: dict, db=None) -> dict:
    """نقطة الدخول اللي بتستدعاها الطبقات التانية (طلبات/طباعة)."""
    return notifier().notify(kind, payload, db=db)


def history() -> list[dict]:
    return list(notifier().history)


# --------------------------------------------------------------------------
# التركيب


def _patch_main_window() -> int:
    """يربط المنسّق بأول شاشة رئيسية (قاعدة + نافذة للتوست)."""
    module = _module("hossgaming.main_window", "main_window")
    cls = getattr(module, "MainWindow", None) if module is not None else None
    if cls is None or getattr(cls, "_qrnotify", False):
        return 0
    original = cls.__init__

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            self._qrnotify_bound = bind(self.db, self)
        except Exception as exc:
            _log("main window bind failed:", exc)

    __init__.__qrnotify__ = True
    __init__.__name__ = original.__name__
    __init__.__qualname__ = getattr(original, "__qualname__", "MainWindow.__init__")
    cls.__init__ = __init__  # type: ignore[method-assign]
    cls._qrnotify = True
    return 1


def bind(db=None, window=None) -> int:
    """يربط المنسّق بالقاعدة والنافذة ويتركّب على إشارات ``qrflow``."""
    done = 0
    target = notifier()
    if db is not None:
        target.bind_db(db)
        done += 1
    if window is not None:
        target.bind_window(window)
        done += 1
    if target.db is None:
        module = _module("hossgaming.db", "db")
        for name in ("_active_db", "active_db", "DEFAULT_DB"):
            found = getattr(module, name, None) if module is not None else None
            if found is not None and hasattr(found, "_conn"):
                target.bind_db(found)
                done += 1
                break
    if target.bind_hooks():
        done += 1
    return done


def install(db=None, window=None) -> int:
    """يركّب الإشعارات. آمن لو اتنادى أكتر من مرة."""
    if flow() is None:
        _log("qrflow missing — retries after the main window opens")
    done = _patch_main_window()
    bound = bind(db, window)
    if bound:
        done += 1
    _log("installed")
    return done


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
