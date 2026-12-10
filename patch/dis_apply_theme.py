import dis
import io

from PyInstaller.archive.readers import ZlibArchiveReader

pyz = ZlibArchiveReader(r"D:\WeGaming 4\reference\PYZ-oct15.pyz")
theme = pyz.extract("hossgaming.theme")
fn = next(k for k in theme.co_consts if hasattr(k, "co_code") and k.co_name == "apply_theme")
buf = io.StringIO()
dis.dis(fn, file=buf)
print(buf.getvalue())
