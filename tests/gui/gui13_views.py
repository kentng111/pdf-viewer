r"""画面の自動テスト（画面は出さない）。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python tests\gui\gui13_views.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import tempfile
import shutil
import sys

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings13"
shutil.rmtree(SP + r"\settings13", ignore_errors=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6 import QtCore
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfviewer import APP_NAME, file_assoc, theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.thumbnails import MIME_PDF, PagesMime

D = SP + r"\p13"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)


def make(path, n, prefix, size=(595, 842)):
    d = fitz.open()
    for i in range(n):
        p = d.new_page(width=size[0], height=size[1])
        p.insert_text((72, 100), f"{prefix}{i + 1} text", fontsize=14)
    d.save(path)
    d.close()


A, B = rf"{D}\a.pdf", rf"{D}\b.pdf"
make(A, 6, "A")
make(B, 3, "B", (842, 595))
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
LAUNCHED = []
QtCore.QProcess.startDetached = staticmethod(lambda prog, args=None, *a: (LAUNCHED.append((prog, args)), True)[1])

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
theme.setup_style(app)
w = MainWindow(Settings())
w.resize(1300, 900)
w.show()
log, steps = [], []


def chk(c, m):
    log.append(("OK " if c else "NG ") + m)


def s(f):
    steps.append(f)
    return f


def tab():
    return w.current_tab()


def texts(doc):
    out = []
    for r in doc.pages:
        t = doc.sources[r.src].doc[r.index].get_text().split()
        out.append(t[0] if t else "")
    return out


@s
def _():
    w.open_file(A)


@s
def _():
    t = tab()
    chk(APP_NAME == "PDF1" and "PDF1" in w.windowTitle(), f"app name in title ({w.windowTitle()})")
    w.a_mode_grid.trigger()
    chk(t.view_mode == "grid" and t.center.currentWidget() is t.grid, "grid view shown")
    chk(w.mode_buttons[1].defaultAction().isChecked(), "status bar grid button checked")
    t.grid.slider.setValue(300)
    chk(t.grid.model.tw == 300 and Settings.__init__ and w.settings.get("grid_size") == 300,
        "thumbnail size changed by slider and remembered")
    t.grid.list.zoomRequested.emit(-1)
    chk(t.grid.model.tw == 280 and t.grid.slider.value() == 280, "Ctrl+wheel shrinks")
    r0 = t.grid.list.visualRect(t.grid.model.index(0, 0))
    r1 = t.grid.list.visualRect(t.grid.model.index(1, 0))
    chk(r1.left() > r0.left() and r1.top() == r0.top(), "pages laid out side by side")
    t.grid.list.select_rows([1, 2], 1)


@s
def _():
    t = tab()
    chk(t.thumbs.selected_rows() == [1, 2] and t.details.selected_rows() == [1, 2],
        f"selection mirrored ({t.thumbs.selected_rows()}, {t.details.selected_rows()})")
    w.a_delete.trigger()
    chk(t.doc.page_count == 4 and texts(t.doc) == ["A1", "A4", "A5", "A6"], f"delete from grid ({texts(t.doc)})")
    w.a_undo.trigger()
    chk(t.doc.page_count == 6 and t.grid.model.rowCount() == 6 and t.details.model_.rowCount() == 6,
        "undo refreshes grid and details")
    # ドロップ位置の判定（真ん中なら差し替え、端なら挿入、自分の中では常に挿入）
    lst = t.grid.list
    r = lst.visualRect(t.grid.model.index(2, 0))
    chk(lst._drop_target(r.center(), False) == ("replace", 2), "center of a page = replace")
    chk(lst._drop_target(r.topLeft() + QtCore.QPoint(3, r.height() // 2), False) == ("insert", 2),
        "left edge = insert before")
    chk(lst._drop_target(r.topRight() + QtCore.QPoint(-3, r.height() // 2), False) == ("insert", 3),
        "right edge = insert after")
    chk(lst._drop_target(r.center(), True)[0] == "insert", "own drag never replaces")
    # 並べ替え（一覧でドロップしたのと同じ処理）
    lst.pagesMoved.emit([0], 3)


@s
def _():
    t = tab()
    chk(texts(t.doc)[:3] == ["A2", "A3", "A1"], f"reorder in grid ({texts(t.doc)})")
    w.a_undo.trigger()
    # 別のウィンドウ（別プロセス）からのページ = PDF データ
    w.open_file(B)


@s
def _():
    tb = tab()
    md = PagesMime(tb.doc, [0, 2])
    data = bytes(md.data(MIME_PDF))
    chk(data.startswith(b"%PDF") and md.hasFormat(MIME_PDF), "drag data carries the pages as PDF")
    w.tabs.setCurrentIndex(0)
    ta = tab()
    ta.receive_pdf_data(data, 0, 4)          # 5ページ目と差し替え
    chk(texts(ta.doc) == ["A1", "A2", "A3", "A4", "B1", "B3", "A6"], f"replace with dropped pages ({texts(ta.doc)})")
    w.a_undo.trigger()
    ta.receive_pdf_data(data, 6, -1)
    chk(texts(ta.doc)[-2:] == ["B1", "B3"], "insert dropped pages at end")
    w.a_undo.trigger()
    # 同じアプリの別タブから差し替え（一覧の真ん中に落とした場合）
    tb_list = w.all_tabs()[1].grid.list
    ta.receive_pages(tb_list, [1], 0, False, 0)
    chk(texts(ta.doc)[0] == "B2" and ta.doc.page_count == 6, "replace from another tab")
    w.a_undo.trigger()
    # 別のウィンドウへ Shift+ドラッグで移動した → 元から消す
    ta.pages_moved_out([5])
    chk(ta.doc.page_count == 5, "pages moved out are removed")
    w.a_undo.trigger()


@s
def _():
    t = tab()
    w.a_mode_details.trigger()
    det = t.details
    chk(t.center.currentWidget() is det and det.model_.rowCount() == 6, "details view shown")
    m = det.model_
    vals = {m.headerData(c, Qt.Orientation.Horizontal): m.data(m.index(0, c)) for c in range(m.columnCount())}
    chk(vals["サイズ (mm)"] == "210 × 297" and vals["用紙"] == "A4" and vals["向き"] == "縦",
        f"size/paper ({vals['サイズ (mm)']}, {vals['用紙']})")
    chk(vals["先頭の文字"].startswith("A1") and vals["フォント"] == "1", "text info")
    hh = det.horizontalHeader()
    hh.moveSection(hh.visualIndex(3), 0)      # 「用紙」を先頭へ
    chk(hh.logicalIndex(0) == 3 and w.settings.get("details_header"), "column moved and remembered")
    det.setColumnHidden(7, False)
    det._emit_state()
    # 並べ替え（降順）しても選択はページ番号のまま
    det.sortByColumn(0, Qt.SortOrder.DescendingOrder)
    det.select_rows([1])
    chk(det.selected_rows() == [1] and t.thumbs.selected_rows() == [1], "selection survives sorting")
    det.activatedRow.emit(4)
    chk(t.view_mode == "page" and t.view.current_page() == 4, "double-click opens the page")
    w.tabs.setCurrentIndex(1)


@s
def _():
    t = tab()
    t.details._apply_pending_state()     # 列の復元は、詳細ビューを表示するときに行う（起動を速くするため）
    hh = t.details.horizontalHeader()
    chk(hh.logicalIndex(0) == 3 and not t.details.isColumnHidden(7), "other tab gets the same columns")
    t.details.reset_columns()
    chk(t.details.horizontalHeader().logicalIndex(0) == 0, "reset columns")
    # 新しいウィンドウ（別プロセスを起動）
    w.a_new_window.trigger()
    chk(LAUNCHED and "--new-window" in LAUNCHED[-1][1], f"new window launches a process ({LAUNCHED[-1:]})")
    n = len(w.all_tabs())
    w.a_move_window.trigger()
    chk(len(w.all_tabs()) == n - 1 and LAUNCHED[-1][1][-1] == B, "move tab to new window")
    # ショートカット（テストでは一時フォルダに作る）
    file_assoc._shortcut_dirs = lambda: {"start": D + r"\start", "desktop": D + r"\desk"}
    path = file_assoc.create_shortcut("start")
    chk(os.path.exists(path) and path.endswith("PDF1.lnk") and file_assoc.has_shortcut("start"),
        "start menu shortcut created")
    file_assoc.remove_shortcut("start")
    chk(not file_assoc.has_shortcut("start"), "shortcut removed")
    ico = os.path.join(os.getcwd(), "assets", "app.ico")
    chk(os.path.exists(ico) and open(ico, "rb").read(4) == b"\x00\x00\x01\x00", "app.ico exists")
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
        QTimer.singleShot(700, run)
    else:
        print("\n".join(log), flush=True)
        os._exit(0)


QTimer.singleShot(800, run)
app.exec()
