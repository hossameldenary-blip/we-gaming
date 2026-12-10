import dis
import marshal
import sys

from PyInstaller.archive.readers import CArchiveReader

EXE = r"D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming.exe"
reader = CArchiveReader(EXE)

co = marshal.loads(reader.extract("main"))
print("=== main script ===")
print("names:", co.co_names)
print("consts:", [c for c in co.co_consts if not hasattr(c, "co_code")])
for k in co.co_consts:
    if hasattr(k, "co_code"):
        print("--- func", k.co_name, k.co_varnames)
        print("    names:", k.co_names)
        print("    consts:", [c for c in k.co_consts if not hasattr(c, "co_code")])
        if k.co_name in {"main", "show_login", "run_login"}:
            dis.dis(k)

init = CArchiveReader  # noqa
from PyInstaller.archive.readers import ZlibArchiveReader  # noqa

pyz = ZlibArchiveReader(r"D:\WeGaming 4\reference\PYZ-oct15.pyz")
pkg = pyz.extract("hossgaming")
print("=== hossgaming/__init__ consts ===", [c for c in pkg.co_consts if isinstance(c, str)])
