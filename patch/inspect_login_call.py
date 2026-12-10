import dis
import marshal

from PyInstaller.archive.readers import CArchiveReader

reader = CArchiveReader(r"D:\WE-Gaming-Setup\app\WE-Gaming\WE-Gaming.exe")
main_co = marshal.loads(reader.extract("main"))
fn = next(k for k in main_co.co_consts if hasattr(k, "co_code") and k.co_name == "main")
text = dis.text_in_main = None
import io
buf = io.StringIO()
dis.dis(fn, file=buf)
lines = buf.getvalue().splitlines()
start = next(i for i, l in enumerate(lines) if "LoginDialog" in l) - 6
end = next(i for i, l in enumerate(lines) if "WelcomeDialog" in l) + 8
print("\n".join(lines[start:end]))
