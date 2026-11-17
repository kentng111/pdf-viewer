"""コマンドパレット（U05）: 機能名を打って実行する（Ctrl+K）。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QVBoxLayout)

ROLE = Qt.ItemDataRole.UserRole


def _norm(s: str) -> str:
    # ひらがな → カタカナ、英字は小文字（「ほぞん」でも「保存」は出ないが、「ぺーじ」で「ページ」は出る）
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in s.lower())


def score(query: str, text: str) -> int | None:
    """一致の度合い（小さいほど上）。一致しなければ None。"""
    q, t = _norm(query), _norm(text)
    if not q:
        return 0
    if t.startswith(q):
        return 0
    k = t.find(q)
    if k >= 0:
        return 1 + k
    words = q.split()
    if len(words) > 1 and all(w in t for w in words):
        return 50
    it = iter(t)                      # 文字が順に含まれていればゆるく一致
    if all(c in it for c in q.replace(" ", "")):
        return 100
    return None


class CommandPalette(QDialog):
    """entries: [(表示名, QIcon, ショートカット文字列, 実行する関数, 有効か)]"""

    def __init__(self, entries: list, parent=None):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.entries = entries
        self.setMinimumWidth(560)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("機能を検索して Enter（例: 回転、白黒、しおり、印刷）")
        self.edit.textChanged.connect(self._fill)
        self.list = QListWidget()
        self.list.setIconSize(QSize(20, 20))
        self.list.itemActivated.connect(self._run)
        self.hint = QLabel("↑↓ で選択、Enter で実行、Esc で閉じる")
        self.hint.setStyleSheet("color: palette(placeholder-text);")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.addWidget(self.edit)
        lay.addWidget(self.list)
        lay.addWidget(self.hint)
        self.setStyleSheet("CommandPalette { border: 1px solid palette(mid); background: palette(window); }")
        self._fill()

    def _fill(self, *_a):
        q = self.edit.text().strip()
        scored = []
        for n, e in enumerate(self.entries):
            sc = score(q, e[0])
            if sc is not None:
                scored.append((sc, n, e))
        scored.sort(key=lambda t: (t[0], t[1]))
        self.list.clear()
        for _sc, _n, (label, icon, sc_text, fn, enabled) in scored[:60]:
            it = QListWidgetItem(icon, f"{label}" + (f"    {sc_text}" if sc_text else ""))
            it.setData(ROLE, fn)
            if not enabled:
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.list.addItem(it)
        for i in range(self.list.count()):
            if self.list.item(i).flags() & Qt.ItemFlag.ItemIsEnabled:
                self.list.setCurrentRow(i)
                break
        self.list.setFixedHeight(min(420, max(60, self.list.sizeHintForRow(0) * min(12, self.list.count()) + 8)))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
            self.list.setFocus()
            self.list.keyPressEvent(e)
            self.edit.setFocus()
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            it = self.list.currentItem()
            if it is not None:
                self._run(it)
            return
        if e.key() == Qt.Key.Key_Escape:
            self.reject()
            return
        super().keyPressEvent(e)

    def _run(self, it):
        if not it.flags() & Qt.ItemFlag.ItemIsEnabled:
            return
        fn = it.data(ROLE)
        self.accept()
        if fn:
            fn()

    def popup(self, anchor_widget):
        g = anchor_widget.geometry()
        top = anchor_widget.mapToGlobal(g.topLeft() - g.topLeft())
        self.move(top.x() + (g.width() - self.width()) // 2, top.y() + 60)
        self.show()
        self.edit.setFocus()
        return self
