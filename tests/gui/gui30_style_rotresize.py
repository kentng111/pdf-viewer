"""回した注釈の大きさ変更・線の種類・矢印の大きさ・透明度・蛍光ペンの色。"""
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
from pdfviewer.main_window import HIGHLIGHTER_SWATCHES, MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
for _ in range(2):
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


def spec(k):
    return tab.doc.annots[k]


# ---- 回した注釈の大きさ変更（回す前の枠の向きのまま）
k = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(100, 100, 200, 160), color=(1, 0, 0)))
tab.doc.rotate_annot(k, 30)
tab._after_annot(k)
v.select_annot_key(k, 0, scroll=False)
a = v.selected_annot()
check("回した四角は枠の四隅を持つ", a["corners"] is not None and len(a["corners"]) == 4)
cs = v._corner_points(a)
check("回した四角にも大きさ変更のつまみが出る", len(cs) == 4)
# 右下の角を、枠の横の向きに 50pt だけ広げる
th = math.radians(30)
u = (math.cos(th), math.sin(th))
tgt = QPointF(cs[3].x() + 50 * v._scale * u[0], cs[3].y() + 50 * v._scale * u[1])
mouse("press", cs[3])
mouse("move", QPointF((cs[3].x() + tgt.x()) / 2, (cs[3].y() + tgt.y()) / 2))
mouse("move", tgt)
mouse("release", tgt)
s2 = spec(k)
check("角度はそのまま", abs(s2.angle - 30) < 1e-9)
check("幅だけ約 150 に広がる", abs((s2.rect[2] - s2.rect[0]) - 150) < 2.5 and abs((s2.rect[3] - s2.rect[1]) - 60) < 2.5)
# 左上の角を動かす → 反対側（右下）の角は動かない
c_before = s2.corners()
v.select_annot_key(k, 0, scroll=False)
cs = v._corner_points(v.selected_annot())
tgt = QPointF(cs[0].x() + 10 * v._scale * u[0], cs[0].y() + 10 * v._scale * u[1])
mouse("press", cs[0])
mouse("move", tgt)
mouse("release", tgt)
c_after = spec(k).corners()
check("反対側の角は動かない", abs(c_after[3][0] - c_before[3][0]) < 0.5 and abs(c_after[3][1] - c_before[3][1]) < 0.5)
check("つかんだ角の側が縮む", (spec(k).rect[2] - spec(k).rect[0]) < 145)
tab.doc.undo()
check("元に戻せる", abs(spec(k).corners()[3][0] - c_before[3][0]) < 0.5 and (spec(k).rect[2] - spec(k).rect[0]) > 145)

# ペンも回した向きのまま大きさを変えられる
k_ink = tab.doc.add_annot(AnnotSpec("ink", 0, 0, rect=(300, 300, 400, 340), points=(((300, 300), (400, 340)),), color=(0, 0, 0)))
tab.doc.rotate_annot(k_ink, 90)
check("回したペンも角度を持つ", abs(spec(k_ink).angle - 90) < 1e-9)
check("ペンの点は回す前のまま", spec(k_ink).points[0][0] == (300, 300))
pg = tab.doc.sources[0].doc[0]
r_ink = [x.rect for x in pg.annots()][-1]
check("回したペンの見た目は縦長", r_ink.height > r_ink.width)
c0 = spec(k_ink).corners()
check("回したペンの resize_rotated", tab.doc.resize_rotated(k_ink, c0[0], (c0[3][0] + 20, c0[3][1] + 20)))
check("ペンの枠が変わる", spec(k_ink).rect != (300, 300, 400, 340))

# ---- 線の種類
k_d = tab.doc.add_annot(AnnotSpec("rect", 0, 0, rect=(50, 400, 150, 440), color=(0, 0, 1), width=2, dash=1))
pg1 = tab.doc.sources[0].doc[0]
xr = [x for x in pg1.annots()][-1].xref
check("破線が PDF の境界線の指定に入る", "/D [" in pg1.parent.xref_object(xr))
check("線の種類の一覧は5つ以上", len(AN.DASH_STYLES) >= 5)
check("update_annot で線の種類を変えられる", tab.doc.update_annot(k_d, dash=3) and spec(k_d).dash == 3)
check("線の種類は四角・円・線・矢印・ペンで使える",
      all(x in AN.STYLED_KINDS for x in ("rect", "circle", "line", "arrow", "ink")))
k_s = tab.doc.add_annot(AnnotSpec("stamp", 0, 0, rect=(10, 10, 60, 40)))
tab.doc.update_annot(k_s, dash=2)
check("スタンプには線の種類を付けない", spec(k_s).dash == 0)


# ---- 矢印の大きさ
def head_extent(h):
    kk = tab.doc.add_annot(AnnotSpec("arrow", 0, 0, rect=(50, 500, 250, 500), points=((50, 500), (250, 500)),
                                     color=(0, 0, 1), width=2, le_end=fitz.PDF_ANNOT_LE_CLOSED_ARROW, head=h))
    pgx = tab.doc.sources[0].doc[0]
    r = [x for x in pgx.annots() if x.type[1] == "Line"][-1].rect
    return r.height, kk


h1, k1 = head_extent(1.0)
h2, k2 = head_extent(2.0)
check("矢印の先が大きいと注釈の高さが大きい", h2 > h1 * 1.6)
check("update_annot で矢印の大きさを変えられる", tab.doc.update_annot(k1, head=3.0) and spec(k1).head == 3.0)
pgx = tab.doc.sources[0].doc[0]
hs = sorted(x.rect.height for x in pgx.annots() if x.type[1] == "Line")
check("変えると大きくなる", hs[-1] > h2 * 1.2)

