"""色タグの画面部品: 色の丸の描画・「ページ」タブ上の絞り込みボタン・色を付ける / 外すメニュー。

色タグのデータは page_tags.py（"#RRGGBB" のタグ）と PdfDocument（toggle_color など）。
色の一覧（基本の5色＋追加した色）はアプリの設定 tag_colors に持ち、すべての文書で共通。
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLayout, QMenu, QSizePolicy, QToolButton, QWidget

from . import page_tags as T

NAMES = {"#E53935": "赤", "#FB8C00": "オレンジ", "#43A047": "緑", "#1E88E5": "青", "#8E24AA": "紫"}


def color_name(c: str) -> str:
    return NAMES.get(c, c)


def draw_dot(p: QPainter, rect: QRect, color: str, filled: bool = True, ring: bool = True):
    """色の丸を1つ描く（白い縁取りで、どんな背景でも見えるように）。"""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    c = QColor(color)
    if ring:
        p.setPen(QPen(QColor(255, 255, 255, 230), 1.5))
    else:
        p.setPen(Qt.PenStyle.NoPen)
    if filled:
        p.setBrush(c)
    else:
        c.setAlpha(70)
        p.setBrush(c)
    p.drawEllipse(rect)
    p.restore()


def draw_dots(p: QPainter, x: int, y: int, colors, d: int, vertical: bool, gap: int = 3) -> None:
    for k, c in enumerate(colors):
        off = k * (d + gap)
        draw_dot(p, QRect(x, y + off, d, d) if vertical else QRect(x + off, y, d, d), c)


def dots_pixmap(colors, d: int = 12, gap: int = 3) -> QPixmap:
    """色の丸を横に並べた絵（詳細表示の列など）。"""
    n = max(1, len(colors))
    pm = QPixmap(n * (d + gap) + 2, d + 2)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    draw_dots(p, 1, 1, colors, d, False, gap)
    p.end()
    return pm


def dot_icon(color: str, checked: bool = False, size: int = 16) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    draw_dot(p, QRect(2, 2, size - 4, size - 4), color, ring=False)
    if checked:          # チェックの印
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.drawLine(5, size // 2, size // 2 - 1, size - 5)
        p.drawLine(size // 2 - 1, size - 5, size - 5, 5)
    p.end()
    return QIcon(pm)


# ---------------------------------------------------------------- 折り返して並べる配置
class FlowLayout(QLayout):
    """幅が足りなければ次の段へ折り返す配置（サイドバーの幅を広げないため）。"""

    def __init__(self, parent=None, spacing: int = 3):
        super().__init__(parent)
        self._items = []
        self._sp = spacing

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = r.x(), r.y(), 0
        for it in self._items:
            sz = it.sizeHint()
            if x + sz.width() > r.right() + 1 and line_h > 0:
                x, y, line_h = r.x(), y + line_h + self._sp, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), sz))
            x += sz.width() + self._sp
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y() + m.bottom()


# ---------------------------------------------------------------- 絞り込みボタン
class ColorFilterBar(QWidget):
    """[すべて] [タグ付き] ●●●●● ＋ 。色は複数選べて、どれかが付いたページを表示（または）。"""
    changed = Signal()
    addRequested = Signal()
    removeRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mode = "all"                 # "all" / "tagged" / "colors"
        self.selected: list[str] = []
        self.colors: list[str] = []
        self._lay = FlowLayout(self)
        self._lay.setContentsMargins(4, 4, 4, 2)
        self.b_all = self._text_button("すべて", "すべてのページを表示")
        self.b_tagged = self._text_button("タグ付き", "色タグが1つでも付いたページだけを表示")
        self.b_all.clicked.connect(lambda: self.set_mode("all"))
        self.b_tagged.clicked.connect(lambda: self.set_mode("tagged"))
        self.b_add = QToolButton(self)
        self.b_add.setText("＋")
        self.b_add.setToolTip("色を追加")
        self.b_add.setAutoRaise(True)
        self.b_add.clicked.connect(self.addRequested)
        self._dot_buttons: dict[str, QToolButton] = {}
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._rebuild()

    def _text_button(self, text, tip):
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setCheckable(True)
        b.setAutoRaise(True)
        return b

    # ---- 状態
    def set_colors(self, colors):
        """並べる色（設定の色＋この文書で使われている色）。"""
        colors = [c for c in dict.fromkeys(T.norm_color(c) for c in colors) if c]
        if colors == self.colors:
            return
        self.colors = colors
        self.selected = [c for c in self.selected if c in colors]
        if self.mode == "colors" and not self.selected:
            self.mode = "all"
        self._rebuild()

    def set_mode(self, mode: str, colors=()):
        self.mode = mode
        self.selected = [T.norm_color(c) for c in colors] if mode == "colors" else []
        self._sync()
        self.changed.emit()

    def toggle(self, color: str):
        if color in self.selected:
            self.selected.remove(color)
        else:
            self.selected.append(color)
        self.mode = "colors" if self.selected else "all"
        self._sync()
        self.changed.emit()

    def visible_rows(self, doc):
        """表示するページ（None なら全部）。"""
        if doc is None or self.mode == "all":
            return None
        return set(doc.pages_with_colors(None if self.mode == "tagged" else self.selected))

    # ---- 見た目
    def _rebuild(self):
        while self._lay.count():
            self._lay.takeAt(0)
        for b in self._dot_buttons.values():
            b.deleteLater()
        self._dot_buttons = {}
        self._lay.addWidget(self.b_all)
        self._lay.addWidget(self.b_tagged)
        for c in self.colors:
            b = QToolButton(self)
            b.setAutoRaise(True)
            b.setIconSize(QSize(16, 16))
            b.setToolTip(f"{color_name(c)} の付いたページを表示（いくつでも選べます。右クリックで一覧から削除）")
            b.clicked.connect(lambda _=False, c=c: self.toggle(c))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, c=c, b=b: self._dot_menu(c, b.mapToGlobal(pos)))
            self._dot_buttons[c] = b
            self._lay.addWidget(b)
        self._lay.addWidget(self.b_add)
        self._sync()
        self.updateGeometry()

    def _sync(self):
        self.b_all.setChecked(self.mode == "all")
        self.b_tagged.setChecked(self.mode == "tagged")
        for c, b in self._dot_buttons.items():
            on = c in self.selected
            b.setCheckable(True)
            b.setChecked(on)
            b.setIcon(dot_icon(c, on))

    def _dot_menu(self, color, gpos):
        m = QMenu(self)
        m.addAction(dot_icon(color), f"{color_name(color)} だけを表示", lambda: self.set_mode("colors", [color]))
        m.addSeparator()
        m.addAction(f"{color_name(color)} を色の一覧から削除（ページの印は残ります）",
                    lambda: self.removeRequested.emit(color))
        m.exec(gpos)


# ---------------------------------------------------------------- 付ける / 外すメニュー
def exec_menu(m: QMenu, pos):
    """メニューを出す（テストでは差し替える。PySide6 は QMenu.exec を差し替えられないため）。"""
    return m.exec(pos)


def fill_color_menu(m: QMenu, colors, page_colors: list[tuple], on_toggle, on_clear) -> None:
    """選んだページの色タグを付け外しするメニュー項目を m に足す（全部に付いている色はチェック付き）。"""
    n = len(page_colors)
    for c in colors:
        have = sum(1 for pc in page_colors if c in pc)
        mark = "  （一部のページ）" if 0 < have < n else ""
        a = m.addAction(dot_icon(c, have == n and n > 0), color_name(c) + mark, lambda c=c: on_toggle(c))
        a.setToolTip("付いていれば外す")
    m.addSeparator()
    a = m.addAction("色タグをすべて外す", on_clear)
    a.setEnabled(any(page_colors))
