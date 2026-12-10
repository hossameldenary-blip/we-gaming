"""One-way live sync: one PC writes, the others follow read-only.

The master copies its SQLite file into a shared folder (a OneDrive / Google
Drive directory, or a LAN share) on a timer.  A viewer pulls that copy, reopens
the main window against it with ``Database.open_read_only`` and refreshes, so
the cashier stays the only writer and there is nothing to merge.

Configured by ``data\\sync.json``, next to the database:

    {"enabled": true, "role": "master", "folder": "C:/Users/you/OneDrive/WE Gaming"}
    {"enabled": true, "role": "viewer", "folder": "C:/Users/you/OneDrive/WE Gaming",
     "intervalSeconds": 20}
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QWidget

from .db import Database

SNAPSHOT = "hossgaming.db"
META = "meta.json"
CONFIG = "sync.json"
LOG = "sync.log"
VIEW_PREFIX = "remote-view-"
SIDECARS = ("-shm", "-wal")

_engines: list["_Engine"] = []
_wrapped: set[int] = set()


def _db_path(db) -> Path | None:
    try:
        row = db._conn.execute("PRAGMA database_list").fetchone()
    except Exception:
        return None
    return Path(row[2]) if row and row[2] else None


def _config(data_dir: Path):
    path = data_dir / CONFIG
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not raw.get("enabled"):
        return None
    folder = str(raw.get("folder") or "").strip()
    role = str(raw.get("role") or "").strip().lower()
    if not folder or role not in {"master", "viewer"}:
        return None
    try:
        interval = int(raw.get("intervalSeconds") or 20)
    except (TypeError, ValueError):
        interval = 20
    return role, Path(folder), max(5, interval)


class _Engine(QObject):
    def __init__(self, window, data_dir: Path, config) -> None:
        super().__init__(window)
        self.window = window
        self.data = data_dir
        self.role, self.folder, interval = config
        self.snapshot_dir = self.folder / "WE-Gaming-4"
        self._seen = 0.0
        self._view: tuple[Database, Path] | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(interval * 1000)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        self.tick()

    # ---------------------------------------------------------------- shared

    def tick(self) -> None:
        try:
            if self.role == "master":
                self._publish()
            else:
                self._follow()
        except Exception as exc:  # never let a sync hiccup reach the cashier
            self._note(f"{self.role} failed: {exc!r}")

    def _note(self, message: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
        try:
            log = self.data / LOG
            previous = log.read_text(encoding="utf-8").splitlines()[-199:] if log.is_file() else []
            log.write_text("\n".join([*previous, line.rstrip()]) + "\n", encoding="utf-8")
        except OSError:
            pass

    # ---------------------------------------------------------------- master

    def _publish(self) -> None:
        staging = self.data / "sync-out.part"
        if staging.exists():
            staging.unlink()
        connection = self.window.db._conn
        target = sqlite3.connect(str(staging))
        try:
            connection.backup(target)
        finally:
            target.close()
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        incoming = self.snapshot_dir / (SNAPSHOT + ".part")
        shutil.copy2(staging, incoming)
        os.replace(incoming, self.snapshot_dir / SNAPSHOT)
        (self.snapshot_dir / META).write_text(
            json.dumps(
                {
                    "publishedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    "host": os.environ.get("COMPUTERNAME", ""),
                    "bytes": (self.snapshot_dir / SNAPSHOT).stat().st_size,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        staging.unlink(missing_ok=True)
        self._note("snapshot published")

    # --------------------------------------------------------------- viewers

    def _follow(self) -> None:
        remote = self.snapshot_dir / SNAPSHOT
        if not remote.is_file():
            self._note("no snapshot in the shared folder yet")
            return
        stamp = remote.stat().st_mtime
        if stamp <= self._seen:
            return
        self._seen = stamp
        # a fresh filename per pull: the previous read-only connection still
        # holds its own file open, and Windows refuses to replace those.
        incoming = self.data / f"{VIEW_PREFIX}{int(stamp)}.db"
        shutil.copy2(remote, incoming)
        try:
            opened = Database.open_read_only(incoming)
        except Exception as exc:
            incoming.unlink(missing_ok=True)
            self._note(f"snapshot unreadable: {exc!r}")
            return
        previous = self._view
        self._view = (opened, incoming)
        self._attach(opened)
        if previous is not None:
            try:
                previous[0].close()
            except Exception:
                pass
            # a WAL database leaves -shm/-wal beside it; drop them with the file
            for suffix in ("", *SIDECARS):
                try:
                    Path(str(previous[1]) + suffix).unlink(missing_ok=True)
                except OSError:
                    pass
        self._note(f"following snapshot from {time.strftime('%H:%M:%S', time.localtime(stamp))}")

    def _attach(self, opened: Database) -> None:
        window = self.window
        old = window.db
        for widget in [window, *window.findChildren(QWidget)]:
            if getattr(widget, "db", None) is old:
                widget.db = opened
        window.db = opened
        try:
            window.on_data_changed()
        except Exception as exc:
            self._note(f"refresh skipped: {exc!r}")
        bar = getattr(window, "_glass_bar", None)
        if bar is not None:
            window._sync_badge = True  # the cloud badge must not steal this line
            bar.brand.setText("وضع المتابعة — للعرض فقط")
            bar.brand.setVisible(True)


def start(window) -> None:
    """Begin syncing for a freshly built main window, if sync.json says so."""
    path = _db_path(getattr(window, "db", None))
    if path is None:
        return
    config = _config(path.parent)
    if config is None:
        return
    if _engines:
        _engines[0].window = window  # re-login: follow the new window
        _engines[0].tick()
        return
    _engines.append(_Engine(window, path.parent, config))


def install() -> None:
    """Hook ``start`` onto the app's main window constructor."""
    module = sys.modules.get("hossgaming.main_window")
    cls = getattr(module, "MainWindow", None)
    if cls is None or id(cls) in _wrapped or "__init__" not in cls.__dict__:
        return
    original = cls.__dict__["__init__"]

    def __init__(self, *args, **kwargs):
        original(self, *args, **kwargs)
        try:
            start(self)
        except Exception:
            pass

    cls.__init__ = __init__  # type: ignore[method-assign]
    _wrapped.add(id(cls))
