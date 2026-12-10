"""Prepare the room-card art: 384px JPEGs next to the neon source renders."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

HERE = Path(__file__).resolve().parent
VIBE = HERE.parent / "vibe_images"
OUT = HERE / "assets" / "images"

JOBS = {
    "roomcard_ps.jpg": "roomcard-controller-neon_1793852518312_95999c63.png",
    "roomcard_pc.jpg": "roomcard-pc-neon_1793853053926_b738bd78.png",
    "roomcard_billiards.jpg": "roomcard-billiards-neon_1793853081249_7f33144e.png",
}

OUT.mkdir(parents=True, exist_ok=True)
for stale in OUT.glob("_probe_*"):
    stale.unlink()
for name, source in JOBS.items():
    image = QImage(str(VIBE / source))
    if image.isNull():
        raise SystemExit(f"missing render: {source}")
    scaled = image.scaled(384, 384, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                          Qt.TransformationMode.SmoothTransformation)
    target = OUT / name
    scaled.save(str(target), "JPG", 88)
    print(f"{name}: {scaled.width()}x{scaled.height()} {target.stat().st_size} bytes")
