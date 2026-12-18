"""保存していないファイルを開き直しても、開いている内容（編集中）が優先されること。

- 同じウィンドウ: 開き直しても読み込み直さず、そのタブを出すだけ（大文字小文字が違うパスでも）
- 別のウィンドウ（別の起動）: 起動時の振り分けで、そのファイルを開いているウィンドウへ渡す
  （今のデスクトップのウィンドウで保存前の内容を新しく開かない）
本物の PDF1 と混ざらないよう、待ち受けの名前をテスト用に差し替えて、別プロセスから送る。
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
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print(("OK " if cond else "NG ") + name, flush=True)


def pump(n=20):
    for _ in range(n):
        app.processEvents()


TAG = f"pdf1-test42-{os.getpid()}"
si._server_name = lambda pid=None: TAG + (f"-{pid}" if pid else "")
app = QApplication.instance() or QApplication(sys.argv)

tmp = tempfile.mkdtemp()
pdf = os.path.join(tmp, "a.pdf")
other = os.path.join(tmp, "b.pdf")
for p in (pdf, other):
    d = fitz.open()
    for _ in range(3):
        d.new_page(width=300, height=400)
    d.save(p)
    d.close()

win = MainWindow(Settings())
win.resize(1000, 700)
win.show()
win.open_files([pdf])
pump()
tab = win.current_tab()
tab.doc.delete([0])               # 保存していない編集
tab.doc.rotate([0], 90)
check("編集して未保存", tab.doc.is_modified and tab.doc.page_count == 2)

# ---------------------------------------------------------------- 同じウィンドウで開き直す
n_tabs = len(win.all_tabs())
win.open_file(pdf)
pump()
check("開き直してもタブは増えない", len(win.all_tabs()) == n_tabs)
check("開き直しても編集が残る（読み込み直さない）",
      win.current_tab() is tab and tab.doc.page_count == 2 and tab.doc.is_modified)
check("知らせを出す", "すでに開いています" in win.statusBar().currentMessage())
win.open_file(pdf.upper())
pump()
check("大文字小文字が違うパスでも同じタブ", len(win.all_tabs()) == n_tabs and win.current_tab() is tab)
check("問い合わせ用: 開いているか", win.has_open_file(pdf) and not win.has_open_file(other))

# ---------------------------------------------------------------- 別の起動から開き直す
got = []
server = si.InstanceServer(app, primary=True)
server.filesReceived.connect(lambda f: got.append(f))
server.has_file = win.has_open_file

CHILD = r"""
import sys
sys.path.insert(0, {root!r})
from PySide6.QtCore import QCoreApplication
app = QCoreApplication([])
from pdfviewer import single_instance as si, vdesktop
tag, every, here = {tag!r}, {every!r}, {here!r}
si._server_name = lambda pid=None: tag + (f"-{{pid}}" if pid else "")
vdesktop.app_window_pids = lambda current_only=True: here if current_only else every
files = {files!r}
r = si.route_files(files)
print(r, files)
"""


def route(every, here, files):
    code = CHILD.format(root=ROOT, tag=TAG, every=every, here=here, files=files)
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    end = time.time() + 20
    while p.poll() is None and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    out = p.communicate()[0].strip()
    pump(30)
    return out


me = os.getpid()
# 開いているウィンドウは別のデスクトップ（今のデスクトップにはない）
r = route([me], [], [pdf])
check(f"開いているウィンドウへ渡す（別のデスクトップでも） ({r})", r.startswith("sent") and got == [[pdf]])
pump()
check("渡されても編集が残る", tab.doc.page_count == 2 and tab.doc.is_modified and len(win.all_tabs()) == n_tabs)
got.clear()
r = route([me], [], [other])
check(f"開いていないファイルは、これまでどおり新しいウィンドウ ({r})", r.startswith("new_window") and got == [])
got.clear()
r = route([me], [], [pdf, other])
check(f"混ざっているとき: 開いている分だけ渡し、残りはこの起動で開く ({r})",
      r.startswith("new_window") and got == [[pdf]] and repr([other]) in r)
got.clear()
r = route([999999, me], [], [pdf])
check(f"つながらないウィンドウは飛ばす ({r})", r.startswith("sent") and got == [[pdf]])

print(f"{sum(res)}/{len(res)}", flush=True)
os._exit(0 if all(res) else 1)
