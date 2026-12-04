"""ページビュー（連続 / 単ページ、1列 / 見開き）。

- 画面に見えているページ（と前後）だけを描画する遅延描画
- 描画はイベントループの合間に1ページずつ行い、UI を止めない
- 高DPI: devicePixelRatio 倍の解像度で描画してくっきり表示
- 高倍率で全体を描くと巨大になるページは、見えている部分だけ描画
- 見開き（表紙単独・右綴じ）、表示だけの回転、ページの色（反転・ダーク・セピア）
- リンクのクリック、手のひらツール、戻る / 進む
- 注釈ツール（ハイライト・図形・ペンなど）での描画と、注釈の選択・移動
- ナビゲーター: 拡大中、ページ全体のどこを見ているかを右下に小さく表示（クリック・ドラッグで移動）
"""
from __future__ import annotations

import math
import os
import time
from collections import OrderedDict

import pymupdf as fitz
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QGuiApplication, QImage,
                           QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QAbstractScrollArea, QMenu

from .annots import DASH_STYLES, STYLED_KINDS
from .document import PageRef, PdfDocument
from .measure import Measurements, snap_angle
from .measure_calc import SNAP_DEG, square_corner

PT_TO_PX = 96 / 72          # 100% = 実寸（96dpi の論理ピクセル）
GAP = 10                    # 行と行・周囲の余白（論理px）
SPREAD_GAP = 4              # 見開きの左右ページの間
MIN_ZOOM, MAX_ZOOM = 10.0, 1600.0
FULL_RENDER_LIMIT = 16_000_000   # これより大きいページ全体描画はしない（ピクセル数）
PREVIEW_LIMIT = 3_000_000        # 部分描画時の下敷き用プレビューの上限
CACHE_BYTES = 300 * 1024 * 1024
HISTORY_MAX = 100

# ページの色: (黒をこの色に, 白をこの色に)。None は無加工
PAGE_COLORS = {
    "normal": None,
    "invert": "invert",
    "dark": (0xD6D8DC, 0x1F2125),
    "sepia": (0x3B2F20, 0xF4ECD8),
}
TEXT_TOOLS = ("text", "highlight", "underline", "strikeout")     # 文字を選ぶ操作のツール
# 範囲をドラッグして使うツール（墨消し・白塗り・文字や画像の書き込み・リンク・拡大鏡）
CONTENT_TOOLS = ("redact", "whiteout", "erase_white", "put_text", "put_image", "link", "zoom")
DRAW_TOOLS = ("note", "freetext", "rect", "circle", "line", "arrow", "ink", "stamp") + CONTENT_TOOLS
MEASURE_TOOLS = ("measure", "measure_area")         # 計測（長さ / 面積）。点を順にクリックして測る
LASER_TOOL = "laser"                                 # レーザーポインター（ドラッグした軌跡が少しして消える。PDF には残らない）
SHIFT_SHAPES = ("rect", "circle")                    # Shift で正方形・正円になる
SHIFT_LINES = ("line", "arrow")                      # Shift で 15° ずつに寄る
ALL_TOOLS = ("hand", "area") + TEXT_TOOLS + DRAW_TOOLS + MEASURE_TOOLS + (LASER_TOOL,)

PAGE_PAPER = {"normal": QColor(255, 255, 255), "invert": QColor(0, 0, 0),
              "dark": QColor(0x1F, 0x21, 0x25), "sepia": QColor(0xF4, 0xEC, 0xD8)}


def set_clipboard(text: str | None = None, image: QImage | None = None, tries: int = 5) -> None:
    """クリップボードに入れる。入らなかったら少し待ってやり直す。

    Windows では他のアプリ（クリップボード履歴など）が一瞬クリップボードを開いていると、
    書き込みが黙って失敗することがあるため。
    """
    cb = QGuiApplication.clipboard()
    if image is not None:
        cb.setImage(image)
    else:
        cb.setText(text or "")

    def check():
        md = cb.mimeData()
        ok = md is not None and (md.hasImage() if image is not None else cb.text() == text)
        if not ok and tries > 1:
            set_clipboard(text, image, tries - 1)

    QTimer.singleShot(150, check)


def pixmap_to_qpixmap(pix, dpr: float) -> QPixmap:
    img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                 QImage.Format.Format_RGB888).copy()
    qp = QPixmap.fromImage(img)
    qp.setDevicePixelRatio(dpr)
    return qp


