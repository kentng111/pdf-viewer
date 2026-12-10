"""画像ファイルを「開く」と、画像の大きさの1ページの新しい PDF になる（以前は落ちていた）。
PDF でないファイルは警告だけで落ちない。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

warnings = []
for n in ("question", "information", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QMessageBox.warning = staticmethod(lambda *a, **k: warnings.append(a[2] if len(a) > 2 else "") or QMessageBox.StandardButton.Ok)

from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()

for ext, size in (("png", (300, 200)), ("jpg", (120, 160))):
    p = os.path.join(d, "photo_" + ext + "." + ext)
    img = QImage(*size, QImage.Format.Format_RGB32)
    img.fill(QColor("red"))
    img.save(p)
    ok = w.open_file(p)
    app.processEvents()
    tab = w.current_tab()
    check(f"{ext}: 開けた", ok and tab is not None)
    check(f"{ext}: 1ページ", tab.doc.page_count == 1)
    check(f"{ext}: 未保存の新しい文書（元の画像を上書きしない）", tab.doc.path is None)
    check(f"{ext}: タブ名は画像の名前.pdf", tab.title().startswith(f"photo_{ext}.pdf"))
    r = tab.doc.page_size(0) if hasattr(tab.doc, "page_size") else None
    if r:
        check(f"{ext}: 画像の縦横の向き", (r[0] > r[1]) == (size[0] > size[1]))
    # 同じ画像をもう一度開くと、新しいタブは増えない
    n = len(w.all_tabs())
    w.open_file(p)
    check(f"{ext}: 2回目は同じタブ", len(w.all_tabs()) == n)

# 名前を付けて保存の初期値が画像の場所の .pdf
seen = {}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (seen.setdefault("init", a[2]), "")[1:] + ("",))
w.current_tab().save_as()
check("保存先の初期値が画像と同じ場所の .pdf", seen.get("init", "").endswith("photo_jpg.pdf"))

# PDF でないファイル（拡張子 .pdf の画像も）は警告だけ
bad = os.path.join(d, "fake.pdf")
img = QImage(50, 50, QImage.Format.Format_RGB32)
img.fill(QColor("blue"))
img.save(bad, "PNG")
n = len(w.all_tabs())
ok = w.open_file(bad)
app.processEvents()
check("PDF でないファイル: 開かない", not ok and len(w.all_tabs()) == n)
check("PDF でないファイル: 警告が出る", any("PDF ではありません" in str(m) for m in warnings))
txt = os.path.join(d, "memo.txt")
with open(txt, "w", encoding="utf-8") as f:
    f.write("hello")
check("テキストファイル: 開かない", not w.open_file(txt))

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if all(res) else 1)
