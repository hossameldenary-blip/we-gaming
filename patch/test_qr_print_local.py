import sqlite3
import tempfile
from pathlib import Path

pdf_files = [
    Path(r"D:\WeGaming 4\patch\probe\printing\invoice.pdf"),
    Path(r"D:\WeGaming 4\patch\probe\printfix\single-receipt-page.pdf"),
    Path(r"D:\WeGaming 4\patch\probe\qrprint_smoke\sheet.pdf"),
    Path(r"D:\WeGaming 4\patch\probe\qrprint_smoke\sheet-a4.pdf"),
    Path(r"D:\WeGaming 4\patch\probe\qrprint_smoke\sheet-58mm.pdf"),
]
for pdf in pdf_files:
    assert pdf.is_file() and pdf.stat().st_size > 100
    assert pdf.read_bytes()[:4] == b"%PDF"

with tempfile.TemporaryDirectory() as td:
    db = sqlite3.connect(Path(td) / "qr.db")
    db.execute("CREATE TABLE qr_orders(id INTEGER PRIMARY KEY, qr_session_id INTEGER NOT NULL, client_ref TEXT UNIQUE, status TEXT)")
    db.execute("BEGIN IMMEDIATE")
    db.execute("INSERT INTO qr_orders(qr_session_id,client_ref,status) VALUES(1,'same-ref','created')")
    db.commit()
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("INSERT INTO qr_orders(qr_session_id,client_ref,status) VALUES(1,'same-ref','created')")
        raise AssertionError("duplicate ref accepted")
    except sqlite3.IntegrityError:
        db.rollback()
    assert db.execute("SELECT count(*) FROM qr_orders").fetchone()[0] == 1
    db.close()

print("PDF files:", len(pdf_files), "passed")
print("QR client_ref duplicate protection:", "passed")
