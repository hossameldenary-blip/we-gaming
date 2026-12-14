"""Inject the inventory/device enhancements into the shipped WE-Gaming.exe.

The existing application modules stay byte-for-byte identical except for
``hossgaming.login`` and the ``hossgaming.*`` hook modules listed in FEATURES.
"""

import hashlib
import marshal
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = r"C:\Users\Lemo Store\AppData\Local\Programs\WE Gaming 4"
OUT_DIR = os.path.abspath(os.path.join(HERE, "..", "WE-Gaming"))
# النسخة الخام بتتنقل بعد التسطيب، فبندوّر على أول ملف موجود من القائمة دي.
BASE_CANDIDATES = [
    # latest patched build kept as the base once the original installer output
    # has been replaced in the install folder
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.16.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.15.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.14.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.13.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.12.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.11.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.10.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.9.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.8.exe"),
    os.path.join(HERE, "..", "WE-Gaming", "WE-Gaming-2.6.7.exe"),
    os.path.join(APP_DIR, "WE-Gaming-2.6.3.exe"),
    os.path.join(APP_DIR, "WE-Gaming-2.5.2.exe"),
    os.path.join(HERE, "..", "backup", "base", "WE-Gaming-2.5.7-beta.exe"),
]
EXE = next((path for path in BASE_CANDIDATES if os.path.exists(path)), BASE_CANDIDATES[0])
LOGIN_SRC = os.path.join(HERE, "login_new.py")
FEATURES = [
    ("hossgaming.money", os.path.join(HERE, "money_new.py")),
    ("hossgaming.cloud_outbox", os.path.join(HERE, "cloud_outbox_new.py")),
    ("hossgaming.glass", os.path.join(HERE, "glass_new.py")),
    ("hossgaming.sync", os.path.join(HERE, "sync_new.py")),
    ("hossgaming.cloud", os.path.join(HERE, "cloud_new.py")),
    ("hossgaming.remote", os.path.join(HERE, "remote_new.py")),
    ("hossgaming.roomui", os.path.join(HERE, "roomui_new.py")),
    ("hossgaming.userdelete", os.path.join(HERE, "userdelete_new.py")),
    ("hossgaming.layout", os.path.join(HERE, "layout_new.py")),
    ("hossgaming.printfix", os.path.join(HERE, "printfix_new.py")),
    ("hossgaming.premium", os.path.join(HERE, "premium_new.py")),
    ("hossgaming.debts", os.path.join(HERE, "debts_new.py")),
    ("hossgaming.inventory_devices", os.path.join(HERE, "inventory_devices_new.py")),
    ("hossgaming.categories", os.path.join(HERE, "categories_new.py")),
    ("hossgaming.units", os.path.join(HERE, "units_new.py")),
    ("hossgaming.stock", os.path.join(HERE, "stock_new.py")),
    ("hossgaming.fresh", os.path.join(HERE, "fresh_new.py")),
    ("hossgaming.skin", os.path.join(HERE, "skin_new.py")),
    ("hossgaming.ui21", os.path.join(HERE, "ui21_new.py")),
    ("hossgaming.motion", os.path.join(HERE, "motion_new.py")),
    ("hossgaming.roomcard", os.path.join(HERE, "roomcard_new.py")),
    ("hossgaming.sessiontime", os.path.join(HERE, "sessiontime_new.py")),
    ("hossgaming.orders", os.path.join(HERE, "orders_new.py")),
    ("hossgaming.roomflow", os.path.join(HERE, "roomflow_new.py")),
    ("hossgaming.roomplus", os.path.join(HERE, "roomplus_new.py")),
    ("hossgaming.rates", os.path.join(HERE, "rates_new.py")),
    ("hossgaming.qrlib", os.path.join(HERE, "qrlib_new.py")),
    ("hossgaming.qrdata", os.path.join(HERE, "qrdata_new.py")),
    ("hossgaming.qrflow", os.path.join(HERE, "qrflow_new.py")),
    ("hossgaming.qrnet", os.path.join(HERE, "qrnet_new.py")),
    ("hossgaming.qrorders", os.path.join(HERE, "qrorders_new.py")),
    ("hossgaming.qrprint", os.path.join(HERE, "qrprint_new.py")),
    ("hossgaming.qrcard", os.path.join(HERE, "qrcard_new.py")),
    ("hossgaming.qrset", os.path.join(HERE, "qrset_new.py")),
    ("hossgaming.qrnotify", os.path.join(HERE, "qrnotify_new.py")),
    ("hossgaming.qrreport", os.path.join(HERE, "qrreport_new.py")),
    ("hossgaming.shiftops", os.path.join(HERE, "shiftops_new.py")),
    ("hossgaming.oplog", os.path.join(HERE, "oplog.py")),
    ("hossgaming.sync_client", os.path.join(HERE, "sync_client.py")),
    ("hossgaming.remote_apply", os.path.join(HERE, "remote_apply.py")),
    ("hossgaming.sync_panel", os.path.join(HERE, "sync_panel_new.py")),
    ("hossgaming.branchloc", os.path.join(HERE, "branchloc_new.py")),
    ("hossgaming.bookflow", os.path.join(HERE, "bookflow_new.py")),
    ("hossgaming.bookings", os.path.join(HERE, "bookings_new.py")),
    ("hossgaming.theme_constants", os.path.join(HERE, "theme.py")),
    ("hossgaming.licensing", os.path.join(HERE, "licensing_new.py")),
    ("hossgaming.sidebar", os.path.join(HERE, "sidebar_new.py")),
    ("hossgaming.topbar", os.path.join(HERE, "topbar_new.py")),
    ("hossgaming.cafe", os.path.join(HERE, "cafe_new.py")),
]

