"""طباعة كود QR للأوضة (``hossgaming.qrprint``) — المرحلة ٥.

الورقة دي فيها هوية WE GAMING + رقم الأوضة + كود QR كبير + «SCAN TO ORDER» +
«ENJOY YOUR GAME». بنستخدم نفس مواسير الطباعة اللي بيطبع بيها البرنامج فاتورته
(``hossgaming.printfix``): نفس اختيار الطابعة، نفس ضبط الورق ٥٨/٨٠ مم وA4،
نفس ``QTextDocument`` → bitmap → ``QPrinter``. مافيش نظام طباعة تاني اتبنى.

القواعد اللي هنا:
* المفتاح الرئيسي مطفي → مافيش طباعة ولا طابور.
* الوضع ``none`` → مافيش طباعة خالص. ``auto`` → طباعة مع فتح الأوضة.
  ``manual`` → الزرار في الشاشة (المرحلة ٦) هو اللي يطبع.
* إعادة الطباعة بتطبع **نفس التوكن** بتاع نفس الجلسة؛ مافيش توكن بيتولد هنا.
* جلسة اتقفلت → الكود بتاعها ما بيتطبعش تاني (الطلب عليه هيرفض، فالتذاكر
  المقفولة بتلخبط الزبون).
* الطابعة مقفولة/مش شغالة/الطباعة فشلت → الشغل بيقعد في ``qr_print_jobs`` بحالة
  ``failed`` مع السبب، والموظف يقدر يعيد المحاولة. ما بنقولش «اتطبعت» إلا لو
  ويندوز استلم الشغل فعلاً.
"""

from __future__ import annotations

import sys
from datetime import datetime

MODULE_NAME = "qrprint"
BRAND = "WE GAMING"
SCAN_LINE = "SCAN TO ORDER"
PLAY_LINE = "ENJOY YOUR GAME"
HELP_LINE = "امسح الكود بالكاميرا واطلب — الطلب هيوصل للموظف على طول."
NOTE_LINE = "الكود ده للأوضة دي ولجلسة الوقت الحاضر بس."
PRINT_MODES = ("auto", "manual", "none")
PRINT_DPI = 203.0                 # نفس رأس الطابعة الحرارية اللي بيستخدمها printfix
QUIET_MODULES = 4                 # منطقة السكين حوالين الكود (EMI/QRIP)
MIN_COPIES = 1
MAX_COPIES = 5
DEFAULT_PAPER = "80mm"
SHEET_FOLDER = "qr_sheets"


def _log(*parts) -> None:
    print(f"[{MODULE_NAME}]", *parts, file=sys.stderr, flush=True)


def data():
    module = sys.modules.get("hossgaming.qrdata")
    if module is None:
        try:
            from . import qrdata as module
        except Exception:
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


def encoder():
    module = sys.modules.get("hossgaming.qrlib")
    if module is None:
        try:
            from . import qrlib as module
        except Exception:
            return None
    return module


def printing():
    """مواسير طباعة البرنامج؛ بترجع ``None`` لو الطباعة مش متاحة."""
    module = sys.modules.get("hossgaming.printfix")
    if module is None:
        try:
            from . import printfix as module
        except Exception:
            return None
    return module


# --------------------------------------------------------------------------
# الكود نفسه


def qr_matrix(url: str):
    """متريكس الكود من ``hossgaming.qrlib`` (مستورد جوه الحزمة، مافيش مكتبة خارجية)."""
    module = encoder()
    if module is None:
        raise RuntimeError("qrlib مش متاحة")
    code = module.QrCode.encode_text(str(url), module.QrCode.Ecc.MEDIUM)
    size = int(code.get_size())
    return size, [(x, y) for y in range(size) for x in range(size)
                  if bool(code.get_module(x, y))]


