"""注釈ツールウィンドウの「テキストボックス」の設定: フォント・文字サイズ・位置（上下左右）・
ボックスの背景色・縁取り・文字の背景色。値が変わると changed({項目名: 値}) を出す（項目名は AnnotSpec と同じ）。"""
from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QColorDialog, QComboBox, QGridLayout, QMenu,
                               QToolButton, QWidget)

from . import annot_text
from .annot_panel import swatch

SIZES = (6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 60, 72)
# 背景・縁取りの色の候補（なし は別に先頭へ）
BG_SWATCHES = [("白", (1.0, 1.0, 1.0)), ("黄", (1.0, 0.95, 0.45)), ("水色", (0.75, 0.9, 1.0)),
               ("ピンク", (1.0, 0.8, 0.88)), ("薄緑", (0.8, 0.95, 0.78)), ("灰色", (0.85, 0.85, 0.85)),
               ("黒", (0.0, 0.0, 0.0)), ("赤", (0.9, 0.1, 0.1)), ("青", (0.1, 0.3, 0.9))]
COLOR_ITEMS = {"fill": ("ボックスの背景", "テキストボックス全体の背景色"),
               "halo": ("縁取り", "文字1つ1つのまわりに付ける色（地図の地名のような見た目）"),
               "text_bg": ("文字の背景", "文字が書いてある行だけに付ける背景色（マーカーのような見た目）")}


def select_nearest(box: QComboBox, value: float) -> None:
    """数の一覧（太さ・大きさなど）で、value にいちばん近い項目を選ぶ（並び順によらない）。
    数の一覧は大きい順に並べる: Qt のプルダウンは上へ回す・↑キーで一覧の1つ上へ動くので、
    上 = 大きく、下 = 小さく なる。"""
    if box.count():
        box.setCurrentIndex(min(range(box.count()), key=lambda i: abs(float(box.itemData(i)) - float(value))))


def none_icon(size: int = 18) -> QIcon:
    """「なし」の見本（白地に赤い斜線）。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(120, 120, 120), 1))
    p.setBrush(QColor(255, 255, 255))
    p.drawRect(QRectF(1.5, 1.5, size - 3, size - 3))
    p.setPen(QPen(QColor(220, 40, 40), 1.6))
    p.drawLine(QPointF(3, size - 3), QPointF(size - 3, 3))
    p.end()
    return QIcon(pm)


def align_icon(h: int, v: int, size: int = 18) -> QIcon:
    """枠の中のどこに文字を合わせるかの絵（3本の線を、左右 h・上下 v に寄せる）。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(130, 130, 130), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRect(QRectF(1.5, 1.5, size - 3, size - 3))
    p.setPen(QPen(QColor(40, 110, 230), 1.6))
    inner = size - 8
    widths = (inner, inner * 0.6, inner * 0.8)
    top = {0: 4.5, 1: size / 2 - 3, 2: size - 10.5}[v]
    for k, w in enumerate(widths):
        x0 = {0: 4.0, 1: (size - w) / 2, 2: size - 4 - w}[h]
        y = top + k * 3
        p.drawLine(QPointF(x0, y), QPointF(x0 + w, y))
    p.end()
    return QIcon(pm)


def japanese_first(names: list[str]) -> list[str]:
    """日本語が書けるフォントを先に並べる（既定のフォントは一番上）。"""
    try:
        ja = set(QFontDatabase.families(QFontDatabase.WritingSystem.Japanese))
    except Exception:
        ja = set()

    def is_ja(n):
        return any(n == f or n.startswith(f + " ") for f in ja)
    jp = sorted(n for n in names if is_ja(n))
    other = sorted(n for n in names if not is_ja(n))
    if annot_text.DEFAULT_FONT in jp:
        jp.remove(annot_text.DEFAULT_FONT)
    return [annot_text.DEFAULT_FONT] + jp, other


