"""What does the shipped app look like at the window level?

Lists every hossgaming module in the PYZ and reports which ones build
top-level windows, plus the Qt calls those windows use.
"""

import marshal
import struct
import zlib

from PyInstaller.archive.readers import ZlibArchiveReader

PYZ = r"D:\WeGaming 4\patch\PYZ-from-app.pyz"

pyz = ZlibArchiveReader(PYZ)
names = sorted(n for n in dict(pyz.toc) if n.startswith("hossgaming"))
print("app modules:", len(names))
for n in names:
    print("  ", n)

INTERESTING = (
    "QMainWindow", "QDialog", "QMessageBox", "setMenuBar", "menuBar",
    "setStatusBar", "QStatusBar", "addToolBar", "QToolBar", "setWindowFlags",
    "FramelessWindowHint", "QFileDialog", "setWindowState", "showMaximized",
    "QDialogButtonBox", "exec", "open", "setModal",
)


def walk(co, out, depth=0):
    for c in co.co_consts:
        if isinstance(c, str):
            out.add(c)
        elif hasattr(c, "co_code"):
            out.add(c.co_name)
            walk(c, out, depth + 1)
    out.update(co.co_names)


print()
for n in names:
    try:
        code = pyz.extract(n)
    except Exception as exc:
        print(f"{n}: extract failed {exc}")
        continue
    found = set()
    walk(code, found)
    hits = sorted(t for t in found if t in INTERESTING)
    if hits:
        print(f"{n}: {', '.join(hits)}")

print()
print("--- monkeypatch feasibility (PySide6) ---")
from PySide6.QtWidgets import QApplication, QDialog, QMainWindow, QMessageBox  # noqa: E402

app = QApplication([])
for cls in (QDialog, QMainWindow, QMessageBox):
    try:
        original = cls.__init__
        cls.__init__ = lambda self, *a, **k: original(self, *a, **k)
        print(f"{cls.__name__}.__init__ patchable: yes")
        cls.__init__ = original
    except Exception as exc:
        print(f"{cls.__name__}.__init__ patchable: no -> {type(exc).__name__}: {exc}")


class Sub(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)


state = []
original = QDialog.__init__
QDialog.__init__ = lambda self, *a, **k: (original(self, *a, **k), state.append("hit"))
d = Sub()
print("subclass super().__init__ goes through patched QDialog.__init__:", state)
QDialog.__init__ = original
