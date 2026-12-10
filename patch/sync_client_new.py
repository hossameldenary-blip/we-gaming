# -*- coding: utf-8 -*-
"""عميل المزامنة: بياخد سجل العمليات من الديسكتوب ويبعته للسحابة.

الفكرة كلها في سطر واحد: الديسكتوب بيكتب محليًا الأول (وميستناش نت)،
والمزامنة بتحاول تبعته بعد كده. لو النت قطع، الشغل بيكمل عادي والعمليات
بتفضل مستنية في الطابور لحد ما النت يرجع.

الطابور = سجل العمليات نفسه (op_intents) اللي حالته `applied` ولسه مش
`synced`. مفيش جدول تاني للطابور، ومفيش نسخة تانية من الحقيقة.

الاستخدام من الكود:

    from hossgaming import sync_client

    client = sync_client.SyncClient(db)
    client.activate()          # مرة واحدة، بكود التفعيل اللي في الإعدادات
    client.run_once()          # محاولة مزامنة واحدة، مبتعملش raise أبدًا
    client.start()             # مزامنة تلقائية كل فترة
    client.stop()

ومن غير واجهة:

    python -m hossgaming.sync_client --db path/to/app.db --status
    python -m hossgaming.sync_client --db path/to/app.db --activate WEMB-2026-OWNER
    python -m hossgaming.sync_client --db path/to/app.db --push
"""
from __future__ import annotations

import json
import os
import platform
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta

try:  # الموديول بيتحط جنب باقي الموديولات، فالاستيراد العادي هو الأصل
    from hossgaming import oplog
except Exception:  # noqa: BLE001 — في الفحوصات بنحمّله من sys.modules
    oplog = sys.modules.get("hossgaming.oplog")


def _load_oplog():
    """بيجيب موديول السجل، ولو الاستيراد العادي فشل بيدوّر جنبه في نفس الفولدر."""
    global oplog
    if oplog is not None:
        return oplog
    try:
        from hossgaming import oplog as module  # noqa: PLC0415
        oplog = module
        return oplog
    except Exception:  # noqa: BLE001
        pass
    import importlib.util  # noqa: PLC0415

    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("oplog_new.py", "oplog.py"):
        path = os.path.join(here, name)
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("hossgaming.oplog", path)
            module = importlib.util.module_from_spec(spec)
            sys.modules["hossgaming.oplog"] = module
            spec.loader.exec_module(module)
            oplog = module
            return oplog
    return None

CONFIG_FILENAME = "sync_config.json"
PLACEHOLDER_URL = "https://YOUR-PROJECT-REF.supabase.co"
PLACEHOLDER_KEY = "sb_publishable_REPLACE_ME"
PLACEHOLDER_CODE = "ضع-كود-التفعيل-هنا"

DEFAULT_CONFIG = {
    "enabled": False,
    "project_url": PLACEHOLDER_URL,
    "publishable_key": PLACEHOLDER_KEY,
    "activation_code": PLACEHOLDER_CODE,
    "device_label": "",
    "interval_seconds": 120,
    "timeout_seconds": 10,
    "batch_size": 100,
}

SECRET_PREFIXES = ("sb_secret_", "service_role")
META_TABLE = "sync_meta"


class SyncError(Exception):
    """خطأ مفهوم للمستخدم، بالعربي."""


class NotConfigured(SyncError):
    pass


class AuthError(SyncError):
    pass


def _log(*parts) -> None:
    print("[sync]", *parts)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _loads(text, default=None):
    if not text:
        return default
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return default


