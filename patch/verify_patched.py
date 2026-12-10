"""Static check of the seventeen injected edits inside a WE-Gaming exe.

Usage: python verify_patched.py [path-to-exe]
Defaults to the standalone build next to this script.
"""

import hashlib
import marshal
import struct
import sys
import zlib

DEFAULT = r"D:\WeGaming 4\patch\WE-Gaming-standalone.exe"
MODULES = (
    "hossgaming.login",
    "hossgaming.glass",
    "hossgaming.sync",
    "hossgaming.cloud",
    "hossgaming.remote",
    "hossgaming.sessiontime",
    "hossgaming.orders",
    "hossgaming.roomui",
    "hossgaming.roomflow",
    "hossgaming.roomplus",
    "hossgaming.rates",
    "hossgaming.userdelete",
    "hossgaming.layout",
    "hossgaming.printfix",
    "hossgaming.premium",
    "hossgaming.inventory_devices",
    "hossgaming.categories",
    "hossgaming.units",
    "hossgaming.stock",
    "hossgaming.fresh",
    "hossgaming.skin",
    "hossgaming.ui21",
    "hossgaming.motion",
    "hossgaming.roomcard",
    "hossgaming.qrlib",
    "hossgaming.qrdata",
    "hossgaming.qrflow",
    "hossgaming.qrnet",
    "hossgaming.qrorders",
    "hossgaming.qrprint",
    "hossgaming.qrcard",
    "hossgaming.qrset",
    "hossgaming.qrnotify",
    "hossgaming.qrreport",
)


def read_exe(path):
    blob = open(path, "rb").read()
    start = blob.rfind(b"MEI\014\013\012\013\016")
    _, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
        "!8sIIII64s", blob[start : start + 88]
    )
    archive_start = start + 88 - archive_length
    region = blob[archive_start + toc_offset : archive_start + toc_offset + toc_length]
    entries, pos = [], 0
    while pos < len(region):
        name_len, offset, length, uncompressed, flag, typecode = struct.unpack(
            "!IIIIBc", region[pos : pos + 18]
        )
        name = region[pos + 18 : pos + name_len].rstrip(b"\0").decode()
        entries.append((name, offset, length, flag, typecode.decode()))
        pos += name_len
    return blob, archive_start, entries, pyvers


def pyz_index(blob, archive_start, entries):
    pyz = next(e for e in entries if e[0] == "PYZ.pyz")
    raw = blob[archive_start + pyz[1] : archive_start + pyz[1] + pyz[2]]
    toc = marshal.loads(raw[struct.unpack("!i", raw[8:12])[0] :])
    return raw, dict(toc)


def main(path):
    blob, archive_start, entries, pyvers = read_exe(path)
    raw, index = pyz_index(blob, archive_start, entries)
    print(f"{path}\n  sha256 {hashlib.sha256(blob).hexdigest()[:16]}  py {pyvers}  "
          f"toc {len(entries)}  pyz modules {len(index)}")

    ok = True
    for name in MODULES:
        if name not in index:
            print(f"  MISSING {name}")
            ok = False
            continue
        pos, length = index[name][1], index[name][2]
        code = marshal.loads(zlib.decompress(raw[pos : pos + length]))
        print(f"  {name}: line {code.co_firstlineno} file={code.co_filename} "
              f"consts={len(code.co_consts)}")

    main_entry = next(e for e in entries if e[0] == "main")
    script = marshal.loads(zlib.decompress(
        blob[archive_start + main_entry[1] : archive_start + main_entry[1] + main_entry[2]]
    ))
    data_dir = next((c for c in script.co_consts
                     if getattr(c, "co_name", "") == "data_dir"), None)
    if data_dir is None:
        print("  MISSING data_dir in main")
        ok = False
    else:
        strings = [c for c in data_dir.co_consts if isinstance(c, str)]
        print(f"  data_dir: line {data_dir.co_firstlineno} strings={strings}")
        if "data" not in strings:
            print("  data_dir no longer uses the app-local 'data' folder")
            ok = False
    print("OK" if ok else "PROBLEM")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else DEFAULT))
