"""サムネイル一覧（左サイドバー）と、メイン画面の一覧ビュー（大きさを変えられるグリッド）。

- 見えているサムネイルだけを、イベントループの合間に少しずつ描画（遅延描画）
- ドラッグ＆ドロップで並べ替え（実際の移動は PdfDocument に依頼 → 元に戻せる）
- エクスプローラーから PDF・画像をドロップするとその位置に挿入
- 別のタブ・別のウィンドウ（別に起動したこのアプリ）とページをやり取りできる
- 色タグ: サイドバーではサムネイルの左に、一覧ビューでは左上に色の丸。サイドバーでマウスを乗せると
  下に色の丸が並び、クリックで付ける / 外す（colorToggled）
  ページとページの間に落とすと挿入、ページの真ん中に落とすとそのページと差し替え
  Shift を押しながら落とすと移動（元の文書から消える）
"""
from __future__ import annotations

import os
import time
from collections import OrderedDict

from PySide6.QtCore import (QAbstractListModel, QByteArray, QMimeData, QModelIndex, QPoint,
                            QRect, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QDrag, QFont, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QListView, QStyle,
                               QStyledItemDelegate)

from .color_tags import draw_dot, draw_dots
from .document import IMAGE_EXTS, PageRef, PdfDocument
from .viewer import pixmap_to_qpixmap

THUMB_W, THUMB_H = 140, 180   # サイドバーのサムネイル画像の最大サイズ（論理px）
LABEL_H = 16     # ページ番号の欄（実際は文字の高さに合わせる）
PAD = 6          # 左右の余白
PAD_TOP = 2      # 上下は詰める（ページの間隔をできるだけ狭く）
PAD_BOTTOM = 1
SHADOW = 2       # 画像の右下の影
MIME = "application/x-pdfviewer-pages"         # 同じアプリ内: 行番号
MIME_PDF = "application/x-pdfviewer-pdf"       # 別のウィンドウ（別プロセス）へ: ページの PDF データ
MIME_OWNER = "application/x-pdfviewer-owner"   # ドラッグ元のプロセス
CACHE_MAX = 600
GRID_MIN, GRID_MAX = 80, 480                   # 一覧ビューの大きさの範囲（幅 px）
COLOR_ROLE = Qt.ItemDataRole.UserRole + 1      # ページの色タグ
GUTTER = 12      # サイドバーのサムネイルの左の、色の丸の欄
DOT = 8          # サイドバーの色の丸の大きさ
HOVER_DOT = 14   # マウスを乗せたときに出す、色を付ける丸の大きさ


class PagesMime(QMimeData):
    """ドラッグするページ。PDF データは別のウィンドウに落とされたときだけ作る（重いので）。"""

    def __init__(self, doc: PdfDocument, rows: list[int]):
        super().__init__()
        self.doc, self.rows = doc, rows
        self.setData(MIME, QByteArray(",".join(map(str, rows)).encode()))
        self.setData(MIME_OWNER, QByteArray(str(os.getpid()).encode()))
        self._pdf: bytes | None = None

    def formats(self):
        return [MIME, MIME_OWNER, MIME_PDF]

    def hasFormat(self, fmt):
        return fmt in self.formats()

    def retrieveData(self, fmt, _type=None):
        if fmt == MIME_PDF:
            if self._pdf is None:
                out = self.doc.build(self.rows, with_toc=False)
                try:
                    self._pdf = out.tobytes(garbage=1, deflate=True)
                finally:
                    out.close()
            return QByteArray(self._pdf)
        return super().retrieveData(fmt, _type)


