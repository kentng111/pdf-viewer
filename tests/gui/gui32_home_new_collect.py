"""「+」タブ（ホーム）・PDF 新規作成・ページ集めタブ。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))

from pdfviewer import new_pdf_dialog
from pdfviewer.document import PdfDocument
from pdfviewer.collect_tab import CollectTab, PageList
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


def texts(doc):
    out = doc.build()
    try:
        return [out[i].get_text().strip() for i in range(out.page_count)]
    finally:
        out.close()


A, B = make("a.pdf", 4, "A"), make("b.pdf", 3, "B")
app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
app.processEvents()

# --- 白紙の PDF
doc = PdfDocument.blank((842.0, 595.0), 3)
check("blank 3 pages", doc.page_count == 3)
check("blank landscape", doc.page_size(0) == (842.0, 595.0))
check("blank origin", doc.page_origin(0)[:2] == ("白紙", 1))

# ダイアログの値（横向き A3 2枚）
dlg = new_pdf_dialog.NewPdfDialog()
dlg.size_box.setCurrentText("A3")
dlg.landscape.setChecked(True)
dlg.count.setValue(2)
check("dialog values", dlg.values() == ((1191.0, 842.0), 2))
new_pdf_dialog.NewPdfDialog.exec = lambda self: 1
new_pdf_dialog.NewPdfDialog.values = lambda self: ((595.0, 842.0), 5)
w.new_pdf()
t = w.current_tab()
check("new pdf tab", t is not None and t.doc.page_count == 5 and t.doc.path is None)

# --- ホームのタブ
n0 = w.tabs.count()
w.tabs.tabBar().plus.click()
app.processEvents()
home = w.tabs.currentWidget()
check("home tab opened", w.tabs.count() == n0 + 1 and home in w._homes[1:])
check("plus button right of last tab", w.tabs.tabBar().plus.x() >= w.tabs.tabBar().tabRect(w.tabs.count() - 1).right())
w.tabs.tabBar().plus.click()
check("home tab single", w.tabs.count() == n0 + 1)
check("update_ui with home", w.current_tab() is None)
w.open_file(A)
app.processEvents()
check("home closed after open", not w._homes[1:] and w.current_tab().doc.path.endswith("a.pdf"))

# --- ページ集め
w.tabs.tabBar().plus.click()
home = w.tabs.currentWidget()
home.collectRequested.emit()
app.processEvents()
ct = w.tabs.currentWidget()
check("collect tab", isinstance(ct, CollectTab) and not w._homes[1:])
ct.add_file(A)
ct.add_file(B)
ct.add_file(A)           # 重複は追加しない
check("2 columns", len(ct.columns) == 2)
ca, cb = ct.columns
check("labels", ca.list.count() == 4 and "元: a.pdf の 1 ページ" in ca.list.item(0).text())

# B の 1 ページ目を A の 2 ページ目の後ろへ移動
cb.list.item(0).setSelected(True)
PageList.drag_source = cb.list
ct._on_drop(ca, cb.list, [0], 2, False)
check("moved", texts(ca.doc) == ["A1", "A2", "B1", "A3", "A4"] and texts(cb.doc) == ["B2", "B3"])
check("origin shown", "元: b.pdf の 1 ページ" in ca.list.item(2).text())
check("title modified", ct.title().endswith("*") and w.tabs.tabText(w.tabs.indexOf(ct)).endswith("*"))

# コピー（Ctrl）
ct._on_drop(cb, ca.list, [0, 1], 1, True)
check("copied", texts(ca.doc)[:2] == ["A1", "A2"] and texts(cb.doc) == ["B2", "A1", "A2", "B3"])
check("copied origin", "元: a.pdf の 2 ページ" in cb.list.item(2).text())

# 同じ PDF 内: 移動 / コピー
ct._on_drop(cb, cb.list, [0], 4, False)
check("move within", texts(cb.doc) == ["A1", "A2", "B3", "B2"])
ct._on_drop(cb, cb.list, [3], 0, True)
check("copy within", texts(cb.doc) == ["B2", "A1", "A2", "B3", "B2"])

# 全ページを移動はできない
n = ca.doc.page_count
ct._on_drop(cb, ca.list, list(range(n)), 0, False)
check("cannot empty", ca.doc.page_count == n)

# 削除・元に戻す
cb.list.clearSelection()
cb.list.item(0).setSelected(True)
cb.delete_selected()
check("delete", cb.doc.page_count == 4)
cb.undo()
check("undo", cb.doc.page_count == 5)

# 保存
out = os.path.join(d, "out.pdf")
import pdfviewer.collect_tab as C
C.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (out, ""))
check("save as", cb.save_as() and os.path.exists(out))
saved = fitz.open(out)
check("saved pages", saved.page_count == 5)
saved.close()
check("column saved state", not cb.doc.is_modified and cb.name() == "out.pdf")

# 白紙の列
ct.add_doc(PdfDocument.blank((595.0, 842.0), 2))
check("blank column", len(ct.columns) == 3 and ct.columns[2].list.item(0).text().endswith("元: 白紙 の 1 ページ"))

# 閉じる（未保存は Discard 応答）
w.close_tab(ct)
check("collect closed", not w.collect_tabs())

ok = all(res)
print(f"\n{sum(res)}/{len(res)}")
sys.stdout.flush()
os._exit(0 if ok else 1)
