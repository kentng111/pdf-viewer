"""タグパネル（サイドバーの「タグ」タブ）とタグの編集ダイアログ。

一覧は「ページ」タブと同じサムネイル（ThumbnailModel）を、選んだタグのページだけに絞って表示する
（QSortFilterProxyModel。絵のキャッシュは「ページ」タブと共有）。
"""
from __future__ import annotations

from PySide6.QtCore import QSortFilterProxyModel, Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout,
                               QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu,
                               QToolButton, QVBoxLayout, QWidget)

from . import page_tags as T
from .document import PdfDocument
from .thumbnails import PAD, THUMB_W, ThumbnailDelegate

ALL = None          # 絞り込み欄の「すべてのタグ」


def tag_text(tags) -> str:
    return "  ".join("#" + t for t in tags)


class TagFilterModel(QSortFilterProxyModel):
    """サムネイルのモデルを、タグの付いたページだけに絞る。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self.rows: set[int] = set()

    @property
    def tw(self):
        return self.sourceModel().tw

    @property
    def th(self):
        return self.sourceModel().th

    def set_rows(self, doc, rows):
        self.doc = doc
        self.rows = set(rows)
        self.invalidateFilter()

    def filterAcceptsRow(self, row, _parent):
        return row in self.rows

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and self.doc is not None and index.isValid():
            row = self.mapToSource(index).row()
            if 0 <= row < self.doc.page_count:
                return f"{row + 1}   {tag_text(self.doc.page_tags(row))}"
        if role == Qt.ItemDataRole.ToolTipRole and self.doc is not None and index.isValid():
            row = self.mapToSource(index).row()
            if 0 <= row < self.doc.page_count:
                return f"{row + 1} ページ\n" + "\n".join(self.doc.page_tags(row))
        return super().data(index, role)

    def flags(self, index):
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable if index.isValid() else Qt.ItemFlag.NoItemFlags


class TagPanel(QWidget):
    pagesSelected = Signal(list, int)     # (選んだページ, 今のページ): 「ページ」タブの選択にそろえる
    editRequested = Signal(list)          # 選んだページのタグを編集
    removeRequested = Signal(list, str)   # (ページ, タグ): このタグを外す
    renameRequested = Signal(str)
    deleteRequested = Signal(str)
    openRequested = Signal(int)           # ページ表示に切り替えてそのページへ

    def __init__(self, thumb_model, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self.combo = QComboBox()
        self.combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(3)
        self.combo.setToolTip("表示するタグ")
        self.combo.currentIndexChanged.connect(lambda _i: self._apply_filter())
        b_edit = QToolButton()
        b_edit.setText("タグ...")
        b_edit.setToolTip("選んだページのタグを付ける / 外す (Ctrl+Shift+T)")
        b_edit.clicked.connect(lambda: self.editRequested.emit(self.selected_rows()))
        self.b_more = QToolButton()
        self.b_more.setText("…")
        self.b_more.setToolTip("選んでいるタグの名前の変更・削除")
        self.b_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more = QMenu(self.b_more)
        self.a_rename = more.addAction("このタグの名前を変更...", lambda: self._emit_tag(self.renameRequested))
        self.a_delete = more.addAction("このタグを削除（全ページから外す）...",
                                       lambda: self._emit_tag(self.deleteRequested))
        self.b_more.setMenu(more)
        top = QHBoxLayout()
        top.setSpacing(4)
        top.addWidget(self.combo, 1)
        top.addWidget(b_edit)
        top.addWidget(self.b_more)

        self.model = TagFilterModel(self)
        self.model.setSourceModel(thumb_model)
        thumb_model.updated.connect(lambda: self.list.viewport().update())
        self.list = QListView()
        self.list.setItemDelegate(ThumbnailDelegate(self.list))
        self.list.setUniformItemSizes(False)
        self.list.setModel(self.model)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setMinimumWidth(THUMB_W + 2 * PAD + 24)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        self.list.selectionModel().selectionChanged.connect(lambda *_a: self._on_selection())
        self.list.doubleClicked.connect(lambda idx: self.openRequested.emit(self.model.mapToSource(idx).row()))
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color: palette(placeholder-text);")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.info)
        self._busy = False

    # ---------------------------------------------------------------- 状態
    def set_document(self, doc):
        self.doc = doc
        self.refresh()

    def current_tag(self):
        """絞り込み欄で選んでいるタグ（「すべて」なら None）。"""
        return self.combo.currentData()

    def set_tag(self, tag):
        i = self.combo.findData(tag)
        if i >= 0:
            self.combo.setCurrentIndex(i)

    def refresh(self):
        """タグの一覧と、表示するページを作り直す。"""
        keep = self.current_tag()
        tags = self.doc.all_tags() if self.doc else []
        self.combo.blockSignals(True)
        self.combo.clear()
        n_all = len(self.doc.pages_with_tag()) if self.doc else 0
        self.combo.addItem(f"すべてのタグ（{n_all}）", ALL)
        for t, n in tags:
            self.combo.addItem(f"{t}（{n}）", t)
        i = self.combo.findData(keep) if keep is not None else 0
        self.combo.setCurrentIndex(max(0, i))
        self.combo.blockSignals(False)
        self._apply_filter()

    def _apply_filter(self):
        tag = self.current_tag()
        rows = self.doc.pages_with_tag(tag) if self.doc else []
        self._busy = True
        try:
            self.model.set_rows(self.doc, rows)
        finally:
            self._busy = False
        self.a_rename.setEnabled(tag is not None)
        self.a_delete.setEnabled(tag is not None)
        if not self.doc or not self.doc.all_tags():
            self.info.setText("タグはまだありません。ページを右クリックして「タグ...」で付けられます")
        else:
            self.info.setText(f"{len(rows)} ページ")

    def shown_rows(self) -> list[int]:
        return [self.model.mapToSource(self.model.index(r, 0)).row() for r in range(self.model.rowCount())]

    def selected_rows(self) -> list[int]:
        return sorted(self.model.mapToSource(i).row() for i in self.list.selectionModel().selectedIndexes())

    def select_page(self, row: int):
        idx = self.model.mapFromSource(self.model.sourceModel().index(row, 0))
        if idx.isValid():
            self.list.setCurrentIndex(idx)

    def _on_selection(self):
        if self._busy:
            return
        rows = self.selected_rows()
        if rows:
            cur = self.list.currentIndex()
            cur_row = self.model.mapToSource(cur).row() if cur.isValid() else rows[0]
            self.pagesSelected.emit(rows, cur_row if cur_row in rows else rows[0])

    def _emit_tag(self, signal):
        tag = self.current_tag()
        if tag is not None:
            signal.emit(tag)

    def _menu(self, pos):
        idx = self.list.indexAt(pos)
        rows = self.selected_rows()
        if idx.isValid() and self.model.mapToSource(idx).row() not in rows:
            self.list.setCurrentIndex(idx)
            rows = self.selected_rows()
        m = QMenu(self)
        if idx.isValid():
            row = self.model.mapToSource(idx).row()
            m.addAction("このページを開く", lambda: self.openRequested.emit(row))
            m.addSeparator()
        if rows:
            m.addAction("タグを付ける / 外す...", lambda: self.editRequested.emit(rows))
            tag = self.current_tag()
            if tag is not None:
                m.addAction(f"「{tag}」を外す", lambda: self.removeRequested.emit(rows, tag))
        if self.current_tag() is not None:
            m.addSeparator()
            m.addAction(self.a_rename)
            m.addAction(self.a_delete)
        if not m.isEmpty():
            m.exec(self.list.viewport().mapToGlobal(pos))


class TagDialog(QDialog):
    """選んだページのタグを付ける / 外す。

    いまあるタグを一覧にし、チェックで付け外しする（一部のページだけに付いているものは「―」の状態）。
    下の欄に新しいタグを書ける（「、」か「,」で区切って複数）。
    """

    def __init__(self, parent, all_tags, page_tags: list[tuple], pages_text: str = ""):
        super().__init__(parent)
        self.setWindowTitle("ページのタグ")
        n = len(page_tags)
        head = QLabel(pages_text or f"{n} ページのタグ")
        self.list = QListWidget()
        for t in all_tags:
            have = sum(1 for tags in page_tags if t in tags)
            it = QListWidgetItem(t)
            flags = it.flags() | Qt.ItemFlag.ItemIsUserCheckable
            if 0 < have < n:
                flags |= Qt.ItemFlag.ItemIsUserTristate
                state = Qt.CheckState.PartiallyChecked
            else:
                state = Qt.CheckState.Checked if have else Qt.CheckState.Unchecked
            it.setFlags(flags)
            it.setCheckState(state)
            it.setData(Qt.ItemDataRole.UserRole, state)
            self.list.addItem(it)
        self.list.itemDoubleClicked.connect(self._toggle)
        if not all_tags:
            self.list.hide()
        self.new_edit = QLineEdit()
        self.new_edit.setPlaceholderText("新しいタグ（「、」で区切ると複数）")
        hint = QLabel("チェックを付けたタグがページに付きます。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: palette(placeholder-text);")
        if not all_tags:
            hint.hide()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(head)
        lay.addWidget(self.list, 1)
        lay.addWidget(hint)
        lay.addWidget(self.new_edit)
        lay.addWidget(bb)
        self.resize(320, 360 if all_tags else 140)
        self.new_edit.setFocus()

    @staticmethod
    def _toggle(it):
        it.setCheckState(Qt.CheckState.Unchecked if it.checkState() == Qt.CheckState.Checked
                         else Qt.CheckState.Checked)

    def changes(self) -> tuple[tuple, tuple]:
        """(付けるタグ, 外すタグ)。一部のページだけの状態のままのものは変えない。"""
        add, remove = [], []
        for k in range(self.list.count()):
            it = self.list.item(k)
            st, before = it.checkState(), it.data(Qt.ItemDataRole.UserRole)
            if st == before:
                continue
            if st == Qt.CheckState.Checked:
                add.append(it.text())
            elif st == Qt.CheckState.Unchecked:
                remove.append(it.text())
        add += list(T.split_text(self.new_edit.text()))
        return T.clean(add), T.clean(remove)
