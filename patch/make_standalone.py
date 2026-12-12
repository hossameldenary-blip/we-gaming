"""Build the standalone WE-Gaming.exe from the pristine Oct-15 original.

Eleven surgical edits, everything else copied byte-for-byte:
  1. PYZ entry ``hossgaming.login``  -> the new glass/frameless login screen.
  2. PYZ entry ``hossgaming.glass``  -> new: the frameless shell for every other
     window, installed from ``login`` so no other module has to change.
  3. PYZ entry ``hossgaming.sync``   -> new: one-way master/viewer sync of the
     database through a shared folder, also installed from ``login``.
  4. PYZ entry ``hossgaming.cloud``  -> new: publish a snapshot to the hosted
     follow-up site;  5. ``hossgaming.remote`` -> the settings card for both.
  6. PYZ entry ``hossgaming.sessiontime`` -> manual session start time.
  7. PYZ entry ``hossgaming.roomui`` -> geometry-only fix of the room screen:
     balanced info-grid columns, even action spacing, nothing clipped.
  8. PYZ entry ``hossgaming.userdelete`` -> «مسح المستخدم» column in the users
     table: hard delete when the account has no history, archive when it does,
     plus the archived list and restore.
  9. PYZ entry ``hossgaming.layout``  -> the shared layout repair for every
     screen: table column floor, Arabic eliding, in-row button height, page
     margins and window height, all fixed at the shared style/table layer.
  10. PYZ entry ``hossgaming.premium`` -> premium navigation, customer notes,
      activity, daily summary, backup, accent and notification features.
  11. CArchive script ``main`` -> its ``data_dir()`` now resolves to a ``data``
  folder next to the exe instead of the shared %LOCALAPPDATA%\\HossGaming.
"""

import hashlib
import marshal
import os
import shutil
import struct
import sys
import sysconfig
import zlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PyInstaller.compat import BYTECODE_MAGIC

