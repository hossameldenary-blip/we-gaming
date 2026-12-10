"""Cloud publishing: the cashier PC pushes a live snapshot to WE Gaming Cloud.

The desktop app stays the only writer.  Every ``intervalSeconds`` it reads its
own SQLite database, builds a small JSON summary (no passwords, no employee
salaries, no customer phones) and POSTs it to the hosted gateway, so the owner
can watch the same numbers from a phone.

Configured by ``data\\cloud.json``, next to the database::

    {"enabled": true,
     "url": "https://we-gaming-cloud.qoder.site",
     "key": "<the ingest key for this branch>",
     "intervalSeconds": 20,
     "branchName": "الفرع الرئيسي"}

One key = one branch.  A centre with three branches runs three installs (or
three databases) and gives each its own key.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QWidget

CONFIG = "cloud.json"
LOG = "cloud.log"
SCHEMA = 1
CURRENCY = "ج.م"
APP_VERSION = "2.5.7 beta"
LOW_STOCK = 5
HTTP_TIMEOUT = 12
STALE_SECONDS = 90

_engines: list["_Engine"] = []
_wrapped: set[int] = set()


# ------------------------------------------------------------------ snapshot

def _money(value) -> float:
    try:
        from .money import money_float
        return money_float(value)
    except Exception:
        try:
            return round(float(value or 0.0), 2)
        except (TypeError, ValueError):
            return 0.0


def _day_of(value) -> str:
    return str(value or "")[:10]


def _hour_of(value) -> str:
    text = str(value or "")
    return text[11:13] if len(text) >= 13 else ""


def _seconds_since(text: str, now: datetime) -> int:
    try:
        moment = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return 0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=now.tzinfo)
    return max(0, int((now - moment).total_seconds()))


def _rows(conn: sqlite3.Connection, sql: str, params=()) -> list[dict]:
    cursor = conn.execute(sql, params)
    columns = [d[0] for d in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def _elapsed(session: dict, now: datetime) -> int:
    """Seconds a running session has been open, honouring paused/resumed time."""
    base = int(session["accumulated_seconds"] or 0)
    anchor = session["resumed_at"] or session["started_at"]
    return base + _seconds_since(anchor, now)


def build_snapshot(conn: sqlite3.Connection, branch_name: str) -> dict:
    """Read everything the phone shows, straight from the live database."""
    now = datetime.now().astimezone()
    today = now.strftime("%Y-%m-%d")
    window_start = (now - timedelta(days=13)).strftime("%Y-%m-%d")

    devices_raw = _rows(
        conn,
        "select id, name, category, hourly_rate, maintenance, is_active"
        " from devices where is_archived = 0 order by sort_order, name",
    )
    open_sessions = _rows(
        conn,
        "select id, device_id, customer_name, hourly_rate, charge, started_at, resumed_at,"
        " accumulated_seconds from sessions where status <> 'ended' order by started_at",
    )
    by_device = {row["device_id"]: row for row in open_sessions if row["device_id"]}

    devices = []
    for device in devices_raw:
        session = by_device.get(device["id"])
        if device["maintenance"]:
            status = "maintenance"
        elif not device["is_active"]:
            status = "offline"
        elif session:
            status = "active"
        else:
            status = "idle"
        devices.append({
            "name": str(device["name"]),
            "category": str(device["category"] or ""),
            "status": status,
            "hourly_rate": _money(device["hourly_rate"]),
            "elapsed_seconds": _elapsed(session, now) if session else 0,
            "charge": _money(session["charge"]) if session else 0.0,
            "customer_name": str(session["customer_name"] or "") if session else "",
        })

    names = {device["id"]: str(device["name"]) for device in devices_raw}
    sessions = [{
        "device_name": names.get(row["device_id"], ""),
        "customer_name": str(row["customer_name"] or ""),
        "started_at": str(row["started_at"] or ""),
        "elapsed_seconds": _elapsed(row, now),
        "hourly_rate": _money(row["hourly_rate"]),
        "charge": _money(row["charge"]),
    } for row in open_sessions]

    totals = _rows(
        conn,
        "select count(*) as n, sum(total) as revenue, sum(cost_total) as cost from sales"
        " where status = 'completed' and substr(created_at, 1, 10) = ?",
        (today,),
    )[0]

    cash = _rows(
        conn,
        "select kind, sum(amount) as total from cash_movements"
        " where substr(created_at, 1, 10) = ? group by kind",
        (today,),
    )
    cash_in = sum(_money(row["total"]) for row in cash if row["kind"] != "withdraw")
    cash_out = sum(_money(row["total"]) for row in cash if row["kind"] == "withdraw")

    sales = [{
        "invoice_no": str(row["invoice_no"] or ""),
        "created_at": str(row["created_at"] or ""),
        "total": _money(row["total"]),
        "source": str(row["source"] or ""),
        "payment_method": str(row["payment_method"] or ""),
        "user_name": str(row["display_name"] or ""),
    } for row in _rows(
        conn,
        "select s.invoice_no, s.created_at, s.total, s.source, s.payment_method, u.display_name"
        " from sales s left join shifts h on h.id = s.shift_id"
        " left join users u on u.id = h.user_id"
        " where s.status = 'completed' and substr(s.created_at, 1, 10) = ?"
        " order by s.created_at desc limit 120",
        (today,),
    )]

    daily = [{
        "day": _day_of(row["day"]),
        "revenue": _money(row["revenue"]),
        "sales_count": int(row["n"] or 0),
    } for row in _rows(
        conn,
        "select substr(created_at, 1, 10) as day, sum(total) as revenue, count(*) as n"
        " from sales where status = 'completed' and substr(created_at, 1, 10) >= ?"
        " group by day order by day",
        (window_start,),
    )]

    hourly = [{
        "hour": _hour_of(row["hour"]),
        "revenue": _money(row["revenue"]),
    } for row in _rows(
        conn,
        "select substr(created_at, 12, 2) as hour, sum(total) as revenue from sales"
        " where status = 'completed' and substr(created_at, 1, 10) = ? group by hour order by hour",
        (today,),
    ) if _hour_of(row["hour"])]

    stock = [{
        "name": str(row["name"]),
        "quantity": int(row["quantity"] or 0),
        "selling_price": _money(row["selling_price"]),
        "category": str(row["category"] or ""),
    } for row in _rows(
        conn,
        "select name, quantity, selling_price, category from products"
        " where is_active = 1 and track_stock = 1 and quantity <= ? order by quantity, name limit 300",
        (LOW_STOCK,),
    )]

    shift_rows = _rows(
        conn,
        "select h.opened_at, h.opening_cash, h.expected_cash, h.actual_cash, h.status,"
        " u.display_name from shifts h left join users u on u.id = h.user_id"
        " where h.status = 'open' order by h.id desc limit 1",
    )
    shift = {}
    if shift_rows:
        row = shift_rows[0]
        shift = {
            "user_name": str(row["display_name"] or ""),
            "opened_at": str(row["opened_at"] or ""),
            "opening_cash": _money(row["opening_cash"]),
            "expected_cash": _money(row["expected_cash"]),
            "actual_cash": _money(row["actual_cash"]),
            "status": str(row["status"] or ""),
        }

    opened_today = _rows(
        conn,
        "select count(*) as n from sessions where substr(started_at, 1, 10) = ?",
        (today,),
    )[0]["n"]

    revenue = _money(totals["revenue"])
    cost = _money(totals["cost"])
    return {
        "schema": SCHEMA,
        "branch_name": branch_name,
        "currency": CURRENCY,
        "online_at": now.isoformat(timespec="seconds"),
        "app_version": APP_VERSION,
        "today": {
            "date": today,
            "revenue": revenue,
            "sales_count": int(totals["n"] or 0),
            "cash_in": _money(cash_in),
            "cash_out": _money(cash_out),
            "cost": cost,
            "profit": _money(revenue - cost),
            "sessions_opened": int(opened_today or 0),
            "active_devices": sum(1 for d in devices if d["status"] == "active"),
            "total_devices": len(devices),
        },
        "devices": devices,
        "sessions": sessions,
        "sales": sales,
        "stock": stock,
        "days": daily,
        "hours": hourly,
        "shift": shift,
    }


# -------------------------------------------------------------------- config

def _config(data_dir: Path):
    path = data_dir / CONFIG
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not raw.get("enabled"):
        return None
    url = str(raw.get("url") or "").strip().rstrip("/")
    key = str(raw.get("key") or "").strip()
    if not url.startswith("https://") or len(key) < 24:
        return None
    try:
        interval = int(raw.get("intervalSeconds") or 20)
    except (TypeError, ValueError):
        interval = 20
    branch = str(raw.get("branchName") or "الفرع الرئيسي").strip()[:80]
    return url, key, max(10, interval), branch


class _Engine(QObject):
    def __init__(self, window, data_dir: Path, config) -> None:
        super().__init__(window)
        self.window = window
        self.data = data_dir
        self.url, self.key, interval, self.branch = config
        self._last: tuple[bool, str] | None = None
        self._busy = False
        self._sent_at = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(interval * 1000)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        # the status line is owned by the sync module when it is running too
        self._watch = QTimer(self)
        self._watch.setInterval(2000)
        self._watch.timeout.connect(self._drain)
        self._watch.start()
        self.tick()

    # ---------------------------------------------------------------- sending

    def tick(self) -> None:
        if self._busy:
            return
        try:
            payload = json.dumps(
                {"key": self.key, "snapshot": build_snapshot(self.window.db._conn, self.branch)},
                ensure_ascii=False,
            ).encode("utf-8")
            pending = self.data / "cloud-pending.json"
            pending.write_bytes(payload)
        except Exception as exc:
            self._note(f"snapshot failed: {exc!r}")
            self._last = (False, repr(exc))
            return
        self._busy = True
        threading.Thread(target=self._send, args=(payload,), daemon=True).start()

    def _send(self, payload: bytes) -> None:
        request = urllib.request.Request(
            f"{self.url}/functions/v1/app?action=ingest",
            data=payload,
            method="POST",
            headers={
                "content-type": "application/json",
                # the gateway treats a write from a non-browser client as
                # cross-origin unless it presents the site's own origin
                "origin": self.url,
                "user-agent": f"WE-Gaming/{APP_VERSION}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
                body = response.read(400).decode("utf-8", "replace")
            self._last = (True, f"HTTP {response.status} {body[:120]}")
            try:
                (self.data / "cloud-pending.json").unlink(missing_ok=True)
            except OSError:
                pass
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read(200).decode("utf-8", "replace")
            except Exception:
                pass
            self._last = (False, f"HTTP {exc.code} {detail[:160]}")
        except Exception as exc:
            self._last = (False, repr(exc))

    def _drain(self) -> None:
        result, self._last = self._last, None
        if result is None:
            return
        self._busy = False
        ok, detail = result
        if ok:
            self._sent_at = time.time()
            self._note("snapshot sent")
        else:
            self._note(f"send failed: {detail}")
        self._badge("أونلاين" if ok else "أونلاين: متوقف")

    # ------------------------------------------------------------------ chrome

    def _badge(self, text: str) -> None:
        bar = getattr(self.window, "_glass_bar", None)
        brand = getattr(bar, "brand", None) if bar is not None else None
        if brand is None or not callable(getattr(brand, "setText", None)):
            return
        if getattr(self.window, "_sync_badge", False):
            return  # the viewer label matters more than the online dot
        if self._sent_at:
            stamp = time.strftime("%H:%M", time.localtime(self._sent_at))
            brand.setText(f"{text} — آخر إرسال {stamp}")
        else:
            brand.setText(text)
        brand.setVisible(True)

    def _note(self, message: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
        try:
            log = self.data / LOG
            previous = log.read_text(encoding="utf-8").splitlines()[-199:] if log.is_file() else []
            log.write_text("\n".join([*previous, line.rstrip()]) + "\n", encoding="utf-8")
        except OSError:
            pass


def _db_path(db) -> Path | None:
    try:
        row = db._conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return Path(row[2]) if row and row[2] else None


def start(window) -> None:
    """Start publishing for a freshly built main window, if cloud.json says so."""
    path = _db_path(getattr(window, "db", None))
    if path is None:
        return
    config = _config(path.parent)
    if config is None:
        return
    if _engines:
        _engines[0].window = window  # re-login: follow the new window
        _engines[0].tick()
        return
    _engines.append(_Engine(window, path.parent, config))


def restart(window) -> None:
    """Re-read cloud.json and start over — the settings page calls this."""
    for engine in _engines:
        engine._timer.stop()
        engine._watch.stop()
        engine.setParent(None)
        engine.deleteLater()
    _engines.clear()
    start(window)


def install() -> None:
    """Hook ``start`` onto the app's main window constructor."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _wrapped or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            start(self)
        except Exception:
            pass

    cls.__init__ = __init__  # type: ignore[method-assign]
    _wrapped.add(id(cls))
