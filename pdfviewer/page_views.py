"""メイン画面の表示方法: 一覧ビュー（大きなサムネイルのグリッド）と詳細ビュー（ページごとの情報の表）。

どちらも選択はサイドバーのサムネイルと同期するので、ページ操作（削除・回転・抽出など）は
そのまま「選んだページ」に効く。
"""
from __future__ import annotations

import os

from PySide6.QtCore import (QAbstractTableModel, QByteArray, QModelIndex, QSize, QSortFilterProxyModel,
                            Qt, Signal)
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMenu,
                               QSlider, QTableView, QVBoxLayout, QWidget)

from .color_tags import dots_pixmap
from .document import PdfDocument
from .elided import ElidedLabel
from .thumbnails import GRID_MAX, GRID_MIN, ThumbnailModel, ThumbnailView

MM = 25.4 / 72
PAPERS = [("A3", (842.0, 1191.0)), ("A4", (595.0, 842.0)), ("A5", (420.0, 595.0)), ("A6", (298.0, 420.0)),
          ("B4", (729.0, 1032.0)), ("B5", (516.0, 729.0)), ("Letter", (612.0, 792.0)),
          ("Legal", (612.0, 1008.0)), ("はがき", (283.0, 420.0))]


def paper_name(w: float, h: float) -> str:
    a, b = sorted((w, h))
    for name, (pw, ph) in PAPERS:
        if abs(a - pw) <= 3 and abs(b - ph) <= 3:
            return name
    return "その他"