MAGIC = b"MEI\014\013\012\013\016"
COOKIE_FORMAT = "!8sIIII64s"
COOKIE_LENGTH = struct.calcsize(COOKIE_FORMAT)
TOC_ENTRY_FORMAT = "!IIIIBc"
TOC_ENTRY_LENGTH = struct.calcsize(TOC_ENTRY_FORMAT)

TARGET = "hossgaming.login"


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
    toc_region = blob[archive_start + toc_offset : archive_start + toc_offset + toc_length]

    entries = []
    pos = 0
    while pos < len(toc_region):
        entry_length, entry_offset, data_length, uncompressed, flag, typecode = struct.unpack(
            TOC_ENTRY_FORMAT, toc_region[pos : pos + TOC_ENTRY_LENGTH]
        )
        name_length = entry_length - TOC_ENTRY_LENGTH
        name = struct.unpack(f"{name_length}s", toc_region[pos + TOC_ENTRY_LENGTH : pos + TOC_ENTRY_LENGTH + name_length])[0]
        name = name.rstrip(b"\0").decode("utf-8")
        entries.append(
            {
                "name": name,
                "offset": entry_offset,
                "length": data_length,
                "uncompressed": uncompressed,
                "compress": flag,
                "typecode": typecode.decode("ascii"),
            }
        )
        pos += entry_length
    return blob, archive_start, pyvers, pylib, entries


def rebuild_pyz(pyz_bytes, replacements):
    assert pyz_bytes[:4] == b"PYZ\0", "not a PYZ"
    toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
    toc = marshal.loads(pyz_bytes[toc_pos:])
    out = bytearray(pyz_bytes[:12] + b"\0" * 5)
    new_toc = []
    replaced = set()
    for name, (typecode, offset, length) in toc:
        if name in replacements:
            blob = replacements[name]
            replaced.add(name)
        else:
            blob = pyz_bytes[offset : offset + length]
        new_toc.append((name, (typecode, len(out), len(blob))))
        out += blob
    for name, blob in replacements.items():
        if name in replaced:
            continue
        new_toc.append((name, (0, len(out), len(blob))))
        out += blob
        replaced.add(name)
    assert replaced == set(replacements), "not all replacement modules were added"
    toc_data = marshal.dumps(new_toc)
    out += toc_data
    header = b"PYZ\0" + pyz_bytes[4:8] + struct.pack("!i", len(out) - len(toc_data))
    assert len(header) == 12
    out[0:12] = header
    return bytes(out), len(new_toc)


