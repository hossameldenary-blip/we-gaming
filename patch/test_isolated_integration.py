import hashlib
import sqlite3
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DB = Path(r"C:\Users\Lemo Store\.copilot\session-state\2f5fbca5-8d58-49d6-9146-9ec497716473\files\WE-Gaming-audit-test-20261209-104234\data\hossgaming.db")


def cents(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


conn = sqlite3.connect(DB)
conn.execute("PRAGMA foreign_keys=ON")
assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

conn.execute("BEGIN IMMEDIATE")
device = conn.execute("SELECT id,hourly_rate FROM devices WHERE is_archived=0 ORDER BY id LIMIT 1").fetchone()
assert device is not None
cur = conn.execute(
    "INSERT INTO products(name,purchase_price,selling_price,quantity,category,track_stock,is_active,purchase_unit,units_per_purchase,sale_unit,min_quantity) "
    "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
    ("AUDIT-TEST-PRODUCT", 0.05, 0.10, 10, "Audit", 1, 1, "piece", 1.0, "piece", 0),
)
product_id = cur.lastrowid
conn.execute(
    "UPDATE products SET quantity=quantity-1 WHERE id=?",
    (product_id,),
)
new_stock = conn.execute("SELECT quantity FROM products WHERE id=?", (product_id,)).fetchone()[0]
assert new_stock == 9

sale_total = cents(Decimal("0.10"))
cur = conn.execute(
    "INSERT INTO sales(created_at,total,paid_amount,change_amount,source,payment_method,table_id,session_id,invoice_no,status,cost_total,shift_id) "
    "VALUES(datetime('now'),?,?,?,?,?,?,?,?,?,?,?)",
    (float(sale_total), float(sale_total), 0.0, "test", "cash", None, None, "AUDIT-TEST-INVOICE", "completed", 0.05, None),
)
sale_id = cur.lastrowid
conn.execute(
    "INSERT INTO sale_items(sale_id,product_id,product_name,quantity,unit_price,line_total,item_type,cost_price) "
    "VALUES(?,?,?,?,?,?,?,?)",
    (sale_id, product_id, "AUDIT-TEST-PRODUCT", 1, 0.10, float(sale_total), "product", 0.05),
)

cur = conn.execute(
    "INSERT INTO sessions(device_id,hourly_rate,started_at,resumed_at,accumulated_seconds,ended_at,status,charge,included_in_sale_id,shift_id,collected,booking_type,duration_seconds,customer_name,fixed_charge,device_name_snapshot,player_count) "
    "VALUES(?,?,datetime('now','-1 hour'),NULL,3600,datetime('now'),'ended',?,NULL,NULL,1,'hourly',3600,'AUDIT-TEST-CUSTOMER',0,?,1)",
    (device[0], device[1], float(cents(Decimal(str(device[1])))), "AUDIT-TEST-DEVICE"),
)
conn.commit()

session_count = conn.execute("SELECT count(*) FROM sessions WHERE customer_name='AUDIT-TEST-CUSTOMER'").fetchone()[0]
sale_count = conn.execute("SELECT count(*) FROM sales WHERE invoice_no='AUDIT-TEST-INVOICE'").fetchone()[0]
stock = conn.execute("SELECT quantity FROM products WHERE id=?", (product_id,)).fetchone()[0]
assert session_count == 1
assert sale_count == 1
assert stock == 9
assert conn.execute("PRAGMA foreign_key_check").fetchall() == []

print("isolated integration: passed")
print("session_count=", session_count)
print("sale_count=", sale_count)
print("stock_after_sale=", stock)
conn.close()
