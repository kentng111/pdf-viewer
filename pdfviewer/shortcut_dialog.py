"""ショートカットのカスタマイズ（U06）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHBoxLayout,
                               QHeaderView, QKeySequenceEdit, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from . import APP_NAME

NATIVE = QKeySequence.SequenceFormat.NativeText


# 変えられない固定のキー（ページ表示）。一覧に見せ、割り当てるときの重複の確認にも使う
FIXED_KEYS = [
    ("J", "下へスクロール"), ("K", "上へスクロール"), ("H", "左へスクロール"), ("L", "右へスクロール"),
    ("N", "次のページ"), ("P", "前のページ"),
    ("Space", "1画面ぶん下へ"), ("Shift+Space", "1画面ぶん上へ"),
    ("PgDown", "1画面ぶん下へ / 次のページ"), ("PgUp", "1画面ぶん上へ / 前のページ"),
    ("Home", "最初のページ"), ("End", "最後のページ"),
    ("Left", "前のページ（右綴じは次）"), ("Right", "次のページ（右綴じは前）"),
    ("Ctrl+A", "このページの文字をすべて選択"), ("Esc", "選択の解除"),
    ("Ctrl+Alt+1〜9", "お気に入りの位置へ移動"),
]

# 同じ名前が複数のグループにあるものに、分類を付ける（「通常」→「ページの色: 通常」）
GROUP_LABELS = {"tool_": "ツール", "layout_": "ページの並べ方", "color_": "ページの色", "theme_": "テーマ"}


def display_label(key: str, action) -> str:
    base = action.text().replace("&", "").split("：")[0].rstrip(".")
    for prefix, group in GROUP_LABELS.items():
        if key.startswith(prefix):
            return f"{group}: {base}"
    return base


def seq_text(seqs) -> str:
    return "、".join(s.toString(NATIVE) for s in seqs if not s.isEmpty())


class ShortcutDialog(QDialog):
    """actions: {id: QAction}、defaults: {id: [QKeySequence]}、current: {id: [QKeySequence]}"""

    def __init__(self, actions: dict, defaults: dict, current: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ショートカットのカスタマイズ")
        self.resize(760, 600)
        self.actions = actions
        self.defaults = defaults
        self.current = {k: list(v) for k, v in current.items()}

        self.filter = QLineEdit()
        self.filter.setPlaceholderText("機能名やキー（初期設定のキーも）で絞り込み（例: 保存、Ctrl+S）")
        self.filter.textChanged.connect(self._fill)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["機能", "ショートカット", "初期設定"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.currentCellChanged.connect(lambda *_a: self._on_row())

        self.key_edit = QKeySequenceEdit()
        self.key_edit.setMaximumSequenceLength(1)
        b_set = QPushButton("置き換える")
        b_set.setToolTip("この機能のキーを、入力したキー1つにします")
        b_set.clicked.connect(self._assign)
        b_add = QPushButton("追加する")
        b_add.setToolTip("この機能に、入力したキーを増やします（1つの機能に複数のキーを使えます）")
        b_add.clicked.connect(lambda: self._assign(add=True))
        b_clear = QPushButton("なしにする")
        b_clear.clicked.connect(self._clear)
        b_default = QPushButton("初期設定に戻す")
        b_default.clicked.connect(self._default)
        self.info = QLabel("一覧から機能を選び、下の欄でキーを押して「置き換える」か「追加する」（灰色の行は変えられない固定のキーです）")
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: palette(placeholder-text);")
        row = QHBoxLayout()
        row.addWidget(QLabel("新しいキー:"))
        row.addWidget(self.key_edit, 1)
        for b in (b_set, b_add, b_clear, b_default):
            row.addWidget(b)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                               | QDialogButtonBox.StandardButton.RestoreDefaults)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        reset = box.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        reset.setText("すべて初期設定に戻す")
        reset.clicked.connect(self._reset_all)
        lay = QVBoxLayout(self)
        lay.addWidget(self.filter)
        lay.addWidget(self.table, 1)
        lay.addLayout(row)
        lay.addWidget(self.info)
        lay.addWidget(box)
        self._fill()

    def _label(self, key: str) -> str:
        return display_label(key, self.actions[key])

    def _fill(self, *_a):
        q = self.filter.text().strip().lower()
        sel = self._key()
        self.table.setRowCount(0)
        for key in sorted(self.actions, key=lambda k: self._label(k)):
            label = self._label(key)
            cur, dft = seq_text(self.current.get(key, [])), seq_text(self.defaults.get(key, []))
            if q and q not in label.lower() and q not in cur.lower() and q not in dft.lower():
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            it = QTableWidgetItem(self.actions[key].icon(), label)
            it.setData(Qt.ItemDataRole.UserRole, key)
            self.table.setItem(r, 0, it)
            c = QTableWidgetItem(cur)
            if cur != dft:
                f = c.font()
                f.setBold(True)
                c.setFont(f)
            self.table.setItem(r, 1, c)
            self.table.setItem(r, 2, QTableWidgetItem(dft))
            if key == sel:
                self.table.selectRow(r)
        gray = self.palette().color(self.palette().ColorRole.PlaceholderText)
        for keytext, desc in FIXED_KEYS:                    # 固定のキー（選べない・変えられない）
            if q and q not in desc.lower() and q not in keytext.lower():
                continue
            r = self.table.rowCount()
            self.table.insertRow(r)
            for c, text in enumerate((desc + "（固定）", keytext, keytext)):
                it = QTableWidgetItem(text)
                it.setFlags(Qt.ItemFlag.NoItemFlags)
                it.setForeground(gray)
                self.table.setItem(r, c, it)

    def _key(self):
        r = self.table.currentRow()
        it = self.table.item(r, 0) if r >= 0 else None
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _on_row(self):
        key = self._key()
        if key:
            seqs = self.current.get(key, [])
            self.key_edit.setKeySequence(seqs[0] if seqs else QKeySequence())

    def _assign(self, _checked=False, add: bool = False):
        key = self._key()
        seq = self.key_edit.keySequence()
        if not key or seq.isEmpty():
            return
        text = seq.toString()
        for keytext, desc in FIXED_KEYS:                    # 固定のキーと同じなら確認する
            if text.lower() == keytext.lower():
                r = QMessageBox.question(self, APP_NAME,
                                         f"{seq.toString(NATIVE)} は固定の操作「{desc}」で使われています。\n"
                                         "割り当てると、その操作より優先されることがあります。割り当てますか？")
                if r != QMessageBox.StandardButton.Yes:
                    return
                break
        for other, seqs in self.current.items():          # 同じキーを使っている機能があれば確認
            if other != key and any(s.matches(seq) == QKeySequence.SequenceMatch.ExactMatch for s in seqs):
                r = QMessageBox.question(self, APP_NAME,
                                         f"{seq.toString(NATIVE)} は「{self._label(other)}」で使われています。\n"
                                         "そちらを外して、この機能に割り当てますか？")
                if r != QMessageBox.StandardButton.Yes:
                    return
                self.current[other] = [s for s in seqs if s.matches(seq) != QKeySequence.SequenceMatch.ExactMatch]
        if add:
            have = self.current.get(key, [])
            if not any(x.matches(seq) == QKeySequence.SequenceMatch.ExactMatch for x in have):
                have = have + [seq]
            self.current[key] = have
        else:
            self.current[key] = [seq]
        self.info.setText(f"「{self._label(key)}」に {seq.toString(NATIVE)} を{'追加' if add else '割り当て'}ました")
        self._fill()

    def _clear(self):
        key = self._key()
        if key:
            self.current[key] = []
            self._fill()

    def _default(self):
        key = self._key()
        if key:
            self.current[key] = list(self.defaults.get(key, []))
            self._fill()

    def _reset_all(self):
        self.current = {k: list(v) for k, v in self.defaults.items()}
        self._fill()

    def overrides(self) -> dict:
        """初期設定と違うものだけ {id: "キー;キー"}（空文字はショートカットなし）。"""
        out = {}
        for key, seqs in self.current.items():
            if seq_text(seqs) != seq_text(self.defaults.get(key, [])):
                out[key] = ";".join(s.toString() for s in seqs)
        return out
