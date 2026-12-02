"""ページ集めタブ: 複数の PDF のページ一覧を横に並べ、ページをドラッグして PDF の間で行き来させる。

- ドラッグ = 移動、Ctrl を押しながらドラッグ = コピー（同じ PDF の中でも可）
- 各ページに「現在の位置」と「元の PDF の何ページ目か」を表示（別の PDF から来たページは色を付ける）
- 列ごとに保存・名前を付けて保存・閉じる。Delete で削除、Ctrl+Z / Ctrl+Y で元に戻す・やり直し（列ごと）
"""
from __future__ import annotations

import os

from PySide6.QtCore import QMimeData, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from . import APP_NAME
from .document import EditError, PdfDocument
from .document_tab import ask_password
from .new_pdf_dialog import NewPdfDialog
from .viewer import pixmap_to_qpixmap

MIME = "application/x-pdf1-collect"
THUMB = QSize(110, 142)
COL_W = 290
FOREIGN = QColor(80, 140, 255, 55)       # 別の PDF から来たページの背景


class PageList(QListWidget):
    """1つの PDF のページ一覧。ドラッグの受け渡しは同じプロセス内だけ（`drag_source` で相手を知る）。"""
    dropped = Signal(object, list, int, bool)       # (ドラッグ元の PageList, 元の行, 入れる位置, コピーか)
    drag_source: "PageList | None" = None

    def __init__(self, column: "CollectColumn"):
        super().__init__()
        self.column = column
        self.setIconSize(THUMB)
        self.setSpacing(3)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setWordWrap(True)
        self._ind: int | None = None

    # ---- ドラッグ開始
    def startDrag(self, _actions):
        rows = sorted(self.row(i) for i in self.selectedItems())
        if not rows:
            return
        mime = QMimeData()
        mime.setData(MIME, b"1")
        drag = QDrag(self)
        drag.setMimeData(mime)
        icon = self.item(rows[0]).icon()
        if not icon.isNull():
            pm = icon.pixmap(THUMB)
            if len(rows) > 1:
                p = QPainter(pm)
                p.setBrush(QColor(40, 120, 255))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(pm.width() - 30, 2, 28, 28)
                p.setPen(QColor("white"))
                p.drawText(pm.width() - 30, 2, 28, 28, Qt.AlignmentFlag.AlignCenter, str(len(rows)))
                p.end()
            drag.setPixmap(pm)
        PageList.drag_source = self
        try:
            drag.exec(Qt.DropAction.MoveAction | Qt.DropAction.CopyAction, Qt.DropAction.MoveAction)
        finally:
            PageList.drag_source = None
            self._set_ind(None)

    # ---- ドロップ先
    def _row_at(self, pos) -> int:
        it = self.itemAt(pos)
        if it is None:
            return self.count()
        r = self.visualItemRect(it)
        return self.row(it) + (1 if pos.y() > r.center().y() else 0)

    def _set_ind(self, row):
        if row != self._ind:
            self._ind = row
            self.viewport().update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(MIME) and PageList.drag_source is not None:
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not (e.mimeData().hasFormat(MIME) and PageList.drag_source is not None):
            e.ignore()
            return
        pos = e.position().toPoint()
        copy = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        e.setDropAction(Qt.DropAction.CopyAction if copy else Qt.DropAction.MoveAction)
        e.accept()
        self._set_ind(self._row_at(pos))
        bar = self.verticalScrollBar()
        if pos.y() < 28:
            bar.setValue(bar.value() - 24)
        elif pos.y() > self.viewport().height() - 28:
            bar.setValue(bar.value() + 24)

    def dragLeaveEvent(self, e):
        self._set_ind(None)
        super().dragLeaveEvent(e)

    def dropEvent(self, e):
        src = PageList.drag_source
        if src is None or not e.mimeData().hasFormat(MIME):
            e.ignore()
            return
        at = self._row_at(e.position().toPoint())
        copy = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        rows = sorted(src.row(i) for i in src.selectedItems())
        self._set_ind(None)
        e.setDropAction(Qt.DropAction.CopyAction if copy else Qt.DropAction.MoveAction)
        e.accept()
        QTimer.singleShot(0, lambda: self.dropped.emit(src, rows, at, copy))

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._ind is None:
            return
        n = self.count()
        if n == 0:
            y = 2
        elif self._ind >= n:
            y = self.visualItemRect(self.item(n - 1)).bottom() + 2
        else:
            y = self.visualItemRect(self.item(self._ind)).top() - 2
        p = QPainter(self.viewport())
        p.setPen(QPen(QColor(40, 120, 255), 3))
        p.drawLine(4, y, self.viewport().width() - 4, y)

    def keyPressEvent(self, e):
        k = e.key()
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if k == Qt.Key.Key_Delete:
            self.column.delete_selected()
        elif ctrl and k == Qt.Key.Key_Z:
            self.column.undo()
        elif ctrl and k == Qt.Key.Key_Y:
            self.column.redo()
        else:
            super().keyPressEvent(e)