# ---- 透明度
k_o = tab.doc.add_annot(AnnotSpec("ink", 0, 0, rect=(300, 500, 400, 520), points=(((300, 500), (400, 520)),),
                                  color=(1, 0.9, 0), width=12, opacity=0.4))
pgo = tab.doc.sources[0].doc[0]
ao = [x for x in pgo.annots() if x.type[1] == "Ink"][-1]
check("透明度が注釈に入る", abs(ao.opacity - 0.4) < 0.01)
del ao
check("透明度を後から変えられる", tab.doc.update_annot(k_o, opacity=0.7) and abs(spec(k_o).opacity - 0.7) < 1e-9)

# ---- 画面: 蛍光ペンの色・透明度・線の種類・矢印の大きさ（描く前の設定）
check("蛍光ペンの色が用意されている", len(HIGHLIGHTER_SWATCHES) >= 3 and all(op < 1 for _n, _c, op in HIGHLIGHTER_SWATCHES))
w._set_pref("tool", "ink")
w._set_annot_color(HIGHLIGHTER_SWATCHES[0][1], HIGHLIGHTER_SWATCHES[0][2])
check("蛍光ペンの色を選ぶと透明度も設定される", abs(float(w.settings.get("annot_opacity")) - 0.4) < 1e-9)
w.dash_box.setCurrentIndex(1)
w._set_dash()
check("線の種類の設定", w.settings.get("annot_dash") == 1)
w.head_box.setCurrentIndex(w.head_box.findData(2.0))
w._set_head()
check("矢印の大きさの設定", abs(float(w.settings.get("annot_head")) - 2.0) < 1e-9)
tab = w.current_tab()
v = tab.view
check("描く図形の設定に反映", w._draw_extras("arrow") == {"opacity": 0.4, "dash": 1, "head": 2.0}
      and "head" not in w._draw_extras("rect"))
tab._on_annot_requested("ink", 1, [(100.0, 100.0), (200.0, 130.0), (300.0, 100.0)])
new = [s for kk, s in tab.doc.annots.items() if kk.startswith("n") and s.index == 1]
check("描いたペンに 透明度・線の種類 が付く", len(new) == 1 and abs(new[0].opacity - 0.4) < 1e-9 and new[0].dash == 1)
tab._on_annot_requested("arrow", 1, [(100.0, 300.0), (300.0, 300.0)])
ar = [s for kk, s in tab.doc.annots.items() if kk.startswith("n") and s.index == 1 and s.kind == "arrow"]
check("描いた矢印に大きさが付く", len(ar) == 1 and ar[0].head == 2.0)
tab._on_annot_requested("highlight", 1, [(50.0, 50.0, 120.0, 65.0)])
hl = [s for kk, s in tab.doc.annots.items() if kk.startswith("n") and s.index == 1 and s.kind == "highlight"]
check("ハイライトには影響しない", hl and hl[0].opacity == 0.5 and hl[0].dash == 0)

# 選んだ注釈に反映（手のひらツール）
w._set_pref("tool", "hand")
tab = w.current_tab()
v = tab.view
tab._after_annot(k_o)
v.select_annot_key(k_d, 0, scroll=False)
check("四角が選ばれている", v.selected_annot() is not None and v.selected_annot()["key"] == k_d)
w.dash_box.setCurrentIndex(2)
w._set_dash()
check("選んだ四角の線の種類が変わる", spec(k_d).dash == 2)
w.opacity_box.setCurrentIndex(w.opacity_box.findData(60))
w._set_opacity()
check("選んだ四角の透明度が変わる", abs(spec(k_d).opacity - 0.4) < 1e-9)
w._set_annot_color(HIGHLIGHTER_SWATCHES[1][1], HIGHLIGHTER_SWATCHES[1][2])
check("選んだ注釈に蛍光色（色と透明度）", tuple(spec(k_d).color) == HIGHLIGHTER_SWATCHES[1][1]
      and abs(spec(k_d).opacity - 0.4) < 1e-9)

# 編集ダイアログ
from pdfviewer.annot_panel import AnnotEditDialog
info = {"label": "矢印", "kind": "arrow", "color": (0, 0, 1), "content": "", "le": (0, 4)}
dlg = AnnotEditDialog(info, 2.0, 0.7, None, dash=1, head=1.5)
vals = dlg.values()
check("ダイアログ: 透明度は 30% と表示（不透明度 0.7）", dlg.opacity.value() == 30 and abs(vals["opacity"] - 0.7) < 1e-9)
check("ダイアログ: 線の種類・矢印の大きさ", vals["dash"] == 1 and abs(vals["head"] - 1.5) < 1e-9)
dlg.dash_box.setCurrentIndex(3)
dlg.head_spin.setValue(250)
dlg.opacity.setValue(50)
vals = dlg.values()
check("ダイアログ: 変更が値に出る", vals["dash"] == 3 and abs(vals["head"] - 2.5) < 1e-9 and abs(vals["opacity"] - 0.5) < 1e-9)
dlg2 = AnnotEditDialog({"label": "スタンプ", "kind": "stamp", "color": (0, 0, 0), "content": ""}, None, 1.0, None)
check("ダイアログ: スタンプには線の種類が出ない", dlg2.dash_box is None and dlg2.values()["dash"] is None)

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
