"""「PDF を新規作成」: 白紙の用紙サイズ・向き・枚数を決めるダイアログ。"""
from __future__ import annotations

from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
                               QRadioButton, QSpinBox, QVBoxLayout)

from . import APP_NAME
from .document import PAPER_SIZES


class NewPdfDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — PDF を新規作成")
        self.size_box = QComboBox()
        self.size_box.addItems(list(PAPER_SIZES))
        self.size_box.setCurrentText("A4")
        self.portrait = QRadioButton("縦向き")
        self.landscape = QRadioButton("横向き")
        self.portrait.setChecked(True)
        orient = QHBoxLayout()
        orient.addWidget(self.portrait)
        orient.addWidget(self.landscape)
        orient.addStretch(1)
        self.count = QSpinBox()
        self.count.setRange(1, 500)
        self.count.setValue(1)
        self.count.setSuffix(" 枚")
        form = QFormLayout()
        form.addRow("用紙の大きさ", self.size_box)
        form.addRow("向き", orient)
        form.addRow("ページ数", self.count)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("作成")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(bb)

    def values(self) -> tuple[tuple[float, float], int]:
        """((幅, 高さ) pt, 枚数)"""
        w, h = PAPER_SIZES[self.size_box.currentText()]
        if self.landscape.isChecked():
            w, h = h, w
        return (w, h), self.count.value()
