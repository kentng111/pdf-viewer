"""注釈編集（注釈ツールバー）の表示 / 非表示ボタン: 初期はオフ、ツールバーに並ぶ、押すと切り替わる、保存済みの設定の移行。"""
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import toolbar
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []
def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
win = MainWindow(Settings())
win.show()
app.processEvents()
check("初期は注釈ツールバーが非表示", not win.annot_toolbar.isVisible() and not win.a_annot_toolbar.isChecked())
check("registry にある", "annot_toolbar" in win.tb_registry)
check("初期のツールバーに並ぶ", "annot_toolbar" in toolbar.DEFAULT_ITEMS and win.a_annot_toolbar in win.toolbar.actions())
check("アイコンがある", not win.a_annot_toolbar.icon().isNull())
win.a_annot_toolbar.trigger()
app.processEvents()
check("ボタンを押すと表示される（設定にも保存）", win.annot_toolbar.isVisible() and win.settings.get("annot_toolbar") is True)
win.a_annot_toolbar.trigger()
app.processEvents()
check("もう一度押すと非表示", not win.annot_toolbar.isVisible() and win.settings.get("annot_toolbar") is False)

# 保存済みの設定: 注釈ツールバーが表示のまま・ツールバーにボタンなし → 一度だけ移行
d2 = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d2
s = Settings()
s.set("annot_toolbar", True)
s.set("toolbar_items", ["open", "tool_area", "find"])
s.set("tb_cover_added", True)
s.set("tb_theme_added", True)      # テーマ切り替えの移行は済み、として注釈の分だけ見る
s.save()
w2 = MainWindow(Settings())
check("保存済みの設定も一度だけオフにする", w2.settings.get("annot_toolbar") is False)
check("保存済みのツールバーの、手のツール群の後ろに足す", w2.settings.get("toolbar_items") == ["open", "tool_area", "annot_toolbar", "find"])
w2.settings.set("annot_toolbar", True)
w2.settings.save()
w3 = MainWindow(Settings())
check("2回目以降は勝手にオフにしない", w3.settings.get("annot_toolbar") is True)
os._exit(0 if all(res) else 1)