class PageView(QAbstractScrollArea):
    currentPageChanged = Signal(int)
    zoomChanged = Signal(float)          # パーセント
    historyChanged = Signal()
    linkHovered = Signal(str)            # ステータスバー用（空文字で消す）
    message = Signal(str)
    openFileRequested = Signal(str, int)  # 別ファイルへのリンク (パス, ページ)
    selectionChanged = Signal(bool)       # テキスト選択の有無
    formFieldClicked = Signal(object)     # クリックされた入力欄
    annotRequested = Signal(str, int, object)       # (種類, ページ, 表示座標系でのデータ)
    annotSelected = Signal(object)                  # 選んだ注釈のキー（None で解除）
    annotMoveRequested = Signal(object, int, object, object)   # (キー, ページ, 始点, 終点)
    annotEditRequested = Signal(object)
    annotDeleteRequested = Signal(object)
    annotCopyRequested = Signal(object, int, object, object)    # Ctrl+ドラッグで複製 (キー, ページ, 始点, 終点)
    annotEndpointRequested = Signal(object, int, int, object)   # (キー, ページ, 0=始点/1=終点, 新しい位置)
    annotResizeRequested = Signal(object, int, object)          # (キー, ページ, 新しい矩形・表示座標)
    annotRotResizeRequested = Signal(object, int, object, object)   # 回した注釈の大きさ変更 (キー, ページ, 動かさない角, つかんだ角・表示座標)
    annotRotateRequested = Signal(object, int, float, object)   # (キー, ページ, 回す角度（時計回り・度）, 回転の中心・表示座標)
    measureScaleNeeded = Signal()                               # 縮尺が未設定のまま計測を始めようとした
    measureCalibrated = Signal(float)                           # 縮尺を決める2点を測り終えた（ページ上の長さ pt）
    linkEditRequested = Signal(int, object)                     # リンクツールで既存のリンクをクリック
    textEditFinished = Signal(int, object, str, object, object)  # その場で書いた文字 (ページ, 枠・表示座標, 文字, キー, 見た目)

    context_menu_hook = None   # 右クリックメニューに項目を足す関数 (menu, view)。主ウィンドウが設定する

    FIT_WIDTH, FIT_PAGE, CUSTOM = range(3)
    FIT_CONTENT = 3          # 余白を除いて幅に合わせる（設定ファイルに保存する値なので番号は変えない）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self._scale = PT_TO_PX           # 1pt あたりの論理ピクセル
        self._mode = self.FIT_WIDTH
        # レイアウト設定
        self._facing = False
        self._continuous = True
        self._cover = True
        self._rtl = False
        self._view_rot = 0
        self._color = "normal"
        self._hand = True
        self._tool = "hand"              # hand / text / area
        # 重ね描き
        self._hits: dict[int, list] = {}         # 検索ヒット（ページ座標）
        self._cur_hit: tuple[int, object] | None = None
        self._sel: tuple[tuple[int, int], tuple[int, int]] | None = None  # ((頁, 文字), (頁, 文字))
        self._area: tuple[int, QPoint, QPoint] | None = None              # 範囲指定中
        self.form_hit = None   # (ページ, x, y) -> 入力欄のキー or None を返す関数（タブが設定）
        self.annot_color = QColor(230, 30, 30)   # 描画中のプレビューに使う色・太さ
        self.annot_width = 1.5
        self.annot_alpha = 1.0                   # 描画中のプレビューの不透明度・線の種類（DASH_STYLES の番号）
        self.annot_dash = 0
        self.meas = Measurements()               # 計測（縮尺・結果）
        self._shape: dict | None = None          # 描画中の図形 {page, kind, pts(文書座標)}
        self._sel_annot: dict | None = None      # 選択中の注釈（page_annots の要素）
        self._annot_drag: tuple | None = None    # (注釈, 押した位置)
        self._annot_offset = QPoint(0, 0)
        self._end_drag: tuple | None = None      # (注釈, 0/1, 今の位置) 線の端をつかんで動かす
        self._resize_drag: tuple | None = None   # (注釈, 角 0..3, 今の位置) 角をつかんで大きさを変える
        self._rot_drag: dict | None = None       # 回すつまみをつかんでいる間 {a, center, start, delta}
        self.laser_color = QColor(255, 32, 32)    # レーザーポインター
        self.laser_life = 1.5                    # 軌跡が消えるまでの秒数
        self._laser_strokes: list[list[tuple]] = []   # [[(x, y, 時刻)...]...] 文書座標
        self._laser_down = False
        self._line_pending: dict | None = None   # 線・矢印: 始点をクリックして終点を待っている
        self._laser_hover: QPointF | None = None
        self._laser_timer = QTimer(self, interval=16)
        self._laser_timer.timeout.connect(self._laser_tick)
        self._text_edit = None                   # その場で書く入力欄（InlineTextEditor）
        self._text_ctx: tuple | None = None      # (ページ, 枠・表示座標, 注釈のキー or None)
        self._nav_on = True                      # ナビゲーター（拡大時の全体表示）
        self._nav_drag = False
        self._nav_cache: dict = {}
        # レイアウト結果（文書座標・論理px）
        self._rows: list[list[int]] = []
        self._row_of: list[int] = []
        self._rects: list[QRect | None] = []
        self._row_rects: dict[int, QRect] = {}
        self._laid: list[int] = []       # 配置済みの行（単ページ表示では現在行だけ）
        self._row = 0                    # 単ページ表示での現在行
        self._content_w = 0
        self._content_h = 0
        self._current = 0
        # 描画キャッシュ
        self._cache: OrderedDict[tuple, QPixmap] = OrderedDict()
        self._cache_bytes = 0
        self._partial: dict[int, tuple] = {}   # ページ -> (キー, 文書座標の領域, pixmap)
        self._render_timer = QTimer(self, singleShot=True, interval=0)
        self._render_timer.timeout.connect(self._render_next)
        self._bg = QColor(90, 90, 96)
        self._pending: tuple[int, int, float] | None = None
        # 操作
        self._back: list[tuple[int, float]] = []
        self._fwd: list[tuple[int, float]] = []
        self._press = None               # (位置, スクロール値, リンク, ボタン)
        self._dragging = False
        self._wheel_acc = 0

        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.viewport().setAutoFillBackground(False)
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._on_scrolled)
        self._update_cursor()

    # ================================================================ 公開API
    def set_document(self, doc: PdfDocument | None) -> None:
        self.doc = doc
        self._clear_cache()
        self._current = 0
        self._row = 0
        self._back.clear()
        self._fwd.clear()
        self._hits, self._cur_hit = {}, None
        self.meas.clear()
        self.clear_selection()
        self._relayout(keep_position=False)
        self.verticalScrollBar().setValue(0)
        self.horizontalScrollBar().setValue(0)
        self._emit_current(force=True)
        self.historyChanged.emit()
        self.viewport().update()

    def document_changed(self, focus_page: int | None = None) -> None:
        """ページ構成が変わったとき呼ぶ（キャッシュは PageRef キーなので再利用される）。"""
        self._partial.clear()
        self.clear_selection()
        n = self.doc.page_count if self.doc else 0
        self._back = [h for h in self._back if h[0] < n]
        self._fwd = [h for h in self._fwd if h[0] < n]
        cur = min(self._current, max(0, n - 1))
        if focus_page is None and self._continuous:
            self._relayout(keep_position=True)
        else:
            self._current = cur
            self._relayout(keep_position=False)
            self.go_to_page(cur if focus_page is None else focus_page)
        self._emit_current(force=True)
        self.viewport().update()

    def set_background(self, color: QColor) -> None:
        self._bg = QColor(color)
        self.viewport().update()

    def current_page(self) -> int:
        return self._current

    def zoom_percent(self) -> float:
        return self._scale / PT_TO_PX * 100

    def fit_mode(self) -> int:
        return self._mode

    # ---- レイアウト設定
    def layout_options(self) -> dict:
        return {"facing": self._facing, "continuous": self._continuous,
                "cover": self._cover, "rtl": self._rtl}

    def set_layout(self, facing=None, continuous=None, cover=None, rtl=None) -> None:
        if facing is not None:
            self._facing = bool(facing)
        if continuous is not None:
            self._continuous = bool(continuous)
        if cover is not None:
            self._cover = bool(cover)
        if rtl is not None:
            self._rtl = bool(rtl)
        cur = self._current
        self._partial.clear()
        self._relayout(keep_position=False)
        self.go_to_page(cur)

    def view_rotation(self) -> int:
        return self._view_rot

    def rotate_view(self, degrees: int) -> None:
        self._view_rot = (self._view_rot + degrees) % 360
        cur = self._current
        self._partial.clear()
        self._relayout(keep_position=False)
        self.go_to_page(cur)

    def set_page_color(self, mode: str) -> None:
        if mode not in PAGE_COLORS or mode == self._color:
            return
        self._color = mode
        self._clear_cache()
        self.viewport().update()

    def set_navigator(self, on: bool) -> None:
        self._nav_on = bool(on)
        self.viewport().update()

    def _nav_geom(self):
        """ナビゲーターの (ページ, ビューポート上の枠, 縮尺)。ページが画面に収まっていれば None。"""
        if not self._nav_on or not self._laid or not self.doc or self._mode == self.FIT_CONTENT:
            return None
        vw, vh = self.viewport().width(), self.viewport().height()
        i = self._page_at(-self._ox() + vw / 2, -self._oy() + vh / 2)
        r = self._rects[i]
        # 拡大して横にはみ出したときだけ出す（幅に合わせる表示で縦に長いだけなら出さない）
        if r is None or r.width() <= vw - 2 * GAP:
            return None
        box = 170 if min(vw, vh) > 420 else 110
        sc = min(box / r.width(), box / r.height())
        w, h = r.width() * sc, r.height() * sc
        return i, QRectF(vw - w - 18, vh - h - 18, w, h), sc

    def _nav_pixmap(self, i: int, w: float, h: float):
        dpr = self.devicePixelRatioF()
        key = (self.doc.pages[i], self.doc.page_version(i), self._view_rot, self._color, round(w))
        pm = self._nav_cache.get(key)
        if pm is None:
            pw, ph = self._psize(i)
            pix = self._colorize(self.doc.render(i, w * dpr / pw, self._view_rot))
            pm = pixmap_to_qpixmap(pix, dpr)
            if len(self._nav_cache) > 8:
                self._nav_cache.clear()
            self._nav_cache[key] = pm
        return pm

    def _paint_navigator(self, p: QPainter):
        g = self._nav_geom()
        if g is None:
            return
        i, nav, sc = g
        r = self._rects[i]
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        bg = self.palette().window().color()
        bg.setAlpha(225)
        p.setBrush(bg)
        p.drawRoundedRect(nav.adjusted(-6, -6, 6, 6), 6, 6)
        p.drawPixmap(nav, self._nav_pixmap(i, nav.width(), nav.height()), QRectF())
        p.setPen(QPen(QColor(130, 130, 130), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(nav)
        view = QRectF(-self._ox(), -self._oy(), self.viewport().width(), self.viewport().height())
        vis = view.intersected(QRectF(r))
        if not vis.isEmpty():
            q = QRectF(nav.left() + (vis.left() - r.left()) * sc, nav.top() + (vis.top() - r.top()) * sc,
                       vis.width() * sc, vis.height() * sc)
            p.setPen(QPen(QColor(31, 120, 230), 2))
            p.setBrush(QColor(31, 120, 230, 45))
            p.drawRect(q)

    def _nav_scroll_to(self, pos: QPoint) -> bool:
        """ナビゲーター上の位置が画面の中央に来るようにスクロールする。"""
        g = self._nav_geom()
        if g is None:
            return False
        i, nav, sc = g
        r = self._rects[i]
        x = min(max(pos.x(), nav.left()), nav.right())
        y = min(max(pos.y(), nav.top()), nav.bottom())
        dx = r.left() + (x - nav.left()) / sc
        dy = r.top() + (y - nav.top()) / sc
        vw, vh = self.viewport().width(), self.viewport().height()
        self.horizontalScrollBar().setValue(int(dx - vw / 2))
        self.verticalScrollBar().setValue(int(dy - vh / 2) - self._oy_base())
        return True

    def set_hand_tool(self, on: bool) -> None:
        self.set_tool("hand" if on else "text")

    def set_tool(self, tool: str) -> None:
        """hand: ドラッグでスクロール / text: 文字を選択 / area: 範囲を画像でコピー"""
        if self._text_edit is not None and tool != self._tool:
            self._text_edit.finish(True)         # 書いている途中なら確定してから
        self._tool = tool if tool in ALL_TOOLS else "hand"
        self._hand = self._tool == "hand"
        self._line_pending = None
        if self._tool != LASER_TOOL:
            self._laser_strokes.clear()
            self._laser_down, self._laser_hover = False, None
            self._laser_timer.stop()
        if self._tool not in MEASURE_TOOLS:
            self.meas.cancel()           # 計測の途中は捨てる（測り終えたものは残る）
            self.viewport().update()
        if self._tool != "hand":
            self.select_annot(None)
        self._update_cursor()

    # ---- 検索ハイライト
    def set_search_hits(self, by_page: dict, current=None) -> None:
        self._hits = by_page
        self._cur_hit = current
        self.viewport().update()

    def show_hit(self, i: int, rect) -> None:
        """検索ヒットが見える位置までスクロールする（画面の上から1/3あたりに出す）。"""
        if not self._rows:
            return
        if self._rects[i] is None or not self._continuous:
            self.go_to_page(i)
        q = self._page_rect_to_doc(i, rect)
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vh, vw = self.viewport().height(), self.viewport().width()
        top = -self._oy()
        if not (top + 40 < q.top() and q.bottom() < top + vh - 40):
            vs.setValue(int(q.top() - vh / 3) - self._oy_base())
        if hs.maximum() > 0:
            left = hs.value()
            if not (left < q.left() and q.right() < left + vw):
                hs.setValue(int(q.center().x() - vw / 2))
        self._current = i
        self._emit_current(force=True)
        self.viewport().update()

    # ---- テキスト選択
    def has_selection(self) -> bool:
        return self._sel is not None and bool(self.selected_text())

    def clear_selection(self) -> None:
        had = self._sel is not None
        self._sel = None
        if had:
            self.selectionChanged.emit(False)
            self.viewport().update()

    def _sel_range(self):
        if not self._sel:
            return None
        a, b = self._sel
        return (a, b) if a <= b else (b, a)

    def selected_text(self) -> str:
        rng = self._sel_range()
        if not rng or not self.doc:
            return ""
        (p0, c0), (p1, c1) = rng
        parts = []
        for i in range(p0, p1 + 1):
            chars = self.doc.page_chars(i)
            if not chars:
                continue
            a = c0 if i == p0 else 0
            b = c1 if i == p1 else len(chars) - 1
            line, buf = None, []
            for rect, c, ln in chars[a:b + 1]:
                if line is not None and ln != line:
                    buf.append("\n")
                buf.append(c)
                line = ln
            parts.append("".join(buf).strip("\n"))
        return "\n".join(p for p in parts if p)

    def copy_selection(self) -> bool:
        text = self.selected_text()
        if text:
            set_clipboard(text=text)
            self.message.emit(f"{len(text)} 文字をコピーしました")
            return True
        return False

    def select_all_page(self) -> None:
        if not self.doc:
            return
        n = len(self.doc.page_chars(self._current))
        if n:
            self._sel = ((self._current, 0), (self._current, n - 1))
            self.selectionChanged.emit(True)
            self.viewport().update()

    def _char_at(self, i: int, px: float, py: float) -> int | None:
        """ページ座標の点に最も近い文字の番号。"""
        chars = self.doc.page_chars(i)
        if not chars:
            return None
        best, bd = None, None
        for k, (r, _c, _ln) in enumerate(chars):
            if r.x0 <= px <= r.x1 and r.y0 <= py <= r.y1:
                return k
            dy = 0 if r.y0 <= py <= r.y1 else min(abs(py - r.y0), abs(py - r.y1))
            dx = 0 if r.x0 <= px <= r.x1 else min(abs(px - r.x0), abs(px - r.x1))
            d = dy * 4 + dx            # 同じ行を優先
            if bd is None or d < bd:
                best, bd = k, d
        return best

    def _sel_rects(self, i: int) -> list:
        rng = self._sel_range()
        if not rng:
            return []
        (p0, c0), (p1, c1) = rng
        if not (p0 <= i <= p1):
            return []
        chars = self.doc.page_chars(i)
        if not chars:
            return []
        a = c0 if i == p0 else 0
        b = c1 if i == p1 else len(chars) - 1
        out, cur, line = [], None, None
        for r, _c, ln in chars[a:b + 1]:
            if cur is not None and ln == line:
                cur |= r
            else:
                if cur is not None:
                    out.append(cur)
                cur, line = fitz.Rect(r), ln
        if cur is not None:
            out.append(cur)
        return out

    def _page_rect_to_doc(self, i: int, rect, tf=None) -> QRectF:
        """ページ座標の矩形 → 文書座標（論理px）の矩形。"""
        mat, (bx, by) = tf or self.doc.display_transform(i, self._scale, self._view_rot)
        p0 = fitz.Point(rect.x0, rect.y0) * mat
        p1 = fitz.Point(rect.x1, rect.y1) * mat
        r = self._rects[i]
        return QRectF(QPointF(min(p0.x, p1.x) - bx + r.left(), min(p0.y, p1.y) - by + r.top()),
                      QPointF(max(p0.x, p1.x) - bx + r.left(), max(p0.y, p1.y) - by + r.top()))

    def _capture_area(self, i: int, a: QPoint, b: QPoint) -> None:
        """範囲指定した部分を画像にしてクリップボードへ。"""
        r = self._rects[i].translated(self._ox(), self._oy())
        box = QRect(a, b).normalized().intersected(r)
        if box.width() < 4 or box.height() < 4:
            return
        x0, y0 = self.doc.display_to_page(i, self._scale, box.left() - r.left(), box.top() - r.top(), self._view_rot)
        x1, y1 = self.doc.display_to_page(i, self._scale, box.right() - r.left(), box.bottom() - r.top(), self._view_rot)
        clip = fitz.Rect(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        zoom = max(self._scale * self.devicePixelRatioF(), 200 / 72)   # 200dpi 以上で
        pix = self.doc.render_clip(i, clip, zoom, self._view_rot)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
        set_clipboard(image=img)
        self.message.emit(f"範囲を画像としてコピーしました（{pix.width}×{pix.height}）")

    # ---- 移動
    def go_to_page(self, i: int, y_pt: float | None = None) -> None:
        """ページへ移動する。y_pt はページ座標の y（リンクの移動先など）。"""
        if not self._rows:
            return
        i = max(0, min(i, len(self._row_of) - 1))
        row = self._row_of[i]
        if not self._continuous and row != self._row:
            self._row = row
            self._partial.clear()
            if self._mode == self.FIT_PAGE:
                self._scale = self._fit_scale()
            self._layout_pages()
        r = self._rects[i]
        target = r.top() - GAP
        if y_pt is not None:
            _, dy = self.doc.page_to_display(i, self._scale, 0, y_pt, self._view_rot)
            target = r.top() + int(dy) - GAP * 2
        self.verticalScrollBar().setValue(target)
        self._current = i
        self._emit_current(force=True)
        self.viewport().update()

    def navigate_to(self, i: int, y_pt: float | None = None) -> None:
        """履歴に残る移動（リンク・しおり・ページ番号入力など）。"""
        self._push_history()
        self.go_to_page(i, y_pt)

    def next_row(self, step: int = 1) -> None:
        if not self._rows:
            return
        row = max(0, min(len(self._rows) - 1, self._row_of[self._current] + step))
        self.go_to_page(self._rows[row][0])

    def can_go_back(self) -> bool:
        return bool(self._back)

    def can_go_forward(self) -> bool:
        return bool(self._fwd)

    def go_back(self) -> None:
        if self._back:
            self._fwd.append(self._position())
            self._restore_position(self._back.pop())
            self.historyChanged.emit()

    def go_forward(self) -> None:
        if self._fwd:
            self._back.append(self._position())
            self._restore_position(self._fwd.pop())
            self.historyChanged.emit()

    def _position(self) -> tuple[int, float]:
        i = self._current
        r = self._rects[i] if i < len(self._rects) else None
        if r is None:
            return i, 0.0
        top = -self._oy()
        return i, (top - r.top()) / max(1, r.height())

    def _restore_position(self, pos: tuple[int, float]) -> None:
        i, frac = pos
        self.go_to_page(i)
        r = self._rects[min(i, len(self._rects) - 1)]
        if r is not None:
            self.verticalScrollBar().setValue(int(r.top() + frac * r.height()) - self._oy_base())

    def _push_history(self) -> None:
        if not self._rows:
            return
        self._back.append(self._position())
        del self._back[:-HISTORY_MAX]
        self._fwd.clear()
        self.historyChanged.emit()

    # ---- ズーム
    def set_zoom_percent(self, percent: float, anchor: QPoint | None = None) -> None:
        percent = max(MIN_ZOOM, min(MAX_ZOOM, percent))
        self._mode = self.CUSTOM
        self._set_scale(percent / 100 * PT_TO_PX, anchor)

    def zoom_by(self, factor: float, anchor: QPoint | None = None) -> None:
        self.set_zoom_percent(self.zoom_percent() * factor, anchor)

    def fit_width(self) -> None:
        self._mode = self.FIT_WIDTH
        self._relayout(keep_position=True)

    def fit_content(self) -> None:
        """今のページの白い余白を除いた部分が、ちょうど画面の幅になるように拡大する。"""
        self._mode = self.FIT_CONTENT
        cur = self._current
        self._relayout(keep_position=False)
        self.go_to_page(cur)
        self._scroll_to_content()

    def _content_span(self, i: int) -> tuple[float, float]:
        """ページの中身の左端・右端（pt、表示上）。表示を回転しているときはページ全体。"""
        w, _h = self._psize(i)
        if self._view_rot:
            return 0.0, w
        bb = self.doc.content_bbox(i)
        if bb.width < 40:
            return 0.0, w
        return bb.x0, bb.x1

    def _scroll_to_content(self) -> None:
        if self._mode != self.FIT_CONTENT or not self._rows:
            return
        i = self._current
        r = self._rects[i] if i < len(self._rects) else None
        if r is None:
            return
        x0, _x1 = self._content_span(i)
        self.horizontalScrollBar().setValue(int(r.left() + x0 * self._scale - GAP))

    def fit_page(self) -> None:
        self._mode = self.FIT_PAGE
        cur = self._current
        self._relayout(keep_position=False)
        self.go_to_page(cur)

    def restore_state(self, page: int, mode: int, zoom: float) -> None:
        """最後に見たページ・倍率を復元する。まだ画面に出ていなければ表示時に行う。"""
        self._pending = (page, mode, zoom)
        if self.isVisible() and self.viewport().width() > 50:
            self._apply_pending()

    def _apply_pending(self) -> None:
        if not self._pending or not self.doc:
            return
        page, mode, zoom = self._pending
        self._pending = None
        page = max(0, min(page, self.doc.page_count - 1))
        self._current = page
        if self._rows:
            self._row = self._row_of[page]
        if mode == self.CUSTOM:
            self._mode = self.CUSTOM
            self._scale = max(MIN_ZOOM, min(MAX_ZOOM, zoom)) / 100 * PT_TO_PX
        elif mode in (self.FIT_WIDTH, self.FIT_PAGE, self.FIT_CONTENT):
            self._mode = mode
        self._relayout(keep_position=False)
        self.go_to_page(page)
        self._scroll_to_content()

    # ================================================================ レイアウト
    def _psize(self, i: int) -> tuple[float, float]:
        """表示上のページサイズ（pt、表示回転も適用）。"""
        w, h = self.doc.page_size(i)
        return (h, w) if self._view_rot in (90, 270) else (w, h)

    def _build_rows(self) -> None:
        n = self.doc.page_count if self.doc else 0
        rows: list[list[int]] = []
        if not self._facing:
            rows = [[i] for i in range(n)]
        else:
            start = 0
            if self._cover and n:
                rows.append([0])
                start = 1
            for i in range(start, n, 2):
                rows.append([i, i + 1] if i + 1 < n else [i])
        self._rows = rows
        self._row_of = [0] * n
        for r, pages in enumerate(rows):
            for i in pages:
                self._row_of[i] = r
        if rows:
            self._row = self._row_of[min(self._current, n - 1)]

    def _row_pt(self, r: int) -> tuple[float, float, int]:
        """行の (幅合計pt, 最大高さpt, ページ数)。"""
        sizes = [self._psize(i) for i in self._rows[r]]
        return sum(w for w, _ in sizes), max(h for _, h in sizes), len(sizes)

    def _fit_scale(self) -> float:
        vw = self.viewport().width() - 2 * GAP
        vh = self.viewport().height() - 2 * GAP
        if not self.doc or not self._rows or vw <= 0 or vh <= 0:
            return self._scale
        if self._mode == self.FIT_CONTENT:
            pages = self._rows[self._row_of[min(self._current, len(self._row_of) - 1)]]
            width = sum(self._content_span(i)[1] - self._content_span(i)[0] for i in pages)
            return (vw - SPREAD_GAP * (len(pages) - 1)) / max(40.0, width)
        if self._mode == self.FIT_WIDTH:
            best = None
            for r in range(len(self._rows)):
                w, _, k = self._row_pt(r)
                s = (vw - SPREAD_GAP * (k - 1)) / w
                best = s if best is None else min(best, s)
            return best
        w, h, k = self._row_pt(self._row_of[min(self._current, len(self._row_of) - 1)])
        return min((vw - SPREAD_GAP * (k - 1)) / w, vh / h)

    def _anchor_state(self, anchor: QPoint):
        """anchor（ビューポート座標）が文書のどこを指しているか（ページ, 相対位置）。"""
        if not self._laid:
            return None
        dx, dy = anchor.x() - self._ox(), anchor.y() - self._oy()
        i = self._page_at(dx, dy)
        r = self._rects[i]
        return i, (dx - r.left()) / max(1, r.width()), (dy - r.top()) / max(1, r.height())

    def _restore_anchor(self, state, anchor: QPoint) -> None:
        if state is None or not self._rows:
            return
        i, fx, fy = state
        i = min(i, len(self._rects) - 1)
        if self._rects[i] is None:
            return
        r = self._rects[i]
        hs = self.horizontalScrollBar()
        if self._content_w > self.viewport().width():
            hs.setValue(round(r.left() + fx * r.width() - anchor.x()))
        self.verticalScrollBar().setValue(
            round(r.top() + fy * r.height() - anchor.y()) - self._oy_base())

    def _set_scale(self, scale: float, anchor: QPoint | None = None) -> None:
        if anchor is None:
            anchor = QPoint(self.viewport().width() // 2, 0)
        state = self._anchor_state(anchor)
        self._scale = scale
        self._layout_pages()
        self._restore_anchor(state, anchor)
        self._partial.clear()
        self.zoomChanged.emit(self.zoom_percent())
        self.viewport().update()

    def _relayout(self, keep_position: bool) -> None:
        anchor = QPoint(self.viewport().width() // 2, 0)
        state = self._anchor_state(anchor) if keep_position else None
        self._build_rows()
        if self._mode != self.CUSTOM:
            self._scale = self._fit_scale()
        self._layout_pages()
        if state:
            self._restore_anchor(state, anchor)
        self._place_text_editor()
        self.zoomChanged.emit(self.zoom_percent())
        self.viewport().update()

    def _layout_pages(self) -> None:
        n = len(self._row_of)
        self._rects = [None] * n
        self._row_rects = {}
        self._laid = []
        if not self.doc or not self._rows:
            self._content_w = self._content_h = 0
            self._update_scrollbars()
            return
        s = self._scale
        rows = range(len(self._rows)) if self._continuous else [self._row]
        sizes = {}
        maxw = 0
        for r in (range(len(self._rows)) if self._continuous else [self._row]):
            px = [(max(1, round(w * s)), max(1, round(h * s)))
                  for w, h in (self._psize(i) for i in self._rows[r])]
            sizes[r] = px
            maxw = max(maxw, sum(w for w, _ in px) + SPREAD_GAP * (len(px) - 1))
        self._content_w = maxw + 2 * GAP
        y = GAP
        for r in rows:
            px = sizes[r]
            row_w = sum(w for w, _ in px) + SPREAD_GAP * (len(px) - 1)
            row_h = max(h for _, h in px)
            x = GAP + (maxw - row_w) // 2
            order = list(zip(self._rows[r], px))
            if self._rtl:
                order.reverse()
            for i, (w, h) in order:
                self._rects[i] = QRect(x, y + (row_h - h) // 2, w, h)
                x += w + SPREAD_GAP
            self._row_rects[r] = QRect(GAP + (maxw - row_w) // 2, y, row_w, row_h)
            self._laid.append(r)
            y += row_h + GAP
        self._content_h = y
        self._update_scrollbars()

    def _update_scrollbars(self) -> None:
        vw, vh = self.viewport().width(), self.viewport().height()
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        vs.setRange(0, max(0, self._content_h - vh))
        vs.setPageStep(vh)
        vs.setSingleStep(48)
        hs.setRange(0, max(0, self._content_w - vw))
        hs.setPageStep(vw)
        hs.setSingleStep(48)

    def _ox(self) -> int:
        """文書座標 → ビューポート座標の x オフセット（狭い文書は中央寄せ）。"""
        vw = self.viewport().width()
        if self._content_w < vw:
            return (vw - self._content_w) // 2
        return -self.horizontalScrollBar().value()

    def _oy_base(self) -> int:
        """文書がビューポートより低いときの中央寄せ量（負の値）。"""
        vh = self.viewport().height()
        return -(vh - self._content_h) // 2 if self._content_h < vh else 0

    def _oy(self) -> int:
        return -self.verticalScrollBar().value() - self._oy_base()

    def _laid_pos_at_y(self, y: float) -> int:
        """文書座標 y にある（またはその直後の）配置済みの行の、_laid 内の位置。"""
        lo, hi = 0, len(self._laid) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if self._row_rects[self._laid[mid]].bottom() + GAP < y:
                lo = mid + 1
            else:
                hi = mid
        return lo

    def _row_at_y(self, y: float) -> int:
        return self._laid[self._laid_pos_at_y(y)]

    def _page_at(self, x: float, y: float) -> int:
        row = self._row_at_y(y)
        pages = self._rows[row]
        best, dist = pages[0], None
        for i in pages:
            r = self._rects[i]
            d = 0 if r.left() <= x <= r.right() else min(abs(x - r.left()), abs(x - r.right()))
            if dist is None or d < dist:
                best, dist = i, d
        return best

    def _visible_pages(self) -> list[int]:
        if not self._laid:
            return []
        top = -self._oy()
        bottom = top + self.viewport().height()
        first = self._laid_pos_at_y(top)
        last = self._laid_pos_at_y(bottom)
        out = []
        for r in self._laid[first:last + 1]:
            out.extend(self._rows[r])
        return out

    # ================================================================ イベント
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout(keep_position=True)
        self._scroll_to_content()
        if self._pending and self.viewport().width() > 50:
            self._apply_pending()

    def showEvent(self, e):
        super().showEvent(e)
        if self._pending and self.viewport().width() > 50:
            self._apply_pending()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = e.angleDelta().y()
            if dy:
                self.zoom_by(1.2 ** (dy / 120), e.position().toPoint())
            e.accept()
            return
        if not self._continuous and self.doc:
            # 単ページ表示: 端までスクロールしたら次 / 前のページへ
            vs = self.verticalScrollBar()
            dy = e.angleDelta().y()
            at_end = (dy < 0 and vs.value() >= vs.maximum()) or (dy > 0 and vs.value() <= vs.minimum())
            if at_end and not e.modifiers():
                self._wheel_acc += dy
                if abs(self._wheel_acc) >= 120:
                    step = -1 if self._wheel_acc > 0 else 1
                    self._wheel_acc = 0
                    self._page_step(step)
                e.accept()
                return
            self._wheel_acc = 0
        super().wheelEvent(e)

    def _page_step(self, step: int) -> None:
        """単ページ表示で次 / 前の行へ。前へ戻るときはその行の下端を表示する。"""
        before = self._row_of[self._current] if self._rows else 0
        self.next_row(step)
        if step < 0 and not self._continuous and self._row_of and self._row_of[self._current] != before:
            vs = self.verticalScrollBar()
            vs.setValue(vs.maximum())

    def _autoscroll_at(self, pos: QPoint):
        """選択中にビューの端へ来たら自動でスクロールする。"""
        h = self.viewport().height()
        vs = self.verticalScrollBar()
        if pos.y() < 24:
            vs.setValue(vs.value() - 24)
        elif pos.y() > h - 24:
            vs.setValue(vs.value() + 24)

    def contextMenuEvent(self, e):
        if not self.doc:
            return
        if self._sel_annot is None and not self.has_selection():
            hit = self._annot_at(e.pos())      # 注釈の上で右クリックしたら、その注釈を選ぶ
            if hit is not None:
                self.select_annot(hit)
        m = QMenu(self)
        a = m.addAction("コピー", self.copy_selection)
        a.setEnabled(self.has_selection())
        m.addAction("このページの文字をすべて選択", self.select_all_page)
        if self.context_menu_hook is not None:       # 主ウィンドウが項目を足す（マークアップ・注釈・しおり など）
            m.addSeparator()
            self.context_menu_hook(m, self)
        m.exec(e.globalPos())

    def keyPressEvent(self, e):
        key = e.key()
        if not self.doc:
            return super().keyPressEvent(e)
        if e.matches(QKeySequence.StandardKey.SelectAll):
            return self.select_all_page()
        if key == Qt.Key.Key_Escape and self._line_pending is not None:
            self._line_pending = None
            self.message.emit("やめました")
            return self.viewport().update()
        if self._tool in MEASURE_TOOLS and (self.meas.cur is not None or self.meas.calibrating):
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return self._measure_finish()
            if key == Qt.Key.Key_Escape:
                self.meas.cancel()
                self.message.emit("計測をやめました")
                return self.viewport().update()
            if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
                self.meas.undo_point()
                self.viewport().update()
                return
        if e.key() == Qt.Key.Key_Escape and self._sel:
            return self.clear_selection()
        if self._sel_annot is not None:
            if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                return self.annotDeleteRequested.emit(self._sel_annot["key"])
            if e.key() == Qt.Key.Key_Escape:
                return self.select_annot(None)
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                return self.annotEditRequested.emit(self._sel_annot["key"])
        mods = e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        vs, hs = self.verticalScrollBar(), self.horizontalScrollBar()
        if key == Qt.Key.Key_Home:
            return self.navigate_to(0)
        if key == Qt.Key.Key_End:
            return self.navigate_to(self.doc.page_count - 1)
        paging = not self._continuous or self._mode == self.FIT_PAGE
        if key in (Qt.Key.Key_PageDown, Qt.Key.Key_Space) and not mods:
            if paging and vs.value() >= vs.maximum():
                return self._page_step(1)
            if key == Qt.Key.Key_Space:
                return vs.setValue(vs.value() + int(vs.pageStep() * 0.9))
        if key == Qt.Key.Key_PageUp or (key == Qt.Key.Key_Space and mods == Qt.KeyboardModifier.ShiftModifier):
            if paging and vs.value() <= vs.minimum():
                return self._page_step(-1)
            if key == Qt.Key.Key_Space:
                return vs.setValue(vs.value() - int(vs.pageStep() * 0.9))
        if not self._continuous and not mods and key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            if key == Qt.Key.Key_Down and vs.value() >= vs.maximum():
                return self._page_step(1)
            if key == Qt.Key.Key_Up and vs.value() <= vs.minimum():
                return self._page_step(-1)
        if not mods and key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and hs.maximum() == 0:
            # 横スクロールが要らない表示（幅に合わせる・ページ全体など）では ← → でページ送り。
            # 右綴じでは ← が次のページ（本をめくる向き）
            forward = (key == Qt.Key.Key_Right) != self._rtl
            return self._page_step(1 if forward else -1)
        if not mods:
            # Sumatra / vim 風: j k で上下、h l で左右、n p で次 / 前のページ
            if key == Qt.Key.Key_J:
                return vs.setValue(vs.value() + vs.singleStep())
            if key == Qt.Key.Key_K:
                return vs.setValue(vs.value() - vs.singleStep())
            if key == Qt.Key.Key_H:
                return hs.setValue(hs.value() - hs.singleStep())
            if key == Qt.Key.Key_L:
                return hs.setValue(hs.value() + hs.singleStep())
            if key == Qt.Key.Key_N:
                return self.next_row(1)
            if key == Qt.Key.Key_P:
                return self.next_row(-1)
        super().keyPressEvent(e)

    # ---- マウス（手のひらツール・リンク）
    def _update_cursor(self, link: bool = False):
        if self._tool == LASER_TOOL:
            shape = Qt.CursorShape.BlankCursor        # 代わりに光の点を描く
        elif link:
            shape = Qt.CursorShape.PointingHandCursor
        elif self._dragging:
            shape = Qt.CursorShape.ClosedHandCursor
        elif self._tool == "hand":
            shape = Qt.CursorShape.OpenHandCursor
        elif self._tool in TEXT_TOOLS:
            shape = Qt.CursorShape.IBeamCursor
        elif self._tool == "area" or self._tool in DRAW_TOOLS or self._tool in MEASURE_TOOLS:
            shape = Qt.CursorShape.CrossCursor
        else:
            shape = Qt.CursorShape.ArrowCursor
        self.viewport().setCursor(shape)

    def _hit(self, pos: QPoint):
        """ビューポート座標 → (ページ番号, ページ座標x, y)。ページ外なら None。"""
        if not self._laid:
            return None
        dx, dy = pos.x() - self._ox(), pos.y() - self._oy()
        for i in self._visible_pages():
            r = self._rects[i]
            if r is not None and r.contains(int(dx), int(dy)):
                px, py = self.doc.display_to_page(i, self._scale, dx - r.left(), dy - r.top(),
                                                  self._view_rot)
                return i, px, py
        return None

    def _link_at(self, pos: QPoint):
        hit = self._hit(pos)
        if not hit:
            return None
        i, px, py = hit
        for ln in self.doc.links(i):
            if ln["from"].contains((px, py)):
                return i, ln
        return None

    def mousePressEvent(self, e):
        if self._text_edit is not None:          # 書いている途中に枠の外をクリック → 確定（そのクリックでは何もしない）
            self._text_edit.finish(True)
            e.accept()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            g = self._nav_geom()
            if g is not None and g[1].adjusted(-6, -6, 6, 6).contains(e.position()):
                self._nav_drag = True
                self._nav_scroll_to(e.position().toPoint())
                e.accept()
                return
        if e.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            link = self._link_at(e.position().toPoint()) if e.button() == Qt.MouseButton.LeftButton else None
            pos = e.position().toPoint()
            self._press = (pos, self.horizontalScrollBar().value(),
                           self.verticalScrollBar().value(), link, e.button())
            self._dragging = False
            if e.button() == Qt.MouseButton.LeftButton and self._tool == LASER_TOOL:
                self._press = None
                self._laser_begin(pos)
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton and self._tool in MEASURE_TOOLS:
                self._press = None
                self._measure_click(pos, e.modifiers())
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton and self._tool in DRAW_TOOLS:
                hit = self._hit(pos)
                pend, self._line_pending = self._line_pending, None
                if pend is not None and hit and hit[0] == pend["page"] and self._tool == pend["kind"]:
                    # 線・矢印の終点のクリック（始点をクリックしたあと）
                    dp = QPointF(pos.x() - self._ox(), pos.y() - self._oy())
                    pend["pts"][1] = self._constrain(pend["kind"], pend["pts"][0], dp, e.modifiers())
                    self._press = None
                    self._finish_shape(pend)
                    self.viewport().update()
                    e.accept()
                    return
                if hit:
                    dp = QPointF(pos.x() - self._ox(), pos.y() - self._oy())
                    self._shape = {"page": hit[0], "kind": self._tool, "pts": [dp, dp]}
                e.accept()
                return
            if e.button() == Qt.MouseButton.LeftButton and self._tool == "hand":
                rg = self._rotate_geom(self._sel_annot)
                if rg is not None and (rg[1] - QPointF(pos)).manhattanLength() <= 12:
                    c = rg[0]
                    self._rot_drag = {"a": self._sel_annot, "center": c, "delta": 0.0,
                                      "start": self._screen_angle(c, QPointF(pos))}
                    self._press = (pos, 0, 0, None, e.button())
                    e.accept()
                    return
                h = self._endpoint_at(pos)
                if h is not None:
                    self._end_drag = (h[0], h[1], pos)
                    self._press = (pos, 0, 0, None, e.button())
                    e.accept()
                    return
                c = self._corner_at(pos)
                if c is not None:
                    self._resize_drag = (c[0], c[1], pos)
                    self._press = (pos, 0, 0, None, e.button())
                    e.accept()
                    return
                a = self._annot_at(pos)
                self.select_annot(a)
                if a is not None:
                    self._annot_drag = (a, pos)
                    self._annot_offset = QPoint(0, 0)
                    self._press = (pos, 0, 0, None, e.button())
                    e.accept()
                    return
            if e.button() == Qt.MouseButton.LeftButton and self._tool in TEXT_TOOLS + ("area",):
                hit = self._hit(pos)
                if self._tool in TEXT_TOOLS:
                    if e.modifiers() & Qt.KeyboardModifier.ShiftModifier and self._sel and hit:
                        k = self._char_at(*hit)
                        if k is not None:     # Shift+クリックで選択範囲を広げる
                            self._sel = (self._sel[0], (hit[0], k))
                    else:
                        self.clear_selection()
                        if hit:
                            k = self._char_at(*hit)
                            if k is not None:
                                self._sel_anchor = (hit[0], k)
                self._area = (hit[0], pos, pos) if (hit and self._tool == "area") else None
                self.viewport().update()
            e.accept()
            return
        if e.button() == Qt.MouseButton.BackButton:
            return self.go_back()
        if e.button() == Qt.MouseButton.ForwardButton:
            return self.go_forward()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._nav_drag:
            self._nav_scroll_to(pos)
            return
        if self._tool == LASER_TOOL:
            self._laser_move(pos)
            return
        if self._line_pending is not None:         # 始点をクリックしたあと: 終点の候補を見せる
            pend = self._line_pending
            dp = QPointF(pos.x() - self._ox(), pos.y() - self._oy())
            pend["pts"][1] = self._constrain(pend["kind"], pend["pts"][0], dp, e.modifiers())
            self.viewport().update()
            return
        if not self._press and self._shape is None:
            g = self._nav_geom()
            if g is not None and g[1].adjusted(-6, -6, 6, 6).contains(e.position()):
                self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
                return
        if self._tool in MEASURE_TOOLS and self.meas.cur is not None:
            self._measure_hover(pos, e.modifiers())
            return
        if self._shape is not None:
            self._autoscroll_at(pos)
            dp = QPointF(pos.x() - self._ox(), pos.y() - self._oy())
            if self._shape["kind"] == "ink":
                self._shape["pts"].append(dp)
            else:
                self._shape["pts"][1] = self._constrain(self._shape["kind"], self._shape["pts"][0], dp, e.modifiers())
            self.viewport().update()
            return
        if self._rot_drag is not None:
            rd = self._rot_drag
            rd["delta"] = self._rot_delta(rd, QPointF(pos), e.modifiers())
            self._dragging = True
            self.viewport().update()
            return
        if self._end_drag is not None:
            a, which, _p = self._end_drag
            pos = self._snap_end(a, which, pos, e.modifiers())
            self._end_drag = (a, which, pos)
            self._dragging = True
            self.viewport().update()
            return
        if self._resize_drag is not None:
            a, which, _p = self._resize_drag
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:     # Shift: 縦横比を保つ
                pos = self._keep_ratio(self._corner_points(a), which, QPointF(pos)).toPoint()
            self._resize_drag = (a, which, pos)
            self._dragging = True
            self.viewport().update()
            return
        if not self._press and self._tool == "hand":
            rg = self._rotate_geom(self._sel_annot)
            if rg is not None and (rg[1] - QPointF(pos)).manhattanLength() <= 12:
                self.viewport().setCursor(Qt.CursorShape.CrossCursor)
                return
        if not self._press and self._tool == "hand" and self._corner_at(pos) is not None:
            c = self._corner_at(pos)[1]
            self.viewport().setCursor(Qt.CursorShape.SizeFDiagCursor if c in (0, 3)
                                      else Qt.CursorShape.SizeBDiagCursor)
            return
        if self._annot_drag is not None:
            a, start = self._annot_drag
            d = pos - start
            if a["movable"] and (self._dragging or d.manhattanLength() > 3):
                self._dragging = True
                self._annot_offset = d
                copy = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
                self.viewport().setCursor(Qt.CursorShape.DragCopyCursor if copy else Qt.CursorShape.SizeAllCursor)
                self.viewport().update()
            return
        if self._press:
            start, hx, vy, _link, button = self._press
            d = pos - start
            if button == Qt.MouseButton.LeftButton and self._tool in TEXT_TOOLS + ("area",):
                self._autoscroll_at(pos)
                if self._tool == "area" and self._area:
                    self._area = (self._area[0], self._area[1], pos)
                    self._dragging = True
                elif self._tool in TEXT_TOOLS and getattr(self, "_sel_anchor", None) and d.manhattanLength() > 2:
                    hit = self._hit(pos)
                    if hit:
                        k = self._char_at(*hit)
                        if k is not None:
                            first = self._sel is None
                            self._sel = (self._sel_anchor, (hit[0], k))
                            self._dragging = True
                            if first:
                                self.selectionChanged.emit(True)
                self.viewport().update()
                return
            can_drag = self._hand or button == Qt.MouseButton.MiddleButton
            if can_drag and (self._dragging or d.manhattanLength() > 4):
                self._dragging = True
                self.horizontalScrollBar().setValue(hx - d.x())
                self.verticalScrollBar().setValue(vy - d.y())
                self._update_cursor()
            return
        link = self._link_at(pos) if self.doc else None
        self._update_cursor(bool(link))
        self.linkHovered.emit(self._link_text(link[1]) if link else "")

    def mouseReleaseEvent(self, e):
        if self._nav_drag:
            self._nav_drag = False
            return
        if self._laser_down:
            self._laser_down = False
            self._laser_kick()
            return
        press, dragged = self._press, self._dragging
        self._press = None
        self._dragging = False
        self._sel_anchor = None
        self._update_cursor()
        if self._shape is not None:
            shape, self._shape = self._shape, None
            if shape["kind"] != "ink":       # 離した位置・Shift の状態で確定する
                dp = QPointF(e.position().x() - self._ox(), e.position().y() - self._oy())
                shape["pts"][1] = self._constrain(shape["kind"], shape["pts"][0], dp, e.modifiers())
            if shape["kind"] in SHIFT_LINES and (shape["pts"][1] - shape["pts"][0]).manhattanLength() < 6:
                shape["pts"][1] = QPointF(shape["pts"][0])       # クリックだけ → 始点。次のクリックが終点
                self._line_pending = shape
                self.message.emit("終点をクリックしてください（Shift で 15° ずつ / Esc でやめる）")
                self.viewport().update()
                return
            self._finish_shape(shape)
            self.viewport().update()
            return
        if self._rot_drag is not None:
            rd, self._rot_drag = self._rot_drag, None
            rd["delta"] = self._rot_delta(rd, e.position(), e.modifiers())
            if dragged and abs(rd["delta"]) > 1e-6:
                a = rd["a"]
                c = rd["center"] - QPointF(self._ox(), self._oy())
                self.annotRotateRequested.emit(a["key"], a["page"], rd["delta"], self._doc_to_page(a["page"], c))
            self.viewport().update()
            return
        if self._end_drag is not None:
            a, which, pos = self._end_drag
            self._end_drag = None
            if dragged:
                dp = QPointF(pos.x() - self._ox(), pos.y() - self._oy())
                self.annotEndpointRequested.emit(a["key"], a["page"], which, self._doc_to_page(a["page"], dp))
            self.viewport().update()
            return
        if self._resize_drag is not None:
            a, which, pos = self._resize_drag
            self._resize_drag = None
            if dragged and a.get("corners"):          # 回した注釈: 回す前の枠の向きのまま大きさを変える
                corners = self._corner_points(a)
                fixed = corners[3 - which]
                box = self._rot_resize_box(corners, which, QPointF(pos))
                if box is not None:
                    ox, oy = self._ox(), self._oy()
                    self.annotRotResizeRequested.emit(
                        a["key"], a["page"], self._doc_to_page(a["page"], fixed - QPointF(ox, oy)),
                        self._doc_to_page(a["page"], QPointF(pos) - QPointF(ox, oy)))
            elif dragged:
                corners = self._corner_points(a)
                fixed = corners[3 - which]
                q = QRectF(fixed, QPointF(pos)).normalized()
                if q.width() >= 4 and q.height() >= 4:
                    ox, oy = self._ox(), self._oy()
                    p0 = self._doc_to_page(a["page"], q.topLeft() - QPointF(ox, oy))
                    p1 = self._doc_to_page(a["page"], q.bottomRight() - QPointF(ox, oy))
                    pl, pt, pr, pb = a.get("pad") or (0.0, 0.0, 0.0, 0.0)     # 選択枠 → 注釈の位置（線の太さの分）
                    self.annotResizeRequested.emit(a["key"], a["page"], (min(p0[0], p1[0]) + pl, min(p0[1], p1[1]) + pt,
                                                                         max(p0[0], p1[0]) + pr, max(p0[1], p1[1]) + pb))
            self.viewport().update()
            return
        if self._annot_drag is not None:
            a, _start = self._annot_drag
            self._annot_drag = None
            off, self._annot_offset = self._annot_offset, QPoint(0, 0)
            if dragged and (off.x() or off.y()):
                c = self._page_rect_to_doc(a["page"], a["rect"]).center()
                p0 = self._doc_to_page(a["page"], c)
                p1 = self._doc_to_page(a["page"], c + QPointF(off))
                if e.modifiers() & Qt.KeyboardModifier.ControlModifier:      # Ctrl+ドラッグ: 複製
                    if str(a["key"]).startswith("n"):
                        self.annotCopyRequested.emit(a["key"], a["page"], p0, p1)
                    else:
                        self.message.emit("元からある注釈は複製できません（このアプリで追加した注釈は複製できます）")
                else:
                    self.annotMoveRequested.emit(a["key"], a["page"], p0, p1)
            self.viewport().update()
            return
        if self._area:
            i, a, b = self._area
            self._area = None
            if dragged:
                self._capture_area(i, a, b)
            self.viewport().update()
        if self._tool in TEXT_TOOLS and dragged:
            if self._tool != "text" and self._sel:
                self.apply_markup(self._tool)       # ハイライト等: 選んだ文字に注釈を付ける
                return
            self.selectionChanged.emit(self.has_selection())
            return
        if press and not dragged and press[4] == Qt.MouseButton.LeftButton and self.form_hit:
            hit = self._hit(e.position().toPoint())
            key = self.form_hit(*hit) if hit else None
            if key is not None:
                self.formFieldClicked.emit(key)
                return
        if press and not dragged and press[3]:
            now = self._link_at(e.position().toPoint())
            if now and now[0] == press[3][0] and now[1]["from"] == press[3][1]["from"]:
                self._activate_link(*now)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._tool in SHIFT_LINES:
            return self.mousePressEvent(e)           # 終点を素早くクリックしたとき
        if e.button() == Qt.MouseButton.LeftButton and self._tool in MEASURE_TOOLS:
            return self._measure_finish()          # ダブルクリック（1回目のクリックで最後の点は打ってある）
        if e.button() == Qt.MouseButton.LeftButton and self._tool == "hand":
            a = self._annot_at(e.position().toPoint())
            if a is not None:
                self.annotEditRequested.emit(a["key"])
                return
        super().mouseDoubleClickEvent(e)

    # ---- その場で書くテキストボックス
    def begin_text_edit(self, i: int, rect, style: dict, key=None, text: str = "") -> None:
        """ページ i の枠 rect（表示座標）の上に入力欄を出す。style は fontsize, font, color, fill, align などの辞書。"""
        from .text_editor import InlineTextEditor
        if self._text_edit is not None:
            self._text_edit.finish(True)
        ed = InlineTextEditor(self.viewport(), style, text, opaque=key is not None)
        self._text_edit, self._text_ctx = ed, (i, tuple(rect), key)
        ed.finished.connect(lambda ok, ed=ed: self._end_text_edit(ed, ok))
        self.verticalScrollBar().valueChanged.connect(self._place_text_editor)
        self.horizontalScrollBar().valueChanged.connect(self._place_text_editor)
        ed.apply_style(self._scale)
        self._place_text_editor()
        ed.show()
        ed.setFocus(Qt.FocusReason.OtherFocusReason)
        c = ed.textCursor()
        c.movePosition(c.MoveOperation.End)
        ed.setTextCursor(c)

    def text_editor(self):
        return self._text_edit

    def set_text_style(self, **changes) -> None:
        """書いている途中の入力欄の見た目を変える（フォント・サイズ・色・位置など）。"""
        ed = self._text_edit
        if ed is not None:
            ed.style.update(changes)
            ed.apply_style(self._scale)
            self._place_text_editor()

    def _place_text_editor(self, *_):
        ed = self._text_edit
        if ed is None or self._text_ctx is None:
            return
        i, rect, _key = self._text_ctx
        if i >= len(self._rects) or self._rects[i] is None:
            return
        q = self._page_rect_to_doc(i, fitz.Rect(rect)).translated(self._ox(), self._oy())
        ed.place(q, self._scale)

    def _end_text_edit(self, ed, ok: bool) -> None:
        if ed is not self._text_edit:
            return
        i, rect, key = self._text_ctx
        text, style = ed.toPlainText(), dict(ed.style)
        self._text_edit = self._text_ctx = None
        for sb in (self.verticalScrollBar(), self.horizontalScrollBar()):
            try:
                sb.valueChanged.disconnect(self._place_text_editor)
            except (RuntimeError, TypeError):
                pass
        ed.hide()
        ed.deleteLater()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if ok:
            self.textEditFinished.emit(i, rect, text, key, style)

    # ---- 注釈
    def _doc_to_page(self, i: int, dp: QPointF) -> tuple[float, float]:
        """文書座標（論理px）→ ページ座標（page.rect の座標系）"""
        r = self._rects[i]
        return self.doc.display_to_page(i, self._scale, dp.x() - r.left(), dp.y() - r.top(), self._view_rot)

    def _annot_at(self, pos: QPoint):
        hit = self._hit(pos)
        if not hit:
            return None
        i, px, py = hit
        best = None
        for a in self.doc.page_annots(i):
            r = fitz.Rect(a["rect"])
            r.normalize()
            if r.width < 8 or r.height < 8:          # 小さい注釈はつかみやすく
                r = r + (-4, -4, 4, 4)
            if r.contains((px, py)) and (best is None or r.get_area() < best[1]):
                best = (a, r.get_area())
        return best[0] if best else None

    def _display_pts(self, a, pts) -> list[QPointF]:
        """表示と同じ座標系の点（ページ座標）→ ビューポート座標。"""
        mat, (bx, by) = self.doc.display_transform(a["page"], self._scale, self._view_rot)
        r = self._rects[a["page"]]
        out = []
        for x, y in pts:
            q = fitz.Point(x, y) * mat
            out.append(QPointF(q.x - bx + r.left() + self._ox(), q.y - by + r.top() + self._oy()))
        return out

    def _endpoint_points(self, a) -> list[QPointF]:
        """選択中の線・矢印の両端（ビューポート座標）。"""
        if not a or not a.get("points") or self._rects[a["page"]] is None:
            return []
        mat, (bx, by) = self.doc.display_transform(a["page"], self._scale, self._view_rot)
        r = self._rects[a["page"]]
        out = []
        for x, y in a["points"]:
            q = fitz.Point(x, y) * mat
            out.append(QPointF(q.x - bx + r.left() + self._ox(), q.y - by + r.top() + self._oy()))
        return out

    def _corner_points(self, a) -> list[QPointF]:
        """大きさを変えられる注釈の四隅（ビューポート座標）。左上・右上・左下・右下の順。"""
        from .annots import RESIZABLE
        if a and a.get("corners") and 0 <= a["page"] < len(self._rects) and self._rects[a["page"]] is not None:
            return self._display_pts(a, a["corners"])       # 回した注釈: 回す前の枠の四隅（回した向きのまま）
        if (not a or a.get("points") or a["kind"] not in RESIZABLE
                or (a["kind"] == "ink" and not str(a["key"]).startswith("n"))
                or not (0 <= a["page"] < len(self._rects)) or self._rects[a["page"]] is None):
            return []
        q = self._box_rect(a).translated(self._ox(), self._oy())
        return [q.topLeft(), q.topRight(), q.bottomLeft(), q.bottomRight()]

    def _box_rect(self, a) -> QRectF:
        """選択枠（線の中心＝図形そのものの範囲。Illustrator と同じ）のドキュメント座標。"""
        return self._page_rect_to_doc(a["page"], a.get("box") or a["rect"])

    ROT_HANDLE_DIST = 22        # 回すつまみを選択枠の上にどれだけ離して出すか（px）

    def _rotate_geom(self, a):
        """回せる注釈の (回転の中心, つまみの位置)（ビューポート座標）。回せなければ None。"""
        if (not a or not a.get("rotatable") or not (0 <= a["page"] < len(self._rects))
                or self._rects[a["page"]] is None):
            return None
        q = self._box_rect(a).translated(self._ox(), self._oy())
        c = q.center()
        if a.get("corners"):          # 回した注釈の中心は、回す前の枠の中心（ペンの線の外枠の中心とはずれることがある）
            pts = self._display_pts(a, a["corners"])
            c = QPointF(sum(t.x() for t in pts) / 4, sum(t.y() for t in pts) / 4)
        return c, QPointF(q.center().x(), q.top() - self.ROT_HANDLE_DIST)

    @staticmethod
    def _screen_angle(c: QPointF, p: QPointF) -> float:
        """c から見た p の向き（度。y が下向きなので時計回りが正）。"""
        return math.degrees(math.atan2(p.y() - c.y(), p.x() - c.x()))

    def _rot_delta(self, rd: dict, pos: QPointF, mods) -> float:
        """つまみをつかんで回しているときの、回した角度（時計回り・度）。Shift で注釈の向きが 15° ずつになる。"""
        raw = self._screen_angle(rd["center"], pos) - rd["start"]
        if mods & Qt.KeyboardModifier.ShiftModifier:
            a = rd["a"]
            base = float(a.get("angle") or 0.0)
            ends = self._endpoint_points(a)
            if len(ends) >= 2:
                base = self._screen_angle(ends[0], ends[1])      # 線は線そのものの向きを 15° の刻みに
            step = SNAP_DEG
            raw = round((base + raw) / step) * step - base
        return ((raw + 180.0) % 360.0) - 180.0

    @staticmethod
    def _keep_ratio(corners, which: int, pos: QPointF) -> QPointF:
        """角 which をつかんで pos まで動かすとき、元の縦横比を保つ位置に直す（回した枠にも効く）。
        動かさない角からの対角線の上に、pos を投影した点を返す。"""
        if len(corners) != 4:
            return pos
        c = corners
        ux, uy = c[1].x() - c[0].x(), c[1].y() - c[0].y()
        vx, vy = c[2].x() - c[0].x(), c[2].y() - c[0].y()
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu == 0 or lv == 0:
            return pos
        ux, uy, vx, vy = ux / lu, uy / lu, vx / lv, vy / lv
        f, g = c[3 - which], c[which]
        w0 = (g.x() - f.x()) * ux + (g.y() - f.y()) * uy        # 元の幅・高さ（向きつき）
        h0 = (g.x() - f.x()) * vx + (g.y() - f.y()) * vy
        n = w0 * w0 + h0 * h0
        if n == 0:
            return pos
        du = (pos.x() - f.x()) * ux + (pos.y() - f.y()) * uy
        dv = (pos.x() - f.x()) * vx + (pos.y() - f.y()) * vy
        k = max((du * w0 + dv * h0) / n, 8.0 / math.sqrt(n))     # 対角線への投影（裏返らないよう下限）
        return QPointF(f.x() + (ux * w0 + vx * h0) * k, f.y() + (uy * w0 + vy * h0) * k)

    @staticmethod
    def _rot_resize_box(corners, which: int, pos: QPointF):
        """回した枠の角 which をつかんで pos まで動かしたときの新しい四隅（ビューポート座標。順に周る）。小さすぎると None。"""
        c = corners
        ux, uy = c[1].x() - c[0].x(), c[1].y() - c[0].y()
        vx, vy = c[2].x() - c[0].x(), c[2].y() - c[0].y()
        lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
        if lu == 0 or lv == 0:
            return None
        ux, uy, vx, vy = ux / lu, uy / lu, vx / lv, vy / lv
        f = c[3 - which]
        dx, dy = pos.x() - f.x(), pos.y() - f.y()
        du, dv = dx * ux + dy * uy, dx * vx + dy * vy
        if abs(du) < 4 or abs(dv) < 4:
            return None
        return [f, QPointF(f.x() + du * ux, f.y() + du * uy), QPointF(f.x() + du * ux + dv * vx, f.y() + du * uy + dv * vy),
                QPointF(f.x() + dv * vx, f.y() + dv * vy)]

    def _corner_at(self, pos: QPoint):
        a = self._sel_annot
        for which, q in enumerate(self._corner_points(a)):
            if abs(q.x() - pos.x()) <= 7 and abs(q.y() - pos.y()) <= 7:
                return a, which
        return None

    def _endpoint_at(self, pos: QPoint):
        a = self._sel_annot
        for which, q in enumerate(self._endpoint_points(a)):
            if abs(q.x() - pos.x()) <= 7 and abs(q.y() - pos.y()) <= 7:
                return a, which
        return None

    def select_annot(self, a) -> None:
        """注釈を選ぶ（None で解除）。a は page_annots の要素。"""
        if (a is None) == (self._sel_annot is None) and (a is None or a["key"] == self._sel_annot["key"]):
            self._sel_annot = a
            self.viewport().update()
            return
        self._sel_annot = a
        self.annotSelected.emit(a["key"] if a else None)
        self.viewport().update()

    def select_annot_key(self, key, page: int, scroll: bool = True) -> None:
        for a in self.doc.page_annots(page) if self.doc and 0 <= page < self.doc.page_count else []:
            if a["key"] == key:
                self._sel_annot = a
                if scroll:
                    self.show_hit(page, a["rect"])
                self.viewport().update()
                return
        self._sel_annot = None
        self.viewport().update()

    def selected_annot(self):
        return self._sel_annot

    def refresh_annots(self) -> None:
        """注釈が変わった後: 選択中の注釈の位置を取り直して描き直す。"""
        if self._sel_annot is not None:
            self.select_annot_key(self._sel_annot["key"], self._sel_annot["page"], scroll=False)
        self.viewport().update()

    def apply_markup(self, kind: str) -> bool:
        """今のテキスト選択にハイライト・下線・取り消し線を付ける（ページごとに1つ）。"""
        rng = self._sel_range()
        if not rng:
            return False
        for i in range(rng[0][0], rng[1][0] + 1):
            rects = self._sel_rects(i)
            if rects:
                self.annotRequested.emit(kind, i, [tuple(r) for r in rects])
        self.clear_selection()
        return True

    def _finish_shape(self, shape: dict) -> None:
        i, kind, pts = shape["page"], shape["kind"], shape["pts"]
        page_pts = [self._doc_to_page(i, q) for q in pts]
        if kind in ("note", "stamp"):
            self.annotRequested.emit(kind, i, page_pts[-1])
            return
        if kind == "ink":
            if len(page_pts) >= 2:
                self.annotRequested.emit(kind, i, page_pts)
            return
        (x0, y0), (x1, y1) = page_pts[0], page_pts[-1]
        tiny = abs(x1 - x0) < 3 and abs(y1 - y0) < 3
        if kind == "zoom":                      # 拡大鏡: クリックで拡大 / 範囲をドラッグでその範囲を画面いっぱいに
            if tiny:
                self.zoom_by(1.5, (pts[-1] + QPointF(self._ox(), self._oy())).toPoint())
            else:
                self.zoom_to_rect(i, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
            return
        if kind == "link" and tiny:             # 既存のリンクをクリック → 変更・削除
            for ln in self.doc.links(i):
                if ln["from"].contains((x0, y0)):
                    self.linkEditRequested.emit(i, ln)
                    return
            return
        if tiny:
            if kind in ("freetext", "put_text"):  # クリックだけなら既定の大きさで
                self.annotRequested.emit(kind, i, (x0, y0, x0 + 200, y0 + 40))
            elif kind == "put_image":
                self.annotRequested.emit(kind, i, (x0, y0, x0 + 150, y0 + 150))
            return
        if kind in ("line", "arrow"):
            self.annotRequested.emit(kind, i, ((x0, y0), (x1, y1)))
        else:
            self.annotRequested.emit(kind, i, (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))

    def zoom_to_rect(self, i: int, rect) -> None:
        """ページ上の範囲（表示座標）が画面いっぱいになるように拡大して、その場所を表示する。"""
        x0, y0, x1, y1 = rect
        vw, vh = self.viewport().width() - 2 * GAP, self.viewport().height() - 2 * GAP
        scale = min(vw / max(1.0, x1 - x0), vh / max(1.0, y1 - y0))
        self._push_history()
        self.set_zoom_percent(scale / PT_TO_PX * 100)
        q = self._page_rect_to_doc(i, fitz.Rect(rect))
        self.verticalScrollBar().setValue(int(q.center().y() - self.viewport().height() / 2) - self._oy_base())
        self.horizontalScrollBar().setValue(int(q.center().x() - self.viewport().width() / 2))
        self.viewport().update()

    def leaveEvent(self, e):
        if self._laser_hover is not None:
            self._laser_hover = None
            self.viewport().update()
        self.linkHovered.emit("")
        super().leaveEvent(e)

    def _link_text(self, ln: dict) -> str:
        if ln.get("uri"):
            return ln["uri"]
        if ln.get("file"):
            return f"ファイル: {ln['file']}"
        if ln.get("_target"):
            j = self.doc.find_page(*ln["_target"])
            return f"{j + 1} ページへ移動" if j is not None else "（削除されたページへのリンク）"
        page = ln.get("page", -1)
        if page is not None and page >= 0:
            return f"{page + 1} ページへ移動"
        return ln.get("name") or ""

    def _activate_link(self, i: int, ln: dict):
        import pymupdf as fitz
        kind = ln.get("kind")
        src = self.doc.pages[i].src
        if kind == fitz.LINK_URI:
            uri = ln.get("uri", "")
            if uri.lower().startswith(("http://", "https://", "mailto:")):
                QDesktopServices.openUrl(QUrl(uri))
            else:
                self.message.emit(f"このリンクは開けません: {uri}")
            return
        if kind in (fitz.LINK_GOTOR, fitz.LINK_LAUNCH) and ln.get("file"):
            base = os.path.dirname(self.doc.sources[src].path)
            path = os.path.normpath(os.path.join(base, ln["file"]))
            if path.lower().endswith(".pdf") and os.path.exists(path):
                self.openFileRequested.emit(path, max(0, ln.get("page", 0) or 0))
            else:
                self.message.emit(f"リンク先のファイルを開けません: {ln['file']}")
            return
        if kind == fitz.LINK_NAMED and ln.get("page", -1) in (-1, None):
            name = (ln.get("name") or "").lower()
            target = {"nextpage": self._current + 1, "prevpage": self._current - 1,
                      "firstpage": 0, "lastpage": self.doc.page_count - 1}.get(name)
            if target is not None:
                self.navigate_to(max(0, min(target, self.doc.page_count - 1)))
            return
        if ln.get("_target"):
            target = self.doc.find_page(*ln["_target"])
            if target is None:
                self.message.emit("リンク先のページは削除されています")
            else:
                self.navigate_to(target)
            return
        page = ln.get("page", -1)
        if page is None or page < 0:
            return
        target = self.doc.find_page(src, page)
        if target is None:
            self.message.emit("リンク先のページは削除されています")
            return
        to = ln.get("to")
        self.navigate_to(target, to.y if to is not None and to.y > 0 else None)

    def _on_scrolled(self, _value=None):
        self._emit_current()
        self.viewport().update()

    def _emit_current(self, force: bool = False):
        if not self._laid:
            return
        if not self._continuous:
            row = self._row
        else:
            vs = self.verticalScrollBar()
            if vs.maximum() > 0 and vs.value() >= vs.maximum():
                row = self._laid[-1]   # 最下部までスクロールしたら最終行扱い
            else:
                row = self._row_at_y(-self._oy() + self.viewport().height() // 3)
        pages = self._rows[row]
        cur = self._current if self._current in pages else pages[0]
        if force or cur != self._current:
            self._current = cur
            self.currentPageChanged.emit(cur)
            if self._mode == self.FIT_CONTENT and not force:
                self._scroll_to_content()      # ページが変わったら、そのページの中身の左端へ

    # ================================================================ 描画
    def _key(self, i: int, zoom_px: float):
        # フォーム入力でページの見た目が変わったら版数が上がり、描き直される
        return (self.doc.pages[i], self.doc.page_version(i), self._view_rot, self._color, zoom_px)

    def _scale_key(self, dpr: float) -> float:
        return round(self._scale * dpr, 4)

    def _clear_cache(self):
        self._cache.clear()
        self._cache_bytes = 0
        self._partial.clear()

    def _cache_put(self, key, pm: QPixmap):
        old = self._cache.pop(key, None)
        if old is not None:
            self._cache_bytes -= old.width() * old.height() * 4
        self._cache[key] = pm
        self._cache_bytes += pm.width() * pm.height() * 4
        while self._cache_bytes > CACHE_BYTES and len(self._cache) > 1:
            _, old = self._cache.popitem(last=False)
            self._cache_bytes -= old.width() * old.height() * 4

    def _cache_get(self, key) -> QPixmap | None:
        pm = self._cache.get(key)
        if pm is not None:
            self._cache.move_to_end(key)
        return pm

    def _fallback(self, i: int) -> QPixmap | None:
        """別倍率で描画済みのものがあれば（拡大縮小して仮表示する用）。"""
        want = self._key(i, 0)
        best = None
        for k, pm in reversed(self._cache.items()):
            # 同じページ・回転・色なら、版（注釈の変更前など）が違っても描き直すまでの仮表示に使う
            if (k[0], k[2], k[3]) == (want[0], want[2], want[3]):
                newer = k[1] == want[1]
                if best is None or (newer and not best[1]) or (newer == best[1] and pm.width() > best[0].width()):
                    best = (pm, newer)
        return best[0] if best else None

    def _needs_partial(self, i: int, dpr: float) -> bool:
        r = self._rects[i]
        return r.width() * r.height() * dpr * dpr > FULL_RENDER_LIMIT

    def _preview_zoom(self, i: int) -> float:
        w, h = self._psize(i)
        return round(min(self._scale * self.devicePixelRatioF(), (PREVIEW_LIMIT / (w * h)) ** 0.5), 4)

    def _wanted_region(self, i: int) -> QRectF:
        """部分描画で必要な領域（文書座標、ページ内に余白付きで切り詰め）。"""
        view = QRectF(-self._ox(), -self._oy(), self.viewport().width(), self.viewport().height())
        return view.adjusted(-200, -200, 200, 200).intersected(QRectF(self._rects[i]))

    def _partial_ok(self, i: int, skey: float) -> bool:
        part = self._partial.get(i)
        if not part or part[0] != self._key(i, skey):
            return False
        return part[1].contains(self._wanted_region(i).adjusted(150, 150, -150, -150))

    def paintEvent(self, _e):
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), self._bg)
        if not self.doc or not self._laid:
            p.setPen(self.palette().color(self.foregroundRole()))
            p.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter,
                       "PDF をここにドラッグ＆ドロップ\nまたは Ctrl+O で開く")
            return
        dpr = self.devicePixelRatioF()
        skey = self._scale_key(dpr)
        ox, oy = self._ox(), self._oy()
        paper = PAGE_PAPER[self._color]
        need = False
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        for i in self._visible_pages():
            r = self._rects[i].translated(ox, oy)
            p.fillRect(r.translated(2, 2), QColor(0, 0, 0, 70))
            p.fillRect(r, paper)
            if not self._needs_partial(i, dpr):
                pm = self._cache_get(self._key(i, skey))
                if pm is None:
                    need = True
                    pm = self._fallback(i)
                if pm is not None:
                    p.drawPixmap(QRectF(r), pm, QRectF(pm.rect()))
            else:
                pm = self._cache_get(self._key(i, self._preview_zoom(i)))
                if pm is None:
                    need = True
                    pm = self._fallback(i)
                if pm is not None:
                    p.drawPixmap(QRectF(r), pm, QRectF(pm.rect()))
                part = self._partial.get(i)
                if part and part[0] == self._key(i, skey):
                    p.drawPixmap(part[1].translated(ox, oy), part[2], QRectF(part[2].rect()))
                if not self._partial_ok(i, skey):
                    need = True
            self._paint_overlays(p, i, ox, oy)
        self._paint_annot_overlay(p, ox, oy)
        self._paint_measure(p, ox, oy)
        self._paint_laser(p, ox, oy)
        if self._area:
            _i, a, b = self._area
            p.setPen(QPen(QColor(31, 95, 173), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(QColor(31, 95, 173, 40))
            p.drawRect(QRect(a, b).normalized())
        self._paint_navigator(p)
        p.end()
        if need or self._prefetch_target(dpr, skey) is not None:
            self._render_timer.start()

    # ---- Shift で形を整える（線は 15° ずつ、四角・円は正方形・正円）
    def _constrain(self, kind: str, p0: QPointF, dp: QPointF, mods) -> QPointF:
        if not mods & Qt.KeyboardModifier.ShiftModifier:
            return dp
        a, b = (p0.x(), p0.y()), (dp.x(), dp.y())
        if kind in SHIFT_LINES:
            b = snap_angle(a, b)
        elif kind in SHIFT_SHAPES:
            b = square_corner(a, b)
        return QPointF(*b)

    def _snap_end(self, a, which: int, pos: QPoint, mods) -> QPoint:
        """線・距離の点をつかんで動かすとき、Shift で隣の点から 15° ずつに寄せる。"""
        if not mods & Qt.KeyboardModifier.ShiftModifier:
            return pos
        ends = self._endpoint_points(a)
        if len(ends) < 2:
            return pos
        o = ends[which - 1] if which > 0 else ends[1]
        x, y = snap_angle((o.x(), o.y()), (pos.x(), pos.y()))
        return QPoint(round(x), round(y))

    # ---- レーザーポインター
    def _laser_begin(self, pos: QPoint) -> None:
        self._laser_down = True
        self._laser_strokes.append([])
        self._laser_move(pos)

    def _laser_move(self, pos: QPoint) -> None:
        self._laser_hover = QPointF(pos)
        if self._laser_down and self._laser_strokes:
            self._laser_strokes[-1].append((pos.x() - self._ox(), pos.y() - self._oy(), time.monotonic()))
            self._laser_kick()
        self.viewport().update()

    def _laser_kick(self) -> None:
        if not self._laser_timer.isActive():
            self._laser_timer.start()

    def _laser_alpha(self, k: int, now: float) -> float:
        """k 本目の線の濃さ（1 = そのまま、0 = 消えた）。描き終えてから laser_life 秒で、線全体が同時に消える。
        最後の少しの間（fade 秒）で薄くなる。描いている途中の線は 1。"""
        st = self._laser_strokes[k]
        if not st or (self._laser_down and k == len(self._laser_strokes) - 1):
            return 1.0
        life = max(0.2, self.laser_life)
        fade = min(0.3, life * 0.4)
        age = now - st[-1][2]                  # 最後の点（＝描き終えたとき）からの時間
        if age >= life:
            return 0.0
        return 1.0 if age <= life - fade else (life - age) / fade

    def _laser_tick(self) -> None:
        now = time.monotonic()
        self._laser_strokes = [st for k, st in enumerate(self._laser_strokes) if self._laser_alpha(k, now) > 0]
        if not self._laser_strokes and not self._laser_down:
            self._laser_timer.stop()
        self.viewport().update()

    def _paint_laser(self, p: QPainter, ox: int, oy: int) -> None:
        """光る線: 軌跡を1本の線として、太さの違う半透明の層を重ねる（折れ点で濃くならない）。
        1本の線は、描き終えて少しすると全体が同時に消える。"""
        if self._tool != LASER_TOOL:
            return
        now = time.monotonic()
        col = self.laser_color
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(Qt.BrushStyle.NoBrush)
        core = QColor(255, 255, 255, 235)
        for k, st in enumerate(self._laser_strokes):
            alpha = self._laser_alpha(k, now)
            if alpha <= 0:
                continue
            p.setOpacity(alpha)
            pts = [QPointF(x + ox, y + oy) for x, y, _t in st]
            if len(pts) == 1:
                pts.append(pts[0] + QPointF(0.01, 0))
            path = QPainterPath(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            for width, color in ((22.0, QColor(col.red(), col.green(), col.blue(), 34)),
                                 (14.0, QColor(col.red(), col.green(), col.blue(), 70)),
                                 (8.0, QColor(col.red(), col.green(), col.blue(), 150)),
                                 (4.5, QColor(col.red(), col.green(), col.blue(), 255)),
                                 (1.8, core)):
                pen = QPen(color, width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                p.setPen(pen)
                p.drawPath(path)
        p.setOpacity(1.0)
        h = self._laser_hover
        if h is not None:                              # 光の点（押しているあいだは大きく）
            r = 17.0 if self._laser_down else 11.0
            g = QRadialGradient(h, r)
            g.setColorAt(0.0, QColor(255, 255, 255, 255))
            g.setColorAt(0.22, QColor(col.red(), col.green(), col.blue(), 255))
            g.setColorAt(0.55, QColor(col.red(), col.green(), col.blue(), 110))
            g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(h, r, r)

    # ---- 計測
    def _measure_mode(self) -> str:
        return "area" if self._tool == "measure_area" else "length"

    def _page_to_view(self, i: int, x: float, y: float) -> QPointF:
        """ページ座標 → ビューポートの座標。"""
        mat, (bx, by) = self.doc.display_transform(i, self._scale, self._view_rot)
        q = fitz.Point(x, y) * mat
        r = self._rects[i]
        return QPointF(q.x - bx + r.left() + self._ox(), q.y - by + r.top() + self._oy())

    def _paint_measure(self, p: QPainter, ox: int, oy: int):
        m = self.meas
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i in self._visible_pages():
            if self._rects[i] is None:
                continue
            mat, (bx, by) = self.doc.display_transform(i, self._scale, self._view_rot)
            r = self._rects[i]

            def to_view(x, y, mat=mat, bx=bx, by=by, r=r):
                q = fitz.Point(x, y) * mat
                return QPointF(q.x - bx + r.left() + ox, q.y - by + r.top() + oy)
            m.paint(p, i, to_view)

    def _measure_point(self, pos: QPoint, mods):
        """クリック位置 → (ページ, (x, y))。Shift で直前の点から 45° 刻みに寄せる。ページ外は None。"""
        hit = self._hit(pos)
        if not hit:
            return None
        i, px, py = hit
        cur = self.meas.cur
        if cur is not None and cur["page"] != i:
            return None
        pt = (px, py)
        if cur and cur["pts"] and mods & Qt.KeyboardModifier.ShiftModifier:
            pt = snap_angle(cur["pts"][-1], pt)
        return i, pt

    def _measure_click(self, pos: QPoint, mods) -> None:
        m = self.meas
        if m.mm_per_pt is None and not m.calibrating:
            self.message.emit("先に縮尺を設定してください（計測メニュー → 縮尺を変更）")
            self.measureScaleNeeded.emit()
            return
        got = self._measure_point(pos, mods)
        if got is None:
            return
        i, pt = got
        mode = "length" if m.calibrating else self._measure_mode()
        cur = m.cur
        # 面積: 最初の点の近くをクリックしたら閉じる
        if mode == "area" and cur and len(cur["pts"]) >= 3:
            first = self._page_to_view(i, *cur["pts"][0])
            if (first - QPointF(pos)).manhattanLength() <= 10:
                return self._measure_finish()
        if not m.add_point(i, pt, mode):
            return
        if m.calibrating and len(m.cur["pts"]) == 2:
            return self._measure_finish()
        self._measure_hover(pos, mods)

    def _measure_hover(self, pos: QPoint, mods) -> None:
        got = self._measure_point(pos, mods)
        self.meas.hover = got[1] if got else None
        c = self.meas.cur
        if c is not None:
            if self.meas.calibrating:
                self.message.emit("もう1か所をクリックしてください（長さが分かる2点）")
            else:
                self.message.emit(f"{self.meas.value_text(c, self.meas.hover)}　"
                                  "（クリックで点を追加 / ダブルクリックか Enter で確定 / Backspace で1つ戻す / Esc でやめる）")
        self.viewport().update()

    def _measure_finish(self) -> None:
        m = self.meas
        if m.calibrating:
            c = m.cur
            m.calibrating = False
            m.cancel()
            self.viewport().update()
            if c and len(c["pts"]) >= 2:
                from math import dist
                d = dist(c["pts"][0], c["pts"][1])
                if d > 0.5:
                    self.measureCalibrated.emit(d)
                    return
            self.message.emit("2点の間が短すぎます。もう一度やり直してください")
            return
        done = m.finish()
        self.viewport().update()
        if done is None:
            self.message.emit("点が足りません（距離は2点、面積は3点以上）")
            return
        text = f"{'面積' if done['mode'] == 'area' else '距離'} {m.value_text(done)}"
        self.message.emit(text + (f"　[縮尺 {m.label}]" if m.label else ""))
        # 測り終えたら注釈（距離・面積）にする。あとから点を動かしたり、複製・削除ができる
        self.annotRequested.emit("measure_area" if done["mode"] == "area" else "measure",
                                 done["page"], list(done["pts"]))

    def start_calibration(self) -> None:
        """縮尺を決めるために、長さが分かる2点をクリックしてもらう。"""
        self.meas.cancel()
        self.meas.calibrating = True
        self.message.emit("長さが分かる2か所（寸法線の両端など）をクリックしてください")
        self.viewport().update()

    def _paint_annot_overlay(self, p: QPainter, ox: int, oy: int):
        """選択中の注釈の枠と、描画中の図形のプレビュー。"""
        if self._tool == "link":                # リンクツール: 今あるリンクの範囲を見せる
            p.setPen(QPen(QColor(31, 120, 230), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(31, 120, 230, 35))
            for i in self._visible_pages():
                for ln in self.doc.links(i):
                    p.drawRect(self._page_rect_to_doc(i, ln["from"]).translated(ox, oy))
        a = self._sel_annot
        if a is not None and 0 <= a["page"] < len(self._rects) and self._rects[a["page"]] is not None:
            q = self._box_rect(a).translated(ox, oy)
            q.translate(QPointF(self._annot_offset))
            p.setBrush(Qt.BrushStyle.NoBrush)
            ends = self._endpoint_points(a)
            if ends:        # 線・矢印: 両端に四角いつまみを出す（ドラッグで端を動かせる）
                if self._end_drag is not None:
                    which, cur = self._end_drag[1], self._end_drag[2]
                    ends[which] = QPointF(cur)
                    p.setPen(QPen(self.annot_color, 1.5, Qt.PenStyle.DashLine))
                    for q1, q2 in zip(ends, ends[1:]):
                        p.drawLine(q1, q2)
                off = QPointF(self._annot_offset)
                p.setPen(QPen(QColor(31, 120, 230), 1.5))
                p.setBrush(QColor(255, 255, 255))
                for q in ends:
                    p.drawRect(QRectF(q + off - QPointF(4, 4), q + off + QPointF(4, 4)))
            else:
                p.setPen(QPen(QColor(31, 120, 230), 1.0))      # 選択枠: 図形の線の中心に細い実線（Illustrator と同じ）
                corners = self._corner_points(a)
                if a.get("corners") and len(corners) == 4:       # 回した注釈: 回した向きの枠
                    off0 = QPointF(self._annot_offset)
                    p.drawPolygon([corners[0] + off0, corners[1] + off0, corners[3] + off0, corners[2] + off0])
                else:
                    p.drawRect(q)
                if corners:     # 四隅のつまみ（ドラッグで大きさを変える）
                    if self._resize_drag is not None:
                        p.setPen(QPen(QColor(31, 120, 230), 1.0, Qt.PenStyle.DashLine))
                        which, cur = self._resize_drag[1], self._resize_drag[2]
                        if a.get("corners"):
                            box = self._rot_resize_box(corners, which, QPointF(cur))
                            if box:
                                p.drawPolygon(box)
                        else:
                            p.drawRect(QRectF(corners[3 - which], QPointF(cur)).normalized())
                    p.setPen(QPen(QColor(31, 120, 230), 1.5))
                    p.setBrush(QColor(255, 255, 255))
                    off = QPointF(self._annot_offset)
                    for c in corners:
                        p.drawRect(QRectF(c + off - QPointF(4, 4), c + off + QPointF(4, 4)))
        rg = self._rotate_geom(a)
        if rg is not None:          # 回すつまみ（選択枠の上の丸。ドラッグで回す / Shift で 15° ずつ）
            c, h = rg
            q0 = self._box_rect(a).translated(ox, oy)
            rd = self._rot_drag
            if rd is not None:
                p.save()
                p.translate(c)
                p.rotate(rd["delta"])
                p.translate(-c)
                p.setPen(QPen(QColor(31, 120, 230), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(q0)
                p.restore()
                ang = (float(a.get("angle") or 0.0) + rd["delta"]) % 360.0
                p.setPen(QPen(QColor(31, 120, 230)))
                p.drawText(QPointF(h.x() + 10, h.y() + 4), f"{rd['delta']:+.0f}°（{ang:.0f}°）")
            else:
                p.setPen(QPen(QColor(31, 120, 230), 1.0))
                p.drawLine(QPointF(q0.center().x(), q0.top()), h)
            p.setPen(QPen(QColor(31, 120, 230), 1.5))
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(h, 5.0, 5.0)
        sh = self._shape or self._line_pending
        if sh is None:
            return
        col = QColor(self.annot_color)
        if sh["kind"] in STYLED_KINDS:
            col.setAlphaF(max(0.1, min(1.0, self.annot_alpha)))
        pen = QPen(col, max(1.0, self.annot_width * self._scale / PT_TO_PX * PT_TO_PX))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        dash = DASH_STYLES[self.annot_dash][1] if sh["kind"] in STYLED_KINDS and 0 < self.annot_dash < len(DASH_STYLES) else ()
        if dash:
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pen.setDashPattern([float(v) for v in dash])
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pts = [q + QPointF(ox, oy) for q in sh["pts"]]
        k = sh["kind"]
        if k == "ink":
            for a1, a2 in zip(pts, pts[1:]):
                p.drawLine(a1, a2)
        elif k in ("line", "arrow"):
            p.drawLine(pts[0], pts[-1])
        elif k in ("rect", "freetext"):
            if k == "freetext":
                p.setPen(QPen(self.annot_color, 1, Qt.PenStyle.DashLine))
            p.drawRect(QRectF(pts[0], pts[-1]).normalized())
        elif k == "circle":
            p.drawEllipse(QRectF(pts[0], pts[-1]).normalized())
        elif k in CONTENT_TOOLS:
            col = {"redact": QColor(220, 0, 0), "whiteout": QColor(120, 120, 120),
                   "erase_white": QColor(120, 120, 120)}.get(k, QColor(31, 120, 230))
            p.setPen(QPen(col, 1.5, Qt.PenStyle.DashLine))
            fill = QColor(255, 255, 255, 200) if k in ("whiteout", "erase_white") else QColor(col.red(), col.green(), col.blue(), 30)
            p.setBrush(fill)
            p.drawRect(QRectF(pts[0], pts[-1]).normalized())

    def _paint_overlays(self, p: QPainter, i: int, ox: int, oy: int):
        """検索ヒットとテキスト選択を重ねて描く。"""
        hits = self._hits.get(i)
        sel = self._sel_rects(i) if self._sel else []
        if not hits and not sel and not (self._cur_hit and self._cur_hit[0] == i):
            return
        tf = self.doc.display_transform(i, self._scale, self._view_rot)
        p.setPen(Qt.PenStyle.NoPen)
        if hits:
            p.setBrush(QColor(255, 210, 0, 95))
            for r in hits:
                p.drawRect(self._page_rect_to_doc(i, r, tf).translated(ox, oy))
        if self._cur_hit and self._cur_hit[0] == i:
            q = self._page_rect_to_doc(i, self._cur_hit[1], tf).translated(ox, oy).adjusted(-2, -2, 2, 2)
            p.setBrush(QColor(255, 120, 0, 120))
            p.setPen(QPen(QColor(230, 90, 0), 1.5))
            p.drawRect(q)
            p.setPen(Qt.PenStyle.NoPen)
        if sel:
            p.setBrush(QColor(40, 120, 230, 80))
            for r in sel:
                p.drawRect(self._page_rect_to_doc(i, r, tf).translated(ox, oy))

    def _prefetch_target(self, dpr: float, skey: float) -> int | None:
        vis = self._visible_pages()
        if not vis or not self._continuous:
            return None
        for i in (max(vis) + 1, min(vis) - 1):
            if 0 <= i < len(self._rects) and self._rects[i] is not None \
                    and not self._needs_partial(i, dpr) and self._key(i, skey) not in self._cache:
                return i
        return None

    def _render_next(self):
        """足りないページを1つだけ描画して、まだあれば次回に回す。"""
        if not self.doc or not self._laid:
            return
        dpr = self.devicePixelRatioF()
        skey = self._scale_key(dpr)
        for i in sorted(self._visible_pages(), key=lambda k: abs(k - self._current)):
            if not self._needs_partial(i, dpr):
                if self._key(i, skey) not in self._cache:
                    self._render_full(i, skey, dpr)
                    return self.viewport().update()
            else:
                pz = self._preview_zoom(i)
                if self._key(i, pz) not in self._cache:
                    self._render_full(i, pz, dpr)
                    return self.viewport().update()
                if not self._partial_ok(i, skey):
                    self._render_part(i, skey, dpr, self._wanted_region(i))
                    return self.viewport().update()
        t = self._prefetch_target(dpr, skey)
        if t is not None:
            self._render_full(t, skey, dpr)
            self._render_timer.start()

    def _colorize(self, pix):
        mode = PAGE_COLORS[self._color]
        if mode == "invert":
            pix.invert_irect(pix.irect)
        elif mode:
            pix.tint_with(mode[0], mode[1])
        return pix

    def _render_full(self, i: int, zoom_px: float, dpr: float):
        pix = self._colorize(self.doc.render(i, zoom_px, self._view_rot))
        self._cache_put(self._key(i, zoom_px), pixmap_to_qpixmap(pix, dpr))

    def _render_part(self, i: int, skey: float, dpr: float, want: QRectF):
        r = self._rects[i]
        f = dpr  # 論理px -> 描画px
        x0, y0 = (want.left() - r.left()) * f, (want.top() - r.top()) * f
        x1, y1 = (want.right() - r.left()) * f, (want.bottom() - r.top()) * f
        pix, px, py = self.doc.render_region(i, skey, x0, y0, x1, y1, self._view_rot)
        qp = pixmap_to_qpixmap(self._colorize(pix), dpr)
        region = QRectF(r.left() + px / f, r.top() + py / f, pix.width / f, pix.height / f)
        vis = set(self._visible_pages())
        self._partial = {k: v for k, v in self._partial.items() if k in vis}
        self._partial[i] = (self._key(i, skey), region, qp)
