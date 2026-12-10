import sys

from PySide6.QtGui import QGuiApplication

app = QGuiApplication(sys.argv)
out = sys.argv[1]
screen = app.primaryScreen()
pix = screen.grabWindow(0)
ok = pix.save(out, "PNG")
print("captured", out, pix.width(), pix.height(), ok)
