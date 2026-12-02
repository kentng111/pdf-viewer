r"""画面の自動テスト（画面は出さない）。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python tests\gui\gui11_page_processing.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import tempfile
import shutil
import sys

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings11"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfviewer import dialogs, theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p11"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
src = rf"{D}\doc.pdf"
d = fitz.open()
for i in range(5):
    p = d.new_page(width=595, height=842)
    p.draw_rect(fitz.Rect(150, 200, 450, 600), color=(0, 0, 0), fill=(0.3, 0.3, 0.3))
    p.insert_text((160, 190), f"Page{i + 1}", fontsize=12)
d.save(src)
d.close()

for cls in (dialogs.CropDialog, dialogs.ResizeDialog, dialogs.NupDialog, dialogs.PageNumberDialog,
            dialogs.WatermarkDialog):
    cls.exec = lambda self: True
QMessageBox.warning = staticmethod(lambda *a, **k: None)


def _answer_yes(self):           # 閉じるときの「タブをすべて閉じて終了しますか？」（box.exec）で止まらないように
    for b in self.buttons():
        if b.text() == "はい":
            b.click()
    return 0


QMessageBox.exec = _answer_yes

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


def words(doc, i):
    ref = doc.pages[i]
    page = doc.sources[ref.src].doc[ref.index]
    return [x[4] for x in page.get_text("words")]


@s
def _():
    w.open_file(src)


@s
def _():
    t = tab()
    t.thumbs.clearSelection()
    w.a_crop.trigger()                 # 既定: すべてのページ・自動
    pw, ph = t.doc.page_size(0)
    chk(pw < 330 and ph < 445 and "Page1" in words(t.doc, 0), f"auto crop all pages -> {pw:.0f}x{ph:.0f}")
    w.a_undo.trigger()
    w.a_resize.trigger()               # A4 → A4（既定）
    chk(t.doc.page_size(0) == (595, 842), "resize to A4 keeps A4")
    w.a_undo.trigger()
    w.a_page_numbers.trigger()         # 既定「- {n} -」下中央
    chk(all(str(i + 1) in words(t.doc, i) for i in range(5)), "page numbers added to every page")
    w.a_undo.trigger()
    w.a_watermark.trigger()
    ref = t.doc.pages[0]
    n_img = len(t.doc.sources[ref.src].doc[ref.index].get_images())
    chk(n_img == 1, f"watermark image added ({n_img})")
    w.a_undo.trigger()
    chk(not t.doc.is_modified, "all undone")
    w.a_nup.trigger()


@s
def _():
    t = tab()
    chk(t.doc.path is None and t.doc.page_count == 3 and t.doc.page_size(0) == (842, 595),
        f"N-up (2) new tab: {t.doc.page_count} sheets")
    t.doc._saved_state = t.doc._state()
    w.tabs.setCurrentIndex(0)


@s
def _():
    v = tab().view
    v.fit_width()
    z_width = v.zoom_percent()
    w.a_fit_content.trigger()
    z_content = v.zoom_percent()
    chk(z_content > z_width * 1.5, f"fit content zooms in ({z_width:.0f}% -> {z_content:.0f}%)")
    chk(v.horizontalScrollBar().value() > 0, "scrolled to the content's left edge")
    chk(w.zoom_box.currentText() == "余白を除いて幅に合わせる", "zoom box shows the mode")
    chk(v._nav_geom() is None, "no navigator in fit-content mode")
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
        print("\n".join(log), flush=True)
        print(f"OK {sum(x.startswith('OK') for x in log)} / NG {sum(x.startswith('NG') for x in log)}", flush=True)
        os._exit(0 if not any(x.startswith("NG") for x in log) else 1)


QTimer.singleShot(800, run)
app.exec()
