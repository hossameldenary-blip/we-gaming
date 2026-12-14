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
import re
import sqlite3
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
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
APP_VERSION = "2.6.17"
# The project URL and publishable key live only in the external config file
# (data/sync_config.json next to the database), never inside the program.
DEFAULT_PROJECT_URL = ""
DEFAULT_PUBLISHABLE_KEY = ""
PLACEHOLDER_URL = "https://YOUR-PROJECT-REF.supabase.co"
PLACEHOLDER_KEY = "sb_publishable_REPLACE_ME"
PLACEHOLDER_CODE = "ضع-كود-التفعيل-هنا"

DEFAULT_CONFIG = {
    "enabled": False,
    # مفتاح المزامنة اللي المستخدم بيشغّله ويطفيه من القائمة الجانبية.
    # False = المزامنة متوقفة، والبرنامج بيفضل شغّال بدون إنترنت.
    "online": True,
    "project_url": DEFAULT_PROJECT_URL,
    "publishable_key": DEFAULT_PUBLISHABLE_KEY,
    "activation_code": "",
    "device_label": "",
    "branch_location": "",
    "interval_seconds": 120,
    "timeout_seconds": 10,
    "batch_size": 100,
}

SECRET_PREFIXES = ("sb_secret_", "service_role")
META_TABLE = "sync_meta"
MAX_LOG_BYTES = 5 * 1024 * 1024
MAX_LOG_FILES = 3
_DEBUG_LOG_LOCK = threading.Lock()
_DEBUG_LOG_TARGETS: dict[int, tuple[object, str]] = {}
_ACTIVE_CLIENTS: dict[int, object] = {}
ACTIVATE_PATH = "/rest/v1/rpc/validate_activation_code"
_SEQUENCE_CONFLICT = re.compile(
    r"(?:sequence|seq|تسلسل).{0,32}(?:used|duplicate|مستخدم|مكرر)|unique.*seq",
    re.IGNORECASE | re.DOTALL,
)


def active_client_for(db):
    """Return the client registered for this database wrapper, if any."""
    return _ACTIVE_CLIENTS.get(id(db))


def _remote_apply_module():
    try:
        from hossgaming import remote_apply as module  # noqa: PLC0415
    except ImportError:
        from . import remote_apply as module  # noqa: PLC0415
    return module


class SyncError(Exception):
    """خطأ مفهوم للمستخدم، بالعربي."""


class NotConfigured(SyncError):
    pass


class AuthError(SyncError):
    pass


def _log(*parts, db=None) -> None:
    exc = next((part for part in reversed(parts) if isinstance(part, BaseException)), None)
    log_debug(db, " ".join(str(part) for part in parts), exc)


def _exception_summary(exc: BaseException) -> str:
    message = " ".join(str(exc).splitlines())
    return f"{type(exc).__name__}: {message}"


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


def database_path(db=None) -> str | None:
    connection = getattr(db, "_conn", None)
    if connection is not None:
        try:
            row = connection.execute("PRAGMA database_list").fetchone()
        except Exception:  # noqa: BLE001
            row = None
        if row and row[2]:
            return os.path.abspath(str(row[2]))

    for attribute in ("path", "db_path", "file", "filename"):
        value = getattr(db, attribute, None)
        if value:
            return os.path.abspath(str(value))
    return None


def _db_dir(db=None) -> str:
    path = database_path(db)
    if path:
        return os.path.dirname(path)
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.getcwd())


def config_path(db=None) -> str:
    return os.path.join(_db_dir(db), CONFIG_FILENAME)


def debug_log_path(db=None) -> str:
    return os.path.join(_db_dir(db), "sync_debug.log")


def log_debug_to_path(path: str, message: str,
                      exc: BaseException | None = None) -> str | None:
    entry = f"{_now()} {message}\n"
    if exc is not None:
        entry += "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        if not entry.endswith("\n"):
            entry += "\n"
    try:
        with _DEBUG_LOG_LOCK:
            encoded = entry.encode("utf-8")
            if os.path.isfile(path) and os.path.getsize(path) + len(encoded) > MAX_LOG_BYTES:
                prefix = os.path.basename(path) + "."
                for name in os.listdir(os.path.dirname(path) or "."):
                    suffix = name[len(prefix):] if name.startswith(prefix) else ""
                    if suffix.isdigit() and int(suffix) >= MAX_LOG_FILES:
                        os.remove(os.path.join(os.path.dirname(path), name))
                for index in range(MAX_LOG_FILES - 1, 0, -1):
                    source = f"{path}.{index}"
                    target = f"{path}.{index + 1}"
                    if os.path.exists(source):
                        if index + 1 >= MAX_LOG_FILES:
                            os.remove(source)
                        else:
                            os.replace(source, target)
                if os.path.exists(path):
                    os.replace(path, f"{path}.1")
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(entry)
    except Exception:  # noqa: BLE001 — logging must never stop the application
        return None
    return path