def qr_image(url: str, side_px: int, dark="#000000", light="#FFFFFF",
             quiet: int = QUIET_MODULES):
    """يرسم الكود في ``QImage`` بوحدة بكسل واحدة لكل نقطة (من غير تشويش) —
    بيرجع (الصورة، الإزاحة، حجم النقطة) عشان أي فحص يقدر يقرأ النقط تاني."""
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QColor, QImage, QPainter

    size, darks = qr_matrix(url)
    span = size + 2 * quiet
    scale = max(1, int(side_px) // span)
    drawn = span * scale
    image = QImage(drawn, drawn, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(light))
    painter = QPainter(image)
    if not painter.isActive():
        raise RuntimeError("تعذّر رسم صورة الكود.")
    try:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(dark))
        for (x, y) in darks:
            painter.drawRect(QRect((x + quiet) * scale, (y + quiet) * scale,
                                   scale, scale))
    finally:
        painter.end()
    return image, quiet * scale, scale


def qr_pixmap(url: str, side_px: int) -> "object":
    """نفس الصورة بس للعرض على الشاشة (زرار الأوضة والمعاينة)."""
    from PySide6.QtGui import QPixmap

    image, _offset, _scale = qr_image(url, side_px)
    return QPixmap.fromImage(image)


def qr_png_path(db, session: dict):
    """يكتب PNG للكود في مجلد البيانات عشان ``<img src>`` يقرأه، زي الشعار."""
    from PySide6.QtCore import QUrl

    module = data()
    fix = printing()
    folder = None
    if fix is not None:
        try:
            folder = fix._data_dir(db)
        except Exception as exc:
            _log("data folder failed:", exc)
    if folder is None:
        from pathlib import Path
        import tempfile

        folder = Path(tempfile.gettempdir()) / "we-gaming-qr"
    folder = folder / SHEET_FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    url = str(session.get("url") or module.build_url(db, str(session["token"])))
    target = folder / f"sheet-{int(session['id'])}.png"
    if not target.exists() or target.stat().st_mtime < _session_created_ts(session):
        image, _offset, _scale = qr_image(url, 640)
        if not image.save(str(target), "PNG"):
            raise RuntimeError("تعذّر حفظ صورة الكود.")
    return target, QUrl.fromLocalFile(str(target)).toString(), url


def _session_created_ts(session: dict) -> float:
    try:
        return datetime.fromisoformat(str(session["created_at"])).timestamp()
    except Exception:
        return 0.0


# --------------------------------------------------------------------------
# الورقة


def paper_of(db) -> tuple[str, float, float | None]:
    """(المقاس، العرض مم، الارتفاع الثابت أو None) من إعدادات QR."""
    module = data()
    fix = printing()
    key = DEFAULT_PAPER
    if module is not None:
        try:
            key = str(module.qr_setting(db, "qr_print_paper") or DEFAULT_PAPER).strip().casefold()
        except Exception:
            pass
    if fix is not None:
        try:
            width_mm, fixed_height = fix._paper(key)
            return key, float(width_mm), fixed_height
        except Exception as exc:
            _log("paper lookup failed:", exc)
    widths = {"58mm": 58.0, "80mm": 80.0, "a4": 210.0}
    width = widths.get(key, 80.0)
    return key, width, (297.0 if key == "a4" else None)


def _value(text) -> str:
    fix = printing()
    if fix is not None:
        try:
            return fix._value(text)
        except Exception:
            pass
    from html import escape

    return escape(str(text if text is not None else ""))


def _isolate(text: str) -> str:
    fix = printing()
    if fix is not None:
        try:
            return fix._isolate(text)
        except Exception:
            pass
    return str(text)


