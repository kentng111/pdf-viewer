"""ツールバーのカスタマイズ（ボタンの追加・削除・並べ替え・表示形式）。

上の横長の帯が実際のツールバーと同じ並び（左→右）。
  - 下の「使える機能」から帯へドラッグで追加（ダブルクリックでも可）
  - 帯の中で左右にドラッグして並べ替え
  - 帯から下の一覧へドラッグすると外れる
"""
from __future__ import annotations

import re

from PySide6.QtCore import QByteArray, QMimeData, QPoint, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox,
                               QHBoxLayout, QLabel, QListView, QListWidget,
                               QListWidgetItem, QPushButton, QTabBar, QVBoxLayout)

SEP = "|"
# 初期状態のツールバー（"|" は区切り線、zoom_box / page_box は入力欄）
DEFAULT_ITEMS = ["open", "save", SEP, "undo", "redo", SEP, "rot_ccw", "rot_cw", "delete", SEP,
                 "zoom_out", "zoom_box", "zoom_in", SEP, "page_box", "back", "fwd", "cover", SEP,
                 "tool_hand", "tool_text", "tool_area", "annot_toolbar", SEP, "find", "fullscreen", "present", SEP,
                 "theme_toggle"]
# ボタンごとの表示形式: "auto"=全体の設定に従う / "icon"=アイコンのみ / "text"=アイコンとテキスト
DEFAULT_STYLES = {k: "icon" for k in ("zoom_out", "zoom_in", "back", "fwd", "fullscreen", "find",
                                      "tool_hand", "tool_text", "tool_area", "theme_toggle",
                                      "annot_toolbar", "cover")}
# 「使える機能」の分類（分類名 → ボタンの id）。ここにないものは「注釈」（tool_*）か「その他」
GROUPS = [
    ("ファイル", ["open", "save", "save_as", "print", "props", "close_tab", "show_folder", "new_window",
                "move_window", "prev_file", "next_file", "fav_add", "fav_manage", "attachments"]),
    ("編集", ["undo", "redo", "copy", "select_all", "select_range", "find", "find_next", "find_prev",
            "tool_hand", "tool_text", "tool_area", "add_bookmark", "apply_redact", "redact_hits"]),
    ("ページ操作", ["rot_ccw", "rot_cw", "delete", "dup", "ins_before", "ins_after", "replace", "blank",
                 "ins_images", "from_images", "duplex", "reverse", "extract", "split", "merge",
                 "compress", "export_images", "extract_images", "gray", "ocr", "flatten", "crop",
                 "resize", "nup", "page_numbers", "watermark", "fit_content", "protect", "unprotect",
                 "sign", "tags"]),
    ("表示・移動", ["zoom_out", "zoom_box", "zoom_in", "fit_width", "fit_page", "actual", "page_box",
                "back", "fwd", "single", "continuous", "facing", "facing_cont", "cover", "rtl",
                "vrot_cw", "vrot_ccw", "mode_page", "mode_grid", "mode_details", "sidebar", "outline", "tag_panel",
                "navigator", "fullscreen", "present", "present_cur", "present_settings",
                "split_view", "split_orient", "split_sync", "compare"]),
    ("注釈", ["annot_visible", "annot_panel", "annot_color", "annot_toolbar", "stamp_designer"]),
    ("設定・その他", ["settings", "shortcuts", "toolbar_custom", "theme_toggle", "palette"]),
]
ANNOT_GROUP = "注釈"
OTHER_GROUP = "その他"


def group_of(key: str) -> str:
    for name, keys in GROUPS:
        if key in keys:
            return name
    return ANNOT_GROUP if key.startswith("tool_") else OTHER_GROUP


STYLE_LABELS = {"auto": "全体の設定に従う", "icon": "アイコンのみ", "text": "アイコンとテキスト"}
ROLE = Qt.ItemDataRole.UserRole
MIME = "application/x-pdfviewer-toolbar-item"


def _sep_icon() -> QIcon:
    pm = QPixmap(32, 32)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setPen(QPen(QColor(140, 140, 140), 2))
    p.drawLine(16, 3, 16, 29)
    p.end()
    return QIcon(pm)