HERE = os.path.dirname(os.path.abspath(__file__))
BASE_EXE = os.path.join(HERE, "WE-Gaming-original.exe")
LOGIN_SRC = os.path.join(HERE, "login_new.py")
GLASS_SRC = os.path.join(HERE, "glass_new.py")
SYNC_SRC = os.path.join(HERE, "sync_new.py")
CLOUD_SRC = os.path.join(HERE, "cloud_new.py")
REMOTE_SRC = os.path.join(HERE, "remote_new.py")
SESSIONTIME_SRC = os.path.join(HERE, "sessiontime_new.py")
ORDERS_SRC = os.path.join(HERE, "orders_new.py")
ROOMUI_SRC = os.path.join(HERE, "roomui_new.py")
ROOMFLOW_SRC = os.path.join(HERE, "roomflow_new.py")
ROOMPLUS_SRC = os.path.join(HERE, "roomplus_new.py")
RATES_SRC = os.path.join(HERE, "rates_new.py")
USERDELETE_SRC = os.path.join(HERE, "userdelete_new.py")
LAYOUT_SRC = os.path.join(HERE, "layout_new.py")
PRINTFIX_SRC = os.path.join(HERE, "printfix_new.py")
PREMIUM_SRC = os.path.join(HERE, "premium_new.py")
INVENTORY_SRC = os.path.join(HERE, "inventory_devices_new.py")
CATEGORIES_SRC = os.path.join(HERE, "categories_new.py")
UNITS_SRC = os.path.join(HERE, "units_new.py")
STOCK_SRC = os.path.join(HERE, "stock_new.py")
FRESH_SRC = os.path.join(HERE, "fresh_new.py")
SKIN_SRC = os.path.join(HERE, "skin_new.py")
UI21_SRC = os.path.join(HERE, "ui21_new.py")
ROOMCARD_SRC = os.path.join(HERE, "roomcard_new.py")
MOTION_SRC = os.path.join(HERE, "motion_new.py")
MONEY_SRC = os.path.join(HERE, "money_new.py")
# Cloud sync: the desktop talks to the hosted database through these modules.
# They must be in the archive or the app crashes on launch.
BRANCHLOC_SRC = os.path.join(HERE, "branchloc_new.py")
CLOUD_OUTBOX_SRC = os.path.join(HERE, "cloud_outbox_new.py")
OPLOG_SRC = os.path.join(HERE, "oplog.py")
REMOTE_APPLY_SRC = os.path.join(HERE, "remote_apply.py")
SHIFTOPS_SRC = os.path.join(HERE, "shiftops_new.py")
BOOKFLOW_SRC = os.path.join(HERE, "bookflow_new.py")
SYNC_CLIENT_SRC = os.path.join(HERE, "sync_client.py")
SYNC_PANEL_SRC = os.path.join(HERE, "sync_panel_new.py")
# QR ordering: one module per feature layer, all injected the same way.
QR_FEATURES = [
    ("qrlib", "qrlib_new.py"),
    ("qrdata", "qrdata_new.py"),
    ("qrflow", "qrflow_new.py"),
    ("qrnet", "qrnet_new.py"),
    ("qrorders", "qrorders_new.py"),
    ("qrprint", "qrprint_new.py"),
    ("qrcard", "qrcard_new.py"),
    ("qrset", "qrset_new.py"),
    ("qrnotify", "qrnotify_new.py"),
    ("qrreport", "qrreport_new.py"),
]
OUT_DIR = HERE
TARGET = "hossgaming.login"
GLASS_TARGET = "hossgaming.glass"
SYNC_TARGET = "hossgaming.sync"
CLOUD_TARGET = "hossgaming.cloud"
REMOTE_TARGET = "hossgaming.remote"
SESSIONTIME_TARGET = "hossgaming.sessiontime"
ORDERS_TARGET = "hossgaming.orders"
ROOMUI_TARGET = "hossgaming.roomui"
ROOMFLOW_TARGET = "hossgaming.roomflow"
ROOMPLUS_TARGET = "hossgaming.roomplus"
RATES_TARGET = "hossgaming.rates"
USERDELETE_TARGET = "hossgaming.userdelete"
LAYOUT_TARGET = "hossgaming.layout"
PRINTFIX_TARGET = "hossgaming.printfix"
PREMIUM_TARGET = "hossgaming.premium"
INVENTORY_TARGET = "hossgaming.inventory_devices"
CATEGORIES_TARGET = "hossgaming.categories"
UNITS_TARGET = "hossgaming.units"
STOCK_TARGET = "hossgaming.stock"
FRESH_TARGET = "hossgaming.fresh"
SKIN_TARGET = "hossgaming.skin"
UI21_TARGET = "hossgaming.ui21"
ROOMCARD_TARGET = "hossgaming.roomcard"
MOTION_TARGET = "hossgaming.motion"
MONEY_TARGET = "hossgaming.money"
BRANCHLOC_TARGET = "hossgaming.branchloc"
CLOUD_OUTBOX_TARGET = "hossgaming.cloud_outbox"
OPLOG_TARGET = "hossgaming.oplog"
REMOTE_APPLY_TARGET = "hossgaming.remote_apply"
SHIFTOPS_TARGET = "hossgaming.shiftops"
BOOKFLOW_TARGET = "hossgaming.bookflow"
SYNC_CLIENT_TARGET = "hossgaming.sync_client"
SYNC_PANEL_TARGET = "hossgaming.sync_panel"

MAGIC = b"MEI\014\013\012\013\016"
COOKIE_FORMAT = "!8sIIII64s"
COOKIE_LENGTH = struct.calcsize(COOKIE_FORMAT)
TOC_ENTRY_FORMAT = "!IIIIBc"
TOC_ENTRY_LENGTH = struct.calcsize(TOC_ENTRY_FORMAT)

DATA_DIR_SRC = '''
def data_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data"
    return Path(__file__).resolve().parent / "data"
'''


def read_exe(path):
    with open(path, "rb") as fp:
        blob = fp.read()
    cookie_start = blob.rfind(MAGIC)
    if cookie_start == -1:
        raise SystemExit("cookie magic not found")
    magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
        COOKIE_FORMAT, blob[cookie_start : cookie_start + COOKIE_LENGTH]
    )
    archive_start = cookie_start + COOKIE_LENGTH - archive_length
    region = blob[archive_start + toc_offset : archive_start + toc_offset + toc_length]
    entries = []
    pos = 0
    while pos < len(region):
        entry_length, entry_offset, data_length, uncompressed, flag, typecode = struct.unpack(
            TOC_ENTRY_FORMAT, region[pos : pos + TOC_ENTRY_LENGTH]
        )
        name_length = entry_length - TOC_ENTRY_LENGTH
        name = region[pos + TOC_ENTRY_LENGTH : pos + TOC_ENTRY_LENGTH + name_length]
        entries.append(
            {
                "name": name.rstrip(b"\0").decode("utf-8"),
                "offset": entry_offset,
                "length": data_length,
                "uncompressed": uncompressed,
                "compress": flag,
                "typecode": typecode.decode("ascii"),
            }
        )
        pos += entry_length
    return blob, archive_start, pyvers, pylib, entries