def sheet_html(db, session: dict, width_mm: float, logo=None,
               qr_src: str = "", qr_px: int = 0) -> str:
    """ورقة QR: هوية المحل + رقم الأوضة + الكود big + سطرين بالإنجليزي."""
    module = data()
    flow_module = flow()
    room = "—"
    if module is not None:
        try:
            room = module.device_name(db, int(session["device_id"]))
        except Exception:
            pass
    branch = ""
    if flow_module is not None:
        try:
            branch = flow_module.branch_name(db)
        except Exception:
            pass
    created = str(session.get("created_at") or "")
    try:
        created = datetime.fromisoformat(created).strftime("%d/%m %H:%M")
    except Exception:
        created = created[:16]
    compact = width_mm < 100.0
    pt = 8.5 if compact else 11.0
    # الكود بيرسم بأقل من عرض الورقة بـ هوامشها عشان ما يقطعش على الطابعة الحرارية.
    wide = 0
    if qr_px:
        room_mm = width_mm - 2 * _margin(width_mm) - 2.0
        want_mm = max(20.0, min(qr_px / PRINT_DPI * 25.4, room_mm))
        wide = int(want_mm * 96.0 / 25.4)
    parts = [
        f'<div style="font-family:\'Segoe UI\',Tahoma,sans-serif;'
        f'color:#000000;direction:ltr;text-align:center;font-size:{pt}pt">',
        f'<div style="font-size:{(13.0 if compact else 17.0):g}pt;'
        f'font-weight:bold;letter-spacing:2px">{BRAND}</div>',
    ]
    if logo:
        logo_path, logo_px = logo
        from PySide6.QtCore import QUrl

        logo_wide = max(1, int(logo_px / PRINT_DPI * 96.0))
        parts.append('<div style="margin-top:2px"><img '
                     f'src="{QUrl.fromLocalFile(str(logo_path)).toString()}" '
                     f'width="{logo_wide}"></div>')
    parts.append(f'<div style="margin-top:{3 if compact else 5}px;font-size:'
                 f'{(12.0 if compact else 18.0):g}pt;font-weight:bold">'
                 f'{_value(room)}</div>')
    if branch:
        parts.append(f'<div style="font-size:{8 if compact else 9.5}pt">{_value(branch)}</div>')
    if qr_src:
        parts.append(f'<div style="margin:{4 if compact else 8}px 0">'
                     f'<img src="{qr_src}"' + (f' width="{wide}"' if wide else "") +
                     ' style="width:100%;max-width:100%"></div>')
    parts.append(f'<div style="font-size:{(11.5 if compact else 16.0):g}pt;'
                 f'font-weight:bold;letter-spacing:1px">{SCAN_LINE}</div>')
    parts.append(f'<div style="font-size:{(9.5 if compact else 13.0):g}pt;'
                 f'font-weight:bold;letter-spacing:1px;margin-top:2px">{PLAY_LINE}</div>')
    if width_mm > 60.0:
        parts.append(f'<div style="margin-top:6px;font-size:9pt">{_value(HELP_LINE)}</div>')
    parts.append(f'<div style="margin-top:{2 if compact else 5}px;font-size:7.5pt;'
                 f'border-top:1px solid #000000;padding-top:2px">'
                 f'{_value(NOTE_LINE)} — {_isolate(created)}</div>')
    parts.append("</div>")
    return "".join(parts)


def sheet_document(db, session: dict, width_mm: float, logo=None,
                   qr_src: str = "", qr_px: int = 0):
    from PySide6.QtGui import QTextDocument

    fix = printing()
    document = QTextDocument()
    document.setDocumentMargin(0)
    document.setHtml(sheet_html(db, session, width_mm, logo, qr_src, qr_px))
    css_per_mm = float(getattr(fix, "CSS_PX_PER_MM", 96.0 / 25.4)) if fix else 96.0 / 25.4
    document.setTextWidth(max(1.0, width_mm * css_per_mm))
    return document


def preview_image(db, session: dict, paper: str | None = None):
    """صورة الورقة للمعاينة (من غير طابعة) — بتستناها الشاشة في المرحلة ٦."""
    from PySide6.QtGui import QImage, QPainter

    fix = printing()
    key, width_mm, fixed_height = paper_of(db)
    if paper:
        key, width_mm, fixed_height = _force_paper(paper)
    logo = _sheet_logo(db, width_mm)
    _target, qr_src, url = qr_png_path(db, session)
    image, _offset, _scale = qr_image(url, 640)
    document = sheet_document(db, session, width_mm, logo, qr_src, image.width())
    css_per_mm = float(getattr(fix, "CSS_PX_PER_MM", 96.0 / 25.4)) if fix else 96.0 / 25.4
    margin = _margin(width_mm)
    height_mm = fixed_height or (document.size().height() / css_per_mm + 2 * margin + 8.0)
    dpi = 150.0
    out = QImage(max(1, int(width_mm * dpi / 25.4)),
                 max(1, int(height_mm * dpi / 25.4)), QImage.Format_ARGB32_Premultiplied)
    out.fill(0xFFFFFFFF)
    painter = QPainter(out)
    if not painter.isActive():
        raise RuntimeError("تعذّر تجهيز معاينة الورقة.")
    try:
        painter.scale(dpi / 96.0, dpi / 96.0)
        painter.translate(margin * 96.0 / 25.4, margin * 96.0 / 25.4)
        document.drawContents(painter)
    finally:
        painter.end()
    return out