class _ItemList(QListWidget):
    """ツールバーの帯 / 使える機能の一覧（どちらもドラッグ＆ドロップで項目をやり取りする）。"""

    def __init__(self, dialog: "ToolbarDialog", strip: bool):
        super().__init__()
        self.dialog = dialog
        self.strip = strip
        self.kind = "strip" if strip else "avail"       # ドラッグの出どころ（MIME に入れる）
        self.setViewMode(QListView.ViewMode.IconMode)
        # 注意: setMovement(Static) は、呼ぶとドラッグとドロップの受け付けを無効にしてしまう（Qt の仕様）。
        # そのため、ドラッグの設定はこの後で行う
        self.setMovement(QListView.Movement.Static)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setIconSize(QSize(24, 24))
        self.setWordWrap(True)
        self._drop_x: int | None = None
        if strip:   # 実際のツールバーと同じく横一列（はみ出したら横スクロール）
            self.setFlow(QListView.Flow.LeftToRight)
            self.setWrapping(False)
            self.setGridSize(QSize(78, 66))
            self.setFixedHeight(96)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        else:
            self.setGridSize(QSize(96, 70))
            self.setSpacing(2)

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, items):
        md = QMimeData()
        if items:
            md.setData(MIME, QByteArray(f"{self.kind}:{self.row(items[0])}".encode()))
        return md

    def supportedDropActions(self):
        return Qt.DropAction.MoveAction | Qt.DropAction.CopyAction

    def _drop_row(self, pos: QPoint) -> int:
        idx = self.indexAt(pos)
        if not idx.isValid():
            # 帯の右側の空き → 最後、項目の間 → 近い方
            best, row = None, self.count()
            for i in range(self.count()):
                r = self.visualItemRect(self.item(i))
                d = abs(r.center().x() - pos.x())
                if best is None or d < best:
                    best, row = d, i + (1 if pos.x() > r.center().x() else 0)
            return row
        r = self.visualRect(idx)
        return idx.row() + (1 if pos.x() > r.center().x() else 0)

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not e.mimeData().hasFormat(MIME):
            e.ignore()
            return
        e.setDropAction(Qt.DropAction.MoveAction)
        e.accept()
        if self.strip:
            row = self._drop_row(e.position().toPoint())
            if row < self.count():
                self._drop_x = self.visualItemRect(self.item(row)).left() - 1
            elif self.count():
                self._drop_x = self.visualItemRect(self.item(self.count() - 1)).right() + 1
            else:
                self._drop_x = 4
            self.viewport().update()

    def dragLeaveEvent(self, e):
        self._drop_x = None
        self.viewport().update()

    def dropEvent(self, e):
        self._drop_x = None
        self.viewport().update()
        if not e.mimeData().hasFormat(MIME):
            e.ignore()
            return
        try:
            kind, row_s = bytes(e.mimeData().data(MIME)).decode().split(":")
            row = int(row_s)
        except ValueError:
            e.ignore()
            return
        # CopyAction を返して Qt に元の項目を消させない（移動は自前で行う）
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        if self.strip:
            to = self._drop_row(e.position().toPoint())
            if kind == "strip":
                self.dialog.move_item(row, to)
            elif 0 <= row < self.dialog.avail.count():
                self.dialog.insert_key(self.dialog.avail.item(row).data(ROLE), to)
        elif kind == "strip":        # 帯から一覧へ → 外す
            self.dialog.remove_row(row)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.strip and self._drop_x is not None:   # 差し込む位置の縦線
            p = QPainter(self.viewport())
            p.setPen(QPen(self.palette().highlight().color(), 3))
            p.drawLine(self._drop_x, 4, self._drop_x, self.viewport().height() - 4)


