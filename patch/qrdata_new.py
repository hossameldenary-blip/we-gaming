"""تحديث 2.3: طبقة بيانات نظام QR الذكي (hossgaming.qrdata).

الميزة اختيارية بالكامل: القفل الرئيسي ``qr_enabled`` قيمته الافتراضية «مقفل»،
ومفيش أي سطر بيتكتب ولا أي خدمة بتشتغل وهو مقفول. الشغل هنا بيانات بس —
مافيش واجهة ولا سيرفر ولا طباعة؛ دول طبقات فوق الطبقة دي.

اللي الموديول ده بيضمنه:

* **جداول جديدة مضافا بس**: ``qr_sessions`` و``qr_orders`` و``qr_order_items``
  و``qr_print_jobs`` — بنسخة احتياطية قبل الترحيل وبسطر في ``schema_migrations``
  ومرة واحدة لكل قاعدة. مافيش جدول قديم اتغيّر ولا عامود اتلمس.
* **مافيش مسار تاني للمخزون أو الفاتورة**: الطلب المقبول بيتسجّل على حساب
  الأوضة عن طريق ``Database.add_device_tab_item`` بتاعة البرنامج نفسها، فهي
  اللي بتتحقق من الكمية وبتخصم المخزون، وقفل الأوضة (``_close_device_tab_with_sale``)
  هو اللي بيحوّلها لفاتورة ``sales`` — يعني «لعب + منتجات» في فاتورة واحدة
  من غير أي احتساب مزدوج.
* **QR مربوط بالجلسة مش بالأوضة**: التوكن عشوائي 22 بايت (~176 بت) ومخزّن
  بـ UNIQUE، وكل توكن ليها سطر جلسة؛ القفل بيحوّل حالته ``expired`` بدون أي حذف.
* **منع التكرار**: مفتاح من جهة البايعة ``client_ref`` متخزّن ومربوط بالجلسة
  بـ UNIQUE، فإعادة إرسال نفس الطلب (شبكة اتقطعت مثلاً) بترجع نفس رقم الطلب
  بدل ما تسجّل طلبين.
* **الأسعار من الداتابيز**: أي سعر يجي من الموبايل بيتجاهل؛ البند بيتسعير
  من ``products`` لحظة التسجيل.
* **سجل العمليات**: كل حدث (إنشاء/إبطال/وصول/قبول/رفض/تعديل/إلغاء/طباعة فاشلة
  /محاولة مرفوضة) بيتسجل في ``activity_events`` الموجودة أصلاً.

الأرقام اللي بتتحسب للتقارير = الطلبات اللي اتسجلت على حساب الأوضة فعلاً؛
المرفوض والملغي مش مبيعات. والمبلغ ده أصله داخل إيراد الجلسة في ``sales``،
فالتقرير بتاع QR بيُعرض «ضمن فواتير الجلسات» ومبيتجمعش فوقها.
"""
from __future__ import annotations

import secrets
import sys
from datetime import datetime

MODULE_NAME = "qrdata"
MIGRATION_NAME = "qr-2.3-sessions-orders"
TOKEN_BYTES = 22
MAX_LINES_PER_ORDER = 30
MAX_NOTE_CHARS = 240
MIN_ENTROPY_BYTES = 16

SESSION_ACTIVE = "active"
SESSION_EXPIRED = "expired"

ORDER_NEW = "new"
ORDER_ACCEPTED = "accepted"
ORDER_PREPARING = "preparing"
ORDER_READY = "ready"
ORDER_DELIVERED = "delivered"
ORDER_REJECTED = "rejected"
ORDER_CANCELLED = "cancelled"
ORDER_STATUSES = (ORDER_NEW, ORDER_ACCEPTED, ORDER_PREPARING, ORDER_READY,
                  ORDER_DELIVERED, ORDER_REJECTED, ORDER_CANCELLED)

# اللي بيتاحتسب مبيع فعلي في التقارير (اترحّل لحساب الأوضة).
SOLD_STATUSES = (ORDER_ACCEPTED, ORDER_PREPARING, ORDER_READY, ORDER_DELIVERED)
# اللي لسه محتاج تصرف من الموظف قبل قفل الأوضة.
PENDING_STATUSES = (ORDER_NEW,)

TRANSITIONS: dict[str, tuple[str, ...]] = {
    ORDER_NEW: (ORDER_ACCEPTED, ORDER_REJECTED, ORDER_CANCELLED),
    ORDER_ACCEPTED: (ORDER_PREPARING, ORDER_READY, ORDER_DELIVERED,
                     ORDER_CANCELLED, ORDER_REJECTED),
    ORDER_PREPARING: (ORDER_READY, ORDER_DELIVERED, ORDER_CANCELLED),
    ORDER_READY: (ORDER_DELIVERED, ORDER_CANCELLED),
    # التسليم بيرجع بس طالما حساب الأوضة لسه مفتوح؛ بعد الفاتورة اتحوّلت
    # فالتعديل بيحصل من شاشة القفل نفسها مش من طلب QR.
    ORDER_DELIVERED: (ORDER_CANCELLED,),
    ORDER_REJECTED: (),
    ORDER_CANCELLED: (),
}

