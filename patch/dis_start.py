"""Disassemble specific code objects from the shipped app PYZ."""
import dis
import marshal
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_exe  # noqa: E402

EXE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backup", "base",
                   "WE-Gaming-2.5.7-beta-fixed.exe")
blob, archive_start, pyvers, pylib, entries = patch_exe.read_exe(EXE)
pyz_entry = next(e for e in entries if e["name"] == "PYZ.pyz")
pyz = blob[archive_start + pyz_entry["offset"]: archive_start + pyz_entry["offset"] + pyz_entry["length"]]
toc_pos = struct.unpack("!i", pyz[8:12])[0]
toc = dict((n, t) for n, t in marshal.loads(pyz[toc_pos:]))

WANTED = [("hossgaming.pages.sessions", "DeviceCard", "_start"),
          ("hossgaming.pages.sessions", "StartSessionDialog", "values"),
          ("hossgaming.db", "Database", "start_session")]


def load(name):
    _, offset, length = toc[name]
    return marshal.loads(zlib.decompress(pyz[offset:offset + length]))


def find(co, name):
    for constant in co.co_consts:
        if hasattr(constant, "co_code") and constant.co_name == name:
            return constant
    return None


for module, cls, func in WANTED:
    code = load(module)
    target = find(code, cls)
    if target is None:
        print("missing", module, cls)
        continue
    inner = find(target, func)
    print("=" * 70)
    print(module, cls, func, inner.co_varnames if inner else None)
    if inner is not None:
        dis.dis(inner)
