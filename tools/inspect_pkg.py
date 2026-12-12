import pathlib, sys, zipfile
p = pathlib.Path("WE-Gaming/_internal/hossgaming")
print("path", p, p.exists())
print("root", sorted(p.iterdir()))
print("py files", sorted(p.rglob("*.py"))[:50])
print("pyz", sorted(p.rglob("*.pyz"))[:50])
print("any archive", sorted(p.rglob("*.*[zp][yz]"))[:50])
import sys
print("frozen", getattr(sys, "frozen", False) or False, "MEIPASS", getattr(sys, "_MEIPASS", False))
import zipfile
for arc in p.rglob("*.pyz"):
    print("archive", arc)
    try:
        with zipfile.ZipFile(arc) as z:
            names = sorted(z.namelist())[:200]
            print("names", names[:200])
            for n in names[:60]:
                info = z.getinfo(n)
                print(n, info.file_size, info.compress_size, info.date_time, info.external_attr)
    except Exception as e:
        print("error", e)
    break
