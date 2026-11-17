r"""画面の自動テスト（画面は出さない）: 分割表示に別の PDF / タブを外へドラッグして新しいウィンドウ。
実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python tests\gui\gui15_split_docs.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。
新しいウィンドウの起動（別プロセス）も差し替えて、渡す引数だけを確かめる。"""
import os
import tempfile
import shutil
import sys

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings15"
shutil.rmtree(SP + r"\settings15", ignore_errors=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6 import QtCore
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QTimer
import warnings
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent
warnings.filterwarnings("ignore", category=DeprecationWarning)
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from pdfviewer import theme
from pdfviewer.document_tab import TAB_MIME
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p15"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)


def make(path, n, prefix):
    d = fitz.open()
    for i in range(n):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), f"{prefix}{i + 1} text", fontsize=14)
    d.save(path)
    d.close()


A, B, C = rf"{D}\a.pdf", rf"{D}\b.pdf", rf"{D}\c.pdf"
make(A, 6, "A")
make(B, 4, "B")
make(C, 3, "C")
QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)
FILE_ANSWER = [""]
QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (FILE_ANSWER[0], ""))
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([], ""))
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: ("", ""))
QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: ("", False))
LAUNCHED = []
QtCore.QProcess.startDetached = staticmethod(lambda prog, args=None, *a: (LAUNCHED.append((prog, args)), True)[1])

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
theme.setup_style(app)
w = MainWindow(Settings())
w.resize(1300, 900)
w.show()
log, steps = [], []
S = {}


def chk(c, m):
    log.append(("OK " if c else "NG ") + m)


def s(f):
    steps.append(f)
    return f


def tab():
    return w.current_tab()


def tab_of(path):
    return w._find_tab(path)


def click(view):
    vp = view.viewport()
    pos = QPointF(vp.width() / 2, vp.height() / 2)
    g = QPointF(vp.mapToGlobal(QPoint(int(pos.x()), int(pos.y()))))
    for kind, buttons in ((QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton),
                          (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)):
        QApplication.sendEvent(vp, QMouseEvent(kind, pos, g, Qt.MouseButton.LeftButton, buttons,
                                               Qt.KeyboardModifier.NoModifier))


def first_word(doc, i):
    r = doc.pages[i]
    t = doc.sources[r.src].doc[r.index].get_text().split()
    return t[0] if t else ""


@s
def _():
    w.open_file(A)
    w.open_file(B)
    w.tabs.setCurrentWidget(tab_of(A))


@s
def _():
    ta, tb = tab_of(A), tab_of(B)
    w._choose_split_document(tb)
    v0, v1 = ta.views
    chk(ta.is_split() and v1.doc is tb.doc and v0.doc is ta.doc, "second half shows the other tab's PDF")
    chk(ta.linked_tab() is tb and v1 in tb.foreign_views, "linked to the other tab")
    chk(ta.active_view is v1 and ta.view is v0, "the new half is active; tab.view stays on its own PDF")
    chk(w.page_total.text().strip() == "/ 4", f"page count shows the active PDF ({w.page_total.text()})")
    chk(ta.edit_tab() is tb, "undo/save target is the other tab")
    w.split_doc_menu.aboutToShow.emit()
    acts = [a for a in w.split_doc_menu.actions() if a.text()]
    checked = [a.text() for a in acts if a.isChecked()]
    chk(any("b.pdf" in a.text() for a in acts) and checked == ["b.pdf"], f"menu lists tabs, b.pdf checked ({checked})")
    # 片側（b.pdf）で描いた注釈は b.pdf に入る
    na, nb = len(ta.doc.all_annots()), len(tb.doc.all_annots())
    v1.annotRequested.emit("rect", 1, (60.0, 60.0, 200.0, 160.0))
    chk(len(tb.doc.all_annots()) == nb + 1 and len(ta.doc.all_annots()) == na,
        "annotation in the other half goes to that PDF")
    chk(tb.doc.is_modified and w.tabs.tabText(w.tabs.indexOf(tb)).endswith("*"), "other tab marked as changed")
    chk(w.a_undo.isEnabled() and w.a_save.isEnabled(), "undo/save enabled for the other PDF")
    w.a_undo.trigger()
    chk(len(tb.doc.all_annots()) == nb and not tb.doc.is_modified, "undo goes to the other PDF")
    # b.pdf のタブでページを消すと、a.pdf の分割の片側も描き直される
    tb.doc.delete([0])
    tb._after_edit([0], 0)
    chk(len(v1._row_of) == 3 and first_word(v1.doc, 0) == "B2", "edit in the other tab refreshes the half")
    tb.undo()
    chk(len(v1._row_of) == 4, "undo there refreshes too")
    # a.pdf 側をクリックすると、対象は a.pdf に戻る
    click(v0)
    chk(ta.active_view is v0 and ta.edit_tab() is ta and w.page_total.text().strip() == "/ 6",
        "clicking the own half makes a.pdf the target")
    # 片側の a.pdf と b.pdf のページの削除は別々（サイドバーは a.pdf）
    ta.thumbs.select_rows([5])
    w.a_delete.trigger()
    chk(ta.doc.page_count == 5 and tb.doc.page_count == 4, "page delete acts on the tab's own PDF")
    w.a_undo.trigger()
    chk(ta.doc.page_count == 6, "undo on a.pdf")


