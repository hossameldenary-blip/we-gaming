"""التثبيت الجديد يفتح برنامج فاضي فعلًا: مفيش أجهزة نماذج ولا أصناف تجريبية ولا ترابيزات ولا حسابات جاهزة.

البايتات المشحونة بتبذّر بيانات تجريبية أول ما تلاقي الجداول فاضية: ``Database.initialize``
بينادي ``_ensure_devices`` (جهاز 1..N بسعر 25) و``_ensure_products`` (كانز/مياه/سناكس)
و``_migrate`` (ترابيزة 1..N + حساب owner/emp بكلمات سر جاهزة) و``CafePage._ensure_tables``
(ترابيزة لكل جهاز). على جهاز جديد كان بيطلع أسماء ومحلات مالهاش لازمة.

الحماية: بنسجل حالة الجداول ``users/devices/products/cafe_tables`` قبل ما initialize يشتغل.
لو الأربعة فاضيين يبقى الملف لسه مولود وكل اللي ج بعده بذرة → تتمسح. ولو المحل لسه ما عملش
بيعة ولا جلسة بنمسح بس الصفوف اللي تطابق توقيع البذرة بالظبط. ولو فيه تاريخ شغل — ما بنلمسش حاجة.
"""

from __future__ import annotations

import sys

_TABLES = ("users", "devices", "products", "cafe_tables")
_SEED_PRODUCTS = (("كانز", 1.5, 3.0), ("مياه", 0.5, 1.5), ("سناكس", 2.0, 4.0))
_wrapped: set[int] = set()


def _empty_state(conn) -> dict:
    """جدول فاضي أو مش موجود — الاتنين معناهم «السطر اللي جاي بعده بذرة»."""
    state = {}
    for table in _TABLES:
        try:
            state[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]) == 0
        except Exception:
            state[table] = True
    return state


def _has_history(conn) -> bool:
    """محل اتبايع فيه فعلًا — داته ما بتلمسش."""
    try:
        sales = int(conn.execute("SELECT COUNT(*) FROM sales").fetchone()[0])
        sessions = int(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
    except Exception:
        return True
    return sales > 0 or sessions > 0


def _reset_sequence(conn) -> None:
    try:
        conn.execute(
            "DELETE FROM sqlite_sequence "
            "WHERE name IN ('users','devices','products','cafe_tables')"
        )
    except Exception:  # الجدول بيظهر مع أول autoincrement بس
        pass


def _wipe_bootstrap(conn, empty: dict) -> int:
    brand = all(empty.values())
    quiet = not _has_history(conn)  # ملف لسه ما شافش بيعة — أي بذرة قديمة عليه بذرة
    removed = 0
    if brand:
        for table in _TABLES:
            removed += conn.execute(f"DELETE FROM {table}").rowcount
        _reset_sequence(conn)
        conn.commit()
        return removed
    if empty["users"] and quiet:
        # حسابات owner/emp بكلمة سر جاهزة — أحسن شاشة «أنشئ حساب المالك»
        removed += conn.execute("DELETE FROM users").rowcount
    if quiet or empty["devices"]:
        removed += conn.execute(
            "DELETE FROM devices WHERE name LIKE 'جهاز %' AND hourly_rate = 25"
        ).rowcount
    if quiet or empty["products"]:
        marks = ",".join(["(?, ?, ?)"] * len(_SEED_PRODUCTS))
        flat = [value for row in _SEED_PRODUCTS for value in row]
        removed += conn.execute(
            f"DELETE FROM products WHERE (name, purchase_price, selling_price) IN ({marks})",
            flat,
        ).rowcount
    if quiet or empty["cafe_tables"]:
        removed += conn.execute(
            "DELETE FROM cafe_tables WHERE name LIKE 'ترابيزة %'"
        ).rowcount
    if removed:
        _reset_sequence(conn)
    conn.commit()
    return removed


def install() -> None:
    from . import db as db_module

    Database = getattr(db_module, "Database", None)
    initialize = getattr(Database, "initialize", None)
    if initialize is None or id(initialize) in _wrapped:
        return
    _wrapped.add(id(initialize))

    def patched_initialize(self):
        conn = getattr(self, "_conn", None)
        empty = _empty_state(conn) if conn is not None else {}
        initialize(self)
        if not any(empty.values()):
            return
        try:
            _wipe_bootstrap(self._conn, empty)
        except Exception as exc:  # التجميل ما يكسرش فتح القاعدة
            print(f"[fresh] demo wipe skipped: {exc}", file=sys.stderr)

    patched_initialize.fresh_wrapped = True
    Database.initialize = patched_initialize

    try:
        import importlib

        cafe = importlib.import_module("hossgaming.pages.cafe")
    except Exception:
        return
    page = getattr(cafe, "CafePage", None)
    original = getattr(page, "_ensure_tables", None) if page else None
    if original is None or getattr(original, "fresh_wrapped", False):
        return

    def _ensure_tables(self, *args, **kwargs):
        try:
            if not _has_history(self.db._conn):
                return None  # محل لسه ما اشتغلش — متخترعش ترابيزات من نفسك
        except Exception:
            pass
        return original(self, *args, **kwargs)

    _ensure_tables.fresh_wrapped = True
    page._ensure_tables = _ensure_tables
