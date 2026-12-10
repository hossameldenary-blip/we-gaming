import sqlite3
import sys

path = r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db"
con = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True)

probes = [
    ("select distinct status from sales", "sales.status"),
    ("select distinct source from sales", "sales.source"),
    ("select distinct payment_method from sales", "sales.payment_method"),
    ("select distinct status from sessions", "sessions.status"),
    ("select distinct booking_type from sessions", "sessions.booking_type"),
    ("select distinct collected, status from sessions", "sessions.collected"),
    ("select distinct status from shifts", "shifts.status"),
    ("select distinct kind from cash_movements", "cash_movements.kind"),
    ("select distinct category, maintenance, is_active, is_archived from devices", "devices.flags"),
    ("select distinct role from users", "users.role"),
    ("select created_at from sales order by id desc limit 3", "sales.created_at sample"),
    ("select started_at, resumed_at, accumulated_seconds from sessions order by id desc limit 3",
     "sessions times sample"),
    ("select opened_at, closed_at from shifts order by id desc limit 2", "shifts times sample"),
    ("select name, category, quantity, selling_price, track_stock, is_active from products", "products"),
    ("select id, name, category, hourly_rate, maintenance, is_active, is_archived from devices", "devices"),
    ("select display_name, role, is_active from users", "users"),
]

for sql, label in probes:
    print(f"--- {label}")
    for row in con.execute(sql):
        print("   ", row)
