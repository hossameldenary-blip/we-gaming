"""سيرفر الطلب المحلي لشبكة الصالة (``hossgaming.qrnet``) — المرحلة ٣.

القواعد اللي الكود ده ملتزم بيها:

* المفتاح الرئيسي يحكم: ``qr_enabled`` مطفي → مافيش منفذ متفتح خالص ولا كتابة.
* التوكن في الرابط هو اللي يحدد الأوضة والفرع والجلسة. المتصفح ما بيبعتش رقم
  أوضة وما بيبعتش أسعار — السعر والكمية المتاحة بيتقرا من جدول ``products``
  داخل السيرفر لحظة التسجيل.
* الرد «تم» ما يخرجش للموبايل إلا بعد ما سطر الطلب يكون اتعملّه commit فعلًا؛
  أي خطأ يرجّع فشل صريح والموبايل يحتفظ بالسلة.
* صفحة العميل ما فيهاش أي بيانات admin: اسم الأوضة + الفرع + المنيو بس.
* وصلة البرنامج للقاعدة مربوطة بخيط الواجهة، فكل خيط خدمة بياخد وصلته الخاصة
  على نفس الملف (WAL + busy_timeout) — نفس الجداول، مافيش نسخة تانية من البيانات.
* القبول والترحيل لحساب الأوضة مش هنا: السيرفر يسجّل الطلب ويبعت إشارة
  ``order_arrived``، وطبقة الواجهة (المرحلة ٤) هي اللي تقبّل وترحّل.
"""

from __future__ import annotations

import html
import ipaddress
import json
import re
import socket
import sys
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path

MODULE_NAME = "qrnet"
APP_NAME = "WE GAMING"
FALLBACK_BRANCH = "الفرع الرئيسي"

MAX_REQUEST_LINE = 4 * 1024
MAX_HEADER_BYTES = 16 * 1024
DEFAULT_MAX_BODY_KB = 64
MAX_LINES_PER_POST = 30
SOCKET_TIMEOUT = 10.0
LISTEN_BACKLOG = 32
BIND_RETRY_SECONDS = 3.0
BIND_RETRY_LIMIT = 5
RATE_WINDOW_SECONDS = 60.0
MAX_TRACKED_IPS = 512
MAX_BODY_KB_LIMIT = 512
HARD_DRAIN_BYTES = 1024 * 1024

ROUTES = re.compile(r"^/o/([A-Za-z0-9_-]{8,80})(/menu|/order)?/?$")
_TOKEN_BLOB = re.compile(r"[A-Za-z0-9_-]{8,80}")


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def data():
    """طبقة البيانات؛ ``None`` معناها إن ميزة QR تركيباش أصلًا."""
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            from . import qrdata as module
        except Exception as exc:
            _log("qrdata unavailable:", exc)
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


# --------------------------------------------------------------------------
# HTTP خام (البايتات المشحونة مفيهاش http.server ولا socketserver)


def _send(client, status: int, body: bytes, content_type: str,
          extra: dict[str, str] | None = None) -> None:
    reasons = {200: "OK", 400: "Bad Request", 404: "Not Found",
               405: "Method Not Allowed", 410: "Gone", 413: "Payload Too Large",
               415: "Unsupported Media Type", 429: "Too Many Requests",
               500: "Internal Server Error", 503: "Service Unavailable"}
    head = [f"HTTP/1.1 {status} {reasons.get(status, 'Error')}",
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Cache-Control: no-store",
            "X-Content-Type-Options: nosniff",
            "Connection: close"]
    for key, value in (extra or {}).items():
        head.append(f"{key}: {value}")
    try:
        client.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)
    except OSError:
        pass


def _send_json(client, status: int, payload: dict) -> None:
    _send(client, status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
          "application/json; charset=utf-8")


def _send_html(client, status: int, markup: str) -> None:
    _send(client, status, markup.encode("utf-8"), "text/html; charset=utf-8")


def _send_text(client, status: int, text: str,
               extra: dict[str, str] | None = None) -> None:
    _send(client, status, text.encode("utf-8"), "text/plain; charset=utf-8", extra)


