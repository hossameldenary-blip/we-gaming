"""Dump the shipped ``hossgaming.pages.sessions`` code objects for reference."""
import io
import marshal
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch_exe  # noqa: E402

EXE = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "backup", "base",
    "WE-Gaming-2.5.7-beta-fixed.exe")

blob, archive_start, pyvers, pylib, entries = patch_exe.read_exe(EXE)
pyz_entry = next(e for e in entries if e["name"] == "PYZ.pyz")
pyz = blob[archive_start + pyz_entry["offset"]: archive_start + pyz_entry["offset"] + pyz_entry["length"]]
toc_pos = struct.unpack("!i", pyz[8:12])[0]
toc = dict((n, t) for n, t in marshal.loads(pyz[toc_pos:]))

name = "hossgaming.pages.sessions"
typecode, offset, length = toc[name]
code = marshal.loads(zlib.decompress(pyz[offset:offset + length]))

out = io.StringIO()
seen = set()


def walk(co, depth=0):
    def line(text):
        out.write(text + "\n")

    line("  " * depth + "CODE " + co.co_name + " args=" + repr(co.co_varnames[:co.co_argcount]))
    line("  " * depth + "  names=" + repr(co.co_names))
    line("  " * depth + "  consts=" + repr([c for c in co.co_consts if not hasattr(c, "co_code")])[:800])
    for constant in co.co_consts:
        if hasattr(constant, "co_code"):
            walk(constant, depth + 1)


walk(code)
path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sessions_dump.txt")
with open(path, "w", encoding="utf-8") as fp:
    fp.write(out.getvalue())
print("wrote", path, len(out.getvalue()))
