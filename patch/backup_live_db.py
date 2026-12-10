import datetime
import os
import sqlite3

src = os.path.expandvars(r"%LOCALAPPDATA%\HossGaming\data\hossgaming.db")
stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
dst = rf"D:\WE-Gaming-Setup\patch\live-db-before-patch-test-{stamp}.db"

source = sqlite3.connect(src)
target = sqlite3.connect(dst)
source.backup(target)
rows = target.execute("select count(*) from devices").fetchone()[0]
target.close()
source.close()
print(dst, os.path.getsize(dst), "devices:", rows)
