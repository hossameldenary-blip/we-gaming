import json
import marshal
import os

from PyInstaller.archive.readers import ZlibArchiveReader

PYZ = r"D:\WeGaming 4\reference\PYZ-oct15.pyz"
OUT = r"D:\WE-Gaming-Setup\patch\probe"

pyz = ZlibArchiveReader(PYZ)
theme = pyz.extract("hossgaming.theme")

strings = [c for c in theme.co_consts if isinstance(c, str)]
strings.sort(key=len, reverse=True)
stylesheet = strings[0]
light = strings[1]
print("dark len", len(stylesheet), "light len", len(light))

pkg = pyz.extract("hossgaming")
print("pkg consts", [c for c in pkg.co_consts if isinstance(c, str)])

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "qss_dark.txt"), "w", encoding="utf-8") as fp:
    fp.write(stylesheet)
with open(os.path.join(OUT, "qss_light.txt"), "w", encoding="utf-8") as fp:
    fp.write(light)
print("top-level names:", theme.co_names)
