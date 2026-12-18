"""起動エントリポイント: python main.py [PDFファイル]"""
from __future__ import annotations

import datetime
import os
import sys
import traceback

if len(sys.argv) == 5 and sys.argv[1] == "--thumbnail" and sys.argv[4].isdigit():
    # エクスプローラーのサムネイル用（画面は出さず、PySide6 も読み込まない）
    from pdfviewer.thumb_cli import run as _thumbnail
    sys.exit(_thumbnail(sys.argv[2], sys.argv[3], int(sys.argv[4])))

from PySide6.QtCore import QLibraryInfo, Qt, QTranslator
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from pdfviewer import APP_NAME, theme
from pdfviewer.main_window import MainWindow
from pdfviewer.settings import Settings
from pdfviewer.single_instance import NEW_WINDOW, SENT, InstanceServer, route_files


def app_dir() -> str:
    """exe 化したときは exe のある場所、.py 実行時はこのファイルの場所。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def install_excepthook() -> None:
    """想定外のエラーを error.log に記録し、ダイアログで知らせる（落ちずに続行）。"""
    log_path = os.path.join(app_dir(), "error.log")

    def hook(etype, value, tb):
        text = "".join(traceback.format_exception(etype, value, tb))
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"\n=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S} ===\n{text}")
        except OSError:
            pass
        sys.__stderr__ and sys.__stderr__.write(text)
        if QApplication.instance():
            QMessageBox.critical(None, APP_NAME,
                                 f"予期しないエラーが発生しました。\n\n{etype.__name__}: {value}\n\n"
                                 f"詳細: {log_path}")

    sys.excepthook = hook


def option_values(args: list[str]) -> dict:
    """--名前=値 の形の引数を辞書にする（--carry / --as / --page / --pos）。"""
    out = {}
    for a in args:
        if a.startswith("--") and "=" in a:
            k, v = a[2:].split("=", 1)
            out[k] = v
    return out


def main() -> int:
    install_excepthook()
    # 125%/150% などの拡大率でも整数に丸めずに描画（Qt6 の既定だが明示）
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    files = [os.path.abspath(a) for a in sys.argv[1:] if not a.startswith("-")]
    # すでに起動していれば、今のデスクトップにあるウィンドウにファイルを渡して終了。
    # 別の仮想デスクトップにしかなければ、このプロセスが新しいウィンドウになる（--new-window と同じ扱い）
    new_window = "--new-window" in sys.argv
    if not new_window:
        route = route_files(files)
        if route == SENT:
            return 0
        new_window = route == NEW_WINDOW
    theme.setup_style(app)
    # Qt 標準のボタン（保存・破棄・キャンセル・閉じる など）を日本語に
    translator = QTranslator(app)
    if translator.load("qtbase_ja", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    win = MainWindow(Settings())
    win.primary = not new_window
    server = InstanceServer(app, primary=win.primary)   # どのウィンドウもファイルを受け取れる
    server.filesReceived.connect(win.receive_files)
    server.has_file = win.has_open_file    # ほかの起動から「このファイルを開いているか」を答える
    opts = option_values(sys.argv[1:])
    if "pos" in opts:            # タブをウィンドウの外へドラッグして開いたとき: 離した場所に出す
        try:
            x, y = (int(v) for v in opts["pos"].split(","))
            win.setWindowState(Qt.WindowState.WindowNoState)
            win.move(max(0, x - 200), max(0, y - 20))
        except ValueError:
            pass
    win.show()
    if win.primary:
        win.restore_session()    # 前回開いていたタブ
    page = int(opts["page"]) if opts.get("page", "").isdigit() else None
    if "carry" in opts:          # 別のウィンドウから、編集中の内容ごと移ってきた
        win.open_carried(opts["carry"], opts.get("as") or None, page)
    if files:
        win.open_files(files)
        if page is not None and win.current_tab() is not None:
            win.current_tab().view.restore_state(page, win.current_tab().view.fit_mode(),
                                                 win.current_tab().view.zoom_percent())
    from PySide6.QtCore import QTimer
    QTimer.singleShot(300, win.check_recovery)
    QTimer.singleShot(2000, win._startup_update_check)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