def _force_paper(paper: str) -> tuple[str, float, float | None]:
    fix = printing()
    key = str(paper or DEFAULT_PAPER).strip().casefold()
    if fix is not None:
        try:
            width_mm, fixed_height = fix._paper(key)
            return key, float(width_mm), fixed_height
        except Exception:
            pass
    widths = {"58mm": 58.0, "80mm": 80.0, "a4": 210.0}
    return key, widths.get(key, 80.0), (297.0 if key == "a4" else None)


def _margin(width_mm: float) -> float:
    fix = printing()
    thermal = float(getattr(fix, "_THERMAL_MARGIN_MM", 5.0)) if fix else 5.0
    return thermal if width_mm < 100.0 else 10.0


def _sheet_logo(db, width_mm: float):
    fix = printing()
    if fix is None or data() is None:
        return None
    try:
        settings = db.get_receipt_settings()
        folder = fix._data_dir(db)
        logo, logo_px, warning = fix._printable_logo(settings, folder, width_mm)
        if warning:
            _log("logo:", warning)
        return (logo, logo_px) if logo is not None else None
    except Exception as exc:
        _log("logo failed:", exc)
        return None


# --------------------------------------------------------------------------
# الطابعة


def _new_printer(name: str, output_path=None):
    """يبني QPrinter بنفس طريقة printfix؛ ``output_path`` = ملف PDF (للمعاينة والفحص)."""
    from PySide6.QtPrintSupport import QPrinter

    printer = QPrinter(getattr(QPrinter, "PrinterResolution", QPrinter.HighResolution))
    try:
        printer.setResolution(int(PRINT_DPI))
    except Exception:
        pass
    if output_path:
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(output_path))
        return printer
    printer.setPrinterName(name)
    if not printer.isValid() or printer.printerName() != name:
        raise RuntimeError(f"تعذّر تهيئة الطابعة «{name}».")
    try:
        printer.setColorMode(QPrinter.GrayScale)
    except Exception:
        pass
    return printer


def resolve_printer(db, printer_name: str | None = None) -> tuple[str, str]:
    """اسم الطابعة: إعداد QR، ولو فاضي نفس طابعة الفاتورة."""
    module = data()
    fix = printing()
    wanted = str(printer_name or "").strip()
    if not wanted and module is not None:
        try:
            wanted = str(module.qr_setting(db, "qr_printer_name") or "").strip()
        except Exception:
            wanted = ""
    saved = wanted
    if not saved:
        try:
            saved = str((db.get_receipt_settings() or {}).get("printer_name") or "").strip()
        except Exception:
            saved = ""
    if fix is None:
        return "", "طباعة الفواتير مش متاحة في النسخة دي."
    try:
        spool = fix.win_printers()
        name, note = fix._resolve_printer(saved, spool)
    except Exception as exc:
        _log("printer resolve failed:", exc)
        return "", f"تعذّر تحديد الطابعة: {exc}"
    return str(name or ""), str(note or "")


def _problems(name: str) -> list[str]:
    """تقارير ويندوز عن الطابعة (مقفولة/اونلاين/وقفة) — كتحذيرات مش كأخطاء."""
    fix = printing()
    if fix is None or not name:
        return []
    try:
        return list(fix._problems(name, fix.win_printers()))
    except Exception as exc:
        _log("problems check failed:", exc)
        return []


def _audit(db, text: str, user=None) -> None:
    module = data()
    if module is None:
        return
    try:
        module.log_event(db, "qr_print", text, "qr_session", None, user)
    except Exception as exc:
        _log("audit failed:", exc)


