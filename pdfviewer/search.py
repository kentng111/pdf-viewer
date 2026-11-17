"""テキスト検索: 検索バー・検索エンジン（少しずつ進めて UI を止めない）・結果一覧。"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QToolButton, QWidget)

from .document import PdfDocument
from .theme import icon


class SearchEngine(QObject):
    """全ページを順に検索する。1回のタイマーで約30msだけ進めるので大きな PDF でも固まらない。"""
    hitsAdded = Signal(int)      # 追加された件数
    finished = Signal()
    progress = Signal(int, int)  # (検索済みページ数, 全ページ数)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self.text = ""
        self.hits: list[tuple[int, object, str]] = []   # (ページ, 矩形, 文脈)
        self.by_page: dict[int, list] = {}
        self._next = 0
        self.done = True
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._step)

    def start(self, doc: PdfDocument, text: str):
        self.doc, self.text = doc, text
        self.hits, self.by_page = [], {}
        self._next = 0
        self.done = not text
        if text:
            self._timer.start()
        else:
            self.finished.emit()

    def stop(self):
        self._timer.stop()
        self.done = True
        self.text = ""
        self.hits, self.by_page = [], {}

    def _step(self):
        if self.done or not self.doc:
            return
        n = self.doc.page_count
        start, added = time.perf_counter(), 0
        while self._next < n and time.perf_counter() - start < 0.03:
            i = self._next
            self._next += 1
            res = self.doc.search_page(i, self.text)
            if res:
                self.by_page[i] = [r for r, _ in res]
                self.hits.extend((i, r, ctx) for r, ctx in res)
                added += len(res)
        self.progress.emit(self._next, n)
        if added:
            self.hitsAdded.emit(added)
        if self._next < n:
            self._timer.start()
        else:
            self.done = True
            self.finished.emit()


class SearchBar(QWidget):
    """ビューの上に出る検索欄。Enter で次、Shift+Enter で前、Esc で閉じる。"""
    searchRequested = Signal(str)
    nextRequested = Signal()
    prevRequested = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("search_bar")
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("ページ内を検索（Enter で次、Shift+Enter で前）")
        self.edit.setClearButtonEnabled(True)
        self.edit.setMinimumWidth(260)
        self.edit.returnPressed.connect(self._enter)
        self._debounce = QTimer(self, singleShot=True, interval=350)
        self._debounce.timeout.connect(lambda: self.searchRequested.emit(self.edit.text()))
        self.edit.textEdited.connect(lambda _t: self._debounce.start())
        self.status = QLabel("")
        b_prev = QToolButton(self)
        b_prev.setIcon(icon("GoUp"))
        b_prev.setToolTip("前を検索 (Shift+F3)")
        b_prev.clicked.connect(self.prevRequested)
        b_next = QToolButton(self)
        b_next.setIcon(icon("GoDown"))
        b_next.setToolTip("次を検索 (F3)")
        b_next.clicked.connect(self.nextRequested)
        b_close = QToolButton(self)
        b_close.setIcon(icon("WindowClose"))
        b_close.setToolTip("閉じる (Esc)")
        b_close.clicked.connect(self.close_bar)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.addWidget(self.edit)
        lay.addWidget(b_prev)
        lay.addWidget(b_next)
        lay.addWidget(self.status)
        lay.addStretch(1)
        lay.addWidget(b_close)
        esc = QShortcut(QKeySequence("Esc"), self, self.close_bar)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)

    def open_bar(self, text: str | None = None):
        self.show()
        if text:
            self.edit.setText(text)
        self.edit.setFocus()
        self.edit.selectAll()

    def close_bar(self):
        self.hide()
        self.closed.emit()

    def _enter(self):
        from PySide6.QtWidgets import QApplication
        if self._debounce.isActive():   # 入力直後の Enter はすぐ検索
            self._debounce.stop()
            self.searchRequested.emit(self.edit.text())
            return
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.prevRequested.emit()
        else:
            self.nextRequested.emit()


class SearchResultsPanel(QListWidget):
    """サイドバーの「検索」タブ: ヒット一覧（ページ番号と前後の文字列）。"""
    hitActivated = Signal(int)   # SearchEngine.hits のインデックス

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWordWrap(True)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setUniformItemSizes(False)
        self.itemClicked.connect(lambda it: self.hitActivated.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.itemActivated.connect(lambda it: self.hitActivated.emit(it.data(Qt.ItemDataRole.UserRole)))
        self.show_placeholder("Ctrl+F で検索すると、ここに結果が並びます")

    def show_placeholder(self, text: str):
        self.clear()
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        self.addItem(it)
        self._placeholder = True

    def append_hits(self, hits, start: int, labels):
        if getattr(self, "_placeholder", False):
            self.clear()
            self._placeholder = False
        for k in range(start, len(hits)):
            page, _r, ctx = hits[k]
            label = labels(page)
            head = f"{page + 1}" + (f" ({label})" if label and label != str(page + 1) else "")
            it = QListWidgetItem(f"{head} ページ\n{ctx}")
            it.setData(Qt.ItemDataRole.UserRole, k)
            self.addItem(it)

    def select_hit(self, k: int):
        if 0 <= k < self.count() and not getattr(self, "_placeholder", False):
            self.blockSignals(True)
            self.setCurrentRow(k)
            self.blockSignals(False)
            self.scrollToItem(self.item(k))
