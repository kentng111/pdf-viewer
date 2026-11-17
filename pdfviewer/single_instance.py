"""単一インスタンス: 2回目の起動はファイルパスを既存ウィンドウに渡して終了する。"""
from __future__ import annotations

import getpass
import hashlib
import json

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def _server_name() -> str:
    user = hashlib.sha1(getpass.getuser().encode("utf-8", "replace")).hexdigest()[:10]
    return f"pdf-viewer-{user}"


def send_to_running(files: list[str]) -> bool:
    """起動済みのインスタンスがあればファイルを渡して True。なければ False。"""
    sock = QLocalSocket()
    sock.connectToServer(_server_name())
    if not sock.waitForConnected(400):
        return False
    try:  # 既存ウィンドウが前面に出られるよう許可する（Windows のフォーカス制限対策）
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass
    sock.write(json.dumps(files).encode("utf-8"))
    sock.flush()
    sock.waitForBytesWritten(1000)
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(1000)
    return True


class InstanceServer(QObject):
    filesReceived = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(_server_name())
        self._server.listen(_server_name())
        self._server.newConnection.connect(self._on_connection)

    def _on_connection(self):
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            buf = bytearray()
            sock.readyRead.connect(lambda s=sock, b=buf: b.extend(bytes(s.readAll())))
            sock.disconnected.connect(lambda s=sock, b=buf: self._finish(s, b))

    def _finish(self, sock: QLocalSocket, buf: bytearray):
        buf.extend(bytes(sock.readAll()))
        sock.deleteLater()
        try:
            files = json.loads(buf.decode("utf-8")) if buf else []
        except ValueError:
            files = []
        self.filesReceived.emit([f for f in files if isinstance(f, str)])
