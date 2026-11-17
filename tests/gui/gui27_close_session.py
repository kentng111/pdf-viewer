"""終了時の確認: はい = タブを記憶せず終了 / いいえ = タブを記憶して終了 / キャンセル = 終了しない。"""
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    res.append(bool(cond))
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
paths = []
for i in range(2):
    doc = fitz.open()
    doc.new_page()
    p = os.path.join(d, f"t{i}.pdf")
    doc.save(p)
    paths.append(p)

app = QApplication([])


def run(label):
    w = MainWindow(Settings())
    w.show()
    w.open_files(paths)
    app.processEvents()

    def press():
        for b in app.activeModalWidget().buttons():
            if b.text() == label:
                b.click()
                return
    QTimer.singleShot(200, press)
    w.close()
    app.processEvents()
    return w


w = run("はい")
check("はい: 終了し、タブは記憶しない", not w.isVisible() and w.settings.get("session")["files"] == [])
w = run("いいえ")
check("いいえ: 終了し、タブを記憶する", not w.isVisible() and len(w.settings.get("session")["files"]) == 2)
w = run("キャンセル")
check("キャンセル: 終了しない", w.isVisible())
os._exit(0 if all(res) else 1)
