"""プレゼンテーションモード（F5）と発表者ビュー。

発表画面（黒背景・全画面で1ページずつ）の操作:
  次へ   → ↓ Space PageDown Enter N 左クリック ホイール下
  前へ   ← ↑ PageUp Backspace P 右クリック ホイール上
  先頭 / 最後  Home / End        番号 + Enter でそのページへ
  黒画面 B または .（ピリオド）  白画面 W または ,（カンマ）
  L  レーザーポインター       D  ペン（ドラッグで書き込み。終了すると消える）
  E  このページの書き込みを消す  Ctrl+Z  直前の書き込みを消す
  T  タイマー表示  R  タイマーを0に戻す  A  自動送りの一時停止 / 再開
  H または F1  操作の一覧        Esc  終了
（市販のプレゼン用リモコンは PageUp / PageDown / B / F5 / Esc を送るものが多い）

発表者ビュー（2画面のとき手元の画面に出す）: 今のページ・次のページ・経過時間・時刻。
キー操作は発表画面と同じ（どちらの画面で押しても効く）。
"""
from __future__ import annotations

import time
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
                               QWidget)

from .document import PdfDocument
from .viewer import pixmap_to_qpixmap

HELP = [("→ ↓ Space PageDown クリック", "次のページ"), ("← ↑ PageUp 右クリック", "前のページ"),
        ("Home / End", "最初 / 最後"), ("数字 + Enter", "そのページへ"), ("B / W", "黒画面 / 白画面"),
        ("L", "レーザーポインター"), ("D", "ペン（ドラッグで書く）"), ("E / Ctrl+Z", "書き込みを消す / 1つ戻す"),
        ("T / R", "タイマー表示 / 0に戻す"), ("A", "自動送りの一時停止・再開"), ("H", "この一覧"),
        ("Esc", "終了")]