# الوضع الافتراضي لكل إعدادات QR — القراءة بـ ``qr_setting`` بترجع القيمة دي
# لو المفتاح مش موجود، فما بنكتبش صفوف ابتداري في ``app_settings``.
QR_DEFAULTS: dict[str, str] = {
    "qr_enabled": "0",
    "qr_print_enabled": "1",
    "qr_print_mode": "manual",           # auto | manual | none
    "qr_print_on_open": "1",
    "qr_print_copies": "1",
    "qr_print_paper": "80mm",            # 58mm | 80mm | A4
    "qr_printer_name": "",               # فاضي = نفس طابعة الفاتورة
    "qr_show_in_card": "1",
    "qr_approval_mode": "manual",        # manual | auto
    "qr_sound_enabled": "1",
    "qr_sound_name": "order",
    "qr_desktop_alerts": "1",
    "qr_order_alerts": "1",
    "qr_print_alerts": "1",
    "qr_port": "8760",
    "qr_bind_host": "0.0.0.0",
    "qr_public_host": "",                # بيتظبط من طبقة الشبكة بالعنوان المحلي
    "qr_rate_per_minute": "20",
    "qr_max_body_kb": "64",
    "qr_log_denials": "1",
}

SCHEMA: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS qr_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        device_id INTEGER NOT NULL,
        session_id INTEGER,
        token TEXT NOT NULL UNIQUE,
        url TEXT NOT NULL,
        state TEXT NOT NULL DEFAULT 'active',
        branch TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL,
        ended_at TEXT,
        end_reason TEXT NOT NULL DEFAULT '',
        created_by INTEGER,
        created_by_name TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE INDEX IF NOT EXISTS idx_qr_sessions_device ON qr_sessions(device_id, state)",
    """CREATE TABLE IF NOT EXISTS qr_orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        qr_session_id INTEGER NOT NULL,
        device_id INTEGER NOT NULL,
        session_id INTEGER,
        client_ref TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'new',
        note TEXT NOT NULL DEFAULT '',
        total REAL NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        approved_at TEXT,
        approved_by INTEGER,
        approved_by_name TEXT NOT NULL DEFAULT '',
        closed_reason TEXT NOT NULL DEFAULT '',
        UNIQUE (qr_session_id, client_ref),
        FOREIGN KEY (qr_session_id) REFERENCES qr_sessions(id)
    )""",
    "CREATE INDEX IF NOT EXISTS idx_qr_orders_device ON qr_orders(device_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_qr_orders_created ON qr_orders(created_at DESC)",
    """CREATE TABLE IF NOT EXISTS qr_order_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        qr_order_id INTEGER NOT NULL,
        product_id INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        unit_price REAL NOT NULL,
        line_total REAL NOT NULL,
        tab_item_id INTEGER,
        posted_at TEXT,
        stock_error TEXT NOT NULL DEFAULT '',
        FOREIGN KEY (qr_order_id) REFERENCES qr_orders(id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS idx_qr_items_order ON qr_order_items(qr_order_id)",
    """CREATE TABLE IF NOT EXISTS qr_print_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        qr_session_id INTEGER,
        token TEXT NOT NULL DEFAULT '',
        printer TEXT NOT NULL DEFAULT '',
        paper TEXT NOT NULL DEFAULT '',
        copies INTEGER NOT NULL DEFAULT 1,
        mode TEXT NOT NULL DEFAULT 'auto',
        state TEXT NOT NULL DEFAULT 'queued',
        error TEXT NOT NULL DEFAULT '',
        attempts INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS idx_qr_print_state ON qr_print_jobs(state, created_at DESC)",
)

_migrated: set[int] = set()
_installed = False


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def now() -> datetime:
    return datetime.now()


def stamp() -> str:
    return now().isoformat(timespec="seconds")


def _carry_marks(wrapped, original) -> None:
    for name, value in vars(original).items():
        if name.startswith("_"):
            setattr(wrapped, name, value)


def _rows_to_dicts(rows) -> list[dict]:
    return [dict(row) for row in rows]


# --------------------------------------------------------------------------
# الترحيل


