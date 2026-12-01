"""注釈ツールウィンドウ: 注釈のツール（ペン・図形・計測・レーザーなど）と色・太さを1つの小さな別ウィンドウにまとめる。

メインのツールバーの「注釈ツールを表示 / 非表示」で出し入れする。ウィンドウは画面のどこにでも動かせる
（メインウィンドウの前に出る）。×で閉じると非表示になる。
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QToolButton, QVBoxLayout,
                               QWidget)

COLUMNS = 5


class AnnotToolWindow(QWidget):
    closed = Signal()               # ×で閉じられた
    moved = Signal(object)          # 動かした後の位置 (x, y)

    def __init__(self, parent: QWidget):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.WindowTitleHint
                         | Qt.WindowType.WindowCloseButtonHint | Qt.WindowType.CustomizeWindowHint)
        self.setWindowTitle("注釈ツール")
        self._icon = QSize(24, 24)
        self._buttons: list[QToolButton] = []
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(8, 6, 8, 8)
        self._lay.setSpacing(4)
        self._move_timer = QTimer(self, singleShot=True, interval=400)     # 動かし終わってから通知
        self._move_timer.timeout.connect(lambda: self.moved.emit((self.x(), self.y())))

    # ---- 部品の追加
    def add_title(self, text: str) -> None:
        if self._lay.count():
            line = QFrame(self)
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            self._lay.addWidget(line)
        lab = QLabel(text, self)
        lab.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
        self._lay.addWidget(lab)

    def make_button(self, action: QAction) -> QToolButton:
        b = QToolButton(self)
        b.setDefaultAction(action)
        b.setAutoRaise(True)
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        b.setIconSize(self._icon)
        self._buttons.append(b)
        return b

    def add_actions(self, actions: list[QAction], cols: int = COLUMNS) -> dict:
        """ボタンを格子に並べる。{action: ボタン} を返す（メニューを付けたいときなどに使う）。"""
        grid = QGridLayout()
        grid.setSpacing(2)
        out = {}
        for k, a in enumerate(actions):
            b = self.make_button(a)
            out[a] = b
            grid.addWidget(b, k // cols, k % cols)
        grid.setColumnStretch(cols, 1)
        self._lay.addLayout(grid)
        return out

    def add_row(self, *items) -> None:
        """文字（str）とウィジェット・ボタンを横に並べる。"""
        row = QHBoxLayout()
        row.setSpacing(4)
        for it in items:
            row.addWidget(QLabel(it, self) if isinstance(it, str) else it)
        row.addStretch(1)
        self._lay.addLayout(row)

    # ---- アイコンの大きさ（メインのツールバーと同じにする）
    def setIconSize(self, size: QSize) -> None:
        self._icon = QSize(size)
        for b in self._buttons:
            b.setIconSize(self._icon)

    def iconSize(self) -> QSize:
        return QSize(self._icon)

    # ---- 閉じる・動かす
    def closeEvent(self, e):
        e.accept()
        self.closed.emit()

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible():
            self._move_timer.start()
