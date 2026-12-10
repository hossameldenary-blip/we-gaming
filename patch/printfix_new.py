"""طباعة الفاتورة: مسار طباعة حراري سليم + تشخيص حقيقي من ويندوز + سجل أخطاء.

القالب الأصلي للفاتورة يرسم بشكل صحيح على الشاشة لكنه يفشل على ورق الطابعة
الحرارية لأن الطابعة لا تعرف سوى «نقطة حمراء أو لا»:

  * رأس الجدول ومربع الإجمالي يملؤهم ``background-color:#e8edf4`` — على ورق
    حراري تتحول إلى شريط رمادي/أسود منقّط يغطي الأرقام نفسها.
  * خلايا الجدول ``<td>`` بلا أي حشو، فتلتصق الأسعار ببعضها («48.00 ج·م48.00 ج»).
  * التاريخ والمبالغ أرقام لاتينية داخل فقرة ``rtl``، فترتيبها ينقلب على الورق
    («25-10-2026 22:05» بدل «2026-10-25 22:05»).
  * الشعار صورة ملوّنة، فتخرج كتلة منقّطة لا تُفهم.
  * الورق مقاسه ثابت 200 مم أو رول 3276 مم، فالطابعة تقطع عدة أوراق فاضية.
  * ``QPrintDialog`` تظهر قبل كل فاتورة، ولو أُلغيت لا تُطبع شيئاً.

الموديول ده يستبدل ``print_receipt`` بمسار طباعة واحد: قالب أسود على أبيض بلا
تعبئات، حشو وحدود لكل خلية، عزل اتجاه صحيح للأرقام والتواريخ، شعار محوّل إلى
أبيض وأسود قبل تضمينه، وارتفاع ورقة محسوب من محتوى الفاتورة نفسها. يضيف كذلك
التحقق من حالة الطابعة في ويندوز (``winspool.drv``) وتسجيل كل محاولة في
``data\\print.log``، ويطبع الفاتورة من شاشة الغرفة (كانت تعرض الملخص فقط)، وزر
«طباعة تجربة» في الإعدادات. ويعيد تنسيق تقرير تسليم الوردية على نفس الطابعة
ومقاس الورق المختار، مع أعمدة مناسبة للفاتورة الحرارية أو تقرير A4.

لا يلمس حساب الجلسات ولا المبيعات ولا قاعدة البيانات: كل الأرقام تُقرأ بنفس
دوال البرنامج الأصلية وبنفس الترتيب الذي يتبعه كارت الجهاز.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import math
import re
import sys
from datetime import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRect, QSize, QSizeF, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QImage, QPainter, QTextDocument
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import QPushButton

from .db import Database, elapsed_seconds, format_duration, session_charge
from .theme import show_error, show_info
from .widgets import money

LOG_NAME = "print.log"
TEXT_ONLY_HINTS = ("text only", "text-only", "generic/text")
DEAD_PORTS = ("lpt", "com", "portprompt", "nul:")
_deferred: set[int] = set()


# ------------------------------------------------------------------ windows
class _PrinterInfo2W(ctypes.Structure):
    _fields_ = [
        ("pServerName", wt.LPWSTR),
        ("pPrinterName", wt.LPWSTR),
        ("pShareName", wt.LPWSTR),
        ("pPortName", wt.LPWSTR),
        ("pDriverName", wt.LPWSTR),
        ("pComment", wt.LPWSTR),
        ("pLocation", wt.LPWSTR),
        ("pDevMode", ctypes.c_void_p),
        ("pSepFile", wt.LPWSTR),
        ("pPrintProcessor", wt.LPWSTR),
        ("pDatatype", wt.LPWSTR),
        ("pParameters", wt.LPWSTR),
        ("pSecurityDescriptor", ctypes.c_void_p),
        ("Attributes", wt.DWORD),
        ("Priority", wt.DWORD),
        ("DefaultPriority", wt.DWORD),
        ("StartTime", wt.DWORD),
        ("UntilTime", wt.DWORD),
        ("Status", wt.DWORD),
        ("cJobs", wt.DWORD),
        ("AverageTime", wt.DWORD),
    ]


_WORK_OFFLINE = 0x00000400
_PAUSED = 0x00000001
_ERROR_STATE = 0x00000002


def win_printers() -> dict:
    """name -> {driver, port, offline, paused, error, jobs} from the spooler."""
    try:
        winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    except OSError:
        return {}
    needed = wt.DWORD()
    count = wt.DWORD()
    # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS.  The sizing call always
    # "fails" with ERROR_INSUFFICIENT_BUFFER, so only its out-params matter.
    winspool.EnumPrintersW(0x02 | 0x04, None, 2, None, 0,
                           ctypes.byref(needed), ctypes.byref(count))
    if not needed.value:
        return {}
    buffer = (ctypes.c_char * needed.value)()
    if not winspool.EnumPrintersW(0x02 | 0x04, None, 2, buffer, needed.value,
                                  ctypes.byref(needed), ctypes.byref(count)):
        return {}
    size = ctypes.sizeof(_PrinterInfo2W)
    base = ctypes.addressof(buffer)
    found: dict[str, dict] = {}
    for index in range(count.value):
        row = _PrinterInfo2W.from_address(base + index * size)
        if not row.pPrinterName:
            continue
        found[row.pPrinterName] = {
            "driver": row.pDriverName or "",
            "port": row.pPortName or "",
            "offline": bool(row.Attributes & _WORK_OFFLINE),
            "paused": bool(row.Attributes & _PAUSED),
            "error": bool(row.Status & _ERROR_STATE),
            "jobs": int(row.cJobs),
        }
    return found


def _problems(name: str, spool: dict | None = None) -> list[str]:
    """What Windows knows about this printer that the app could not see."""
    table = win_printers() if spool is None else spool
    if not name:
        return ["لم يتم اختيار طابعة. اخترها من الإعدادات ← طباعة الفاتورة."]
    info = table.get(name)
    if info is None:
        match = next((k for k in table if k.casefold() == name.casefold()), None)
        if match is None:
            return [f'طابعة ويندوز باسم «{name}» غير موجودة على هذا الجهاز.']
        info = table[match]
    out: list[str] = []
    if info["offline"]:
        out.append("ويندوز يعتبر الطابعة غير متصلة الآن (Work offline). "
                   "تأكد من وصّلها وتشغيلها، وألغِ خيار «العمل دون اتصال» "
                   "من لوحة تحكم الطابعات.")
    if info["paused"]:
        out.append("الطابعة متوقفة مؤقتاً (Paused) في ويندوز.")
    if info["error"]:
        out.append("الطابعة في حالة خطأ في ويندوز.")
    if any(hint in info["driver"].casefold() for hint in TEXT_ONLY_HINTS):
        out.append(
            f'تعريف الطابعة الحالي هو «{info["driver"]}» وهو تعريف نصي لا '
            "يستطيع طباعة تصميم الفاتورة (عربي مُشكّل + شعار + جدول). "
            "ثبّت تعريف Xprinter الخاص بموديل الطابعة من موقع الشركة "
            "أو تعريف «Microsoft IPP Class Driver» ثم أعد اختيارها من الإعدادات."
        )
    port = str(info["port"] or "").casefold()
    if port.startswith(DEAD_PORTS):
        out.append(
            f'الطابعة «{name}» محجوزة على منفذ «{info["port"]}» الذي لا تصل عليه '
            "طابعة فعلية. اختار الطابعة التي منفذها USB في إعدادات الطابعات، "
            "أو اجعلها الطابعة الافتراضية."
        )
    return out


def _data_dir(db: Database) -> Path | None:
    try:
        row = db._conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return Path(row[2]).parent if row and row[2] else None


def _log(db, text: str) -> None:
    folder = _data_dir(db) if db is not None else None
    if folder is None:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / LOG_NAME).open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {text}\n")
    except OSError:
        pass


# ------------------------------------------------------------- the print path
_MM = QPageSize.Unit.Millimeter
_POLICY = getattr(QPageSize, "SizeMatchPolicy", QPageSize)
_EXACT = getattr(QPageSize, "ExactMatch", _POLICY.ExactMatch)
_FUZZY = getattr(_POLICY, "FuzzyMatch", _EXACT)
_PORTRAIT = QPageLayout.Orientation.Portrait
PAPER_MM = {"58mm": 58.0, "80mm": 80.0}
A4 = (210.0, 297.0)
CSS_PX_PER_MM = 96.0 / 25.4        # QTextDocument lays CSS pixels out at 96 dpi
_PRINT_DPI = 203.0                 # thermal heads are ~8 dots/mm, not 1200 dpi
_THERMAL_MARGIN_MM = 5.0           # keep content within an 80 mm printer's 72 mm head
_XP80C_LEFT_SHIFT_MM = 5.0         # photo shows this queue places the raster too far right
_BOX = "border:1px solid #000000;padding:1px 2px;"
_PLAIN = "border:0px;padding:1px 2px;"
_ROLL_MM = 400.0                   # anything taller is a continuous roll, not a ticket
_FORM_NAME = "WE Gaming Receipt"
_PRINTER_ACCESS_USE = 0x00000008
_PRINTER_ACCESS_ADMINISTER = 0x00000004
LRM = chr(0x200E)   # Qt honours the left-to-right mark; it ignores direction CSS
NBSP = chr(0xA0)
_LAT = r"[0-9A-Za-z+#@%*/=_.:-]+"
_SEP = "[" + chr(0x20) + NBSP + chr(0x09) + "]+"
LATIN_RUN = re.compile(_LAT + '(?:' + _SEP + _LAT + ')*')


def _paper(paper_size) -> tuple[float, float | None]:
    """(width mm, fixed height mm or None when the strip follows the content)."""
    key = str(paper_size or "80mm").strip().casefold()
    if key in PAPER_MM:
        return PAPER_MM[key], None
    if key == "a4":
        return A4
    return 80.0, None


def _font_pt(settings) -> float:
    try:
        size = float(settings.get("font_size") or 11)
    except (TypeError, ValueError):
        size = 11.0
    return min(max(size, 7.0), 16.0)


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _isolate(text: str) -> str:
    """Wrap every Latin/numeric island in U+200E marks.

    Inside an RTL paragraph Qt lays ``2026-10-25 22:05`` as two weak-number
    runs and swaps them, and it ignores ``direction`` / ``unicode-bidi`` CSS
    completely.  The only thing that survives ``QTextDocument.setHtml`` is the
    control character itself.  Arabic words are left alone, so ``ج.م`` after a
    figure keeps its normal right-to-left place.

    A pure figure is also joined with no-break spaces: on 58 mm paper a date
    that splits over two lines is unreadable, and figures never need to wrap.
    """
    def one(match):
        body = match.group(0)
        if not re.search("[A-Za-z]", body):
            body = body.replace(" ", NBSP)
        return LRM + body + LRM

    return LATIN_RUN.sub(one, text)


def _value(text) -> str:
    return _isolate(escape("—" if text is None else str(text)))


def _amount(value, compact: bool = False) -> str:
    """``48.00 ج.م`` with the figure and its currency welded together.

    On 58 mm paper the price columns cannot hold both, so the header carries
    the currency instead and the cell shows the bare figure.
    """
    number, _, currency = money(_num(value)).partition(" ")
    return _value(number if compact else f"{number}{NBSP}{currency}")


def _receipt_details(parent, details) -> list:
    rows = list(details or [])
    user = getattr(parent, "user", None)
    cashier = str(
        getattr(user, "display_name", "") or getattr(user, "username", "") or ""
    ).strip()
    has_cashier = any(
        any(word in str(row[0]) for word in ("الكاشير", "المحاسب"))
        for row in rows
        if isinstance(row, (tuple, list)) and row
    )
    if cashier and not has_cashier:
        rows.append(("الكاشير", cashier))
    return rows


def _logo_mm(settings, width_mm: float) -> float:
    """``logo_width`` is a screen-pixel setting; paper only knows millimetres."""
    try:
        pixels = float(settings.get("logo_width") or 0)
    except (TypeError, ValueError):
        pixels = 0.0
    mm = pixels / 96.0 * 25.4 if pixels > 0 else width_mm * 0.5
    maximum = min(width_mm - 6.0, 26.0) if width_mm < 100.0 else width_mm - 6.0
    return min(max(mm, 12.0), max(maximum, 12.0))


def _page_size(width_mm: float, height_mm: float, match):
    return QPageSize(QSizeF(width_mm, height_mm), _MM,
                     f"WE Gaming {width_mm:g}x{height_mm:g}mm", match)


_forms_cache: dict[str, list[tuple[float, float]]] = {}


def _driver_forms(name: str) -> list[tuple[float, float]]:
    """The paper sizes (mm) this printer's driver registered.

    A thermal queue only offers what its driver declares — an XP-80 lists
    ``80x3276`` (the roll) and a handful of 72 mm forms — and Windows refuses a
    custom size it never announced, so the sheet an invoice needs has to be
    approximated by one of these.  Cached: the spooler query behind it costs a
    few tens of milliseconds and the invoice asks three times.
    """
    if name in _forms_cache:
        return _forms_cache[name]
    try:
        sizes = QPrinterInfo.printerInfo(name).supportedPageSizes()
    except Exception:
        return []
    forms = []
    for page in sizes:
        size = page.size(_MM)
        if 0.0 < size.width() <= 300.0 and 0.0 < size.height() <= 4000.0:
            forms.append((round(size.width(), 2), round(size.height(), 2)))
    _forms_cache[name] = forms
    return forms


class _FormSize(ctypes.Structure):
    _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]


class _FormRect(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG),
                ("bottom", wt.LONG)]


class _FormInfo1(ctypes.Structure):
    _fields_ = [("Flags", wt.DWORD), ("pName", wt.LPWSTR), ("Size", _FormSize),
                ("ImageableArea", _FormRect)]


class _PrinterDefaults(ctypes.Structure):
    _fields_ = [("pDatatype", wt.LPWSTR), ("pDevMode", ctypes.c_void_p),
                ("DesiredAccess", wt.DWORD)]


def _open_printer(name: str):
    try:
        winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    except OSError:
        return None, None
    handle = wt.HANDLE()
    for access in (_PRINTER_ACCESS_ADMINISTER | _PRINTER_ACCESS_USE,
                   _PRINTER_ACCESS_ADMINISTER, _PRINTER_ACCESS_USE, 1):
        defaults = _PrinterDefaults(None, None, access)
        if winspool.OpenPrinterW(name, ctypes.byref(handle), ctypes.byref(defaults)):
            return winspool, handle
    return None, None


def _register_receipt_form(name: str, width_mm: float, height_mm: float) -> bool:
    """Teach Windows a ticket the size of this invoice.

    Thermal drivers usually only advertise the 3-metre roll.  Qt then sends a
    3276 mm page, the cutter treats it as many sheets, and the shop gets a
    stack of almost-blank slips.  A user form in thousandths of a millimetre
    lets the job be one strip as tall as the content.
    """
    winspool, handle = _open_printer(name)
    if winspool is None:
        return False
    width_u = max(1, int(round(width_mm * 1000.0)))
    height_u = max(1, int(round(height_mm * 1000.0)))
    form = _FormInfo1()
    form.Flags = 0
    form.pName = _FORM_NAME
    form.Size = _FormSize(width_u, height_u)
    form.ImageableArea = _FormRect(0, 0, width_u, height_u)
    try:
        updated = bool(winspool.SetFormW(handle, _FORM_NAME, 1, ctypes.byref(form)))
        added = False if updated else bool(winspool.AddFormW(handle, 1, ctypes.byref(form)))
        _forms_cache.pop(name, None)
        return updated or added
    except Exception:
        return False
    finally:
        try:
            winspool.ClosePrinter(handle)
        except Exception:
            pass


def _best_form(forms, width_mm: float, height_mm: float):
    """A real cut-sheet close to the ticket — never the continuous roll.

    Picking the 80×3276 mm roll used to look like a perfect fit in millimetres
    and then came out as a pile of papers: the driver paginates a 3 m page
    into many physical cuts.
    """
    near = [form for form in forms if abs(form[0] - width_mm) <= 12.0]
    pool = near or list(forms)
    sheets = [form for form in pool if form[1] <= _ROLL_MM]
    if not sheets:
        return None
    holds = [form for form in sheets if form[1] + 0.5 >= height_mm]
    candidates = holds or sheets
    # closest width, then the shortest sheet that still holds the invoice
    return min(candidates, key=lambda form: (
        abs(form[0] - width_mm),
        form[1] if form[1] + 0.5 >= height_mm else 10_000 - form[1],
    ))


def _printable_mm(printer) -> tuple[float, float]:
    """The area the driver will actually draw on, millimetres."""
    dpi = float(printer.resolution()) or 203.0
    rect = _paint_rect(printer, int(dpi))
    return rect.width() / dpi * 25.4, rect.height() / dpi * 25.4


def _paint_rect(printer, dpi: int) -> QRect:
    rect = printer.pageLayout().paintRectPixels(dpi)
    page_width = printer.pageLayout().pageSize().size(_MM).width()
    if page_width < 100.0:
        safe_width = max(
            1, int((page_width - 2 * _THERMAL_MARGIN_MM) * dpi / 25.4)
        )
        safe_width = min(safe_width, rect.width())
        excess = rect.width() - safe_width
        if excess:
            rect.adjust(excess // 2, 0, -(excess - excess // 2), 0)
    return rect


def _render_document(document: QTextDocument, printer) -> tuple[QImage, QRect]:
    """Render the complete receipt once as a printer-resolution bitmap."""
    dpi = max(72, int(printer.resolution() or 203))
    rect = _paint_rect(printer, dpi)
    if rect.width() <= 0 or rect.height() <= 0:
        raise RuntimeError("الطابعة لم تترك مساحة صالحة للطباعة.")
    width_css = rect.width() * 96.0 / dpi
    document.setTextWidth(width_css)
    image_height = max(1, math.ceil(document.size().height() * dpi / 96.0))
    image = QImage(rect.width(), image_height, QImage.Format.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise RuntimeError("تعذّر تجهيز صورة الفاتورة للطباعة.")
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    if not painter.isActive():
        raise RuntimeError("تعذّر بدء تجهيز صورة الفاتورة للطباعة.")
    try:
        painter.scale(dpi / 96.0, dpi / 96.0)
        document.drawContents(painter)
    finally:
        painter.end()
    return image.convertToFormat(QImage.Format.Format_Grayscale8), rect


def _printer_left_shift(printer, dpi: int) -> int:
    if printer.printerName().casefold() == "xp-80c":
        return int(round(_XP80C_LEFT_SHIFT_MM * dpi / 25.4))
    return 0


def _print_document(document: QTextDocument, printer) -> tuple[int, int]:
    """Send one bitmap to the printer instead of asking the driver to paginate text."""
    image, rect = _render_document(document, printer)
    target_size = image.size().scaled(
        QSize(rect.width(), rect.height()), Qt.AspectRatioMode.KeepAspectRatio,
    )
    driver_rect = printer.pageLayout().paintRectPixels(printer.resolution())
    target_x = (rect.left() - driver_rect.left()
                + (rect.width() - target_size.width()) // 2
                - _printer_left_shift(printer, printer.resolution()))
    target_y = rect.top() - driver_rect.top()
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("تعذّر بدء مهمة الطباعة.")
    try:
        painter.drawImage(
            target_x, target_y,
            image.scaled(target_size, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation),
        )
    finally:
        painter.end()
    return image.width(), image.height()


def _try_layout(printer, width_mm: float, height_mm: float, margin: float, match) -> bool:
    layout = QPageLayout(_page_size(width_mm, height_mm, match), _PORTRAIT,
                         QMarginsF(margin, margin, margin, margin))
    if not printer.setPageLayout(layout):
        return False
    page = printer.pageLayout().pageSize().size(_MM)
    return abs(page.width() - width_mm) <= 4.0 and abs(page.height() - height_mm) <= 12.0


def _try_supported_form(printer, width_mm: float, height_mm: float,
                        margin: float) -> bool:
    """Choose a supported cut sheet long enough for the complete receipt."""
    forms = []
    for form in QPrinterInfo(printer).supportedPageSizes():
        size = form.size(_MM)
        if size.width() > 0 and 0 < size.height() <= _ROLL_MM:
            forms.append((size.width(), size.height(), form))
    receipt = next((
        form for form in forms
        if form[2].name().casefold() == _FORM_NAME.casefold()
        and form[1] + 0.5 >= height_mm
    ), None)
    if receipt is not None:
        layout = QPageLayout(receipt[2], _PORTRAIT,
                             QMarginsF(margin, margin, margin, margin))
        if printer.setPageLayout(layout):
            page = printer.pageLayout().pageSize().size(_MM)
            if (abs(page.width() - receipt[0]) <= 0.5
                    and abs(page.height() - receipt[1]) <= 0.5):
                return True
    near = [form for form in forms if abs(form[0] - width_mm) <= 12.0]
    pool = near or forms
    candidates = [form for form in pool if form[1] + 0.5 >= height_mm]
    if not candidates:
        return False
    selected = min(candidates, key=lambda form: (
        abs(form[0] - width_mm),
        form[1],
    ))
    layout = QPageLayout(selected[2], _PORTRAIT,
                         QMarginsF(margin, margin, margin, margin))
    if not printer.setPageLayout(layout):
        return False
    page = printer.pageLayout().pageSize().size(_MM)
    return (
        abs(page.width() - selected[0]) <= 0.5
        and abs(page.height() - selected[1]) <= 0.5
        and page.height() <= _ROLL_MM
        and page.height() + 0.5 >= height_mm
    )


def _apply_paper(printer, width_mm: float, height_mm: float, margin: float):
    """Hand the job a sheet Windows will accept; returns ``(exact, note)``.

    The sheet finally granted is read back with :func:`_printable_mm` and the
    caller must lay the document out to *that* width.  Qt obeys an 80 mm text
    width on a 72 mm page without complaint and simply loses the right-hand
    column — the invoice came out complete on screen and cut off on paper.
    """
    height_mm = min(max(height_mm, 40.0), _ROLL_MM)
    wanted = (width_mm, height_mm)
    name = printer.printerName()
    if _try_supported_form(printer, width_mm, height_mm, margin):
        return True, ""
    _register_receipt_form(name, width_mm, height_mm)
    try:
        printer.setPrinterName(name)
    except Exception:
        pass
    for match in (_EXACT, _FUZZY):
        if _try_layout(printer, width_mm, height_mm, margin, match):
            return True, ""
    fallback = _best_form(_driver_forms(name), width_mm, height_mm)
    if fallback and _try_layout(printer, fallback[0], fallback[1], margin, _EXACT):
        return False, (f"ويندوز لا يعرف ورق {wanted[0]:g}×{wanted[1]:.0f} مم، "
                       f"فتُطبع على ورق الطابعة {fallback[0]:.1f}×{fallback[1]:.1f} مم.")
    # Last resort: still refuse the 3 m roll.  Leave whatever sheet is current
    # only if it is already a short ticket.
    granted_w, granted_h = _printable_mm(printer)
    page = printer.pageLayout().pageSize().size(_MM)
    if page.height() <= _ROLL_MM and granted_h <= _ROLL_MM:
        return False, (f"تعريف «{name}» لا يقبل مقاسات ورق مخصّصة، "
                       f"فستطبع الفاتورة على {page.width():.1f}×{page.height():.1f} مم.")
    # Force a compact layout even if the driver reports a roll; Qt will clip
    # the paint rect to this size on drivers that honour setPageLayout loosely.
    printer.setPageLayout(QPageLayout(
        _page_size(width_mm, height_mm, _FUZZY), _PORTRAIT,
        QMarginsF(margin, margin, margin, margin)))
    return False, (f"تعريف «{name}» يعرض رولًا طويلًا، "
                   f"تم فرض ورق {width_mm:g}×{height_mm:.0f} مم حتى لا تخرج عدة أوراق.")


def _printable_logo(settings, folder: Path | None, width_mm: float):
    """A 1-bit copy of the shop logo: thermal paper has no grey, so a colour
    photo would come out as an unreadable dithered blob.

    Returns ``(path, pixel-width-at-_PRINT_DPI, warning)``.
    """
    configured_path = str(settings.get("logo_path") or "").strip()
    if not configured_path or folder is None:
        return None, 0, ""
    path = Path(configured_path)
    if not path.is_absolute():
        path = folder / path
    if not path.is_file():
        return None, 0, f"صورة الشعار المحفوظة غير موجودة ({path})."
    image = QImage(str(path))
    if image.isNull():
        return None, 0, "ملف الشعار لا يُقرأ كصورة."
    target = max(1, int(_logo_mm(settings, width_mm) * _PRINT_DPI / 25.4))
    image = image.scaled(target, target, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    gray = image.convertToFormat(QImage.Format_Grayscale8)
    mono = QImage(gray.size(), QImage.Format_Mono)
    mono.setColorTable([0xFF000000, 0xFFFFFFFF])
    mono.fill(1)
    for y in range(gray.height()):
        for x in range(gray.width()):
            if gray.pixel(x, y) & 0xFF < 200:
                mono.setPixel(x, y, 0)
    if mono.isNull():
        return None, 0, "تعذّر تجهيز الشعار للطباعة الحرارية."
    try:
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / "receipt_logo_print.png"
        if not mono.save(str(out)):
            return None, 0, "تعذّر حفظ نسخة الشعار الحرارية."
    except OSError as exc:
        return None, 0, f"تعذّر حفظ نسخة الشعار: {exc}"
    return out, mono.width(), ""


def _hr() -> str:
    return ('<table width="100%" cellspacing="0" cellpadding="0" style="margin:3px 0">'
            '<tr><td style="border-top:1px solid #000000;font-size:1px;height:0">'
            f"{NBSP}</td></tr></table>")


def _dotted_rule() -> str:
    return ('<table width="100%" cellspacing="0" cellpadding="0" style="margin:2px 0">'
            '<tr><td style="border-top:1px dotted #000000;font-size:1px;height:0">'
            f"{NBSP}</td></tr></table>")


def _receipt_html(settings, title, details, items, total, paid,
                  width_mm: float, logo) -> str:
    pt = min(_font_pt(settings), 10.0)
    shop = escape(str(settings.get("business_name") or "WE Gaming").strip())
    display_title = "إيصال حساب" if "جلسة" in str(title) else str(title)
    phone = str(settings.get("phone") or "").strip()
    message = str(settings.get("message") or "").strip()
    detail_rows = []
    cashier = ""
    metadata = {}
    for row in (details or []):
        if not isinstance(row, (tuple, list)) or len(row) < 2:
            continue
        label, value = row[0], row[1]
        label = str(label)
        normalized_label = " ".join(label.split())
        if any(word in normalized_label for word in ("الكاشير", "المحاسب")):
            cashier = str(value or "").strip()
        elif "الجهاز" in normalized_label or normalized_label == "الوحدة":
            metadata["device"] = value
        elif any(word in normalized_label for word in ("رقم الجلسة", "رقم العملية", "الفاتورة")):
            metadata["number"] = value
        elif "التاريخ" in normalized_label:
            metadata["date"] = value
        elif any(word in normalized_label for word in ("بداية", "وقت البدء")):
            metadata["start"] = value
        elif any(word in normalized_label for word in ("انتهاء", "النهاية")):
            metadata["end"] = value
        elif "ترابيزة" in normalized_label:
            metadata["unit"] = value
        elif any(word in normalized_label for word in ("الدفعات المقدمة", "العميل")):
            continue
        elif any(word in normalized_label for word in ("المتبقي للتحصيل", "الفائض المطلوب رده")):
            continue
        elif any(word in normalized_label for word in ("المدة", "إجمالي الوقت")):
            metadata["duration"] = value
        else:
            detail_rows.append((label, value))
    for key in ("start", "end"):
        if metadata.get(key):
            metadata[key] = " ".join(str(metadata[key]).split())

    def clock(value):
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%H:%M")
        except ValueError:
            match = re.search(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", str(value))
            return match.group(0) if match else value

    now = datetime.now()
    date_text = str(metadata.get("date") or now.strftime("%Y-%m-%d %H:%M"))
    time_text = now.strftime("%H:%M:%S")
    try:
        parsed_date = datetime.fromisoformat(" ".join(date_text.replace("Z", "+00:00").split()))
        date_text = parsed_date.strftime("%d/%m/%Y")
        if "date" in metadata:
            time_text = parsed_date.strftime("%H:%M:%S")
    except ValueError:
        date_text = date_text[:10]
    parts = [
        '<html dir="rtl"><body style="font-family:Tahoma,\'Segoe UI\',Arial,'
        '\'Noto Sans Arabic\',sans-serif;font-size:{:g}pt;color:#000000;'
        'margin:0;padding:0;line-height:1.18">'.format(pt),
    ]
    if logo:
        from PySide6.QtCore import QUrl

        logo_path, logo_px = logo
        wide = max(1, int(logo_px / _PRINT_DPI * 25.4 * CSS_PX_PER_MM))
        parts.append(
            f'<p style="text-align:center;margin:0 0 1px">'
            f'<img src="{QUrl.fromLocalFile(str(logo_path)).toString()}" width="{wide}"></p>')
    parts.append(
        f'<p style="text-align:center;font-size:{pt + 2:g}pt;font-weight:bold;'
        f'margin:0">{shop}</p>'
    )
    if phone:
        parts.append(
            f'<p style="text-align:center;font-size:{max(pt - 1, 7):g}pt;margin:1px 0">'
            f'{_value(phone)}</p>'
        )
    parts.append(_hr())
    parts.append(
        f'<p style="text-align:center;font-size:{pt:g}pt;font-weight:bold;'
        f'margin:1px 0">{escape(display_title)}</p>'
    )
    device = metadata.get("device") or metadata.get("unit")
    if device:
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse"><tr>'
            f'<td style="{_PLAIN}width:34%;font-weight:bold;text-align:center">'
            f'{_value(time_text)}</td>'
            f'<td style="{_PLAIN}width:32%;font-weight:bold;text-align:center">'
            f'{_value(device)}</td>'
            f'<td style="{_PLAIN}width:34%;font-weight:bold;text-align:center">'
            f'{_value(date_text)}</td>'
            '</tr></table>'
        )
    else:
        parts.append(
            f'<p style="text-align:center;margin:1px 0">'
            f'{_value(date_text)}  {_value(time_text)}</p>'
        )
    parts.append(_hr())

    info_rows = [
        ("رقم العملية / ID", metadata.get("number")),
        ("الكاشير / Staff", cashier or None),
    ]
    info_rows.extend(detail_rows)
    info_html = "".join(
        "<tr>"
        f'<td style="{_PLAIN}width:52%;font-weight:bold">{_value(value)}</td>'
        f'<td style="{_PLAIN}width:48%;font-weight:bold">{_value(label)}</td>'
        "</tr>"
        for label, value in info_rows
        if value not in (None, "")
    )
    schedule_rows = [
        ("وقت البدء / Start", clock(metadata.get("start"))),
        ("وقت الانتهاء / End", clock(metadata.get("end"))),
        ("إجمالي الوقت / Duration", metadata.get("duration")),
    ]
    schedule_html = "".join(
        "<tr>"
        f'<td style="{_PLAIN}width:52%;font-weight:bold">{_value(value)}</td>'
        f'<td style="{_PLAIN}width:48%;font-weight:bold">{_value(label)}</td>'
        "</tr>"
        for label, value in schedule_rows
        if value not in (None, "")
    )
    if info_html:
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse">'
            + info_html + '</table>'
        )
    if schedule_html:
        parts.append(_hr())
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse">'
            + schedule_html + '</table>'
        )
    if info_html or schedule_html:
        parts.append(_dotted_rule())

    parts.append(_hr())
    parts.append(
        '<p style="text-align:center;font-weight:bold;margin:1px 0">'
        f'{"تفاصيل الطلبات" if "كافيه" in str(title) else "تفاصيل الوقت"}</p>'
    )
    parts.append(_hr())

    compact = width_mm < 70.0
    item_rows = []
    for row in (items or []):
        if not isinstance(row, dict):
            continue
        quantity = _num(row.get("quantity"))
        unit_price = _num(row.get("unit_price"))
        line_total = row.get("line_total")
        if line_total is None:
            line_total = quantity * unit_price
        name = (
            row.get("display_name") or row.get("name") or row.get("product_name")
            or row.get("item_name") or "صنف"
        )
        detail = (
            metadata.get("duration")
            if str(row.get("name") or "").startswith("جلسة ")
            else f'{_value(row.get("quantity"))} × {_amount(unit_price, compact)}'
        )
        item_rows.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse">'
            '<tr>'
            f'<td style="{_PLAIN}width:48%;font-weight:bold;text-align:left">'
            f'{_amount(line_total, compact)}</td>'
            f'<td style="{_PLAIN}width:52%;font-weight:bold;text-align:right">'
            f'{_value(name)}</td>'
            '</tr>'
            f'<tr><td colspan="2" style="font-size:{max(pt - 2, 7):g}pt">'
            f'{_value(detail)}'
            '</td></tr></table>'
            + _dotted_rule()
        )
    if item_rows:
        parts.extend(item_rows)
    elif metadata.get("device"):
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse"><tr>'
            f'<td style="{_PLAIN}width:50%;font-weight:bold">'
            f'{_amount(total, compact)}</td>'
            f'<td style="{_PLAIN}width:50%;font-weight:bold">'
            f'{_value(metadata["device"])}</td>'
            '</tr></table>'
        )
        if metadata.get("duration") or metadata.get("start"):
            parts.append(
                f'<p style="font-size:{max(pt - 2, 7):g}pt;margin:0">'
                f'{_value(metadata.get("duration") or metadata.get("start"))}</p>'
            )
        parts.append(_dotted_rule())
    if item_rows or device:
        parts.append(
            '<div style="background-color:#000000;height:3px;font-size:1px">'
            f'{NBSP}</div>'
        )
    else:
        parts.append(_hr())

    gaming_total = 0.0
    service_total = 0.0
    for row in (items or []):
        if not isinstance(row, dict):
            continue
        line_total = (row.get("line_total") if row.get("line_total") is not None
                      else _num(row.get("quantity")) * _num(row.get("unit_price")))
        name = str(row.get("name") or row.get("product_name")
                   or row.get("item_name") or "")
        normalized_name = name.casefold()
        if (name.startswith("جلسة ") or "وقت لعب" in name
                or "وقت اللعب" in name or "play time" in normalized_name):
            gaming_total += _num(line_total)
        else:
            service_total += _num(line_total)
    if gaming_total == 0.0 and "جلسة" in str(title):
        gaming_total = max(0.0, _num(total) - service_total)
    if not items:
        service_total = max(0.0, _num(total) - gaming_total)
    parts.append(
        '<table width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse">'
        f'<tr><td style="{_PLAIN}width:55%">{_amount(gaming_total, compact)}</td>'
        '<td style="border:0;padding:1px 2px;width:45%;font-weight:bold">'
        'إجمالي اللعب / PS Total</td></tr>'
        f'<tr><td style="{_PLAIN}width:55%">{_amount(service_total, compact)}</td>'
        '<td style="border:0;padding:1px 2px;width:45%;font-weight:bold">'
        'إجمالي الطلبات / Orders</td></tr>'
        "</table>")
    parts.append(_hr())
    parts.append(
        '<table width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse"><tr>'
        f'<td style="{_PLAIN}width:55%;font-weight:bold">كاش / Cash</td>'
        f'<td style="{_PLAIN}width:45%;font-weight:bold">طريقة الدفع</td>'
        '</tr><tr>'
        f'<td style="{_PLAIN}width:55%;font-size:{pt + 3:g}pt;font-weight:bold">'
        f'{_amount(total, compact)}</td>'
        '<td style="border:0;padding:1px 2px;width:45%;font-weight:bold">المطلوب</td>'
        '</tr></table>'
    )
    if message:
        parts.append(_hr())
        parts.append(_hr())
        parts.append(
            f'<p style="text-align:center;font-weight:bold;margin:5px 0">'
            f'{_value(message)}</p>')
    parts.append("</body></html>")
    return "".join(parts)


VIRTUAL_HINTS = ("microsoft", "onenote", "fax", "xps", "pdf", "save as", "generic")


def _live(name: str, spool: dict) -> bool:
    """A queue that can put ink on paper — not virtual, not text-only, not on a
    port that leads nowhere."""
    info = spool.get(name) or {}
    driver = str(info.get("driver") or "")
    port = str(info.get("port") or "")
    joined = f"{name} {driver}".casefold()
    if any(hint in joined for hint in VIRTUAL_HINTS):
        return False
    if any(hint in driver.casefold() for hint in TEXT_ONLY_HINTS):
        return False
    return not port.casefold().startswith(DEAD_PORTS)


def _resolve_printer(saved: str, spool: dict) -> tuple[str, str]:
    """The queue to use right now, plus what had to change to get there.

    Re-plugging a USB thermal printer makes Windows rename its queue — XP-80C
    turns into «XP-80C (copy 3)» — and then the saved name matches nothing and
    every invoice fails in silence.  Falling back to the Windows default, or to
    the only real printer on the machine, keeps the shop running; the caller
    saves the new name and says out loud that it switched.
    """
    available = [info.printerName() for info in QPrinterInfo.availablePrinters()]
    if saved:
        match = next((name for name in available
                      if name.casefold() == saved.casefold()), None)
        if match:
            return match, ""
    default = QPrinterInfo.defaultPrinter().printerName()
    for candidate in ([default] if default else []) + available:
        if not _live(candidate, spool):
            continue
        if saved:
            return candidate, (f'طابعة ويندوز باسم «{saved}» لم تعد موجودة على هذا '
                               f'الجهاز، فتم التحويل إلى «{candidate}».')
        return candidate, (f'لم تُحدَّد طابعة بعد، فتم اختيار «{candidate}» '
                           "وحفظها في الإعدادات.")
    if saved:
        return "", f'طابعة ويندوز باسم «{saved}» غير موجودة على هذا الجهاز.'
    return "", "لم تُحدَّد طابعة."


def print_receipt(parent, db, title, details, items, total, paid) -> bool:
    """Render one invoice straight onto the saved printer; False means nothing
    reached Windows and the reason was shown and logged."""
    try:
        settings = db.get_receipt_settings()
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        _log(db, f"[{title}] تعذّرت قراءة إعدادات الطباعة — {message}")
        show_error(parent, f"تعذّرت قراءة إعدادات الطباعة.\n\n{message}")
        return False
    details = _receipt_details(parent, details)
    spool = win_printers()
    name, note = _resolve_printer(str(settings.get("printer_name") or "").strip(), spool)
    label = name or "(بدون طابعة)"
    if not name:
        message = (note or "لم يتم اختيار طابعة.")
        _log(db, f"[{title}] {label}: {message}")
        show_error(parent, message + "\n\nاختر الطابعة من الإعدادات ← طباعة الفاتورة.")
        return False
    if note:
        _log(db, f"[{title}] {label}: {note}")
        try:  # remember the switch so the next invoice does not have to guess
            db.update_app_settings({"receipt_printer": name})
        except Exception:
            pass
    problems = _problems(name, spool)

    mode = getattr(QPrinter, "PrinterResolution", QPrinter.HighResolution)
    printer = QPrinter(mode)
    printer.setPrinterName(name)   # returns void in Qt 6 — verify by reading back
    if not printer.isValid() or printer.printerName() != name:
        message = f"تعذّر تهيئة الطابعة «{name}»."
        _log(db, f"[{title}] {label}: {message}")
        show_error(parent, message)
        return False
    try:
        printer.setCopyCount(1)
    except Exception:
        pass
    try:
        printer.setColorMode(QPrinter.ColorMode.GrayScale)
    except Exception:
        pass
    try:
        if printer.resolution() > 400:
            printer.setResolution(203)
    except Exception:
        pass

    width_mm, fixed_height = _paper(settings.get("paper_size"))
    margin = _THERMAL_MARGIN_MM if width_mm < 100.0 else 10.0
    logo, logo_px, logo_warning = _printable_logo(settings, _data_dir(db), width_mm)
    if logo_warning:
        problems.append(logo_warning)

    document = QTextDocument()
    document.setDocumentMargin(0)
    # Page height and wrapping depend on one another, so settle the paper size
    # before rasterizing the finished layout for the printer.
    height_mm = fixed_height or 120.0
    exact = False
    granted_mm = width_mm
    content_mm = printable_height = 0.0
    paper_note = ""
    for attempt in range(3):
        exact, paper_note = _apply_paper(printer, width_mm, height_mm, margin)
        granted_mm, printable_height = _printable_mm(printer)
        document.setHtml(_receipt_html(settings, title, details, items, total, paid,
                                       granted_mm, (logo, logo_px) if logo else None))
        document.setTextWidth(max(1.0, granted_mm * CSS_PX_PER_MM))
        content_mm = document.size().height() / CSS_PX_PER_MM
        wanted = fixed_height or min(max(content_mm + 2 * margin + 8.0, 40.0), _ROLL_MM)
        if abs(wanted - height_mm) < 0.75 or attempt == 2:
            break
        height_mm = wanted
    if paper_note:
        _log(db, f"[{title}] {label}: {paper_note}")
    if content_mm + 2 * margin > printable_height + 8.0 and printable_height <= _ROLL_MM:
        problems.append(f"الفاتورة أطول من الورق ({content_mm + 2 * margin:.0f} مم في "
                        f"{printable_height:.0f} مم) وسيتم تصغيرها لتناسب ورقة واحدة.")

    for problem in problems:
        _log(db, f"[{title}] {label}: {problem}")
    try:
        _print_document(document, printer)
    except Exception as exc:  # the shipped code let Qt errors escape silently
        message = f"{type(exc).__name__}: {exc}"
        _log(db, f"[{title}] {label}: فشل — {message}")
        show_error(parent, f"تعذرت الطباعة على «{name}».\n\n{message}")
        return False
    _log(db, f"[{title}] {label}: أُرسلت ورقة عرضها {granted_mm:.1f} مم "
             f"ومحتواها {content_mm:.0f} مم لويندوز"
             + ("" if not problems else " مع تحذير"))
    if problems:
        show_error(
            parent,
            (note + "\n\n" if note else "")
            + "ويندوز استلم الفاتورة لكن قد لا تظهر بشكل صحيح على الورق، لأن:\n\n"
            + "\n\n".join(f"• {problem}" for problem in problems)
            + f"\n\nالتفاصيل مسجّلة في ملف {LOG_NAME} داخل مجلد البرنامج.",
        )
    elif note:
        show_info(parent, note + "\n\nلو دي مش طابعة الفواتير، غيّرها من "
                                 "الإعدادات ← طباعة الفاتورة.")
    return True


print_receipt._printfix = True


def _bind_print_receipt(module, attr: str = "print_receipt") -> None:
    """Install the thermal path without wiping a wrapper that already calls it.

    ``sessiontime`` adds «بداية الجلسة» on top of this function.  Replacing that
    wrapper on a later ``install()`` would drop the extra line off the ticket.
    """
    if module is None:
        return
    current = getattr(module, attr, None)
    if current is print_receipt:
        return
    if getattr(current, "_printfix", False) or getattr(current, "_sessiontime", False):
        return
    setattr(module, attr, print_receipt)


def _install_renderer() -> None:
    """Put the new path behind every name the app actually calls.

    ``pages.sessions`` and ``pages.cafe`` each did ``from .printing import
    print_receipt``, so each holds its own binding; ``sessiontime`` layers its
    «بداية الجلسة» line on top of whichever binding it finds first.
    """
    _bind_print_receipt(sys.modules.get("hossgaming.printing"))
    for name in ("hossgaming.pages.sessions", "hossgaming.pages.cafe"):
        _bind_print_receipt(sys.modules.get(name))


# ----------------------------------------------------- shift handover report
def _handover_html(shift, movements, width_mm: float) -> str:
    pt = 8.5 if width_mm < 100.0 else 10.0
    title = "تقرير تسليم واستلام وردية"
    actual = money(shift["actual_cash"]) if shift["actual_cash"] is not None else "-"
    difference = money(shift["difference"]) if shift["difference"] is not None else "-"
    summary = [
        ("رقم الوردية", shift["id"]),
        ("الموظف", shift["display_name"]),
        ("بداية الوردية", shift["opened_at"]),
        ("نهاية الوردية", shift["closed_at"] or "مفتوحة"),
        ("رصيد افتتاحي", money(shift["opening_cash"])),
        ("الرصيد المتوقع", money(shift["expected_cash"])),
        ("النقدية الفعلية", actual),
        ("الفرق", difference),
        ("سبب الفرق", shift["difference_note"] or "-"),
        ("ملاحظة التسليم", shift["handover_note"] or "-"),
    ]
    kind_ar = {
        "in": "قبض",
        "out": "صرف",
        "withdraw": "سحب",
        "deposit": "إيداع",
        "sale": "بيع",
        "session": "جلسة",
    }
    parts = [
        '<html dir="rtl"><body style="font-family:Tahoma,\'Segoe UI\',Arial,'
        '\'Noto Sans Arabic\',sans-serif;font-size:{:g}pt;color:#000000;'
        'margin:0;padding:0;line-height:1.25">'.format(pt),
        f'<p style="text-align:center;font-size:{pt + 2:g}pt;'
        f'font-weight:bold;margin:0 0 4px">{title}</p>',
        '<table width="100%" cellspacing="0" cellpadding="0" '
        'style="border-collapse:collapse">',
    ]
    for label, value in summary:
        parts.append(
            "<tr>"
            f'<td style="{_PLAIN}width:58%">{_value(value)}</td>'
            f'<td style="{_PLAIN}width:42%;font-weight:bold">{_value(label)}</td>'
            "</tr>"
        )
    parts.extend([
        "</table>",
        _hr(),
        f'<p style="font-weight:bold;margin:1px 0 3px">حركات الوردية '
        f'({len(movements)})</p>',
    ])
    if width_mm < 100.0:
        for row in movements:
            kind = kind_ar.get(row["kind"], row["kind"])
            parts.append(
                '<table width="100%" cellspacing="0" cellpadding="0" '
                'style="border-collapse:collapse">'
                "<tr>"
                f'<td style="{_BOX}width:58%;font-weight:bold">{_value(kind)}</td>'
                f'<td style="{_BOX}width:42%;text-align:left">{_amount(row["amount"])}</td>'
                "</tr>"
                f'<tr><td colspan="2" style="{_PLAIN}">'
                f'{_value(row["created_at"])}<br>'
                f'السبب: {_value(row["reason"])}<br>'
                f'المستخدم: {_value(row["display_name"])}</td></tr>'
                "</table>"
            )
    else:
        parts.append(
            '<table width="100%" cellspacing="0" cellpadding="0" '
            'style="border-collapse:collapse;table-layout:fixed">'
            "<tr>"
            f'<th style="{_BOX}width:21%">الوقت</th>'
            f'<th style="{_BOX}width:14%">النوع</th>'
            f'<th style="{_BOX}width:17%">المبلغ</th>'
            f'<th style="{_BOX}width:24%">السبب</th>'
            f'<th style="{_BOX}width:24%">المستخدم</th>'
            "</tr>"
            + "".join(
                "<tr>"
                f'<td style="{_BOX}">{_value(row["created_at"])}</td>'
                f'<td style="{_BOX}">{_value(kind_ar.get(row["kind"], row["kind"]))}</td>'
                f'<td style="{_BOX}">{_amount(row["amount"])}</td>'
                f'<td style="{_BOX}">{_value(row["reason"])}</td>'
                f'<td style="{_BOX}">{_value(row["display_name"])}</td>'
                "</tr>"
                for row in movements
            )
            + "</table>"
        )
    if not movements:
        parts.append('<p style="text-align:center;margin:2px 0">لا توجد حركات</p>')
    parts.extend([
        _hr(),
        '<p style="margin:2px 0">سياسة التسليم: تُغلق الوردية الحالية بعد عدّ '
        'النقدية، ثم تُفتح وردية جديدة للموظف المستلم بنفس المبلغ الفعلي. '
        'لا يُسمح بوجود ورديتين مفتوحتين على الخزنة.</p>',
        "</body></html>",
    ])
    return "".join(parts)


def _print_shift_handover(parent, shift, movements) -> bool:
    db = getattr(parent, "db", None)
    if db is None:
        show_error(parent, "تعذّرت قراءة قاعدة بيانات تقرير الوردية.")
        return False
    title = "تقرير تسليم الوردية"
    try:
        settings = db.get_receipt_settings()
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        _log(db, f"[{title}] تعذّرت قراءة إعدادات الطباعة — {message}")
        show_error(parent, f"تعذّرت قراءة إعدادات الطباعة.\n\n{message}")
        return False
    spool = win_printers()
    name, note = _resolve_printer(str(settings.get("printer_name") or "").strip(), spool)
    if not name:
        message = note or "لم يتم اختيار طابعة."
        _log(db, f"[{title}] (بدون طابعة): {message}")
        show_error(parent, message + "\n\nاختر الطابعة من الإعدادات ← طباعة الفاتورة.")
        return False
    if note:
        _log(db, f"[{title}] {name}: {note}")
        try:
            db.update_app_settings({"receipt_printer": name})
        except Exception:
            pass
    problems = _problems(name, spool)
    printer = QPrinter(getattr(QPrinter, "PrinterResolution", QPrinter.HighResolution))
    printer.setPrinterName(name)
    if not printer.isValid() or printer.printerName() != name:
        message = f"تعذّر تهيئة الطابعة «{name}»."
        _log(db, f"[{title}] {name}: {message}")
        show_error(parent, message)
        return False
    printer.setCopyCount(1)
    try:
        printer.setColorMode(QPrinter.ColorMode.GrayScale)
        if printer.resolution() > 400:
            printer.setResolution(203)
    except Exception:
        pass

    width_mm, fixed_height = _paper(settings.get("paper_size"))
    margin = _THERMAL_MARGIN_MM if width_mm < 100.0 else 10.0
    document = QTextDocument()
    document.setDocumentMargin(0)
    height_mm = fixed_height or 120.0
    content_mm = printable_height = granted_mm = 0.0
    paper_note = ""
    for attempt in range(3):
        _, paper_note = _apply_paper(printer, width_mm, height_mm, margin)
        granted_mm, printable_height = _printable_mm(printer)
        document.setHtml(_handover_html(shift, movements, granted_mm))
        document.setTextWidth(max(1.0, granted_mm * CSS_PX_PER_MM))
        content_mm = document.size().height() / CSS_PX_PER_MM
        wanted = fixed_height or min(max(content_mm + 2 * margin + 8.0, 40.0), _ROLL_MM)
        if abs(wanted - height_mm) < 0.75 or attempt == 2:
            break
        height_mm = wanted
    if paper_note:
        _log(db, f"[{title}] {name}: {paper_note}")
    if content_mm + 2 * margin > printable_height + 8.0:
        problems.append("تقرير الوردية أطول من الورق المتاح وسيتم تصغيره لورقة واحدة.")
    for problem in problems:
        _log(db, f"[{title}] {name}: {problem}")
    try:
        _print_document(document, printer)
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        _log(db, f"[{title}] {name}: فشل — {message}")
        show_error(parent, f"تعذّرت الطباعة على «{name}».\n\n{message}")
        return False
    _log(db, f"[{title}] {name}: أُرسل تقرير بعرض {granted_mm:.1f} مم "
             f"ومحتوى {content_mm:.0f} مم لويندوز"
             + ("" if not problems else " مع تحذير"))
    if problems:
        show_error(
            parent,
            "ويندوز استلم تقرير الوردية لكن قد لا يظهر بشكل صحيح على الورق، لأن:\n\n"
            + "\n\n".join(f"• {problem}" for problem in problems)
            + f"\n\nالتفاصيل مسجّلة في ملف {LOG_NAME} داخل مجلد البرنامج.",
        )
    elif note:
        show_info(parent, note + "\n\nلو دي مش طابعة الفواتير، غيّرها من "
                                 "الإعدادات ← طباعة الفاتورة.")
    return True


def _install_shift_report() -> None:
    for name in (
        "hossgaming.printing",
        "hossgaming.pages.cashbox",
        "hossgaming.pages.cafe",
    ):
        module = sys.modules.get(name)
        if module is None:
            continue
        current = getattr(module, "print_shift_handover", None)
        if current is None or getattr(current, "_printfix", False):
            continue
        _print_shift_handover._printfix = True
        module.print_shift_handover = _print_shift_handover


# ------------------------------------------------- the room screen's invoice
def _invoice_snapshot(db: Database, device_id: int):
    """The same numbers the device card collects before it ends a session."""
    session = db.get_open_session(device_id)
    if session is None:
        return None
    device = db.get_device(device_id)
    device_name = device["name"] if device else f"جهاز {device_id}"
    booking_type = str(session["booking_type"] or "")
    booking_label = {
        "individual": "فردي",
        "multi": "جماعي",
        "per_visit": "بالزيارة",
        "hourly": "فردي",
    }.get(booking_type)
    seconds = elapsed_seconds(session)
    gaming = session_charge(seconds, session["hourly_rate"],
                            session["booking_type"], session["fixed_charge"])
    tab = db.get_open_device_tab(device_id)
    order_rows = list(db.device_tab_items(int(tab["id"]))) if tab else []
    deposits = list(db.list_session_deposits(int(session["id"])))
    orders = sum(float(row["line_total"]) for row in order_rows)
    prepaid = db.session_deposits_total(int(session["id"])) if deposits else 0.0
    total = round(gaming + orders, 2)
    return {
        "device_name": device_name,
        "session_id": int(session["id"]),
        "customer": str(session["customer_name"] or "—"),
        "ended_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "seconds": seconds,
        "gaming": gaming,
        "orders": orders,
        "prepaid": prepaid,
        "total": total,
        "deposit_text": "، ".join(
            f"{row['customer_name']}: {money(float(row['amount']))}"
            for row in deposits
        ) or "لا توجد",
        "items": [
            {
                "name": f"جلسة {device_name}",
                "display_name": (
                    f"{device_name} (مفتوح - {booking_label})"
                    if booking_label else device_name
                ),
                "quantity": 1, "unit_price": gaming, "line_total": gaming,
            },
        ] + [
            {"name": row["product_name"], "quantity": int(row["quantity"]),
             "unit_price": float(row["unit_price"]),
             "line_total": float(row["line_total"])}
            for row in order_rows
        ],
    }


def _build_details(snapshot) -> list:
    return [
        ("الجهاز", snapshot["device_name"]),
        ("رقم الجلسة", str(snapshot["session_id"])),
        ("العميل", snapshot["customer"]),
        ("المدة", format_duration(snapshot["seconds"])),
        ("التاريخ", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("وقت الانتهاء", snapshot["ended_at"]),
        ("الدفعات المقدمة", snapshot["deposit_text"]),
        ("المتبقي للتحصيل", money(max(0.0, snapshot["total"] - snapshot["prepaid"]))),
        ("الفائض المطلوب رده", money(max(0.0, snapshot["prepaid"] - snapshot["total"]))),
    ]


def _finalize_invoice_snapshot(db: Database, snapshot) -> None:
    row = db._conn.execute(
        "SELECT status, accumulated_seconds, ended_at, charge FROM sessions WHERE id = ?",
        (snapshot["session_id"],),
    ).fetchone()
    if row is None or row["status"] != "ended" or not row["ended_at"]:
        raise RuntimeError("تعذّر قراءة المدة والمبلغ النهائيين للجلسة.")
    if not snapshot["items"]:
        raise RuntimeError("لا يوجد بند لعب في فاتورة الجلسة.")

    gaming = float(row["charge"] or 0.0)
    snapshot["seconds"] = int(row["accumulated_seconds"] or 0)
    snapshot["gaming"] = gaming
    snapshot["ended_at"] = str(row["ended_at"]).replace("T", " ")[:16]
    snapshot["total"] = round(gaming + float(snapshot["orders"]), 2)
    snapshot["items"][0]["unit_price"] = gaming
    snapshot["items"][0]["line_total"] = gaming


def _wrap_end(cls, module) -> None:
    original = getattr(cls, "_end", None)
    if original is None or getattr(cls, "_printfix_end", False):
        return
    names = set(getattr(getattr(original, "__code__", None), "co_names", ()))
    already_prints = "print_receipt" in names

    def _end(self):
        db = self.db
        snapshot_error = None
        try:
            snapshot = _invoice_snapshot(db, int(self.device_id))
        except Exception as exc:
            snapshot = None
            snapshot_error = f"{type(exc).__name__}: {exc}"
            _log(db, f"تعذّر تجهيز فاتورة شاشة الغرفة: {snapshot_error}")
        result = original(self)
        if already_prints:
            return result
        try:  # only print when the shipped code really closed the session
            if db.get_open_session(int(self.device_id)) is not None:
                return result
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            _log(db, f"تعذّر التحقق من إنهاء الجلسة قبل الطباعة: {message}")
            show_error(self, f"تعذّر التحقق من إنهاء الجلسة قبل طباعة الفاتورة.\n\n{message}")
            return result
        if snapshot is None:
            if snapshot_error:
                show_error(self, f"تعذّر تجهيز بيانات فاتورة الجلسة.\n\n{snapshot_error}")
            return result
        try:
            _finalize_invoice_snapshot(db, snapshot)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            _log(db, f"تعذّر تجهيز بيانات الفاتورة النهائية: {message}")
            show_error(self, f"تعذّر تجهيز بيانات الفاتورة النهائية.\n\n{message}")
            return result
        printing = sys.modules.get("hossgaming.printing")
        runner = getattr(module, "print_receipt", None) or getattr(
            printing, "print_receipt", None)
        if runner is None:
            message = "مسار طباعة الفاتورة غير متاح."
            _log(db, message)
            show_error(self, message)
            return result
        try:
            runner(self, db, "فاتورة جلسة", _build_details(snapshot),
                   snapshot["items"], snapshot["total"], snapshot["total"])
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            _log(db, f"فاتورة شاشة الغرفة: {message}")
            show_error(self, f"تعذرت طباعة فاتورة الجلسة.\n\n{message}")
        return result

    _end._printfix = True
    cls._end = _end
    cls._printfix_end = True


def _patch_detail_page() -> None:
    module = sys.modules.get("hossgaming.pages.sessions")
    if module is None:
        return
    cls = getattr(module, "DeviceDetailPage", None)
    if cls is not None:
        _wrap_end(cls, module)
    card_cls = getattr(module, "DeviceCard", None)
    if card_cls is not None:
        _wrap_card_end(card_cls, module)


def _wrap_card_end(cls, module) -> None:
    """Print one thermal receipt after the device-card session ends."""
    original = getattr(cls, "_end", None)
    if original is None or getattr(original, "_printfix_card_end", False):
        return

    def _end(self, *args, **kwargs):
        calls = []
        db = self.db
        device_id = int(self.device_id)
        prior_runner = getattr(module, "print_receipt", None)
        snapshot = None
        snapshot_error = None
        try:
            snapshot = _invoice_snapshot(db, device_id)
        except Exception as exc:
            snapshot_error = f"{type(exc).__name__}: {exc}"
            _log(db, f"تعذّر تجهيز فاتورة بطاقة الجهاز: {snapshot_error}")

        def capture(parent, db, title, details, items, total, paid):
            calls.append((parent, db, title, details, items, total, paid))
            return True

        module.print_receipt = capture
        try:
            result = original(self, *args, **kwargs)
        finally:
            module.print_receipt = prior_runner

        try:
            if self.db.get_open_session(device_id) is not None:
                return result
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            _log(db, f"تعذّر التحقق من إنهاء الجلسة قبل الطباعة: {message}")
            show_error(self, f"تعذّر التحقق من إنهاء الجلسة قبل طباعة الفاتورة.\n\n{message}")
            return result

        if snapshot is not None:
            try:
                _finalize_invoice_snapshot(db, snapshot)
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                _log(db, f"تعذّر تجهيز بيانات الفاتورة النهائية: {message}")
                show_error(self, f"تعذّر تجهيز بيانات الفاتورة النهائية.\n\n{message}")
                return result

        if calls:
            if len(calls) > 1:
                _log(db, "تم توحيد طلبات طباعة إنهاء الجلسة في فاتورة واحدة.")
        elif snapshot is None and snapshot_error is None:
            return result
        if snapshot is not None:
            invoice = (
                self, db, "فاتورة جلسة", _build_details(snapshot),
                snapshot["items"], snapshot["total"], snapshot["total"],
            )
        elif calls:
            invoice = calls[0]
        else:
            message = snapshot_error or "تعذّر قراءة بيانات الجلسة قبل إنهائها."
            _log(db, f"فاتورة بطاقة الجهاز لم تُطبع: {message}")
            show_error(self, f"تعذّر تجهيز بيانات فاتورة الجلسة.\n\n{message}")
            return result

        runner = prior_runner
        if not (getattr(runner, "_printfix", False)
                or getattr(runner, "_sessiontime", False)):
            runner = print_receipt
        try:
            runner(*invoice)
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            _log(db, f"فاتورة بطاقة الجهاز: فشل — {message}")
            show_error(self, f"تعذرت طباعة فاتورة الجلسة.\n\n{message}")
        return result

    _end._printfix_card_end = True
    cls._end = _end


def _patch_cafe_receipt() -> None:
    """The cafe screen used its own A4 dialog; send it through the ticket path."""
    module = sys.modules.get("hossgaming.pages.cafe")
    if module is None:
        return
    cls = getattr(module, "CafePage", None)
    original = getattr(cls, "_print_receipt", None) if cls else None
    if original is None or getattr(cls, "_printfix_cafe", False):
        return

    def _print_receipt(self, tab, total, paid):
        printing = sys.modules.get("hossgaming.printing")
        runner = getattr(module, "print_receipt", None) or getattr(
            printing, "print_receipt", None)
        if runner is None:
            return original(self, tab, total, paid)
        try:
            items = list(self.db.table_tab_items(int(tab["id"])))
        except Exception:
            items = []
        table = ""
        try:
            table = str(self.selected_label.text())
        except Exception:
            table = ""
        details = [
            ("الترابيزة", table or "—"),
            ("الفاتورة", str(int(tab["id"]))),
            ("التاريخ", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ]
        rows = [
            {"name": row["product_name"], "quantity": int(row["quantity"]),
             "unit_price": float(row["unit_price"]),
             "line_total": float(row["line_total"])}
            for row in items
        ]
        runner(self, self.db, "فاتورة كافيه", details, rows, total, paid)

    _print_receipt._printfix = True
    cls._print_receipt = _print_receipt
    cls._printfix_cafe = True


# ------------------------------------------------- the one-click test print
def _add_test_button(page) -> None:
    if getattr(page, "_printfix_button", False):
        return
    combo = getattr(page, "printer_combo", None)
    if combo is None:
        return
    holder = _holder_layout(combo)
    if holder is None:
        return
    index = holder.indexOf(combo)
    button = QPushButton("طباعة تجربة")
    button.setObjectName("printfixTest")
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(lambda _checked=False: _test_print(page))
    holder.insertWidget(index + 1, button)
    page._printfix_button = button
    page._printfix_test_button = True


def _holder_layout(widget):
    layout = widget.parentWidget().layout() if widget.parentWidget() else None
    return _search(layout, widget)


def _search(layout, widget):
    if layout is None:
        return None
    for index in range(layout.count()):
        if layout.itemAt(index).widget() is widget:
            return layout
        nested = layout.itemAt(index).layout()
        found = _search(nested, widget)
        if found is not None:
            return found
    return None


def _test_print(page) -> None:
    printing = sys.modules.get("hossgaming.printing")
    runner = getattr(printing, "print_receipt", None)
    if runner is None:
        show_error(page, "نظام الطباعة غير متاح في هذا الإصدار.")
        return
    try:
        name = str(page.db.get_receipt_settings().get("printer_name") or "").strip()
    except Exception:
        name = ""
    details = [
        ("رقم الفاتورة", "TEST-0001"),
        ("العميل", "عميل تجربة"),
        ("الجهاز", "PS5-01"),
        ("المدة", "ساعة"),
        ("التاريخ", datetime.now().strftime("%Y-%m-%d %H:%M")),
    ]
    items = [
        {"name": "جلسة بلايستيشن - ساعة", "quantity": 1,
         "unit_price": 80.0, "line_total": 80.0},
        {"name": "مشروب", "quantity": 1,
         "unit_price": 20.0, "line_total": 20.0},
    ]
    printed = runner(
        page, page.db, "فاتورة تجربة - غير مسجلة", details, items, 100.0, 150.0,
    )
    if printed and not _problems(name):
        show_info(page, f"أُرسلت فاتورة تجربة إلى «{name}».\n"
                        "لو لم يخرج ورق راجع ملف print.log داخل مجلد البرنامج.")


# ---------------------------------------------------------------- install
def _wrap_settings_class() -> None:
    module = sys.modules.get("hossgaming.pages.settings")
    if module is None:
        return
    cls = getattr(module, "SettingsPage", None)
    original = getattr(cls, "__init__", None)
    if original is None or getattr(cls, "_printfix_settings", False):
        return

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            _add_test_button(self)
        except Exception:
            pass

    cls.__init__ = __init__
    cls._printfix_settings = True


def install() -> None:
    """Hook the print path, the room screen and the settings page."""
    _ensure_main_window_hooks()
    sessions = sys.modules.get("hossgaming.pages.sessions")
    if sessions is None or not hasattr(sessions, "DeviceDetailPage"):
        _defer_until_pages_exist()
        return
    _install_renderer()
    _install_shift_report()
    _patch_detail_page()
    _patch_cafe_receipt()
    _wrap_settings_class()


def _ensure_main_window_hooks() -> None:
    """Install the receipt hooks before the main window creates device cards."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module else None
    if cls is None:
        return
    original = getattr(cls, "__init__", None)
    if original is None or getattr(cls, "_printfix_startup_hook", False):
        return

    def __init__(self, *args, **kwargs):
        install()
        original(self, *args, **kwargs)
        install()

    cls.__init__ = __init__
    cls._printfix_startup_hook = True


def _defer_until_pages_exist() -> None:
    """``pages.sessions`` and ``printing`` only appear once ``main_window`` is
    imported, which is after the login screen was built — retry then."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None) if module else None
    if cls is None or id(cls) in _deferred or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        install()

    cls.__init__ = __init__
    _deferred.add(id(cls))