def log_debug(db, message: str, exc: BaseException | None = None) -> str | None:
    try:
        with _DEBUG_LOG_LOCK:
            cached = _DEBUG_LOG_TARGETS.get(id(db)) if db is not None else None
            if cached is not None and cached[0] is db:
                target = cached[1]
            else:
                target = debug_log_path(db)
                if db is not None:
                    _DEBUG_LOG_TARGETS[id(db)] = (db, target)
    except Exception:  # noqa: BLE001 — logging must never stop the application
        return None
    return log_debug_to_path(target, message, exc)


def load_config(db=None, path: str | None = None) -> dict:
    target = path or config_path(db)
    config = dict(DEFAULT_CONFIG)
    if os.path.exists(target):
        try:
            with open(target, encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception as exc:  # noqa: BLE001
            log_debug(db, f"Could not read sync config: {target}", exc)
            raise
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key not in DEFAULT_CONFIG:
                    continue
                if key in ("project_url", "publishable_key", "activation_code") \
                        and is_placeholder(value):
                    continue
                config[key] = value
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

    if is_placeholder(merged.get("project_url")):
        merged["project_url"] = ""
    if is_placeholder(merged.get("publishable_key")):
        merged["publishable_key"] = ""
    if is_placeholder(merged.get("activation_code")):
        merged["activation_code"] = ""

    merged["project_url"] = str(merged.get("project_url") or "").strip().rstrip("/")
    merged["publishable_key"] = str(merged.get("publishable_key") or "").strip()

    temporary = target + ".tmp"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(merged, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, target)
    return target


# --------------------------------------------------------------------------- #
# النقل: urllib بس، مفيش مكتبات زيادة
# --------------------------------------------------------------------------- #


def _json_payload(raw: str):
    """JSON body when possible; the raw text otherwise. Empty list stays a list."""
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except Exception:  # noqa: BLE001 — bodies that are not JSON are reported as text
        return raw


def http_transport(method: str, url: str, headers: dict, body, timeout: float):
    """بيرجع (status, payload). أخطاء الشبكة بتطلع كاستثناء والمتصل بيمسكها."""
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            return int(response.status), _json_payload(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        return int(exc.code), _json_payload(raw)


# --------------------------------------------------------------------------- #
# العميل
# --------------------------------------------------------------------------- #


class SyncClient:
    def __init__(self, db, config: dict | None = None, transport=None):
        self.db = db
        self.config = config or load_config(db)
        self._transport = transport or http_transport
        self._stop = threading.Event()
        self._wake_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._signup_failed_with_token = False
        # مرة واحدة في عمر العملية: تسجيل هوية الديسكتوب عند السحابة، وحساب
        # نسخة الإعدادات. الاتنين لازم يحصلوا قبل أي push لبيانات الإعدادات.
        self._identity_registered = False
        _ACTIVE_CLIENTS[id(db)] = self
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
            _log("sync_meta غير متاح:", exc, db=self.db)

    def meta(self, key: str, default: str = "") -> str:
        try:
            row = self.db._conn.execute(
                f"SELECT value FROM {META_TABLE} WHERE key = ?", (key,)
            ).fetchone()
        except Exception as exc:  # noqa: BLE001
            _log("could not read sync metadata:", key, exc, db=self.db)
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
            _log("مش قادر أحفظ", key, exc, db=self.db)

    def fingerprint(self) -> str:
        """بصمة ثابتة للجهاز: بتتولد مرة واحدة وتفضل مع التثبيت."""
        value = self.meta("device_fingerprint")
        if not value:
            value = os.urandom(16).hex()
            self.set_meta("device_fingerprint", value)
        return value

    # ---------------- الحالة ----------------

    @property
    def configured(self) -> bool:
        return not is_placeholder(self.config.get("project_url")) \
            and not is_placeholder(self.config.get("publishable_key"))

    @property
    def activated(self) -> bool:
        return bool(self.meta("tenant_id") and self.meta("branch_id"))

    def pending_count(self) -> int:
        try:
            row = self.db._conn.execute(
                "SELECT COUNT(*) FROM op_intents WHERE status = 'applied' "
                "AND COALESCE(sync_state, '') <> 'synced'"
            ).fetchone()
            return int(row[0] or 0)
        except Exception as exc:  # noqa: BLE001
            _log("could not count pending operations:", exc, db=self.db)
            return 0

    def status(self) -> dict:
        branch = self.meta("branch_id")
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
            "last_push_at": self.meta("last_push_at"),
            "last_pull_at": self.meta("last_pull_at"),
            "last_pull_received": int(self.meta("last_pull_received", "0") or 0),
            "pull_seq": self.meta(f"pull_seq:{branch}", "0") if branch else "0",
            "branch_name": self.meta("branch_name"),
            "bound": self.activated,
            "binding_label": "Online" if self.activated else "غير مربوط",
            "skipped": self.skipped_operations(),
            "waiting": self.waiting_operations(),
            "conflicts": self.conflict_log(),
            "running": bool(self._thread and self._thread.is_alive()),
            "interval_seconds": int(self.config.get("interval_seconds") or 120),
            "project": str(self.config.get("project_url") or ""),
        }

    def skipped_operations(self, limit: int = 50) -> list[dict]:
        try:
            row = self.db._conn.execute(
                "SELECT 1 FROM sqlite_master "
                "WHERE type = 'table' AND name = 'remote_ops'"
            ).fetchone()
            if row is None:
                return []
            branch = self.meta("branch_id")
            return [
                {
                    "op_id": str(item[0]),
                    "seq": int(item[1]),
                    "kind": str(item[2]),
                    "error": str(item[3] or "سبب غير مسجل"),
                    "created_at": str(item[4] or ""),
                }
                for item in self.db._conn.execute(
                    "SELECT op_id, seq, kind, error, created_at FROM remote_ops "
                    "WHERE status = 'skipped' AND (? = '' OR branch = ?) "
                    "ORDER BY seq DESC LIMIT ?",
                    (branch, branch, max(1, int(limit))),
                ).fetchall()
            ]
        except Exception as exc:  # noqa: BLE001
            _log("could not read skipped remote operations:", exc, db=self.db)
            return []

    def waiting_operations(self, limit: int = 50) -> list[dict]:
        try:
            return _remote_apply_module().waiting_operations(
                self.db, self.meta("branch_id") or None, limit
            )
        except Exception as exc:  # noqa: BLE001
            _log("could not read waiting remote operations:", exc, db=self.db)
            return []

    def conflict_log(self, limit: int = 20) -> list[dict]:
        try:
            return _remote_apply_module().conflicts(
                self.db, self.meta("branch_id") or None, limit
            )
        except Exception as exc:  # noqa: BLE001
            _log("could not read conflict log:", exc, db=self.db)
            return []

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
        if isinstance(body, dict):
            body = {key: value for key, value in body.items() if value is not None}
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

    def _refresh_session(self) -> bool:
        refresh_token = self.meta("refresh_token")
        if not refresh_token:
            return False
        try:
            status, payload = self._call(
                "/auth/v1/token?grant_type=refresh_token",
                {"refresh_token": refresh_token},
                auth=False,
            )
        except Exception as exc:  # noqa: BLE001 — try code-based activation next
            _log("refresh token failed:", exc, db=self.db)
            return False
        if status == 200 and isinstance(payload, dict) and payload.get("access_token"):
            self._store_session(payload)
            _log("refresh token succeeded", db=self.db)
            return True
        _log(
            "refresh token rejected:",
            self._error_text(status, payload),
            db=self.db,
        )
        return False

    @staticmethod
    def _unknown_identity(status: int, payload) -> bool:
        if status not in (400, 401, 403, 404, 422):
            return False
        text = (
            json.dumps(payload, ensure_ascii=False, sort_keys=True)
            if not isinstance(payload, str)
            else payload
        ).casefold()
        markers = (
            "unknown identity",
            "identity not found",
            "identity is unknown",
            "identity_not_found",
            "unknown_identity",
            "unrecognized identity",
            "unknown auth user",
            "auth user not found",
            "user not found",
            "user does not exist",
            "unknown device",
            "device not found",
            "هوية غير معروفة",
            "الهوية غير معروفة",
        )
        return any(marker in text for marker in markers)

    def _activation_body(self, code: str, label: str | None = None) -> dict:
        return {
            "p_code": code,
            "p_device_fingerprint": self.fingerprint(),
        }

    def _store_activation(self, payload: dict) -> None:
        self.set_meta("tenant_id", payload.get("tenant_id"))
        self.set_meta("branch_id", payload.get("branch_id"))
        self.set_meta("device_id", payload.get("device_id") or self.fingerprint())
        self.set_meta("role", payload.get("role"))
        if payload.get("session_token"):
            self.set_meta("session_token", payload.get("session_token"))
        self.set_meta("branch_name", payload.get("branch_name"))
        self.set_meta("activated_at", _now())

    def _activate_saved_code(self) -> tuple[int, object] | None:
        code = str(self.config.get("activation_code") or "").strip()
        if is_placeholder(code):
            return None
        status, payload = self._call(
            ACTIVATE_PATH, self._activation_body(code)
        )
        if status not in (200, 201) and self._unknown_identity(status, payload):
            try:
                self.sign_in()
            except Exception as exc:  # noqa: BLE001 — only reached for unknown identity
                _log("anonymous sign-up after unknown identity failed:", exc, db=self.db)
                if self.meta("access_token"):
                    # A stored token exists: keep this in the log, not red UI.
                    self._signup_failed_with_token = True
                return status, payload
            status, payload = self._call(
                ACTIVATE_PATH, self._activation_body(code)
            )
        if status in (200, 201) and isinstance(payload, dict) and payload.get('ok') is not False:
            self._store_activation(payload)
        return status, payload

    def _call_with_auth_recovery(
        self, path: str, body, auth: bool = True, method: str = "POST"
    ):
        response = self._call(path, body, auth=auth, method=method)
        if not auth or response[0] != 401:
            return response
        if self._refresh_session():
            return self._call(path, body, auth=auth, method=method)

        activation = self._activate_saved_code()
        if activation is None:
            return response
        if activation[0] not in (200, 201):
            return activation
        if path == ACTIVATE_PATH:
            return activation
        return self._call(path, body, auth=auth, method=method)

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
        except Exception as exc:  # noqa: BLE001
            _log("token expiry is invalid:", exc, db=self.db)
            return False
        return expiry > datetime.now()

    def ensure_token(self) -> str:
        return self.meta("access_token")

    # ---------------- التفعيل ----------------

    def activate(self, code: str | None = None, label: str | None = None) -> dict:
        """بيربط الجهاز بمحل واحد بكود التفعيل. مرة واحدة، وبعدها بيتحفظ."""
        explicit = code
        code = (code or str(self.config.get("activation_code") or "")).strip()
        cached = {
            "tenant_id": self.meta("tenant_id"),
            "branch_id": self.meta("branch_id"),
            "device_id": self.meta("device_id"),
            "role": self.meta("role"),
            "branch_name": self.meta("branch_name"),
            "already_activated": True,
            "cached": True,
        }
        if not explicit and self.meta("device_id") \
                and cached["tenant_id"] and cached["branch_id"]:
            return cached
        if is_placeholder(code):
            raise NotConfigured("مفيش كود تفعيل. حطه في الإعدادات الأول.")

        self.config["activation_code"] = code
        if not self.meta("access_token") and not self.meta("refresh_token") \
                and not self.meta("auth_uid"):
            self.sign_in()
        body = self._activation_body(code, label)
        status, payload = self._call_with_auth_recovery(ACTIVATE_PATH, body)
        if status not in (200, 201) or not isinstance(payload, dict) or payload.get('ok') is False:
            raise AuthError("التفعيل مرفوض. " + self._error_text(status, payload))

        self._store_activation(payload)
        return payload

    # ---------------- مطابقة الأرقام مع السحابة ----------------

    def cloud_head_seq(self) -> int:
        """آخر رقم تسلسل موجود على السحابة لنفس الفرع. صفر لو مفيش."""
        if not self.activated:
            return 0
        branch = self.meta("branch_id")
        if not branch:
            return 0
        try:
            self.ensure_token()
        except Exception as exc:  # noqa: BLE001
            _log("could not read cloud sequence: " + _exception_summary(exc), db=self.db)
            return 0
        path = ("/rest/v1/operations?select=seq"
                f"&branch_id=eq.{branch}&order=seq.desc&limit=1")
        try:
            status, payload = self._call_with_auth_recovery(
                path, None, method="GET"
            )
        except Exception as exc:  # noqa: BLE001
            _log("cloud sequence request failed: " + _exception_summary(exc), db=self.db)
            return 0
        if status != 200:
            _log("cloud sequence request rejected:", self._error_text(status, payload), db=self.db)
        if status == 200 and isinstance(payload, list) and payload:
            try:
                return int(payload[0].get("seq") or 0)
            except Exception as exc:  # noqa: BLE001
                _log("invalid cloud sequence response: " + _exception_summary(exc), db=self.db)
                return 0
        return 0

    def _oplog_tables_ready(self, caller: str) -> bool:
        try:
            rows = self.db._conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' "
                "AND name IN ('op_intents', 'op_journal')"
            ).fetchall()
        except Exception as exc:  # noqa: BLE001
            _log(
                f"could not check operation-log tables for {caller}: "
                + _exception_summary(exc),
                db=self.db,
            )
            return False
        existing = {str(row[0]) for row in rows}
        missing = sorted({"op_intents", "op_journal"} - existing)
        if missing:
            _log(
                f"{caller} skipped: missing operation-log table(s): "
                + ", ".join(missing),
                db=self.db,
            )
            return False
        return True

    def align_seq(self) -> int:
        """بيزحزح أرقام العمليات المحلية فوق آخر رقم على السحابة.

        بيحصل لما قاعدة البيانات المحلية تبدأ من الأول والسحابة عندها أرقام
        بالفعل: تسطيب جديد، استرجاع نسخة قديمة، أو جهاز تاني في نفس الفرع.
        بيرجع مقدار الزحزحة (صفر يعني مفيش حاجة اتغيرت).
        """
        try:
            if not self._oplog_tables_ready("align_seq"):
                return 0
            head = self.cloud_head_seq()
            if head <= 0:
                return 0
            _load_oplog()
            pending = "status = 'applied' AND COALESCE(sync_state, '') <> 'synced'"
            row = self.db._conn.execute(
                f"SELECT COALESCE(MIN(seq), 0) FROM op_intents WHERE {pending}"
            ).fetchone()
            lowest = int(row[0] or 0)
            if lowest <= 0 or lowest > head:
                return 0
            shift = head - lowest + 1
            # على مرتين عشان الفرادة على (tenant, branch, seq) متتكسرش في النص
            self.db._conn.execute(
                f"UPDATE op_intents SET seq = seq + 1000000 WHERE {pending}"
            )
            self.db._conn.execute(
                f"UPDATE op_intents SET seq = seq - 1000000 + ? WHERE {pending}",
                (shift,),
            )
            # سجل التغيير لازم يتحرك مع النية، وإلا مقارنة التعارض بقت بأرقام قديمة.
            self.db._conn.execute(
                f"UPDATE op_journal SET seq = seq + ? "
                f"WHERE op_id IN (SELECT op_id FROM op_intents WHERE {pending})",
                (shift,),
            )
            self.db._conn.commit()
        except Exception as exc:  # noqa: BLE001
            _log("align_seq failed: " + _exception_summary(exc), db=self.db)
            return 0
        try:
            _remote_apply_module().record_conflict(
                self.db,
                "branch sequence rebased",
                local_seq=lowest,
                remote_seq=head,
                kind="rebase",
                detail=f"shifted pending operations by {shift}",
            )
        except Exception as exc:  # noqa: BLE001 — السجل مش يوقف المزامنة
            _log("could not record rebase conflict:", exc, db=self.db)
        return shift

    # ---------------- الطابور ----------------

    def pending_ops(self, limit: int | None = None) -> list[dict]:
        """العمليات اللي اتنفذت محليًا ولسه متصاعدتش، بترتيب seq."""
        if not self._oplog_tables_ready("pending_ops"):
            return []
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
        except Exception as exc:  # noqa: BLE001
            _log("could not read pending operations:", exc, db=self.db)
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

    def _record_push_conflict(self, detail: str) -> None:
        try:
            _remote_apply_module().record_conflict(
                self.db, "push sequence conflict", kind="push",
                detail=detail,
            )
        except Exception as exc:  # noqa: BLE001 — السجل مش يوقف المزامنة
            _log("could not record push conflict:", exc, db=self.db)

    def register_identity(self) -> bool:
        """بيسجل هوية الديسكتوب للفرع. السحابة بتقبل تعديلات الإعدادات من الهوية دي بس."""
        if self._identity_registered:
            return True
        branch = self.meta("branch_id")
        if not self.configured or not branch:
            return False
        try:
            status, _ = self._call_with_auth_recovery(
                "/rest/v1/rpc/register_desktop_identity", {"p_branch_id": branch}
            )
        except Exception as exc:  # noqa: BLE001 — القفل في السحابة بيرفض لو فشل
            _log("desktop identity registration failed:", exc, db=self.db)
            return False
        if status in (200, 201, 204):
            self._identity_registered = True
            return True
        _log(f"desktop identity registration rejected with status {status}", db=self.db)
        return False

    def publish_settings(self) -> None:
        """بينشر نسخة الإعدادات الحالية لو اتغيرت (أسعار، فاتورة، مستخدمين، صلاحيات)."""
        if oplog is None:
            return
        try:
            oplog.publish_branch_settings(self.db)
        except Exception as exc:  # noqa: BLE001 — الإعدادات مش توقف المزامنة
            _log("publishing settings failed:", exc, db=self.db)

    def heartbeat(self) -> bool:
        """بيسجل إن البرنامج شغال دلوقتي في السحابة. الموبايل بيعتمد على الوقت ده بس."""
        branch = self.meta("branch_id")
        if not self.configured or not branch:
            return False
        try:
            status, _ = self._call_with_auth_recovery(
                "/rest/v1/rpc/desktop_heartbeat", {"p_branch_id": branch}
            )
            if status in (200, 201, 204):
                self.set_meta("last_heartbeat_at", _now())
                return True
            log_debug(self.db, f"heartbeat rejected with status {status}")
            return False
        except Exception as exc:  # noqa: BLE001 — النبضة مش بتوقف المزامنة
            log_debug(self.db, "heartbeat failed", exc)
            return False

    def push(self, limit: int | None = None) -> dict:
        """دفعة واحدة للسحابة. عند تعارض التسلسل: يسجل التعارض ويعيد الترتيب ويحاول تاني."""
        if not self.configured:
            raise NotConfigured("الإعدادات ناقصة (الرابط أو المفتاح).")

        if not self.activated:
            self.activate()
        self.ensure_token()
        self.align_seq()

        # الاتجاه: الديسكتوب هو المصدر الوحيد للإعدادات. بنسجل هويته عشان
        # السحابة تقبل تعديلات devices/users/app_settings منه هو بس، وبعدين
        # بناخد نسخة جديدة من الإعدادات لو حاجة اتغيرت من آخر مرة.
        self.register_identity()
        self.publish_settings()

        totals = {"sent": 0, "accepted": 0, "duplicate": 0}
        for attempt in range(2):
            operations = self.pending_ops(limit)
            if not operations:
                break
            totals["sent"] += len(operations)

            status, payload = self._call_with_auth_recovery(
                "/rest/v1/rpc/push_operations", {"p_operations": operations}
            )
            if status not in (200, 201, 204) or not isinstance(payload, dict):
                detail = self._error_text(status, payload)
                if attempt == 0 and _SEQUENCE_CONFLICT.search(detail):
                    self._record_push_conflict(detail)
                    self.align_seq()
                    continue
                raise SyncError("السحابة رفضت الدفعة. " + detail)

            accepted = [str(value) for value in (payload.get("accepted") or [])]
            duplicate = [str(value) for value in (payload.get("duplicate") or [])]
            failed = payload.get("failed") or []

            done = accepted + duplicate
            if done and oplog:
                oplog.mark_synced(self.db, done)
            totals["accepted"] += len(accepted)
            totals["duplicate"] += len(duplicate)

            errors = []
            for item in failed:
                if isinstance(item, dict):
                    errors.append(f"{item.get('op_id')}: {item.get('error')}")
                else:
                    errors.append(str(item))

            if errors and attempt == 0 and _SEQUENCE_CONFLICT.search(" | ".join(errors)):
                self._record_push_conflict(" | ".join(errors))
                self.align_seq()
                continue

            self.set_meta("last_error", " | ".join(errors))
            if not errors:
                self.set_meta("last_push_at", _now())

            return {
                "ok": not errors,
                "sent": totals["sent"],
                "accepted": totals["accepted"],
                "duplicate": totals["duplicate"],
                "failed": failed,
                "errors": errors,
                "pending": self.pending_count(),
            }

        self.set_meta("last_error", "")
        self.set_meta("last_push_at", _now())
        return {
            "ok": True,
            "sent": totals["sent"],
            "accepted": totals["accepted"],
            "duplicate": totals["duplicate"],
            "failed": [],
            "errors": [],
            "pending": self.pending_count(),
        }

    def pull(self, limit: int | None = None) -> dict:
        """Fetch and apply branch operations newer than its locally saved cursor."""
        branch = self.meta("branch_id")
        if not branch:
            raise SyncError("الجهاز غير مربوط بفرع، لا يمكن تنزيل العمليات.")

        cursor_key = f"pull_seq:{branch}"
        try:
            cursor = max(0, int(self.meta(cursor_key, "0")))
        except (TypeError, ValueError) as exc:
            raise SyncError(f"مؤشر التنزيل غير صالح للفرع {branch}.") from exc

        self.ensure_token()
        batch_size = int(limit or self.config.get("batch_size") or 100)
        status, payload = self._call_with_auth_recovery(
            "/rest/v1/rpc/pull_operations",
            {
                "p_branch_id": branch,
                "p_after_seq": cursor,
                "p_limit": batch_size,
            },
        )
        if status not in (200, 201):
            raise SyncError(
                "السحابة رفضت تنزيل العمليات. " + self._error_text(status, payload)
            )
        if isinstance(payload, dict):
            body_error = next(
                (
                    payload[key]
                    for key in ("error", "error_description", "message", "msg", "hint")
                    if payload.get(key)
                ),
                None,
            )
            if body_error is not None:
                raise SyncError(
                    "السحابة رفضت تنزيل العمليات. "
                    + self._error_text(status, payload)
                )
            payload = []
        elif not isinstance(payload, list):
            raise SyncError("استجابة pull غير صالحة.")

        operations = []
        changes_by_op = {}
        previous_seq = cursor
        for row in payload:
            if not isinstance(row, dict):
                raise SyncError("استجابة pull تحتوي عملية غير صالحة.")
            op_id = str(row.get("op_id") or "").strip()
            try:
                seq = int(row["seq"])
            except (KeyError, TypeError, ValueError) as exc:
                raise SyncError("استجابة pull تفتقد seq صالحًا.") from exc
            row_branch = str(row.get("branch") or row.get("branch_id") or "")
            changes = row.get("changes")
            if not op_id or seq <= previous_seq:
                raise SyncError("استجابة pull فيها op_id أو seq مكرر/غير مرتب.")
            if row_branch != branch:
                raise SyncError("استجابة pull احتوت عملية من فرع مختلف.")
            if not isinstance(changes, list):
                raise SyncError(f"التغييرات غير صالحة للعملية {op_id}.")
            operations.append({
                "op_id": op_id,
                "seq": seq,
                "kind": str(row.get("kind") or "unknown"),
                "branch": branch,
                "device_id": row.get("device_id"),
                "created_at": row.get("created_at"),
            })
            changes_by_op[op_id] = changes
            previous_seq = seq

        if not operations:
            pulled_at = _now()
            self.set_meta("last_pull_at", pulled_at)
            self.set_meta("last_pull_received", 0)
            self.set_meta("last_error", "")
            return {"ok": True, "received": 0, "applied": 0,
                    "cursor": cursor, "pending": self.pending_count()}

        result = _remote_apply_module().apply_batch(
            self.db, operations, changes_by_op, branch
        )
        if not result.get("ok"):
            error = str(result.get("error") or "remote apply failed")
            self.set_meta("last_error", error)
            return {
                "ok": False,
                "received": len(operations),
                "applied": 0,
                "cursor": cursor,
                "error": error,
                "results": result.get("results", []),
                "pending": self.pending_count(),
            }

        next_cursor = int(result.get("cursor") or cursor)
        if next_cursor > cursor:
            self.set_meta(cursor_key, next_cursor)
            if self.meta(cursor_key, str(cursor)) != str(next_cursor):
                raise SyncError(f"تعذر حفظ مؤشر التنزيل للفرع {branch}.")

        self.set_meta("last_pull_at", _now())
        self.set_meta("last_pull_received", len(operations))
        self.set_meta("last_error", "")
        applied = sum(
            item.get("status") == "applied" for item in result.get("results", [])
        )
        return {
            "ok": True,
            "received": len(operations),
            "applied": applied,
            "cursor": next_cursor,
            "results": result.get("results", []),
            "pending": self.pending_count(),
        }

    def run_once(self, limit: int | None = None) -> dict:
        """محاولة مزامنة واحدة. مبتعملش raise أبدًا ومبتوقفش الشغل."""
        with self._lock:
            self.set_meta("last_attempt_at", _now())
            self._signup_failed_with_token = False
            try:
                try:
                    _remote_apply_module().retry_waiting(
                        self.db, self.meta("branch_id") or None
                    )
                except Exception as exc:  # noqa: BLE001 — retry is best effort
                    _log("waiting operation retry failed:", exc, db=self.db)
                pushed = self.push(limit)
                if not pushed.get("ok"):
                    return {
                        **pushed,
                        "reason": "push_failed",
                        "pending": self.pending_count(),
                    }
                pulled = self.pull(limit)
                if not pulled.get("ok"):
                    return {
                        "ok": False,
                        "reason": "pull_failed",
                        "push": pushed,
                        "pull": pulled,
                        "error": pulled.get("error", "pull failed"),
                        "pending": self.pending_count(),
                    }
                self.set_meta("last_ok_at", _now())
                self.set_meta("last_error", "")
                result = {
                    "ok": True,
                    "sent": pushed.get("sent", 0),
                    "accepted": pushed.get("accepted", 0),
                    "duplicate": pushed.get("duplicate", 0),
                    "pulled": pulled.get("received", 0),
                    "applied": pulled.get("applied", 0),
                    "pull_seq": pulled.get("cursor", 0),
                    "pending": self.pending_count(),
                    "push": pushed,
                    "pull": pulled,
                }
                log_debug(
                    self.db,
                    "sync attempt result: "
                    + json.dumps(result, ensure_ascii=False, default=str),
                )
                return result
            except NotConfigured as exc:
                _log("sync attempt failed:", exc, db=self.db)
                self.set_meta("last_error", str(exc))
                return {"ok": False, "reason": "not_configured",
                        "error": str(exc), "pending": self.pending_count()}
            except SyncError as exc:
                _log("sync attempt failed:", exc, db=self.db)
                if self._signup_failed_with_token:
                    self._signup_failed_with_token = False
                    self.set_meta("last_error", "")
                    return {"ok": False, "reason": "auth_paused",
                            "error": "", "pending": self.pending_count()}
                self.set_meta("last_error", str(exc))
                return {"ok": False, "reason": "rejected",
                        "error": str(exc), "pending": self.pending_count()}
            except Exception as exc:  # noqa: BLE001 — شبكة، DNS، timeout...
                _log("sync attempt failed:", exc, db=self.db)
                message = f"النت مش متاح ({type(exc).__name__}): {exc}"
                self.set_meta("last_error", message)
                return {"ok": False, "reason": "offline",
                        "error": message, "pending": self.pending_count()}

    # ---------------- المزامنة التلقائية ----------------

    def request_sync(self) -> None:
        """يطلب محاولة مزامنة فورية. آمن من أي ثريد لأنه بيتكلم مع الـ worker."""
        if self._thread and self._thread.is_alive():
            self._wake_event.set()
            return
        self.start()

    def start(self, interval: int | None = None) -> None:
        if self._thread and self._thread.is_alive():
            return
        path = database_path(self.db)
        if not path:
            raise SyncError("ملف قاعدة البيانات غير معروف، تعذر بدء المزامنة.")
        worker_log_path = debug_log_path(self.db)
        log_debug(self.db, f"sync worker scheduled for database_path={path}")
        self._stop.clear()
        seconds = int(interval or self.config.get("interval_seconds") or 120)

        def loop():
            worker_db = None
            try:
                worker_db = _Db(path, timeout=30, check_same_thread=False)
                worker_client = SyncClient(
                    worker_db, config=self.config, transport=self._transport
                )
                log_debug(worker_db, f"sync worker opened private SQLite connection: {path}")
            except Exception as exc:  # noqa: BLE001
                log_debug_to_path(worker_log_path, "sync worker database open failed", exc)
                if worker_db is not None:
                    worker_db.close()
                return

            # نبضة كل 60 ثانية طول ما البرنامج شغال، عشان الموبايل يعرف الديسكتوب متصل ولا لأ.
            heartbeat_stop = threading.Event()

            def heartbeat_loop():
                try:
                    worker_client.heartbeat()
                except Exception:  # noqa: BLE001
                    pass
                while not heartbeat_stop.wait(60):
                    try:
                        worker_client.heartbeat()
                    except Exception:  # noqa: BLE001
                        pass

            threading.Thread(target=heartbeat_loop, name="sync-heartbeat", daemon=True).start()

            try:
                # أول محاولة بعد شوية ثواني، عشان ما نعطلش فتح البرنامج،
                # وأي عملية بتحصل في الفترة دي بتوقّظها فورًا.
                self._wake_event.wait(5)
                self._wake_event.clear()
                if self._stop.is_set():
                    return
                while not self._stop.is_set():
                    worker_client.run_once()
                    self._wake_event.wait(max(seconds, 15))
                    self._wake_event.clear()
            finally:
                heartbeat_stop.set()
                worker_db.close()

        self._thread = threading.Thread(target=loop, name="sync-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake_event.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=2)
        self._thread = None


# --------------------------------------------------------------------------- #
# التشغيل من غير واجهة
# --------------------------------------------------------------------------- #


class _Db:
    """غلاف بسيط: قاعدة بيانات على القرص بنفس الشكل اللي الموديولات بتتوقعه."""

    def __init__(self, path: str, timeout: float = 30,
                 check_same_thread: bool = False):
        self.path = path
        self._conn = sqlite3.connect(
            path, timeout=timeout, check_same_thread=check_same_thread
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.isolation_level = None

    def close(self) -> None:
        self._conn.close()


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
        log_debug(None, "CLI request failed: --db is required")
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
            _log("CLI config save failed:", exc, db=db)
            return 1
        log_debug(db, f"CLI config saved: {path}")
        client = SyncClient(db, config=config)

    if take("--activate"):
        try:
            result = client.activate(take("--activate"))
            log_debug(db, "CLI activate result: " + json.dumps(
                result, ensure_ascii=False, default=str
            ))
            return 0
        except Exception as exc:  # noqa: BLE001
            _log("CLI activate failed:", exc, db=db)
            return 1

    if "--push" in argv or "--once" in argv:
        result = client.run_once()
        log_debug(db, "CLI sync result: " + json.dumps(
            result, ensure_ascii=False, default=str
        ))
        return 0 if result.get("ok") else 1

    log_debug(db, "CLI status: " + json.dumps(
        client.status(), ensure_ascii=False, default=str
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
