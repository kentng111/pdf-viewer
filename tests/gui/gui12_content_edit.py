r"""画面の自動テスト（画面は出さない）。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python tests\gui\gui12_content_edit.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import tempfile
import shutil
import sys

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings12"
shutil.rmtree(SP + r"\settings12", ignore_errors=True)
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6.QtCore import QEvent, QPointF, Qt, QTimer
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

from pdfviewer import dialogs, document_tab, theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p12"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
src = rf"{D}\doc.pdf"
d = fitz.open()
for i in range(5):
    p = d.new_page(width=595, height=842)
    p.insert_text((72, 100), f"Secret{i + 1} visible", fontsize=14)
d.save(src)
d.close()
png = rf"{D}\img.png"
pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 30), False)
pix.clear_with(120)
pix.save(png)

QMessageBox.warning = staticmethod(lambda *a, **k: None)
QMessageBox.information = staticmethod(lambda *a, **k: None)
QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes)


def put_exec(self):
    self.text.setPlainText("Written text")
    self.size.setValue(16)
    return True


dialogs.PutTextDialog.exec = put_exec
document_tab.PutTextDialog.exec = put_exec
LINK = {"mode": "add"}


def link_exec(self):
    if LINK["mode"] == "add":
        self.page.setValue(4)
    elif LINK["mode"] == "uri":
        self.r_uri.setChecked(True)
        self.uri.setText("example.com")
    else:
        self.result_action = "delete"
    return True


document_tab.LinkDialog.exec = link_exec
document_tab.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (png, ""))
QInputDialog.getText = staticmethod(lambda *a, **k: ("Chapter X", True))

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


def text(doc, i):
    ref = doc.pages[i]
    return doc.sources[ref.src].doc[ref.index].get_text()


def mouse(view, kind, pos, buttons=Qt.MouseButton.LeftButton):
    t = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove,
         "release": QEvent.Type.MouseButtonRelease}[kind]
    btn = Qt.MouseButton.NoButton if kind == "move" else Qt.MouseButton.LeftButton
    ev = QMouseEvent(t, QPointF(pos), QPointF(pos), btn,
                     Qt.MouseButton.NoButton if kind == "release" else buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(view.viewport(), ev)


def vp(view, i, x, y):
    """ページ座標 → ビューポート座標"""
    q = view._page_rect_to_doc(i, fitz.Rect(x, y, x, y))
    return QPointF(q.left() + view._ox(), q.top() + view._oy())


def drag(view, a, b):
    mouse(view, "press", a)
    for k in range(1, 6):
        mouse(view, "move", a + (b - a) * (k / 5))
    mouse(view, "release", b)


@s
def _():
    w.open_file(src)


@s
def _():
    t = tab()
    v = t.view
    t.view.fit_width()
    # 墨消し: 範囲指定 → 実行
    w.tool_actions["redact"].trigger()
    chk(v._tool == "redact", "redact tool selected")
    hit = t.doc.sources[t.doc.pages[0].src].doc[t.doc.pages[0].index].search_for("Secret1")[0]
    v.go_to_page(0)
    drag(v, vp(v, 0, hit.x0 - 2, hit.y0 - 2), vp(v, 0, hit.x1 + 2, hit.y1 + 2))
    chk(len(t.doc.pending_redactions()) == 1, f"redact area by mouse ({len(t.doc.pending_redactions())})")
    w.a_apply_redact.trigger()
    chk("Secret1" not in text(t.doc, 0) and "visible" in text(t.doc, 0), "redaction removed the text")
    # 検索結果を墨消しの範囲に
    t.engine.by_page = {1: [fitz.Rect(70, 85, 140, 104)], 2: [fitz.Rect(70, 85, 140, 104)]}
    w.a_redact_hits.trigger()
    chk(len(t.doc.pending_redactions()) == 2, "search hits marked for redaction")
    w.a_undo.trigger()
    chk(not t.doc.pending_redactions(), "undo removes marks in one step")
    t.engine.by_page = {}


@s
def _():
    t = tab()
    v = t.view
    # 白塗り消去: ドラッグするとすぐ中身が消える
    chk("erase_white" in w.tool_actions, "erase_white tool registered")
    w.tool_actions["erase_white"].trigger()
    drag(v, vp(v, 0, 60, 80), vp(v, 0, 500, 130))
    ref = t.doc.pages[0]
    chk("Secret" not in t.doc.sources[ref.src].doc[ref.index].get_text(), "erase_white removed text")
    w.a_undo.trigger()
    w.tool_actions["hand"].trigger()


@s
def _():
    t = tab()
    v = t.view
    # 白塗り → 手のひらで選んで角をドラッグして大きくする
    w.tool_actions["whiteout"].trigger()
    drag(v, vp(v, 0, 300, 300), vp(v, 0, 400, 350))
    keys = [k for k, x in t.doc.annots.items() if x is not None and x.kind == "whiteout"]
    chk(len(keys) == 1, "whiteout created")
    key = keys[0]
    w.tool_actions["hand"].trigger()
    v.select_annot_key(key, 0, scroll=False)
    corners = v._corner_points(v.selected_annot())
    chk(len(corners) == 4, "resize handles shown")
    br = corners[3]
    drag(v, br, br + QPointF(60, 40))
    r = t.doc.annots[key].rect
    chk(r[2] - r[0] > 120 and r[3] - r[1] > 60, f"resized by corner drag -> {[round(x) for x in r]}")


@s
def _():
    t = tab()
    v = t.view
    v.go_to_page(1)
    w.tool_actions["put_text"].trigger()
    drag(v, vp(v, 1, 72, 400), vp(v, 1, 400, 440))
    chk("Written text" in text(t.doc, 1), "text written into page content")
    w.tool_actions["put_image"].trigger()
    drag(v, vp(v, 1, 72, 500), vp(v, 1, 300, 600))
    ref = t.doc.pages[1]
    chk(len(t.doc.sources[ref.src].doc[ref.index].get_images()) == 1, "image placed into page content")


@s
def _():
    t = tab()
    v = t.view
    v.go_to_page(2)
    w.tool_actions["link"].trigger()
    LINK["mode"] = "add"
    drag(v, vp(v, 2, 72, 200), vp(v, 2, 250, 230))
    lk = t.doc.links(2)
    chk(len(lk) == 1 and t.doc.find_page(*lk[0]["_target"]) == 3, "link to page 4 added")
    chk(v._link_text(lk[0]) == "4 ページへ移動", "link hover text")
    # クリックで変更（URL に）
    LINK["mode"] = "uri"
    c = vp(v, 2, 150, 215)
    mouse(v, "press", c)
    mouse(v, "release", c)
    lk = t.doc.links(2)
    chk(len(lk) == 1 and lk[0].get("uri") == "https://example.com", f"link changed to URL ({lk})")
    LINK["mode"] = "delete"
    mouse(v, "press", c)
    mouse(v, "release", c)
    chk(t.doc.links(2) == [], "link deleted by click")
    w.a_undo.trigger()
    w.a_undo.trigger()
    lk = t.doc.links(2)
    chk(len(lk) == 1 and "_target" in lk[0], "undo restores page link")
    # 手のひらでリンクをクリック → 移動
    w.tool_actions["hand"].trigger()
    mouse(v, "press", c)
    mouse(v, "release", c)
    chk(v.current_page() == 3, f"following added link goes to page 4 ({v.current_page() + 1})")


@s
def _():
    t = tab()
    v = t.view
    v.go_to_page(0)
    v.fit_width()
    z0 = v.zoom_percent()
    w.tool_actions["zoom"].trigger()
    drag(v, vp(v, 0, 72, 80), vp(v, 0, 272, 130))
    z1 = v.zoom_percent()
    chk(z1 > z0 * 2, f"magnifier zoomed ({z0:.0f}% -> {z1:.0f}%)")
    vis = v.viewport().rect()
    chk(vis.contains(vp(v, 0, 172, 105).toPoint()), "zoomed area is on screen")
    w.tool_actions["hand"].trigger()
    v.fit_width()


@s
def _():
    t = tab()
    v = t.view
    v.go_to_page(3)
    w.a_fav_add.trigger()
    favs = w._favorites(t)
    chk(len(favs) == 1 and favs[0]["name"] == "Chapter X" and favs[0]["page"] == 3, "favorite added")
    v.go_to_page(0)
    w._rebuild_fav_menu()
    acts = [a for a in w.fav_menu.actions() if a.isEnabled()]
    chk(len(acts) == 1 and "Chapter X" in acts[0].text(), "favorite listed in menu")
    acts[0].trigger()
    chk(v.current_page() == 3, "jump to favorite")
    chk(Settings().get("favorites"), "favorites persisted to settings")


@s
def _():
    t = tab()
    out = rf"{D}\out.pdf"
    t.doc.save(out)
    o = fitz.open(out)
    ok_red = "Secret1" not in o[0].get_text()
    links = o[2].get_links()
    ok_link = len(links) == 1 and links[0]["page"] == 3
    ok_txt = "Written text" in o[1].get_text()
    o.close()
    chk(ok_red and ok_link and ok_txt, f"saved: redaction={ok_red} link={ok_link} text={ok_txt}")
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
        QTimer.singleShot(800, run)
    else:
        print("\n".join(log), flush=True)
        os._exit(0)


QTimer.singleShot(800, run)
app.exec()
