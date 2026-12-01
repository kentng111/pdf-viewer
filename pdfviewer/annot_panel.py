"""注釈パネル（サイドバーの「注釈」タブ）と注釈の編集ダイアログ。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QPlainTextEdit,
                               QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from .annots import DASH_STYLES, LINE_ENDS
from .document import PdfDocument
from .theme import icon

ROLE = Qt.ItemDataRole.UserRole


def swatch(rgb, size: int = 14) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if rgb:
        p.setBrush(QColor.fromRgbF(*rgb[:3]))
    p.setPen(QColor(120, 120, 120))
    p.drawRoundedRect(1, 1, size - 2, size - 2, 3, 3)
    p.end()
    return QIcon(pm)


class AnnotPanel(QWidget):
    activated = Signal(object, int)      # (キー, ページ): 一覧で選んだ
    editRequested = Signal(object)
    deleteRequested = Signal(object)
    visibilityChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc: PdfDocument | None = None
        self.show_box = QCheckBox("注釈を表示")
        self.show_box.setChecked(True)
        self.show_box.toggled.connect(self.visibilityChanged)
        self.count = QLabel()
        self.count.setStyleSheet("color: palette(placeholder-text);")
        b_edit = QToolButton()
        b_edit.setText("編集")
        b_edit.setToolTip("選んだ注釈を編集（ダブルクリックでも可）")
        b_edit.clicked.connect(lambda: self._emit(self.editRequested))
        b_del = QToolButton()
        b_del.setIcon(icon("EditDelete"))
        b_del.setToolTip("選んだ注釈を削除 (Delete)")
        b_del.clicked.connect(lambda: self._emit(self.deleteRequested))
        top = QHBoxLayout()
        top.addWidget(self.show_box)
        top.addStretch(1)
        top.addWidget(b_edit)
        top.addWidget(b_del)
        self.list = QListWidget()
        self.list.setIconSize(QSize(14, 14))
        self.list.setWordWrap(True)
        self.list.itemClicked.connect(lambda it: self._activate(it))
        self.list.itemActivated.connect(lambda it: self.editRequested.emit(it.data(ROLE)[0]))
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._menu)
        sc = QShortcut(QKeySequence("Delete"), self.list, lambda: self._emit(self.deleteRequested))
        sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.count)

    def set_document(self, doc):
        self.doc = doc
        self.refresh()

    def refresh(self, select_key=None):
        cur = select_key or self.current_key()
        self.list.blockSignals(True)
        self.list.clear()
        items = self.doc.all_annots() if self.doc else []
        for a in items:
            text = f"{a['page'] + 1} ページ  {a['label']}"
            if a["content"]:
                c = " ".join(a["content"].split())
                text += "\n" + (c[:60] + "…" if len(c) > 60 else c)
            it = QListWidgetItem(swatch(a["color"]), text)
            it.setData(ROLE, (a["key"], a["page"]))
            tip = a["label"] + (f"（{a['author']}）" if a["author"] else "")
            it.setToolTip(tip)
            self.list.addItem(it)
            if a["key"] == cur:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        self.count.setText(f"{len(items)} 件" if items else "注釈はありません。注釈ツールで追加できます")

    def current_key(self):
        it = self.list.currentItem()
        return it.data(ROLE)[0] if it else None

    def select_key(self, key):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(ROLE)[0] == key:
                self.list.blockSignals(True)
                self.list.setCurrentItem(it)
                self.list.blockSignals(False)
                self.list.scrollToItem(it)
                return
        self.list.clearSelection()

    def _activate(self, it):
        key, page = it.data(ROLE)
        self.activated.emit(key, page)

    def _emit(self, signal):
        key = self.current_key()
        if key is not None:
            signal.emit(key)

    def _menu(self, pos):
        it = self.list.itemAt(pos)
        if not it:
            return
        self.list.setCurrentItem(it)
        m = QMenu(self)
        m.addAction("編集...", lambda: self._emit(self.editRequested))
        m.addAction("削除", lambda: self._emit(self.deleteRequested))
        m.exec(self.list.viewport().mapToGlobal(pos))


class AnnotEditDialog(QDialog):
    """注釈の内容・色・太さ・不透明度を変える。"""

    def __init__(self, info: dict, width: float | None, opacity: float, parent=None, dash=None, head=None):
        super().__init__(parent)
        self.setWindowTitle(f"{info['label']} を編集")
        self.setMinimumWidth(420)
        kind = info["kind"]
        self.color = info["color"] or (1, 0, 0)
        self.text = QPlainTextEdit(info["content"] or "")
        self.text.setPlaceholderText("内容（付箋・テキストボックスの文字、その他の注釈ではコメント）")
        self.text.setMinimumHeight(100)
        self.b_color = QPushButton("  色を選ぶ...")
        self.b_color.setIcon(swatch(self.color, 18))
        self.b_color.clicked.connect(self._pick)
        self.width = QDoubleSpinBox()
        self.width.setRange(0.25, 20)
        self.width.setSingleStep(0.5)
        self.width.setSuffix(" pt")
        self.width.setValue(width if width else 1.5)
        self.opacity = QSpinBox()          # 透明度（0 = 不透明、90 = ほとんど透ける）
        self.opacity.setRange(0, 90)
        self.opacity.setSuffix(" %")
        self.opacity.setValue(int(round((1 - opacity) * 100)))
        self.dash_box = dash_combo(dash or 0) if dash is not None else None
        self.head_spin = None
        if head is not None:
            self.head_spin = QSpinBox()
            self.head_spin.setRange(20, 500)
            self.head_spin.setSingleStep(10)
            self.head_spin.setSuffix(" %")
            self.head_spin.setToolTip("矢印・線の端の形の大きさ（100% が標準）")
            self.head_spin.setValue(int(round(head * 100)))
        form = QFormLayout()
        if kind in ("measure", "measure_area"):
            self.text.setPlainText(info["content"] or "")
            self.text.setReadOnly(True)
            self.text.setToolTip("結果は点と縮尺から自動で決まります（点をドラッグすると変わります）")
        form.addRow("内容", self.text)
        form.addRow("色", self.b_color)
        if kind in ("rect", "circle", "line", "arrow", "ink", "measure", "measure_area"):
            form.addRow("線の太さ", self.width)
        if self.dash_box is not None:
            form.addRow("線の種類", self.dash_box)
        self.le_start = self.le_end = None
        if kind in ("line", "arrow"):
            le = info.get("le") or (0, 0)
            self.le_start, self.le_end = line_end_combo(le[0]), line_end_combo(le[1])
            form.addRow("始点の形", self.le_start)
            form.addRow("終点の形", self.le_end)
            if self.head_spin is not None:
                form.addRow("端の形の大きさ", self.head_spin)
        form.addRow("透明度", self.opacity)
        if kind == "stamp":
            self.b_color.setEnabled(False)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(box)
        self.kind = kind

    def _pick(self):
        c = QColorDialog.getColor(QColor.fromRgbF(*self.color[:3]), self, "注釈の色")
        if c.isValid():
            self.color = (c.redF(), c.greenF(), c.blueF())
            self.b_color.setIcon(swatch(self.color, 18))

    def values(self) -> dict:
        return {"text": self.text.toPlainText(), "color": self.color,
                "width": self.width.value() if self.kind in ("rect", "circle", "line", "arrow", "ink", "measure", "measure_area") else None,
                "opacity": 1 - self.opacity.value() / 100,
                "dash": self.dash_box.currentData() if self.dash_box is not None else None,
                "head": self.head_spin.value() / 100 if self.head_spin is not None else None,
                "le": (self.le_start.currentData(), self.le_end.currentData()) if self.le_start else None}


def dash_icon(index: int, size: int = 20) -> QIcon:
    """線の種類の小さな絵。"""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPen
    pm = QPixmap(size * 3, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    pen = QPen(QColor(60, 60, 60), 2.0)
    pen.setCapStyle(Qt.PenCapStyle.FlatCap)
    d = [v for v in DASH_STYLES[index][1]]
    if d:
        pen.setDashPattern([float(v) for v in d])
    p.setPen(pen)
    p.drawLine(QPointF(3, size / 2), QPointF(size * 3 - 3, size / 2))
    p.end()
    return QIcon(pm)


def dash_combo(value: int = 0, compact: bool = False):
    """線の種類を選ぶコンボボックス（絵つき）。"""
    from PySide6.QtWidgets import QComboBox
    box = QComboBox()
    for k, (name, _d) in enumerate(DASH_STYLES):
        box.addItem(dash_icon(k), "" if compact else name, k)
        box.setItemData(box.count() - 1, name, Qt.ItemDataRole.ToolTipRole)
    box.setCurrentIndex(max(0, box.findData(value)))
    return box


def line_end_combo(value: int = 0, compact: bool = False):
    """線の端の形を選ぶコンボボックス（形の絵つき）。compact=True なら絵だけ（名前はツールチップ）。"""
    from PySide6.QtWidgets import QComboBox
    box = QComboBox()
    for v, label in LINE_ENDS:
        box.addItem(line_end_icon(v), "" if compact else label, v)
        box.setItemData(box.count() - 1, label, Qt.ItemDataRole.ToolTipRole)
    box.setCurrentIndex(max(0, box.findData(value)))
    return box


def line_end_icon(v: int, size: int = 20) -> QIcon:
    """線の端の形の小さな絵（右端に形を描く）。"""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPen, QPolygonF
    pm = QPixmap(size * 2, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor(60, 60, 60), 1.6))
    y, x1 = size / 2, size * 2 - 5
    p.drawLine(QPointF(3, y), QPointF(x1, y))
    s = 5
    if v in (4, 5):            # 矢印
        poly = QPolygonF([QPointF(x1 - 2 * s, y - s), QPointF(x1, y), QPointF(x1 - 2 * s, y + s)])
        if v == 5:
            p.setBrush(QColor(60, 60, 60))
            p.drawPolygon(poly)
        else:
            p.drawPolyline(poly)
    elif v in (7, 8):          # 逆矢印
        poly = QPolygonF([QPointF(x1, y - s), QPointF(x1 - 2 * s, y), QPointF(x1, y + s)])
        if v == 8:
            p.setBrush(QColor(60, 60, 60))
            p.drawPolygon(poly)
        else:
            p.drawPolyline(poly)
    elif v == 2:
        p.drawEllipse(QPointF(x1 - s, y), s, s)
    elif v == 1:
        p.drawRect(int(x1 - 2 * s), int(y - s), 2 * s, 2 * s)
    elif v == 3:
        p.drawPolygon(QPolygonF([QPointF(x1 - 2 * s, y), QPointF(x1 - s, y - s), QPointF(x1, y), QPointF(x1 - s, y + s)]))
    elif v == 6:
        p.drawLine(QPointF(x1, y - s), QPointF(x1, y + s))
    elif v == 9:
        p.drawLine(QPointF(x1 - s, y + s), QPointF(x1 + 1, y - s))
    p.end()
    return QIcon(pm)
