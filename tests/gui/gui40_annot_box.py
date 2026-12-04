"""選択枠とつまみが図形の線の中心にある（Illustrator と同じ）・角をドラッグした分だけ枠が動く。
画像を残したいときは引数に保存先の PNG を渡す。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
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
P = os.path.join(d, "a.pdf")
doc = fitz.open()
doc.new_page(width=595, height=842)
doc.save(P)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
w.open_file(P)
app.processEvents()
tab = w.current_tab()
v = tab.view
L = Qt.MouseButton.LeftButton
NO = Qt.KeyboardModifier.NoModifier


def mouse(kind, pos):
    g = QPointF(v.viewport().mapToGlobal(pos.toPoint()))
    if kind == "press":
        e = QMouseEvent(QEvent.Type.MouseButtonPress, pos, g, L, L, NO)
    elif kind == "move":
        e = QMouseEvent(QEvent.Type.MouseMove, pos, g, Qt.MouseButton.NoButton, L, NO)
    else:
        e = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, g, L, Qt.MouseButton.NoButton, NO)
    QApplication.sendEvent(v.viewport(), e)
    app.processEvents()


kr = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(100, 100, 250, 200), width=12.0, color=(0.9, 0.1, 0.1)))
ki = tab.doc.add_annot(AnnotSpec("ink", 0, 0, rect=(300, 100, 450, 200),
                                 points=(((300.0, 200.0), (370.0, 100.0), (450.0, 180.0)),), width=12.0,
                                 color=(0.1, 0.3, 0.9)))
tab._after_annot(kr)
w.set_tool("hand") if hasattr(w, "set_tool") else None
app.processEvents()
s = v._scale


def sel(k):
    v.select_annot_key(k, 0, scroll=False)
    app.processEvents()
    return v.selected_annot()


a = sel(kr)
cs = v._corner_points(a)
tl = v._page_rect_to_doc(0, fitz.Rect(105, 105, 245, 195))     # MuPDF: 外枠 = 指定±1、線の中心 = 外枠から太さの半分内側.translated(v._ox(), v._oy()).topLeft()
check("四角: 左上のつまみは線の中心（外枠から太さの半分内側）", abs(cs[0].x() - tl.x()) + abs(cs[0].y() - tl.y()) < 1.5)

# 右下の角を 40px 右下へ → 枠も 40px（ページでは 40/scale）広がる
before = fitz.Rect(a["box"])
start = QPointF(cs[3])
tgt = QPointF(start.x() + 40, start.y() + 40)
mouse("press", start)
mouse("move", QPointF(start.x() + 20, start.y() + 20))
mouse("move", tgt)
mouse("release", tgt)
nb = sel(kr)["box"]
dx = (nb.x1 - before.x1) * v._scale
check(f"四角: 角を動かした分だけ枠が広がる（{dx:.1f}px）", abs(dx - 40) < 2 and abs(nb.x0 - before.x0) < 0.6)

a = sel(ki)
cs = v._corner_points(a)
tl = v._page_rect_to_doc(0, fitz.Rect(300, 100, 450, 200)).translated(v._ox(), v._oy()).topLeft()
check("ペン: 左上のつまみは点の範囲の角", abs(cs[0].x() - tl.x()) + abs(cs[0].y() - tl.y()) < 1.5)
before = fitz.Rect(a["box"])
start = QPointF(cs[3])
mouse("press", start)
mouse("move", QPointF(start.x() + 1, start.y() + 1))
mouse("move", QPointF(start.x() + 2, start.y() + 2))
mouse("release", QPointF(start.x() + 2, start.y() + 2))
nb = sel(ki)["box"]
check("ペン: 少し動かしても線の太さの分ずれない", abs((nb.x1 - before.x1) * v._scale - 2) < 1.5
      and abs(nb.x0 - before.x0) < 0.6)

if len(sys.argv) > 1:
    sel(kr)
    v.viewport().grab().save(sys.argv[1])

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
