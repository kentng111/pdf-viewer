"""配置後の注釈を、注釈ツールウィンドウの色・太さ・線の種類・透明度で編集できる。"""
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
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer.annots import AnnotSpec
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
doc.new_page(width=595, height=842)
doc.save(A)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
w.open_file(A)
app.processEvents()
tab = w.current_tab()
v = tab.view
w.settings.set("tool", "hand")
k = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(100, 100, 200, 160), color=(1, 0, 0), width=1.5))
tab._after_annot(k)
v.select_annot_key(k, 0, scroll=False)
app.processEvents()
check("選択でコントロールが注釈の値に合う", w.width_box.currentData() == 1.5)

i = w.width_box.findData(5.0)
w.width_box.setCurrentIndex(i)
w._set_width()
check("太さを変更", tab.doc.annots[k].width == 5.0)
check("次に描く太さは変えない", float(w.settings.get("annot_width")) != 5.0)

w.dash_box.setCurrentIndex(2)
w._set_dash()
check("線の種類を変更", tab.doc.annots[k].dash == w.dash_box.currentData() and tab.doc.annots[k].dash != 0)

w._set_annot_color((0.1, 0.3, 0.9))
check("色を変更", tuple(tab.doc.annots[k].color) == (0.1, 0.3, 0.9))

w.opacity_box.setCurrentIndex(w.opacity_box.findData(40))
w._set_opacity()
check("透明度を変更", tab.doc.annots[k].opacity < 1)

tab.doc.undo()
check("元に戻せる", tab.doc.annots[k].opacity == 1)
print(f"\n{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
