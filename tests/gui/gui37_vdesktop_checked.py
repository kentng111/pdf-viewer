"""仮想デスクトップごとの振り分け（route_files）と、ツールバーの「押されている」表示。

振り分けは本物の PDF1 と混ざらないよう、待ち受けの名前をテスト用に差し替えて、別プロセスから送る。
"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import single_instance as si
from pdfviewer import theme, vdesktop
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print(("OK " if cond else "NG ") + name, flush=True)


TAG = f"pdf1-test-{os.getpid()}"


def test_name(pid=None):
    return TAG + (f"-{pid}" if pid else "")


si._server_name = test_name
app = QApplication.instance() or QApplication(sys.argv)

# ---------------------------------------------------------------- 仮想デスクトップを調べる
if sys.platform == "win32":
    import ctypes
    fg = ctypes.windll.user32.GetForegroundWindow()
    on = vdesktop.is_on_current_desktop(fg)
    check(f"手前のウィンドウは今のデスクトップにある ({on})", on in (True, None))
    check("目印のない窓は数えない", isinstance(vdesktop.app_window_pids(True), list))

# ---------------------------------------------------------------- 振り分け
got = []
server = si.InstanceServer(app, primary=True)
server.filesReceived.connect(lambda f: got.append(f))

CHILD = r"""
import sys
sys.path.insert(0, {root!r})
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from pdfviewer import single_instance as si, vdesktop
tag, pids = {tag!r}, {pids!r}
si._server_name = lambda pid=None: tag + (f"-{{pid}}" if pid else "")
vdesktop.app_window_pids = lambda current_only=True: pids
print(si.route_files({files!r}))
"""


def route(pids, files, tag=TAG):
    code = CHILD.format(root=ROOT, tag=tag, pids=pids, files=files)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    end = time.time() + 20
    while p.poll() is None and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    out = p.communicate()[0].strip()
    for _ in range(30):
        app.processEvents()
        time.sleep(0.01)
    return out


r = route([os.getpid()], ["C:\\a.pdf"])
check(f"今のデスクトップにあるウィンドウへ渡す ({r})", r == "sent" and got == [["C:\\a.pdf"]])
got.clear()
r = route([999999, os.getpid()], ["C:\\b.pdf"])
check(f"つながらないものは飛ばして次へ ({r})", r == "sent" and got == [["C:\\b.pdf"]])
got.clear()
r = route([], ["C:\\c.pdf"])
check(f"別のデスクトップにしかない → 新しいウィンドウ ({r})", r == "new_window")
check("確認だけの接続ではファイルを開かない", got == [])
r = route([], ["C:\\d.pdf"], tag=TAG + "-none")
check(f"起動していない → 最初のウィンドウ ({r})", r == "primary")
r = route(None, [], tag=TAG + "-none")
check(f"調べられないとき・起動していない → 最初のウィンドウ ({r})", r == "primary")
got.clear()
r = route(None, [])
check(f"調べられないとき → これまでどおり最初のウィンドウへ ({r})", r == "sent" and got == [[]])

# ---------------------------------------------------------------- 押されている表示
css = theme.full_stylesheet()
check("チェック状態のボタンの見た目がある", "QToolButton:checked" in css)

tmp = tempfile.mkdtemp()
pdf = os.path.join(tmp, "a.pdf")
d = fitz.open()
for _ in range(3):
    d.new_page(width=300, height=400)
d.save(pdf)
d.close()

win = MainWindow(Settings())
win.resize(1200, 800)
win.show()
win.open_files([pdf])
for _ in range(20):
    app.processEvents()
tab = win.current_tab()
v = tab.active_view

v.fit_width()
app.processEvents()
win._sync_zoom_checks()
check("幅に合わせる → そのボタンが押された表示",
      win.a_fit_width.isChecked() and not win.a_fit_page.isChecked() and not win.a_actual.isChecked())
win.a_fit_page.trigger()
for _ in range(5):
    app.processEvents()
time.sleep(0.05)
for _ in range(5):
    app.processEvents()
check("ページ全体 → そのボタンだけ押された表示",
      win.a_fit_page.isChecked() and not win.a_fit_width.isChecked())
win.a_fit_page.trigger()          # もう一度押しても外れない
for _ in range(5):
    app.processEvents()
time.sleep(0.05)
for _ in range(5):
    app.processEvents()
check("同じボタンをもう一度押しても押された表示のまま", win.a_fit_page.isChecked())
win.a_actual.trigger()
for _ in range(5):
    app.processEvents()
time.sleep(0.05)
for _ in range(5):
    app.processEvents()
check("実寸 → そのボタンが押された表示", win.a_actual.isChecked() and not win.a_fit_page.isChecked())
v.zoom_by(1.25)
app.processEvents()
win._sync_zoom_checks()
check("自由な倍率 → どれも押されていない",
      not (win.a_actual.isChecked() or win.a_fit_page.isChecked() or win.a_fit_width.isChecked()))

# 手のひらツール（チェック状態）のボタンの背景にテーマ色が入っている
win.tool_actions["hand"].setChecked(True)
win.rebuild_toolbar()
for _ in range(5):
    app.processEvents()
btn_on = win.toolbar.widgetForAction(win.tool_actions["hand"])
btn_off = win.toolbar.widgetForAction(win.tool_actions["text"])
img_on, img_off = btn_on.grab().toImage(), btn_off.grab().toImage()
out = os.environ.get("GUI37_SHOT")
if out:
    win.toolbar.grab().save(out)


def corner(img):
    c = img.pixelColor(3, img.height() // 2)
    return c.red(), c.green(), c.blue()


a, b = corner(img_on), corner(img_off)
acc = theme.ACCENT
tinted = abs(a[1] - b[1]) + abs(a[0] - b[0]) + abs(a[2] - b[2]) > 20
check(f"押されているボタンは背景の色が違う (on={a} off={b} accent={acc.name()})", tinted)

# ---------------------------------------------------------------- 太さ・大きさの一覧: 上へ回す・↑ で大きく
from PySide6.QtCore import QPoint, QPointF, Qt as _Qt
from PySide6.QtGui import QKeyEvent, QWheelEvent
from PySide6.QtCore import QEvent

boxes = {"太さ": win.width_box, "矢印": win.head_box, "透明度": win.opacity_box,
         "レーザーの時間": win.laser_time_box, "文字サイズ": win.text_ctl.size_box}


def value(box):
    return float(box.itemData(box.currentIndex()))


for name, box in boxes.items():
    data = [float(box.itemData(i)) for i in range(box.count())]
    check(f"{name}: 一覧は大きい順", data == sorted(data, reverse=True))
    box.setCurrentIndex(box.count() // 2)
    before = value(box)
    for dy in (120, -120, -120):
        ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, dy),
                         _Qt.MouseButton.NoButton, _Qt.KeyboardModifier.NoModifier,
                         _Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(box, ev)
        if dy > 0:
            up = value(box)
    down = value(box)
    check(f"{name}: 上へ回すと大きく・下へ回すと小さく ({before} → {up} → {down})", up > before > down)
    box.setCurrentIndex(box.count() // 2)
    before = value(box)
    QApplication.sendEvent(box, QKeyEvent(QEvent.Type.KeyPress, _Qt.Key.Key_Up, _Qt.KeyboardModifier.NoModifier))
    check(f"{name}: ↑キーで大きく", value(box) > before)

win.text_ctl.set_values({"fontsize": 13})
check("一覧にない文字サイズ（13）でも、近い項目から動く",
      win.text_ctl.size_box.currentText() == "13" and value(win.text_ctl.size_box) in (12.0, 14.0))

print(f"{sum(res)}/{len(res)}", flush=True)
os._exit(0 if all(res) else 1)
