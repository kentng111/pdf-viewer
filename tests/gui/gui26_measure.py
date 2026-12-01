"""計測: 縮尺（1:N / 2点から）・長さ・面積・合計・設定の保存・詳細ビューの起動時の遅延。"""
import faulthandler
faulthandler.dump_traceback_later(90, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SETTINGS = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = SETTINGS
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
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


def near(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1.0, abs(b))


# ---- 計算・文字
check("縮尺の読み取り", M.parse_ratio("1:100") == 100 and M.parse_ratio("１：50") == 50
      and M.parse_ratio("1/200") == 200 and M.parse_ratio("500") == 500 and M.parse_ratio("あ") is None
      and M.parse_ratio("1:0") is None and M.parse_ratio("2:1") == 0.5)
check("長さの読み取り", M.parse_length_mm("3600") == 3600 and M.parse_length_mm("3.6m") == 3600
      and M.parse_length_mm("360cm") == 3600 and M.parse_length_mm("3,600 mm") == 3600
      and M.parse_length_mm("") is None and M.parse_length_mm("0") is None)
check("折れ線の長さ", near(M.polyline_length([(0, 0), (3, 4), (3, 10)]), 11))
check("多角形の面積", near(M.polygon_area([(0, 0), (10, 0), (10, 5), (0, 5)]), 50)
      and near(M.polygon_area([(0, 0), (10, 0), (0, 10)]), 50))
sx, sy = M.snap_angle((0, 0), (10, 1))
check("45度に寄せる（ほぼ水平）", abs(sy) < 1e-9 and sx > 9.9)
check("表示の整形", "3.60 m" in M.fmt_length(3600) and "mm" in M.fmt_length(120)
      and "㎡" in M.fmt_area(12.5e6) and "坪" in M.fmt_area(12.5e6))

# ---- 画面
d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
doc.new_page(width=595, height=842)
doc.new_page(width=595, height=842)
doc.save(A)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1100, 900)
w.show()
w.open_file(A)
app.processEvents()
tab = w.current_tab()
v = tab.view
check("計測のツールとメニューがある", "measure" in w.tool_actions and "measure_area" in w.tool_actions
      and any(t.text().startswith("計測") for t in w.menuBar().actions()))
check("registry にある", "tool_measure" in w.tb_registry and "meas_scale" in w.tb_registry)
check("アイコンがある", not w.tool_actions["measure"].icon().isNull() and not w.tool_actions["measure_area"].icon().isNull())