def _announce_failure(db, session, error: str, job_id=None, printer: str = "") -> None:
    """يبلغ طبقة الإشعارات (المرحلة ٨) إن الورقة ما طلعتش — من غير ما يكسر الطباعة."""
    module = flow()
    if module is None:
        return
    try:
        module.hooks().print_failed.emit({
            "job_id": int(job_id or 0),
            "qr_session_id": int((session or {}).get("id") or 0),
            "device_id": int((session or {}).get("device_id") or 0),
            "printer": str(printer or ""),
            "error": str(error or "")})
    except Exception as exc:
        _log("print_failed emit failed:", exc)


# --------------------------------------------------------------------------
# الطباعة


def _open_job(module, db, job_id, qr_session_id, printer, paper, copies, mode) -> int:
    """يجهّز سطر الطابور: بيطبّق على السطر القديم لو إعادة محاولة."""
    if job_id is not None:
        db._conn.execute(
            """UPDATE qr_print_jobs SET state = 'queued', error = '', printer = ?,
                   paper = ?, copies = ?, mode = ?, updated_at = ? WHERE id = ?""",
            (str(printer or ""), paper, int(copies), mode, module.stamp(), int(job_id)),
        )
        db._conn.commit()
        return int(job_id)
    return int(module.queue_print_job(db, int(qr_session_id), str(printer or ""), paper,
                                      int(copies), mode, state="queued"))


