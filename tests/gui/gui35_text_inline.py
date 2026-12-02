"""テキストボックス: その場で書く入力欄・フォント・文字サイズ・位置・背景・縁取り・文字の背景・書いたら掌ツール。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SETTINGS = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = SETTINGS
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
DIALOGS = []
QInputDialog.getMultiLineText = staticmethod(lambda *a, **k: (DIALOGS.append(a), ("x", False))[1])
QDialog.exec = lambda self: (DIALOGS.append(self), 0)[1]

from pdfviewer import annot_text
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
doc.new_page(width=595, height=842)
doc.save(A)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
w.open_file(A)
app.processEvents()
tab = w.current_tab()
v = tab.view
NO, CTRL = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier
L = Qt.MouseButton.LeftButton


def ev(kind, pt, mods=NO, page=0, double=False):
    pos = v._page_to_view(page, *pt)
    g = QPointF(v.viewport().mapToGlobal(pos.toPoint()))
    if double:
        e = QMouseEvent(QEvent.Type.MouseButtonDblClick, pos, g, L, L, mods)
    elif kind == "press":
        e = QMouseEvent(QEvent.Type.MouseButtonPress, pos, g, L, L, mods)
    elif kind == "move":
        e = QMouseEvent(QEvent.Type.MouseMove, pos, g, Qt.MouseButton.NoButton, L, mods)
    else:
        e = QMouseEvent(QEvent.Type.MouseButtonRelease, pos, g, L, Qt.MouseButton.NoButton, mods)
    QApplication.sendEvent(v.viewport(), e)
    app.processEvents()


def drag(p0, p1):
    ev("press", p0)
    ev("move", ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
    ev("move", p1)
    ev("release", p1)


def key(ed, k, mods=NO, text=""):
    QApplication.sendEvent(ed, QKeyEvent(QEvent.Type.KeyPress, k, mods, text))
    app.processEvents()


def texts():
    return sorted(((k, s) for k, s in tab.doc.annots.items() if k.startswith("n") and s is not None
                   and s.kind == "freetext"), key=lambda kv: int(kv[0][1:]))


# ---- 既定の設定
check("既定のフォントは Noto Sans JP", w.settings.get("text_font") == "Noto Sans JP")
w.a_annot_toolbar.trigger()
app.processEvents()
tc = w.text_ctl
check("ツールウィンドウにテキストボックスの設定がある",
      all(x.window() is w.annot_toolbar for x in (tc.font_box, tc.size_box, tc.align_widget,
                                                  *tc.color_buttons.values())))
check("フォント一覧の先頭は Noto Sans JP（既定）", tc.font_box.itemData(0) == "Noto Sans JP")
check("位置ボタンは 9 個（アイコン付き）", len(tc.align_group.buttons()) == 9
      and all(not b.icon().isNull() for b in tc.align_group.buttons()))

# ---- 次に書くものの設定を変える
tc.font_box.setCurrentIndex(0)
tc._emit(fontsize=18.0)
tc._emit(align=1, valign=1)
tc._set_color("fill", (1.0, 1.0, 0.6))
check("設定が保存される", w.settings.get("text_size") == 18.0 and w.settings.get("text_align") == 1
      and w.settings.get("text_valign") == 1 and w.settings.get("text_fill") == [1.0, 1.0, 0.6])

# ---- その場で書く
w.tool_actions["freetext"].trigger()
n0 = len(texts())
drag((100, 100), (300, 160))
ed = v.text_editor()
check("ドラッグすると入力欄がページの上に出る（別ウィンドウではない）",
      ed is not None and ed.parent() is v.viewport() and ed.isVisible() and not DIALOGS)
q = v._page_rect_to_doc(0, fitz.Rect(100, 100, 300, 160)).translated(v._ox(), v._oy())
check("入力欄は枠の位置に重なる", abs(ed.x() - q.x()) <= 2 and abs(ed.y() - q.y()) <= 2
      and abs(ed.width() - q.width()) <= 2)
check("入力欄の文字の大きさは倍率に合う", abs(ed.font().pixelSize() - 18 * v._scale) <= 1)
check("入力欄のフォントは選んだフォント", "Noto Sans JP" in ed.font().family() or not annot_text.font_path(""))
ed.insertPlainText("こんにちは")
v.set_text_style(halo=(1.0, 1.0, 1.0))           # 書いている途中に縁取りを付ける（ツールウィンドウから）
check("書いている途中でも見た目を変えられる", ed.style.get("halo") == (1.0, 1.0, 1.0))
check("まだ注釈にはなっていない", len(texts()) == n0)
ev("press", (400, 600))                            # 枠の外をクリック → 確定
ev("release", (400, 600))
app.processEvents()
t = texts()
check("枠の外をクリックで確定 → 注釈になる", len(t) == n0 + 1 and v.text_editor() is None)
k1, s1 = t[-1]
check("書いた文字・フォント・サイズ・位置・背景", s1.text == "こんにちは" and s1.fontsize == 18
      and s1.align == 1 and s1.valign == 1 and s1.fill == (1.0, 1.0, 0.6) and s1.halo == (1.0, 1.0, 1.0))
check("書いたら掌ツールに戻る", v._tool == "hand" and w.tool_actions["hand"].isChecked())
check("書いたものが選ばれている", v.selected_annot() is not None and v.selected_annot()["key"] == k1)

# ---- 選んでいるテキストボックスを、あとから変える
app.processEvents()
tc._set_color("text_bg", (0.75, 0.9, 1.0))
check("選んだテキストボックスの文字の背景を変えられる", tab.doc.annots[k1].text_bg == (0.75, 0.9, 1.0))
tc._emit(align=2, valign=2)
check("選んだテキストボックスの位置を変えられる", tab.doc.annots[k1].align == 2 and tab.doc.annots[k1].valign == 2)
fonts = [tc.font_box.itemData(i) for i in range(tc.font_box.count()) if tc.font_box.itemData(i)]
other = next((f for f in fonts if f != "Noto Sans JP"), None)
if other:
    tc.font_box.setCurrentIndex(tc.font_box.findData(other))
    tc._emit(font=other)
    check("選んだテキストボックスのフォントを変えられる", tab.doc.annots[k1].font == other)
tc._emit(fontsize=40.0)
r = tab.doc.annots[k1].rect
check("文字を大きくすると、文字が入るように枠が広がる", tab.doc.annots[k1].fontsize == 40 and r[3] - r[1] >= 40 * 1.3)
check("選んだものを変えても、次に書く設定は変わらない", w.settings.get("text_size") == 18.0
      and w.settings.get("text_align") == 1)
w._set_annot_color((0.0, 0.0, 0.9))
check("文字の色を変えられる", tab.doc.annots[k1].color == (0.0, 0.0, 0.9))
tab.doc.undo()
tab._after_annot(k1)
check("元に戻せる", tab.doc.annots[k1].color != (0.0, 0.0, 0.9))

# ---- ダブルクリックで、その場で書き直す
a = v.selected_annot()
rr = a["rect"]
ev("press", ((rr.x0 + rr.x1) / 2, (rr.y0 + rr.y1) / 2), double=True)
ed = v.text_editor()
check("ダブルクリックで入力欄が出る（今の文字が入っている）", ed is not None and ed.toPlainText() == "こんにちは")
ed.selectAll()
ed.insertPlainText("書き直し")
key(ed, Qt.Key.Key_Return, CTRL)
check("Ctrl+Enter で確定", v.text_editor() is None and tab.doc.annots[k1].text == "書き直し"
      and len(texts()) == n0 + 1)

# ---- Esc で取り消し
w.tool_actions["freetext"].trigger()
drag((100, 400), (250, 450))
ed = v.text_editor()
ed.insertPlainText("消す")
key(ed, Qt.Key.Key_Escape)
check("Esc で取り消し（注釈にならない）", v.text_editor() is None and len(texts()) == n0 + 1)

# ---- 保存して開き直しても、同じ設定で書き直せる
B = os.path.join(d, "b.pdf")
tab.doc.save(B)
w.open_file(B)
app.processEvents()
tab2 = w.current_tab()
anns = [x for x in tab2.doc.page_annots(0) if x["kind"] == "freetext"]
check("保存したテキストボックスを開ける", len(anns) == 1)
sp = tab2.doc.text_spec(anns[0]["key"])
check("開き直しても設定が残っている", sp is not None and sp.text == "書き直し" and sp.text_bg == (0.75, 0.9, 1.0))

# ---- ほかの注釈も、書いたら掌ツールに戻る（計測は続けて使うので戻らない）
w.tool_actions["rect"].trigger()
v2 = tab2.view
pos0, pos1 = v2._page_to_view(0, 100, 600), v2._page_to_view(0, 200, 700)
for kind, pos, btns in (("press", pos0, L), ("move", pos1, L), ("release", pos1, Qt.MouseButton.NoButton)):
    t = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease}[kind]
    QApplication.sendEvent(v2.viewport(), QMouseEvent(t, pos, QPointF(v2.viewport().mapToGlobal(pos.toPoint())),
                                                     L if kind != "move" else Qt.MouseButton.NoButton, btns, NO))
    app.processEvents()
check("四角を描いたら掌ツールに戻る", v2._tool == "hand")
check("ダイアログは出していない", not DIALOGS)

os._exit(0 if all(res) else 1)