@s
def _():
    ta, tb = tab_of(A), tab_of(B)
    v0, v1 = ta.views
    # 連動（ページ数の違う文書どうし）
    v0.go_to_page(0)
    v1.go_to_page(1)
    w.a_split_sync.trigger()
    v0.go_to_page(2)
    S["sync1"] = v1.current_page()
    v0.go_to_page(5)


@s
def _():
    ta, tb = tab_of(A), tab_of(B)
    v0, v1 = ta.views
    chk(S["sync1"] == 3, f"sync keeps offset across PDFs ({S['sync1']})")
    chk(v1.current_page() == 3, f"sync stops at the last page of the shorter PDF ({v1.current_page()})")
    w.a_split_sync.trigger()
    # ズームはクリックした方だけ
    click(v1)
    z0 = v0.zoom_percent()
    w.a_zoom_in.trigger()
    chk(abs(v0.zoom_percent() - z0) < 0.01 and v1.zoom_percent() > z0 + 1, "zoom acts on the clicked half")
    w.a_fit_width.trigger()
    # 「この文書」に戻す
    w._choose_split_document(None)
    chk(v1.doc is ta.doc and ta.linked_tab() is None and v1 not in tb.foreign_views, "back to this PDF")
    # ファイルを開いて片側に表示
    FILE_ANSWER[0] = C
    w._choose_split_document("file")
    tc = tab_of(C)
    chk(tc is not None and tab() is ta and v1.doc is tc.doc, "open a file into the half (also opens a tab)")
    # b.pdf のタブを、a.pdf のページの上にドロップ
    md = QMimeData()
    md.setData(TAB_MIME, tb.drag_key.encode())
    pos = QPointF(v0.viewport().width() / 2, 100)
    # 実際のドラッグと同じく、先に DragEnter（これがないと Drop は届かない）
    QApplication.sendEvent(v0.viewport(), QDragEnterEvent(pos.toPoint(), Qt.DropAction.LinkAction, md,
                                                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    ev = QDropEvent(pos, Qt.DropAction.LinkAction, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                    QEvent.Type.Drop)
    QApplication.sendEvent(v0.viewport(), ev)
    S["drop_ok"] = ev.isAccepted()


@s
def _():
    ta, tb, tc = tab_of(A), tab_of(B), tab_of(C)
    v1 = ta.views[1]
    chk(S["drop_ok"] and v1.doc is tb.doc and ta.linked_tab() is tb and v1 not in tc.foreign_views,
        "dropping a tab on the page area shows it in the half")
    # 片側に出しているタブを閉じると、この文書に戻る
    w.close_tab(tb)
    w.tabs.setCurrentWidget(ta)         # 閉じるときに表示がそのタブへ移るので戻す
    chk(tab_of(B) is None and v1.doc is ta.doc and ta.linked_tab() is None, "closing the shown tab restores this PDF")
    chk(w.page_total.text().strip() == "/ 6", "page count back to a.pdf")
    w.a_split_view.trigger()
    chk(not ta.is_split(), "unsplit")
    # タブ見出しを下へドラッグ → 自前のドラッグが始まる（ここでは drag_tab を差し替えて記録）
    calls = []
    orig = w.drag_tab
    w.drag_tab = lambda t, back: calls.append((t, back))
    bar = w.tabs.tabBar()
    r = bar.tabRect(w.tabs.indexOf(tc))
    p0 = QPointF(r.center())
    QApplication.sendEvent(bar, QMouseEvent(QEvent.Type.MouseButtonPress, p0, QPointF(bar.mapToGlobal(r.center())),
                                            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                            Qt.KeyboardModifier.NoModifier))
    p1 = QPointF(r.center().x(), r.center().y() + 200)
    QApplication.sendEvent(bar, QMouseEvent(QEvent.Type.MouseMove, p1, QPointF(bar.mapToGlobal(p1.toPoint())),
                                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                                            Qt.KeyboardModifier.NoModifier))
    S["calls"], S["orig"] = calls, orig


@s
def _():
    ta, tc = tab_of(A), tab_of(C)
    calls = S["calls"]
    w.drag_tab = S["orig"]
    chk(len(calls) == 1 and calls[0][0] is tc and calls[0][1] is ta,
        f"dragging a tab off the bar starts a tab drag ({[(c[0].title(), c[1].title()) for c in calls]})")
    # 変更のないタブを外へ: ファイルのパスで新しいウィンドウ（離した位置・ページも渡す）
    w.tabs.setCurrentWidget(tc)
    tc.view.go_to_page(2)
    LAUNCHED.clear()
    ok = w.move_tab_to_new_window(tc, QPoint(300, 400))
    args = LAUNCHED[-1][1] if LAUNCHED else []
    chk(ok and "--new-window" in args and args[-1] == C and "--pos=300,400" in args and "--page=2" in args,
        f"unchanged tab opens by path at the drop point ({args})")
    chk(tab_of(C) is None, "tab removed from this window")
    # 未保存の変更があるタブ: 編集中の内容を一時ファイルにして渡す
    ta.doc.delete([0])
    ta._after_edit([0], 0)
    LAUNCHED.clear()
    ok = w.move_tab_to_new_window(ta, QPoint(10, 20))
    args = LAUNCHED[-1][1] if LAUNCHED else []
    carry = next((a.split("=", 1)[1] for a in args if a.startswith("--carry=")), "")
    chk(ok and os.path.exists(carry) and f"--as={A}" in args and A not in args,
        f"changed tab carries its content ({[a for a in args if a.startswith('--')]})")
    chk(tab_of(A) is None and len(w.all_tabs()) == 0, "tab closed without asking to save")
    with open(A, "rb") as f:
        chk(fitz.open(stream=f.read(), filetype="pdf").page_count == 6, "original file not changed")
    S["carry"] = carry


@s
def _():
    # 新しいウィンドウ側の処理（同じプロセスで代わりに確かめる）
    carry = S["carry"]
    ok = w.open_carried(carry, A, 1)
    t = tab()
    chk(ok and t is not None and t.path == A and t.doc.is_modified and t.doc.page_count == 5,
        "carried content opens as unsaved changes of the original file")
    chk(first_word(t.doc, 0) == "A2" and not os.path.exists(carry), "edits kept, temporary file removed")
    chk(w.tabs.tabText(w.tabs.indexOf(t)).endswith("*") and w.a_save.isEnabled(), "shown as unsaved")
    # 保存していない新規の文書（パスなし）も移せる
    from pdfviewer.document import PdfDocument
    t._save_to(rf"{D}\saved.pdf", backup=False)
    chk(not t.doc.is_modified and os.path.exists(rf"{D}\saved.pdf"), "saving the carried document works")
    import main as main_mod
    chk(main_mod.option_values(["--new-window", "--carry=C:\\x y\\a.pdf", "--as=", "--pos=1,2", "f.pdf"])
        == {"carry": "C:\\x y\\a.pdf", "as": "", "pos": "1,2"}, "start-up options are read")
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
