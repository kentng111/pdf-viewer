"""しおり（目次）パネル。右クリックで追加・名前の変更・削除・並べ替え・階層の変更ができる。"""
from __future__ import annotations

import bisect

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QInputDialog, QMenu, QTreeWidget, QTreeWidgetItem

from .document import PdfDocument

ROLE = Qt.ItemDataRole.UserRole
ENTRY = Qt.ItemDataRole.UserRole + 1   # outline_entries() 内の番号


class OutlinePanel(QTreeWidget):
    navigate = Signal(int, object)   # (表示中の並びでのページ番号, ページ座標の y または None)
    edited = Signal(list, str)       # (新しいしおりの一覧, 操作の説明)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setColumnCount(1)
        self.setExpandsOnDoubleClick(False)
        self.setIndentation(14)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.itemClicked.connect(self._on_click)
        self.itemActivated.connect(self._on_click)
        self.doc: PdfDocument | None = None
        self._index: list[tuple[int, QTreeWidgetItem]] = []   # (ページ, 項目) をページ順に
        self.current_page = lambda: 0                          # 今のページを返す関数（タブが設定）
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        for seq, fn in (("F2", self.rename), ("Delete", self.delete),
                        ("Alt+Up", lambda: self.move(-1)), ("Alt+Down", lambda: self.move(1)),
                        ("Alt+Right", lambda: self.shift_level(1)), ("Alt+Left", lambda: self.shift_level(-1))):
            sc = QShortcut(QKeySequence(seq), self, fn)
            sc.setContext(Qt.ShortcutContext.WidgetShortcut)

    def set_document(self, doc: PdfDocument | None):
        self.doc = doc
        self.rebuild()

    def has_outline(self) -> bool:
        return bool(self._index)

    def rebuild(self):
        """ページ構成が変わったときも呼ぶ（しおりの移動先を今の並びに付け替える）。"""
        expanded = {self._path(it) for it in self._all_items() if it.isExpanded()}
        first_time = not self._index and not expanded
        self.clear()
        self._index = []
        entries = self.doc.outline() if self.doc else []
        if not entries:
            it = QTreeWidgetItem(["しおりはありません"])
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.addTopLevelItem(it)
            return
        stack: list[QTreeWidgetItem] = []
        for k, (lvl, title, src, src_page, to) in enumerate(entries):
            page = self.doc.find_page(src, src_page) if src_page >= 0 else None
            it = QTreeWidgetItem([title])
            it.setData(0, ROLE, (page, to))
            it.setData(0, ENTRY, k)
            if page is None:
                it.setForeground(0, self.palette().placeholderText())
                it.setToolTip(0, f"{title}（ページが削除されています）")
            else:
                it.setToolTip(0, f"{title}  —  {page + 1} ページ")
                self._index.append((page, it))
            while len(stack) >= lvl:
                stack.pop()
            if stack:
                stack[-1].addChild(it)
            else:
                self.addTopLevelItem(it)
            stack.append(it)
        self._index.sort(key=lambda t: t[0])
        if first_time:
            self.expandToDepth(0)
        else:
            for it in self._all_items():
                if self._path(it) in expanded:
                    it.setExpanded(True)

    def highlight_page(self, page: int):
        """表示中のページを含むしおり項目を選択状態にする（クリック扱いにはしない）。"""
        if not self._index:
            return
        pages = [p for p, _ in self._index]
        k = bisect.bisect_right(pages, page) - 1
        if k < 0:
            self.clearSelection()
            return
        it = self._index[k][1]
        if self.currentItem() is not it:
            self.blockSignals(True)
            self.setCurrentItem(it)
            self.blockSignals(False)
            self.scrollToItem(it)

    def _on_click(self, item: QTreeWidgetItem, _col=0):
        data = item.data(0, ROLE)
        if data and data[0] is not None:
            self.navigate.emit(data[0], data[1])

    # ---------------------------------------------------------------- 編集
    def _menu(self, pos):
        if not self.doc:
            return
        it = self.itemAt(pos)
        if it is not None:
            self.setCurrentItem(it)
        has = self._sel() is not None
        m = QMenu(self)
        m.addAction("今のページにしおりを追加...", self.add)
        a = m.addAction("子のしおりとして追加...", lambda: self.add(child=True))
        a.setEnabled(has)
        m.addSeparator()
        for label, fn, sc in (("名前を変更...", self.rename, "F2"), ("移動先を今のページにする", self.retarget, ""),
                              ("削除", self.delete, "Delete")):
            a = m.addAction(label + (f"\t{sc}" if sc else ""), fn)
            a.setEnabled(has)
        m.addSeparator()
        for label, fn, sc in (("上へ", lambda: self.move(-1), "Alt+↑"), ("下へ", lambda: self.move(1), "Alt+↓"),
                              ("階層を下げる（右へ）", lambda: self.shift_level(1), "Alt+→"),
                              ("階層を上げる（左へ）", lambda: self.shift_level(-1), "Alt+←")):
            a = m.addAction(f"{label}\t{sc}", fn)
            a.setEnabled(has)
        m.exec(self.viewport().mapToGlobal(pos))

    def _sel(self) -> int | None:
        it = self.currentItem()
        k = it.data(0, ENTRY) if it is not None else None
        return k if isinstance(k, int) else None

    def _entries(self) -> list[tuple]:
        return list(self.doc.outline_entries()) if self.doc else []

    @staticmethod
    def _subtree_end(entries, k) -> int:
        lvl = entries[k][0]
        j = k + 1
        while j < len(entries) and entries[j][0] > lvl:
            j += 1
        return j

    def _emit(self, entries, desc, select: int | None = None):
        self._select_after = select
        self.edited.emit(entries, desc)

    def _target_here(self) -> tuple[int, int]:
        ref = self.doc.pages[self.current_page()]
        return ref.src, ref.index

    def add(self, child: bool = False):
        if not self.doc:
            return
        title, ok = QInputDialog.getText(self, "しおりを追加", "しおりの名前:",
                                         text=f"{self.current_page() + 1} ページ")
        if not ok or not title.strip():
            return
        entries = self._entries()
        src, pno = self._target_here()
        k = self._sel()
        if k is None:
            # 選択なし: ページ順で入る位置に、いちばん上の階層で追加
            pos = len(entries)
            here = self.current_page()
            for j, e in enumerate(entries):
                p = self.doc.find_page(e[2], e[3])
                if e[0] == 1 and p is not None and p > here:
                    pos = j
                    break
            entries.insert(pos, (1, title.strip(), src, pno, None))
        else:
            lvl = entries[k][0] + (1 if child else 0)
            pos = self._subtree_end(entries, k) if not child else k + 1
            entries.insert(pos, (lvl, title.strip(), src, pno, None))
        self._emit(entries, "しおりを追加", pos)

    def rename(self):
        k = self._sel()
        if k is None:
            return
        entries = self._entries()
        title, ok = QInputDialog.getText(self, "名前を変更", "しおりの名前:", text=entries[k][1])
        if ok and title.strip() and title != entries[k][1]:
            lvl, _t, src, pno, to = entries[k]
            entries[k] = (lvl, title.strip(), src, pno, to)
            self._emit(entries, "しおりの名前を変更", k)

    def retarget(self):
        k = self._sel()
        if k is None:
            return
        entries = self._entries()
        lvl, title, _s, _p, _to = entries[k]
        src, pno = self._target_here()
        entries[k] = (lvl, title, src, pno, None)
        self._emit(entries, "しおりの移動先を変更", k)

    def delete(self):
        k = self._sel()
        if k is None:
            return
        entries = self._entries()
        end = self._subtree_end(entries, k)
        del entries[k:end]
        self._emit(entries, "しおりを削除", min(k, len(entries) - 1) if entries else None)

    def move(self, step: int):
        k = self._sel()
        if k is None:
            return
        entries = self._entries()
        lvl = entries[k][0]
        end = self._subtree_end(entries, k)
        block = entries[k:end]
        if step < 0:
            j = k - 1      # 1つ前の兄弟の先頭を探す
            while j >= 0 and entries[j][0] > lvl:
                j -= 1
            if j < 0 or entries[j][0] != lvl:
                return
            new = entries[:j] + block + entries[j:k] + entries[end:]
            self._emit(new, "しおりを移動", j)
        else:
            if end >= len(entries) or entries[end][0] != lvl:
                return
            nend = self._subtree_end(entries, end)
            new = entries[:k] + entries[end:nend] + block + entries[nend:]
            self._emit(new, "しおりを移動", k + (nend - end))

    def shift_level(self, step: int):
        k = self._sel()
        if k is None:
            return
        entries = self._entries()
        lvl = entries[k][0]
        if step > 0 and (k == 0 or entries[k - 1][0] < lvl):
            return            # 直前に同じ階層の項目がないと下げられない
        if step < 0 and lvl == 1:
            return
        end = self._subtree_end(entries, k)
        for j in range(k, end):
            e = entries[j]
            entries[j] = (e[0] + step,) + tuple(e[1:])
        self._emit(entries, "しおりの階層を変更", k)

    def select_entry(self, k: int | None):
        if k is None:
            return
        for it in self._all_items():
            if it.data(0, ENTRY) == k:
                self.setCurrentItem(it)
                self.scrollToItem(it)
                return

    def _all_items(self):
        out = []
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            it = stack.pop()
            out.append(it)
            stack.extend(it.child(i) for i in range(it.childCount()))
        return out

    @staticmethod
    def _path(item: QTreeWidgetItem) -> tuple:
        parts = []
        while item is not None:
            parts.append(item.text(0))
            item = item.parent()
        return tuple(reversed(parts))
