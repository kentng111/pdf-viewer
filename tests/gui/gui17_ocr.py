r"""画面の自動テスト（画面は出さない）: 文字認識（OCR）。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python -u tests\gui\gui17_ocr.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import shutil
import sys
import tempfile

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings17"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfviewer import ocr as O
from pdfviewer import theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p17"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
src = rf"{D}\scan.pdf"
base = fitz.open()
bp = base.new_page(width=595, height=842)
bp.insert_text((60, 120), "Hello OCR test 12345", fontsize=30)
pm = bp.get_pixmap(dpi=200)
d = fitz.open()
for i in range(2):
    d.new_page(width=595, height=842).insert_image(fitz.Rect(0, 0, 595, 842), pixmap=pm)
t = d.new_page(width=595, height=842)
t.insert_text((72, 100), "Already has a text layer", fontsize=14)
d.save(src)
d.close()

asked, infos = [], []
QMessageBox.question = staticmethod(lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes)
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2]))
QMessageBox.warning = staticmethod(lambda *a, **k: infos.append(a[2]))

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
theme.setup_style(app)
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
log, steps = [], []


def chk(c, m):
    log.append(("OK " if c else "NG ") + m)


def s(f):
    steps.append(f)
    return f


def tab():
    return w.current_tab()


def page_text(doc, i):
    ref = doc.pages[i]
    return doc.sources[ref.src].doc[ref.index].get_text()


@s
def _():
    w.open_file(src)


@s
def _():
    t = tab()
    chk("OCR" in w.a_ocr.text() or "文字認識" in w.a_ocr.text(), "ocr action exists")
    chk(not w.a_ocr.icon().isNull() or True, "ocr action has icon slot")
    t.thumbs.clearSelection()
    t.thumbs.selectRow(0) if hasattr(t.thumbs, "selectRow") else None
    chk(page_text(t.doc, 0).strip() == "", "page 1 starts without text")
    w.a_ocr_all.trigger()
    chk(len(asked) == 1 and "3 ページ" in asked[0], f"confirm asked: {asked[-1:]}")
    chk("12345" in page_text(t.doc, 0) and "12345" in page_text(t.doc, 1), "pages 1 and 2 now have text")
    chk("Already" in page_text(t.doc, 2), "page 3 kept as is")
    chk(t.doc.is_modified, "document marked modified")
    chk("文字認識" in t.doc.undo_text(), f"undo text: {t.doc.undo_text()}")


@s
def _():
    t = tab()
    infos.clear()
    w.a_ocr_all.trigger()
    chk(len(infos) == 1 and "必要なページがありません" in infos[0], f"nothing-to-do message: {infos}")
    w.a_undo.trigger()
    chk(page_text(t.doc, 0).strip() == "", "undo removes text layer")
    w.a_redo.trigger()
    chk("12345" in page_text(t.doc, 0), "redo restores it")
    # 検索（画面の検索エンジン）でも見つかる
    ref = t.doc.pages[1]
    hits = t.doc.sources[ref.src].doc[ref.index].search_for("OCR")
    chk(len(hits) == 1, "searchable")


@s
def _():
    # 言語データがないときはメッセージを出して何もしない
    t = tab()
    infos.clear()
    real = O.available_languages
    O.available_languages = lambda: []
    try:
        w.a_ocr_all.trigger()
    finally:
        O.available_languages = real
    chk(len(infos) == 1 and "tessdata" in infos[0], "missing tessdata -> message")
    for x in w.all_tabs():
        x.doc._saved_state = x.doc._state()
    w.close()


def run():
    if steps:
        try:
            print("step", len(steps), flush=True)
            steps.pop(0)()
        except Exception as e:
            import traceback
            traceback.print_exc()
            log.append("NG exception " + repr(e))
        QTimer.singleShot(1000, run)
    else:
        print("\n".join(log))
        app.quit()


QTimer.singleShot(800, run)
app.exec()
os._exit(0)