class TextStyleControls(QObject):
    changed = Signal(dict)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._busy = False
        self.colors: dict = {"fill": None, "halo": None, "text_bg": None}
        # フォント
        self.font_box = QComboBox(parent)
        self.font_box.setToolTip("テキストボックスのフォント（既定は Noto Sans JP）")
        self.font_box.setMaxVisibleItems(20)
        self.font_box.setMinimumContentsLength(10)
        self.font_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        jp, other = japanese_first(list(annot_text.font_files()))
        for n in jp:
            label = n + ("（既定）" if n == annot_text.DEFAULT_FONT else "")
            self.font_box.addItem(label, n)
        if other:
            self.font_box.insertSeparator(self.font_box.count())
            for n in other:
                self.font_box.addItem(n, n)
        self.font_box.activated.connect(lambda _i: self._emit(font=self.font_box.currentData() or ""))
        # 文字サイズ（一覧から選ぶか、数字を入れる）
        self.size_box = QComboBox(parent)
        self.size_box.setEditable(True)
        self.size_box.setToolTip("文字の大きさ（pt）。一覧にない大きさは数字を入れて Enter")
        for sz in reversed(SIZES):      # 大きい順（上へ回す・↑ で大きく）
            self.size_box.addItem(f"{sz}", float(sz))
        self.size_box.setMinimumContentsLength(3)
        self.size_box.activated.connect(lambda _i: self._size_entered())
        self.size_box.lineEdit().editingFinished.connect(self._size_entered)
        # 位置（上下・左右の 9 通り）
        self.align_widget = QWidget(parent)
        grid = QGridLayout(self.align_widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(1)
        self.align_group = QButtonGroup(self)
        self.align_group.setExclusive(True)
        hn, vn = annot_text.ALIGN_NAMES, annot_text.VALIGN_NAMES
        for v in range(3):
            for h in range(3):
                b = QToolButton(self.align_widget)
                b.setCheckable(True)
                b.setAutoRaise(True)
                b.setIcon(align_icon(h, v))
                b.setIconSize(QSize(16, 16))
                b.setToolTip(f"文字を枠の {vn[v]}・{hn[h]} に合わせる")
                grid.addWidget(b, v, h)
                self.align_group.addButton(b, v * 3 + h)
        self.align_group.idClicked.connect(lambda n: self._emit(align=n % 3, valign=n // 3))
        # 色（なし / 候補 / その他）
        self.color_buttons = {}
        for key, (label, tip) in COLOR_ITEMS.items():
            b = QToolButton(parent)
            b.setToolTip(tip)
            b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            m = QMenu(parent)
            m.addAction(none_icon(16), "なし", lambda k=key: self._set_color(k, None))
            for name, rgb in BG_SWATCHES:
                m.addAction(swatch(rgb, 16), name, lambda k=key, c=rgb: self._set_color(k, c))
            m.addSeparator()
            m.addAction("その他の色...", lambda k=key, lab=label: self._pick_color(k, lab))
            b.setMenu(m)
            b.setIcon(none_icon())
            self.color_buttons[key] = b

    # ---- 値を出す
    def _emit(self, **changes):
        if not self._busy:
            self.changed.emit(changes)

    def _size_entered(self):
        try:
            v = float(self.size_box.currentText().replace("pt", "").strip())
        except ValueError:
            return
        v = max(2.0, min(400.0, v))
        if abs(v - getattr(self, "_size", 0)) > 1e-6:
            self._size = v
            self._emit(fontsize=v)

    def _set_color(self, key, rgb):
        self.colors[key] = tuple(rgb) if rgb else None
        self.color_buttons[key].setIcon(swatch(rgb, 18) if rgb else none_icon())
        self._emit(**{key: self.colors[key]})

    def _pick_color(self, key, label):
        cur = self.colors.get(key) or (1.0, 1.0, 1.0)
        c = QColorDialog.getColor(QColor.fromRgbF(*cur[:3]), self.parent(), label)
        if c.isValid():
            self._set_color(key, (c.redF(), c.greenF(), c.blueF()))

    # ---- 表示を値に合わせる（シグナルは出さない）
    def set_values(self, st: dict) -> None:
        self._busy = True
        try:
            name = annot_text.font_name(st.get("font") or "") or annot_text.DEFAULT_FONT
            k = self.font_box.findData(st.get("font") or annot_text.DEFAULT_FONT)
            if k < 0:
                k = self.font_box.findData(name)
            self.font_box.setCurrentIndex(max(0, k))
            self._size = float(st.get("fontsize") or 12)
            select_nearest(self.size_box, self._size)     # 回したときに近い大きさから動くように
            self.size_box.setEditText(f"{self._size:g}")
            b = self.align_group.button(int(st.get("valign") or 0) * 3 + int(st.get("align") or 0))
            if b is not None:
                b.setChecked(True)
            for key, btn in self.color_buttons.items():
                rgb = st.get(key)
                self.colors[key] = tuple(rgb) if rgb else None
                btn.setIcon(swatch(tuple(rgb), 18) if rgb else none_icon())
        finally:
            self._busy = False
