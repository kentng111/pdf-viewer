"""タグ: サイドバーの「タグ」タブ（ページとしおりの間）・付ける / 外す・絞り込み・名前の変更・削除・保存。"""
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
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMessageBox

ANSWER = {"question": QMessageBox.StandardButton.Yes}
for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(
        lambda *a, _n=n, **k: (DIALOGS.append(_n), ANSWER.get(_n, QMessageBox.StandardButton.Ok))[1]))
DIALOGS = []
RENAME = {"text": ("", False)}
QInputDialog.getText = staticmethod(lambda *a, **k: RENAME["text"])
QDialog.exec = lambda self: (DIALOGS.append(self), 0)[1]

from pdfviewer import page_tags as PT
from pdfviewer import tag_panel
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)


# タグの編集ダイアログ: 中身を決めて OK を押したことにする
PLAN = {"check": {}, "new": ""}


def fake_exec(self):
    for k in range(self.list.count()):
        it = self.list.item(k)
        if it.text() in PLAN["check"]:
            it.setCheckState(PLAN["check"][it.text()])
    self.new_edit.setText(PLAN["new"])
    PLAN["seen"] = self
    return QDialog.DialogCode.Accepted


tag_panel.TagDialog.exec = fake_exec

d = tempfile.mkdtemp()
A = os.path.join(d, "a.pdf")
doc = fitz.open()
for k in range(6):
    doc.new_page(width=595, height=842).insert_text((72, 72), f"page {k + 1}")
doc.save(A)
doc.close()

app = QApplication([])
w = MainWindow(Settings())
w.resize(1200, 900)
w.show()
w.open_file(A)
app.processEvents()
tab = w.current_tab()
sb = tab.sidebar
names = [sb.tabText(i) for i in range(sb.count())]
check("「タグ」タブが「ページ」と「しおり」の間にある", names[:3] == ["ページ", "タグ", "しおり"])
check("タグタブでサイドバーが広がらない（注釈タブ以下）",
      tab.tag_panel.minimumSizeHint().width() <= tab.annot_panel.minimumSizeHint().width())
check("最初はタグなしの案内","まだありません" in tab.tag_panel.info.text() and tab.tag_panel.shown_rows() == [])

# ---- 「ページ」タブで 1・3 ページを選んでタグを付ける（Ctrl+Shift+T の操作）
tab.thumbs.select_rows([0, 2])
PLAN.update(new="図面、確認")
w.a_tags.trigger()
app.processEvents()
check("付けた", tab.doc.page_tags(0) == ("図面", "確認") and tab.doc.page_tags(2) == ("図面", "確認"))
check("ダイアログの見出しは 2 ページ", "2 ページ" in PLAN["seen"].findChild(tag_panel.QLabel).text())
tp = tab.tag_panel
check("すべてのタグ: 1・3 ページ", tp.shown_rows() == [0, 2])
check("絞り込み欄にタグと数", [tp.combo.itemText(i) for i in range(tp.combo.count())]
      == ["すべてのタグ（2）", "確認（2）", "図面（2）"] or
      [tp.combo.itemText(i) for i in range(tp.combo.count())] == ["すべてのタグ（2）", "図面（2）", "確認（2）"])
check("タイトルに変更あり（未保存）", tab.doc.is_modified)

# ---- 3・6 ページに「修正」。3 ページの「確認」は外す（チェックを外す）
tab.thumbs.select_rows([2, 5])
PLAN.update(new="修正", check={"確認": Qt.CheckState.Unchecked})
dlg_state = {}
tab.edit_tags()
dl = PLAN["seen"]
states = {dl.list.item(k).text(): dl.list.item(k).data(Qt.ItemDataRole.UserRole) for k in range(dl.list.count())}
check("一部のページだけのタグは「―」の状態で出る", states.get("図面") == Qt.CheckState.PartiallyChecked)
check("外して付けた", tab.doc.page_tags(2) == ("図面", "修正") and tab.doc.page_tags(5) == ("修正",))
check("1回の元に戻すで戻る", tab.doc.undo_text().endswith("タグを変更"))

