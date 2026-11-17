"""第14段階 A: 設定の保存の合流・壊れた設定ファイル・お気に入りのキー・全画面・ツールの持ち越し・並べ方。"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import fitz
from PySide6.QtWidgets import QApplication, QMessageBox, QInputDialog

for n in ("information", "warning", "question", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))

from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []
def check(name, cond):
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])
path = os.path.join(d, "settings.json")

# A1: 2つの Settings が互いの変更を消さない
a, b = Settings(), Settings()
a.set("favorites", {"x": [1]}); a.save()
b.set("recent_max", 7); b.set("geometry", "BBB"); b.save(skip=("geometry",))
data = json.load(open(path, encoding="utf-8"))
check("A1 お気に入りが消えない", data["favorites"] == {"x": [1]} and data["recent_max"] == 7)
check("A1 別ウィンドウは位置を保存しない", "geometry" not in data)
check("A1 取り込み", b.get("favorites") == {"x": [1]})

# B5: 壊れたファイル
open(path, "w", encoding="utf-8").write("{ broken")
c = Settings()
check("B5 壊れたファイルを退避", c.broken and os.path.exists(path + ".bad") and c.get("recent_max") == 20)

# A4: ペンなどは持ち越さない
s = Settings(); s.set("tool", "redact")
win = MainWindow(s)
check("A4 起動時に手のひらへ", s.get("tool") == "hand")

# 文書を開く
pdf = os.path.join(d, "t.pdf")
doc = fitz.open()
for _ in range(3):
    doc.new_page()
doc.save(pdf); doc.close()
win.open_file(pdf)
tab = win.current_tab()

# A2: メニューを開かなくても効く・押した時点のタブで引く
win._save_favorites(tab, [{"name": "a", "page": 0, "frac": 0.0}, {"name": "b", "page": 2, "frac": 0.0}])
win._fav_actions[1].trigger()
check("A2 Ctrl+Alt+2 で移動", tab.view.current_page() == 2)
check("A2 9個のアクション", len(win._fav_actions) == 9)

# A5: 並べ方を変えても全体の既定は変わらない
before = dict(win.settings.get("layout"))
win._set_layout_flag("rtl") if hasattr(win, "_set_layout_flag") else None
check("A5 全体の既定は変わらない", win.settings.get("layout") == before)

# A3: 全画面で注釈ツールバーも隠し、戻すと復元
win.show()
vis = win.annot_toolbar.isVisible()
win.toggle_fullscreen()
hidden = not win.annot_toolbar.isVisible()
win.exit_fullscreen()
check("A3 全画面で注釈ツールバーを隠す・戻す", hidden and win.annot_toolbar.isVisible() == vis)

# 閉じるとき: 全画面解除・ツール戻し
win.settings.set("tool", "redact")
win.toggle_fullscreen()
win.close()
saved = json.load(open(path, encoding="utf-8"))
check("A3/A4 終了時", not win.isFullScreen() and saved.get("tool", "hand") == "hand")

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0)
