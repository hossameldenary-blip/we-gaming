"""Create a blank, Wembley-branded database for the setup installer.

Operational shop data is dropped; the venue's receipt identity is retained.
Only the table layout and migration history stay, because ``hossgaming.db``
creates ``devices`` without the ``category``/``maintenance`` columns it later
inserts, so a truly empty database cannot boot.
"""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import sys
from pathlib import Path

SOURCE = Path(r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db")
TARGET = Path(r"D:\WeGaming 4\database\hossgaming.db")

# kept as-is: the app reads it to decide which migrations already ran
KEEP = {"schema_migrations"}

# Wembley branding and receipt defaults for a clean installation.
DEFAULTS = {
    "ui_language": "ar",
    "theme_mode": "dark",
    "ui_sound_enabled": "1",
    "ui_sound_volume": "1.0",
    "ui_motion_enabled": "1",
    "multi_hourly_rate": "40.0",
    "per_visit_rate": "0.0",
    "individual_hourly_rate": "40.0",
    "receipt_paper_size": "80mm",
    "receipt_font_size": "11",
    "receipt_logo_width": "120",
    "receipt_message": "شكراً لزيارتكم، نورتونا",
    "receipt_business_name": "Wembley",
    "receipt_phone": "01111993435",
    "receipt_printer": "XP-80C",
    "receipt_logo": "receipt_logo_for_thermal.jpg",
    "brand_logo_path": "",
}

# anything that must never survive a hand-over
FORBIDDEN = (
    "0111993435", "EL7oooS", "hossam", "abdo", "3awnyy", "bibaaa",
    "habiba", "awny", "ROOM1", "ROOM7", "OneNote", "Lemo Store", "Downloads",
    "See Your Next Round",
)


def tables(conn: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            "select name from sqlite_master where type = 'table' and name not like 'sqlite_%' order by name"
        )
    ]


def build() -> int:
    if TARGET.parent != TARGET and not TARGET.parent.is_dir():
        sys.exit(f"no folder for {TARGET}")
    TARGET.unlink(missing_ok=True)
    shutil.copyfile(SOURCE, TARGET)

    conn = sqlite3.connect(TARGET, isolation_level=None)  # vacuum needs autocommit
    try:
        conn.execute("pragma foreign_keys = off")
        for name in tables(conn):
            if name in KEEP:
                continue
            conn.execute(f"delete from \"{name}\"")
        conn.execute("delete from app_settings")
        conn.executemany(
            "insert into app_settings (key, value) values (?, ?)", sorted(DEFAULTS.items())
        )
        conn.execute("vacuum")

        leftovers = {name: conn.execute(f"select count(*) from \"{name}\"").fetchone()[0] for name in tables(conn)}
    finally:
        conn.close()

    blob = TARGET.read_bytes()
    text = blob.decode("latin-1")
    leaks = [word for word in FORBIDDEN if word.lower() in text.lower()]
    # sqlite freelist pages can still hold deleted rows: they must be gone after vacuum
    print(f"built {TARGET}  {len(blob)} bytes  sha256 {hashlib.sha256(blob).hexdigest()[:16]}")
    print(f"rows left: {', '.join(f'{k}={v}' for k, v in sorted(leftovers.items()) if v)}")
    if leaks:
        print("LEAKED:", leaks)
        return 1
    if leftovers.get("users", 0) or leftovers.get("devices", 0) or leftovers.get("sales", 0):
        print("shop data still present")
        return 1
    if leftovers.get("schema_migrations", 0) < 6:
        print("migration history lost — a fresh install would not boot")
        return 1
    print("clean: schema + migration history + neutral settings only")
    return 0


if __name__ == "__main__":
    sys.exit(build())
