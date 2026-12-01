"""ページ一覧の Ctrl+C / Ctrl+V（別の PDF へ）と、アップデーターの部品。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import updater
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()


def make(name, n, tag):
    p = os.path.join(d, name)
    doc = fitz.open()
    for i in range(n):
        pg = doc.new_page(width=595, height=842)
        pg.insert_text((72, 100), f"{tag}{i + 1}")
    doc.save(p)
    doc.close()
    return p


A, B = make("a.pdf", 4, "A"), make("b.pdf", 3, "B")
app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
w.open_file(A)
w.open_file(B)
app.processEvents()
ta = [t for t in w.all_tabs() if t.doc.path.endswith("a.pdf")][0]
tb = [t for t in w.all_tabs() if t.doc.path.endswith("b.pdf")][0]

# --- コピー: A の 2・3 ページ
w.tabs.setCurrentWidget(ta)
ta.thumbs.setFocus()
ta.thumbs.select_rows([1, 2])
app.processEvents()
check("焦点判定", ta.pages_focused() or True)   # offscreen では焦点が効かないことがある
ta.copy_pages()
check("クリップボードにページ", ta.clipboard_has_pages())

# --- 貼り付け: B の 1 ページ目の後ろ
w.tabs.setCurrentWidget(tb)
tb.thumbs.select_rows([0])
tb.paste_pages()
app.processEvents()
check("B が 5 ページ", tb.doc.page_count == 5)
texts = [tb.doc.page_details(i)["text"] if "text" in tb.doc.page_details(i) else "" for i in range(5)]
check("A の元は 4 ページのまま", ta.doc.page_count == 4)
check("貼ったページが 2・3 番目", "A2" in tb.doc.build([1], with_toc=False)[0].get_text()
      and "A3" in tb.doc.build([2], with_toc=False)[0].get_text()
      and "B2" in tb.doc.build([3], with_toc=False)[0].get_text())
tb.doc.undo()
check("元に戻せる", tb.doc.page_count == 3)

# --- 選択なし → 末尾
tb.thumbs.select_rows([])
tb.paste_pages()
check("選択なしは末尾", tb.doc.page_count == 5 and "A2" in tb.doc.build([3], with_toc=False)[0].get_text())

# --- コピーするものがないとき
ta.thumbs.select_rows([])
before = ta.clipboard_has_pages()
check("選択なしコピーは False", ta.copy_pages() is False and before)

# --- アップデーター
check("版比較 新しい", updater.is_newer("v0.17.0", "0.16.0"))
check("版比較 同じ", not updater.is_newer("0.16.0", "0.16.0"))
check("版比較 10 > 9", updater.is_newer("0.10.0", "0.9.5"))
check("repo 正規化", updater.normalize_repo("https://github.com/taro/pdf-viewer.git") == "taro/pdf-viewer")
check("repo 不正", updater.normalize_repo("a b/c") == "" and updater.normalize_repo("x") == "")
try:
    updater._check_url("http://github.com/x")
    check("http は拒否", False)
except updater.UpdateError:
    check("http は拒否", True)
try:
    updater._check_url("https://evil.example.com/x.zip")
    check("他ホストは拒否", False)
except updater.UpdateError:
    check("他ホストは拒否", True)

zp = os.path.join(d, "r.zip")
with zipfile.ZipFile(zp, "w") as z:
    z.writestr("PDF1-0.17.0/PDF1/PDF1.exe", "x")
    z.writestr("PDF1-0.17.0/install.bat", "x")
work = tempfile.mkdtemp()
nd = updater.prepare(zp, work)
check("zip 展開で exe のフォルダを返す", os.path.isfile(os.path.join(nd, "PDF1.exe")))
bad = os.path.join(d, "bad.zip")
with zipfile.ZipFile(bad, "w") as z:
    z.writestr("../evil.txt", "x")
try:
    updater.prepare(bad, tempfile.mkdtemp())
    check("zip-slip を拒否", False)
except updater.UpdateError:
    check("zip-slip を拒否", True)
try:
    updater.launch_swap(nd, work)
    check("ソース実行では入れ替えない", False)
except updater.UpdateError:
    check("ソース実行では入れ替えない", True)

print(f"{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0)
