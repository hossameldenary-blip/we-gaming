"""Run the updater functions that are inside the built exe.

The module needs PySide6, which this Python does not have. Only the pure
functions are exercised here (version compare, manifest fetch, URL resolve),
so a stub package is enough.
"""

import functools
import http.server
import json
import marshal
import os
import socketserver
import sys
import tempfile
import threading
import types

from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader

EXE = sys.argv[1] if len(sys.argv) > 1 else r"WE-Gaming\WE-Gaming-2.6.0.exe"


def load_premium(exe):
    outer = CArchiveReader(exe)
    name = next(n for n in outer.toc if n.startswith("PYZ"))
    handle, pyz_path = tempfile.mkstemp(suffix=".pyz")
    with os.fdopen(handle, "wb") as out:
        out.write(outer.extract(name))
    inner = ZlibArchiveReader(pyz_path)
    return inner.extract("hossgaming.premium")


def stub_pyside():
    def anything(name):
        return type(name, (object,), {"__init__": lambda self, *a, **k: None})

    def make(name):
        module = types.ModuleType(name)
        module.__getattr__ = lambda item: anything(item)
        return module

    for full in (
        "PySide6",
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
    ):
        sys.modules[full] = make(full)

    class Qt:
        class CursorShape:
            PointingHandCursor = 0

    sys.modules["PySide6.QtCore"].Qt = Qt
    for attr in ("QTimer", "QObject", "QEvent", "QPointF", "QPropertyAnimation", "QSize"):
        setattr(sys.modules["PySide6.QtCore"], attr, anything(attr))
    for attr in ("QColor", "QIcon", "QKeySequence", "QPainter", "QPen", "QPixmap", "QShortcut"):
        setattr(sys.modules["PySide6.QtGui"], attr, anything(attr))
    for attr in (
        "QApplication", "QAbstractButton", "QColorDialog", "QComboBox", "QDialog",
        "QDialogButtonBox", "QFrame", "QGraphicsDropShadowEffect",
        "QGraphicsOpacityEffect", "QHBoxLayout", "QLabel", "QLineEdit",
        "QListWidget", "QListWidgetItem", "QPushButton", "QSplitter", "QTextEdit",
        "QTableView", "QVBoxLayout", "QWidget",
    ):
        setattr(sys.modules["PySide6.QtWidgets"], attr, anything(attr))


def main():
    code = load_premium(EXE)
    if isinstance(code, bytes):
        code = marshal.loads(code)
    stub_pyside()
    module = types.ModuleType("hossgaming.premium")
    module.__dict__["__package__"] = "hossgaming"
    exec(code, module.__dict__)

    print("shipped VERSION =", module.VERSION)
    print("manifest url    =", module.UPDATE_MANIFEST_URL)

    newer = module._version_is_newer
    checks = [
        ("2.6.1", "2.6.0", True),
        ("2.6.0", "2.6.0", False),
        ("2.5.7", "2.6.0", False),
        ("2.6", "2.6.0", False),
        ("v2.7.0", "2.6.0", True),
    ]
    for candidate, current, expected in checks:
        got = newer(candidate, current)
        print(f"newer({candidate},{current}) = {got} expect {expected}")
        assert got is expected

    serve = tempfile.mkdtemp()
    manifest = {
        "version": "2.6.1",
        "url": "https://we-play.we-gaming.workers.dev/desktop/WE-Gaming-Setup-2.6.1.exe",
    }
    with open(os.path.join(serve, "latest.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=serve)
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}/latest.json"
        data = module._fetch_update_manifest(base)
        print("fetched:", data)
        assert data["version"] == "2.6.1"
        assert module._resolve_update_url(data, base) == manifest["url"]
        relative = {"version": "2.6.2", "url": "WE-Gaming-Setup-2.6.2.exe"}
        print("relative url ->", module._resolve_update_url(relative, base))
        assert module._resolve_update_url(relative, base).endswith(
            "/WE-Gaming-Setup-2.6.2.exe"
        )
        empty = {"version": "2.6.3"}
        print("missing url ->", module._resolve_update_url(empty, base))
        server.shutdown()
    print("all updater checks passed")


if __name__ == "__main__":
    main()
