"""印刷画面の「詳細設定...」でプリンタードライバー自身の設定画面を開く（v0.23.0）。

本物の設定画面は出さない（printer_driver.edit を差し替え）。プリンターは「Microsoft Print to PDF」を使い、
ユーザーの既定の設定が終わったあと元のままかも確かめる。
"""
import faulthandler
faulthandler.dump_traceback_later(120, exit=True)
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
os.environ["PDFVIEWER_SETTINGS_DIR"] = tempfile.mkdtemp()
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrintDialog, QPrinterInfo
from PySide6.QtWidgets import QApplication, QMessageBox

for n in ("question", "information", "warning", "critical"):
    setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
QPrintDialog.exec = lambda self: 0   # 念のため（Windows 標準の印刷画面も出さない）

from pdfviewer import print_dialog, printer_driver as pd
from pdfviewer.document import PdfDocument
from pdfviewer.settings import Settings

res = []


def check(name, cond):
    cond = bool(cond)
    res.append(cond)
    print(("OK " if cond else "NG ") + name, flush=True)


app = QApplication.instance() or QApplication(sys.argv)
NAME = "Microsoft Print to PDF"
if not pd.available or NAME not in QPrinterInfo.availablePrinterNames():
    print("SKIP: Windows の Microsoft Print to PDF がない")
    os._exit(0)

with pd._Printer(NAME) as p:
    before = pd._user_default(p)

calls = []


def fake_edit(name, hwnd, dm=None):
    calls.append((name, hwnd, pd.get_fields(dm)))
    return pd.set_fields(dm, orientation=2, copies=2, paper=QPageSize(QPageSize.PageSizeId.A3).windowsId() or 8)


pd.edit = fake_edit

s = Settings()
s.set("print_opts", {"printer": NAME, "orientation": "portrait", "paper": QPageSize(QPageSize.PageSizeId.A4).key()})
doc = PdfDocument.blank((595, 842), 2)
dlg = print_dialog.PrintDialog(doc, 0, [0], s, "test")
check("プリンターが選ばれている", dlg.printer_box.currentText() == NAME)
dlg._advanced()
check("ドライバーの設定画面を呼んだ", len(calls) == 1 and calls[0][0] == NAME and calls[0][1])
check("画面の設定（縦・1部）を渡した", calls and calls[0][2].get("orientation") == 1 and calls[0][2].get("copies") == 1)
check("向きが横になった", dlg.orient.currentData() == "landscape")
check("部数が 2", dlg.copies.value() == 2)
check("用紙が A3", dlg.paper_box.currentData() == QPageSize(QPageSize.PageSizeId.A3).key())
check("QPrinter も横", dlg.printer.pageLayout().orientation() == QPageLayout.Orientation.Landscape)
check("QPrinter はこのプリンター", dlg.printer.printerName() == NAME)

dlg._save_choices()
check("設定を覚えた", NAME in (s.get("print_devmodes") or {}))
dlg2 = print_dialog.PrintDialog(doc, 0, [0], s, "test")
check("次に開いたとき読み込む", dlg2._devmodes.get(NAME) == dlg._devmodes[NAME])

# 失敗したら Windows 標準の印刷画面へ
win = []
def bad_edit(*_a, **_k):
    raise OSError(5, "x")
pd.edit = bad_edit
dlg2._windows_dialog = lambda: win.append(1)
dlg2._advanced()
check("開けないときは Windows 標準の画面", win == [1])

with pd._Printer(NAME) as p:
    after = pd._user_default(p)
check("ユーザーの既定の設定は元のまま", before == after)

print(f"{sum(res)}/{len(res)}")
sys.exit(0 if all(res) else 1)   # os._exit だとプリンターの DLL の後片付けで落ちる