class ThumbnailModel(QAbstractListModel):
    updated = Signal()

    def __init__(self, parent=None, width: int = THUMB_W):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self.dpr = 1.0
        self.tw, self.th = width, round(width * THUMB_H / THUMB_W)
        self.palette_colors: list[str] = []   # マウスを乗せたときに並べる色（設定の色＋文書の色）
        self._cache: OrderedDict[PageRef, QPixmap] = OrderedDict()
        self._queue: OrderedDict[PageRef, int] = OrderedDict()
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._render_some)

    def set_document(self, doc: PdfDocument | None):
        self.beginResetModel()
        self.doc = doc
        self._cache.clear()
        self._queue.clear()
        self.endResetModel()

    def refresh(self):
        """ページ構成が変わったとき（キャッシュは PageRef キーなので再利用）。"""
        self.beginResetModel()
        self._queue.clear()
        self.endResetModel()

    def set_thumb_width(self, width: int):
        """サムネイルの大きさを変える（一覧ビューの拡大縮小）。"""
        width = max(GRID_MIN, min(GRID_MAX, int(width)))
        if width == self.tw:
            return
        self.tw, self.th = width, round(width * THUMB_H / THUMB_W)
        self._queue.clear()
        # キャッシュは消さず、描き直すまで古い大きさの絵を引き伸ばして使う（ちらつき防止）
        self.layoutChanged.emit()

    def set_dpr(self, dpr: float):
        if abs(dpr - self.dpr) > 1e-3:
            self.dpr = dpr
            self._cache.clear()
            self.updated.emit()

    # ---------------------------------------------------------------- model
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() or not self.doc else self.doc.page_count

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not self.doc:
            return None
        row = index.row()
        if role == Qt.ItemDataRole.DisplayRole:
            label = self.doc.page_label(row)   # PDF の論理ページ番号（i, ii など）
            return f"{row + 1}  ({label})" if label and label != str(row + 1) else str(row + 1)
        if role == Qt.ItemDataRole.DecorationRole:
            key = (self.doc.pages[row], self.doc.page_version(row), self.tw)
            pm = self._cache.get(key)
            if pm is None:
                self._queue[key] = row
                self._queue.move_to_end(key)
                self._timer.start()
                for k2, old in self._cache.items():   # 描き直すまで前の版・前の大きさを表示
                    if k2[0] == key[0]:
                        pm = old
            else:
                self._cache.move_to_end(key)
            return pm
        if role == COLOR_ROLE:
            return self.doc.page_colors(row)
        if role == Qt.ItemDataRole.UserRole:   # 表示サイズ（論理px）
            w, h = self.doc.page_size(row)
            s = min(self.tw / w, self.th / h)
            return QSize(max(1, round(w * s)), max(1, round(h * s)))
        return None

    def flags(self, index):
        f = Qt.ItemFlag.ItemIsDropEnabled
        if index.isValid():
            f |= Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsDragEnabled
        return f

    def mimeTypes(self):
        return [MIME, MIME_PDF, "text/uri-list"]

    def mimeData(self, indexes):
        rows = sorted({i.row() for i in indexes})
        return PagesMime(self.doc, rows)

    def supportedDragActions(self):
        return Qt.DropAction.MoveAction | Qt.DropAction.CopyAction

    def supportedDropActions(self):
        return Qt.DropAction.MoveAction | Qt.DropAction.CopyAction

    # ---------------------------------------------------------------- render
    def _render_some(self):
        """最後に要求されたもの（＝今見えている所）から、約30msぶんだけ描画する。"""
        if not self.doc:
            return
        start = time.perf_counter()
        while self._queue and time.perf_counter() - start < 0.03:
            key, row = self._queue.popitem(last=True)
            ref, _ver, tw = key
            if key in self._cache or tw != self.tw:
                continue
            if row >= self.doc.page_count or self.doc.pages[row] != ref:
                try:
                    row = self.doc.pages.index(ref)
                except ValueError:
                    continue
            w, h = self.doc.page_size(row)
            zoom = min(self.tw / w, self.th / h) * self.dpr
            for k2 in [k for k in self._cache if k[0] == ref and k[2] != tw]:
                del self._cache[k2]          # 別の大きさの古い絵は捨てる
            self._cache[key] = pixmap_to_qpixmap(self.doc.render(row, zoom), self.dpr)
            while len(self._cache) > CACHE_MAX:
                self._cache.popitem(last=False)
        self.updated.emit()
        if self._queue:
            self._timer.start()


