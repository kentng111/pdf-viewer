r"""画面の自動テスト（画面は出さない）: 電子署名。実行例（作業フォルダで）:
  set QT_QPA_PLATFORM=offscreen
  .venv\Scripts\python -u tests\gui\gui18_sign.py [作業用の一時フォルダ]
最後に OK / NG の一覧を表示する。ダイアログはすべて差し替えてあり、設定も一時フォルダに書く。"""
import os
import shutil
import sys
import tempfile

SP = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="pdf1gui_")
os.environ["PDFVIEWER_SETTINGS_DIR"] = SP + r"\settings18"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
import pymupdf as fitz
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from pdfviewer import sign, sign_dialog, theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings

D = SP + r"\p18"
shutil.rmtree(D, ignore_errors=True)
os.makedirs(D)
src = rf"{D}\doc.pdf"
out = rf"{D}\doc_signed.pdf"
pfx = rf"{D}\me.pfx"
d = fitz.open()
for i in range(2):
    d.new_page().insert_text((72, 100), f"Page{i + 1}", fontsize=14)
d.save(src)
d.close()
sign.create_self_signed_pfx(pfx, "secret1", "Tester")

infos = []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2]))
QMessageBox.warning = staticmethod(lambda *a, **k: infos.append(a[2]))


def _answer_yes(self):           # 閉じるときの「タブをすべて閉じて終了しますか？」（box.exec）で止まらないように
    for b in self.buttons():
        if b.text() == "はい":
            b.click()
    return 0


QMessageBox.exec = _answer_yes
state = {"save": out}
QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (state["save"], ""))


def fake_exec(self):
    self.pfx.setText(pfx)
    self.pw.setText(state.get("pw", "secret1"))
    self.reason.setText("確認")
    self.visible.setChecked(True)
    return True


sign_dialog.SignDialog.exec = fake_exec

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


@s
def _():
    w.open_file(src)


@s
def _():
    t = tab()
    chk(w.a_sign.text() and w.a_verify_sig.text(), "sign actions exist")
    t.doc.delete([0])                      # 編集してから署名（編集内容が署名される）
    w.a_sign.trigger()
    chk(os.path.exists(out), f"signed file written {infos}")
    r = fitz.open(out)
    chk(r.page_count == 1 and "Page2" in r[0].get_text(), "signed file has the edited content")
    r.close()
    v = sign.verify(out)
    chk(len(v) == 1 and v[0].intact, "signature is intact")
    chk(w.settings.get("sign_pfx") == pfx, "certificate path remembered")
    chk(t.doc.is_modified and t.doc.page_count == 1, "open document untouched (still modified)")
    infos.clear()
    w.a_verify_sig.trigger()                # 保存前のファイル: 署名なし
    chk(len(infos) == 1 and "署名がありません" in infos[0], f"no-signature message: {infos}")


@s
def _():
    infos.clear()
    state["pw"] = "wrong"
    state["save"] = rf"{D}\other.pdf"
    w.a_sign.trigger()
    chk(len(infos) == 1 and "証明書を開けません" in infos[0] and not os.path.exists(state["save"]),
        f"wrong password -> message, no file: {infos}")
    # 署名済みファイルを開いて確認
    w.open_file(out)


@s
def _():
    infos.clear()
    w.a_verify_sig.trigger()
    chk(len(infos) == 1 and "有効" in infos[0] and "Tester" in infos[0], f"verify dialog text: {infos}")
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
os._exit(0)