def entry_bytes(blob, archive_start, entry):
    start = archive_start + entry["offset"]
    return blob[start : start + entry["length"]]


def rebuild_pyz(pyz_bytes, replacements):
    """Swap existing PYZ modules and append brand new ones.

    ``replacements`` maps a module name to its zlib-compressed marshal payload.
    """
    assert pyz_bytes[:4] == b"PYZ\0", "not a PYZ"
    toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
    toc = marshal.loads(pyz_bytes[toc_pos:])
    out = bytearray(pyz_bytes[:12] + b"\0" * 5)
    new_toc = []
    for name, (typecode, offset, length) in toc:
        blob = replacements[name] if name in replacements else pyz_bytes[offset : offset + length]
        new_toc.append((name, (typecode, len(out), len(blob))))
        out += blob
    for name, blob in replacements.items():
        if any(existing == name for existing, _ in new_toc):
            continue
        new_toc.append((name, (0, len(out), len(blob))))  # 0 == PYZ_ITEM_MODULE
        out += blob
    for name in replacements:
        assert any(existing == name for existing, _ in new_toc), f"{name} missing from PYZ"
    toc_data = marshal.dumps(new_toc)
    out += toc_data
    header = b"PYZ\0" + pyz_bytes[4:8] + struct.pack("!i", len(out) - len(toc_data))
    assert len(header) == 12
    out[0:12] = header
    return bytes(out), len(new_toc)


def compile_source(path, filename):
    source = open(path, "r", encoding="utf-8").read()
    return compile(source, filename, "exec", dont_inherit=True, optimize=0)


def rebuild_main(main_code):
    replacement = compile(DATA_DIR_SRC, "<patch>", "exec", dont_inherit=True, optimize=0)
    new_fn = [c for c in replacement.co_consts if hasattr(c, "co_code")]
    if len(new_fn) != 1:
        raise SystemExit("could not compile replacement data_dir")
    new_fn = new_fn[0].replace(co_filename="main.py", co_firstlineno=22)

    consts = []
    patched = 0
    for const in main_code.co_consts:
        if hasattr(const, "co_code") and const.co_name == "data_dir":
            consts.append(new_fn)
            patched += 1
        else:
            consts.append(const)
    if patched != 1:
        raise SystemExit(f"expected exactly one data_dir in main, found {patched}")
    return main_code.replace(co_consts=tuple(consts)), new_fn


def serialize_toc(entries):
    chunks = []
    for entry in entries:
        name = entry["name"].encode("utf-8") + b"\0"
        length = TOC_ENTRY_LENGTH + len(name)
        if length % 16:
            name += b"\0" * (16 - length % 16)
        chunks.append(
            struct.pack(
                TOC_ENTRY_FORMAT + f"{len(name)}s",
                TOC_ENTRY_LENGTH + len(name),
                entry["offset"],
                entry["length"],
                entry["uncompressed"],
                entry["compress"],
                entry["typecode"].encode("ascii"),
                name,
            )
        )
    return b"".join(chunks)


def bundle_ctypes_runtime(pyvers):
    """Include the stdlib ctypes package and native dependencies for printfix."""
    runtime_version = sys.version_info.major * 100 + sys.version_info.minor
    if runtime_version != pyvers:
        raise SystemExit(
            f"build Python {runtime_version} does not match app Python {pyvers}"
        )

    internal = Path(HERE).parent / "WE-Gaming" / "_internal"
    archive_path = internal / "base_library.zip"
    ctypes_source = Path(sysconfig.get_path("stdlib")) / "ctypes"
    dll_source = Path(sys.base_prefix) / "DLLs"
    if not archive_path.is_file() or not (ctypes_source / "__init__.py").is_file():
        raise SystemExit("could not locate the bundled base library or stdlib ctypes")

    temporary_archive = archive_path.with_suffix(".zip.new")
    with ZipFile(archive_path, "r") as source, ZipFile(
        temporary_archive, "w", ZIP_DEFLATED
    ) as target:
        for entry in source.infolist():
            if entry.filename.startswith("ctypes/"):
                continue
            target.writestr(entry, source.read(entry.filename))
        for path in sorted(ctypes_source.rglob("*.py")):
            relative = path.relative_to(ctypes_source).as_posix()
            target.write(path, f"ctypes/{relative}")
    os.replace(temporary_archive, archive_path)

    for name in ("_ctypes.pyd", "libffi-8.dll"):
        dependency = dll_source / name
        if not dependency.is_file():
            raise SystemExit(f"missing ctypes runtime dependency: {dependency}")
        shutil.copy2(dependency, internal / name)

    print("bundled ctypes runtime into", internal)


