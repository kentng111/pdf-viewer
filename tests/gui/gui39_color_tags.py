"""色タグ: 「ページ」タブ上の絞り込みボタン・サムネイル横の色の丸・マウスを乗せて付ける・
Ctrl+Shift+T / 右クリックのメニュー・一覧 / 詳細の表示・色の追加と削除・保存・タブを閉じる。"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SETTINGS = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = SETTINGS
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf as fitz
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent
from PySide6.QtWidgets import QApplication, QColorDialog, QDialog, QInputDialog, QMenu, QMessageBox

DIALOGS = []
for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, _n=n, **k: (DIALOGS.append(_n), QMessageBox.StandardButton.Ok)[1]))
QInputDialog.getText = staticmethod(lambda *a, **k: (DIALOGS.append("input"), ("", False))[1])
QDialog.exec = lambda self: (DIALOGS.append(self), 0)[1]
NEW_COLOR = {"c": QColor("#123456")}
QColorDialog.getColor = staticmethod(lambda *a, **k: NEW_COLOR["c"])

# メニューは出さずに、決めた項目を押したことにする
MENU = {"pick": None, "seen": []}


def fake_menu_exec(self, *a, **k):
    MENU["seen"].append(self)
    pick = MENU["pick"]
    MENU["pick"] = None
    if pick:
        for act in all_actions(self):
            if act.text().startswith(pick):
                act.trigger()
                return act
    return None


def all_actions(m):
    out = []
    for act in m.actions():
        out.append(act)
        if act.menu():
            out += all_actions(act.menu())
    return out



from pdfviewer import color_tags
from pdfviewer import page_tags as PT
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.thumbnails import COLOR_ROLE

color_tags.exec_menu = fake_menu_exec

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


RED, ORANGE, GREEN, BLUE, PURPLE = PT.DEFAULT_COLORS
d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
for k in range(6):
    doc.new_page(width=595, height=842).insert_text((72, 72), f"page {k + 1}")
doc.save(A)
doc.close()

app = QApplication([])
st = Settings()
st.set("sidebar_page", "タグ")             # v0.24 で「タグ」タブを開いていた
w = MainWindow(st)
w.resize(1200, 900)
w.show()
w.open_file(A)
app.processEvents()
tab = w.current_tab()
sb = tab.sidebar
names = [sb.tabText(i) for i in range(sb.count())]
check("「タグ」タブはなくなり、ページ・しおりの順", names[:2] == ["ページ", "しおり"] and "タグ" not in names)
check("前に「タグ」タブを開いていても「ページ」が出る", sb.currentWidget() is tab.pages_box)
fb = tab.color_filter
check("絞り込みボタン: すべて・タグ付き・基本の5色", fb.colors == list(PT.DEFAULT_COLORS) and fb.mode == "all"
      and fb.b_all.isChecked() and len(fb._dot_buttons) == 5)
check("色のボタンは文字なし（丸だけ）", all(not b.text() and not b.icon().isNull() for b in fb._dot_buttons.values()))
check("サイドバーが広がらない（注釈タブ以下）",
      tab.pages_box.minimumSizeHint().width() <= tab.annot_panel.minimumSizeHint().width())

# ---- マウスを乗せて付ける
th = tab.thumbs
vp = th.viewport()
NO = Qt.KeyboardModifier.NoModifier


def mouse(kind, pos, button=Qt.MouseButton.NoButton):
    t = {"move": QEvent.Type.MouseMove, "press": QEvent.Type.MouseButtonPress,
         "release": QEvent.Type.MouseButtonRelease}[kind]
    buttons = button if kind == "press" else Qt.MouseButton.NoButton
    QApplication.sendEvent(vp, QMouseEvent(t, QPointF(pos), QPointF(vp.mapToGlobal(pos)), button, buttons, NO))
    app.processEvents()


def hover_dot(row, color):
    idx = th.model().index(row, 0)
    th.scrollTo(idx)
    app.processEvents()
    dl = th.itemDelegate()
    img = dl.image_rect(th.visualRect(idx), idx)
    pal = tab.thumb_model.palette_colors
    return dl.hover_rects(img, len(pal))[pal.index(color)].center()


def click_dot(row, color):
    pos = hover_dot(row, color)
    mouse("move", pos)
    mouse("press", pos, Qt.MouseButton.LeftButton)
    mouse("release", pos, Qt.MouseButton.LeftButton)


th.select_rows([0])
mouse("move", hover_dot(1, RED))
check("マウスを乗せると色の丸が出る（そのページ・その色）", th._hover_row == 1 and th._hover_dot == RED)
click_dot(1, RED)
check("クリックでそのページに付く", tab.doc.page_colors(1) == (RED,))
check("選択は変わらない", th.selected_rows() == [0])
check("未保存の印", tab.doc.is_modified and "*" in w.tabs.tabText(w.tabs.currentIndex()))
click_dot(1, RED)
check("もう一度クリックで外す", tab.doc.page_colors(1) == ())
th.select_rows([2, 3, 4])
click_dot(3, BLUE)
check("選択中のページの上なら選択全部に付く", all(tab.doc.page_colors(r) == (BLUE,) for r in (2, 3, 4)))
th.select_rows([0])
click_dot(1, RED)
click_dot(4, RED)
check("選択外のページはそのページだけ", tab.doc.page_colors(1) == (RED,) and tab.doc.page_colors(4) == (BLUE, RED))
mouse("move", vp.rect().bottomRight() * 2)
QApplication.sendEvent(vp, QEvent(QEvent.Type.Leave))
check("マウスが離れると消える", th._hover_row == -1)
check("サムネイルのモデルに色", tab.thumb_model.data(tab.thumb_model.index(4, 0), COLOR_ROLE) == (BLUE, RED))

# ---- Ctrl+Shift+T（マウスの位置にメニュー）
th.select_rows([5])
MENU["pick"] = "緑"
w.a_tags.trigger()
app.processEvents()
check("Ctrl+Shift+T のメニューで付ける", tab.doc.page_colors(5) == (GREEN,))
m = MENU["seen"][-1]
check("メニューの見出しと色の項目", any("6 ページの色タグ" in a.text() for a in m.actions())
      and any(a.text().startswith("オレンジ") for a in m.actions()))
check("Ctrl+Shift+T はページ メニューにある", any(a is w.a_tags for mm in w.menuBar().actions() if mm.menu()
                                                for a in mm.menu().actions()))

# ---- 右クリック → 色タグ
th.select_rows([0])
MENU["pick"] = "紫"
w._thumb_menu(vp.mapToGlobal(th.visualRect(th.model().index(0, 0)).center()), th)
check("右クリックの「色タグ」から付ける", tab.doc.page_colors(0) == (PURPLE,))
th.select_rows([0])
MENU["pick"] = "色タグをすべて外す"
w._thumb_menu(vp.mapToGlobal(th.visualRect(th.model().index(0, 0)).center()), th)
check("色タグをすべて外す", tab.doc.page_colors(0) == ())

# 今の色: 1=赤 2=青 3=青 4=青赤 5=緑


def shown():
    return [r for r in range(tab.thumb_model.rowCount()) if not th.isRowHidden(r)]


# ---- 絞り込み
fb.b_tagged.click()
check("タグ付き", shown() == [1, 2, 3, 4, 5] and fb.b_tagged.isChecked() and not fb.b_all.isChecked())
fb._dot_buttons[RED].click()
check("赤だけ", shown() == [1, 4] and fb.mode == "colors" and not fb.b_tagged.isChecked())
fb._dot_buttons[GREEN].click()
check("赤か緑（複数選ぶと「どれか」）", shown() == [1, 4, 5])
check("選んだ色のボタンは押された表示", fb._dot_buttons[RED].isChecked() and fb._dot_buttons[GREEN].isChecked())

# 絞り込み中にページを動かしても掛け直される
tab.doc.move([5], 0)
tab._after_edit([0], 0)
check("ページを動かしても絞り込みが続く", shown() == [0, 2, 5])
w.a_undo.trigger()
app.processEvents()
check("元に戻すでも", shown() == [1, 4, 5])
# 絞り込み中に色を外すと、そのページは消える
click_dot(5, GREEN)
check("絞り込み中に外すと一覧から消える", shown() == [1, 4])
w.a_undo.trigger()
app.processEvents()
fb._dot_buttons[RED].click()
fb._dot_buttons[GREEN].click()
check("色を全部外すと「すべて」に戻る", fb.mode == "all" and fb.b_all.isChecked() and shown() == list(range(6)))

# ---- 一覧・詳細
gm = tab.grid.model
check("一覧ビューにも色", gm.data(gm.index(4, 0), COLOR_ROLE) == (BLUE, RED))
dm = tab.details.model_
col = dm.column_of("colors")
check("詳細ビューに「色」の列（丸の絵）", dm.headerData(col, Qt.Orientation.Horizontal) == "色"
      and dm.data(dm.index(4, col), Qt.ItemDataRole.DecorationRole) is not None
      and dm.data(dm.index(0, col), Qt.ItemDataRole.DecorationRole) is None)
check("「色」の列は最初から見える", not tab.details.isColumnHidden(col))
tab.set_view_mode("grid")
app.processEvents()
tab.grid.list.viewport().repaint()
tab.set_view_mode("details")
app.processEvents()
tab.details.viewport().repaint()
tab.set_view_mode("page")
app.processEvents()
check("一覧・詳細を描いてもエラーなし", True)

# ---- 色の追加・削除（設定に保存、全部のタブに反映）
fb.b_add.click()
app.processEvents()
check("色を追加", w.settings.get("tag_colors")[-1] == "#123456" and fb.colors[-1] == "#123456"
      and "#123456" in tab.thumb_model.palette_colors)
click_dot(0, "#123456")
check("追加した色で付けられる", tab.doc.page_colors(0) == ("#123456",))
fb.removeRequested.emit("#123456")
app.processEvents()
check("一覧から削除しても、この文書で使っている間は並ぶ", "#123456" not in w.settings.get("tag_colors")
      and "#123456" in fb.colors and tab.doc.page_colors(0) == ("#123456",))
fb.removeRequested.emit(ORANGE)
check("使っていない色は消える", ORANGE not in fb.colors)
w._set_tag_colors(list(PT.DEFAULT_COLORS))

# ---- 保存して開き直す
B = os.path.join(d, "b.pdf")
tab.doc.save(B)
C = os.path.join(d, "c.pdf")
shutil.copy(B, C)
w.open_file(C)
app.processEvents()
tab2 = w.current_tab()
check("開き直しても色がある", tab2 is not tab and tab2.doc.page_colors(4) == (BLUE, RED)
      and tab2.doc.pages_with_colors() == [0, 1, 2, 3, 4, 5])
f = fitz.open(C)
check("PDF の中に色コードで書かれている", PT.read(f, 4) == (BLUE, RED))
f.close()
check("ダイアログは出していない（色の追加の画面だけ差し替え）", not DIALOGS)

# ---- タブを閉じても、閉じた文書を描きに行かない（v0.24.1）
ERRORS = []
sys.excepthook = lambda t, e, tb: ERRORS.append(e)
n_tabs = w.tabs.count()
w.close_tab(tab2)
for _ in range(30):
    app.processEvents()
check("タブを閉じた", w.tabs.count() == n_tabs - 1)
check("閉じたあとにエラーが出ない", not ERRORS)

sys.exit(0 if all(res) else 1)   # os._exit だと終了時に落ちる（gui38 と同じ）