def _iso_with_offset(value):
    """وقت الديسكتوب من غير منطقة زمنية: بنحط عليه فرق التوقيت بتاع الجهاز."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value))
    except Exception:  # noqa: BLE001
        return None
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.isoformat(timespec="seconds")


def is_placeholder(value) -> bool:
    text = str(value or "").strip()
    return (not text) or text in (PLACEHOLDER_URL, PLACEHOLDER_KEY, PLACEHOLDER_CODE) \
        or "YOUR-PROJECT" in text or "REPLACE_ME" in text or "ضع-كود" in text


# --------------------------------------------------------------------------- #
# الإعدادات: ملف JSON جنب قاعدة البيانات
# --------------------------------------------------------------------------- #


def _db_dir(db=None) -> str:
    for attribute in ("path", "db_path", "file", "filename"):
        value = getattr(db, attribute, None)
        if value:
            return os.path.dirname(os.path.abspath(str(value)))
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.getcwd())


def config_path(db=None) -> str:
    return os.path.join(_db_dir(db), CONFIG_FILENAME)


def load_config(db=None, path: str | None = None) -> dict:
    target = path or config_path(db)
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(target):
        raw = _loads(open(target, encoding="utf-8").read(), {}) or {}
        if isinstance(raw, dict):
            config.update({key: raw[key] for key in raw if key in DEFAULT_CONFIG})
    return config


def save_config(config: dict, db=None, path: str | None = None) -> str:
    """بيكتب الإعدادات. بيرفض أي مفتاح سري عشان ميتحطش في الجهاز بالغلط."""
    target = path or config_path(db)
    merged = dict(DEFAULT_CONFIG)
    merged.update({key: config[key] for key in config if key in DEFAULT_CONFIG})

    key = str(merged.get("publishable_key") or "")
    if key.lower().startswith(SECRET_PREFIXES):
        raise SyncError(
            "المفتاح اللي اتكتب ده secret key. المفتاح السري مينفعش يتحط في "
            "البرنامج. استخدم الـ publishable key (بيبدأ بـ sb_publishable_)."
        )

    merged["project_url"] = str(merged.get("project_url") or "").strip().rstrip("/")
    merged["publishable_key"] = key.strip()

    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, target)
    return target


# --------------------------------------------------------------------------- #
# النقل: urllib بس، مفيش مكتبات زيادة
# --------------------------------------------------------------------------- #


def http_transport(method: str, url: str, headers: dict, body, timeout: float):
    """بيرجع (status, payload). أخطاء الشبكة بتطلع كاستثناء والمتصل بيمسكها."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            return int(response.status), (_loads(raw, raw) or {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        return int(exc.code), (_loads(raw, raw) or {})


# --------------------------------------------------------------------------- #
# العميل
# --------------------------------------------------------------------------- #


