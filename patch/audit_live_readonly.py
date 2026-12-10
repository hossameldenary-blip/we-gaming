import json
import sqlite3

path = r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db"
conn = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

queries = {
    "sales_orphans": "SELECT s.id,s.session_id,s.shift_id FROM sales s LEFT JOIN shifts h ON h.id=s.shift_id WHERE s.shift_id IS NOT NULL AND h.id IS NULL",
    "sale_items_orphans": "SELECT i.id,i.sale_id FROM sale_items i LEFT JOIN sales s ON s.id=i.sale_id WHERE s.id IS NULL",
    "open_sessions_duplicate_devices": "SELECT device_id,count(*) n FROM sessions WHERE status <> 'ended' GROUP BY device_id HAVING n>1",
    "negative_stock": "SELECT id,name,quantity FROM products WHERE quantity<0",
    "ended_missing_charge": "SELECT id,charge,status FROM sessions WHERE status='ended' AND (charge IS NULL OR charge<0)",
    "cash_orphans": "SELECT m.id,m.shift_id FROM cash_movements m LEFT JOIN shifts h ON h.id=m.shift_id WHERE h.id IS NULL",
    "duplicate_sale_invoice": "SELECT invoice_no,count(*) n FROM sales WHERE invoice_no IS NOT NULL GROUP BY invoice_no HAVING n>1",
}
result = {}
for name, sql in queries.items():
    result[name] = [dict(row) for row in conn.execute(sql)]
result["integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
result["foreign_keys"] = [dict(zip(("table","rowid","parent","fkid"), row)) for row in conn.execute("PRAGMA foreign_key_check")]
print(json.dumps(result, ensure_ascii=False, indent=2))
