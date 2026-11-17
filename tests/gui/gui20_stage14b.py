"""第14段階 B: 設定画面（タブ・新しい項目）と、それが画面に効くこと。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("information", "warning", "question", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))

from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.settings_dialog import SettingsDialog
from pdfviewer.viewer import PageView

res = []
def check(name, cond):
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
win = MainWindow(Settings())
pdf = os.path.join(d, "t.pdf")
doc = fitz.open()
for _ in range(2):
    doc.new_page()
doc.save(pdf); doc.close()

dlg = SettingsDialog(win.settings, win)
check("B3 タブ5つ", dlg.tabs.count() == 5)
check("B2 印刷の拡大縮小は無い", not hasattr(dlg, "scaling"))
dlg.autosave.setValue(30)
dlg.author.setText("テスト太郎")
dlg.backup.setChecked(False)
dlg.l_rtl.setChecked(True)
dlg.l_facing.setChecked(True)
dlg.zoom.setCurrentIndex(dlg.zoom.findData("fit_content"))
dlg.g_size.buttons()[1].setChecked(True)     # 大
dlg.apply()
win.apply_settings()
check("B1 自動保存の間隔がタイマーに効く", win._autosave_timer.interval() == 30000)
win.open_file(pdf)
tab = win.current_tab()
win.resize(900, 700); win.show(); app.processEvents()
check("B1 作成者名", tab.annot_author == "テスト太郎")
check("B1 バックアップ設定", tab.make_backup is False)
check("B1 既定の並べ方", tab.view.layout_options()["rtl"] is True and tab.view.layout_options()["facing"] is True)
check("B4 余白を除いて幅に合わせる", tab.view.fit_mode() == PageView.FIT_CONTENT)
check("B6 注釈ツールバーのアイコンの大きさ", win.annot_toolbar.iconSize() == win.toolbar.iconSize()
      and win.toolbar.iconSize().width() > 16)

# 保存で .bak ができない
tab.doc.rotate_pages([0], 90) if hasattr(tab.doc, "rotate_pages") else None
tab.save()
check("B1 .bak を作らない", not os.path.exists(pdf + ".bak"))

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0)