# ---- 絞り込み
tp.set_tag("修正")
app.processEvents()
check("「修正」で絞り込み", tp.shown_rows() == [2, 5])
check("サムネイルの下にページ番号とタグ", tp.model.data(tp.model.index(0, 0)).startswith("3") and "#修正" in tp.model.data(tp.model.index(0, 0)))
tp.set_tag(None)
check("すべてのタグ", tp.shown_rows() == [0, 2, 5])

# ---- 一覧で選ぶと、そのページへ移動し「ページ」タブの選択もそろう
tp.set_tag("修正")
tp.select_page(5)
app.processEvents()
check("タグ一覧で選ぶとそのページへ", tab.view.current_page() == 5 and tab.thumbs.selected_rows() == [5])

# ---- 右クリックの「外す」
tp.removeRequested.emit([5], "修正")
app.processEvents()
check("外すと一覧から消える", tp.shown_rows() == [2])

# ---- 並べ替えてもタグはページに付いてくる
tab.doc.move([2], 0)
tab._after_edit([0], 0)
check("ページを動かすと一覧も追従", tp.shown_rows() == [0])

# ---- 元に戻す
w.a_undo.trigger()
app.processEvents()
check("元に戻すで一覧も戻る", tp.shown_rows() == [2])

# ---- 名前の変更・削除
RENAME["text"] = ("修正済み", True)
tab.rename_tag("修正")
check("名前の変更", dict(tab.doc.all_tags()).get("修正済み") == 1 and tp.current_tag() == "修正済み")
tab.delete_tag("確認")
check("削除（確認あり）", "確認" not in dict(tab.doc.all_tags()) and "question" in DIALOGS)

# ---- 保存して開き直す
B = os.path.join(d, "b.pdf")
tab.doc.save(B)
C = os.path.join(d, "c.pdf")   # 別の名前で開き直す（タブを閉じると offscreen で落ちるため）
import shutil
shutil.copy(B, C)
w.open_file(C)
app.processEvents()
tab2 = w.current_tab()
check("開き直した別のタブ", tab2 is not tab)
check("保存したタグが開き直しても出る", tab2.tag_panel.shown_rows() == [0, 2]
      and dict(tab2.doc.all_tags()) == {"図面": 2, "修正済み": 1})
f = fitz.open(C)
check("PDF の中に書かれている", PT.read(f, 2) == ("図面", "修正済み"))
f.close()

# ---- サイドバーのタブは名前で覚える（前の版の番号 1=しおり も読める）
tab2.sidebar.setCurrentWidget(tab2.tag_panel)
check("最後のタブを名前で記録", w.settings.get("sidebar_page") == "タグ")
w.settings.set("sidebar_page", "")
w.settings.set("sidebar_tab", 1)
w._restore_sidebar_page(tab2)
check("前の版の番号（1=しおり）を読める", tab2.sidebar.currentWidget() is tab2.outline)

# ---- メニュー・アイコン
check("ページのメニューに「タグ」", any(a is w.a_tags for m in w.menuBar().actions() if m.menu()
                                    for a in m.menu().actions()))
check("アイコンがある", not w.a_tags.icon().isNull())
check("ほかのダイアログは出していない", all(isinstance(x, str) for x in DIALOGS))

# ---- タブを閉じても、閉じた文書を描きに行かない（v0.24.1 の修正）
ERRORS = []
sys.excepthook = lambda t, e, tb: ERRORS.append(e)
n_tabs = w.tabs.count()
w.close_tab(tab2)
for _ in range(30):
    app.processEvents()
check("タブを閉じた", w.tabs.count() == n_tabs - 1)
check("閉じたあとにエラーが出ない", not ERRORS)

sys.exit(0 if all(res) else 1)   # os._exit だと終了時に落ちる（gui38 と同じ）
