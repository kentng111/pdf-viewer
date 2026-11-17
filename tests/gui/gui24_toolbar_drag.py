"""ツールバーのカスタマイズ（ドラッグで追加・外す・並べ替え）とテーマ切り替えボタン。

過去の不具合: setMovement(Static) がドラッグを無効にしていたので、ドラッグ開始の設定そのものも確かめる。
"""
import faulthandler
faulthandler.dump_traceback_later(60, exit=True)
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
d = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QByteArray, QEvent, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))

from pdfviewer import theme, toolbar
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.toolbar import MIME, SEP, ToolbarDialog

res = []
def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print("OK" if cond else "NG", name)

app = QApplication([])

# ---------------------------------------------------------------- ドラッグ（ダイアログ単体）
reg = {k: (k, None) for k in ("open", "save", "undo", "redo", "find", "print", "settings")}
dlg = ToolbarDialog(reg, ["open", "save", SEP, "undo"], {}, None)
dlg.resize(920, 600)
dlg.show()
app.processEvents()

for name, lst in (("帯", dlg.current), ("使える機能", dlg.avail)):
    check(f"{name}: ドラッグを始められる設定", lst.dragEnabled())
    check(f"{name}: ドロップを受け取れる設定", lst.acceptDrops() and lst.viewport().acceptDrops())

started = []
toolbar._ItemList.startDrag = lambda self, acts: started.append((self.kind, [i.text() for i in self.selectedItems()]))


def press_move(lst, item):
    c = lst.visualItemRect(item).center()
    def mouse(typ, pos, btn, btns):
        QApplication.sendEvent(lst.viewport(), QMouseEvent(typ, QPointF(pos), QPointF(lst.viewport().mapToGlobal(pos)),
                                                           btn, btns, Qt.KeyboardModifier.NoModifier))
    mouse(QEvent.Type.MouseButtonPress, c, Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    for dx in (5, 15, 40):
        mouse(QEvent.Type.MouseMove, c + QPoint(dx, 0), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    mouse(QEvent.Type.MouseButtonRelease, c + QPoint(40, 0), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)


press_move(dlg.avail, dlg.avail.item(2))
check("使える機能の項目をマウスでドラッグするとドラッグが始まる", started and started[-1][0] == "avail" and len(started[-1][1]) == 1)
started.clear()
press_move(dlg.current, dlg.current.item(1))
check("帯の項目をマウスでドラッグするとドラッグが始まる", started and started[-1][0] == "strip")

key_of = lambda lst, i: lst.item(i).data(toolbar.ROLE)
md = dlg.avail.mimeData([dlg.avail.item(2)])
check("ドラッグの中身に出どころ（avail:行）が入る", bytes(md.data(MIME)).decode() == "avail:2")


def drop(lst, payload: str, pos: QPoint):
    md = QMimeData()
    md.setData(MIME, QByteArray(payload.encode()))
    QApplication.sendEvent(lst.viewport(), QDragEnterEvent(pos, Qt.DropAction.MoveAction, md,
                                                          Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    ev = QDropEvent(QPointF(pos), Qt.DropAction.MoveAction, md, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(lst.viewport(), ev)


end = QPoint(dlg.current.viewport().width() - 5, 20)
want = key_of(dlg.avail, 2)
before = dlg.items()
drop(dlg.current, "avail:2", end)
check("使える機能から帯へドロップすると最後に追加される", dlg.items() == before + [want])
check("追加した機能は使える機能の一覧から消える", want not in [key_of(dlg.avail, i) for i in range(dlg.avail.count())])

first = dlg.items()[0]
drop(dlg.current, "strip:0", end)
check("帯の中でドロップすると並べ替えできる", dlg.items()[-1] == first and len(dlg.items()) == len(before) + 1)

n = len(dlg.items())
victim = dlg.items()[-1]
drop(dlg.avail, f"strip:{n - 1}", QPoint(30, 30))
check("帯から使える機能の一覧へドロップすると外れる", len(dlg.items()) == n - 1 and victim not in dlg.items())
check("外した機能が使える機能の一覧に戻る", victim in [key_of(dlg.avail, i) for i in range(dlg.avail.count())])

# ---------------------------------------------------------------- テーマ切り替えボタン
win = MainWindow(Settings())
check("登録: theme_toggle がある", "theme_toggle" in win.tb_registry)
check("初期のツールバーに theme_toggle がある", "theme_toggle" in toolbar.DEFAULT_ITEMS)
check("ツールバーに実際に並ぶ", win.a_theme_toggle in win.toolbar.actions())
check("アイコンがある", not win.a_theme_toggle.icon().isNull())
win.settings.set("theme", "light")
win.apply_settings()
win.toggle_theme()
check("ライト → ダーク（設定が dark）", win.settings.get("theme") == "dark")
theme.is_dark = lambda: True            # offscreen ではダークに切り替わらないので差し替え
win.toggle_theme()
check("ダーク → ライト（設定が light）", win.settings.get("theme") == "light")

# 保存済みのツールバーにも一度だけ足す
d2 = tempfile.mkdtemp()
os.environ["PDFVIEWER_SETTINGS_DIR"] = d2
s2 = Settings()
s2.set("toolbar_items", ["open", "save"])
s2.set("tb_cover_added", True)
s2.set("annot_tb_migrated", True)      # 注釈ツールバーの移行は済み、としてテーマの分だけ見る
s2.save()
w2 = MainWindow(Settings())
check("保存済みのツールバーにも追加される", w2.settings.get("toolbar_items") == ["open", "save", SEP, "theme_toggle"])
w2.settings.set("toolbar_items", ["open", "save"])
w2.settings.save()
w3 = MainWindow(Settings())
check("外した後に足し直さない", w3.settings.get("toolbar_items") == ["open", "save"])

os._exit(0 if all(res) else 1)
