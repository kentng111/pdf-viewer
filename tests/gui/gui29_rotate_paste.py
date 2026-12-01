"""注釈の回転（つまみ・Shift で15°）と、コピーして別ページの同じ位置へ貼り付け。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import math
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

from pdfviewer import annots as AN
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
for _ in range(3):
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
NO, SHIFT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier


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


def rotate_by_handle(angle_deg, mods=NO):
    """選択中の注釈の回すつまみをつかんで、中心から見て angle_deg だけ回った位置まで動かす。"""
    c, h = v._rotate_geom(v.selected_annot())
    r = math.hypot(h.x() - c.x(), h.y() - c.y())
    a0 = math.atan2(h.y() - c.y(), h.x() - c.x())
    a1 = a0 + math.radians(angle_deg)
    mouse("press", h)
    mouse("move", QPointF(c.x() + r * math.cos((a0 + a1) / 2), c.y() + r * math.sin((a0 + a1) / 2)), mods)
    mouse("move", QPointF(c.x() + r * math.cos(a1), c.y() + r * math.sin(a1)), mods)
    mouse("release", QPointF(c.x() + r * math.cos(a1), c.y() + r * math.sin(a1)), mods)


def spec(key):
    return tab.doc.annots[key]


# ---- モデル: 回転
k_rect = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(100, 100, 200, 160), color=(1, 0, 0)))
check("回す前は角度 0", spec(k_rect).angle == 0)
check("四角を30°回す", tab.doc.rotate_annot(k_rect, 30))
check("角度が記録される", abs(spec(k_rect).angle - 30) < 1e-9)
check("枠の中心は動かない", spec(k_rect).rect == (100, 100, 200, 160))
page = tab.doc.sources[0].doc[0]
types = [a.type[1] for a in page.annots()]
check("回した四角は多角形の注釈になる", "Polygon" in types)
r = [a.rect for a in page.annots()][0]

check("回した形の外枠は元より広い", r.width > 105)
tab.doc.undo()
check("元に戻せる", spec(k_rect).angle == 0)

k_line = tab.doc.add_annot(AnnotSpec("line", 0, 0, rect=(100, 300, 200, 300), points=((100, 300), (200, 300)), color=(0, 0, 1)))
check("線を90°回す", tab.doc.rotate_annot(k_line, 90))
p0, p1 = spec(k_line).points
check("線の中心まわりに回る", abs(p0[0] - 150) < 1e-6 and abs(p1[0] - 150) < 1e-6 and abs(abs(p1[1] - p0[1]) - 100) < 1e-6)
check("回せない注釈は False", not tab.doc.rotate_annot("x0:0:1", 15))
k_hl = tab.doc.add_annot(AnnotSpec("highlight", 0, 0, rect=(10, 10, 50, 20), points=((10, 10, 50, 20),)))
check("ハイライトは回せない", not tab.doc.rotate_annot(k_hl, 15))

# スタンプ
import io
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QColor, QImage
img = QImage(80, 40, QImage.Format.Format_ARGB32)
img.fill(QColor(0, 160, 0))
ba = QByteArray()
buf = QBuffer(ba)
buf.open(QIODevice.OpenModeFlag.WriteOnly)
img.save(buf, "PNG")
k_st = tab.doc.add_annot(AnnotSpec("stamp", 0, 0, rect=(300, 300, 380, 340), image=bytes(ba)))
check("スタンプを90°回す", tab.doc.rotate_annot(k_st, 90))
pg0 = tab.doc.sources[0].doc[0]
st = [a for a in pg0.annots() if a.type[1] == "Stamp"]
check("回したスタンプは縦長になる", st and st[0].rect.height > st[0].rect.width)
del st

# ---- 画面: つまみで回す
tab.doc.delete_annot(k_hl)
tab.doc.delete_annot(k_st)
tab.doc.delete_annot(k_line)
tab._after_annot()
v.select_annot_key(k_rect, 0, scroll=False)
a = v.selected_annot()
check("四角は回せる注釈として選ばれる", a is not None and a["rotatable"])
check("回す前は四隅のつまみあり", len(v._corner_points(a)) == 4)
rotate_by_handle(40, SHIFT)
check("Shift でつまみを回すと15°刻み", abs(spec(k_rect).angle % 15) < 1e-6 or abs(spec(k_rect).angle % 15 - 15) < 1e-6)
check("Shift: 約40°回すと 45°（0→45）", abs(spec(k_rect).angle - 45) < 1e-6)
check("回したあとも選択されたまま", v.selected_annot() is not None and v.selected_annot()["key"] == k_rect)
check("回した四角にも大きさ変更のつまみが出る（回した向きの枠）", len(v._corner_points(v.selected_annot())) == 4)
rotate_by_handle(-17)
a2 = spec(k_rect).angle
check("Shiftなしは自由な角度", abs(a2 - 28) < 1.5 and abs(a2 % 15) > 0.5)

# 線: Shift で線そのものの向きが 15° ずつ
k_l2 = tab.doc.add_annot(AnnotSpec("line", 0, 0, rect=(100, 500, 300, 540), points=((100, 500), (300, 540)), color=(0, 0, 1)))
tab._after_annot(k_l2)
v.select_annot_key(k_l2, 0, scroll=False)
rotate_by_handle(3, SHIFT)      # 線は約 11.3° → 3° 足して 14.3° → 15°
q0, q1 = spec(k_l2).points
check("Shift: 線の向きが15°", abs(math.degrees(math.atan2(q1[1] - q0[1], q1[0] - q0[0])) - 15) < 0.5)

# ---- コピーして別ページの同じ位置へ貼り付け
v.select_annot_key(k_rect, 0, scroll=False)
w.a_copy.trigger()
check("注釈をコピーできる", len(AN.CLIP["specs"]) == 1)
src_spec = spec(k_rect)
v.go_to_page(1) if hasattr(v, "go_to_page") else v.navigate_to(1)
app.processEvents()
check("2ページ目を見ている", v.current_page() == 1)
n_before = len([1 for k, s in tab.doc.annots.items() if k.startswith("n")])
w.a_paste_annot.trigger()
new = [(k, s) for k, s in tab.doc.annots.items() if k.startswith("n") and s.index == 1]
check("別ページに貼り付いた", len(new) == 1)
ns = new[0][1]
check("同じ位置・同じ角度", ns.rect == src_spec.rect and ns.angle == src_spec.angle and ns.kind == "rect")
check("2ページ目の PDF に注釈ができた", len(list(tab.doc.sources[0].doc[1].annots())) == 1)
check("貼ったものが選択される", v.selected_annot() is not None and v.selected_annot()["key"] == new[0][0])
# もう一度 3 ページ目へ
v.navigate_to(2)
app.processEvents()
w.a_paste_annot.trigger()
check("3ページ目にも同じ位置", any(s.index == 2 and s.rect == src_spec.rect for k, s in tab.doc.annots.items()
                                   if k.startswith("n") and s is not None))
# 同じページに貼ると少しずれる
v.navigate_to(0)
app.processEvents()
w.a_paste_annot.trigger()
same = [s for k, s in tab.doc.annots.items() if k.startswith("n") and s.index == 0 and s.kind == "rect"
        and s.rect != src_spec.rect]
check("同じページに貼ると少しずれて貼られる", len(same) == 1 and abs(same[0].rect[0] - src_spec.rect[0] - 12) < 1e-6)
tab.doc.undo()
check("貼り付けを元に戻せる", not [1 for k, s in tab.doc.annots.items()
                                  if k.startswith("n") and s.index == 0 and s.kind == "rect" and s.rect != src_spec.rect])

# 元からある注釈はコピーできない
check("コピーの中身は追加した注釈のスペック", AN.CLIP["specs"][0].kind == "rect")

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