def fmt_time(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec // 60 % 60:02d}:{sec % 60:02d}" if sec >= 3600 else f"{sec // 60:02d}:{sec % 60:02d}"


class PageRenderer:
    """ページを指定の大きさに収めて描く（小さなキャッシュ付き）。"""

    def __init__(self, doc: PdfDocument, extra_rot: int):
        self.doc, self.extra_rot = doc, extra_rot
        self._cache: OrderedDict = OrderedDict()

    def size_pt(self, i: int):
        w, h = self.doc.page_size(i)
        return (h, w) if self.extra_rot in (90, 270) else (w, h)

    def pixmap(self, i: int, box_w: float, box_h: float, dpr: float):
        w, h = self.size_pt(i)
        zoom = min(box_w / w, box_h / h)
        key = (self.doc.pages[i], self.doc.page_version(i), self.extra_rot, round(zoom * dpr, 3))
        pm = self._cache.get(key)
        if pm is None:
            pm = pixmap_to_qpixmap(self.doc.render(i, zoom * dpr, self.extra_rot), dpr)
            self._cache[key] = pm
            while len(self._cache) > 8:
                self._cache.popitem(last=False)
        return pm

    def place(self, i: int, area: QRect, dpr: float):
        """area の中央に収めた (pixmap, 描く矩形)"""
        pm = self.pixmap(i, area.width(), area.height(), dpr)
        s = pm.deviceIndependentSize()
        r = QRectF(0, 0, s.width(), s.height())
        r.moveCenter(QRectF(area).center())
        return pm, r


class PresentationWindow(QWidget):
    finished = Signal(int)       # 終了時に表示していたページ
    pageChanged = Signal(int)
    stateChanged = Signal()      # 黒画面・タイマー・自動送りなどが変わった（発表者ビューの更新用）

    def __init__(self, doc: PdfDocument, start: int, screen=None, extra_rot: int = 0, options: dict | None = None):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("プレゼンテーション")
        o = options or {}
        self.doc = doc
        self.page = max(0, min(start, doc.page_count - 1))
        self.renderer = PageRenderer(doc, extra_rot)
        self.extra_rot = extra_rot
        self.blank: str | None = None      # "black" / "white"
        self.digits = ""
        self.laser = False
        self.pen = False
        self.show_help = False
        self.show_timer = bool(o.get("show_timer", True))
        self.laser_color = QColor(o.get("laser_color", "#ff2020"))
        self.pen_color = QColor(o.get("pen_color", "#e01818"))
        self.strokes: dict[int, list[list[QPointF]]] = {}   # ページ -> 線（ページ内の 0〜1 の座標）
        self._stroke: list[QPointF] | None = None
        self._mouse = QPointF(-100, -100)
        self.t0 = time.monotonic()
        self.auto_sec = int(o.get("auto_sec", 0))
        self.auto_loop = bool(o.get("loop", False))
        self.auto_paused = False
        self._auto = QTimer(self, singleShot=True)
        self._auto.timeout.connect(self._auto_next)
        self._tick = QTimer(self, interval=1000)
        self._tick.timeout.connect(self._on_tick)
        self._tick.start()
        self._show_info = False
        self._info_timer = QTimer(self, singleShot=True, interval=1500)
        self._info_timer.timeout.connect(self._hide_info)
        self._cursor_timer = QTimer(self, singleShot=True, interval=2000)
        self._cursor_timer.timeout.connect(self._hide_cursor)
        self._prefetch_timer = QTimer(self, singleShot=True, interval=0)
        self._prefetch_timer.timeout.connect(self._prefetch)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if screen is not None:
            self.setScreen(screen)
            self.setGeometry(screen.geometry())
        self.setCursor(Qt.CursorShape.BlankCursor)

    def start(self):
        self.showFullScreen()
        self.activateWindow()
        self.setFocus()
        self._flash_info()
        self._restart_auto()

    # ---------------------------------------------------------------- 描画
    def _page_rect(self) -> QRectF:
        _pm, r = self.renderer.place(self.page, self.rect(), self.devicePixelRatioF())
        return r

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(255, 255, 255) if self.blank == "white" else QColor(0, 0, 0))
        if not self.blank:
            pm, r = self.renderer.place(self.page, self.rect(), self.devicePixelRatioF())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            p.drawPixmap(r, pm, QRectF())
            self._paint_strokes(p, r)
        if self.laser and not self.blank and self._mouse.x() >= 0:
            g = QRadialGradient(self._mouse, 16)
            c = QColor(self.laser_color)
            g.setColorAt(0, c)
            c2 = QColor(c)
            c2.setAlpha(90)
            g.setColorAt(0.35, c2)
            c3 = QColor(c)
            c3.setAlpha(0)
            g.setColorAt(1, c3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(g)
            p.drawEllipse(self._mouse, 16, 16)
        self._paint_overlays(p)
        p.end()
        self._prefetch_timer.start()

    def _paint_strokes(self, p: QPainter, r: QRectF):
        lines = list(self.strokes.get(self.page, []))
        if self._stroke:
            lines.append(self._stroke)
        if not lines:
            return
        pen = QPen(self.pen_color, max(3.0, r.width() / 300))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for ln in lines:
            if len(ln) < 2:
                continue
            path = QPainterPath(QPointF(r.left() + ln[0].x() * r.width(), r.top() + ln[0].y() * r.height()))
            for q in ln[1:]:
                path.lineTo(r.left() + q.x() * r.width(), r.top() + q.y() * r.height())
            p.drawPath(path)

    def _badge(self, p: QPainter, text: str, corner: str, size: float = 16):
        f = QFont(self.font())
        f.setPointSizeF(size)
        p.setFont(f)
        box = p.fontMetrics().boundingRect(text).adjusted(-16, -8, 16, 8)
        m = 24
        if corner == "br":
            box.moveBottomRight(self.rect().bottomRight() - QRect(0, 0, m, m).bottomRight())
        elif corner == "tr":
            box.moveTop(m)
            box.moveRight(self.width() - m)
        elif corner == "tl":
            box.moveTop(m)
            box.moveLeft(m)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(box, 8, 8)
        p.setPen(QColor(255, 255, 255))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_overlays(self, p: QPainter):
        if self.digits:
            self._badge(p, f"ページ {self.digits}  → Enter", "br")
        elif self._show_info:
            self._badge(p, f"{self.page + 1} / {self.doc.page_count}", "br")
        if self.show_timer:
            self._badge(p, fmt_time(self.elapsed()), "tr", 14)
        modes = []
        if self.pen:
            modes.append("ペン（D で終了）")
        if self.laser:
            modes.append("レーザー（L で終了）")
        if self.auto_sec:
            modes.append(f"自動送り {self.auto_sec} 秒" + ("（一時停止中）" if self.auto_paused else ""))
        if modes:
            self._badge(p, "　".join(modes), "tl", 12)
        if self.show_help:
            f = QFont(self.font())
            f.setPointSizeF(15)
            p.setFont(f)
            fm = p.fontMetrics()
            lh = fm.height() + 8
            w = 560
            h = lh * len(HELP) + 40
            box = QRect(0, 0, w, h)
            box.moveCenter(self.rect().center())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 210))
            p.drawRoundedRect(box, 12, 12)
            p.setPen(QColor(255, 255, 255))
            y = box.top() + 20
            for keys, what in HELP:
                p.drawText(QRect(box.left() + 24, y, 290, lh), Qt.AlignmentFlag.AlignVCenter, keys)
                p.drawText(QRect(box.left() + 320, y, 230, lh), Qt.AlignmentFlag.AlignVCenter, what)
                y += lh

    def _prefetch(self):
        if self.page + 1 < self.doc.page_count and self.isVisible():
            self.renderer.pixmap(self.page + 1, self.width(), self.height(), self.devicePixelRatioF())

    def _flash_info(self):
        self._show_info = True
        self._info_timer.start()
        self.update()

    def _hide_info(self):
        self._show_info = False
        self.update()

    def _hide_cursor(self):
        if not self.pen and not self.laser:
            self.setCursor(Qt.CursorShape.BlankCursor)

    # ---------------------------------------------------------------- タイマー・自動送り
    def elapsed(self) -> float:
        return time.monotonic() - self.t0

    def reset_timer(self):
        self.t0 = time.monotonic()
        self.update()
        self.stateChanged.emit()

    def _on_tick(self):
        if self.show_timer:
            self.update()
        self.stateChanged.emit()

    def _restart_auto(self):
        self._auto.stop()
        if self.auto_sec > 0 and not self.auto_paused:
            self._auto.start(self.auto_sec * 1000)

    def _auto_next(self):
        if self.page + 1 < self.doc.page_count:
            self.go(self.page + 1)
        elif self.auto_loop:
            self.go(0)
        else:
            return          # 最後のページで止まる
        self._restart_auto()

    def toggle_auto_pause(self):
        if self.auto_sec:
            self.auto_paused = not self.auto_paused
            self._restart_auto()
            self.update()
            self.stateChanged.emit()

    # ---------------------------------------------------------------- 操作
    def go(self, i: int):
        i = max(0, min(i, self.doc.page_count - 1))
        self.blank = None
        self._stroke = None
        if i != self.page:
            self.page = i
            self._flash_info()
            self.pageChanged.emit(i)
        self._restart_auto()
        self.update()
        self.stateChanged.emit()

    def set_blank(self, mode: str | None):
        self.blank = None if self.blank == mode else mode
        self.update()
        self.stateChanged.emit()

    def set_laser(self, on: bool):
        self.laser = bool(on)
        if on:
            self.pen = False
        self.setCursor(Qt.CursorShape.BlankCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()
        self.stateChanged.emit()

    def set_pen(self, on: bool):
        self.pen = bool(on)
        if on:
            self.laser = False
        self.setCursor(Qt.CursorShape.CrossCursor if on else Qt.CursorShape.ArrowCursor)
        self.update()
        self.stateChanged.emit()

    def clear_strokes(self):
        self.strokes.pop(self.page, None)
        self.update()

    def undo_stroke(self):
        if self.strokes.get(self.page):
            self.strokes[self.page].pop()
            self.update()

    def handle_key(self, e) -> bool:
        """発表画面・発表者ビューのどちらで押されたキーもここで処理する。"""
        k = e.key()
        K = Qt.Key
        ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
        if k == K.Key_Escape:
            if self.digits:
                self.digits = ""
                self.update()
            elif self.show_help:
                self.show_help = False
                self.update()
            else:
                self.close()
            return True
        if ctrl and k == K.Key_Z:
            self.undo_stroke()
            return True
        if K.Key_0 <= k <= K.Key_9:
            self.digits = (self.digits + chr(k))[-5:]
            self.update()
            return True
        if k in (K.Key_Return, K.Key_Enter) and self.digits:
            n = int(self.digits)
            self.digits = ""
            self.go(n - 1)
            return True
        if k == K.Key_Backspace and self.digits:
            self.digits = self.digits[:-1]
            self.update()
            return True
        simple = {K.Key_B: lambda: self.set_blank("black"), K.Key_Period: lambda: self.set_blank("black"),
                  K.Key_W: lambda: self.set_blank("white"), K.Key_Comma: lambda: self.set_blank("white"),
                  K.Key_L: lambda: self.set_laser(not self.laser), K.Key_D: lambda: self.set_pen(not self.pen),
                  K.Key_E: self.clear_strokes, K.Key_R: self.reset_timer, K.Key_A: self.toggle_auto_pause}
        if k == K.Key_T:
            self.show_timer = not self.show_timer
            self.update()
            return True
        if k in (K.Key_H, K.Key_F1):
            self.show_help = not self.show_help
            self.update()
            return True
        if k in simple:
            simple[k]()
            return True
        if self.blank:              # 黒 / 白画面中は、ほかのキーを押すと元に戻るだけ
            self.set_blank(self.blank)
            return True
        if k in (K.Key_Right, K.Key_Down, K.Key_Space, K.Key_PageDown, K.Key_Return, K.Key_Enter, K.Key_N):
            self.go(self.page + 1)
            return True
        if k in (K.Key_Left, K.Key_Up, K.Key_PageUp, K.Key_Backspace, K.Key_P):
            self.go(self.page - 1)
            return True
        if k == K.Key_Home:
            self.go(0)
            return True
        if k == K.Key_End:
            self.go(self.doc.page_count - 1)
            return True
        if k == K.Key_F5:           # リモコンの「開始」ボタン対策（何もしない）
            return True
        return False

    def keyPressEvent(self, e):
        if not self.handle_key(e):
            super().keyPressEvent(e)

    def _to_page_xy(self, pos: QPointF) -> QPointF:
        r = self._page_rect()
        return QPointF((pos.x() - r.left()) / max(1, r.width()), (pos.y() - r.top()) / max(1, r.height()))

    def mousePressEvent(self, e):
        if self.pen and e.button() == Qt.MouseButton.LeftButton:
            self._stroke = [self._to_page_xy(e.position())]
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self.go(self.page + 1)
        elif e.button() == Qt.MouseButton.RightButton:
            self.go(self.page - 1)

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if self._stroke is not None:
            self._stroke.append(self._to_page_xy(e.position()))
            self.update()
            return
        if self.laser:
            self.update()
            return
        if not self.pen:
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self._cursor_timer.start()

    def mouseReleaseEvent(self, e):
        if self._stroke is not None:
            if len(self._stroke) >= 2:
                self.strokes.setdefault(self.page, []).append(self._stroke)
            self._stroke = None
            self.update()

    def leaveEvent(self, e):
        self._mouse = QPointF(-100, -100)
        self.update()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy:
            self.go(self.page + (1 if dy < 0 else -1))

    def closeEvent(self, e):
        self._auto.stop()
        self._tick.stop()
        self.finished.emit(self.page)
        super().closeEvent(e)


class _PagePreview(QWidget):
    """発表者ビューの中のページ表示（今 / 次）。"""

    def __init__(self, pres: PresentationWindow, offset: int, parent=None):
        super().__init__(parent)
        self.pres, self.offset = pres, offset
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(24, 24, 28))
        i = self.pres.page + self.offset
        if i >= self.pres.doc.page_count:
            p.setPen(QColor(160, 160, 160))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "（最後のページです）")
            return
        area = self.rect().adjusted(8, 8, -8, -8)
        pm, r = self.pres.renderer.place(i, area, self.devicePixelRatioF())
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(r, pm, QRectF())
        if self.offset == 0:
            self.pres._paint_strokes(p, r)
            if self.pres.blank:
                p.fillRect(r, QColor(0, 0, 0, 150))
                p.setPen(QColor(255, 255, 255))
                p.drawText(r, Qt.AlignmentFlag.AlignCenter,
                           "（発表画面は黒画面）" if self.pres.blank == "black" else "（発表画面は白画面）")