def print_session(db, qr_session_id: int, *, user=None, copies: int | None = None,
                  printer: str | None = None, paper: str | None = None,
                  mode: str = "manual", output_path=None, force: bool = False,
                  job_id: int | None = None, parent=None) -> dict:
    """يطبع ورقة الأوضة. بيرجع dict فيه ``ok`` والسبب؛ مابيكذبش أبداً.

    ``job_id`` بيشير لسطر موجود في ``qr_print_jobs`` (إعادة محاولة) فبنقفل نفس
    السطر بدل ما نكدّس سطور جديدة على بعض.
    """
    module = data()
    result = {"ok": False, "printed": 0, "copies": 0, "printer": "", "paper": "",
              "job_id": None, "errors": [], "warnings": [], "file": ""}
    if module is None:
        result["errors"].append("qrdata مش مركّبة.")
        return result
    if not module.qr_enabled(db):
        result["reason"] = "disabled"
        result["message"] = "نظام الطلب بالكود مطفي من الإعدادات."
        return result
    session = module.session_by_id(db, int(qr_session_id))
    if session is None:
        result["reason"] = "missing"
        result["message"] = "الجلسة مش موجودة."
        return result
    if str(session["state"]) != module.SESSION_ACTIVE:
        # ``force`` بتجاوز الإعدادات مش انتهاء الجلسة: كود مقفول بيرفض طلبات
        # الزبون، فطباعته بتدي الورقة غلط للسلام.
        result["reason"] = "expired"
        result["message"] = ("الكود ده بتاع جلسة اتقفلت — ما بنطبعش كود منتهية. "
                             "افتح الأوضة من جديد هيولد كود جديد.")
        return result
    if str(module.qr_setting(db, "qr_print_mode") or "manual").casefold() == "none" \
            and not force:
        result["reason"] = "mode_none"
        result["message"] = "وضع الطباعة «بدون طباعة» في الإعدادات."
        return result
    if not module.qr_bool(db, "qr_print_enabled") and not force:
        result["reason"] = "print_disabled"
        result["message"] = "طباعة الكود مقفولة من الإعدادات."
        return result

    try:
        copies_count = int(copies if copies is not None
                           else module.qr_int(db, "qr_print_copies") or 1)
    except Exception:
        copies_count = 1
    copies_count = max(MIN_COPIES, min(MAX_COPIES, copies_count))
    key, width_mm, fixed_height = (_force_paper(paper) if paper else paper_of(db))
    result["paper"] = key
    result["copies"] = copies_count

    name, note = resolve_printer(db, printer)
    result["printer"] = name
    result["file"] = str(output_path or "")
    if output_path is None and not name:
        error = note or "ما فيش طابعة متاحة."
        result["errors"].append(error)
        result["message"] = error
        if job_id is not None:
            module.finish_print_job(db, int(job_id), False, error)
            result["job_id"] = int(job_id)
        else:
            result["job_id"] = int(module.queue_print_job(
                db, int(qr_session_id), "", key, copies_count, mode,
                state="failed", error=error))
        _audit(db, f"طباعة QR فشلت: {error}", user)
        _announce_failure(db, session, error, result["job_id"], "")
        return result

    result["job_id"] = _open_job(module, db, job_id, qr_session_id, name, key,
                                 copies_count, mode)
    job_id = result["job_id"]
    problems = _problems(name) if output_path is None else []
    result["warnings"] = problems
    try:
        _target, qr_src, url = qr_png_path(db, session)
        image, _offset, _scale = qr_image(url, 640)
        logo = _sheet_logo(db, width_mm)
        document = sheet_document(db, session, width_mm, logo, qr_src, image.width())
        machine = _new_printer(name if output_path is None else "", output_path)
        try:
            machine.setCopyCount(copies_count)
        except Exception as exc:
            _log("copies ignored:", exc)
        fix = printing()
        css_per_mm = float(getattr(fix, "CSS_PX_PER_MM", 96.0 / 25.4)) if fix else 96.0 / 25.4
        margin = _margin(width_mm)
        roll_mm = float(getattr(fix, "_ROLL_MM", 400.0)) if fix else 400.0
        height_mm = fixed_height or 120.0
        for _attempt in range(3):
            if output_path is None and fix is not None:
                try:
                    fix._apply_paper(machine, width_mm, height_mm, margin)
                except Exception as exc:
                    _log("paper failed:", exc)
            granted_mm = width_mm
            if output_path is None and fix is not None:
                try:
                    granted_mm = fix._printable_mm(machine)[0]
                except Exception:
                    granted_mm = width_mm
            document.setHtml(sheet_html(db, session, granted_mm, logo, qr_src,
                                       image.width()))
            document.setTextWidth(max(1.0, granted_mm * css_per_mm))
            content_mm = document.size().height() / css_per_mm
            wanted = fixed_height or min(max(content_mm + 2 * margin + 8.0, 40.0), roll_mm)
            if fixed_height or abs(wanted - height_mm) < 0.75:
                break
            height_mm = wanted
        if output_path is not None:
            from PySide6.QtCore import QMarginsF, QSizeF
            from PySide6.QtGui import QPageLayout, QPageSize

            units = getattr(QPageSize, "Unit", QPageSize).Millimeter
            machine.setPageLayout(QPageLayout(
                QPageSize(QSizeF(width_mm, height_mm), units, "WE Gaming QR"),
                QPageLayout.PageOrientation.Portrait
                if hasattr(QPageLayout, "PageOrientation") else QPageLayout.Portrait,
                QMarginsF(margin, margin, margin, margin)))
        if fix is not None:
            fix._print_document(document, machine)
        else:
            from PySide6.QtGui import QPainter

            painter = QPainter(machine)
            try:
                document.print_(painter)
            finally:
                painter.end()
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        result["errors"].append(error)
        result["message"] = f"الطباعة فشلت على «{result['printer'] or '—'}»: {exc}"
        module.finish_print_job(db, int(job_id), False, error)
        _audit(db, f"طباعة QR فشلت — {error}", user)
        _announce_failure(db, session, error, job_id, result["printer"])
        return result

    module.finish_print_job(db, int(job_id), True, "")
    result["ok"] = True
    result["printed"] = copies_count
    result["message"] = (f"الورقة بعتت للطابعة ({copies_count} نسخة)" if output_path is None
                        else "تم تجهيز الورقة")
    _audit(db, f"طباعة QR: {copies_count} نسخة على "
               f"{result['printer'] or 'ملف بدون طابعة'}", user)
    for problem in problems:
        _log("printer warning:", problem)
    return result


def print_for_device(db, device_id: int, **kwargs) -> dict:
    """يطبع كود الأوضة المفتوحة دلوقتي (بيستخدمه زرار الكارت في المرحلة ٦)."""
    module = data()
    if module is None:
        return {"ok": False, "errors": ["qrdata مش مركّبة."]}
    current = module.current_session(db, int(device_id))
    if current is None:
        return {"ok": False, "reason": "no_session",
                "message": "الأوضة دي مقفولة: مافيش كود تتطبعه."}
    return print_session(db, int(current["id"]), **kwargs)


