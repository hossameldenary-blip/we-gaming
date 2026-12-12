"""Compare the module list of two built WE Gaming exes."""

import os
import sys
import tempfile

from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader


def modules(exe):
    outer = CArchiveReader(exe)
    names = set()
    for name in outer.toc:
        if name.startswith("PYZ"):
            handle, path = tempfile.mkstemp(suffix=".pyz")
            with os.fdopen(handle, "wb") as out:
                out.write(outer.extract(name))
            names.update(ZlibArchiveReader(path).toc)
    return names, set(outer.toc)


left, right = sys.argv[1], sys.argv[2]
a, atoc = modules(left)
b, btoc = modules(right)
print(f"{left}: {len(a)} pyz entries, {len(atoc)} archive entries")
print(f"{right}: {len(b)} pyz entries, {len(btoc)} archive entries")
print("only in first:", sorted(a - b))
print("only in second:", sorted(b - a))
