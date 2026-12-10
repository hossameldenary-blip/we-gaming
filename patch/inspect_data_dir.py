import dis
import marshal

from PyInstaller.archive.readers import CArchiveReader

EXE = r"D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming.exe"

reader = CArchiveReader(EXE)
co = marshal.loads(reader.extract("main"))
print("module names:", co.co_names)
print("module consts:", [c for c in co.co_consts if not hasattr(c, "co_code")])
for k in co.co_consts:
    if hasattr(k, "co_code"):
        print("=== func", k.co_name, "varnames:", k.co_varnames, "names:", k.co_names)
        print("    consts:", [c for c in k.co_consts if not hasattr(c, "co_code")])
        dis.dis(k)