class SyncClient:
    def __init__(self, db, config: dict | None = None, transport=None):
        self.db = db
        self.config = config or load_config(db)
        self._transport = transport or http_transport
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        _load_oplog()
        self.ensure_meta()

    # ---------------- التخزين المحلي للحالة ----------------

    def ensure_meta(self) -> None:
        try:
            self.db._conn.execute(
                f"CREATE TABLE IF NOT EXISTS {META_TABLE} "
                "(key TEXT PRIMARY KEY, value TEXT)"
            )
            self.db._conn.commit()
        except Exception as exc:  # noqa: BLE001
            _log("sync_meta غير متاح:", exc)

    def meta(self, key: str, default: str = "") -> str:
        try:
            row = self.db._conn.execute(
                f"SELECT value FROM {META_TABLE} WHERE key = ?", (key,)
            ).fetchone()
        except Exception:  # noqa: BLE001
            return default
        if row is None or row[0] in (None, ""):
            return default
        return str(row[0])

    def set_meta(self, key: str, value) -> None:
        try:
            self.db._conn.execute(
                f"INSERT INTO {META_TABLE}(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, "" if value is None else str(value)),
            )
            self.db._conn.commit()
        except Exception as exc:  # noqa: BLE001
            _log("مش قادر أحفظ", key, exc)

    def fingerprint(self) -> str:
        """بصمة ثابتة للجهاز: بتتولد مرة واحدة وتفضل مع التثبيت."""
        value = self.meta("device_fingerprint")
        if not value:
            value = uuid.uuid4().hex
            self.set_meta("device_fingerprint", value)
        return value

    # ---------------- الحالة ----------------

    @property
    def configured(self) -> bool:
        return not is_placeholder(self.config.get("project_url")) \
            and not is_placeholder(self.config.get("publishable_key"))

    @property
    def activated(self) -> bool:
        return bool(self.meta("tenant_id"))

    def pending_count(self) -> int:
        try:
            row = self.db._conn.execute(
                "SELECT COUNT(*) FROM op_intents WHERE status = 'applied' "
                "AND COALESCE(sync_state, '') <> 'synced'"
            ).fetchone()
            return int(row[0] or 0)
        except Exception:  # noqa: BLE001
            return 0

    def status(self) -> dict:
        return {
            "configured": self.configured,
            "activated": self.activated,
            "tenant_id": self.meta("tenant_id"),
            "branch_id": self.meta("branch_id"),
            "device_id": self.meta("device_id"),
            "role": self.meta("role"),
            "pending": self.pending_count(),
            "last_error": self.meta("last_error"),
            "last_ok_at": self.meta("last_ok_at"),
            "last_attempt_at": self.meta("last_attempt_at"),
            "running": bool(self._thread and self._thread.is_alive()),
            "interval_seconds": int(self.config.get("interval_seconds") or 120),
            "project": str(self.config.get("project_url") or ""),
        }

    # ---------------- HTTP ----------------

    def _headers(self, auth: bool = True) -> dict:
        headers = {
            "apikey": str(self.config.get("publishable_key") or ""),
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if auth:
            token = self.meta("access_token")
            if token:
                headers["Authorization"] = f"Bearer {token}"
        return headers

    def _base(self) -> str:
        return str(self.config.get("project_url") or "").rstrip("/")

    def _call(self, path: str, body, auth: bool = True, method: str = "POST"):
        if not self.configured:
            raise NotConfigured(
                "الإعدادات ناقصة: لازم project_url و publishable_key في "
                f"{CONFIG_FILENAME}"
            )
        timeout = float(self.config.get("timeout_seconds") or 10)
        return self._transport(
            method, self._base() + path, self._headers(auth), body, timeout
        )

    @staticmethod
    def _error_text(status: int, payload) -> str:
        if isinstance(payload, dict):
            for key in ("message", "msg", "error_description", "error", "hint"):
                if payload.get(key):
                    return f"{status}: {payload[key]}"
        return f"{status}: {str(payload)[:200]}"

    # ---------------- الدخول ----------------

    def sign_in(self) -> str:
        """تسجيل دخول مجهول: بياخد هوية من غير إيميل ولا باسورد."""
        status, payload = self._call("/auth/v1/signup", {"data": {}}, auth=False)
        if status in (200, 201) and isinstance(payload, dict) and payload.get("access_token"):
            self._store_session(payload)
            return str(payload["access_token"])

        text = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
        if status == 422 or "anonymous_provider_disabled" in str(text):
            raise AuthError(
                "التسجيل المجهول مقفول في المشروع. افتح لوحة Supabase: "
                "Authentication → Sign In / Providers → Anonymous sign-ins → Enable."
            )
        raise AuthError("مش قادر أعمل تسجيل دخول. " + self._error_text(status, payload))

    def _store_session(self, payload: dict) -> None:
        self.set_meta("access_token", payload.get("access_token"))
        if payload.get("refresh_token"):
            self.set_meta("refresh_token", payload.get("refresh_token"))
        expires_in = int(payload.get("expires_in") or 3600)
        expiry = datetime.now() + timedelta(seconds=max(expires_in - 90, 60))
        self.set_meta("token_expires_at", expiry.isoformat(timespec="seconds"))
        user = payload.get("user") or {}
        if isinstance(user, dict) and user.get("id"):
            self.set_meta("auth_uid", user.get("id"))

    def _token_valid(self) -> bool:
        token = self.meta("access_token")
        if not token:
            return False
        try:
            expiry = datetime.fromisoformat(self.meta("token_expires_at"))
        except Exception:  # noqa: BLE001
            return False
        return expiry > datetime.now()

    def ensure_token(self) -> str:
        if self._token_valid():
            return self.meta("access_token")

        refresh = self.meta("refresh_token")
        if refresh:
            try:
                status, payload = self._call(
                    "/auth/v1/token?grant_type=refresh_token",
                    {"refresh_token": refresh},
                    auth=False,
                )
                if status == 200 and isinstance(payload, dict) and payload.get("access_token"):
                    self._store_session(payload)
                    return str(payload["access_token"])
            except SyncError:
                raise
            except Exception:  # noqa: BLE001 — نكمل ونحاول تسجيل دخول جديد
                pass
        return self.sign_in()

    # ---------------- التفعيل ----------------

    def activate(self, code: str | None = None, label: str | None = None) -> dict:
        """بيربط الجهاز بمحل واحد بكود التفعيل. مرة واحدة، وبعدها بيتحفظ."""
        explicit = code
        code = (code or str(self.config.get("activation_code") or "")).strip()
        if self.activated and not explicit:
            return {
                "tenant_id": self.meta("tenant_id"),
                "branch_id": self.meta("branch_id"),
                "device_id": self.meta("device_id"),
                "role": self.meta("role"),
                "already_activated": True,
                "cached": True,
            }
        if is_placeholder(code):
            raise NotConfigured("مفيش كود تفعيل. حطه في الإعدادات الأول.")

        self.ensure_token()
        body = {
            "p_code": code,
            "p_fingerprint": self.fingerprint(),
            "p_label": (label or str(self.config.get("device_label") or "")
                        or platform.node() or "desktop"),
        }
        status, payload = self._call("/rest/v1/rpc/activate_device", body)
        if status not in (200, 201) or not isinstance(payload, dict):
            raise AuthError("التفعيل مرفوض. " + self._error_text(status, payload))

        for key in ("tenant_id", "branch_id", "device_id", "role"):
            if payload.get(key):
                self.set_meta(key, payload[key])
        self.set_meta("activated_at", _now())
        return payload

    # ---------------- الطابور ----------------

    def pending_ops(self, limit: int | None = None) -> list[dict]:
        """العمليات اللي اتنفذت محليًا ولسه متصاعدتش، بترتيب seq."""
        limit = int(limit or self.config.get("batch_size") or 100)
        _load_oplog()
        try:
            intents = self.db._conn.execute(
                "SELECT op_id, seq, kind, payload, result, created_at, user_name "
                "FROM op_intents WHERE status = 'applied' "
                "AND COALESCE(sync_state, '') <> 'synced' "
                "ORDER BY seq LIMIT ?",
                (limit,),
            ).fetchall()
        except Exception:  # noqa: BLE001
            return []

        operations = []
        for intent in intents:
            op_id = str(intent["op_id"])
            rows = self.db._conn.execute(
                "SELECT entity, entity_id, action, payload, created_at FROM op_journal "
                "WHERE op_id = ? ORDER BY id",
                (op_id,),
            ).fetchall()
            changes = []
            for position, row in enumerate(rows):
                changes.append({
                    "position": position,
                    "entity": str(row["entity"]),
                    "entity_id": None if row["entity_id"] is None else str(row["entity_id"]),
                    "action": str(row["action"]),
                    "snapshot": _loads(row["payload"], {}) or {},
                })
            operations.append({
                "op_id": op_id,
                "seq": int(intent["seq"]),
                "kind": str(intent["kind"]),
                "payload": _loads(intent["payload"], {}) or {},
                "result": _loads(intent["result"], None),
                "status": "applied",
                "created_at": _iso_with_offset(intent["created_at"]),
                "changes": changes,
            })
        return operations

    def push(self, limit: int | None = None) -> dict:
        """دفعة واحدة للسحابة. بيرجع تقرير مفصّل."""
        if not self.configured:
            raise NotConfigured("الإعدادات ناقصة (الرابط أو المفتاح).")

        if not self.activated:
            self.activate()
        self.ensure_token()

        operations = self.pending_ops(limit)
        if not operations:
            self.set_meta("last_ok_at", _now())
            self.set_meta("last_error", "")
            return {"ok": True, "sent": 0, "accepted": 0, "duplicate": 0,
                    "failed": [], "pending": 0}

        status, payload = self._call(
            "/rest/v1/rpc/push_operations", {"p_operations": operations}
        )
        if status not in (200, 201, 204) or not isinstance(payload, dict):
            raise SyncError("السحابة رفضت الدفعة. " + self._error_text(status, payload))

        accepted = [str(value) for value in (payload.get("accepted") or [])]
        duplicate = [str(value) for value in (payload.get("duplicate") or [])]
        failed = payload.get("failed") or []

        done = accepted + duplicate
        if done and oplog:
            oplog.mark_synced(self.db, done)

        errors = []
        for item in failed:
            if isinstance(item, dict):
                errors.append(f"{item.get('op_id')}: {item.get('error')}")
            else:
                errors.append(str(item))

        self.set_meta("last_error", " | ".join(errors))
        if not errors:
            self.set_meta("last_ok_at", _now())

        return {
            "ok": not errors,
            "sent": len(operations),
            "accepted": len(accepted),
            "duplicate": len(duplicate),
            "failed": failed,
            "errors": errors,
            "pending": self.pending_count(),
        }

    def run_once(self, limit: int | None = None) -> dict:
        """محاولة مزامنة واحدة. مبتعملش raise أبدًا ومبتوقفش الشغل."""
        with self._lock:
            self.set_meta("last_attempt_at", _now())
            try:
                result = self.push(limit)
                result.setdefault("ok", True)
                return result
            except NotConfigured as exc:
                self.set_meta("last_error", str(exc))
                return {"ok": False, "reason": "not_configured",
                        "error": str(exc), "pending": self.pending_count()}
            except SyncError as exc:
                self.set_meta("last_error", str(exc))
                return {"ok": False, "reason": "rejected",
                        "error": str(exc), "pending": self.pending_count()}
            except Exception as exc:  # noqa: BLE001 — شبكة، DNS، timeout...
                message = f"النت مش متاح ({type(exc).__name__}): {exc}"
                self.set_meta("last_error", message)
                return {"ok": False, "reason": "offline",
                        "error": message, "pending": self.pending_count()}

    # ---------------- المزامنة التلقائية ----------------

    def start(self, interval: int | None = None) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        seconds = int(interval or self.config.get("interval_seconds") or 120)

        def loop():
            # أول محاولة بعد شوية ثواني، عشان ما نعطلش فتح البرنامج
            if self._stop.wait(5):
                return
            while not self._stop.is_set():
                self.run_once()
                if self._stop.wait(max(seconds, 15)):
                    return

        self._thread = threading.Thread(target=loop, name="sync-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2)
        self._thread = None


# --------------------------------------------------------------------------- #
# التشغيل من غير واجهة
# --------------------------------------------------------------------------- #


class _Db:
    """غلاف بسيط: قاعدة بيانات على القرص بنفس الشكل اللي الموديولات بتتوقعه."""

    def __init__(self, path: str):
        self.path = path
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    def take(flag):
        if flag in argv:
            index = argv.index(flag)
            if index + 1 < len(argv):
                return argv[index + 1]
        return None

    db_path = take("--db")
    if not db_path:
        print("لازم --db مسار قاعدة البيانات")
        return 2

    _load_oplog()
    db = _Db(db_path)
    config = load_config(db)
    client = SyncClient(db, config=config)

    if take("--set-url"):
        config["project_url"] = take("--set-url")
    if take("--set-key"):
        config["publishable_key"] = take("--set-key")
    if take("--set-code"):
        config["activation_code"] = take("--set-code")
    if "--enable" in argv:
        config["enabled"] = True
    if "--disable" in argv:
        config["enabled"] = False
    if any(flag in argv for flag in ("--set-url", "--set-key", "--set-code",
                                     "--enable", "--disable")):
        try:
            path = save_config(config, db)
        except SyncError as exc:
            print("مش هينفع أحفظ:", exc)
            return 1
        print("اتحفظ في:", path)
        client = SyncClient(db, config=config)

    if take("--activate"):
        print(json.dumps(client.activate(take("--activate")), ensure_ascii=False, indent=2))
        return 0

    if "--push" in argv or "--once" in argv:
        result = client.run_once()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("ok") else 1

    print(json.dumps(client.status(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
