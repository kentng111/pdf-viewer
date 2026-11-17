"""フォーム入力パネル（サイドバーの「フォーム」タブ）。

PDF の入力欄を一覧にして、その場で入力できる。ページ上の入力欄をクリックしても、
ここの対応する欄に移る（チェックボックスはクリックで切り替わる）。
入力は Ctrl+Z で元に戻せ、保存するとファイルに書き込まれる。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit,
                               QScrollArea, QToolButton, QVBoxLayout, QWidget,
                               QHBoxLayout)

from .document import PdfDocument
from .theme import icon


class FormPanel(QScrollArea):
    valueChanged = Signal(object, object, str)   # (key, 値, 欄の名前)
    navigate = Signal(int, object)               # (ページ, y)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.doc: PdfDocument | None = None
        self._editors: dict = {}
        self._fields: list[dict] = []
        self.rebuild()

    def set_document(self, doc):
        self.doc = doc
        self.rebuild()

    def has_fields(self) -> bool:
        return bool(self._fields)

    def rebuild(self):
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(8, 8, 8, 8)
        self._editors = {}
        self._fields = self.doc.form_fields() if self.doc else []
        if not self._fields:
            lab = QLabel("このPDFには入力欄がありません")
            lab.setStyleSheet("color: palette(placeholder-text);")
            lay.addWidget(lab)
            lay.addStretch(1)
            self.setWidget(inner)
            return
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        for f in self._fields:
            title = f["label"] or f["name"] or "(名前なし)"
            head = QWidget()
            hl = QHBoxLayout(head)
            hl.setContentsMargins(0, 6, 0, 0)
            name = QLabel(f"<b>{title}</b>  <span style='color:gray'>{f['page'] + 1} ページ</span>")
            go = QToolButton()
            go.setIcon(icon("GoNext"))
            go.setToolTip("この入力欄を表示")
            go.setAutoRaise(True)
            go.clicked.connect(lambda _c=False, f=f: self.navigate.emit(f["page"], f["rect"].y0))
            hl.addWidget(name, 1)
            hl.addWidget(go)
            ed = self._make_editor(f, title)
            ed.setEnabled(not f["readonly"])
            form.addRow(head)
            form.addRow(ed)
            self._editors[f["key"]] = ed
        lay.addLayout(form)
        lay.addStretch(1)
        self.setWidget(inner)

    def _make_editor(self, f: dict, title: str):
        key, kind, value = f["key"], f["type"], f["value"]
        if kind in ("checkbox", "radio"):
            ed = QCheckBox("チェックする" if kind == "checkbox" else "選ぶ")
            ed.setChecked(bool(value))
            ed.toggled.connect(lambda v, k=key, t=title: self.valueChanged.emit(k, bool(v), t))
        elif kind in ("combo", "list"):
            ed = QComboBox()
            ed.addItems([str(c if not isinstance(c, (list, tuple)) else c[-1]) for c in f["choices"]])
            if value is not None:
                ed.setCurrentText(str(value))
            ed.activated.connect(lambda _i, e=ed, k=key, t=title: self.valueChanged.emit(k, e.currentText(), t))
        else:
            ed = QLineEdit(str(value or ""))
            ed.editingFinished.connect(lambda e=ed, k=key, t=title: e.isModified()
                                       and (e.setModified(False), self.valueChanged.emit(k, e.text(), t)))
        return ed

    def refresh_values(self):
        """元に戻す／やり直しの後に、表示中の値を文書に合わせる。"""
        if not self.doc:
            return
        fields = {f["key"]: f for f in self.doc.form_fields()}
        if set(fields) != set(self._editors):
            return self.rebuild()
        for key, ed in self._editors.items():
            v = fields[key]["value"]
            ed.blockSignals(True)
            if isinstance(ed, QCheckBox):
                ed.setChecked(bool(v))
            elif isinstance(ed, QComboBox):
                ed.setCurrentText(str(v or ""))
            elif not ed.hasFocus():
                ed.setText(str(v or ""))
            ed.blockSignals(False)

    def focus_field(self, key) -> bool:
        """ページ上でクリックされた入力欄に対応する欄へ移る。チェックボックスは切り替える。"""
        ed = self._editors.get(key)
        if ed is None:
            return False
        self.ensureWidgetVisible(ed)
        if isinstance(ed, QCheckBox) and ed.isEnabled():
            ed.toggle()
        else:
            ed.setFocus()
            if isinstance(ed, QLineEdit):
                ed.selectAll()
        return True

    def field_at(self, page: int, x: float, y: float):
        for f in self._fields:
            if f["page"] == page and f["rect"].contains((x, y)):
                return f["key"]
        return None
