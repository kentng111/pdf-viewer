"""第14段階 D: ショートカットの複数割り当て・固定キーの表示と重複確認・分類名・初期設定のキーで絞り込み・履歴消去の確認。"""
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QMessageBox

answers = []
asked = []
def q(*a, **k):
    asked.append(a[2] if len(a) > 2 else "")
    return answers.pop(0) if answers else QMessageBox.StandardButton.No
QMessageBox.question = staticmethod(q)
for n in ("information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.shortcut_dialog import ShortcutDialog, FIXED_KEYS
from pdfviewer.palette import CommandPalette

res = []
def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
win = MainWindow(Settings())
ids = win._action_ids()
cur = {k: list(a.shortcuts()) for k, a in ids.items()}
dlg = ShortcutDialog(ids, win._default_shortcuts, cur, win)

def select(key):
    for r in range(dlg.table.rowCount()):
        it = dlg.table.item(r, 0)
        if it.data(256) == key:     # Qt.UserRole
            dlg.table.setCurrentCell(r, 0)
            return True
    return False

# D1 複数のキー
check("D1 やり直しの選択", select("redo"))
before = list(dlg.current["redo"])
dlg.key_edit.setKeySequence(QKeySequence("Ctrl+Alt+Y"))
dlg._assign(add=True)
check("D1 追加で増える", len(dlg.current["redo"]) == len(before) + 1)
ov = dlg.overrides()
check("D1 保存形式に複数", ";" in ov.get("redo", "") and "Ctrl+Alt+Y" in ov["redo"])
dlg.key_edit.setKeySequence(QKeySequence("Ctrl+Alt+Y"))
dlg._assign(add=True)
check("D1 同じキーは重ねない", len(dlg.current["redo"]) == len(before) + 1)
dlg.key_edit.setKeySequence(QKeySequence("Ctrl+Alt+Z"))
dlg._assign()
check("D1 置き換えは1つになる", len(dlg.current["redo"]) == 1)
# 画面にも反映される（複数）
win.settings.set("shortcuts", {"redo": "Ctrl+Alt+Y;Ctrl+Alt+Z"}); win._apply_shortcuts()
check("D1 アプリに複数のキー", len(win.a_redo.shortcuts()) == 2)

# D2 固定キー
texts = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
check("D2 固定キーが一覧に出る", any("固定" in t and "次のページ" in t for t in texts))
dlg.filter.setText("J")
check("D2 固定キーで絞り込める", any("下へスクロール" in dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())))
dlg.filter.setText("")
asked.clear(); answers[:] = [QMessageBox.StandardButton.No]
select("redo")
dlg.key_edit.setKeySequence(QKeySequence("J"))
dlg._assign()
check("D2 固定キーと重なると確認、断れば変わらない", asked and "固定の操作" in asked[0] and "J" not in dlg.overrides().get("redo", ""))

# D3 分類名
labels = [dlg._label(k) for k in ids]
check("D3 分類名", any(l.startswith("ページの色: ") for l in labels) and any(l.startswith("テーマ: ") for l in labels)
      and any(l.startswith("ツール: ") for l in labels))
# D4 初期設定のキーで絞り込み
dlg.filter.setText("Ctrl+S")
found = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
dlg.current["save"] = []          # 今のキーを外しても、初期設定のキーで見つかる
dlg._fill()
found2 = [dlg.table.item(r, 0).text() for r in range(dlg.table.rowCount())]
check("D4 初期設定のキーでも探せる", any("保存" in t for t in found2))
# パレットの表示名
from pdfviewer.shortcut_dialog import display_label
check("D3 パレットも同じ名前", display_label("color_dark", ids["color_dark"]).startswith("ページの色: "))

# D5 履歴を消去の確認
win.settings.add_recent(os.path.join(d, "a.pdf"))
asked.clear(); answers[:] = [QMessageBox.StandardButton.No]
win._clear_recent()
check("D5 いいえなら消えない", asked and win.settings.recent_files())
answers[:] = [QMessageBox.StandardButton.Yes]
win._clear_recent()
check("D5 はいなら消える", not win.settings.recent_files())

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0)
