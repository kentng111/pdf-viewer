"""起動の振り分け: 2回目の起動は、ファイルパスを既存のウィンドウに渡して終了する。

- 最初に起動したウィンドウ（primary）は共通の名前で待ち受ける
- どのウィンドウも、自分のプロセス番号つきの名前でも待ち受ける
- 仮想デスクトップ: 今見ているデスクトップにこのアプリのウィンドウがあれば、そこ（いちばん手前）へ渡す。
  別のデスクトップにしかなければ、起動したプロセスが新しいウィンドウになる（`route_files`）
"""
from __future__ import annotations

import getpass
import hashlib
import json
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from . import vdesktop

SENT, NEW_WINDOW, PRIMARY = "sent", "new_window", "primary"


def _server_name(pid: int | None = None) -> str:
    user = hashlib.sha1(getpass.getuser().encode("utf-8", "replace")).hexdigest()[:10]
    return f"pdf-viewer-{user}" + (f"-{pid}" if pid else "")


def _allow_foreground() -> None:
    try:  # 既存ウィンドウが前面に出られるよう許可する（Windows のフォーカス制限対策）
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass


def _send(name: str, files: list[str] | None) -> bool:
    """name で待ち受けているプロセスにつながれば True。files が None なら何も送らない（確認だけ）。"""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(400):
        return False
    if files is not None:
        _allow_foreground()
        sock.write(json.dumps(files).encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(1000)
    return True


def send_to_running(files: list[str]) -> bool:
    """最初に起動したウィンドウがあればファイルを渡して True。なければ False。"""
    return _send(_server_name(), files)


def route_files(files: list[str]) -> str:
    """起動したときのファイルの行き先を決める。
    SENT = 既存のウィンドウに渡した（このプロセスは終わる）/ NEW_WINDOW = 新しいウィンドウとして開く /
    PRIMARY = ほかに起動していない（最初のウィンドウとして開く）。"""
    pids = vdesktop.app_window_pids(current_only=True)
    if pids is None:          # 仮想デスクトップを調べられない: これまでどおり最初のウィンドウへ
        return SENT if send_to_running(files) else PRIMARY
    for pid in pids:
        if _send(_server_name(pid), files):
            return SENT
    if _send(_server_name(), None):       # 最初のウィンドウは別のデスクトップにある
        return NEW_WINDOW
    return PRIMARY


class InstanceServer(QObject):
    filesReceived = Signal(list)

    def __init__(self, parent=None, primary: bool = True):
        super().__init__(parent)
        self._servers = []
        names = [_server_name(os.getpid())] + ([_server_name()] if primary else [])
        for name in names:
            srv = QLocalServer(self)
            srv.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
            QLocalServer.removeServer(name)
            srv.listen(name)
            srv.newConnection.connect(lambda s=srv: self._on_connection(s))
            self._servers.append(srv)

    def _on_connection(self, server: QLocalServer):
        while server.hasPendingConnections():
            sock = server.nextPendingConnection()
            buf = bytearray()
            sock.readyRead.connect(lambda s=sock, b=buf: b.extend(bytes(s.readAll())))
            sock.disconnected.connect(lambda s=sock, b=buf: self._finish(s, b))

    def _finish(self, sock: QLocalSocket, buf: bytearray):
        buf.extend(bytes(sock.readAll()))
        sock.deleteLater()
        if not buf:           # 起動しているかの確認だけ（何もしない）
            return
        try:
            files = json.loads(buf.decode("utf-8"))
        except ValueError:
            files = []
        if isinstance(files, list):
            self.filesReceived.emit([f for f in files if isinstance(f, str)])
