"""List the frozen modules inside a WE-Gaming exe and check the licensing one.

Usage:
    python patch/check_exe_modules.py [path-to-exe ...]

With no path it checks the built exe and the installed exe.
"""
import marshal
import os
import struct
import sys

MAGIC = b"MEI\x0c\x0b\x0a\x0b\x0e"
COOKIE_FORMAT = "!8sIIII64s"
COOKIE_LENGTH = struct.calcsize(COOKIE_FORMAT)
TOC_ENTRY_FORMAT = "!IIIIBc"
TOC_ENTRY_LENGTH = struct.calcsize(TOC_ENTRY_FORMAT)

DEFAULT_PATHS = [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "WE-Gaming", "WE-Gaming-2.6.14.exe"),
    r"C:\Users\Lemo Store\AppData\Local\Programs\WE Gaming 4\WE-Gaming-2.6.14.exe",
]
WANT = ("hossgaming.licensing", "hossgaming.login", "hossgaming.sync_client")


def module_names(path):
    blob = open(path, "rb").read()
    cookie = blob.rfind(MAGIC)
    if cookie == -1:
        raise SystemExit(f"{path}: not a PyInstaller archive")
    magic, archive_length, toc_offset, toc_length, pyvers, pylib = struct.unpack(
        COOKIE_FORMAT, blob[cookie : cookie + COOKIE_LENGTH]
    )
    archive_start = cookie + COOKIE_LENGTH - archive_length
    toc = blob[archive_start + toc_offset : archive_start + toc_offset + toc_length]
    pos = 0
    pyz = None
    while pos < len(toc):
        entry_length, entry_offset, data_length, _, _, _ = struct.unpack(
            TOC_ENTRY_FORMAT, toc[pos : pos + TOC_ENTRY_LENGTH]
        )
        name_length = entry_length - TOC_ENTRY_LENGTH
        name = toc[pos + TOC_ENTRY_LENGTH : pos + TOC_ENTRY_LENGTH + name_length]
        name = name.rstrip(b"\0").decode("utf-8")
        if name == "PYZ.pyz":
            pyz = (entry_offset, data_length)
        pos += entry_length
    if pyz is None:
        raise SystemExit(f"{path}: no PYZ.pyz inside")
    data = blob[archive_start + pyz[0] : archive_start + pyz[0] + pyz[1]]
    toc_pos = struct.unpack("!i", data[8:12])[0]
    return [name for name, _ in marshal.loads(data[toc_pos:])]


def main(argv):
    paths = argv or [p for p in DEFAULT_PATHS if os.path.exists(p)]
    if not paths:
        raise SystemExit("no exe found; pass a path")
    for path in paths:
        names = module_names(path)
        print(path)
        print(f"  modules: {len(names)}")
        for want in WANT:
            print(f"  {want}: {'YES' if want in names else 'NO'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
