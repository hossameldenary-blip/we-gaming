# -*- coding: utf-8 -*-
"""موقع الفرع: يُسأل مرة واحدة عند أول تشغيل، ويُحفظ محليًا.

القيمة بتتحفظ في sync_config.json (مفتاح ``branch_location``) وعلامة
``branch_location_asked`` حتى لا يُعاد السؤال في كل تشغيل. إعادة الطلب
ممكنة عبر زر «تحديث الموقع».
"""

from __future__ import annotations

import sys

KIND = "branch_location"
ENTITY = "branch_settings"
MAX_LENGTH = 60
ASKED_KEY = "branch_location_asked"


def _log(db, message: str, exc: BaseException | None = None) -> None:
    try:
        from hossgaming import sync_client

        sync_client.log_debug(db, message, exc)
    except Exception:  # noqa: BLE001 — logging must never break startup
        pass


def _client(db):
    try:
        from hossgaming import sync_client
    except Exception as exc:  # noqa: BLE001
        _log(db, "could not import sync client for branch location", exc)
        return None
    client = sync_client.active_client_for(db)
    if client is not None:
        return client
    try:
        return sync_client.SyncClient(db)
    except Exception as exc:  # noqa: BLE001
        _log(db, "could not build sync client for branch location", exc)
        return None


def _wake(client) -> None:
    """يطلب مزامنة فورية من الـ worker بدل ما يفتح اتصال قاعدة بيانات من ثريد تاني."""
    try:
        request = getattr(client, "request_sync", None)
        if callable(request):
            request()
        else:
            client.start()
    except Exception as exc:  # noqa: BLE001
        _log(getattr(client, "db", None), "could not wake sync for branch location", exc)


def _load_config(db, client):
    from hossgaming import sync_client

    if client is not None and getattr(client, "config", None):
        return dict(client.config)
    return dict(sync_client.load_config(db))


def _save_config(db, client, config) -> None:
    from hossgaming import sync_client

    sync_client.save_config(config, db)
    if client is not None:
        client.config = config


def publish_location(db, client, value: str) -> dict:
    """يحفظ الموقع محليًا ويسجّله كعملية مزامنة لو الجهاز متفعّل."""
    from hossgaming import oplog, sync_client

    location = str(value or "").strip()[:MAX_LENGTH]
    config = _load_config(db, client)
    config["branch_location"] = location
    config[ASKED_KEY] = True
    _save_config(db, client, config)

    if client is None or not client.activated:
        return {"saved": True, "journaled": False}
    branch = str(client.meta("branch_id") or "")
    if not branch:
        return {"saved": True, "journaled": False}

    oplog.record_change(
        db,
        kind=KIND,
        entity=ENTITY,
        entity_id=0,
        action="update",
        snapshot={"id": branch, "location": location},
        payload={"location": location},
    )
    _wake(client)
    return {"saved": True, "journaled": True}


def _mark_asked(db, client) -> None:
    config = _load_config(db, client)
    config[ASKED_KEY] = True
    _save_config(db, client, config)


def _saved_value(db, client) -> str:
    config = _load_config(db, client)
    value = str(config.get("branch_location") or "").strip()
    if not value and client is not None:
        value = str(client.meta("branch_location") or "").strip()
    return value


def _asked(db, client) -> bool:
    config = _load_config(db, client)
    return bool(config.get(ASKED_KEY))


def _ask(window, force: bool = False) -> None:
    db = getattr(window, "db", None)
    if db is None:
        return
    client = _client(db)
    current = _saved_value(db, client)

    # لا نسأل إذا كانت القيمة محفوظة أو سُئل من قبل (إلا عند طلب صريح).
    if not force and (current or _asked(db, client)):
        return

    try:
        from PySide6.QtWidgets import QInputDialog, QLineEdit

        text, accepted = QInputDialog.getText(
            window,
            "موقع الفرع",
            "اكتب موقع الفرع (مثال: سوهاج - فرع الجمهورية):\n"
            "القيمة بتتبعت للسحابة وتظهر على التليفون بعد المزامنة.",
            QLineEdit.EchoMode.Normal,
            current,
        )
    except Exception as exc:  # noqa: BLE001 — السؤال مش يوقف البرنامج
        _log(db, "branch location prompt failed", exc)
        return

    # نضع علامة «سُئل» بغض النظر عن النتيجة.
    try:
        _mark_asked(db, client)
    except Exception as exc:  # noqa: BLE001
        _log(db, "could not mark branch location asked", exc)

    if not accepted:
        return
    if text.strip() == current.strip():
        return
    try:
        publish_location(db, client, text)
    except Exception as exc:  # noqa: BLE001
        _log(db, "saving branch location failed", exc)


def request_update(window) -> None:
    """يُستدعى من زر «تحديث الموقع» لإعادة الطلب صراحة."""
    _ask(window, force=True)


def install() -> None:
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module is not None else None
    if cls is None or getattr(cls, "_branchloc_window", False):
        return
    cls._branchloc_window = True

    original_init = getattr(cls, "__init__", None)
    if not callable(original_init):
        return

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            from PySide6.QtCore import QTimer

            # نسأل مرة واحدة فقط (إذا لم تُحفظ قيمة ولم يُسأل من قبل).
            QTimer.singleShot(1500, lambda: _ask(self))
        except Exception as exc:  # noqa: BLE001
            _log(getattr(self, "db", None), "could not schedule branch location prompt", exc)

    __init__.__name__ = "__init__"
    __init__._branchloc = True
    cls.__init__ = __init__
