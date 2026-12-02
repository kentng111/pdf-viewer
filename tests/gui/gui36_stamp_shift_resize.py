"""Shift を押しながら角をドラッグすると縦横比を保つ・スタンプの正円と文字の大きさ・保存したスタンプの見た目。"""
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

from pdfviewer import stamps
from pdfviewer.annots import AnnotSpec
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.stamp_dialog import StampDialog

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
L = Qt.MouseButton.LeftButton
NO = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def mouse(kind, pos, mods=NO):
    g = QPointF(v.viewport().mapToGlobal(pos.toPoint()))
    if kind == "press":
        e = QMouseEvent(QEvent.Type.MouseButtonPress, pos, g, L, L, mods)
    elif kind == "move":
        e = QMouseEvent(QEvent.Type.MouseMove, pos, g, Qt.MouseButton.NoButton, L, mods)
    else:
        e = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, g, L, Qt.MouseButton.NoButton, mods)
    QApplication.sendEvent(v.viewport(), e)
    app.processEvents()


def ratio(k):
    r = tab.doc.annots[k].rect
    return (r[2] - r[0]) / (r[3] - r[1])


def drag_corner(k, dx, dy, mods):
    v.select_annot_key(k, 0, scroll=False)
    cs = v._corner_points(v.selected_annot())
    start = QPointF(cs[3])
    tgt = QPointF(start.x() + dx, start.y() + dy)
    mouse("press", start)
    mouse("move", QPointF(start.x() + dx / 2, start.y() + dy / 2), mods)
    mouse("move", tgt, mods)
    mouse("release", tgt, mods)


png, r0 = stamps.preset_stamp("approved")
k = tab.doc.add_annot(AnnotSpec("stamp", 0, 0, rect=(100, 100, 100 + 60 * r0, 160), image=png))
tab._after_annot(k)
before = ratio(k)
drag_corner(k, 120, 10, SHIFT)
check("Shift: スタンプの縦横比が変わらない", abs(ratio(k) - before) < 0.03)
check("Shift: スタンプが大きくなる", tab.doc.annots[k].rect[2] - tab.doc.annots[k].rect[0] > 60 * r0 + 20)
drag_corner(k, 120, 0, NO)
check("Shift なし: 縦横比が変わる（今まで通り）", abs(ratio(k) - before) > 0.1)

k2 = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(100, 300, 200, 350), color=(1, 0, 0)))
tab._after_annot(k2)
drag_corner(k2, 10, 80, SHIFT)
check("Shift: 四角も 2:1 のまま", abs(ratio(k2) - 2.0) < 0.05)

k3 = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(300, 300, 400, 350), color=(0, 0, 1)))
tab.doc.rotate_annot(k3, 30)
tab._after_annot(k3)
drag_corner(k3, 60, 60, SHIFT)
check("Shift: 回した四角も 2:1 のまま", abs(ratio(k3) - 2.0) < 0.05 and abs(tab.doc.annots[k3].angle - 30) < 1e-6)

# 保存したファイルのスタンプが「描く命令」を持つ
out = os.path.join(d, "out.pdf")
tab.doc.save(out)
with fitz.open(out) as dd:
    st = [a for a in dd[0].annots() if a.type[0] == fitz.PDF_ANNOT_STAMP]
    check("保存したスタンプの見た目がほかのビューア向けの形", st and dd.xref_get_key(st[0].xref, "AP/N")[0] == "xref")

# スタンプの作成ダイアログ: 正円・文字の大きさ
dlg = StampDialog([dict(stamps.options(), name="t")])
check("枠の形に正円がある", dlg.shape.findData("circle") >= 0)
dlg.shape.setCurrentIndex(dlg.shape.findData("circle"))
dlg.size.setValue(150)
dlg.date_size.setValue(80)
cur = dlg.current()
check("ダイアログ: 正円・文字の大きさが設定に入る", cur["shape"] == "circle" and cur["size"] == 150 and cur["date_size"] == 80)
check("ダイアログ: 保存される一覧にも入る", dlg.stamps_list[0]["size"] == 150)
_png, rr = stamps.make(cur)
check("正円のスタンプは正方形の画像", abs(rr - 1.0) < 0.01)
dlg.date.setCurrentIndex(dlg.date.findData("none"))
check("日付なしなら日付の大きさは選べない", not dlg.date_size.isEnabled())
dlg.close()

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
