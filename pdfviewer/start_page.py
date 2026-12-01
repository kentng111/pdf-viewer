"""ファイルを開いていないときの起動画面（最近使ったファイルを大きく表示）。"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QVBoxLayout, QWidget)

from . import APP_NAME
from .theme import app_icon, icon


class StartPage(QWidget):
    openRequested = Signal()            # 「ファイルを開く」ボタン
    fileRequested = Signal(str)         # 履歴のファイルをクリック
    removeRequested = Signal(str)       # 履歴から削除
    clearRequested = Signal()
    newRequested = Signal()             # 「PDF を新規作成」
    collectRequested = Signal()         # 「ページを集める」

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("start_page")

        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(56, 56))
        title = QLabel(APP_NAME)
        title.setObjectName("start_title")
        head = QHBoxLayout()
        head.addWidget(logo)
        head.addSpacing(10)
        head.addWidget(title)
        head.addStretch(1)

        self.open_btn = QPushButton(icon("DocumentOpen"), "  ファイルを開く  (Ctrl+O)")
        self.open_btn.setObjectName("start_open")
        self.open_btn.clicked.connect(self.openRequested)
        hint = QLabel("PDF をこのウィンドウにドラッグ＆ドロップしても開けます")
        hint.setObjectName("start_hint")
        btns = QHBoxLayout()
        btns.addWidget(self.open_btn)
        btns.addSpacing(12)
        btns.addWidget(hint)
        btns.addStretch(1)
        self.new_btn = QPushButton(icon("DocumentNew"), "  PDF を新規作成")
        self.new_btn.setObjectName("start_open")
        self.new_btn.clicked.connect(self.newRequested)
        self.collect_btn = QPushButton(icon("DocumentOpen"), "  ページを集める")
        self.collect_btn.setObjectName("start_open")
        self.collect_btn.clicked.connect(self.collectRequested)
        btns2 = QHBoxLayout()
        btns2.addWidget(self.new_btn)
        btns2.addSpacing(12)
        btns2.addWidget(self.collect_btn)
        btns2.addSpacing(12)
        hint2 = QLabel("白紙の PDF を作る / 複数の PDF のページをドラッグで行き来させて集める")
        hint2.setObjectName("start_hint")
        btns2.addWidget(hint2)
        btns2.addStretch(1)

        self.recent_label = QLabel("最近使ったファイル")
        f = self.recent_label.font()
        f.setPointSizeF(f.pointSizeF() * 1.15)
        f.setBold(True)
        self.recent_label.setFont(f)
        self.list = QListWidget()
        self.list.setIconSize(QSize(28, 28))
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)   # 長いパスは途中を「…」に
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setWordWrap(False)
        self.list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._activate)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.empty = QLabel("まだ履歴はありません")
        self.empty.setObjectName("start_hint")

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(14)
        col.addLayout(head)
        col.addLayout(btns)
        col.addLayout(btns2)
        col.addSpacing(18)
        col.addWidget(self.recent_label)
        col.addWidget(self.list, 1)
        col.addWidget(self.empty)
        col.addStretch(0)

        inner = QWidget()
        inner.setLayout(col)
        inner.setMaximumWidth(820)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(40, 36, 40, 24)
        outer.addStretch(1)
        outer.addWidget(inner, 10)
        outer.addStretch(1)

    def set_recent(self, paths: list[str]):
        self.list.clear()
        doc_icon = icon("DocumentNew")
        for p in paths:
            exists = os.path.exists(p)
            text = f"{os.path.basename(p)}\n{os.path.dirname(p)}"
            if not exists:
                text += "（見つかりません）"
            it = QListWidgetItem(doc_icon, text)
            it.setData(Qt.ItemDataRole.UserRole, p)
            it.setToolTip(p)
            if not exists:
                it.setForeground(self.palette().placeholderText())
            self.list.addItem(it)
        self.list.setVisible(bool(paths))
        self.empty.setVisible(not paths)

    def _activate(self, item: QListWidgetItem):
        self.fileRequested.emit(item.data(Qt.ItemDataRole.UserRole))

    def _menu(self, pos):
        item = self.list.itemAt(pos)
        m = QMenu(self)
        if item:
            path = item.data(Qt.ItemDataRole.UserRole)
            m.addAction("開く", lambda: self.fileRequested.emit(path))
            m.addAction("履歴から削除", lambda: self.removeRequested.emit(path))
            m.addSeparator()
        m.addAction("履歴をすべて消去", self.clearRequested.emit)
        m.exec(self.list.viewport().mapToGlobal(pos))
