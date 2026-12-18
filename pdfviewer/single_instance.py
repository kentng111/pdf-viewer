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
import time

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


def _ask_open(name: str, files: list[str]) -> list[bool] | None:
    """name のプロセスに、files をそれぞれ開いているか尋ねる。答えがなければ None。"""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(400):
        return None
    sock.write(b"?" + json.dumps(files).encode("utf-8") + b"\n")
    sock.flush()
    buf = bytearray()
    end = time.monotonic() + 1.5
    while b"\n" not in buf and time.monotonic() < end:
        if not sock.waitForReadyRead(300) and sock.state() != QLocalSocket.LocalSocketState.ConnectedState:
            break
        buf.extend(bytes(sock.readAll()))
    sock.disconnectFromServer()
    try:
        ans = json.loads(bytes(buf).split(b"\n", 1)[0].decode("utf-8"))
    except ValueError:
        return None
    if isinstance(ans, list) and len(ans) == len(files):
        return [bool(a) for a in ans]
    return None


def _send_to_holders(files: list[str]) -> list[str]:
    """ほかのウィンドウですでに開いているファイルは、そのウィンドウへ渡す（デスクトップを問わない）。
    開いている内容（保存していない編集を含む）を優先するため。渡せなかった残りを返す。"""
    if not files:
        return files
    pids = vdesktop.app_window_pids(current_only=False)
    rest = list(files)
    for pid in pids or []:
        if not rest:
            break
        held = _ask_open(_server_name(pid), rest)
        if not held or not any(held):
            continue
        mine = [f for f, h in zip(rest, held) if h]
        if _send(_server_name(pid), mine):
            rest = [f for f, h in zip(rest, held) if not h]
    return rest


def route_files(files: list[str]) -> str:
    """起動したときのファイルの行き先を決める。
    SENT = 既存のウィンドウに渡した（このプロセスは終わる）/ NEW_WINDOW = 新しいウィンドウとして開く /
    PRIMARY = ほかに起動していない（最初のウィンドウとして開く）。
    すでにほかのウィンドウで開いているファイルはそこへ渡し、files から取り除く（files を書き換える）。"""
    if files:
        rest = _send_to_holders(files)
        if not rest:
            return SENT
        files[:] = rest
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
        self.has_file = lambda path: False   # このプロセスでそのファイルを開いているか（MainWindow が差し替える）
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
            sock.readyRead.connect(lambda s=sock, b=buf: self._read(s, b))
            sock.disconnected.connect(lambda s=sock, b=buf: self._finish(s, b))
            if sock.bytesAvailable():     # つなぐ前に届いていた分
                self._read(sock, buf)

    def _read(self, sock: QLocalSocket, buf: bytearray):
        buf.extend(bytes(sock.readAll()))
        if buf.startswith(b"?") and b"\n" in buf:     # 「このファイルを開いているか」の問い合わせ
            try:
                files = json.loads(bytes(buf[1:]).split(b"\n", 1)[0].decode("utf-8"))
            except ValueError:
                files = []
            ans = []
            for f in files if isinstance(files, list) else []:
                try:
                    ans.append(bool(isinstance(f, str) and self.has_file(f)))
                except Exception:
                    ans.append(False)
            sock.write(json.dumps(ans).encode("utf-8") + b"\n")
            sock.flush()

    def _finish(self, sock: QLocalSocket, buf: bytearray):
        buf.extend(bytes(sock.readAll()))
        sock.deleteLater()
        if not buf or buf.startswith(b"?"):   # 起動の確認・問い合わせだけ（何も開かない）
            return
        try:
            files = json.loads(buf.decode("utf-8"))
        except ValueError:
            files = []
        if isinstance(files, list):
            self.filesReceived.emit([f for f in files if isinstance(f, str)])