def serialize_toc(entries):
    chunks = []
    for entry in entries:
        name = entry["name"].encode("utf-8")
        name_length = len(name) + 1
        length = TOC_ENTRY_LENGTH + name_length
        if length % 16:
            name_length += 16 - (length % 16)
        chunks.append(
            struct.pack(
                TOC_ENTRY_FORMAT + f"{name_length}s",
                TOC_ENTRY_LENGTH + name_length,
                entry["offset"],
                entry["length"],
                entry["uncompressed"],
                entry["compress"],
                entry["typecode"].encode("ascii"),
                name,
            )
        )
    return b"".join(chunks)


def main():
    blob, archive_start, pyvers, pylib, entries = read_exe(EXE)
    print(f"archive_start={archive_start} entries={len(entries)} pyvers={pyvers} pylib={pylib.decode()}")
    runtime_version = sys.version_info.major * 100 + sys.version_info.minor
    if runtime_version != pyvers:
        raise SystemExit(
            f"build Python {runtime_version} does not match app Python {pyvers}"
        )

    pyz_entry = next(e for e in entries if e["name"] == "PYZ.pyz")
    pyz_bytes = blob[archive_start + pyz_entry["offset"] : archive_start + pyz_entry["offset"] + pyz_entry["length"]]

    source = open(LOGIN_SRC, "r", encoding="utf-8").read()
    toc_pos = struct.unpack("!i", pyz_bytes[8:12])[0]
    original_toc = marshal.loads(pyz_bytes[toc_pos:])
    original_entry = dict((n, t) for n, t in original_toc)[TARGET]
    original_code = zlib.decompress(pyz_bytes[original_entry[1] : original_entry[1] + original_entry[2]])
    original_code = marshal.loads(original_code)
    print("original co_filename:", repr(original_code.co_filename), "flags:", original_code.co_flags)

    compiled = compile(source, original_code.co_filename, "exec", dont_inherit=True, optimize=0)
    if compiled.co_filename != original_code.co_filename:
        raise SystemExit("co_filename mismatch")
    new_module = zlib.compress(marshal.dumps(compiled), 9)
    print(f"code objects: old={count_code(original_code)} new={count_code(compiled)}")

    replacements = {TARGET: new_module}
    for target, path in FEATURES:
        feature_code = compile(
            open(path, "r", encoding="utf-8").read(),
            "hossgaming\\{}.py".format(target.split(".", 1)[1]),
            "exec",
            dont_inherit=True,
            optimize=0,
        )
        replacements[target] = zlib.compress(marshal.dumps(feature_code), 9)
        print(f"injected {target}: {len(feature_code.co_names)} names")

    new_pyz, module_count = rebuild_pyz(pyz_bytes, replacements)
    print(f"rebuilt PYZ with {module_count} modules: {len(pyz_bytes)} -> {len(new_pyz)} bytes")

    out = bytearray(blob[:archive_start])
    new_entries = []
    for entry in entries:
        record = dict(entry)
        record["offset"] = len(out) - archive_start
        if entry["name"] == "PYZ.pyz":
            data = new_pyz
            record["length"] = len(data)
            record["uncompressed"] = len(data)
            record["compress"] = 0
        else:
            data = blob[archive_start + entry["offset"] : archive_start + entry["offset"] + entry["length"]]
        new_entries.append((record, data))
        out += data

    toc_offset = len(out) - archive_start
    toc_data = serialize_toc([r for r, _ in new_entries])
    out += toc_data
    archive_length = toc_offset + len(toc_data) + COOKIE_LENGTH
    out += struct.pack(COOKIE_FORMAT, MAGIC, archive_length, toc_offset, len(toc_data), pyvers, pylib)

    target = os.path.join(OUT_DIR, "WE-Gaming-2.6.17.exe")
    if out == blob:
        raise SystemExit("replacement output is byte-identical to source executable")
    with open(target, "wb") as fp:
        fp.write(out)
    print("wrote", target, len(out), "bytes (orig", len(blob), ")")
    print("sha256 old", hashlib.sha256(blob).hexdigest()[:16], "new", hashlib.sha256(out).hexdigest()[:16])


def count_code(co):
    total = 1
    for const in co.co_consts:
        if hasattr(const, "co_code"):
            total += count_code(const)
    return total


if __name__ == "__main__":
    main()
