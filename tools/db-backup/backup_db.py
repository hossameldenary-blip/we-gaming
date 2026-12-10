"""نسخة احتياطية يومية لقاعدة بيانات WE Gaming.

يعمل مستقلاً (Python أو WE-Gaming-Backup.exe) ويستخدم SQLite backup API
حتى لو كان البرنامج مفتوحًا، فلا تُنسخ ملفات WAL يدويًا.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

SETTINGS_NAME = "backup_settings.json"
DEFAULT_KEEP = 30
LOG_NAME = "backup.log"
LOG_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_DB_CANDIDATES = (
    r"%LOCALAPPDATA%\Programs\WE Gaming 4\data\hossgaming.db",
    r"%LOCALAPPDATA%\HossGaming\data\hossgaming.db",
)
DEFAULT_BACKUP_DIR = r"%USERPROFILE%\WE-Gaming-Backups\daily"


def _now() -> str:
    return dt.datetime.now().isoformat(sep=" ", timespec="seconds")


def _expand(value: str) -> str:
    return os.path.expanduser(os.path.expandvars(str(value)))


def _script_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _load_settings(explicit: str | None) -> tuple[str, str, int]:
    settings_path = Path(_expand(explicit)) if explicit else _script_dir() / SETTINGS_NAME
    data: dict = {}
    if settings_path.is_file():
        try:
            data = json.loads(settings_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise SystemExit(f"ملف الإعدادات غير صالح: {settings_path} ({exc})")
    db_path = _expand(data.get("db_path") or "").strip()
    if not db_path:
        for candidate in DEFAULT_DB_CANDIDATES:
            resolved = _expand(candidate)
            if Path(resolved).is_file():
                db_path = resolved
                break
    backup_dir = _expand(data.get("backup_dir") or DEFAULT_BACKUP_DIR)
    try:
        keep = int(data.get("keep_backups") or DEFAULT_KEEP)
    except (TypeError, ValueError):
        keep = DEFAULT_KEEP
    return db_path, backup_dir, max(1, keep)


def _open_source(path: Path) -> sqlite3.Connection:
    try:
        connection = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
        connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return connection
    except sqlite3.Error:
        connection = sqlite3.connect(str(path), timeout=30)
        connection.execute("PRAGMA query_only=ON")
        return connection


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _log(backup_dir: Path, text: str, quiet: bool) -> None:
    line = f"{_now()} {text}\n"
    log_path = backup_dir / LOG_NAME
    try:
        if log_path.is_file() and log_path.stat().st_size > LOG_MAX_BYTES:
            log_path.replace(log_path.with_suffix(".log.1"))
    except OSError:
        pass
    try:
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except OSError:
        pass
    if not quiet:
        print(line, end="", flush=True)


def _prune(backup_dir: Path, keep: int, quiet: bool) -> int:
    files = sorted(
        backup_dir.glob("hossgaming-*.db"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in files[keep:]:
        try:
            old.unlink()
            removed += 1
            _log(backup_dir, f"حذف نسخة قديمة: {old.name}", quiet)
        except OSError as exc:
            _log(backup_dir, f"تعذر حذف {old.name}: {exc}", quiet)
    return removed


def run(db_path: str, backup_dir: str, keep: int, quiet: bool) -> int:
    source_path = Path(db_path)
    destination_dir = Path(backup_dir)
    if not source_path.is_file():
        print(f"قاعدة البيانات غير موجودة: {source_path}", file=sys.stderr)
        return 1
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = destination_dir / f"hossgaming-{stamp}.db"
    source = destination = None
    try:
        source = _open_source(source_path)
        destination = sqlite3.connect(str(target), timeout=30)
        source.backup(destination)
        check = destination.execute("PRAGMA integrity_check").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"فحص السلامة فشل: {check[0] if check else 'بدون نتيجة'}")
        destination.close()
        destination = None
        source.close()
        source = None
        size = target.stat().st_size
        digest = _sha256(target)
        _log(destination_dir, f"نسخة سليمة: {target.name} ({size} بايت) sha256={digest}", quiet)
        _prune(destination_dir, keep, quiet)
        return 0
    except Exception as exc:
        for connection in (destination, source):
            try:
                if connection is not None:
                    connection.close()
            except sqlite3.Error:
                pass
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        message = f"فشل النسخ الاحتياطي: {type(exc).__name__}: {exc}"
        print(message, file=sys.stderr)
        try:
            _log(destination_dir, message, quiet)
        except OSError:
            pass
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="نسخة احتياطية يومية لقاعدة بيانات WE Gaming")
    parser.add_argument("--settings", help="مسار backup_settings.json")
    parser.add_argument("--db", help="مسار قاعدة البيانات")
    parser.add_argument("--backup-dir", help="مجلد حفظ النسخ")
    parser.add_argument("--keep", type=int, help="عدد النسخ المحفوظة")
    parser.add_argument("--quiet", action="store_true", help="بدون طباعة على الشاشة")
    args = parser.parse_args(argv)
    db_path, backup_dir, keep = _load_settings(args.settings)
    if args.db:
        db_path = _expand(args.db)
    if args.backup_dir:
        backup_dir = _expand(args.backup_dir)
    if args.keep:
        keep = max(1, args.keep)
    return run(db_path, backup_dir, keep, args.quiet)


if __name__ == "__main__":
    raise SystemExit(main())