class PresenterView(QWidget):
    """発表者ビュー: 手元の画面に今のページ・次のページ・経過時間・時刻を出す。"""

    def __init__(self, pres: PresentationWindow, screen=None):
        super().__init__(None, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("発表者ビュー")
        self.pres = pres
        self.setStyleSheet("PresenterView { background: #18181c; } QLabel { color: #e8e8ec; }"
                           " QPushButton { padding: 8px 16px; font-size: 12pt; }")
        self.cur = _PagePreview(pres, 0)
        self.nxt = _PagePreview(pres, 1)
        self.timer = QLabel()
        self.clock = QLabel()
        self.page_label = QLabel()
        self.page_label.setWordWrap(True)
        for lab, size in ((self.timer, 40), (self.clock, 18), (self.page_label, 18)):
            f = lab.font()
            f.setPointSize(size)
            f.setBold(lab is self.timer)
            lab.setFont(f)
        cap_next = QLabel("次のページ")
        b_prev = QPushButton("◀ 前へ")
        b_prev.clicked.connect(lambda: pres.go(pres.page - 1))
        b_next = QPushButton("次へ ▶")
        b_next.clicked.connect(lambda: pres.go(pres.page + 1))
        b_black = QPushButton("黒画面")
        b_black.clicked.connect(lambda: pres.set_blank("black"))
        b_reset = QPushButton("タイマーを 0 に")
        b_reset.clicked.connect(pres.reset_timer)
        b_end = QPushButton("終了")
        b_end.clicked.connect(pres.close)
        for b in (b_prev, b_next, b_black, b_reset, b_end):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        side = QVBoxLayout()
        side.addWidget(self.timer)
        side.addWidget(self.clock)
        side.addWidget(self.page_label)
        side.addSpacing(12)
        side.addWidget(cap_next)
        side.addWidget(self.nxt, 1)
        btns = QHBoxLayout()
        for b in (b_prev, b_next, b_black, b_reset):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(b_end)
        main = QVBoxLayout()
        main.addWidget(self.cur, 1)
        main.addLayout(btns)
        body = QHBoxLayout(self)
        body.addLayout(main, 3)
        body.addLayout(side, 2)
        pres.pageChanged.connect(lambda _i: self.refresh())
        pres.stateChanged.connect(self.refresh)
        pres.destroyed.connect(self.close)
        pres.finished.connect(lambda _p: self.close())
        if screen is not None:
            self.setScreen(screen)
            self.setGeometry(screen.availableGeometry())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.refresh()

    def refresh(self):
        p = self.pres
        self.timer.setText(fmt_time(p.elapsed()))
        self.clock.setText("現在 " + time.strftime("%H:%M"))
        extra = ""
        if p.auto_sec:
            extra = f"　自動送り {p.auto_sec} 秒" + ("（停止中）" if p.auto_paused else "")
        self.page_label.setText(f"{p.page + 1} / {p.doc.page_count} ページ{extra}")
        self.cur.update()
        self.nxt.update()

    def keyPressEvent(self, e):
        if not self.pres.handle_key(e):
            super().keyPressEvent(e)
        self.refresh()
