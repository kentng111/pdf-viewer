"""テーマ色（設定で変更）・ライトのときメニュー等が白・タイトルバーの色。"""
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QColorDialog, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.settings_dialog import SettingsDialog

res = []
def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
theme.setup_style(app)
s = Settings()
s.set("theme", "light")
win = MainWindow(s)
hl = lambda: app.palette().color(QPalette.ColorRole.Highlight).name()

check("既定のテーマ色は #52db2c", hl() == "#52db2c")
check("ライトでは メニュー・ツールバー・下のバー が白", "QMenuBar, QToolBar, QStatusBar { background: #ffffff; }" in theme.full_stylesheet())
_orig = theme.is_dark
theme.is_dark = lambda: True            # offscreen ではダークに切り替わらないので差し替え
check("ダークでは白にしない", "#ffffff" not in theme.full_stylesheet())
check("ダークのタイトルバーはテーマ色より暗い", theme.titlebar_color().lightness() < QColor("#52db2c").lightness())
theme.is_dark = _orig

# 設定画面でテーマ色を変える
dlg = SettingsDialog(s, win)
check("設定画面の初期値は今のテーマ色", dlg.accent.name() == "#52db2c")
dlg._set_accent("#3b82f6")
dlg.apply()
check("設定に保存される", s.get("accent_color") == "#3b82f6")
win.apply_settings()
check("画面のテーマ色が変わる", hl() == "#3b82f6")
check("濃い色の上の選択文字は白", app.palette().color(QPalette.ColorRole.HighlightedText).name() == "#ffffff")
QColorDialog.getColor = staticmethod(lambda *a, **k: QColor("#ec4899"))
dlg._pick_accent()
check("好きな色を選べる", dlg.accent.name() == "#ec4899")

# ライト / ダークの配色（スタイル標準の古い灰色 #d4d0c8 を使わない）
check("ライトの背景は白", theme.base_palette(False).color(QPalette.ColorRole.Window).name() == "#ffffff")
check("ダークの背景は暗い", theme.base_palette(True).color(QPalette.ColorRole.Window).lightness() < 60)
check("ダークの文字は明るい", theme.base_palette(True).color(QPalette.ColorRole.WindowText).lightness() > 200)
check("今のアプリの背景は灰色(#d4d0c8)ではない", app.palette().color(QPalette.ColorRole.Window).name() != "#d4d0c8")

# 「適用」ボタン: ウィンドウを開いたまま保存して画面に反映
dlg2 = SettingsDialog(s, win)
got = []
dlg2.applied.connect(lambda: got.append(1))
dlg2._set_accent("#8b5cf6")
dlg2.b_apply.click()
check("適用で applied が出て設定に保存される", got == [1] and s.get("accent_color") == "#8b5cf6")
win.apply_settings()
check("適用で画面のテーマ色も変わる", hl() == "#8b5cf6")

# タイトルバーの色: テーマ色を薄めた色（ライト）
theme.set_accent("#52db2c")
c = theme.titlebar_color()
check("タイトルバーはテーマ色より明るい（ライト）", c.lightness() > QColor("#52db2c").lightness() and c.green() > c.red())
check("不正な色は既定に戻る", (theme.set_accent("zzz"), theme.ACCENT.name())[1] == "#52db2c")
s.set("accent_color", "#52db2c")
s.save()
os._exit(0 if all(res) else 1)