def main():
    blob, archive_start, pyvers, pylib, entries = read_exe(BASE_EXE)
    print(f"base archive_start={archive_start} entries={len(entries)} pyvers={pyvers}")

    pyz_entry = next(e for e in entries if e["name"] == "PYZ.pyz")
    pyz_bytes = entry_bytes(blob, archive_start, pyz_entry)
    toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
    pyz_toc = dict((n, t) for n, t in marshal.loads(pyz_bytes[toc_pos:]))
    tcode, offset, length = pyz_toc[TARGET]
    original_login = marshal.loads(zlib.decompress(pyz_bytes[offset : offset + length]))
    login_code = compile_source(LOGIN_SRC, original_login.co_filename)
    assert login_code.co_filename == original_login.co_filename
    module_name = original_login.co_filename.replace("login.py", "{}.py")
    replacements = {
        TARGET: zlib.compress(marshal.dumps(login_code), 6),
        GLASS_TARGET: zlib.compress(
            marshal.dumps(compile_source(GLASS_SRC, module_name.format("glass"))), 6
        ),
        SYNC_TARGET: zlib.compress(
            marshal.dumps(compile_source(SYNC_SRC, module_name.format("sync"))), 6
        ),
        CLOUD_TARGET: zlib.compress(
            marshal.dumps(compile_source(CLOUD_SRC, module_name.format("cloud"))), 6
        ),
        REMOTE_TARGET: zlib.compress(
            marshal.dumps(compile_source(REMOTE_SRC, module_name.format("remote"))), 6
        ),
        SESSIONTIME_TARGET: zlib.compress(
            marshal.dumps(compile_source(SESSIONTIME_SRC, module_name.format("sessiontime"))), 6
        ),
        ORDERS_TARGET: zlib.compress(
            marshal.dumps(compile_source(ORDERS_SRC, module_name.format("orders"))), 6
        ),
        ROOMUI_TARGET: zlib.compress(
            marshal.dumps(compile_source(ROOMUI_SRC, module_name.format("roomui"))), 6
        ),
        ROOMFLOW_TARGET: zlib.compress(
            marshal.dumps(compile_source(ROOMFLOW_SRC, module_name.format("roomflow"))), 6
        ),
        ROOMPLUS_TARGET: zlib.compress(
            marshal.dumps(compile_source(ROOMPLUS_SRC, module_name.format("roomplus"))), 6
        ),
        RATES_TARGET: zlib.compress(
            marshal.dumps(compile_source(RATES_SRC, module_name.format("rates"))), 6
        ),
        USERDELETE_TARGET: zlib.compress(
            marshal.dumps(compile_source(USERDELETE_SRC, module_name.format("userdelete"))), 6
        ),
        LAYOUT_TARGET: zlib.compress(
            marshal.dumps(compile_source(LAYOUT_SRC, module_name.format("layout"))), 6
        ),
        PRINTFIX_TARGET: zlib.compress(
            marshal.dumps(compile_source(PRINTFIX_SRC, module_name.format("printfix"))), 6
        ),
        PREMIUM_TARGET: zlib.compress(
            marshal.dumps(compile_source(PREMIUM_SRC, module_name.format("premium"))), 6
        ),
        INVENTORY_TARGET: zlib.compress(
            marshal.dumps(compile_source(INVENTORY_SRC, module_name.format("inventory_devices"))), 6
        ),
        CATEGORIES_TARGET: zlib.compress(
            marshal.dumps(compile_source(CATEGORIES_SRC, module_name.format("categories"))), 6
        ),
        UNITS_TARGET: zlib.compress(
            marshal.dumps(compile_source(UNITS_SRC, module_name.format("units"))), 6
        ),
        STOCK_TARGET: zlib.compress(
            marshal.dumps(compile_source(STOCK_SRC, module_name.format("stock"))), 6
        ),
        FRESH_TARGET: zlib.compress(
            marshal.dumps(compile_source(FRESH_SRC, module_name.format("fresh"))), 6
        ),
        SKIN_TARGET: zlib.compress(
            marshal.dumps(compile_source(SKIN_SRC, module_name.format("skin"))), 6
        ),
        UI21_TARGET: zlib.compress(
            marshal.dumps(compile_source(UI21_SRC, module_name.format("ui21"))), 6
        ),
        ROOMCARD_TARGET: zlib.compress(
            marshal.dumps(compile_source(ROOMCARD_SRC, module_name.format("roomcard"))), 6
        ),
        MOTION_TARGET: zlib.compress(
            marshal.dumps(compile_source(MOTION_SRC, module_name.format("motion"))), 6
        ),
        MONEY_TARGET: zlib.compress(
            marshal.dumps(compile_source(MONEY_SRC, module_name.format("money"))), 6
        ),
        BRANCHLOC_TARGET: zlib.compress(
            marshal.dumps(compile_source(BRANCHLOC_SRC, module_name.format("branchloc"))), 6
        ),
        CLOUD_OUTBOX_TARGET: zlib.compress(
            marshal.dumps(compile_source(CLOUD_OUTBOX_SRC, module_name.format("cloud_outbox"))), 6
        ),
        OPLOG_TARGET: zlib.compress(
            marshal.dumps(compile_source(OPLOG_SRC, module_name.format("oplog"))), 6
        ),
        REMOTE_APPLY_TARGET: zlib.compress(
            marshal.dumps(compile_source(REMOTE_APPLY_SRC, module_name.format("remote_apply"))), 6
        ),
        SHIFTOPS_TARGET: zlib.compress(
            marshal.dumps(compile_source(SHIFTOPS_SRC, module_name.format("shiftops"))), 6
        ),
        SYNC_CLIENT_TARGET: zlib.compress(
            marshal.dumps(compile_source(SYNC_CLIENT_SRC, module_name.format("sync_client"))), 6
        ),
        SYNC_PANEL_TARGET: zlib.compress(
            marshal.dumps(compile_source(SYNC_PANEL_SRC, module_name.format("sync_panel"))), 6
        ),
        BOOKFLOW_TARGET: zlib.compress(
            marshal.dumps(compile_source(BOOKFLOW_SRC, module_name.format("bookflow"))), 6
        ),
    }
    for short, filename in QR_FEATURES:
        replacements[f"hossgaming.{short}"] = zlib.compress(
            marshal.dumps(compile_source(os.path.join(HERE, filename),
                                         module_name.format(short))), 6
        )
    new_pyz, module_count = rebuild_pyz(pyz_bytes, replacements)
    added = "+".join(name.split(".", 1)[1] for name in replacements)
    print(
        f"login: {len(original_login.co_consts)} -> {len(login_code.co_consts)} consts, "
        f"injected {added}, PYZ {module_count} modules"
    )

    main_entry = next(e for e in entries if e["name"] == "main")
    main_code = marshal.loads(zlib.decompress(entry_bytes(blob, archive_start, main_entry)))
    patched_main, new_fn = rebuild_main(main_code)
    print("data_dir now:", new_fn.co_names, new_fn.co_consts)
    new_main = zlib.compress(marshal.dumps(patched_main), 6)

    out = bytearray(blob[:archive_start])
    new_entries = []
    for entry in entries:
        record = dict(entry)
        record["offset"] = len(out) - archive_start
        if entry["name"] == "PYZ.pyz":
            data = new_pyz
            record["compress"] = 0
        elif entry["name"] == "main":
            data = new_main
            record["uncompressed"] = len(marshal.dumps(patched_main))
        else:
            data = entry_bytes(blob, archive_start, entry)
        record["length"] = len(data)
        new_entries.append((record, data))
        out += data

    toc_offset = len(out) - archive_start
    toc_data = serialize_toc([r for r, _ in new_entries])
    out += toc_data
    archive_length = toc_offset + len(toc_data) + COOKIE_LENGTH
    out += struct.pack(COOKIE_FORMAT, MAGIC, archive_length, toc_offset, len(toc_data), pyvers, pylib)

    target = os.path.join(OUT_DIR, "WE-Gaming-standalone.exe")
    with open(target, "wb") as fp:
        fp.write(out)
    print("wrote", target, len(out), "bytes (base", len(blob), ")")
    print("sha256 base", hashlib.sha256(blob).hexdigest()[:16], "new", hashlib.sha256(out).hexdigest()[:16])
    assert out[:archive_start] == blob[:archive_start], "PE prefix changed"
    bundle_ctypes_runtime(pyvers)


if __name__ == "__main__":
    main()
