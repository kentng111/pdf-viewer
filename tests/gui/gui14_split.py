r"""画面の自動テスト（画面は出さない）: 第13段階 分割表示。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python tests\gui\gui14_split.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import tempfile
import shutil
import sys

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings14"
shutil.rmtree(SP + r"\settings14", ignore_errors=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from pdfviewer import theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p14"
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
make(A, 20, "A")
make(B, 3, "B")
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def _answer_yes(self):           # 閉じるときの「タブをすべて閉じて終了しますか？」（box.exec）で止まらないように
    for b in self.buttons():
        if b.text() == "はい":
            b.click()
    return 0


QMessageBox.exec = _answer_yes
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: ("", False))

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


def click(view):
    vp = view.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    g = QPointF(vp.mapToGlobal(QPoint(int(pos.x()), int(pos.y()))))
    for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                          (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(vp, QMouseEvent(kind, pos, g, Qt.MouseButton.LeftButton, buttons,
                                               Qt.KeyboardModifier.NoModifier))


@s
def _():
    w.open_file(A)


@s
def _():
    t = tab()
    chk(not t.is_split() and len(t.views) == 1 and t.view is t.views[0], "starts with one page view")
    chk(w.a_split_view.isEnabled() and not w.a_split_view.isChecked(), "split action available, unchecked")
    t.view.go_to_page(4)
    w.a_split_view.trigger()


@s
def _():
    t = tab()
    v0, v1 = t.views[0], t.views[-1]
    chk(t.is_split() and len(t.views) == 2 and v1.isVisible(), "split shows a second page view")
    chk(w.a_split_view.isChecked(), "split action checked")
    chk(not t.split_vertical(), "default orientation is side by side")
    chk(v1.current_page() == v0.current_page() == 4, f"second view starts at the same page ({v1.current_page()})")
    chk(abs(v1.zoom_percent() - v0.zoom_percent()) < 1 or v1.fit_mode() == v0.fit_mode(), "same zoom mode")
    sizes = t.view_split.sizes()
    chk(len(sizes) == 2 and min(sizes) > 100, f"both halves have room ({sizes})")
    chk(v1._tool == v0._tool and v1._bg == v0._bg, "second view gets the same tool and background")
    chk("highlight" in v0.styleSheet() and "transparent" in v1.styleSheet(), "active view is framed")
    click(v1)
    chk(t.view is v1, "clicking the second view makes it active")
    chk("highlight" in v1.styleSheet(), "frame moves to the clicked view")
    v1.navigate_to(11)
    chk(w.page_edit.text() == "12" and v0.current_page() == 4,
        f"page box follows active view, other view stays ({w.page_edit.text()}, {v0.current_page()})")
    z0 = v0.zoom_percent()
    w.a_zoom_in.trigger()
    chk(abs(v0.zoom_percent() - z0) < 0.01 and v1.zoom_percent() > z0 + 1,
        "zoom applies to the active view only")
    w.a_fit_width.trigger()
    w._set_pref("tool", "text")
    chk(v0._tool == "text" and v1._tool == "text", "tool change applies to both views")
    w._set_pref("tool", "hand")


@s
def _():
    t = tab()
    v0, v1 = t.views
    t.thumbs.select_rows([2])
    w.a_delete.trigger()
    chk(t.doc.page_count == 19 and len(v0._row_of) == 19 and len(v1._row_of) == 19,
        "page edit updates both views")
    w.a_undo.trigger()
    chk(len(v0._row_of) == 20 and len(v1._row_of) == 20, "undo updates both views")
    # 2つ目の表示で描いた四角の注釈
    n = len(t.doc.all_annots())
    v1.annotRequested.emit("rect", 3, (60.0, 60.0, 200.0, 160.0))
    chk(len(t.doc.all_annots()) == n + 1, "annotation drawn in the second view is added")
    w.a_undo.trigger()
    # 検索結果は両方の表示に出る
    t.search_bar.open_bar("A7")
    t.run_search("A7")


@s
def _():
    t = tab()
    v0, v1 = t.views
    chk(bool(v0._hits) and bool(v1._hits) and 6 in v1._hits, f"search hits shown in both views ({list(v1._hits)})")
    t.search_bar.closed.emit()
    chk(not v0._hits and not v1._hits, "closing search clears both views")
    # 向きの切り替え
    w.a_split_orient.trigger()
    chk(t.split_vertical() and w.settings.get("split_vertical") is True, "orientation switched to top/bottom")
    w.a_split_orient.trigger()
    chk(not t.split_vertical(), "orientation back to side by side")
    # スクロールの連動（ずれを保つ）
    v0.go_to_page(0)
    v1.go_to_page(5)
    w.a_split_sync.trigger()
    chk(t.scroll_sync() and w.settings.get("split_sync") is True and t._sync_offset == 5,
        f"sync on keeps the offset ({t._sync_offset})")
    v0.go_to_page(3)


@s
def _():
    t = tab()
    v0, v1 = t.views
    chk(v1.current_page() == 8, f"second view follows with the same offset ({v1.current_page()})")
    v1.go_to_page(15)
    chk(v0.current_page() == 10, f"first view follows the second ({v0.current_page()})")
    v1.go_to_page(19)
    chk(v0.current_page() == 14, "offset kept near the end")
    w.a_split_sync.trigger()
    chk(not t.scroll_sync(), "sync off")
    v0.go_to_page(2)
    chk(v1.current_page() == 19, "views move independently when sync is off")
    # 別のタブは分割していない
    w.open_file(B)


@s
def _():
    tb = tab()
    chk(not tb.is_split() and not w.a_split_view.isChecked(), "other tab is not split")
    w.tabs.setCurrentIndex(0)
    t = tab()
    chk(t.is_split() and w.a_split_view.isChecked(), "split state is per tab")
    # 一覧表示から分割すると、ページ表示に切り替わる
    w.a_split_view.trigger()                      # 分割を解除
    chk(not t.is_split() and t.view is t.views[0] and not t.views[1].isVisible(),
        "unsplit returns to one view and the first view is active")
    chk(t.views[0].styleSheet() == "", "frame removed when not split")
    w.a_mode_grid.trigger()
    w.a_split_view.trigger()
    chk(t.view_mode == "page" and t.is_split(), "splitting from grid switches to page view")
    chk(t.views[1].current_page() == t.views[0].current_page(), "re-split starts at the same page")
    click(t.views[1])
    w.a_split_view.trigger()
    chk(t.view is t.views[0] and w.page_edit.text() == str(t.views[0].current_page() + 1),
        "unsplit while second view active goes back to the first")
    # 外部での変更の再読み込みでも両方の表示が新しい文書を使う
    w.a_split_view.trigger()
    make(A + ".new.pdf", 5, "N")
    os.replace(A + ".new.pdf", A)
    t._check_reload()
    chk(t.doc.page_count == 5 and t.views[0].doc is t.doc and t.views[1].doc is t.doc,
        "reload updates both views")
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
        print(f"OK {sum(x.startswith('OK') for x in log)} / NG {sum(x.startswith('NG') for x in log)}", flush=True)
        os._exit(0 if not any(x.startswith("NG") for x in log) else 1)


QTimer.singleShot(800, run)
app.exec()
