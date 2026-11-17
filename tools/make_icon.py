r"""アプリのアイコン（assets\app.ico）を作り直す: .venv\Scripts\python tools\make_icon.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtGui import QGuiApplication  # noqa: E402

from pdfviewer import theme  # noqa: E402

if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "app.ico")
    theme.save_ico(out)
    theme._draw_icon(256).save(out.replace(".ico", ".png"))
    print("wrote", out)
