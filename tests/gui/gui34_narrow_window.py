"""ウィンドウを狭くできること（Windows の画面分割で幅を自由に変えられるように）。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))

from pdfviewer.elided import ElidedLabel
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

LIMIT = 600     # これより狭くできれば、画面の 4 分の 1 程度まで縮められる

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
p = os.path.join(d, "a.pdf")
doc = fitz.open()
for i in range(3):
    doc.new_page(width=595, height=842)
doc.save(p)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
app.processEvents()


def narrow_ok(tag):
    m = w.minimumSizeHint().width()
    check(f"{tag}: 最小幅 {m} px < {LIMIT}", m < LIMIT)
    w.resize(LIMIT, 700)
    app.processEvents()
    check(f"{tag}: 実際に {LIMIT} px まで縮む", w.width() <= LIMIT)
    w.resize(1200, 900)
    app.processEvents()


narrow_ok("ホーム")
w.open_file(p)
app.processEvents()
narrow_ok("PDF を開いた状態")
t = w.all_tabs()[0]
t.set_split(True)
app.processEvents()
narrow_ok("分割表示")
t.set_split(False)
app.processEvents()
w.open_collect_tab()
app.processEvents()
narrow_ok("ページ集め")

lab = ElidedLabel("とても長い説明文" * 10)
lab.show()
lab.resize(80, 20)
app.processEvents()
check("省略ラベル: 最小幅 0", lab.minimumSizeHint().width() == 0)
check("省略ラベル: 省略時は全文をツールチップに", lab.toolTip() == lab.text())
lab.resize(2000, 20)
app.processEvents()
check("省略ラベル: 収まるときはツールチップなし", lab.toolTip() == "")

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
