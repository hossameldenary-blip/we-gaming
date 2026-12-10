# -*- coding: utf-8 -*-
"""موقع الفرع: بيتسأل كل مرة البرنامج يفتح، وبيتبعت للسحابة مع المزامنة.

القيمة بتتحفظ محليًا في sync_config.json، وبتتسجّل في سجل العمليات كعملية
``branch_location`` عشان تطلع مع أول push. التليفون بيلاقيها في pull ويحفظها
على جهازه، فالمكان بيتحدّث عند الكل لما يتغيّر من البرنامج.
"""

from __future__ import annotations

import sys

KIND = "branch_location"
ENTITY = "branch_settings"
MAX_LENGTH = 60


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


def publish_location(db, client, value: str) -> dict:
    """يحفظ الموقع محليًا ويسجّله كعملية مزامنة لو الجهاز متفعّل."""
    from hossgaming import oplog, sync_client

    location = str(value or "").strip()[:MAX_LENGTH]
    config = dict(getattr(client, "config", None) or sync_client.load_config(db))
    config["branch_location"] = location
    sync_client.save_config(config, db)
    if client is not None:
        client.config = config

    if client is None or not client.activated:
        return {"saved": True, "journaled": False}
    branch = str(client.meta("branch_id") or "")
    if not branch:
        return {"saved": True, "journaled": False}

    # سجل العمليات بيحوّل entity_id لرقم، والفرع UUID؛ بنستخدم صفر ونحط
    # معرّف الفرع جوه الـ snapshot عشان التليفون والديسكتوب يقرؤوه.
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


def _ask(window) -> None:
    db = getattr(window, "db", None)
    if db is None:
        return
    client = _client(db)
    current = ""
    if client is not None:
        current = str(client.config.get("branch_location") or "") or client.meta("branch_location")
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
    if not accepted or text.strip() == current.strip():
        return
    try:
        publish_location(db, client, text)
    except Exception as exc:  # noqa: BLE001
        _log(db, "saving branch location failed", exc)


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

            # بعد ما النافذة تظهر، وبالموقع الأخير جاهز للتأكيد أو التعديل.
            QTimer.singleShot(1500, lambda: _ask(self))
        except Exception as exc:  # noqa: BLE001
            _log(getattr(self, "db", None), "could not schedule branch location prompt", exc)

    __init__.__name__ = "__init__"
    __init__._branchloc = True
    cls.__init__ = __init__