def _read_head(client):
    """يقرأ سطر الطلب والهيدرات. بيرجع ``(method, path, headers, tail)`` أو ``None``."""
    buffer = b""
    index = buffer.find(b"\r\n\r\n")
    while index < 0:
        if len(buffer) > MAX_HEADER_BYTES:
            return None
        chunk = client.recv(4096)
        if not chunk:
            return None
        buffer += chunk
        index = buffer.find(b"\r\n\r\n")
    head = buffer[:index]
    remainder = buffer[index + 4:]
    lines = head.decode("latin-1", "replace").split("\r\n")
    if not lines or len(lines[0]) > MAX_REQUEST_LINE:
        return None
    try:
        method, target, version = lines[0].split(" ", 2)
    except ValueError:
        return None
    method = method.upper()
    if method not in ("GET", "POST") or not version.startswith("HTTP/"):
        return None
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, _, value = line.partition(":")
            headers[key.strip().lower()] = value.strip()
    return method, target.split("?", 1)[0], headers, remainder


def _drain(client, remainder: bytes, length: int):
    """يقرا الجسم بالكامل — الرفض لازم يبعد بعد القراءة مش قبلها."""
    body = remainder
    while len(body) < length:
        chunk = client.recv(min(8192, length - len(body)))
        if not chunk:
            return None
        body += chunk
    return body[:length]


def _client_ip(sockname, headers: dict) -> str:
    forwarded = (headers or {}).get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(first))
        except ValueError:
            pass
    try:
        return str(sockname[0])
    except (IndexError, TypeError):
        return "unknown"


def _lan_ip() -> str:
    """عنوان الصالة المحلي من شبكة الجهاز نفسه — مافيش بايت بيخرج للإنترنت."""
    candidates: list[str] = []
    try:
        infos = socket.gethostbyname_ex(socket.gethostname())
        for address in list(infos[1]) + list(infos[2] if len(infos) > 2 else []):
            candidates.append(address)
    except OSError:
        pass
    for address in sorted(set(candidates)):
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.version == 4 and ip.is_private and not ip.is_loopback \
                and not ip.is_link_local:
            return str(ip)
    return "127.0.0.1"


# --------------------------------------------------------------------------
# صفحة العميل


_STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#070b16;color:#e8eefc;
background-image:radial-gradient(120% 55% at 50% -15%, #15233f 0%, #070b16 70%);
font-family:system-ui,'Segoe UI',Tahoma,sans-serif;padding-bottom:130px}
header{padding:18px 16px 12px;text-align:center;border-bottom:1px solid #1d2740}
.brand{font-size:12px;letter-spacing:5px;color:#22d3ee;font-weight:800}
.room{font-size:26px;font-weight:800;margin-top:6px;text-shadow:0 0 18px rgba(34,211,238,.45)}
.meta{color:#8b9bbd;font-size:13px;margin-top:6px}
main{padding:14px 12px;max-width:660px;margin:0 auto}
.cat{color:#e879f9;font-size:12px;font-weight:800;margin:18px 0 8px;letter-spacing:2px}
.item{background:#0f1626;border:1px solid #1d2740;border-radius:14px;padding:12px 14px;
display:flex;align-items:center;gap:12px;margin-bottom:8px}
.item.out{opacity:.45}
.nm{font-weight:600;flex:1}
.stock{color:#8b9bbd;font-size:12px;font-weight:400;margin-top:2px}
.price{color:#22d3ee;font-variant-numeric:tabular-nums;font-weight:800;white-space:nowrap}
.qty{display:flex;align-items:center;gap:8px}
.qty button{width:34px;height:34px;border-radius:10px;border:1px solid #263454;
background:#141d31;color:#e8eefc;font-size:18px;line-height:1}
.qty button:disabled{opacity:.35}
.qty span{min-width:20px;text-align:center;font-weight:800}
textarea{width:100%;background:#0f1626;border:1px solid #1d2740;border-radius:12px;
color:#e8eefc;padding:10px 12px;font:inherit;min-height:62px;margin-top:16px;resize:vertical}
.bar{position:fixed;left:0;right:0;bottom:0;background:#0b1220f8;border-top:1px solid #1d2740;
padding:12px 14px;display:flex;gap:12px;align-items:center}
.total{font-weight:800;color:#22d3ee;font-size:18px;white-space:nowrap}
.submit{flex:1;background:linear-gradient(90deg,#22d3ee,#e879f9);color:#06101f;border:0;
border-radius:14px;padding:14px;font-size:16px;font-weight:800}
.submit:disabled{opacity:.45}
.done{background:#0f1626;border:1px solid #34d399;border-radius:14px;padding:14px 16px;
margin-top:16px}
.done h3{margin:0 0 6px;color:#34d399;font-size:16px}
.done div{color:#c7f9e5}
.toast{position:fixed;top:12px;left:12px;right:12px;padding:12px 14px;border-radius:12px;
font-weight:700;display:none;z-index:9;max-width:636px;margin:0 auto}
.toast.ok{background:#09331f;color:#a7f3d0;display:block}
.toast.bad{background:#3a1220;color:#fecdd3;display:block}
.foot{text-align:center;color:#5d6c8c;font-size:11px;letter-spacing:4px;margin:22px 0}
.exp{text-align:center;padding:54px 18px}
.exp h2{color:#fb7185;letter-spacing:4px;font-size:22px;margin:0 0 10px}
.exp p{color:#8b9bbd;margin:0}
"""

_SCRIPT = """
(function () {
  var TOKEN = JSON.parse(document.getElementById('token-data').textContent);
  var ITEMS = JSON.parse(document.getElementById('menu-data').textContent);
  var byId = {};
  ITEMS.forEach(function (item) { byId[String(item.product_id)] = item; });
  var cart = {};
  var totalEl = document.getElementById('total');
  var noteEl = document.getElementById('note');
  var submitEl = document.getElementById('submit');
  var toastEl = document.getElementById('toast');
  var receiptEl = document.getElementById('receipt');

  function money(value) { return (Math.round(value * 100) / 100).toFixed(2); }
  function total() {
    var sum = 0;
    Object.keys(cart).forEach(function (id) {
      sum += (cart[id] || 0) * (byId[id] ? byId[id].unit_price : 0);
    });
    return sum;
  }
  function ref() {
    var value = sessionStorage.getItem('weqr-ref');
    if (!value) {
      value = Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
      sessionStorage.setItem('weqr-ref', value);
    }
    return value;
  }
  function toast(text, ok) {
    toastEl.textContent = text;
    toastEl.className = 'toast ' + (ok ? 'ok' : 'bad');
    setTimeout(function () { toastEl.className = 'toast'; }, 4500);
  }
  function sync() {
    document.querySelectorAll('[data-count]').forEach(function (el) {
      el.textContent = String(cart[el.getAttribute('data-count')] || 0);
    });
    document.querySelectorAll('[data-minus]').forEach(function (el) {
      el.disabled = !(cart[el.getAttribute('data-minus')] > 0);
    });
    totalEl.textContent = money(total());
    submitEl.disabled = total() <= 0;
  }
  function bump(id, delta) {
    var item = byId[id];
    if (!item) return;
    var next = (cart[id] || 0) + delta;
    if (next < 0) return;
    if (next > item.available) { toast('المتاح من ' + item.name + ' ' + item.available + ' بس.', false); return; }
    if (next === 0) { delete cart[id]; } else { cart[id] = next; }
    sync();
  }
  document.addEventListener('click', function (event) {
    var data = event.target && event.target.dataset ? event.target.dataset : {};
    if (data.plus) { bump(data.plus, 1); }
    else if (data.minus) { bump(data.minus, -1); }
  });
  submitEl.addEventListener('click', function () {
    var lines = Object.keys(cart).filter(function (id) { return cart[id] > 0; })
      .map(function (id) { return { product_id: Number(id), quantity: cart[id] }; });
    if (!lines.length) return;
    submitEl.disabled = true;
    var sent = ref();
    var body = JSON.stringify({ client_ref: sent, note: noteEl ? noteEl.value : '',
                                lines: lines });
    fetch('/o/' + encodeURIComponent(TOKEN) + '/order', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: body
    }).then(function (response) {
      return response.json().then(function (payload) {
        return { status: response.status, payload: payload };
      });
    }).then(function (result) {
      var payload = result.payload || {};
      if (result.status === 200 && payload.ok) {
        sessionStorage.removeItem('weqr-ref');
        cart = {};
        if (noteEl) noteEl.value = '';
        sync();
        receiptEl.style.display = 'block';
        receiptEl.innerHTML = '<h3></h3><div></div>';
        receiptEl.firstChild.textContent = payload.title || 'استلمنا طلبك';
        receiptEl.lastChild.textContent = payload.message || '';
        toast('طلبك وصل للكاافيه', true);
        if (payload.status === 'duplicate') { toast('نفس الطلب كان مسجل قبل كده', true); }
      } else {
        toast(payload.message || 'الطلب ما وصلش — جرّب تاني.', false);
        submitEl.disabled = !payload.expired ? total() > 0 : true;
        if (payload.expired) { receiptEl.style.display = 'block';
          receiptEl.innerHTML = '<h3>SESSION EXPIRED</h3>'; }
      }
    }).catch(function () {
      toast('مافيش اتصال بالسيرفر — السلة محفوظة، جرّب تاني.', false);
      submitEl.disabled = total() <= 0;
    });
  });
  sync();
})();
"""


def _page(title: str, room: str, branch: str, body: str, *, token: str = "",
          menu_json: str = "[]", bar: bool = False) -> str:
    """يبني صفحة العميل كاملة — أي نص جاي من الداتابيز بيتعملله escape."""
    bar_html = ('<div class="bar" id="bar"><div class="total" id="total">0.00</div>'
                '<button class="submit" id="submit" disabled>ابعت الطلب</button></div>'
                if bar else "")
    toast_html = '<div class="toast" id="toast"></div>' if bar else ""
    scripts = ""
    if token:
        scripts = (f'<script id="token-data" type="application/json">'
                   f'{html.escape(json.dumps(token), quote=False)}</script>'
                   f'<script id="menu-data" type="application/json">'
                   f'{html.escape(menu_json, quote=False)}</script>'
                   f"<script>{_SCRIPT}</script>")
    return (
        "<!doctype html>\n"
        '<html lang="ar" dir="rtl">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(title)}</title>\n"
        f"<style>{_STYLE}</style>\n</head>\n<body>\n"
        "<header>\n"
        f'<div class="brand">{html.escape(APP_NAME)}</div>\n'
        f'<div class="room">{html.escape(room)}</div>\n'
        f'<div class="meta">{html.escape(branch)}</div>\n'
        "</header>\n"
        f"<main>\n{body}\n{toast_html}\n</main>\n"
        f'<div class="foot">ENJOY YOUR GAME</div>\n'
        f"{bar_html}\n{scripts}\n</body>\n</html>\n"
    )


def _menu_html(products: list[dict]) -> str:
    """المنيو بيتبني من الداتابيز جوّا السيرفر — المتصفح ما يشوفش أسعار وهمية."""
    if not products:
        return '<div class="exp"><h2>المنيو فاضي</h2><p class="exp">اسأل الموظف.</p></div>'
    groups: dict[str, list[dict]] = {}
    for product in products:
        groups.setdefault(str(product.get("category") or "منيو"), []).append(product)
    out: list[str] = []
    for category in sorted(groups):
        out.append(f'<div class="cat">{html.escape(category)}</div>')
        for product in groups[category]:
            available = int(product.get("available") or 0)
            product_id = int(product["product_id"])
            out.append(
                '<div class="item%s">' % (" out" if available <= 0 else "")
                + f'<div class="nm">{html.escape(str(product["name"]))}'
                + ('<div class="stock">متاح %d</div>' % available
                   if available > 0 else '<div class="stock">خلصت الكمية</div>')
                + "</div>"
                + '<div class="price">%s</div>' % f"{float(product['unit_price']):.2f}"
                + '<div class="qty">'
                + f'<button data-minus="{product_id}" '
                + f'{"disabled" if available <= 0 else ""}>&minus;</button>'
                + f'<span data-count="{product_id}">0</span>'
                + f'<button data-plus="{product_id}" '
                + f'{"disabled" if available <= 0 else ""}>&plus;</button>'
                + "</div></div>"
            )
    out.append('<div class="done" id="receipt" style="display:none"></div>')
    out.append('<textarea id="note" maxlength="240" '
               'placeholder="ملاحظات للكاافيه (اختياري)"></textarea>')
    return "\n".join(out)


def _expired_html() -> str:
    return ('<div class="exp"><h2>SESSION EXPIRED</h2>'
            "<p>الجلسة دي خلصت والرابط ما بقاش شغال.<br>"
            "اطلب من الموظف QR جديد للأوضة.</p></div>")


def _invalid_html() -> str:
    return ('<div class="exp"><h2>رابط غير صالح</h2>'
            "<p>امسح QR الأوضة من جديد أو اسأل الموظف.</p></div>")


def _welcome_html() -> str:
    return ('<div class="exp"><h2>WE GAMING</h2>'
            "<p>امسح QR الأوضة اللي انت فيها عشان تطلب.</p></div>")


# --------------------------------------------------------------------------
# السيرفر


class _JobQueue:
    """طابور شغل صغير — مفيش module ``queue`` في البايتات المشحونة."""

    def __init__(self, limit: int = 64) -> None:
        self._items: deque = deque()
        self._cond = threading.Condition()
        self._closed = False
        self.limit = limit

    def put(self, item) -> bool:
        with self._cond:
            if self._closed or len(self._items) >= self.limit:
                return False
            self._items.append(item)
            self._cond.notify()
            return True

    def get(self):
        with self._cond:
            while not self._items and not self._closed:
                self._cond.wait(0.5)
            if not self._items:
                return None
            return self._items.popleft()

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def depth(self) -> int:
        with self._cond:
            return len(self._items)


class QrServer:
    """خيط قبول + عدد ثابت من خيوط الخدمة، وكل خيط له وصلته على نفس ملف القاعدة."""

    def __init__(self, workers: int = 4) -> None:
        self._listener: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._workers: list[threading.Thread] = []
        self._queue = _JobQueue()
        self._worker_count = max(2, int(workers))
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._local = threading.local()
        self._hits: dict[str, deque] = defaultdict(deque)
        self._rate_lock = threading.Lock()
        self.db_path = ""
        self.host = ""
        self.port = 0
        self.base_url = ""
        self.running = False
        self.started_at = ""
        self.last_error = ""
        self.max_body_bytes = DEFAULT_MAX_BODY_KB * 1024
        self.counts = {"requests": 0, "orders": 0, "duplicates": 0,
                       "denials": 0, "errors": 0}

    # -- التشغيل والإيقاف ---------------------------------------------------

    def start(self, db, host: str = "", port: int = 0) -> bool:
        module = data()
        if module is None or not module.qr_enabled(db):
            return False
        self.configure(db)
        with self._lock:
            if self.running:
                return True
            bind_host = host or module.qr_setting(db, "qr_bind_host") or "0.0.0.0"
            bind_port = int(port or module.qr_int(db, "qr_port") or 8760)
            try:
                listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                listener.bind((bind_host, bind_port))
                listener.listen(LISTEN_BACKLOG)
            except OSError as exc:
                self.last_error = f"منفذ {bind_port}: {exc}"
                _log("bind failed:", exc)
                return False
            self._listener = listener
            self.host = bind_host
            self.port = int(listener.getsockname()[1])
            shown = _lan_ip() if bind_host in ("0.0.0.0", "") else bind_host
            self.base_url = f"http://{shown}:{self.port}"
            self.max_body_bytes = (max(1, min(module.qr_int(db, "qr_max_body_kb")
                                              or DEFAULT_MAX_BODY_KB, MAX_BODY_KB_LIMIT))
                                   * 1024)
            self._stop.clear()
            self._queue = _JobQueue()
            self._workers = [threading.Thread(target=self._work,
                                              name=f"qrnet-worker-{index}",
                                              daemon=True)
                             for index in range(self._worker_count)]
            for worker in self._workers:
                worker.start()
            self._thread = threading.Thread(target=self._serve, name="qrnet-accept",
                                            daemon=True)
            self.running = True
            self.started_at = datetime.now().isoformat(timespec="seconds")
            self.last_error = ""
            self._thread.start()
        _log(f"serving on {bind_host}:{self.port}")
        try:
            module.log_event(db, "qr",
                             f"سيرفر QR اشتغل على {bind_host}:{self.port}",
                             "qr_server")
        except Exception as exc:
            _log("start audit failed:", exc)
        return True

    def stop(self, db=None, audit: bool = True) -> None:
        with self._lock:
            listener = self._listener
            queue = self._queue
            workers = self._workers
            self._listener = None
            self._workers = []
            self.running = False
        self._stop.set()
        if listener is not None:
            try:  # يفوق accept العالق قبل close
                socket.create_connection(("127.0.0.1", self.port), timeout=1.0).close()
            except OSError:
                pass
            try:
                listener.close()
            except OSError:
                pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        queue.close()
        current = threading.current_thread()
        for worker in workers:
            if worker is not current:
                worker.join(timeout=SOCKET_TIMEOUT + 2.0)
        module = data()
        if audit and module is not None and db is not None:
            try:
                module.log_event(db, "qr", "سيرفر QR وقف", "qr_server")
            except Exception as exc:
                _log("stop audit failed:", exc)

    def configure(self, db) -> None:
        """مسار القاعدة + العنوان المحلي اللي الطباعة هتستخدمه في الـ URL."""
        module = data()
        try:
            row = db._conn.execute("PRAGMA database_list").fetchone()
            self.db_path = str(row[2]) if row and row[2] else ""
        except Exception as exc:
            _log("db path lookup failed:", exc)
        if module is None or not self.db_path:
            return
        if not module.qr_setting(db, "qr_public_host").strip():
            address = _lan_ip()
            if address != "127.0.0.1":
                try:
                    module.set_qr_settings(db, {"qr_public_host": address})
                except Exception as exc:
                    _log("public host save failed:", exc)

    def is_running(self) -> bool:
        return self.running

    def status(self) -> dict:
        return {"running": self.running, "host": self.host, "port": self.port,
                "base_url": self.base_url, "started_at": self.started_at,
                "last_error": self.last_error, "db_path": self.db_path,
                "workers": len(self._workers), "queue": self._queue.depth(),
                **self.counts}

    # -- وصلة الخيط ----------------------------------------------------------

    def _db(self):
        if not self.db_path:
            return None
        conn = getattr(self._local, "db", None)
        if conn is not None:
            return conn
        from .db import Database

        try:
            conn = Database(Path(self.db_path))
        except Exception as exc:
            self.last_error = f"فتح القاعدة: {exc}"
            _log("worker db failed:", exc)
            return None
        try:
            conn._conn.execute("PRAGMA busy_timeout=5000")
        except Exception as exc:
            _log("worker pragma failed:", exc)
        module = data()
        if module is not None:
            try:
                module.ensure_schema(conn)
            except Exception as exc:
                _log("worker schema failed:", exc)
        self._local.db = conn
        return conn

    # -- حلقة القبول ---------------------------------------------------------

    def _serve(self) -> None:
        listener = self._listener
        queue = self._queue
        retries = 0
        while listener is not None and not self._stop.is_set():
            try:
                client, sockname = listener.accept()
            except OSError as exc:
                if self._stop.is_set():
                    break
                retries += 1
                self.last_error = f"accept: {exc}"
                if retries > BIND_RETRY_LIMIT:
                    _log("accept loop gave up:", exc)
                    break
                _log(f"accept retry {retries}:", exc)
                time.sleep(BIND_RETRY_SECONDS)
                continue
            retries = 0
            if not queue.put((client, sockname)):
                try:
                    _send_json(client, 503, {"ok": False,
                                             "message": "السيرفر مشغول — جرّب تاني."})
                finally:
                    try:
                        client.close()
                    except OSError:
                        pass
        self.running = False

    def _work(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                return
            self._guard(*job)

    def _guard(self, client, sockname) -> None:
        try:
            client.settimeout(SOCKET_TIMEOUT)
            self._handle(client, sockname)
        except OSError as exc:
            _log("connection closed:", exc.__class__.__name__)
        except Exception as exc:
            self.counts["errors"] += 1
            _log("handler crashed:", exc)
        finally:
            try:
                client.close()
            except OSError:
                pass

    # -- التوجيه -------------------------------------------------------------

    def _rate_limited(self, ip: str, limit: int) -> bool:
        if limit <= 0:
            return False
        now = time.monotonic()
        with self._rate_lock:
            if len(self._hits) > MAX_TRACKED_IPS:
                for key in [k for k, value in self._hits.items() if not value]:
                    self._hits.pop(key, None)
            queue = self._hits[ip]
            while queue and now - queue[0] > RATE_WINDOW_SECONDS:
                queue.popleft()
            if len(queue) >= limit:
                return True
            queue.append(now)
            return False

    def _handle(self, client, sockname) -> None:
        module = data()
        head = _read_head(client)
        if head is None:
            _send_text(client, 400, "bad request")
            return
        method, path, headers, remainder = head
        # أي رد لازم يبعد بعد ما نكون لقينا جسم الطلب كامل: لو القفل اتسكر وفيه
        # باكيِت لسه في الطريق الجهاز بيبعت RST والموبايل يشوف «انقطاع» بدل الرفض.
        try:
            length = int(headers.get("content-length", "0") or 0)
        except ValueError:
            length = 0
        body = remainder
        if length > HARD_DRAIN_BYTES:
            _send_json(client, 413, {"ok": False,
                                     "message": "الطلب أكبر من المسموح."})
            return
        if length > len(remainder):
            body = _drain(client, remainder, length)
            if body is None:
                _send_json(client, 400, {"ok": False, "message": "الطلب وصل ناقص."})
                return
        ip = _client_ip(sockname, headers)
        self.counts["requests"] += 1
        db = self._db()
        if module is None or db is None:
            _send_json(client, 503, {"ok": False, "message": "الخدمة مش متاحة."})
            return
        if not module.qr_enabled(db):
            self._deny(db, ip, "طلب والمفتاح مطفي")
            _send_json(client, 503, {"ok": False, "disabled": True,
                                     "message": "نظام الطلب مطفي حاليًا."})
            return
        if self._rate_limited(ip, module.qr_int(db, "qr_rate_per_minute")):
            self._deny(db, ip, "تجاوز حد الطلبات")
            _send_text(client, 429, "Too many requests", {"Retry-After": "30"})
            return
        if path == "/health":
            _send_json(client, 200, {"ok": True, "app": APP_NAME})
            return
        if path in ("/", "/o"):
            _send_html(client, 200, _page(APP_NAME, APP_NAME, "نظام الطلب الذكي",
                                         _welcome_html()))
            return
        match = ROUTES.match(path)
        if match is None:
            self._deny(db, ip, f"مسار غير معروف ({path})")
            _send_html(client, 404, _page(APP_NAME, APP_NAME, "", _invalid_html()))
            return
        token, action = match.group(1), match.group(2) or ""
        session = module.session_by_token(db, token)
        if session is None:
            self._deny(db, ip, "توكن غير معروف")
            _send_html(client, 404, _page(APP_NAME, APP_NAME, "", _invalid_html()))
            return
        room = module.device_name(db, int(session["device_id"]))
        branch = str(session.get("branch") or "").strip() or FALLBACK_BRANCH
        if str(session["state"]) != module.SESSION_ACTIVE:
            if method == "GET" and action == "":
                _send_html(client, 410, _page(APP_NAME, f"أوضة {room}", branch,
                                              _expired_html()))
                return
            self._deny(db, ip, "توكن منتهي", session)
            _send_json(client, 410, {"ok": False, "expired": True,
                                     "message": "SESSION EXPIRED"})
            return
        if action == "" and method == "GET":
            products = module.available_products(db)
            _send_html(client, 200, _page(f"{APP_NAME} — أوضة {room}",
                                          f"أوضة {room}", branch,
                                          _menu_html(products), token=token,
                                          menu_json=json.dumps(products,
                                                                ensure_ascii=False),
                                          bar=True))
            return
        if action == "/menu" and method == "GET":
            _send_json(client, 200, {"ok": True, "room": room, "branch": branch,
                                      "created_at": str(session.get("created_at") or ""),
                                      "products": module.available_products(db)})
            return
        if action == "/order":
            if method != "POST":
                _send_text(client, 405, "method not allowed")
                return
            self._order(client, db, module, token, headers, body, ip, session)
            return
        _send(client, 405, b"method not allowed", "text/plain; charset=utf-8")

    def _order(self, client, db, module, token: str, headers: dict,
               body: bytes, ip: str, session: dict) -> None:
        if "json" not in headers.get("content-type", "application/json").lower():
            _send_json(client, 415, {"ok": False, "message": "نوع البيانات غير مدعوم."})
            return
        if len(body) > self.max_body_bytes:
            self._deny(db, ip, "حجم طلب كبير", session)
            _send_json(client, 413, {"ok": False,
                                     "message": "الطلب أكبر من المسموح — قلل الأصناف."})
            return
        try:
            payload = json.loads(body.decode("utf-8")) if body.strip() else {}
            if not isinstance(payload, dict):
                raise ValueError("payload")
        except (UnicodeDecodeError, ValueError):
            _send_json(client, 400, {"ok": False, "message": "بيانات غير مقروءة."})
            return
        lines = payload.get("lines")
        if not isinstance(lines, list):
            lines = []
        result = None
        try:
            result = module.record_order(
                db, token, lines[:MAX_LINES_PER_POST],
                client_ref=str(payload.get("client_ref") or ""),
                note=str(payload.get("note") or ""), source="phone")
        except module.OrderError as exc:
            status = {"session_expired": 410, "invalid_token": 404}.get(exc.code, 400)
            self._deny(db, ip, f"رفض طلب QR: {exc.code}", session)
            _send_json(client, status, {"ok": False, "code": exc.code,
                                        "expired": exc.code == "session_expired",
                                        "message": exc.message})
            return
        except Exception as exc:
            self.counts["errors"] += 1
            _log("record_order failed:", exc)
            _send_json(client, 500, {"ok": False,
                                     "message": "الطلب ما تسجلش — جرّب تاني."})
            return
        order_id = int(result.get("order_id") or 0)
        if result["status"] == "duplicate":
            self.counts["duplicates"] += 1
            _send_json(client, 200, {"ok": True, "status": "duplicate",
                                     "order_id": order_id,
                                     "title": "طلبك مسجل بالفعل",
                                     "message": "نفس الطلب وصل قبل كده — مافيش تكرار."})
            return
        self.counts["orders"] += 1
        self._announce(result)
        _send_json(client, 200, {"ok": True, "status": result["status"],
                                 "order_id": order_id, "total": result["total"],
                                 "title": "استلمنا طلبك",
                                 "message": (f"رقم الطلب #{order_id} — "
                                             "الموظف بيشوفه دلوقتي."),
                                 "problems": result.get("problems") or []})

    def _announce(self, result: dict) -> None:
        """يبلغ الواجهة (إشعار / لوحة الطلبات) من غير ما يعطّل رد الموبايل."""
        module = flow()
        if module is None:
            return
        try:
            module.hooks().order_arrived.emit({
                "order_id": int(result.get("order_id") or 0),
                "qr_session_id": int(result.get("session_id") or 0),
                "device_id": int(result.get("device_id") or 0),
                "total": float(result.get("total") or 0.0),
                "lines": len(result.get("lines") or []),
                "status": str(result.get("status") or "")})
        except Exception as exc:
            _log("order_arrived emit failed:", exc)

    def _deny(self, db, ip: str, reason: str, session: dict | None = None) -> None:
        module = data()
        self.counts["denials"] += 1
        if module is None:
            return
        try:
            if not module.qr_bool(db, "qr_log_denials"):
                return
            detail = f" ({ip})"
            if session is not None:
                detail += f" جلسة {int(session['id'])}"
            module.log_event(db, "qr_security", f"رفض طلب QR: {reason}{detail}",
                             "qr_session",
                             int(session["id"]) if session else None)
        except Exception as exc:
            _log("denial log failed:", exc)


_server = QrServer()


def server() -> QrServer:
    return _server


def start(db) -> bool:
    """المفتاح شغال؟ يفتح المنفذ. أي فشل يرجّع False من غير استثناء."""
    try:
        return _server.start(db)
    except Exception as exc:
        _log("start failed:", exc)
        _server.last_error = str(exc)
        return False


def stop(db=None, audit: bool = True) -> None:
    try:
        _server.stop(db, audit=audit)
    except Exception as exc:
        _log("stop failed:", exc)


def restart(db) -> bool:
    stop(db, audit=False)
    return start(db)


def is_running() -> bool:
    return _server.running


def status(db=None) -> dict:
    module = data()
    info = _server.status()
    info["enabled"] = bool(module is not None and db is not None
                           and module.qr_enabled(db))
    if module is not None and db is not None:
        info["port_setting"] = module.qr_int(db, "qr_port")
        info["rate_per_minute"] = module.qr_int(db, "qr_rate_per_minute")
    return info


def connection_message(db) -> str:
    """سطر حالة الاتصال اللي بيظهر للموظف — بيقول الحقيقة على طول."""
    module = data()
    if module is None:
        return "نظام الطلب مش مركّب"
    if not module.qr_enabled(db):
        return "نظام الطلب مقفول"
    if _server.running:
        return f"شغال على {_server.base_url}"
    return f"متوقف — {_server.last_error or 'ما اتشغّلش'}"


def ensure_running(db) -> bool:
    """المفتاح اتفتح؟ اشغل. اتقفل؟ وقف. بتتنادى من الواجهة كل فترة."""
    module = data()
    if module is None:
        return False
    enabled = module.qr_enabled(db)
    if enabled and not _server.running:
        return start(db)
    if not enabled and _server.running:
        stop(db)
        return False
    return _server.running


def install() -> int:
    """المرحلة ٣ ما بتركّبش حاجة على الطبقات التانية — بيفتح المنفذ لما الطلبات تتفعّل."""
    module = data()
    return 1 if module is not None else 0


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
