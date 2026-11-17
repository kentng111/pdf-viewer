"""メニューの中身の並べ替え。

各メニューの項目に名前（id）を付けて、設定に保存した並びどおりにメニューを組み直す。
  - 項目: "a:表示名" / 小メニュー: "m:表示名" / 区切り線: "|"
  - 同じ名前が同じメニューに複数あるときは "#2", "#3" … を付ける
設定にない項目（アプリの更新で増えたもの）は、末尾に足す。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
                               QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QPushButton, QVBoxLayout)

SEP = "|"
ROLE = Qt.ItemDataRole.UserRole


def menu_key(title: str) -> str:
    """「ファイル(&F)」→「ファイル」。"""
    t = title.replace("&&", "\0")
    i = t.find("(&")
    if i >= 0:
        t = t[:i]
    return t.replace("&", "").replace("\0", "&")


def _label(a: QAction) -> str:
    t = a.text().split("\t")[0].replace("&&", "\0").replace("&", "").replace("\0", "&")
    return t


def snapshot(menu: QMenu) -> list[tuple[str, QAction | None]]:
    """メニューの今の中身を (id, QAction) で返す。区切り線の QAction は None。"""
    out, seen = [], {}
    for a in menu.actions():
        if a.isSeparator():
            out.append((SEP, None))
            continue
        base = ("m:" if a.menu() is not None else "a:") + _label(a)
        n = seen.get(base, 0) + 1
        seen[base] = n
        out.append((base if n == 1 else f"{base}#{n}", a))
    return out


def ordered(default: list[tuple[str, QAction | None]], saved: list[str] | None) -> list[str]:
    """保存した並び + 保存になかった項目（末尾）。"""
    if not saved:
        return [k for k, _ in default]
    known = {k for k, a in default if a is not None}
    used, out = set(), []
    for k in saved:
        if k == SEP:
            out.append(SEP)
        elif k in known and k not in used:
            used.add(k)
            out.append(k)
    rest = [k for k, a in default if a is not None and k not in used]
    if rest:
        if out and out[-1] != SEP:
            out.append(SEP)
        out.extend(rest)
    return _tidy(out)


def _tidy(keys: list[str]) -> list[str]:
    """先頭・末尾・連続した区切り線を取り除く。"""
    out: list[str] = []
    for k in keys:
        if k == SEP and (not out or out[-1] == SEP):
            continue
        out.append(k)
    while out and out[-1] == SEP:
        out.pop()
    return out


def apply(menu: QMenu, default: list[tuple[str, QAction | None]], saved: list[str] | None) -> None:
    by_id = {k: a for k, a in default if a is not None}
    for a in menu.actions():          # clear() は項目の QAction まで消すことがあるので、外すだけにする
        menu.removeAction(a)
    for k in ordered(default, saved):
        if k == SEP:
            menu.addSeparator()
            continue
        a = by_id[k]
        if a.menu() is not None:
            menu.addMenu(a.menu())
        else:
            menu.addAction(a)


class MenuOrderDialog(QDialog):
    """menus: {メニュー名: (menu, default)}、orders: {メニュー名: 保存した並び}。"""

    def __init__(self, menus: dict, orders: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("メニューの並べ替え")
        self.resize(460, 600)
        self.menus = menus
        self.orders = {k: list(v) for k, v in orders.items()}
        self._current: str | None = None

        self.combo = QComboBox()
        for name in menus:
            self.combo.addItem(name)
        self.combo.currentIndexChanged.connect(self._switch)

        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

        b_up = QPushButton("↑ 上へ")
        b_up.clicked.connect(lambda: self._move(-1))
        b_down = QPushButton("↓ 下へ")
        b_down.clicked.connect(lambda: self._move(1))
        b_sep = QPushButton("区切り線を追加")
        b_sep.clicked.connect(self._add_sep)
        b_del = QPushButton("区切り線を削除")
        b_del.clicked.connect(self._del_sep)
        b_reset = QPushButton("このメニューを初期状態に戻す")
        b_reset.clicked.connect(self._reset)
        row = QHBoxLayout()
        for b in (b_up, b_down, b_sep, b_del):
            row.addWidget(b)
        row.addStretch(1)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("並べ替えるメニュー:"))
        top.addWidget(self.combo, 1)
        lay.addLayout(top)
        lay.addWidget(QLabel("ドラッグ、または ↑↓ ボタンで並べ替えます。"))
        lay.addWidget(self.list, 1)
        lay.addLayout(row)
        lay.addWidget(b_reset)
        lay.addWidget(box)
        self._switch()

    # ---------------------------------------------------------------- 一覧
    def keys(self) -> list[str]:
        return [self.list.item(i).data(ROLE) for i in range(self.list.count())]

    def _store(self):
        if self._current is not None:
            self.orders[self._current] = self.keys()

    def _switch(self, _i=None):
        self._store()
        name = self.combo.currentText()
        self._current = name
        self._load(name, self.orders.get(name))

    def _load(self, name: str, saved):
        _menu, default = self.menus[name]
        by_id = {k: a for k, a in default if a is not None}
        self.list.clear()
        for k in ordered(default, saved):
            if k == SEP:
                it = QListWidgetItem("──────── 区切り線 ────────")
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                a = by_id[k]
                it = QListWidgetItem(a.icon() if not a.icon().isNull() else QIcon(), _label(a)
                                     + ("  ▸" if a.menu() is not None else ""))
            it.setData(ROLE, k)
            self.list.addItem(it)

    def _add_sep(self):
        row = self.list.currentRow()
        it = QListWidgetItem("──────── 区切り線 ────────")
        it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        it.setData(ROLE, SEP)
        at = self.list.count() if row < 0 else row + 1
        self.list.insertItem(at, it)
        self.list.setCurrentRow(at)

    def _del_sep(self):
        row = self.list.currentRow()
        if row >= 0 and self.list.item(row).data(ROLE) == SEP:
            self.list.takeItem(row)

    def _move(self, step: int):
        row = self.list.currentRow()
        new = row + step
        if row < 0 or not (0 <= new < self.list.count()):
            return
        it = self.list.takeItem(row)
        self.list.insertItem(new, it)
        self.list.setCurrentRow(new)

    def _reset(self):
        self.orders.pop(self._current, None)
        self._load(self._current, None)

    def result_orders(self) -> dict:
        """初期状態と同じ並びのメニューは保存しない。"""
        self._store()
        out = {}
        for name, keys in self.orders.items():
            if name not in self.menus:
                continue
            default = [k for k, _ in self.menus[name][1]]
            if keys != default:
                out[name] = _tidy(keys)
        return out
