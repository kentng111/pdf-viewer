"""バージョン情報ダイアログが開けること（ダイアログは差し替え）。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()

from PySide6.QtWidgets import QApplication, QMessageBox

shown = []
QMessageBox.information = staticmethod(lambda *a, **k: shown.append(a[2]))

from pdfviewer import __version__
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

app = QApplication([])
win = MainWindow(Settings())
win.show_about()
ok = len(shown) == 1 and __version__ in shown[0] and "Qt " in shown[0] and "PyMuPDF" in shown[0]
print("OK" if ok else "NG", "about:", shown)
sys.stdout.flush()
os._exit(0)