class ToolbarDialog(QDialog):
    """registry: {id: (表示名, QIcon)}。区切り線は SEP。"""

    def __init__(self, registry: dict, items: list[str], styles: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ツールバーのカスタマイズ")
        self.resize(920, 600)
        self.registry = registry
        self.styles = dict(styles)

        self.current = _ItemList(self, strip=True)
        self.current.itemDoubleClicked.connect(lambda _it: self._remove())
        self.current.currentItemChanged.connect(self._on_current)
        self.group_tabs = QTabBar()          # 使える機能の分類
        self.group_tabs.setExpanding(False)
        self.group_tabs.addTab("すべて")
        self.group_tabs.setTabData(0, None)
        present = {group_of(k) for k in registry}
        for name in [g for g, _ in GROUPS] + [ANNOT_GROUP, OTHER_GROUP]:
            if name in present and all(self.group_tabs.tabText(i) != name for i in range(self.group_tabs.count())):
                i = self.group_tabs.addTab(name)
                self.group_tabs.setTabData(i, name)
        self.group_tabs.currentChanged.connect(lambda _i: self._refresh_avail())
        self.avail = _ItemList(self, strip=False)
        self.avail.itemDoubleClicked.connect(lambda _it: self._add())

        b_left = QPushButton("← 左へ")
        b_left.clicked.connect(lambda: self._move(-1))
        b_right = QPushButton("右へ →")
        b_right.clicked.connect(lambda: self._move(1))
        b_remove = QPushButton("外す")
        b_remove.clicked.connect(self._remove)
        b_sep = QPushButton("区切り線を追加")
        b_sep.clicked.connect(lambda: self._insert(SEP))
        self.style_box = QComboBox()
        for k, v in STYLE_LABELS.items():
            self.style_box.addItem(v, k)
        self.style_box.currentIndexChanged.connect(self._on_style)
        row = QHBoxLayout()
        for w in (b_left, b_right, b_remove, b_sep):
            row.addWidget(w)
        row.addSpacing(16)
        row.addWidget(QLabel("選んだボタンの表示:"))
        row.addWidget(self.style_box)
        row.addStretch(1)

        b_add = QPushButton("↑ ツールバーに追加")
        b_add.clicked.connect(self._add)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel("使える機能（分類のタブで絞り込めます。ツールバーへドラッグ、またはダブルクリックで追加）"))
        row2.addStretch(1)
        row2.addWidget(b_add)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
                               | QDialogButtonBox.StandardButton.RestoreDefaults)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        reset = box.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        reset.setText("初期状態に戻す")
        reset.clicked.connect(self._reset)

        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("ツールバー（左から右の順。ドラッグで並べ替え、下の一覧へドラッグすると外れます）"))
        lay.addWidget(self.current)
        lay.addLayout(row)
        lay.addSpacing(8)
        lay.addLayout(row2)
        lay.addWidget(self.group_tabs)
        lay.addWidget(self.avail, 1)
        lay.addWidget(box)
        self._load(items)

    # ---------------------------------------------------------------- 一覧
    def _make_item(self, key: str) -> QListWidgetItem:
        if key == SEP:
            it = QListWidgetItem(_sep_icon(), "区切り線")
        else:
            label, icon = self.registry[key]
            # 「（ドラッグでスクロール）」のような長い説明だけ外す（「見開き（連続）」などは残す）
            m = re.match(r"^(.*?)（(.*)）$", label)
            short = m.group(1) if m and len(m.group(2)) > 10 else label
            it = QListWidgetItem(icon if isinstance(icon, QIcon) else QIcon(), short)
            it.setToolTip(label)
        it.setData(ROLE, key)
        return it

    def _load(self, items: list[str]):
        self.current.clear()
        for k in items:
            if k == SEP or k in self.registry:
                self.current.addItem(self._make_item(k))
        self._refresh_avail()

    def _refresh_avail(self):
        used = set(self.items())
        self.avail.clear()
        self.avail.addItem(self._make_item(SEP))       # 区切り線は何度でも追加できる
        want = self.group_tabs.tabData(self.group_tabs.currentIndex()) if hasattr(self, "group_tabs") else None
        for k in self.registry:
            if k not in used and (want is None or group_of(k) == want):
                self.avail.addItem(self._make_item(k))

    def items(self) -> list[str]:
        return [self.current.item(i).data(ROLE) for i in range(self.current.count())]

    def result_styles(self) -> dict:
        used = set(self.items())
        return {k: v for k, v in self.styles.items() if k in used and v != "auto"}

    # ---------------------------------------------------------------- 操作（ドラッグからも呼ばれる）
    def insert_key(self, key: str, row: int):
        row = max(0, min(row, self.current.count()))
        self.current.insertItem(row, self._make_item(key))
        self.current.setCurrentRow(row)
        self._refresh_avail()

    def move_item(self, frm: int, to: int):
        if frm < 0 or frm >= self.current.count():
            return
        if to > frm:
            to -= 1
        it = self.current.takeItem(frm)
        self.current.insertItem(to, it)
        self.current.setCurrentRow(to)

    def remove_row(self, row: int):
        if 0 <= row < self.current.count():
            self.current.takeItem(row)
            self._refresh_avail()

    def _insert(self, key: str):
        row = self.current.currentRow()
        self.insert_key(key, self.current.count() if row < 0 else row + 1)

    def _add(self):
        it = self.avail.currentItem()
        if it:
            self._insert(it.data(ROLE))

    def _remove(self):
        self.remove_row(self.current.currentRow())

    def _move(self, step: int):
        row = self.current.currentRow()
        new = row + step
        if row < 0 or not (0 <= new < self.current.count()):
            return
        it = self.current.takeItem(row)
        self.current.insertItem(new, it)
        self.current.setCurrentRow(new)

    def _reset(self):
        self.styles = dict(DEFAULT_STYLES)
        self._load(DEFAULT_ITEMS)

    def _on_current(self, it, _prev):
        key = it.data(ROLE) if it else None
        self.style_box.setEnabled(bool(key) and key != SEP and key not in ("zoom_box", "page_box"))
        self.style_box.blockSignals(True)
        self.style_box.setCurrentIndex(max(0, self.style_box.findData(self.styles.get(key, "auto"))))
        self.style_box.blockSignals(False)

    def _on_style(self, _i):
        it = self.current.currentItem()
        if it:
            self.styles[it.data(ROLE)] = self.style_box.currentData()
