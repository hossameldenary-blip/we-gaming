import sqlite3
import sys

path = sys.argv[1] if len(sys.argv) > 1 else r"D:\WeGaming 4\WE-Gaming\data\hossgaming.db"
uri = "file:" + path.replace("\\", "/") + "?mode=ro"
con = sqlite3.connect(uri, uri=True)

for name, sql in con.execute(
    "select name, sql from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
):
    count = con.execute(f'select count(*) from "{name}"').fetchone()[0]
    cols = [c[1] + (":" + c[2] if c[2] else "") + ("*NotNull" if c[3] else "")
            for c in con.execute(f'pragma table_info("{name}")')]
    print(f"== {name}  rows={count}")
    print("   " + " | ".join(cols))

print("\n-- indexes/views/triggers --")
for kind, name, tbl in con.execute(
    "select type, name, tbl_name from sqlite_master "
    "where type in ('index','view','trigger') and name not like 'sqlite_%' order by type, name"
):
    print(f"   {kind:8} {name} on {tbl}")
