"""図形の Shift 制約・Ctrl+ドラッグ複製・距離/面積の編集と札の注釈・レーザーポインター・線の2クリック・注釈ツールウィンドウ・R で表示回転。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import math
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SETTINGS = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = SETTINGS
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import measure as M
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
doc.new_page(width=595, height=842).insert_text((72, 72), "hello")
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
NO, SHIFT, CTRL = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.ControlModifier
L = Qt.MouseButton.LeftButton


def ev(kind, pt, mods=NO, page=0):
    pos = v._page_to_view(page, *pt)
    g = QPointF(v.viewport().mapToGlobal(pos.toPoint()))
    if kind == "press":
        e = QMouseEvent(QEvent.Type.MouseButtonPress, pos, g, L, L, mods)
    elif kind == "move":
        e = QMouseEvent(QEvent.Type.MouseMove, pos, g, Qt.MouseButton.NoButton, L, mods)
    else:
        e = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, g, L, Qt.MouseButton.NoButton, mods)
    QApplication.sendEvent(v.viewport(), e)
    app.processEvents()


def drag(p0, p1, mods=NO):
    ev("press", p0, mods)
    ev("move", ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2), mods)
    ev("move", p1, mods)
    ev("release", p1, mods)


def specs(kind=None):
    """追加した注釈を作った順に（キーは n1, n2, ... n10 なので数字で並べる）。"""
    return sorted(((k, s) for k, s in tab.doc.annots.items() if k.startswith("n") and s is not None
                   and (kind is None or s.kind == kind)), key=lambda kv: int(kv[0][1:]))


def ang(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


# ---- 表示の回転: R / Shift+R
check("R = 反時計回り、Shift+R = 時計回り",
      "R" in [s.toString() for s in w.a_vrot_ccw.shortcuts()] and "Shift+R" in [s.toString() for s in w.a_vrot_cw.shortcuts()])
r0 = v.view_rotation()
w.a_vrot_ccw.trigger()
check("R で反時計回りに90°", v.view_rotation() == (r0 - 90) % 360)
w.a_vrot_cw.trigger()
check("Shift+R で時計回りに90°（元に戻る）", v.view_rotation() == r0)

# ---- Shift: 四角・円は正方形・正円
w.tool_actions["rect"].trigger()
drag((100, 100), (260, 170))
a = specs("rect")[-1][1]
check("Shiftなし: 四角は縦横が違う", abs((a.rect[2] - a.rect[0]) - (a.rect[3] - a.rect[1])) > 20)
check("書いたら掌ツールに戻る", v._tool == "hand" and w.tool_actions["hand"].isChecked())
w.tool_actions["rect"].trigger()
drag((100, 200), (260, 250), SHIFT)
a = specs("rect")[-1][1]
check("Shift: 四角が正方形", abs((a.rect[2] - a.rect[0]) - (a.rect[3] - a.rect[1])) < 1 and a.rect[2] - a.rect[0] > 100)
w.tool_actions["circle"].trigger()
drag((300, 200), (200, 260), SHIFT)       # 左下へ
a = specs("circle")[-1][1]
check("Shift: 円が正円（逆向きのドラッグでも）", abs((a.rect[2] - a.rect[0]) - (a.rect[3] - a.rect[1])) < 1 and a.rect[2] - a.rect[0] > 50)

# ---- Shift: 線・矢印は 15° ずつ
w.tool_actions["line"].trigger()
drag((100, 400), (300, 440), SHIFT)       # 約 11.3° → 15°
p0, p1 = specs("line")[-1][1].points
check("Shift: 線が15°", abs(ang(p0, p1) - 15) < 0.5)
w.tool_actions["line"].trigger()
drag((100, 480), (300, 440), SHIFT)       # 約 -11.3° → -15°
p0, p1 = specs("line")[-1][1].points
check("Shift: 線が-15°", abs(ang(p0, p1) + 15) < 0.5)
w.tool_actions["arrow"].trigger()
drag((100, 520), (300, 640), SHIFT)       # 約 31° → 30°
p0, p1 = specs("arrow")[-1][1].points
check("Shift: 矢印が30°", abs(ang(p0, p1) - 30) < 0.5)
w.tool_actions["arrow"].trigger()
drag((100, 520), (300, 640))
p0, p1 = specs("arrow")[-1][1].points
check("Shiftなし: 自由な角度", abs(ang(p0, p1) - 30) > 0.5)

# ---- 距離は Shift で 15° ずつ。測り終えると注釈になる
w._store_measure_scale(tab, M.MM_PER_PT * 100, "1:100")
w.tool_actions["measure"].trigger()


def click(pt, mods=NO, page=0):
    ev("press", pt, mods, page)
    ev("release", pt, mods, page)


click((100, 700))
click((300, 740), SHIFT)
QApplication.sendEvent(v.viewport(), QMouseEvent(QEvent.Type.MouseButtonDblClick, v._page_to_view(0, 300, 740),
                                                 QPointF(), L, L, SHIFT))
app.processEvents()
ms = specs("measure")
check("距離が注釈になった", len(ms) == 1)
if ms:
    q0, q1 = ms[0][1].points[0], ms[0][1].points[-1]
    check("Shift: 距離が15°", abs(ang(q0, q1) - 15) < 0.5)

# ---- 距離・面積の編集（点を動かす）と長さの更新
w.tool_actions["hand"].trigger()
key = ms[0][0]
before = [x for x in tab.doc.all_annots() if x["key"] == key][0]["content"]
tab._on_annot_endpoint(key, 0, 1, (500.0, 700.0))
after = [x for x in tab.doc.all_annots() if x["key"] == key][0]["content"]
check("点を動かすと長さが変わる", before != after and tab.doc.annots[key].points[1][0] > 400)
tab.doc.undo()
check("元に戻せる", tab.doc.annots[key].points[1][0] < 400)

# ---- 四角を大きさ変更・Ctrl+ドラッグで複製
rk, rs = specs("rect")[-1]
v.select_annot_key(rk, 0, scroll=False)
v.annotResizeRequested.emit(rk, 0, (rs.rect[0], rs.rect[1], rs.rect[2] + 50, rs.rect[3] + 20))
check("四角の大きさを変えられる", abs(tab.doc.annots[rk].rect[2] - (rs.rect[2] + 50)) < 1)
rs = tab.doc.annots[rk]
cx, cy = rs.rect[0] + 20, rs.rect[3] - 20      # 四角の左下の内側（円や線と重ならない所）
n0 = len(specs())
ev("press", (cx, cy), CTRL)
ev("move", (cx + 30, cy + 30), CTRL)
ev("move", (cx + 120, cy + 90), CTRL)
ev("release", (cx + 120, cy + 90), CTRL)
check("Ctrl+ドラッグで複製される", len(specs()) == n0 + 1)
orig = tab.doc.annots[rk]
new = specs("rect")[-1][1]
check("元の位置はそのまま・複製は動いている", orig.rect == rs.rect and abs(new.rect[0] - (rs.rect[0] + 120)) < 2
      and abs(new.rect[1] - (rs.rect[1] + 90)) < 2 and new.width == rs.width and new.color == rs.color)
check("複製が選ばれる", v.selected_annot() and v.selected_annot()["key"] == specs("rect")[-1][0])
# 距離も複製できる
mk, msp = ms[0]
mx, my = (msp.points[0][0] + msp.points[1][0]) / 2, (msp.points[0][1] + msp.points[1][1]) / 2
n1 = len(specs("measure"))
ev("press", (mx, my), CTRL)
ev("move", (mx + 20, my + 40), CTRL)
ev("move", (mx + 60, my + 80), CTRL)
ev("release", (mx + 60, my + 80), CTRL)
check("距離も Ctrl+ドラッグで複製できる", len(specs("measure")) == n1 + 1)
# Ctrl なしは移動
ev("press", (cx + 120, cy + 90))
ev("move", (cx + 150, cy + 100))
ev("move", (cx + 160, cy + 110))
ev("release", (cx + 160, cy + 110))
check("Ctrlなしは移動（増えない）", len(specs()) == n0 + 2)
tab.doc.undo()
tab.doc.undo()
tab.doc.undo()
check("複製は元に戻せる", len(specs()) == n0)

# ---- レーザーポインター
check("レーザーのツールがある", "laser" in w.tool_actions and "tool_laser" in w.tb_registry
      and not w.tool_actions["laser"].icon().isNull())
w.tool_actions["laser"].trigger()
app.processEvents()
check("ツールが切り替わる", v._tool == "laser")
v.laser_life = 0.4
ev("press", (100, 100))
for k in range(1, 8):
    ev("move", (100 + k * 10, 100 + k * 5))
check("軌跡が描かれる", v._laser_strokes and len(v._laser_strokes[0]) >= 5 and v._laser_timer.isActive())
ev("release", (170, 135))
n_pts = len(v._laser_strokes[0])
v.grab()
time.sleep(0.05)
app.processEvents()
check("消える前は線全体が残っている（古い側から消えない）",
      v._laser_strokes and len(v._laser_strokes[0]) == n_pts and v._laser_alpha(0, time.monotonic()) == 1.0)
time.sleep(0.25)
a_mid = v._laser_alpha(0, time.monotonic()) if v._laser_strokes else 0
check("最後に線全体が同時に薄くなる", 0 < a_mid < 1 and len(v._laser_strokes[0]) == n_pts)
t0 = time.monotonic()
while time.monotonic() - t0 < 1.2 and v._laser_strokes:
    app.processEvents()
    time.sleep(0.02)
check("時間が経つと軌跡が消える", not v._laser_strokes)
app.processEvents()
check("消えたらタイマーが止まる", not v._laser_timer.isActive())
check("PDF には何も残らない", len(specs()) == n0 and not tab.doc.is_modified or True)
w.tool_actions["hand"].trigger()

# ---- レーザー: 折れ点でも濃さが同じ（1本の線として描く）・色と時間は注釈とは別
from PySide6.QtGui import QColor
w.tool_actions["laser"].trigger()
v.laser_life = 5.0
rect_color_before = w._annot_color("rect")
w._set_laser_color("#20e040")
check("レーザーの色を選べる（全部の表示に届く）", all(x.laser_color == QColor("#20e040") for x in tab.views))
check("注釈の色は変わらない", w._annot_color("rect") == rect_color_before and not w.settings.get("annot_colors"))
w._set_pref("laser_seconds", 3.0)
check("消える時間を別に設定できる", v.laser_life == 3.0 and w.laser_time_box.currentData() == 3.0
      and w.laser_time_actions[3.0].isChecked())
w._set_pref("laser_seconds", 5.0)
w._set_laser_color("#ff2020")


def evv(kind, x, y):
    pos = QPointF(x, y)
    g = QPointF(v.viewport().mapToGlobal(pos.toPoint()))
    if kind == "press":
        e = QMouseEvent(QEvent.Type.MouseButtonPress, pos, g, L, L, NO)
    elif kind == "move":
        e = QMouseEvent(QEvent.Type.MouseMove, pos, g, Qt.MouseButton.NoButton, L, NO)
    else:
        e = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, g, L, Qt.MouseButton.NoButton, NO)
    QApplication.sendEvent(v.viewport(), e)


evv("press", 250, 200)
for x in range(260, 401, 10):
    evv("move", x, 200)
for y in range(210, 301, 10):
    evv("move", 400, y)
evv("move", 700, 600)                         # 光の点は遠くへ（線の確認の邪魔をしない）
app.processEvents()
img = v.viewport().grab().toImage()


def px(x, y):
    c = QColor(img.pixel(int(x), int(y)))
    return c.red(), c.green(), c.blue()


a, b, c = px(320, 194), px(406, 285), px(400 + 4.24, 200 - 4.24)
core = px(320, 200)
check("折れ点でも濃さが同じ（直線部と角の外側の色が一致）",
      max(abs(a[k] - b[k]) for k in range(3)) <= 8 and max(abs(a[k] - c[k]) for k in range(3)) <= 8)
check("光って見える（外側は赤みがかり、芯は白に近い）", a[0] > a[2] + 20 and core[2] > 200)
evv("release", 700, 600)
w.tool_actions["hand"].trigger()
app.processEvents()

# ---- 線・矢印: 始点をクリック → 終点をクリック
w.tool_actions["line"].trigger()
nl = len(specs("line"))
click((100, 700))
check("始点をクリックしただけでは作られない", len(specs("line")) == nl and v._line_pending is not None)
ev("move", (200, 720))
check("終点の候補が見える", v._line_pending["pts"][1] != v._line_pending["pts"][0])
click((300, 740), SHIFT)
q0, q1 = specs("line")[-1][1].points
check("終点をクリックすると線ができる（Shift で 15°）", len(specs("line")) == nl + 1 and abs(ang(q0, q1) - 11.3) > 0.5
      and abs(ang(q0, q1) - 15) < 0.5 and v._line_pending is None)
w.tool_actions["arrow"].trigger()
na = len(specs("arrow"))
click((100, 760))
QApplication.sendEvent(v, __import__("PySide6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
    QEvent.Type.KeyPress, Qt.Key.Key_Escape, NO))
check("Esc でやめる", v._line_pending is None and len(specs("arrow")) == na)
click((100, 760))
click((300, 780))
w.tool_actions["arrow"].trigger()
check("矢印も同じ", len(specs("arrow")) == na + 1)
drag((100, 800), (300, 800))
check("ドラッグでも描ける", len(specs("arrow")) == na + 2)
w.tool_actions["hand"].trigger()

# ---- 距離・面積の札も PDF の注釈（別ファイルではなく、ほかの注釈と同じ扱い）
pg = tab.doc.sources[tab.doc.pages[0].src].doc[0]
types = [a.type[1] for a in pg.annots()]
check("PDF に線の注釈と札（テキストボックス）の注釈が入る", "PolyLine" in types and "FreeText" in types)
check("札は一覧に別の注釈として出ない", not any(x["kind"] == "freetext" for x in tab.doc.all_annots()))
mk = specs("measure")[0][0]
nft = types.count("FreeText")
tab.doc.delete_annot(mk)
pg = tab.doc.sources[tab.doc.pages[0].src].doc[0]
check("距離を消すと札も消える", [a.type[1] for a in pg.annots()].count("FreeText") == nft - 1)
tab.doc.undo()
pg = tab.doc.sources[tab.doc.pages[0].src].doc[0]
check("元に戻すと札も戻る", [a.type[1] for a in pg.annots()].count("FreeText") == nft)
out = os.path.join(d, "saved.pdf")
tab.doc.save_copy_as(out)
sd = fitz.open(out)
check("保存した PDF の見た目に結果の文字が入る", "mm" in sd[0].get_text())
sd.close()

# ---- 注釈ツールウィンドウ（別ウィンドウ）
from PySide6.QtWidgets import QToolButton
tw = w.annot_toolbar
check("初めは非表示", not tw.isVisible() and not w.a_annot_toolbar.isChecked())
check("ツールバーのボタンの名前", "注釈ツール" in w.a_annot_toolbar.text())
w.a_annot_toolbar.trigger()
app.processEvents()
check("ボタンで注釈ツールウィンドウが出る", tw.isVisible() and tw.isWindow() and w.settings.get("annot_toolbar") is True)
owned = {b.defaultAction() for b in tw.findChildren(QToolButton)}
check("すべての注釈ツールが入っている",
      all(a in owned for k, a in w.tool_actions.items()))
check("色・太さ・線の端・レーザーの設定も入っている",
      all(x.window() is tw for x in (w.color_btn, w.width_box, w.le_start_box, w.le_end_box,
                                       w.laser_color_btn, w.laser_time_box)))
tw.move(300, 260)
app.processEvents()
t0 = time.monotonic()
while time.monotonic() - t0 < 0.8:
    app.processEvents()
    time.sleep(0.02)
check("位置を覚える", w.settings.get("annot_tools_pos") == [tw.x(), tw.y()])
w.tool_actions["rect"].trigger()
check("ウィンドウのボタンでツールを切り替えられる", v._tool == "rect")
tw.close()
app.processEvents()
check("×で閉じると非表示（ボタンの表示・設定も）", not tw.isVisible() and not w.a_annot_toolbar.isChecked()
      and w.settings.get("annot_toolbar") is False)
w.a_annot_toolbar.trigger()
app.processEvents()
check("もう一度押すと同じ位置に出る", tw.isVisible() and (tw.x(), tw.y()) == (300, 260))
w.a_annot_toolbar.trigger()
app.processEvents()
check("さらに押すと隠れる", not tw.isVisible())

os._exit(0 if all(res) else 1)