def reprint(db, qr_session_id: int, user=None, **kwargs) -> dict:
    """إعادة طباعة لنفس الجلسة — بنسجل إن دي إعادة مش توليد جديد."""
    kwargs.setdefault("mode", "reprint")
    return print_session(db, int(qr_session_id), user=user, **kwargs)


def retry_failed(db, user=None, limit: int = 10, parent=None) -> dict:
    """يعيد الطباعة من طابور الفاشل: التوكن نفسه، جلسة لسه شغالة بس."""
    module = data()
    summary = {"attempted": 0, "printed": 0, "skipped": 0, "still_failed": 0,
               "items": []}
    if module is None:
        return summary
    for job in module.failed_print_jobs(db, limit):
        session_id = job["qr_session_id"]
        if session_id is None:
            summary["skipped"] += 1
            continue
        session = module.session_by_id(db, int(session_id))
        if session is None or str(session["state"]) != module.SESSION_ACTIVE:
            module.finish_print_job(db, int(job["id"]), False, "انتهت الجلسة — ما بنطبعش")
            summary["skipped"] += 1
            summary["items"].append({"job_id": int(job["id"]), "state": "expired"})
            continue
        summary["attempted"] += 1
        result = print_session(db, int(session_id), user=user,
                              copies=int(job["copies"] or 1),
                              printer=str(job["printer"] or "") or None,
                              paper=str(job["paper"] or "") or None,
                              mode="retry", job_id=int(job["id"]), parent=parent)
        if result["ok"]:
            summary["printed"] += 1
        else:
            summary["still_failed"] += 1
        summary["items"].append({"job_id": int(job["id"]),
                                 "state": "printed" if result["ok"] else "failed",
                                 "message": result.get("message", "")})
    return summary


def print_settings(db) -> dict:
    """القيم اللي بتحكم الطباعة — بتستعملها شاشة الإعدادات في المرحلة ٧."""
    module = data()
    if module is None:
        return {}
    return {
        "enabled": bool(module.qr_bool(db, "qr_print_enabled")),
        "mode": str(module.qr_setting(db, "qr_print_mode") or "manual").casefold(),
        "on_open": bool(module.qr_bool(db, "qr_print_on_open")),
        "copies": max(MIN_COPIES, min(MAX_COPIES,
                                     int(module.qr_int(db, "qr_print_copies") or 1))),
        "paper": str(module.qr_setting(db, "qr_print_paper") or DEFAULT_PAPER),
        "printer": str(module.qr_setting(db, "qr_printer_name") or ""),
    }


# --------------------------------------------------------------------------
# المعاينة على الشاشة


_FALLBACK_QSS = {
    "card": "#0b1020", "edge": "#2b3a5c", "title": "#f8fafc", "muted": "#8fa6c4",
    "button": "rgba(255, 255, 255, 0.07)", "button_hover": "rgba(255, 255, 255, 0.16)",
    "button_text": "#e8f0ff",
}


def dialog_qss() -> str:
    """ألوان شاشة الكود من نفس بالة البرنامج (glass) — مافيش ملفات ولا سمة تانية."""
    glass = sys.modules.get("hossgaming.glass")
    palette = None
    if glass is not None:
        try:
            palette = glass.palette_for()
        except Exception:
            palette = None
    if not isinstance(palette, dict):
        palette = _FALLBACK_QSS
    return f"""
QDialog {{ background-color: {palette["card"]}; }}
QLabel {{ color: {palette["muted"]}; background: transparent; }}
QLabel#QrViewerHead {{ color: {palette["title"]}; font-size: 17px; font-weight: 700; }}
QLabel#QrViewerCode {{ background-color: #ffffff; border: 1px solid {palette["edge"]};
    border-radius: 10px; padding: 6px; }}
QPushButton {{ color: {palette["button_text"]}; background-color: {palette["button"]};
    border: 1px solid {palette["edge"]}; border-radius: 8px; padding: 6px 10px; }}
QPushButton:hover {{ background-color: {palette["button_hover"]}; }}
QPushButton:disabled {{ color: {palette["muted"]}; border-color: {palette["muted"]}; }}
"""