# ==================================================================== 一覧ビュー
class PageGridView(QWidget):
    """大きさを変えられるサムネイルの一覧。ドラッグで並べ替え・別の文書との挿入 / 差し替え。"""
    sizeChanged = Signal(int)

    def __init__(self, parent=None, width: int = 180):
        super().__init__(parent)
        self.model = ThumbnailModel(self, width)
        self.list = ThumbnailView(self, grid=True)
        self.list.setModel(self.model)
        self.model.updated.connect(self.list.viewport().update)
        self.list.zoomRequested.connect(lambda d: self.set_thumb_width(self.model.tw + d * 20))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(GRID_MIN, GRID_MAX)
        self.slider.setSingleStep(10)
        self.slider.setPageStep(40)
        self.slider.setMinimumWidth(60)
        self.slider.setMaximumWidth(200)
        self.slider.setValue(width)
        self.slider.setToolTip("ページの表示サイズ（Ctrl+ホイールでも変えられます）")
        self.slider.valueChanged.connect(self.set_thumb_width)
        self.size_label = QLabel()
        self.size_label.setMinimumWidth(52)
        hint = ElidedLabel("ドラッグで並べ替え ・ 別のタブ / ウィンドウへドラッグでコピー（Shift で移動）"
                      " ・ ページの真ん中に落とすと差し替え ・ ダブルクリックでそのページを開く")
        hint.setStyleSheet("color: palette(placeholder-text);")
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 4, 8, 4)
        bar.addWidget(QLabel("表示サイズ"))
        bar.addWidget(self.slider)
        bar.addWidget(self.size_label)
        bar.addSpacing(12)
        bar.addWidget(hint, 1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(bar)
        lay.addWidget(self.list, 1)
        self._update_label()

    def set_document(self, doc):
        self.model.set_document(doc)

    def set_thumb_width(self, w: int):
        w = max(GRID_MIN, min(GRID_MAX, int(w)))
        if self.slider.value() != w:
            self.slider.blockSignals(True)
            self.slider.setValue(w)
            self.slider.blockSignals(False)
        if w != self.model.tw:
            cur = self.list.currentIndex()
            self.model.set_thumb_width(w)
            self.list.doItemsLayout()
            if cur.isValid():
                self.list.scrollTo(cur)
            self.sizeChanged.emit(w)
        self._update_label()

    def _update_label(self):
        self.size_label.setText(f"{self.model.tw} px")


# ==================================================================== 詳細ビュー
# (キー, 見出し, 既定で表示するか, 右寄せ)
COLUMNS = [
    ("page", "ページ", True, True),
    ("colors", "色", True, False),
    ("label", "ラベル", True, False),
    ("size", "サイズ (mm)", True, False),
    ("paper", "用紙", True, False),
    ("orient", "向き", True, False),
    ("rotation", "回転", True, True),
    ("chars", "文字数", True, True),
    ("words", "単語数", False, True),
    ("first_line", "先頭の文字", True, False),
    ("fonts", "フォント", True, True),
    ("images", "画像", True, True),
    ("annots", "注釈", True, True),
    ("links", "リンク", True, True),
    ("widgets", "入力欄", False, True),
    ("content", "内容のサイズ", False, True),
    ("cropped", "トリミング", False, False),
    ("source", "元のファイル", False, False),
    ("source_page", "元のページ", False, True),
]


class PageDetailsModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None

    def set_document(self, doc):
        self.beginResetModel()
        self.doc = doc
        self.endResetModel()

    def refresh(self):
        self.beginResetModel()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or not self.doc else self.doc.page_count

    @staticmethod
    def column_of(key: str) -> int:
        return next(c for c, col in enumerate(COLUMNS) if col[0] == key)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLUMNS[section][1]
        return None

    def _value(self, row: int, key: str):
        """(表示する文字, 並べ替え用の値)"""
        if key == "page":
            return str(row + 1), row
        if key == "colors":     # 並べ替えは色の組み合わせ（付いていないページは最後）
            cs = self.doc.page_colors(row)
            return "", ("~" if not cs else ",".join(cs))
        d = self.doc.page_details(row)
        w, h = d["width"], d["height"]
        if key == "label":
            return d["label"], d["label"]
        if key == "size":
            return f"{w * MM:.0f} × {h * MM:.0f}", w * h
        if key == "paper":
            n = paper_name(w, h)
            return n, n
        if key == "orient":
            o = "横" if w > h + 1 else ("縦" if h > w + 1 else "正方形")
            return o, o
        if key == "rotation":
            return f"{d['rotation']}°", d["rotation"]
        if key == "content":
            kb = d["content"] / 1024
            return (f"{kb:.1f} KB" if kb < 1024 else f"{kb / 1024:.1f} MB"), d["content"]
        if key == "cropped":
            return ("あり" if d["cropped"] else ""), int(d["cropped"])
        if key == "source":
            return os.path.basename(d["source"]), d["source"]
        v = d.get(key, "")
        return (str(v) if v != 0 or key in ("chars", "words") else "0"), v

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not self.doc:
            return None
        key = COLUMNS[index.column()][0]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._value(index.row(), key)[0]
        if role == Qt.ItemDataRole.UserRole:
            return self._value(index.row(), key)[1]
        if role == Qt.ItemDataRole.DecorationRole and key == "colors":
            cs = self.doc.page_colors(index.row())
            if not cs:
                return None
            pm = dots_pixmap(cs)
            icon = QIcon()                    # 選択中の行でも色を変えずに出す
            for mode in (QIcon.Mode.Normal, QIcon.Mode.Selected, QIcon.Mode.Active):
                icon.addPixmap(pm, mode)
            return icon
        if role == Qt.ItemDataRole.TextAlignmentRole:
            right = COLUMNS[index.column()][3]
            return int((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                       | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ToolTipRole and key in ("source", "first_line"):
            d = self.doc.page_details(index.row())
            return d["source"] if key == "source" else d["first_line"]
        return None


class PageDetailsView(QTableView):
    """ページの詳細の表。見出しはドラッグで並べ替え、右クリックで表示する列を選べる。"""
    activatedRow = Signal(int)
    headerStateChanged = Signal(str)      # 見出しの並び・幅・表示（設定に保存する）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.model_ = PageDetailsModel(self)
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model_)
        self.proxy.setSortRole(Qt.ItemDataRole.UserRole)
        self.setModel(self.proxy)
        self.setSortingEnabled(True)
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAlternatingRowColors(True)
        self.setWordWrap(False)
        self.setIconSize(QSize(120, 14))           # 「色」の列の丸（縮めずに出す）
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(24)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh = self.horizontalHeader()
        hh.setSectionsMovable(True)                  # 見出しをドラッグして並べ替え
        hh.setHighlightSections(False)
        hh.setStretchLastSection(True)
        hh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._header_menu)
        self._apply_defaults()
        hh.sectionMoved.connect(self._emit_state)
        hh.sectionResized.connect(self._emit_state)
        hh.sortIndicatorChanged.connect(self._emit_state)
        self.doubleClicked.connect(lambda idx: self.activatedRow.emit(self.proxy.mapToSource(idx).row()))
        self._restoring = False
        self._pending_state: str | None = None

    def _apply_defaults(self):
        hh = self.horizontalHeader()
        widths = {"page": 60, "colors": 56, "label": 60, "size": 100, "paper": 70, "orient": 60, "rotation": 50,
                  "chars": 70, "first_line": 260, "source": 160}
        for c, (key, _t, shown, _r) in enumerate(COLUMNS):
            hh.moveSection(hh.visualIndex(c), c)
            self.setColumnHidden(c, not shown)
            self.setColumnWidth(c, widths.get(key, 64))

    def set_document(self, doc):
        self.model_.set_document(doc)

    def refresh(self):
        rows = self.selected_rows()
        self.model_.refresh()
        self.select_rows(rows)

    # ---- 選択（行番号は文書のページ番号）
    def selected_rows(self) -> list[int]:
        sm = self.selectionModel()
        return sorted({self.proxy.mapToSource(i).row() for i in sm.selectedRows()}) if sm else []

    def current_row(self) -> int | None:
        idx = self.currentIndex()
        return self.proxy.mapToSource(idx).row() if idx.isValid() else None

    def select_rows(self, rows, current: int | None = None):
        from PySide6.QtCore import QItemSelection
        sm = self.selectionModel()
        sel = QItemSelection()
        last = self.proxy.columnCount() - 1
        for r in rows:
            if 0 <= r < self.model_.rowCount():
                a = self.proxy.mapFromSource(self.model_.index(r, 0))
                sel.select(a, a.siblingAtColumn(last))
        sm.select(sel, sm.SelectionFlag.ClearAndSelect)
        if current is None and rows:
            current = rows[0]
        if current is not None and 0 <= current < self.model_.rowCount():
            idx = self.proxy.mapFromSource(self.model_.index(current, 0))
            sm.setCurrentIndex(idx, sm.SelectionFlag.NoUpdate)
            self.scrollTo(idx)

    def row_at_global(self, gp) -> int:
        idx = self.indexAt(self.viewport().mapFromGlobal(gp))
        return self.proxy.mapToSource(idx).row() if idx.isValid() else -1

    # ---- 見出し
    def _header_menu(self, pos):
        m = QMenu(self)
        m.addSection("表示する列")
        for c, (_key, title, _s, _r) in enumerate(COLUMNS):
            a = m.addAction(title)
            a.setCheckable(True)
            a.setChecked(not self.isColumnHidden(c))
            a.setEnabled(c != 0)                    # ページ番号は常に表示
            a.toggled.connect(lambda on, c=c: (self.setColumnHidden(c, not on), self._emit_state()))
        m.addSeparator()
        m.addAction("列の並び・幅を既定に戻す", self.reset_columns)
        m.exec(self.horizontalHeader().mapToGlobal(pos))

    def reset_columns(self):
        self._restoring = True
        self._apply_defaults()
        self.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._restoring = False
        self._emit_state()

    def header_state(self) -> str:
        return bytes(self.horizontalHeader().saveState().toBase64()).decode()

    def restore_header_state(self, state: str | None):
        """見出しの並び・幅を戻す。QHeaderView.restoreState は並べ替えのために全ページの内容
        （文字数など = 全ページの文字抽出）を読むので、表示していないあいだは覚えておくだけにして、
        詳細ビューが実際に表示されたときに適用する（起動時に大きな PDF で数秒かかっていた）。"""
        if not state:
            return
        self._pending_state = state
        if self.isVisible():
            self._apply_pending_state()

    def _apply_pending_state(self):
        state, self._pending_state = self._pending_state, None
        if not state:
            return
        self._restoring = True
        try:
            self.horizontalHeader().restoreState(QByteArray.fromBase64(state.encode()))
        finally:
            self._restoring = False

    def showEvent(self, e):
        super().showEvent(e)
        if self._pending_state:
            self._apply_pending_state()

    def _emit_state(self, *_a):
        if not self._restoring:
            self.headerStateChanged.emit(self.header_state())