class CollectColumn(QFrame):
    """1つの PDF の列（見出し + ページ一覧）。"""
    closeRequested = Signal(object)
    changed = Signal()

    def __init__(self, doc: PdfDocument):
        super().__init__()
        self.doc = doc
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setFixedWidth(COL_W)
        self.title_label = QLabel()
        f = self.title_label.font()
        f.setBold(True)
        self.title_label.setFont(f)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.info_label = QLabel()
        self.info_label.setObjectName("start_hint")
        b_save = QPushButton("保存")
        b_save.clicked.connect(self.save)
        b_as = QPushButton("別名で保存...")
        b_as.clicked.connect(self.save_as)
        b_close = QPushButton("×")
        b_close.setFixedWidth(28)
        b_close.setToolTip("この PDF を閉じる")
        b_close.clicked.connect(lambda: self.closeRequested.emit(self))
        head = QHBoxLayout()
        head.addWidget(self.title_label, 1)
        head.addWidget(b_close)
        btns = QHBoxLayout()
        btns.addWidget(b_save)
        btns.addWidget(b_as)
        self.list = PageList(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(head)
        lay.addWidget(self.info_label)
        lay.addLayout(btns)
        lay.addWidget(self.list, 1)
        self._icons: dict[tuple, QIcon] = {}
        self._todo: list[int] = []
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._render_some)
        doc.add_listener(self.refresh)
        self.refresh()

    # ---- 表示
    def name(self) -> str:
        return os.path.basename(self.doc.path) if self.doc.path else "無題"

    def refresh(self, select: list[int] | None = None):
        if select is None:
            select = sorted(self.list.row(i) for i in self.list.selectedItems())
        d = self.doc
        self.title_label.setText(self.name() + ("*" if d.is_modified else ""))
        self.title_label.setToolTip(d.path or "未保存の新しい PDF")
        self.info_label.setText(f"{d.page_count} ページ")
        lst = self.list
        lst.blockSignals(True)
        lst.clear()
        self._todo = []
        for i in range(d.page_count):
            ref = d.pages[i]
            name, no, foreign = d.page_origin(i)
            it = QListWidgetItem(f"{i + 1} ページ目\n元: {name} の {no} ページ")
            if foreign:
                it.setBackground(FOREIGN)
            it.setToolTip(f"今は {i + 1} ページ目 / 元は {name} の {no} ページ目")
            key = (ref.src, ref.index, ref.rot, d.page_version(i))
            ic = self._icons.get(key)
            if ic is None:
                w, h = d.page_size(i)
                s = min(THUMB.width() / w, THUMB.height() / h)
                pm = QPixmap(max(1, int(w * s)), max(1, int(h * s)))
                pm.fill(QColor("white"))
                ic = QIcon(pm)
                self._todo.append(i)
            it.setIcon(ic)
            it.setSizeHint(QSize(COL_W - 30, THUMB.height() + 10))
            lst.addItem(it)
        for r in select:
            if 0 <= r < lst.count():
                lst.item(r).setSelected(True)
        lst.blockSignals(False)
        if self._todo:
            self._timer.start()
        self.changed.emit()

    def _render_some(self):
        for _ in range(3):
            if not self._todo:
                self._timer.stop()
                return
            i = self._todo.pop(0)
            if i >= self.doc.page_count or i >= self.list.count():
                continue
            ref = self.doc.pages[i]
            try:
                w, h = self.doc.page_size(i)
                s = min(THUMB.width() / w, THUMB.height() / h)
                pm = pixmap_to_qpixmap(self.doc.render(i, s), 1.0)
            except Exception:
                continue
            ic = QIcon(pm)
            self._icons[(ref.src, ref.index, ref.rot, self.doc.page_version(i))] = ic
            self.list.item(i).setIcon(ic)

    def selected_rows(self) -> list[int]:
        return sorted(self.list.row(i) for i in self.list.selectedItems())

    # ---- 編集
    def delete_selected(self):
        rows = self.selected_rows()
        if not rows:
            return
        try:
            nxt = self.doc.delete(rows)
        except EditError as e:
            QMessageBox.information(self, APP_NAME, str(e))
            return
        self.refresh([nxt])

    def undo(self):
        if self.doc.undo() is not None:
            self.refresh([])

    def redo(self):
        if self.doc.redo() is not None:
            self.refresh([])

    # ---- 保存
    def save(self) -> bool:
        if not self.doc.path:
            return self.save_as()
        return self._write(self.doc.path, backup=True)

    def save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "名前を付けて保存", self.doc.path or "", "PDF (*.pdf)")
        if not path:
            return False
        same = self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path)
        return self._write(path, backup=bool(same))

    def _write(self, path: str, backup: bool) -> bool:
        try:
            self.doc.save(path, backup=backup)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"保存できませんでした。\n{path}\n\n{type(e).__name__}: {e}\n\n"
                                "他のアプリでファイルを開いていないか確認してください。")
            return False
        self.refresh()
        return True

    def maybe_save(self) -> bool:
        if not self.doc.is_modified:
            return True
        r = QMessageBox.question(
            self, APP_NAME, f"{self.name()} への変更を保存しますか？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard


class CollectTab(QWidget):
    """ページ集めのタブ本体。"""
    stateChanged = Signal()
    message = Signal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("collect_tab")
        self.setAcceptDrops(True)
        self.columns: list[CollectColumn] = []
        b_add = QPushButton("PDF を追加...")
        b_add.clicked.connect(self.add_dialog)
        b_new = QPushButton("白紙の PDF を追加...")
        b_new.clicked.connect(self.add_blank_dialog)
        hint = QLabel("ページをドラッグして PDF の間で移動 / Ctrl を押しながらドラッグでコピー / "
                      "Delete で削除 / Ctrl+Z で元に戻す。PDF をここへドロップしても追加できます")
        hint.setObjectName("start_hint")
        hint.setWordWrap(True)
        top = QHBoxLayout()
        top.addWidget(b_add)
        top.addWidget(b_new)
        top.addWidget(hint, 1)
        self.holder = QWidget()
        self.row = QHBoxLayout(self.holder)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.holder)
        self.empty = QLabel("「PDF を追加...」でページを集めたい PDF を選んでください（複数選べます）")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)     # 長い1行でウィンドウの最小幅が広がらないように
        self.empty.setObjectName("start_hint")
        lay = QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.empty)
        lay.addWidget(scroll, 1)
        self._scroll = scroll
        self._update_empty()

    # ---- 列の出し入れ
    def _update_empty(self):
        self.empty.setVisible(not self.columns)
        self._scroll.setVisible(bool(self.columns))

    def add_doc(self, doc: PdfDocument) -> CollectColumn:
        col = CollectColumn(doc)
        col.closeRequested.connect(self.close_column)
        col.changed.connect(self.stateChanged)
        col.list.dropped.connect(lambda src, rows, at, copy, c=col: self._on_drop(c, src, rows, at, copy))
        self.columns.append(col)
        self.row.insertWidget(self.row.count() - 1, col)
        self._update_empty()
        self.stateChanged.emit()
        return col

    def add_file(self, path: str) -> bool:
        path = os.path.abspath(path)
        for c in self.columns:
            if c.doc.path and os.path.normcase(c.doc.path) == os.path.normcase(path):
                self.message.emit("この PDF はすでに追加されています", 4000)
                return False
        try:
            doc = ask_password(self, lambda pw: PdfDocument.open(path, pw), path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")
            return False
        if doc is None:
            return False
        self.add_doc(doc)
        return True

    def add_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "ページを集める PDF", "", "PDF (*.pdf)")
        for p in paths:
            self.add_file(p)

    def add_blank_dialog(self):
        dlg = NewPdfDialog(self)
        if dlg.exec():
            size, n = dlg.values()
            self.add_doc(PdfDocument.blank(size, n))

    def close_column(self, col: CollectColumn):
        if not col.maybe_save():
            return
        self.columns.remove(col)
        self.row.removeWidget(col)
        col.hide()
        col.doc.close()
        col.deleteLater()
        self._update_empty()
        self.stateChanged.emit()

    # ---- ページの移動・コピー
    def _on_drop(self, dst: CollectColumn, src_list: PageList, rows: list[int], at: int, copy: bool):
        src = src_list.column
        if not rows or src not in self.columns:
            return
        try:
            if src is dst:
                new = dst.doc.copy_within(rows, at) if copy else dst.doc.move(rows, at)
                what = "コピー" if copy else "移動"
            else:
                if not copy and len(rows) >= src.doc.page_count:
                    QMessageBox.information(self, APP_NAME, "すべてのページを移すと元の PDF が空になります。\n"
                                            "残すページを1ページ以上にするか、Ctrl を押してコピーしてください。")
                    return
                new = dst.doc.insert_from(src.doc, rows, at, track_origin=True)
                what = "コピー" if copy else "移動"
                if not copy:
                    src.doc.delete(rows)
        except (EditError, IndexError) as e:
            QMessageBox.information(self, APP_NAME, str(e))
            return
        dst.refresh(new)
        dst.list.setFocus()
        self.message.emit(f"{len(rows)} ページを {dst.name()} へ{what}しました", 4000)

    # ---- 状態
    @property
    def is_modified(self) -> bool:
        return any(c.doc.is_modified for c in self.columns)

    def title(self) -> str:
        return "ページ集め" + ("*" if self.is_modified else "")

    def maybe_save(self) -> bool:
        for c in list(self.columns):
            if not c.maybe_save():
                return False
        return True

    def close_documents(self):
        for c in self.columns:
            c.doc.close()
        self.columns.clear()

    # ---- エクスプローラーからのドロップ
    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            f = u.toLocalFile()
            if f.lower().endswith(".pdf"):
                self.add_file(f)
        e.acceptProposedAction()