def has_qr_tables(db) -> bool:
    try:
        names = {str(row[0]) for row in db._conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
    except Exception:
        return False
    return {"qr_sessions", "qr_orders", "qr_order_items", "qr_print_jobs"} <= names


def ensure_schema(db) -> bool:
    """ينشئ جداول QR مرة واحدة لكل قاعدة، بعد نسخة احتياطية. يرجّع True لو طبق."""
    if id(db) in _migrated or has_qr_tables(db):
        _migrated.add(id(db))
        return False
    _migrated.add(id(db))
    try:
        from . import premium

        premium.create_backup(db)
    except Exception as exc:
        # الجداول كلها IF NOT EXISTS وجديدة بالكامل، فالفشل هنا مسامح.
        _log("backup before QR migration failed:", exc)
    connection = db._conn
    connection.execute("BEGIN IMMEDIATE")
    try:
        for statement in SCHEMA:
            connection.execute(statement)
        premium = sys.modules.get("hossgaming.premium")
        if premium is not None:
            premium._record_migration(db, MIGRATION_NAME)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    _log(f"created QR tables ({MIGRATION_NAME})")
    return True


def rollback_schema(db) -> None:
    """رجوع اختياري وقت الفحص: بيمسح جداول QR بس، من غير أي data قديم."""
    connection = db._conn
    connection.execute("BEGIN IMMEDIATE")
    try:
        for table in ("qr_print_jobs", "qr_order_items", "qr_orders", "qr_sessions"):
            connection.execute(f"DROP TABLE IF EXISTS {table}")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    _migrated.discard(id(db))


# --------------------------------------------------------------------------
# الإعدادات


def qr_setting(db, key: str, default: str | None = None) -> str:
    ensure_schema(db)
    row = db._conn.execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    if row is not None:
        return str(row[0])
    if default is not None:
        return default
    return QR_DEFAULTS.get(key, "")


def qr_bool(db, key: str) -> bool:
    return qr_setting(db, key).strip().lower() in ("1", "true", "yes", "on")


def qr_int(db, key: str) -> int:
    try:
        return int(float(qr_setting(db, key)))
    except (TypeError, ValueError):
        try:
            return int(float(QR_DEFAULTS.get(key, "0")))
        except (TypeError, ValueError):
            return 0


def set_qr_settings(db, values: dict[str, object]) -> None:
    ensure_schema(db)
    db._conn.executemany(
        "INSERT INTO app_settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [(str(key), str(value)) for key, value in values.items()],
    )
    db._conn.commit()


def qr_enabled(db) -> bool:
    """المفتاح الرئيسي: وهو مقفول مافيش خدمة QR بتشتغل خالص."""
    return qr_bool(db, "qr_enabled")


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def build_url(db, token: str) -> str:
    host = qr_setting(db, "qr_public_host").strip() or "127.0.0.1"
    port = qr_int(db, "qr_port") or 8760
    if host.startswith("http://") or host.startswith("https://"):
        base = host.rstrip("/")
    else:
        base = f"http://{host}:{port}"
    return f"{base}/o/{token}"


# --------------------------------------------------------------------------
# السجل (activity_events الموجودة أصلاً)


def log_event(db, category: str, description: str, reference_type: str = "",
              reference_id: int | None = None, user=None) -> None:
    premium = sys.modules.get("hossgaming.premium")
    if premium is not None and hasattr(premium, "record_activity"):
        try:
            premium.record_activity(db, category, description, reference_type,
                                    reference_id, user)
            return
        except Exception as exc:
            _log("activity via premium failed:", exc)
    try:
        db._conn.execute(
            """INSERT INTO activity_events(
                created_at, category, description, reference_type, reference_id,
                user_id, username
            ) VALUES(?, ?, ?, ?, ?, ?, ?)""",
            (stamp(), category, description, reference_type, reference_id,
             getattr(user, "id", None),
             str(getattr(user, "display_name", "") or getattr(user, "username", "") or "")),
        )
        db._conn.commit()
    except Exception as exc:
        _log("activity insert failed:", exc)


def _user_id(user) -> int | None:
    value = getattr(user, "id", None)
    return int(value) if isinstance(value, int) or (
        value is not None and str(value).isdigit()) else None


def _user_name(user) -> str:
    return str(getattr(user, "display_name", "") or getattr(user, "username", "") or "")


# --------------------------------------------------------------------------
# جلسات QR


def create_session(db, device_id: int, session_id: int | None = None,
                   user=None, branch: str = "") -> dict:
    """جلسة QR جديدة للأوضة دي: توكن جديد وربط بالجلسة الحالية، والسابق بيبطل."""
    ensure_schema(db)
    device_id = int(device_id)
    for active in active_sessions_for_device(db, device_id):
        expire_session(db, int(active["id"]), reason="reopened", user=user,
                       audit=False)
    token = new_token()
    url = build_url(db, token)
    created = stamp()
    db._conn.execute("BEGIN IMMEDIATE")
    try:
        cur = db._conn.execute(
            """INSERT INTO qr_sessions(
                device_id, session_id, token, url, state, branch, created_at,
                created_by, created_by_name
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (device_id, session_id, token, url, SESSION_ACTIVE, branch, created,
             _user_id(user), _user_name(user)),
        )
        qr_session_id = int(cur.lastrowid)
        db._conn.commit()
    except Exception:
        db._conn.rollback()
        raise
    log_event(db, "qr", f"إنشاء QR لأوضة {device_name(db, device_id)}",
              "qr_session", qr_session_id, user)
    return {"id": qr_session_id, "device_id": device_id, "session_id": session_id,
            "token": token, "url": url, "state": SESSION_ACTIVE,
            "created_at": created, "branch": branch}


def active_sessions_for_device(db, device_id: int) -> list[dict]:
    ensure_schema(db)
    return _rows_to_dicts(db._conn.execute(
        "SELECT * FROM qr_sessions WHERE device_id = ? AND state = ? ORDER BY id",
        (int(device_id), SESSION_ACTIVE),
    ).fetchall())


def current_session(db, device_id: int) -> dict | None:
    rows = active_sessions_for_device(db, device_id)
    return rows[-1] if rows else None


def session_by_id(db, qr_session_id: int) -> dict | None:
    ensure_schema(db)
    row = db._conn.execute(
        "SELECT * FROM qr_sessions WHERE id = ?", (int(qr_session_id),)
    ).fetchone()
    return dict(row) if row is not None else None


def session_by_token(db, token: str) -> dict | None:
    """المدخل الوحيد لصفحة العميل: التوكن هو اللي يحدد الأوضة والجلسة."""
    ensure_schema(db)
    token = str(token or "").strip()
    if not token:
        return None
    row = db._conn.execute(
        "SELECT * FROM qr_sessions WHERE token = ?", (token,)
    ).fetchone()
    return dict(row) if row is not None else None


def session_is_active(db, qr_session_id: int) -> bool:
    ensure_schema(db)
    row = db._conn.execute(
        "SELECT state FROM qr_sessions WHERE id = ?", (int(qr_session_id),)
    ).fetchone()
    return row is not None and str(row[0]) == SESSION_ACTIVE


def expire_session(db, qr_session_id: int, reason: str = "closed", user=None,
                   audit: bool = True) -> None:
    """إبطال فوري للتوكن بدون أي حذف — الطلبات السابقة بتفضل موجودة."""
    ensure_schema(db)
    db._conn.execute(
        """UPDATE qr_sessions SET state = ?, ended_at = ?, end_reason = ?
           WHERE id = ? AND state = ?""",
        (SESSION_EXPIRED, stamp(), str(reason), int(qr_session_id), SESSION_ACTIVE),
    )
    db._conn.commit()
    if audit:
        row = db._conn.execute(
            "SELECT device_id, url FROM qr_sessions WHERE id = ?",
            (int(qr_session_id),),
        ).fetchone()
        device_id = int(row[0]) if row is not None else 0
        log_event(db, "qr",
                  f"إبطال QR لأوضة {device_name(db, device_id)} ({reason})",
                  "qr_session", int(qr_session_id), user)


def expire_device_sessions(db, device_id: int, reason: str = "closed",
                           user=None) -> int:
    count = 0
    for active in active_sessions_for_device(db, device_id):
        expire_session(db, int(active["id"]), reason=reason, user=user)
        count += 1
    return count


def device_name(db, device_id: int) -> str:
    try:
        row = db._conn.execute(
            "SELECT name FROM devices WHERE id = ?", (int(device_id),)
        ).fetchone()
    except Exception:
        return str(device_id)
    return str(row[0]) if row is not None else str(device_id)


def session_summary(db, qr_session_id: int) -> dict:
    """اللي محتاجه الكارت والحوار: الحالة + وقت الإنشاء + الرابط."""
    session = session_by_id(db, qr_session_id)
    if session is None:
        return {"state": "missing", "orders": 0, "pending": 0}
    counts = db._conn.execute(
        """SELECT COUNT(*) AS all_count,
                  COALESCE(SUM(CASE WHEN status IN (%s) THEN 1 ELSE 0 END), 0) AS pending_count
           FROM qr_orders WHERE qr_session_id = ?"""
        % ",".join("?" * len(PENDING_STATUSES)),
        (*PENDING_STATUSES, int(qr_session_id)),
    ).fetchone()
    return {**session,
            "orders": int(counts["all_count"] or 0),
            "pending": int(counts["pending_count"] or 0)}


# --------------------------------------------------------------------------
# الطلبات


class OrderError(Exception):
    """رفض طلب من جهة السيرفر: برسالة تفهمها صفحة العميل."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _product_row(db, product_id: int) -> dict | None:
    """الصنف من ``products`` بتاعة البرنامج؛ ``get_product`` بيرمي استثناء لو
    مش موجود، فمحاولة الوصول دي بترجع ``None`` بدل ما تكسر وصول الطلب."""
    try:
        row = db.get_product(product_id)
    except Exception:
        return None
    return None if row is None else dict(row)


def available_products(db) -> list[dict]:
    """قائمة المنيو اللي بترسم صفحة الطلب: أصناف نشطة فقط، والسعر من الداتابيز."""
    rows = []
    for raw in (db.list_products() or []):
        product = dict(raw)
        if not int(product.get("is_active") or 0):
            continue
        rows.append({
            "product_id": int(product["id"]),
            "name": str(product["name"]),
            "category": str(product.get("category") or ""),
            "unit_price": round(float(product["selling_price"]), 2),
            "available": int(product.get("quantity") or 0),
            "sale_unit": str(product.get("sale_unit") or ""),
        })
    return rows


def _resolve_lines(db, raw_lines) -> tuple[list[dict], list[str]]:
    """يقرأ الأصناف ويسعّرها من ``products``. أي سعر من المتصفح بيتجاهل.

    نفس الصنف متكرّر في الطلب بيتوحّد في سطر واحد بكمية واحدة — عشان كده
    إعادة إرسال الطلب بعد انقطاع شبكة ما بتعملش سطرين في حساب الأوضة.
    """
    wanted: dict[int, int] = {}
    order: list[int] = []
    problems: list[str] = []
    for entry in (raw_lines or []):
        try:
            product_id = int(entry.get("product_id"))
            quantity = int(entry.get("quantity"))
        except (AttributeError, TypeError, ValueError):
            problems.append("صنف غير صالح.")
            continue
        if quantity <= 0:
            problems.append("الكمية يجب أن تكون أكبر من صفر.")
            continue
        if product_id not in wanted:
            order.append(product_id)
        wanted[product_id] = wanted.get(product_id, 0) + quantity
    lines: list[dict] = []
    for product_id in order:
        quantity = wanted[product_id]
        if len(lines) >= MAX_LINES_PER_ORDER:
            problems.append("عدد الأصناف أكبر من المسموح.")
            break
        product = _product_row(db, product_id)
        if product is None:
            problems.append("صنف غير موجود في المنيو.")
            continue
        if not int(product.get("is_active") or 0):
            problems.append("الصنف مش متاح دلوقتي.")
            continue
        name = str(product["name"])
        available = int(product["quantity"] or 0)
        if available < quantity:
            problems.append(f"الكمية غير كافية: {name} (المتاح {max(available, 0)}).")
            continue
        from .money import money_float, multiply
        price = money_float(product["selling_price"])
        lines.append({"product_id": product_id, "product_name": name,
                      "quantity": quantity, "unit_price": price,
                      "line_total": money_float(multiply(price, quantity))})
    return lines, problems


def record_order(db, token: str, raw_lines, client_ref: str = "", note: str = "",
                 source: str = "phone") -> dict:
    """يسجّل طلب وارد. بيرجع دائماً ``status`` واحد من: created / duplicate /
    expired / invalid / empty — والرفض مش بيكتب أي سطر."""
    ensure_schema(db)
    session = session_by_token(db, token)
    if session is None:
        if qr_bool(db, "qr_log_denials"):
            log_event(db, "qr_security",
                      f"محاولة طلب بتوكن غير معروف ({source})")
        raise OrderError("invalid_token", "الرابط ده غير صالح.")
    if session["state"] != SESSION_ACTIVE:
        raise OrderError("session_expired", "SESSION EXPIRED")
    lines, problems = _resolve_lines(db, raw_lines)
    if not lines:
        raise OrderError("empty", problems[0] if problems else "مفيش أصناف صالحة.")
    client_ref = str(client_ref or "").strip()[:80]
    note = str(note or "").strip()[:MAX_NOTE_CHARS]
    total = round(sum(line["line_total"] for line in lines), 2)
    created = stamp()
    db._conn.execute("BEGIN IMMEDIATE")
    try:
        if client_ref:
            hit = db._conn.execute(
                "SELECT id, status FROM qr_orders WHERE qr_session_id = ? AND client_ref = ?",
                (int(session["id"]), client_ref),
            ).fetchone()
            if hit is not None:
                db._conn.rollback()
                return {"status": "duplicate", "order_id": int(hit[0]),
                        "session_id": int(session["id"]),
                        "device_id": int(session["device_id"]),
                        "total": total, "lines": lines, "problems": problems}
        cur = db._conn.execute(
            """INSERT INTO qr_orders(
                qr_session_id, device_id, session_id, client_ref, status, note,
                total, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (int(session["id"]), int(session["device_id"]), session["session_id"],
             client_ref, ORDER_NEW, note, total, created, created),
        )
        order_id = int(cur.lastrowid)
        db._conn.executemany(
            """INSERT INTO qr_order_items(
                qr_order_id, product_id, product_name, quantity, unit_price, line_total
            ) VALUES(?, ?, ?, ?, ?, ?)""",
            [(order_id, line["product_id"], line["product_name"], line["quantity"],
              line["unit_price"], line["line_total"]) for line in lines],
        )
        db._conn.commit()
    except Exception:
        db._conn.rollback()
        raise
    log_event(db, "qr_order",
              f"طلب QR جديد من أوضة {device_name(db, int(session['device_id']))} "
              f"({len(lines)} صنف، {total:.2f})", "qr_order", order_id)
    return {"status": "created", "order_id": order_id,
            "session_id": int(session["id"]),
            "device_id": int(session["device_id"]),
            "total": total, "lines": lines, "problems": problems}


def order_row(db, order_id: int) -> dict | None:
    ensure_schema(db)
    row = db._conn.execute(
        "SELECT * FROM qr_orders WHERE id = ?", (int(order_id),)
    ).fetchone()
    return dict(row) if row is not None else None


def order_items(db, order_id: int) -> list[dict]:
    ensure_schema(db)
    return _rows_to_dicts(db._conn.execute(
        "SELECT * FROM qr_order_items WHERE qr_order_id = ? ORDER BY id",
        (int(order_id),),
    ).fetchall())


def order_detail(db, order_id: int) -> dict | None:
    order = order_row(db, order_id)
    if order is None:
        return None
    order["items"] = order_items(db, order_id)
    order["room"] = device_name(db, int(order["device_id"]))
    return order


def list_orders(db, statuses: tuple[str, ...] = (), since_id: int = 0,
                limit: int = 200) -> list[dict]:
    """الطلبات للوحة «QR Live Orders» — الأحدث الأول، و``since_id`` للفول."""
    ensure_schema(db)
    sql = "SELECT * FROM qr_orders WHERE id > ?"
    args: list[object] = [int(since_id)]
    if statuses:
        sql += f" AND status IN ({','.join('?' * len(statuses))})"
        args.extend(statuses)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    return _rows_to_dicts(db._conn.execute(sql, args).fetchall())


def pending_orders_for_device(db, device_id: int) -> list[dict]:
    """اللي لسه ما اترحّلش لحساب الأوضة — اللي لازم الموظف يتصرف فيه قبل القفل."""
    ensure_schema(db)
    marks = ",".join("?" * len(PENDING_STATUSES))
    return _rows_to_dicts(db._conn.execute(
        f"""SELECT * FROM qr_orders
            WHERE device_id = ? AND status IN ({marks})
            ORDER BY id""",
        (int(device_id), *PENDING_STATUSES),
    ).fetchall())


def _mark_status(db, order_id: int, status: str, reason: str = "",
                 user=None) -> None:
    db._conn.execute(
        """UPDATE qr_orders SET status = ?, updated_at = ?, closed_reason = ?,
            approved_at = COALESCE(approved_at, ?), approved_by = ?, approved_by_name = ?
           WHERE id = ?""",
        (status, stamp(), str(reason or ""), stamp(), _user_id(user),
         _user_name(user), int(order_id)),
    )
    db._conn.commit()


def _room_accepts_posting(db, order: dict) -> tuple[bool, str]:
    """الأوضة لازم تكون لسه شغالة والجلستها لسه نشطة: منعاً إن طلب قديم
    يفتح حساب جديد لأوضة اتقفلت وفواتيرها اتحوّلت."""
    device_id = int(order["device_id"])
    session = session_by_id(db, int(order["qr_session_id"]))
    if session is None or str(session["state"]) != SESSION_ACTIVE:
        return False, "انتهت جلسة QR اللي طلبت منها"
    if db.get_open_device_tab(device_id) is not None:
        return True, ""
    running = db.get_open_session(device_id)
    if running is None:
        return False, "الأوضة مقفولة"
    bound = session.get("session_id")
    if bound not in (None, "") and int(running["id"]) != int(bound):
        return False, "الجلسة اللي اتربط بيها QR دي اتقفلت"
    return True, ""


def post_order_to_tab(db, order_id: int, user=None) -> dict:
    """يترحّل الطلب لحساب الأوضة عن طريق دالة البرنامج نفسها — فهي اللي
    بتتحقق من الكمية وبتخصم المخزون. صنف واحد اتخصم مرتين مستحيل:
    ``posted_at`` بيتكتب في نفس المعاملة ومافيش بند بيقرأ تاني."""
    ensure_schema(db)
    order = order_row(db, order_id)
    if order is None:
        raise OrderError("missing", "الطلب مش موجود.")
    if str(order["status"]) not in (ORDER_NEW, ORDER_ACCEPTED):
        return {"posted": 0, "failed": 0, "errors": [], "status": str(order["status"])}
    device_id = int(order["device_id"])
    ok, why = _room_accepts_posting(db, order)
    if not ok:
        log_event(db, "qr_order",
                  f"تعذّر ترحيل طلب QR: أوضة {device_name(db, device_id)} — {why}",
                  "qr_order", int(order_id), user)
        return {"posted": 0, "failed": len(order_items(db, order_id)),
                "status": ORDER_NEW, "errors": [], "error": why}
    posted = 0
    failed = 0
    errors: list[str] = []
    tab_id = 0
    for item in order_items(db, order_id):
        if item["posted_at"]:
            continue
        current = db.get_open_device_tab(device_id)
        before = int(db._conn.execute(
            "SELECT COALESCE(MAX(id), 0) FROM device_tab_items WHERE tab_id = ?",
            (int(current["id"]),) if current is not None else (0,),
        ).fetchone()[0])
        try:
            db.add_device_tab_item(device_id, int(item["product_id"]),
                                   int(item["quantity"]))
        except Exception as exc:
            failed += 1
            errors.append(f"{item['product_name']}: {exc}")
            db._conn.execute(
                "UPDATE qr_order_items SET stock_error = ? WHERE id = ?",
                (str(exc)[:200], int(item["id"])),
            )
            db._conn.commit()
            log_event(db, "qr_order",
                      f"رفض ترحيل صنف QR: {item['product_name']} — {exc}",
                      "qr_order_item", int(item["id"]), user)
            continue
        after = db.get_open_device_tab(device_id)
        linked_tab = int(after["id"]) if after is not None else (tab_id or 0)
        tab_id = tab_id or linked_tab
        new_row = db._conn.execute(
            """SELECT id FROM device_tab_items
               WHERE tab_id = ? AND product_id = ?
               ORDER BY (id > ?) DESC, id DESC LIMIT 1""",
            (linked_tab, int(item["product_id"]), before),
        ).fetchone()
        db._conn.execute(
            "UPDATE qr_order_items SET tab_item_id = ?, posted_at = ?, stock_error = '' WHERE id = ?",
            (int(new_row[0]) if new_row is not None else None, stamp(),
             int(item["id"])),
        )
        db._conn.commit()
        posted += 1
    if posted and str(order["status"]) == ORDER_NEW:
        # الصنف اتحط على حساب الأوضة، فالحالة لازم تتكتب معاه: مافيش طلب محمّل
        # وسايبه new لحد ما الجلسة تقفل والفاتورة تطلع.
        _mark_status(db, order_id, ORDER_ACCEPTED, "", user)
    return {"posted": posted, "failed": failed,
            "status": ORDER_ACCEPTED if posted else ORDER_NEW,
            "errors": errors, "tab_id": tab_id}


def set_order_status(db, order_id: int, status: str, user=None,
                     reason: str = "") -> dict:
    """تغيير حالة الطلب من جوه البرنامج. القبول = ترحيل لحساب الأوضة،
    والرفض/الإلغاء بعد الترحيل = رجاع للصنف عن طريق تعديل الطلبات الموجود."""
    ensure_schema(db)
    status = str(status)
    if status not in ORDER_STATUSES:
        raise OrderError("bad_status", "الحالة دي مش معروفة.")
    order = order_row(db, order_id)
    if order is None:
        raise OrderError("missing", "الطلب مش موجود.")
    current = str(order["status"])
    if current == status:
        return {"order_id": int(order_id), "status": status, "unchanged": True}
    if status not in TRANSITIONS.get(current, ()):
        raise OrderError("bad_transition",
                         f"ما ينفعش الانتقال من {current} إلى {status}.")
    result = {"order_id": int(order_id), "status": status, "posted": 0, "failed": 0}
    if status == ORDER_ACCEPTED:
        posted = post_order_to_tab(db, order_id, user)
        result.update(posted=posted["posted"], failed=posted["failed"])
        if not posted["posted"]:
            detail = posted.get("error") or (posted["errors"][0]
                                             if posted["errors"] else "")
            raise OrderError("not_posted",
                             "الطلب ما اتسجلش على حساب الأوضة"
                             + (f": {detail}" if detail else
                                " (كمية غير كافية أو الأوضة مقفولة)."))
        result["status"] = ORDER_ACCEPTED
    elif status in (ORDER_REJECTED, ORDER_CANCELLED):
        for item in order_items(db, order_id):
            if item["posted_at"] and item["tab_item_id"]:
                try:
                    revert = getattr(db, "edit_device_tab_item", None)
                    if revert is not None:
                        # بيمرجع الكمية للمخزون وبيسجّل السطر بصفر في order_edit_log
                        revert(int(item["tab_item_id"]), 0, _user_id(user),
                               f"QR {status}")
                    else:
                        db.remove_device_tab_item(int(item["tab_item_id"]))
                except Exception as exc:
                    log_event(db, "qr_order",
                              f"تعذّر رجاع صنف QR: {item['product_name']} — {exc}",
                              "qr_order_item", int(item["id"]), user)
                    raise OrderError("revert_failed", str(exc))
                db._conn.execute(
                    "UPDATE qr_order_items SET posted_at = NULL, tab_item_id = NULL WHERE id = ?",
                    (int(item["id"]),),
                )
                db._conn.commit()
    _mark_status(db, order_id, status, reason, user)
    log_event(db, "qr_order",
              f"حالة طلب QR {order_id}: {current} ← {status}"
              + (f" ({reason})" if reason else ""),
              "qr_order", int(order_id), user)
    return result


def apply_approval_policy(db, order_id: int) -> dict:
    """Auto Approval بيقبل الطلب تلقائياً لو كل الأصناف متاحة؛ Manual بيسيبه
    في قائمة الموظف. الرفض أو التعطل بيرجع الطلب لوضع ``new`` من غير خصم."""
    ensure_schema(db)
    if qr_setting(db, "qr_approval_mode") != "auto":
        return {"order_id": int(order_id), "auto": False}
    try:
        result = set_order_status(db, order_id, ORDER_ACCEPTED, user=None,
                                 reason="auto approval")
        result["auto"] = True
        return result
    except OrderError as exc:
        log_event(db, "qr_order",
                  f"قبول تلقائي لطلب QR {order_id} اتعطل: {exc.message}",
                  "qr_order", int(order_id))
        return {"order_id": int(order_id), "auto": False, "error": exc.code}


# --------------------------------------------------------------------------
# مهام الطباعة الفاشلة


def queue_print_job(db, qr_session_id: int | None, printer: str, paper: str,
                    copies: int, mode: str, state: str = "queued",
                    error: str = "") -> int:
    ensure_schema(db)
    session = session_by_id(db, qr_session_id) if qr_session_id else None
    created = stamp()
    cur = db._conn.execute(
        """INSERT INTO qr_print_jobs(
            qr_session_id, token, printer, paper, copies, mode, state, error,
            attempts, created_at, updated_at
        ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (qr_session_id, (session or {}).get("token", ""), printer, paper,
         int(copies), mode, state, error, 1 if state == "failed" else 0,
         created, created),
    )
    db._conn.commit()
    return int(cur.lastrowid)


def finish_print_job(db, job_id: int, ok: bool, error: str = "") -> None:
    ensure_schema(db)
    db._conn.execute(
        """UPDATE qr_print_jobs SET state = ?, error = ?, attempts = attempts + 1,
            updated_at = ? WHERE id = ?""",
        ("printed" if ok else "failed", str(error)[:300], stamp(), int(job_id)),
    )
    db._conn.commit()


def failed_print_jobs(db, limit: int = 50) -> list[dict]:
    ensure_schema(db)
    return _rows_to_dicts(db._conn.execute(
        "SELECT * FROM qr_print_jobs WHERE state = 'failed' ORDER BY id DESC LIMIT ?",
        (int(limit),),
    ).fetchall())


# --------------------------------------------------------------------------
# أرقام التقارير


def qr_stats(db, start_day: str = "", end_day: str = "") -> dict:
    """مبيعات QR الفعلية بس (اللي اترحّل لحساب الأوضة). المرفوض والملغي مش مبيعات،
    والمبلغ ده جوّه إيراد الجلسة في ``sales`` أصلاً — فده عرض تفصيلي مش مصدر تاني."""
    ensure_schema(db)
    where = "o.status IN (" + ",".join("?" * len(SOLD_STATUSES)) + ")"
    args: list[object] = list(SOLD_STATUSES)
    if start_day:
        where += " AND substr(o.created_at, 1, 10) >= ?"
        args.append(str(start_day))
    if end_day:
        where += " AND substr(o.created_at, 1, 10) <= ?"
        args.append(str(end_day))
    summary = db._conn.execute(
        f"""SELECT COUNT(*) AS orders, COALESCE(SUM(o.total), 0) AS revenue
            FROM qr_orders o WHERE {where}""",
        args,
    ).fetchone()
    counts = db._conn.execute(
        """SELECT status, COUNT(*) AS n FROM qr_orders
           WHERE status IN ('rejected', 'cancelled') GROUP BY status"""
    ).fetchall()
    products = db._conn.execute(
        f"""SELECT i.product_name AS name, SUM(i.quantity) AS qty,
                   ROUND(SUM(i.line_total), 2) AS total
            FROM qr_order_items i JOIN qr_orders o ON o.id = i.qr_order_id
            WHERE {where} AND i.posted_at IS NOT NULL
            GROUP BY i.product_name ORDER BY total DESC LIMIT 10""",
        args,
    ).fetchall()
    rooms = db._conn.execute(
        f"""SELECT o.device_id AS device_id, COALESCE(d.name, o.device_id) AS name,
                   COUNT(*) AS orders, ROUND(SUM(o.total), 2) AS total
            FROM qr_orders o LEFT JOIN devices d ON d.id = o.device_id
            WHERE {where} GROUP BY o.device_id ORDER BY total DESC LIMIT 10""",
        args,
    ).fetchall()
    orders = int(summary["orders"] or 0)
    revenue = round(float(summary["revenue"] or 0), 2)
    return {
        "orders": orders,
        "revenue": revenue,
        "average": round(revenue / orders, 2) if orders else 0.0,
        "rejected": int(next((c["n"] for c in counts if c["status"] == "rejected"), 0)),
        "cancelled": int(next((c["n"] for c in counts if c["status"] == "cancelled"), 0)),
        "top_products": _rows_to_dicts(products),
        "top_rooms": _rows_to_dicts(rooms),
        "active_sessions": int(db._conn.execute(
            "SELECT COUNT(*) FROM qr_sessions WHERE state = ?",
            (SESSION_ACTIVE,)).fetchone()[0] or 0),
        "print_failures": int(db._conn.execute(
            "SELECT COUNT(*) FROM qr_print_jobs WHERE state = 'failed'"
        ).fetchone()[0] or 0),
    }


def last_order_id(db) -> int:
    ensure_schema(db)
    return int(db._conn.execute(
        "SELECT COALESCE(MAX(id), 0) FROM qr_orders").fetchone()[0] or 0)


#: كل categories اللي بكتبها نظام الكود في ``activity_events`` الموجودة أصلاً.
QR_AUDIT_CATEGORIES = ("qr", "qr_session", "qr_order", "qr_print", "qr_server",
                       "qr_settings", "qr_security")


def qr_activity(db, start_day: str = "", end_day: str = "",
                limit: int = 200) -> list[dict]:
    """سجل عمليات الكود (الوقت + العملية + الموظف) من ``activity_events``."""
    ensure_schema(db)
    where = "category IN (" + ",".join("?" * len(QR_AUDIT_CATEGORIES)) + ")"
    args: list[object] = list(QR_AUDIT_CATEGORIES)
    if start_day:
        where += " AND substr(created_at, 1, 10) >= ?"
        args.append(str(start_day))
    if end_day:
        where += " AND substr(created_at, 1, 10) <= ?"
        args.append(str(end_day))
    args.append(max(1, int(limit)))
    rows = db._conn.execute(
        f"""SELECT created_at, category, description, username
            FROM activity_events WHERE {where}
            ORDER BY created_at DESC, id DESC LIMIT ?""",
        args,
    ).fetchall()
    return _rows_to_dicts(rows)


# --------------------------------------------------------------------------
# التركيب


def _patch_database() -> None:
    try:
        from .db import Database
    except Exception:
        return
    if getattr(Database.initialize, "_qrdata", False):
        return
    bootstrap = Database.initialize

    def initialize(self) -> None:
        bootstrap(self)
        try:
            ensure_schema(self)
        except Exception as exc:
            _log("QR schema skipped:", exc)

    _carry_marks(initialize, bootstrap)
    initialize._qrdata = True
    Database.initialize = initialize


def install() -> int:
    """يركّب طبقة البيانات. آمن لو اتنادى أكتر من مرة."""
    global _installed
    _patch_database()
    _installed = True
    _log("installed")
    return 1


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
