"""Offline licensing: machine ID + Ed25519 signed licenses (offline)."""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

PUBLIC_KEY_B64 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
PRIVATE_KEY_PATH = "license_private.key"
LICENSE_FILE = "license.lic"
STATE_FILE = "license_state.json"

_installed = False


def _data_dir() -> Path:
    """مجلد بيانات البرنامج: الترخيص بيعيش جنب قاعدة البيانات عشان يفضل بعد التحديث."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(os.getcwd())
    data = base / "data"
    return data if data.is_dir() else base


def _libcrypto():
    try:
        return ctypes.CDLL("libcrypto-3.dll")
    except OSError:
        try:
            return ctypes.CDLL("libcrypto.dll")
        except OSError:
            return None


def machine_id() -> str:
    parts = []
    for cmd in (["wmic", "cpu", "get", "ProcessorId"],
                ["wmic", "diskdrive", "get", "SerialNumber"],
                ["wmic", "bios", "get", "SerialNumber"]):
        try:
            out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL)
            parts.append(out.strip())
        except Exception:
            pass
    try:
        import uuid
        parts.append(str(uuid.getnode()))
    except Exception:
        pass
    seed = "|".join(parts).encode("utf-8", "replace")
    if not seed.strip(b"|"):
        seed = os.urandom(32)
    digest = hashlib.sha256(seed).hexdigest().upper()
    return f"{digest[0:4]}-{digest[4:8]}-{digest[8:12]}"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _unb64(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def _load_private_key() -> bytes | None:
    path = _data_dir() / PRIVATE_KEY_PATH
    if not path.is_file():
        return None
    raw = path.read_text(encoding="utf-8").strip()
    try:
        if len(raw) == 64 and all(c in "0123456789abcdefABCDEF" for c in raw):
            return bytes.fromhex(raw)
    except Exception:
        pass
    try:
        return _unb64(raw)
    except Exception:
        pass
    try:
        return base64.b64decode(raw)
    except Exception:
        return None


def _public_key_bytes() -> bytes:
    return _unb64(PUBLIC_KEY_B64)


def sign_message(msg: bytes, priv: bytes) -> bytes:
    lib = _libcrypto()
    if lib is None:
        raise RuntimeError("libcrypto not available")
    EVP_PKEY_new_raw_private_key = lib.EVP_PKEY_new_raw_private_key
    EVP_PKEY_new_raw_private_key.restype = ctypes.c_void_p
    EVP_PKEY_new_raw_private_key.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
    EVP_PKEY_free = lib.EVP_PKEY_free
    EVP_PKEY_free.argtypes = [ctypes.c_void_p]
    EVP_MD_CTX_new = lib.EVP_MD_CTX_new
    EVP_MD_CTX_new.restype = ctypes.c_void_p
    EVP_MD_CTX_free = lib.EVP_MD_CTX_free
    EVP_MD_CTX_free.argtypes = [ctypes.c_void_p]
    EVP_DigestSignInit = lib.EVP_DigestSignInit
    EVP_DigestSignInit.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    EVP_DigestSignInit.restype = ctypes.c_int
    EVP_DigestSign = lib.EVP_DigestSign
    EVP_DigestSign.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
    EVP_DigestSign.restype = ctypes.c_int
    EVP_PKEY_ED25519 = 1087
    keybuf = (ctypes.c_ubyte * len(priv))(*priv)
    pkey = EVP_PKEY_new_raw_private_key(EVP_PKEY_ED25519, None, keybuf, len(priv))
    if not pkey:
        raise RuntimeError("invalid private key")
    ctx = EVP_MD_CTX_new()
    if EVP_DigestSignInit(ctx, None, None, None, pkey) != 1:
        EVP_PKEY_free(pkey)
        raise RuntimeError("DigestSignInit failed")
    siglen = ctypes.c_size_t(0)
    msgbuf = (ctypes.c_ubyte * len(msg))(*msg)
    EVP_DigestSign(ctx, None, ctypes.byref(siglen), msgbuf, len(msg))
    sig = (ctypes.c_ubyte * siglen.value)()
    if EVP_DigestSign(ctx, sig, ctypes.byref(siglen), msgbuf, len(msg)) != 1:
        EVP_MD_CTX_free(ctx)
        EVP_PKEY_free(pkey)
        raise RuntimeError("DigestSign failed")
    out = bytes(sig[:siglen.value])
    EVP_MD_CTX_free(ctx)
    EVP_PKEY_free(pkey)
    return out


def verify_message(msg: bytes, sig: bytes, pub: bytes) -> bool:
    lib = _libcrypto()
    if lib is None:
        return False
    EVP_PKEY_new_raw_public_key = lib.EVP_PKEY_new_raw_public_key
    EVP_PKEY_new_raw_public_key.restype = ctypes.c_void_p
    EVP_PKEY_new_raw_public_key.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
    EVP_PKEY_free = lib.EVP_PKEY_free
    EVP_PKEY_free.argtypes = [ctypes.c_void_p]
    EVP_MD_CTX_new = lib.EVP_MD_CTX_new
    EVP_MD_CTX_new.restype = ctypes.c_void_p
    EVP_MD_CTX_free = lib.EVP_MD_CTX_free
    EVP_MD_CTX_free.argtypes = [ctypes.c_void_p]
    EVP_DigestVerifyInit = lib.EVP_DigestVerifyInit
    EVP_DigestVerifyInit.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    EVP_DigestVerifyInit.restype = ctypes.c_int
    EVP_DigestVerify = lib.EVP_DigestVerify
    EVP_DigestVerify.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t, ctypes.POINTER(ctypes.c_ubyte), ctypes.c_size_t]
    EVP_DigestVerify.restype = ctypes.c_int
    EVP_PKEY_ED25519 = 1087
    keybuf = (ctypes.c_ubyte * len(pub))(*pub)
    pkey = EVP_PKEY_new_raw_public_key(EVP_PKEY_ED25519, None, keybuf, len(pub))
    if not pkey:
        return False
    ctx = EVP_MD_CTX_new()
    if EVP_DigestVerifyInit(ctx, None, None, None, pkey) != 1:
        EVP_MD_CTX_free(ctx)
        EVP_PKEY_free(pkey)
        return False
    sigbuf = (ctypes.c_ubyte * len(sig))(*sig)
    msgbuf = (ctypes.c_ubyte * len(msg))(*msg)
    rc = EVP_DigestVerify(ctx, sigbuf, len(sig), msgbuf, len(msg))
    EVP_MD_CTX_free(ctx)
    EVP_PKEY_free(pkey)
    return rc == 1


def _state_path() -> Path:
    return _data_dir() / STATE_FILE


def _load_state() -> dict:
    p = _state_path()
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_state(state: dict) -> None:
    _state_path().write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def generate_license(machine_id_target: str, tenant: str, branch: str, role: str,
                    label: str, duration: str) -> str:
    priv = _load_private_key()
    if priv is None:
        raise RuntimeError("private key not found; see KEYGEN STEPS")
    if len(priv) != 32:
        raise RuntimeError("private key must be 32 bytes")
    now = datetime.now().astimezone()
    if duration == "month":
        exp = now + timedelta(days=30)
    elif duration == "3months":
        exp = now + timedelta(days=90)
    elif duration == "year":
        exp = now + timedelta(days=365)
    else:
        exp = None
    payload = {
        "machine_id": machine_id_target,
        "tenant": tenant,
        "branch": branch,
        "role": role,
        "label": label,
        "issued_at": now.isoformat(timespec="seconds"),
        "expires_at": exp.isoformat(timespec="seconds") if exp else None,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = sign_message(canonical, priv)
    return _b64(canonical) + "." + _b64(sig)


def verify_license(blob: str):
    try:
        parts = blob.strip().split(".")
        if len(parts) != 2:
            return False, "كود الترخيص غير صالح", None
        payload_bytes = _unb64(parts[0])
        sig = _unb64(parts[1])
        payload = json.loads(payload_bytes.decode("utf-8"))
    except Exception:
        return False, "كود الترخيص غير صالح", None

    try:
        if not verify_message(payload_bytes, sig, _public_key_bytes()):
            return False, "التوقيع غير صالح", None
    except Exception:
        return False, "التوقيع غير صالح", None

    if payload.get("machine_id") != machine_id():
        return False, "الجهاز لا يطابق الترخيص", None

    state = _load_state()
    last_date = state.get("last_date")
    now = datetime.now().astimezone()
    issued_at = datetime.fromisoformat(payload["issued_at"])
    if issued_at.tzinfo is None:
        issued_at = issued_at.astimezone()
    if now < issued_at:
        return False, "ساعة النظام غير صحيحة", None
    if last_date:
        try:
            ld = datetime.fromisoformat(last_date)
            if ld.tzinfo is None:
                ld = ld.astimezone()
            if now < ld:
                return False, "تم التلاعب بساعة النظام", None
        except Exception:
            pass

    exp = payload.get("expires_at")
    if exp:
        try:
            ed = datetime.fromisoformat(exp)
            if ed.tzinfo is None:
                ed = ed.astimezone()
            if now > ed:
                return False, "الترخيص منتهي", None
        except Exception:
            return False, "الترخيص منتهي", None

    state["last_date"] = now.isoformat(timespec="seconds")
    _save_state(state)
    return True, "ok", payload


def apply_license_text(text: str):
    ok, reason, payload = verify_license(text)
    if not ok:
        return False, reason
    (_data_dir() / LICENSE_FILE).write_text(text.strip(), encoding="utf-8")
    return True, "تم تطبيق الترخيص"


def apply_license_file(path: str):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except Exception as exc:
        return False, f"تعذر قراءة الملف: {exc}"
    return apply_license_text(text)


def current_license() -> str | None:
    p = _data_dir() / LICENSE_FILE
    if p.is_file():
        return p.read_text(encoding="utf-8").strip()
    return None


def license_status():
    lic = current_license()
    if not lic:
        return False, "لا يوجد ترخيص", None
    return verify_license(lic)


# ---------------------------------------------------------------------------
# أكواد التفعيل أونلاين (نفس دوال السحابة اللي الموبايل بيستخدمها)
# ---------------------------------------------------------------------------

CREATE_PATH = "/rest/v1/rpc/create_activation_code"
LIST_PATH = "/rest/v1/rpc/list_activation_codes"
REVOKE_PATH = "/rest/v1/rpc/revoke_activation_code"

ROLE_LABELS = (("owner", "مالك"), ("staff", "موظف"), ("customer", "عميل"))
ROLE_BY_CODE = dict(ROLE_LABELS)
DURATIONS = (("30 يوم", 30), ("3 شهور", 90), ("سنة", 365), ("بدون انتهاء", None))
STATUS_LABELS = {"active": "شغال", "expired": "منتهي", "revoked": "ملغي"}

_settings_wrapped: set[int] = set()
_main_wrapped: set[int] = set()
_defer_running = False


def _log(*parts) -> None:
    try:
        print("[licensing]", *parts, file=sys.stderr, flush=True)
    except Exception:
        pass


def _sync_module():
    module = sys.modules.get("hossgaming.sync_client")
    if module is not None:
        return module
    try:
        from . import sync_client as module  # noqa: PLC0415
        return module
    except Exception:
        return None


def _client(db):
    module = _sync_module()
    if module is None or db is None:
        return None
    try:
        return module.active_client_for(db) or module.SyncClient(db)
    except Exception as exc:
        _log("could not build the sync client:", exc)
        return None


def _session_token(client) -> str:
    try:
        return str(client.meta("session_token") or "").strip()
    except Exception:
        return ""


def _error_text(payload) -> str:
    if isinstance(payload, dict):
        for key in ("message", "hint", "details", "error"):
            value = payload.get(key)
            if value:
                return str(value)
        return ""
    return str(payload or "")


def _owner_call(db, path: str, body: dict | None = None):
    """نداء دالة المالك على السحابة. بيرجع (ok, message, payload)."""
    client = _client(db)
    if client is None:
        return False, "المزامنة مش متظبطة على الجهاز ده.", None
    try:
        configured = bool(client.configured)
    except Exception:
        configured = False
    if not configured:
        return False, "المزامنة مش متظبطة. اضبط المشروع في الإعدادات الأول.", None
    token = _session_token(client)
    if not token:
        return False, "الجهاز مش متفعل أونلاين. فعّل الجهاز بكود الأول.", None
    payload_body = dict(body or {})
    payload_body["p_token"] = token
    try:
        status, payload = client._call_with_auth_recovery(path, payload_body)
    except Exception as exc:  # noqa: BLE001 — شبكة أو إعدادات
        return False, "مش قادر أوصل للسحابة: " + type(exc).__name__, None
    if status in (200, 201):
        return True, "", payload
    text = _error_text(payload)
    if status == 401:
        return False, "السحابة رفضت الطلب (401). راجع مفتاح المشروع أو أعد التفعيل.", None
    if "invalid or expired owner token" in text:
        return False, "صلاحية المالك انتهت. أعد تفعيل النسخة.", None
    return False, "السحابة رفضت الطلب" + ((": " + text) if text else ""), None


def create_code(db, label: str, role: str = "staff", days=30, max_devices: int = 1):
    """بينشئ كود تفعيل. بيرجع (code, message) — الكود بيظهر مرة واحدة بس."""
    expires = None
    if days:
        expires = (datetime.now(timezone.utc) + timedelta(days=int(days))).isoformat(timespec="seconds")
    ok, message, payload = _owner_call(db, CREATE_PATH, {
        "p_label": label or "",
        "p_role": role,
        "p_expires_at": expires,
        "p_max_devices": int(max_devices),
    })
    if not ok:
        return None, message
    text = str(payload or "").strip().strip('"')
    if not text:
        return None, "السحابة مبعتتش الكود."
    return text, ""


def list_codes(db):
    ok, message, payload = _owner_call(db, LIST_PATH, {})
    if not ok:
        return None, message
    rows = payload if isinstance(payload, list) else []
    return rows, ""


def revoke_code(db, code_id: str):
    ok, message, _payload = _owner_call(db, REVOKE_PATH, {"p_id": str(code_id)})
    if not ok:
        return False, message
    return True, ""


# ---------------------------------------------------------------------------
# الواجهة: تبويب «ترخيص أوفلاين» + شاشة «الأكواد» (للمالك بس)
# ---------------------------------------------------------------------------


def _is_owner(page) -> bool:
    try:
        user = getattr(page, "user", None) or getattr(page.window(), "user", None)
        owner = getattr(user, "is_owner", False)
        return bool(owner() if callable(owner) else owner)
    except RuntimeError:
        return False
    except Exception:
        return False


def _short_date(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "بدون انتهاء"
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).strftime("%Y-%m-%d")
    except Exception:
        return text[:10]


def _build_codes_tab():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QAbstractItemView, QApplication, QComboBox, QHBoxLayout, QHeaderView,
        QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
        QTableWidgetItem, QVBoxLayout, QWidget,
    )

    class CodesTab(QWidget):
        COLUMNS = ("العنوان", "الدور", "الحالة", "الأجهزة", "ينتهي")

        def __init__(self, page):
            super().__init__(page)
            self.page = page
            self._build()
            self.refresh()

        def db(self):
            return getattr(self.page, "db", None)

        def _build(self):
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)

            intro = QLabel(
                "الكود بيفتح جهاز واحد، أو أكتر لو حددت العدد. "
                "الكود بيظهر مرة واحدة بس، فانسخه قبل ما تقفل الشاشة."
            )
            intro.setWordWrap(True)
            layout.addWidget(intro)

            form = QHBoxLayout()
            self.label_edit = QLineEdit(self)
            self.label_edit.setPlaceholderText("عنوان الكود (اختياري)")
            form.addWidget(self.label_edit, 2)
            self.role_box = QComboBox(self)
            for role, text in ROLE_LABELS:
                self.role_box.addItem(text, role)
            self.role_box.setCurrentIndex(1)
            form.addWidget(self.role_box)
            self.duration_box = QComboBox(self)
            for text, days in DURATIONS:
                self.duration_box.addItem(text, days)
            form.addWidget(self.duration_box)
            self.devices_box = QSpinBox(self)
            self.devices_box.setRange(1, 50)
            self.devices_box.setToolTip("عدد الأجهزة اللي تقدر تستخدم الكود")
            form.addWidget(self.devices_box)
            layout.addLayout(form)

            create_btn = QPushButton("إنشاء كود", self)
            create_btn.setProperty("kind", "primary")
            create_btn.clicked.connect(self.create)
            layout.addWidget(create_btn)

            self.code_out = QLineEdit(self)
            self.code_out.setReadOnly(True)
            self.code_out.setPlaceholderText("الكود الجديد هيظهر هنا")
            self.code_out.setStyleSheet("font-size:15px;font-weight:700;")
            layout.addWidget(self.code_out)

            copy_btn = QPushButton("نسخ الكود", self)
            copy_btn.clicked.connect(self.copy_code)
            layout.addWidget(copy_btn)

            self.status = QLabel("", self)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)

            self.table = QTableWidget(0, len(self.COLUMNS), self)
            self.table.setHorizontalHeaderLabels(list(self.COLUMNS))
            self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
            self.table.verticalHeader().setVisible(False)
            self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.table.setMinimumHeight(160)
            layout.addWidget(self.table)

            self.count_label = QLabel("", self)
            layout.addWidget(self.count_label)

            row = QHBoxLayout()
            refresh_btn = QPushButton("تحديث القائمة", self)
            refresh_btn.clicked.connect(self.refresh)
            row.addWidget(refresh_btn)
            self.revoke_btn = QPushButton("إلغاء الكود المحدد", self)
            self.revoke_btn.setProperty("kind", "danger")
            self.revoke_btn.clicked.connect(self.revoke_selected)
            row.addWidget(self.revoke_btn)
            layout.addLayout(row)

        def create(self):
            role = self.role_box.currentData()
            days = self.duration_box.currentData()
            devices = int(self.devices_box.value())
            self.status.setText("جاري إنشاء الكود...")
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                code, message = create_code(
                    self.db(), self.label_edit.text().strip(), role, days, devices
                )
            finally:
                QApplication.restoreOverrideCursor()
            if not code:
                self.code_out.clear()
                self.status.setText(message or "فشل إنشاء الكود.")
                return
            self.code_out.setText(code)
            self.code_out.selectAll()
            self.status.setText("تم إنشاء الكود. انسخه الآن — مش هيظهر تاني.")
            self.refresh()

        def copy_code(self):
            text = self.code_out.text().strip()
            if not text:
                self.status.setText("مفيش كود جديد للنسخ.")
                return
            QApplication.clipboard().setText(text)
            self.status.setText("تم نسخ الكود.")

        def selected_id(self):
            row = self.table.currentRow()
            if row < 0:
                return None
            item = self.table.item(row, 0)
            return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

        def revoke_selected(self):
            code_id = self.selected_id()
            if not code_id:
                self.status.setText("اختار كود من القائمة الأول.")
                return
            answer = QMessageBox.question(
                self, "إلغاء الكود",
                "إلغاء الكود ده هيقفل كل الأجهزة اللي اتفعلت بيه. تكمل؟",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                ok, message = revoke_code(self.db(), code_id)
            finally:
                QApplication.restoreOverrideCursor()
            self.status.setText("تم إلغاء الكود." if ok else (message or "فشل الإلغاء."))
            if ok:
                self.refresh()

        def refresh(self):
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                rows, message = list_codes(self.db())
            finally:
                QApplication.restoreOverrideCursor()
            self.table.setRowCount(0)
            if rows is None:
                self.count_label.setText("")
                self.status.setText(message or "مش قادر أجيب الأكواد.")
                return
            for row in rows:
                index = self.table.rowCount()
                self.table.insertRow(index)
                first = QTableWidgetItem(str(row.get("label") or "—"))
                first.setData(Qt.ItemDataRole.UserRole, str(row.get("id") or ""))
                self.table.setItem(index, 0, first)
                role = str(row.get("role") or "")
                self.table.setItem(index, 1, QTableWidgetItem(ROLE_BY_CODE.get(role, role)))
                status = str(row.get("status") or "")
                self.table.setItem(index, 2, QTableWidgetItem(STATUS_LABELS.get(status, status)))
                used = row.get("devices_used") or 0
                total = row.get("max_devices") or 1
                self.table.setItem(index, 3, QTableWidgetItem(f"{used} / {total}"))
                self.table.setItem(index, 4, QTableWidgetItem(_short_date(row.get("expires_at"))))
            self.count_label.setText(f"عدد الأكواد: {len(rows)}")

    return CodesTab


CodesTab = _build_codes_tab()


def _build_offline_tab():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
        QPushButton, QTextEdit, QVBoxLayout, QWidget,
    )

    class OfflineTab(QWidget):
        def __init__(self, page):
            super().__init__(page)
            self.page = page
            layout = QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(10)

            intro = QLabel(
                "الترخيص الأوفلاين ملف موقّع، بيشتغل من غير إنترنت. "
                "ابعت معرّف الجهاز للمالك وهو يبعتلك الترخيص."
            )
            intro.setWordWrap(True)
            layout.addWidget(intro)

            self.id_label = QLabel("", self)
            self.id_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.id_label.setStyleSheet("font-size:15px;font-weight:700;")
            layout.addWidget(self.id_label)

            copy_btn = QPushButton("نسخ معرّف الجهاز", self)
            copy_btn.clicked.connect(self.copy_id)
            layout.addWidget(copy_btn)

            self.status = QLabel("", self)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)

            self.text = QTextEdit(self)
            self.text.setPlaceholderText("الصق كود الترخيص هنا")
            self.text.setMinimumHeight(90)
            layout.addWidget(self.text)

            row = QHBoxLayout()
            apply_btn = QPushButton("تطبيق الترخيص", self)
            apply_btn.setProperty("kind", "primary")
            apply_btn.clicked.connect(self.apply)
            row.addWidget(apply_btn)
            import_btn = QPushButton("استيراد ملف .lic", self)
            import_btn.clicked.connect(self.import_file)
            row.addWidget(import_btn)
            layout.addLayout(row)

            self.refresh()

        def refresh(self):
            self.id_label.setText(f"معرّف الجهاز: {machine_id()}")
            self.status.setText(self._status_text())

        def _status_text(self) -> str:
            if not current_license():
                return "مفيش ترخيص أوفلاين على الجهاز."
            ok, reason, payload = license_status()
            if not ok:
                return "الترخيص مش شغال: " + str(reason)
            role = ROLE_BY_CODE.get(str(payload.get("role") or ""), str(payload.get("role") or ""))
            return (f"الترخيص شغال — الدور: {role} — "
                    f"ينتهي: {_short_date(payload.get('expires_at'))}")

        def copy_id(self):
            QApplication.clipboard().setText(machine_id())
            self.status.setText("تم نسخ معرّف الجهاز.")

        def apply(self):
            text = self.text.toPlainText().strip()
            if not text:
                self.status.setText("الصق كود الترخيص الأول.")
                return
            ok, message = apply_license_text(text)
            self.status.setText(message)
            if ok:
                self.text.clear()
                self.refresh()

        def import_file(self):
            path, _filter = QFileDialog.getOpenFileName(
                self, "استيراد ترخيص", "", "License (*.lic);;All (*)"
            )
            if not path:
                return
            ok, message = apply_license_file(path)
            self.status.setText(message)
            if ok:
                self.refresh()

    return OfflineTab


OfflineTab = _build_offline_tab()


def _build_card():
    from PySide6.QtWidgets import QFrame, QLabel, QTabWidget, QVBoxLayout

    class LicensingCard(QFrame):
        def __init__(self, page):
            super().__init__(page)
            self.page = page
            layout = QVBoxLayout(self)
            layout.setContentsMargins(16, 16, 16, 16)
            layout.setSpacing(10)

            heading = QLabel("الترخيص", self)
            heading.setStyleSheet("font-size:15px;font-weight:700;")
            layout.addWidget(heading)

            parts = ["دور الحساب المحلي: " + ("مالك" if _is_owner(page) else "موظف")]
            client = _client(getattr(page, "db", None))
            try:
                cloud_role = str(client.meta("role") or "") if client is not None else ""
            except Exception:
                cloud_role = ""
            if cloud_role:
                parts.append("دور التفعيل السحابي: " + ROLE_BY_CODE.get(cloud_role, cloud_role))
            else:
                parts.append("الجهاز مش متفعل أونلاين")
            role_line = QLabel(" — ".join(parts), self)
            role_line.setWordWrap(True)
            layout.addWidget(role_line)

            tabs = QTabWidget(self)
            self.offline = OfflineTab(page)
            tabs.addTab(self.offline, "ترخيص أوفلاين")
            self.codes = None
            if _is_owner(page):
                self.codes = CodesTab(page)
                tabs.insertTab(0, self.codes, "الأكواد")
                tabs.setCurrentIndex(0)
            layout.addWidget(tabs)

    return LicensingCard


LicensingCard = _build_card()


def _build_lock_dialog():
    from PySide6.QtWidgets import (
        QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton,
        QTextEdit, QVBoxLayout,
    )

    class LicenseLockDialog(QDialog):
        def __init__(self, parent, reason: str):
            super().__init__(parent)
            self.applied_ok = False
            self.setWindowTitle("الترخيص")
            self.setMinimumWidth(520)
            self.setModal(True)
            layout = QVBoxLayout(self)
            layout.setContentsMargins(20, 20, 20, 20)
            layout.setSpacing(10)

            title = QLabel("الترخيص مش صالح", self)
            title.setStyleSheet("font-size:16px;font-weight:700;")
            layout.addWidget(title)

            info = QLabel(
                f"السبب: {reason}\nمعرّف الجهاز: {machine_id()}", self
            )
            info.setWordWrap(True)
            layout.addWidget(info)

            copy_btn = QPushButton("نسخ معرّف الجهاز", self)
            copy_btn.clicked.connect(lambda: QApplication.clipboard().setText(machine_id()))
            layout.addWidget(copy_btn)

            self.text = QTextEdit(self)
            self.text.setPlaceholderText("الصق كود الترخيص هنا")
            layout.addWidget(self.text)

            row = QHBoxLayout()
            import_btn = QPushButton("استيراد ملف .lic", self)
            import_btn.clicked.connect(self.import_file)
            row.addWidget(import_btn)
            apply_btn = QPushButton("تطبيق الترخيص", self)
            apply_btn.setProperty("kind", "primary")
            apply_btn.clicked.connect(self.apply)
            row.addWidget(apply_btn)
            layout.addLayout(row)

            self.status = QLabel("", self)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)

            exit_btn = QPushButton("خروج من البرنامج", self)
            exit_btn.clicked.connect(self.reject)
            layout.addWidget(exit_btn)

        def _applied(self, ok: bool, message: str):
            self.status.setText(message)
            if ok:
                self.applied_ok = True
                self.accept()

        def apply(self):
            text = self.text.toPlainText().strip()
            if not text:
                self.status.setText("الصق كود الترخيص الأول.")
                return
            self._applied(*apply_license_text(text))

        def import_file(self):
            path, _filter = QFileDialog.getOpenFileName(
                self, "استيراد ترخيص", "", "License (*.lic);;All (*)"
            )
            if not path:
                return
            self._applied(*apply_license_file(path))

    return LicenseLockDialog


LicenseLockDialog = _build_lock_dialog()


# ---------------------------------------------------------------------------
# التركيب: كارت الإعدادات + الاختصار + القفل عند الفتح
# ---------------------------------------------------------------------------


def startup_state():
    """(ok, reason) لحالة الترخيص عند فتح البرنامج."""
    if not current_license():
        return True, ""
    ok, reason, _payload = license_status()
    return ok, "" if ok else str(reason)


def guard_login(parent) -> bool:
    """بيمنع الدخول لو فيه ترخيص أوفلاين مش صالح."""
    if getattr(parent, "_licensing_checked", False):
        return True
    parent._licensing_checked = True
    ok, reason = startup_state()
    if ok:
        return True
    _log("license rejected at open:", reason)
    try:
        dialog = LicenseLockDialog(parent, reason)
        dialog.exec()
        if dialog.applied_ok:
            return True
        parent.reject()
    except Exception as exc:
        _log("lock dialog failed:", exc)
    return False


def _guard_window(window) -> bool:
    ok, reason = startup_state()
    if ok:
        return True
    _log("license rejected after login:", reason)
    try:
        dialog = LicenseLockDialog(window, reason)
        dialog.exec()
        if dialog.applied_ok:
            return True
        window.close()
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.quit()
    except Exception as exc:
        _log("window lock failed:", exc)
    return False


def _host_layout(page):
    from PySide6.QtWidgets import QScrollArea
    area = next(iter(page.findChildren(QScrollArea)), None)
    host = area.widget() if area is not None else page
    return host.layout() if host is not None else None


def _append(page):
    existing = getattr(page, "_licensing_card", None)
    if existing is not None:
        return existing
    try:
        layout = _host_layout(page)
        if layout is None:
            _log("no layout on the settings page")
            return None
        card = LicensingCard(page)
        index = layout.count()
        if index and layout.itemAt(index - 1).spacerItem() is not None:
            index -= 1
        layout.insertWidget(index, card)
        page._licensing_card = card
        return card
    except Exception as exc:
        _log("append failed:", exc)
        return None


def _wrap_settings(cls) -> bool:
    original_init = cls.__dict__.get("__init__")
    if not callable(original_init):
        return False

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        _append(self)

    __init__.__licensing__ = True
    cls.__init__ = __init__
    _settings_wrapped.add(id(cls))
    return True


def _wrap_main_window(cls) -> bool:
    original_init = cls.__dict__.get("__init__")
    if not callable(original_init):
        return False

    def __init__(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            shortcut = QShortcut(QKeySequence("Ctrl+L"), self)
            shortcut.activated.connect(lambda: _open_dialog(self))
            self._licensing_shortcut = shortcut
        except Exception as exc:
            _log("shortcut failed:", exc)
        try:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(1200, lambda: _guard_window(self))
        except Exception as exc:
            _log("guard timer failed:", exc)

    __init__.__licensing__ = True
    cls.__init__ = __init__
    _main_wrapped.add(id(cls))
    return True


def _defer() -> None:
    global _defer_running
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QApplication
    except Exception:
        return
    if QApplication.instance() is None or _defer_running:
        return
    _defer_running = True
    attempts = {"n": 0}

    def retry():
        global _defer_running
        attempts["n"] += 1
        install()
        settings = sys.modules.get("hossgaming.pages.settings")
        page_cls = getattr(settings, "SettingsPage", None) if settings is not None else None
        main = sys.modules.get("hossgaming.main_window")
        window_cls = getattr(main, "MainWindow", None) if main is not None else None
        settings_ok = page_cls is not None and id(page_cls) in _settings_wrapped
        main_ok = window_cls is not None and id(window_cls) in _main_wrapped
        if (settings_ok and main_ok) or attempts["n"] >= 40:
            _defer_running = False
            return
        QTimer.singleShot(100, retry)

    QTimer.singleShot(50, retry)


def install() -> int:
    """بيركّب كارت الترخيص على صفحة الإعدادات والقفل على النافذة الرئيسية."""
    import importlib

    for name in ("hossgaming.pages.settings", "hossgaming.main_window"):
        if name in sys.modules:
            continue
        try:
            importlib.import_module(name)
        except Exception as exc:  # noqa: BLE001 — نفس أسلوب باقي الطبقات
            _log("could not import", name, exc)
    settings_ok = False
    main_ok = False
    settings = sys.modules.get("hossgaming.pages.settings")
    page_cls = getattr(settings, "SettingsPage", None) if settings is not None else None
    if page_cls is not None and "__init__" in page_cls.__dict__:
        if id(page_cls) in _settings_wrapped or getattr(
            page_cls.__dict__["__init__"], "__licensing__", False
        ):
            settings_ok = True
        else:
            settings_ok = _wrap_settings(page_cls)
    main = sys.modules.get("hossgaming.main_window")
    window_cls = getattr(main, "MainWindow", None) if main is not None else None
    if window_cls is not None:
        if id(window_cls) in _main_wrapped:
            main_ok = True
        else:
            main_ok = _wrap_main_window(window_cls)
    if not (settings_ok and main_ok):
        _defer()
    return 1 if (settings_ok or main_ok) else 0


def _open_dialog(parent):
    try:
        from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QLineEdit,
            QPushButton, QComboBox, QTextEdit, QHBoxLayout, QFileDialog, QMessageBox)
        from PySide6.QtCore import Qt
        dlg = QDialog(parent)
        dlg.setWindowTitle("ترخيص أوفلاين")
        dlg.resize(520, 420)
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel(f"معرّف الجهاز: {machine_id()}"))
        copy_btn = QPushButton("نسخ معرّف الجهاز")
        copy_btn.clicked.connect(lambda: __import__('PySide6.QtWidgets', fromlist=['QApplication']).QApplication.clipboard().setText(machine_id()))
        lay.addWidget(copy_btn)
        lay.addWidget(QLabel("الترخيص (لصق أو استيراد ملف):"))
        text = QTextEdit()
        lay.addWidget(text)
        row = QHBoxLayout()
        imp = QPushButton("استيراد .lic")
        def do_import():
            p, _ = QFileDialog.getOpenFileName(dlg, "استيراد ترخيص", "", "License (*.lic);;All (*)")
            if p:
                ok, msg = apply_license_file(p)
                QMessageBox.information(dlg, "الترخيص", msg)
        imp.clicked.connect(do_import)
        row.addWidget(imp)
        applyb = QPushButton("تطبيق")
        def do_apply():
            ok, msg = apply_license_text(text.toPlainText())
            QMessageBox.information(dlg, "الترخيص", msg)
        applyb.clicked.connect(do_apply)
        row.addWidget(applyb)
        lay.addLayout(row)

        # generation (owner only if private key present)
        lay.addWidget(QLabel("توليد ترخيص (يتطلب license_private.key):"))
        mid = QLineEdit(); mid.setPlaceholderText("معرّف الجهاز المستهدف")
        lay.addWidget(mid)
        role = QComboBox(); role.addItems(["owner", "staff", "customer"])
        lay.addWidget(role)
        dur = QComboBox(); dur.addItems(["month", "3months", "year", "lifetime"])
        lay.addWidget(dur)
        lbl = QLineEdit(); lbl.setPlaceholderText("عنوان")
        lay.addWidget(lbl)
        gen = QPushButton("توليد")
        def do_gen():
            try:
                blob = generate_license(mid.text().strip(), "tenant", "branch", role.currentText(), lbl.text().strip(), dur.currentText())
                text.setPlainText(blob)
                (_data_dir() / (mid.text().strip() + ".lic")).write_text(blob, encoding="utf-8")
                QMessageBox.information(dlg, "الترخيص", "تم التوليد (بدون انتهاء إن اخترت lifetime)")
            except Exception as exc:
                QMessageBox.warning(dlg, "خطأ", str(exc))
        gen.clicked.connect(do_gen)
        lay.addWidget(gen)
        dlg.exec()
    except Exception as exc:
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(parent, "الترخيص", str(exc))
        except Exception:
            pass
