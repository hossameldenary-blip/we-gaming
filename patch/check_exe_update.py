"""Check that a built WE Gaming exe contains the startup update checker.

Reads the embedded PYZ, pulls out ``hossgaming.premium`` and looks at the
module's code constants for the manifest URL and the version string.
"""

import marshal
import sys

from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader


def walk(code, hits, depth=0):
    if depth > 6:
        return
    for const in code.co_consts:
        if isinstance(const, str):
            hits.append(const)
        elif hasattr(const, "co_consts"):
            walk(const, hits, depth + 1)


def main(exe: str) -> int:
    outer = CArchiveReader(exe)
    pyz_bytes = None
    for name in outer.toc:
        if name.startswith("PYZ"):
            pyz_bytes = outer.extract(name)
            break
    if pyz_bytes is None:
        print("no PYZ in archive")
        return 1

    import os
    import tempfile

    handle, pyz_path = tempfile.mkstemp(suffix=".pyz")
    with os.fdopen(handle, "wb") as out:
        out.write(pyz_bytes)
    inner = ZlibArchiveReader(pyz_path)
    entry = inner.toc.get("hossgaming.premium")
    if entry is None:
        print("hossgaming.premium missing")
        return 1
    code = inner.extract("hossgaming.premium")
    if isinstance(code, bytes):
        code = marshal.loads(code)
    hits = []
    walk(code, hits)
    joined = "\n".join(hits)
    print("module entries:", len(inner.toc))
    print("has manifest url:", "latest.json" in joined)
    print("has update bar:", "فيه تحديث جديد" in joined)
    print("has silent switch:", "/SILENT" in joined)
    versions = [h for h in hits if h.count(".") == 1 and all(p.isdigit() for p in h.split("."))]
    print("version literals:", sorted(set(versions))[:12])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