def preview_dialog(parent, db, qr_session_id: int):
    """معاينة قبل الطباعة: مافيش طابعة بتلمس غير لو المستخدم دوس «اطبع»."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QDialog, QDialogButtonBox, QLabel, QScrollArea, QVBoxLayout,
    )

    module = data()
    if module is None:
        return None
    session = module.session_by_id(db, int(qr_session_id))
    if session is None:
        return None
    dialog = QDialog(parent)
    dialog.setStyleSheet(dialog_qss())
    dialog.setWindowTitle(f"معاينة كود الأوضة #{int(session['device_id'])}")
    dialog.resize(460, 720)
    layout = QVBoxLayout(dialog)
    holder = QLabel()
    holder.setAlignment(Qt.AlignCenter)
    try:
        image = preview_image(db, session)
        holder.setPixmap(QPixmap.fromImage(image).scaled(
            420, 660, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    except Exception as exc:
        holder.setText(f"تعذّر تجهيز المعاينة: {exc}")
    area = QScrollArea()
    area.setWidget(holder)
    area.setWidgetResizable(True)
    layout.addWidget(area)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText("اطبع")
    buttons.button(QDialogButtonBox.Cancel).setText("إغلاق")
    dialog._will_print = False

    def chosen(_=None):
        dialog._will_print = True
        dialog.accept()

    buttons.accepted.connect(chosen)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.setModal(True)
    dialog.show()
    dialog._qr_will_print = lambda: bool(getattr(dialog, "_will_print", False))
    return dialog


# --------------------------------------------------------------------------
# الوضع التلقائي مع فتح الأوضة


def on_session_created(payload: dict) -> None:
    """``session_created`` → طباعة تلقائية لو الوضع auto والمفتاح on_open.

    الفشل هنا (طابعة مشغولة، ورقة غلط) ما بيكسرش فتح الأوضة: الخطأ بيتسجل
    في طابور ``qr_print_jobs`` والواجهة بتمشي عادي.
    """
    module = data()
    if module is None or not isinstance(payload, dict):
        return
    session_id = payload.get("id") or payload.get("qr_session_id")
    if session_id is None:
        return
    db = _bound_database(payload)
    if db is None:
        _log("auto print skipped: مافيش اتصال قاعدة بيانات في السياق")
        return
    try:
        if str(module.qr_setting(db, "qr_print_mode") or "").casefold() != "auto":
            return
        if not module.qr_bool(db, "qr_print_on_open"):
            return
    except Exception as exc:
        _log("settings read failed:", exc)
        return
    try:
        result = print_session(db, int(session_id), mode="auto", parent=None)
    except Exception as exc:                      # الطباعة ما توقفش فتح الأوضة
        _log("auto print crashed:", exc)
        return
    if not result["ok"]:
        _log("auto print skipped:", result.get("reason") or result.get("message"))


_DB = None


def bind_db(db) -> None:
    """يخزّن اتصال البرنامج الحالي عشان المسار التلقائي يقدر يقرأ الإعدادات."""
    global _DB
    if db is not None and hasattr(db, "_conn"):
        _DB = db


def _bound_database(payload: dict):
    if payload.get("db") is not None and hasattr(payload["db"], "_conn"):
        return payload["db"]
    return _DB


_installed = False


def install(db=None) -> int:
    """يربط الطباعة التلقائية بدورة حياة الجلسة. آمن لو اتنادى أكتر من مرة."""
    global _installed
    bind_db(db)
    if _installed:
        return 1
    if data() is None:
        _log("qrdata missing — printing stays off")
        return 0
    active = flow()
    if active is not None:
        try:
            active.hooks().session_created.connect(on_session_created)
        except Exception as exc:
            _log("hook failed:", exc)
    _installed = True
    _log("installed")
    return 1


if __name__ == "__main__":  # pragma: no cover
    print(__doc__)
