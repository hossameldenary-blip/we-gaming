"""Public helpers of the shipped theme module + how MainWindow configures itself."""

import inspect
import marshal
import sys
import types
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PyInstaller.archive.readers import ZlibArchiveReader

PYZ = r"D:\WeGaming 4\patch\PYZ-from-app.pyz"
INTERNAL = Path(r"D:\WeGaming 4\WE-Gaming\_internal")

app = QApplication.instance() or QApplication(sys.argv)

pyz = ZlibArchiveReader(PYZ)
pkg = types.ModuleType("hossgaming")
pkg.__path__ = [str(INTERNAL / "hossgaming")]
pkg.__file__ = str(INTERNAL / "hossgaming" / "__init__.py")
sys.modules["hossgaming"] = pkg

for name in ("theme",):
    code = pyz.extract(f"hossgaming.{name}")
    mod = types.ModuleType(f"hossgaming.{name}")
    mod.__file__ = str(INTERNAL / "hossgaming" / f"{name}.py")
    sys.modules[f"hossgaming.{name}"] = mod
    exec(code, mod.__dict__)
    print(f"=== hossgaming.{name} public callables")
    for attr, value in sorted(vars(mod).items()):
        if attr.startswith("_"):
            continue
        if callable(value) and getattr(value, "__module__", "") == mod.__name__:
            try:
                print(f"  {attr}{inspect.signature(value)}")
            except Exception:
                print(f"  {attr}(...)")
            doc = inspect.getdoc(value)
            if doc:
                print(f"      doc: {doc.splitlines()[0]}")
    print(f"  APP-level names: {[a for a in vars(mod) if a.isupper()][:12]}")

mw_code = pyz.extract("hossgaming.main_window")
print()
print("=== hossgaming.main_window")
print("module names:", [n for n in mw_code.co_names if not n.startswith("_")][:40])
funcs = [c for c in mw_code.co_consts if hasattr(c, "co_code")]
print("top-level code objects:", [f.co_name for f in funcs][:10])
for f in funcs:
    if f.co_name == "MainWindow":
        interesting = [
            n for n in f.co_names
            if any(k in n.lower() for k in ("resize", "setminimum", "setwindow", "showmax", "settitle", "geometry", "central", "layout", "state"))
        ]
        print("  MainWindow.__init__-ish names:", interesting)
        print("  consts(str):", [c for c in f.co_consts if isinstance(c, str)][:20])
        for inner in f.co_consts:
            if hasattr(inner, "co_code") and inner.co_name == "__init__":
                print("  __init__ varnames:", inner.co_varnames[:12])
                print("  __init__ names:", [n for n in inner.co_names if not n.startswith("_")][:60])
                print("  __init__ consts:", [c for c in inner.co_consts if isinstance(c, (str, int))][:40])