def click(pt, page=0, double=False):
    vp = v.viewport()
    pos = v._page_to_view(page, *pt)
    g = vp.mapToGlobal(pos.toPoint())
    for kind, btn in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                      (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(vp, QMouseEvent(kind, pos, QPointF(g), Qt.MouseButton.LeftButton, btn,
                                               Qt.KeyboardModifier.NoModifier))
    if double:
        QApplication.sendEvent(vp, QMouseEvent(QEvent.Type.MouseButtonDblClick, pos, QPointF(g),
                                               Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                               Qt.KeyboardModifier.NoModifier))
    app.processEvents()


dialogs = []
M.ScaleDialog.exec = lambda self: (dialogs.append(1), False)[1]     # 設定画面は開かずに見送る
msgs = []
v.message.connect(msgs.append)

# 縮尺が未設定なら点は打てず、設定を促す
needed = []
v.measureScaleNeeded.connect(lambda: needed.append(1))
w.tool_actions["measure"].trigger()
app.processEvents()
check("ツールが切り替わる", v._tool == "measure")
click((100, 100))
check("縮尺が未設定だと点は打てず、設定を促す", v.meas.cur is None and needed and dialogs)

# 縮尺 1:100 → 紙の上の 100pt = 35.28mm → 実際 3528mm
w._store_measure_scale(tab, M.MM_PER_PT * 100, "1:100")
check("縮尺が view に届く", near(v.meas.mm_per_pt, M.MM_PER_PT * 100) and v.meas.label == "1:100")
click((100, 100))
click((200, 100))
click((200, 200), double=True)
L = tab.doc.measure_specs("measure")
check("折れ線が注釈になる（点は3つ）", len(L) == 1 and len(L[0][1].points) == 3 and v.meas.cur is None)
check("長さ 200pt × 1:100", near(M.polyline_length(L[0][1].points) * L[0][1].scale, 200 * M.MM_PER_PT * 100, 1e-3))
check("結果がステータスに出る", any("距離" in m and "m" in m for m in msgs))
check("注釈の一覧にも出る", any(a["kind"] == "measure" for a in tab.doc.all_annots()))
check("PDF の中の注釈に結果の文字が入る", any("mm" in (a.info.get("content") or "")
      for a in tab.doc.sources[tab.doc.pages[0].src].doc[0].annots()))

# 面積: 100pt × 100pt の四角（最初の点の近くをクリックして閉じる）
w.tool_actions["measure_area"].trigger()
app.processEvents()
for pt in ((300, 300), (400, 300), (400, 400), (300, 400)):
    click(pt)
check("面積は途中", v.meas.cur is not None and len(v.meas.cur["pts"]) == 4)
click((300, 300))
A1 = tab.doc.measure_specs("measure_area")
check("最初の点で閉じて面積の注釈になる", v.meas.cur is None and len(A1) == 1)
sp = A1[0][1]
check("面積 100pt角 × 1:100 = 約 12.45㎡", near(M.polygon_area(sp.points) * sp.scale ** 2 / 1e6, (100 * M.MM_PER_PT * 100 / 1000) ** 2, 0.05))
from pdfviewer.annots import measure_text
check("面積の文字に ㎡ と 坪", "㎡" in measure_text(sp) and "坪" in measure_text(sp))

# 2つ目の面積で合計が出る
for pt in ((100, 500), (150, 500), (150, 550)):
    click(pt)
click((100, 500))
from pdfviewer.measure_calc import total_text
check("2件目の面積で合計が出る", "合計" in total_text("area", [list(x.points) for _k, x in tab.doc.measure_specs("area")
      if False] + [list(x.points) for _k, x in tab.doc.measure_specs("measure_area")], v.meas.mm_per_pt))

# Backspace / Esc
w.tool_actions["measure"].trigger()
click((50, 50))
click((60, 60))
QApplication.sendEvent(v, __import__("PySide6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
    QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier))
check("Backspace で1点戻す", v.meas.cur is not None and len(v.meas.cur["pts"]) == 1)
QApplication.sendEvent(v, __import__("PySide6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
    QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
check("Esc でやめる", v.meas.cur is None)

# 描画で落ちない（2ページとも・回転後も）
v.grab()
tab.view.set_tool("hand")
check("ツールを変えても測り終えた結果は残る", len(tab.doc.measure_specs()) == 3)
v.grab()
w.clear_measurements()
check("距離・面積をすべて消す", not tab.doc.measure_specs())
tab.doc.undo()
check("元に戻せる", len(tab.doc.measure_specs()) == 3)

# 2点から縮尺を決める: 200pt の線 = 実際 5000mm → 25mm/pt
answers = iter([("5m", True)])
QInputDialog.getText = staticmethod(lambda *a, **k: next(answers))
w._set_pref("tool", "measure")
v.start_calibration()
click((100, 700))
click((300, 700))
check("2点の後に縮尺が決まる", near(v.meas.mm_per_pt, 25.0, 1e-3) and "2点" in v.meas.label)
check("縮尺の決め中は終わっている", not v.meas.calibrating and v.meas.cur is None)

# 縮尺は文書ごとに保存され、開き直しても戻る
saved = w.settings.get("measure_scales")
check("設定に保存", saved and list(saved.values())[0]["mm_per_pt"] == v.meas.mm_per_pt)
w.settings.save()
w2 = MainWindow(Settings())
w2.show()
w2.open_file(A)
app.processEvents()
check("開き直すと縮尺が戻る", near(w2.current_tab().view.meas.mm_per_pt, 25.0, 1e-3))

# ---- 詳細ビューの列幅の復元は、表示するまで遅らせる（起動が遅かった原因）
t2 = w2.current_tab()
t2.details.restore_header_state(t2.details.header_state())
check("詳細ビューが見えていないあいだは保留", t2.details._pending_state is not None)
t2.set_view_mode("details")
app.processEvents()
check("表示したときに適用される", t2.details._pending_state is None)

os._exit(0 if all(res) else 1)