class ThumbnailDelegate(QStyledItemDelegate):
    def _gutter(self) -> int:
        v = self.parent()
        return GUTTER if isinstance(v, ThumbnailView) and not v.grid else 0

    def image_rect(self, r: QRect, index) -> QRect:
        """項目の中のページの絵の位置（描画とマウスの当たり判定で共通）。"""
        size: QSize = index.data(Qt.ItemDataRole.UserRole)
        g = self._gutter()
        img = QRect(0, 0, size.width(), size.height())
        img.moveTop(r.y() + PAD_TOP)
        img.moveLeft(r.x() + g + (r.width() - g - size.width()) // 2)
        return img

    @staticmethod
    def hover_rects(img: QRect, n: int) -> list[QRect]:
        """マウスを乗せたときの色の丸の位置（絵の下側に、入りきらなければ上の段へ）。"""
        d, gap = HOVER_DOT, 5
        per = max(1, (img.width() - 8 + gap) // (d + gap))
        out = []
        for k in range(n):
            row, col = divmod(k, per)
            cnt = min(per, n - row * per)
            x0 = img.center().x() - (cnt * (d + gap) - gap) // 2
            out.append(QRect(x0 + col * (d + gap), img.bottom() - 6 - d - row * (d + gap), d, d))
        return out

    def _size(self, index):
        m = index.model()
        return (m.tw, m.th) if m is not None and hasattr(m, "tw") else (THUMB_W, THUMB_H)

    @staticmethod
    def _label_h(option) -> int:
        return max(LABEL_H, option.fontMetrics.height())

    def sizeHint(self, option, index):
        # 高さはそのページの実際の縦横比で決める（横長のページの上に空きができないように）
        tw, th = self._size(index)
        size = index.data(Qt.ItemDataRole.UserRole)
        h = size.height() if isinstance(size, QSize) else th
        return QSize(tw + 2 * PAD + self._gutter(), PAD_TOP + h + SHADOW + self._label_h(option) + PAD_BOTTOM)

    def paint(self, p: QPainter, option, index):
        p.save()
        tw, th = self._size(index)
        r = option.rect
        selected = option.state & QStyle.StateFlag.State_Selected
        pal = option.palette
        if selected:
            c = pal.color(QPalette.ColorRole.Highlight)
            c.setAlpha(90)
            p.fillRect(r.adjusted(1, 0, -1, 0), c)
        img = self.image_rect(r, index)
        p.fillRect(img.translated(SHADOW, SHADOW), QColor(0, 0, 0, 60))
        p.fillRect(img, Qt.GlobalColor.white)
        pm = index.data(Qt.ItemDataRole.DecorationRole)
        if pm is not None:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawPixmap(img, pm)
        if selected:
            p.setPen(QPen(pal.color(QPalette.ColorRole.Highlight), 2))
            p.drawRect(img.adjusted(-1, -1, 1, 1))
        else:
            p.setPen(QPen(QColor(160, 160, 160), 1))
            p.drawRect(img)
        p.setPen(pal.color(QPalette.ColorRole.Text))
        text = option.fontMetrics.elidedText(index.data() or "", Qt.TextElideMode.ElideRight, r.width() - 4)
        p.drawText(QRect(r.x(), img.bottom() + 1 + SHADOW, r.width(), self._label_h(option)),
                   Qt.AlignmentFlag.AlignCenter, text)
        colors = index.data(COLOR_ROLE) or ()
        if colors:
            if self._gutter():       # サイドバー: 絵の左に縦に並べる
                x = img.left() - GUTTER + (GUTTER - DOT) // 2 - 1
                draw_dots(p, x, img.top() + 2, colors, DOT, True)
            else:                    # 一覧: 絵の左上に横に並べる
                d = max(10, min(18, img.width() // 12))
                draw_dots(p, img.left() + 4, img.top() + 4, colors, d, False)
        v = self.parent()
        if self._gutter() and getattr(v, "_hover_row", -1) == index.row():
            self._paint_hover(p, img, index, colors)
        p.restore()

    def _paint_hover(self, p: QPainter, img: QRect, index, colors):
        pal = getattr(index.model(), "palette_colors", []) or []
        if not pal:
            return
        rects = self.hover_rects(img, len(pal))
        box = rects[0].united(rects[-1]).adjusted(-4, -4, 4, 4)
        for r in rects[1:]:
            box = box.united(r.adjusted(-4, -4, 4, 4))
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(QColor(255, 255, 255, 215))
        p.drawRoundedRect(box, 6, 6)
        p.restore()
        hot = getattr(self.parent(), "_hover_dot", None)
        for c, r in zip(pal, rects):
            on = c in colors
            draw_dot(p, r.adjusted(-1, -1, 1, 1) if hot == c else r, c, filled=on, ring=False)
            if on:                  # 付いている色は濃い縁
                p.save()
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p.setPen(QPen(QColor(30, 30, 30, 160), 1.2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(r.adjusted(-2, -2, 2, 2))
                p.restore()


class ThumbnailView(QListView):
    """並べ替え・挿入・差し替えのドロップを自前で処理するリスト（grid=True で一覧ビュー）。"""
    pagesMoved = Signal(list, int)      # (移動する行, 挿入位置)
    filesDropped = Signal(list, int, int)    # (PDF・画像のパス, 挿入位置, 差し替える行 or -1)
    pagesFromOtherView = Signal(object, list, int, bool, int)   # (ドラッグ元, 行, 挿入位置, 移動か, 差し替え行)
    pdfDataDropped = Signal(bytes, int, int)   # 別のウィンドウから (PDF データ, 挿入位置, 差し替え行 or -1)
    pagesDraggedOut = Signal(list)      # 別のウィンドウへ移動されたページ（元から消す）
    zoomRequested = Signal(int)         # Ctrl+ホイール (+1 / -1)
    colorToggled = Signal(int, str)     # (ページ, 色): マウスを乗せて出した色の丸をクリック

    def __init__(self, parent=None, grid: bool = False):
        super().__init__(parent)
        self.grid = grid
        self.setItemDelegate(ThumbnailDelegate(self))
        self.setUniformItemSizes(False)     # ページごとの高さ（横長のページは低く）
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)   # 自前で線を描く
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        if grid:
            self.setViewMode(QListView.ViewMode.IconMode)
            self.setFlow(QListView.Flow.LeftToRight)
            self.setWrapping(True)
            self.setResizeMode(QListView.ResizeMode.Adjust)
            self.setMovement(QListView.Movement.Snap)   # IconMode でも自由配置にしない
            self.setSpacing(0)                          # 間隔は項目の中の余白だけ
        else:
            self.setMinimumWidth(THUMB_W + 2 * PAD + GUTTER + 24)
            self.setMouseTracking(True)          # マウスを乗せたら色の丸を出す
        self._hover_row = -1
        self._hover_dot: str | None = None
        self._drop: tuple[str, int] | None = None     # ("insert", 位置) / ("replace", 行)
        self._autoscroll = QTimer(self, interval=40)
        self._autoscroll.timeout.connect(self._do_autoscroll)
        self._scroll_dir = 0

    def selected_rows(self) -> list[int]:
        return sorted(i.row() for i in self.selectionModel().selectedIndexes())

    def select_rows(self, rows, current: int | None = None):
        from PySide6.QtCore import QItemSelection
        sm = self.selectionModel()
        model = self.model()
        sel = QItemSelection()
        for r in rows:
            if 0 <= r < model.rowCount():
                sel.select(model.index(r, 0), model.index(r, 0))
        sm.select(sel, sm.SelectionFlag.ClearAndSelect)    # 選択の変更通知は1回だけ
        if current is None and rows:
            current = rows[0]
        if current is not None and 0 <= current < model.rowCount():
            idx = model.index(current, 0)
            sm.setCurrentIndex(idx, sm.SelectionFlag.NoUpdate)
            self.scrollTo(idx)

    def row_at_global(self, gp) -> int:
        idx = self.indexAt(self.viewport().mapFromGlobal(gp))
        return idx.row() if idx.isValid() else -1

    def current_row(self) -> int | None:
        idx = self.currentIndex()
        return idx.row() if idx.isValid() else None

    # ---------------------------------------------------------------- 色タグ（マウスを乗せて付ける）
    def _hover_hit(self, pos) -> tuple[int, str | None]:
        idx = self.indexAt(pos)
        if not idx.isValid() or self.grid:
            return -1, None
        pal = getattr(self.model(), "palette_colors", []) or []
        dl = self.itemDelegate()
        img = dl.image_rect(self.visualRect(idx), idx)
        for c, r in zip(pal, dl.hover_rects(img, len(pal))):
            if r.adjusted(-2, -2, 2, 2).contains(pos):
                return idx.row(), c
        return idx.row(), None

    def _set_hover(self, row: int, dot):
        if (row, dot) == (self._hover_row, self._hover_dot):
            return
        old = self._hover_row
        self._hover_row, self._hover_dot = row, dot
        m = self.model()
        for r in {old, row}:
            if m is not None and 0 <= r < m.rowCount():
                self.viewport().update(self.visualRect(m.index(r, 0)))

    def mouseMoveEvent(self, e):
        if not e.buttons():
            self._set_hover(*self._hover_hit(e.position().toPoint()))
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self._set_hover(-1, None)
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.grid:
            row, dot = self._hover_hit(e.position().toPoint())
            if dot is not None:
                e.accept()
                self.colorToggled.emit(row, dot)
                self.viewport().update()
                return
        super().mousePressEvent(e)

    def wheelEvent(self, e):
        if self.grid and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoomRequested.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)

    # ---------------------------------------------------------------- ドラッグ開始
    def startDrag(self, actions):
        rows = self.selected_rows()
        if not rows or self.model() is None or self.model().doc is None:
            return
        md = self.model().mimeData([self.model().index(r, 0) for r in rows])
        drag = QDrag(self)
        drag.setMimeData(md)
        drag.setPixmap(self._drag_pixmap(rows))
        drag.setHotSpot(QPoint(20, 20))
        res = drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)
        # 同じアプリ内のドロップは必ず CopyAction を返す（移動は受け取った側が処理する）。
        # MoveAction が返るのは、別のウィンドウ（別プロセス）が Shift+ドロップで受け取ったときだけ。
        if res == Qt.DropAction.MoveAction:
            self.pagesDraggedOut.emit(rows)

    def _drag_pixmap(self, rows: list[int]) -> QPixmap:
        pm = self.model().data(self.model().index(rows[0], 0), Qt.ItemDataRole.DecorationRole)
        out = QPixmap(96, 110)
        out.fill(Qt.GlobalColor.transparent)
        p = QPainter(out)
        if pm is not None:
            img = pm.scaled(80, 100, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            if len(rows) > 1:
                p.fillRect(QRect(10, 4, img.width() // max(1, int(img.devicePixelRatio())),
                                 img.height() // max(1, int(img.devicePixelRatio()))), QColor(200, 200, 200))
            p.setOpacity(0.85)
            p.drawPixmap(4, 8, img)
            p.setOpacity(1.0)
        if len(rows) > 1:
            p.setBrush(QColor(31, 120, 230))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(62, 78, 30, 30)
            f = QFont(p.font())
            f.setBold(True)
            f.setPixelSize(13)
            p.setFont(f)
            p.setPen(Qt.GlobalColor.white)
            p.drawText(QRect(62, 78, 30, 30), Qt.AlignmentFlag.AlignCenter, str(len(rows)))
        p.end()
        return out

    # ---------------------------------------------------------------- DnD
    def _row_at(self, pos) -> int:
        idx = self.indexAt(pos)
        n = self.model().rowCount()
        if not idx.isValid():
            if n == 0:
                return 0
            last = self.visualRect(self.model().index(n - 1, 0))
            if self.grid:
                after = pos.y() > last.bottom() or (pos.y() >= last.top() and pos.x() > last.right())
                if after:
                    return n
                # 行の右の余白などは、その行の最後の後ろ
                for r in range(n):
                    rect = self.visualRect(self.model().index(r, 0))
                    if rect.top() <= pos.y() <= rect.bottom() and pos.x() < rect.left():
                        return r
                return n if pos.y() > last.top() else 0
            return n if pos.y() > last.top() else 0
        rect = self.visualRect(idx)
        if self.grid:
            return idx.row() + (1 if pos.x() > rect.center().x() else 0)
        return idx.row() + (1 if pos.y() > rect.center().y() else 0)

    def _drop_target(self, pos, from_self: bool) -> tuple[str, int]:
        """ページの真ん中なら差し替え、それ以外は挿入。自分の中での並べ替えは常に挿入。"""
        idx = self.indexAt(pos)
        if idx.isValid() and not from_self:
            rect = self.visualRect(idx)
            inner = rect.adjusted(rect.width() // 4, rect.height() // 4, -rect.width() // 4, -rect.height() // 4)
            if inner.contains(pos):
                return "replace", idx.row()
        return "insert", self._row_at(pos)

    def _accepts(self, md: QMimeData) -> bool:
        if md.hasFormat(MIME) or md.hasFormat(MIME_PDF):
            return True
        return any(u.toLocalFile().lower().endswith((".pdf",) + IMAGE_EXTS) for u in md.urls())

    @staticmethod
    def _external(e) -> bool:
        """別のプロセスからのページのドラッグか。"""
        md = e.mimeData()
        return md.hasFormat(MIME_PDF) and not isinstance(e.source(), ThumbnailView)

    def dragEnterEvent(self, e):
        if self._accepts(e.mimeData()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not self._accepts(e.mimeData()):
            e.ignore()
            return
        pos = e.position().toPoint()
        self._drop = self._drop_target(pos, e.source() is self)
        h = self.viewport().height()
        self._scroll_dir = -1 if pos.y() < 30 else (1 if pos.y() > h - 30 else 0)
        if self._scroll_dir and not self._autoscroll.isActive():
            self._autoscroll.start()
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if e.source() is self or shift:
            e.setDropAction(Qt.DropAction.MoveAction)
        else:
            e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        self.viewport().update()

    def _do_autoscroll(self):
        if not self._scroll_dir:
            self._autoscroll.stop()
            return
        sb = self.verticalScrollBar()
        sb.setValue(sb.value() + self._scroll_dir * 20)

    def dragLeaveEvent(self, e):
        self._drop = None
        self._scroll_dir = 0
        self.viewport().update()

    def dropEvent(self, e):
        mode, row = self._drop_target(e.position().toPoint(), e.source() is self)
        replace = row if mode == "replace" else -1
        at = row if mode == "insert" else row
        self._drop = None
        self._scroll_dir = 0
        self.viewport().update()
        md = e.mimeData()
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if md.hasFormat(MIME) and e.source() is self:
            rows = [int(x) for x in bytes(md.data(MIME)).decode().split(",") if x]
            # CopyAction を返して、Qt 側に元の行を削除させない（移動は自前で行う）
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.pagesMoved.emit(rows, row)
            return
        if md.hasFormat(MIME) and isinstance(e.source(), ThumbnailView):
            # 同じアプリの別のタブ・別の表示から: コピー（Shift を押しながらなら移動）
            rows = [int(x) for x in bytes(md.data(MIME)).decode().split(",") if x]
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.pagesFromOtherView.emit(e.source(), rows, at, shift, replace)
            return
        if md.hasFormat(MIME_PDF):
            # 別に起動したこのアプリのウィンドウから: PDF データで受け取る
            data = bytes(md.data(MIME_PDF))
            if not data:
                e.ignore()
                return
            e.setDropAction(Qt.DropAction.MoveAction if shift else Qt.DropAction.CopyAction)
            e.accept()
            self.pdfDataDropped.emit(data, at, replace)
            return
        files = [u.toLocalFile() for u in md.urls() if u.toLocalFile().lower().endswith((".pdf",) + IMAGE_EXTS)]
        if files:
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()
            self.filesDropped.emit(files, at, replace)
            return
        e.ignore()

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._drop is None:
            return
        n = self.model().rowCount()
        if n == 0:
            return
        p = QPainter(self.viewport())
        hl = self.palette().color(QPalette.ColorRole.Highlight)
        mode, row = self._drop
        if mode == "replace":
            rect = self.visualRect(self.model().index(row, 0)).adjusted(2, 2, -2, -2)
            fill = QColor(hl)
            fill.setAlpha(60)
            p.fillRect(rect, fill)
            p.setPen(QPen(hl, 3))
            p.drawRect(rect)
            p.drawText(rect.adjusted(0, 0, 0, -LABEL_H - PAD), Qt.AlignmentFlag.AlignCenter, "差し替え")
            return
        p.setPen(QPen(hl, 3))
        if self.grid:
            if row < n:
                rect = self.visualRect(self.model().index(row, 0))
                x = rect.left()
            else:
                rect = self.visualRect(self.model().index(n - 1, 0))
                x = rect.right()
            p.drawLine(x, rect.top() + 4, x, rect.bottom() - 4)
            return
        if row < n:
            y = self.visualRect(self.model().index(row, 0)).top()
        else:
            y = self.visualRect(self.model().index(n - 1, 0)).bottom()
        p.drawLine(4, y, self.viewport().width() - 4, y)
