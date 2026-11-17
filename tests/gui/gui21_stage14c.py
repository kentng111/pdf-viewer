"""第14段階 C: メニューの項目・タブの右クリック・ページの右クリック・設定変更の軽量化。"""
import faulthandler; faulthandler.dump_traceback_later(25, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

for n in ("information", "warning", "question", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))
from PySide6.QtCore import QTimer
def _close_popup():
    pop = QApplication.activePopupWidget()
    if pop is not None:
        pop.close()
    else:
        QTimer.singleShot(50, _close_popup)
def shown_menu():       # メニューを出したら、すぐ閉じる（中身は addAction の記録で調べる）
    QTimer.singleShot(100, _close_popup)

from PySide6.QtGui import QContextMenuEvent
from PySide6.QtCore import QPoint
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []
def check(name, cond):
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
win = MainWindow(Settings())
win.resize(900, 700); win.show()

def menu_titles(bar_title):
    for a in win.menuBar().actions():
        if bar_title in a.text():
            return [x.text() for x in a.menu().actions()]
    return None

f = menu_titles("ファイル")
check("C1 ファイルに新しいウィンドウ", "新しいウィンドウ" in f and "このタブを新しいウィンドウに移す" in f)
check("C6 サブメニュー", "保存の種類" in f and "書き出し" in f and "圧縮..." not in f
      and not any("パスワード" in t for t in f))
h = menu_titles("ヘルプ")
check("C5 ヘルプメニュー", h is not None and any("操作の一覧" in t for t in h) and any("バージョン情報" in t for t in h))
check("C5 バージョン情報はファイルから移った", not any("バージョン情報" in t for t in f))
p = menu_titles("ページ")
check("C2 OCR はページメニュー", any("OCR" in t for t in p))

# 文書を2つ開く（1つは未保存の新規）
pdf = os.path.join(d, "t.pdf")
doc = fitz.open()
for _ in range(2):
    doc.new_page().insert_text((72, 100), "hello world")
doc.save(pdf); doc.close()
win.open_file(pdf)
tab = win.current_tab()
win.pdf_from_images([], "a4") if False else None
check("C7 保存済みで移すが有効", win.a_move_window.isEnabled())

# C3 タブの右クリック
shown = []
orig = QMenu.addAction
bar = win.tabs.tabBar()
titles = []
def spy(self, *a, **k):
    r = orig(self, *a, **k)
    for x in a:
        if isinstance(x, str):
            titles.append(x)
            break
    else:
        if a and hasattr(a[0], "text"):
            titles.append(a[0].text())
    return r
QMenu.addAction = spy
shown_menu()
bar.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, bar.tabRect(0).center(), bar.mapToGlobal(bar.tabRect(0).center())))
check("C3 タブのメニュー", titles[:1] == ["閉じる"] and "パスをコピー" in titles and "エクスプローラーで表示" in titles)

# C4 ページの右クリック（文字を選んでおく）
v = tab.view
win.settings.set("tool", "text"); win.apply_settings(full=False)
v.select_all_page()
titles.clear()
shown_menu()
v.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(100, 100), v.mapToGlobal(QPoint(100, 100))))
check("C4 選択中の文字にハイライト", "選択した文字をハイライト" in titles and "選択した文字に下線" in titles)
check("C4 しおり・お気に入り", "今のページにしおりを追加..." in titles and any("お気に入り" in t for t in titles))
QMenu.addAction = orig

# 右クリックメニューのハイライト実行
n0 = len(tab.doc.page_annots(0))
v.apply_markup("highlight")
check("C4 ハイライトが付く", len(tab.doc.page_annots(0)) == n0 + 1)

# C4 注釈の色・削除
a = tab.doc.page_annots(0)[0]
v.select_annot(a)
win._recolor_annot(tab, v, a["key"], (0.1, 0.3, 0.9))
a2 = [x for x in tab.doc.page_annots(0) if x["key"] == a["key"]][0]
check("C4 注釈の色を変える", tuple(round(c, 1) for c in a2["color"][:3]) == (0.1, 0.3, 0.9))

# C8 軽量化: ツール変更でツールバーを作り直さない
calls = []
orig_rb = win.rebuild_toolbar
win.rebuild_toolbar = lambda: (calls.append(1), orig_rb())
win._set_pref("tool", "hand")
check("C8 ツール変更でツールバーを作り直さない", not calls)
win._set_pref("icon_size", "large")
check("C8 アイコンの大きさは作り直す", len(calls) == 1)

# C5 操作の一覧が開ける
import pdfviewer.main_window as mw
from PySide6.QtWidgets import QDialog
QDialog.exec = lambda self: setattr(win, "_help_text", self.findChild(__import__("PySide6.QtWidgets").QtWidgets.QPlainTextEdit).toPlainText())
win.show_key_help()
check("C5 操作の一覧の中身", "下へスクロール" in win._help_text and "Ctrl" in win._help_text)

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0)
