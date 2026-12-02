"""スタンプの作成・編集（マイスタンプ）。左に保存したスタンプ、右で細かく設定してプレビュー。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget)

from . import stamps


class StampDialog(QDialog):
    """マイスタンプ（[{"name", ...設定}]）を編集する。exec() 後に stamps_list と selected を読む。"""

    def __init__(self, saved: list[dict], selected: int = 0, parent=None):
        super().__init__(parent)
        self.setWindowTitle("スタンプの作成・編集")
        self.resize(860, 520)
        self.stamps_list = [dict(s) for s in saved] or [dict(stamps.options(), name="承認（日付なし）", date="none")]
        self.selected = max(0, min(selected, len(self.stamps_list) - 1))
        self._loading = False

        self.list = QListWidget()
        self.list.currentRowChanged.connect(self._on_row)
        b_new = QPushButton("新規")
        b_new.clicked.connect(self._new)
        b_dup = QPushButton("複製")
        b_dup.clicked.connect(self._dup)
        b_del = QPushButton("削除")
        b_del.clicked.connect(self._delete)
        self.base = QComboBox()
        self.base.addItem("プリセットから作る...", None)
        for pid, label, _o in stamps.PRESETS:
            self.base.addItem(label, pid)
        self.base.activated.connect(self._from_preset)
        left = QVBoxLayout()
        left.addWidget(QLabel("マイスタンプ"))
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        for b in (b_new, b_dup, b_del):
            row.addWidget(b)
        left.addLayout(row)
        left.addWidget(self.base)

        self.name = QLineEdit()
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(64)
        self.text.setPlaceholderText("スタンプの文字（改行で2行にできます。空なら日付だけ）")
        self.date = QComboBox()
        for k, v in (("none", "入れない"), ("below", "文字の下"), ("above", "文字の上")):
            self.date.addItem(v, k)
        self.date_format = QComboBox()
        for fmt, sample in stamps.DATE_FORMATS:
            self.date_format.addItem(sample, fmt)
        self.shape = QComboBox()
        for k, v in stamps.SHAPES:
            self.shape.addItem(v, k)
        self.border = QSlider(Qt.Orientation.Horizontal)
        self.border.setRange(0, 40)
        self.border_label = QLabel()
        self.size = QSpinBox()
        self.date_size = QSpinBox()
        for sb in (self.size, self.date_size):
            sb.setRange(*stamps.SIZE_RANGE)
            sb.setSingleStep(10)
            sb.setSuffix(" %")
            sb.setToolTip("標準の大きさを 100% として、文字を大きく・小さくします（枠は文字に合わせて変わります）")
        self.double = QCheckBox("二重の枠")
        self.bold = QCheckBox("太字")
        self.fill = QCheckBox("白い背景")
        self.b_color = QPushButton()
        self.b_color.clicked.connect(self._pick_color)
        self._color = "#c81e1e"
        form = QFormLayout()
        form.addRow("名前", self.name)
        form.addRow("文字", self.text)
        row = QHBoxLayout()
        row.addWidget(self.date)
        row.addWidget(self.date_format, 1)
        form.addRow("日付", row)
        row = QHBoxLayout()
        row.addWidget(self.size)
        row.addWidget(QLabel("日付"))
        row.addWidget(self.date_size)
        row.addStretch(1)
        form.addRow("文字の大きさ", row)
        form.addRow("枠の形", self.shape)
        row = QHBoxLayout()
        row.addWidget(self.border, 1)
        row.addWidget(self.border_label)
        form.addRow("枠の太さ", row)
        row = QHBoxLayout()
        for w in (self.double, self.bold, self.fill):
            row.addWidget(w)
        row.addStretch(1)
        form.addRow("", row)
        form.addRow("色", self.b_color)
        self.preview = QLabel()
        self.preview.setMinimumHeight(170)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet("background: white; border: 1px solid #bbb;")
        right = QVBoxLayout()
        right.addLayout(form)
        right.addWidget(QLabel("プレビュー"))
        right.addWidget(self.preview, 1)

        body = QHBoxLayout()
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(260)
        body.addWidget(lw)
        body.addLayout(right, 1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.button(QDialogButtonBox.StandardButton.Ok).setText("保存してこのスタンプを使う")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(body, 1)
        lay.addWidget(box)

        self.name.textEdited.connect(self._changed)
        self.text.textChanged.connect(self._changed)
        for w in (self.date, self.date_format, self.shape):
            w.currentIndexChanged.connect(self._changed)
        self.border.valueChanged.connect(self._changed)
        self.size.valueChanged.connect(self._changed)
        self.date_size.valueChanged.connect(self._changed)
        for w in (self.double, self.bold, self.fill):
            w.toggled.connect(self._changed)
        self._refresh_list()
        self.list.setCurrentRow(self.selected)

    # ---------------------------------------------------------------- 一覧
    def _refresh_list(self):
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.stamps_list:
            png, _r = stamps.make(s)
            pm = QPixmap()
            pm.loadFromData(png)
            it = QListWidgetItem(s.get("name") or "（名前なし）")
            it.setIcon(pm.scaled(64, 32, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            self.list.addItem(it)
        self.list.setCurrentRow(self.selected)
        self.list.blockSignals(False)

    def _on_row(self, row: int):
        if 0 <= row < len(self.stamps_list):
            self.selected = row
            self._load(self.stamps_list[row])

    def _new(self):
        self.stamps_list.append(dict(stamps.options(text="確認"), name="新しいスタンプ"))
        self.selected = len(self.stamps_list) - 1
        self._refresh_list()
        self._load(self.stamps_list[self.selected])

    def _dup(self):
        s = dict(self.stamps_list[self.selected])
        s["name"] = s.get("name", "") + " のコピー"
        self.stamps_list.insert(self.selected + 1, s)
        self.selected += 1
        self._refresh_list()
        self._load(s)

    def _delete(self):
        if len(self.stamps_list) <= 1:
            return
        del self.stamps_list[self.selected]
        self.selected = min(self.selected, len(self.stamps_list) - 1)
        self._refresh_list()
        self._load(self.stamps_list[self.selected])

    def _from_preset(self, i: int):
        pid = self.base.itemData(i)
        self.base.setCurrentIndex(0)
        if not pid:
            return
        o = stamps.preset_options(pid)
        label = [p[1] for p in stamps.PRESETS if p[0] == pid][0]
        self.stamps_list.append(dict(o, name=label))
        self.selected = len(self.stamps_list) - 1
        self._refresh_list()
        self._load(self.stamps_list[self.selected])

    # ---------------------------------------------------------------- 編集
    def _load(self, s: dict):
        self._loading = True
        o = stamps.options(s)
        self.name.setText(s.get("name", ""))
        self.text.setPlainText(o["text"])
        self.date.setCurrentIndex(max(0, self.date.findData(o["date"])))
        self.date_format.setCurrentIndex(max(0, self.date_format.findData(o["date_format"])))
        self.shape.setCurrentIndex(max(0, self.shape.findData(o["shape"])))
        self.border.setValue(int(o["border"]))
        self.size.setValue(int(o.get("size") or 100))
        self.date_size.setValue(int(o.get("date_size") or 100))
        self.double.setChecked(bool(o["double"]))
        self.bold.setChecked(bool(o["bold"]))
        self.fill.setChecked(bool(o["fill"]))
        self._color = o["color"]
        self._loading = False
        self._changed()

    def current(self) -> dict:
        return {"name": self.name.text().strip() or self.text.toPlainText().split("\n")[0] or "日付",
                "text": self.text.toPlainText(), "date": self.date.currentData(),
                "date_format": self.date_format.currentData(), "shape": self.shape.currentData(),
                "border": self.border.value(), "double": self.double.isChecked(),
                "bold": self.bold.isChecked(), "fill": self.fill.isChecked(), "color": self._color,
                "size": self.size.value(), "date_size": self.date_size.value()}

    def _changed(self, *_a):
        if self._loading:
            return
        s = self.current()
        self.stamps_list[self.selected] = s
        self.border_label.setText(f"{s['border']}")
        self.date_format.setEnabled(s["date"] != "none")
        self.date_size.setEnabled(s["date"] != "none")
        self.b_color.setText(f"  {self._color}")
        pm = QPixmap(16, 16)
        pm.fill(QColor(self._color))
        self.b_color.setIcon(pm)
        png, _r = stamps.make(s)
        pix = QPixmap()
        pix.loadFromData(png)
        self.preview.setPixmap(pix.scaled(min(420, self.preview.width() - 20), 150,
                                          Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))
        it = self.list.item(self.selected)
        if it is not None:
            it.setText(s["name"])

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._color), self, "スタンプの色")
        if c.isValid():
            self._color = c.name()
            self._changed()

    def accept(self):
        self._refresh_list()
        super().accept()
