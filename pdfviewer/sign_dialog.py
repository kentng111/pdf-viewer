"""電子署名のダイアログ（署名して保存・証明書を作る）。"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout)

from . import APP_NAME, sign
from .dialogs import _buttons, _hint


class CreateCertDialog(QDialog):
    """自分用の証明書（自己署名）を作る。"""

    def __init__(self, parent=None, start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("自分用の証明書を作る")
        self.setMinimumWidth(460)
        self.name = QLineEdit()
        self.org = QLineEdit()
        self.email = QLineEdit()
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw2 = QLineEdit()
        self.pw2.setEchoMode(QLineEdit.EchoMode.Password)
        self.path = QLineEdit(os.path.join(start_dir or os.path.expanduser("~"), "my-signature.pfx"))
        browse = QPushButton("場所を選ぶ...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        form = QFormLayout()
        form.addRow("名前（必須）", self.name)
        form.addRow("所属（任意）", self.org)
        form.addRow("メール（任意）", self.email)
        form.addRow("パスワード", self.pw)
        form.addRow("パスワード（確認）", self.pw2)
        form.addRow("保存先", row)
        lay = QVBoxLayout(self)
        lay.addWidget(_hint("署名に使う証明書ファイル（.pfx）を作ります。パスワードは署名のたびに必要です。"
                            "忘れると使えなくなるので控えておいてください。\n"
                            "自分で作った証明書は「自分用」です。Acrobat などでは「署名者を確認できません」と出ますが、"
                            "書き換えの検知には使えます。"))
        lay.addLayout(form)
        lay.addWidget(_buttons(self, "作る"))

    def _browse(self):
        p, _ = QFileDialog.getSaveFileName(self, "証明書の保存先", self.path.text(), "証明書 (*.pfx)")
        if p:
            self.path.setText(p)

    def accept(self):
        try:
            if self.pw.text() != self.pw2.text():
                raise sign.SignError("パスワードが一致しません")
            if len(self.pw.text()) < 6:
                raise sign.SignError("パスワードは 6 文字以上にしてください")
            p = self.path.text().strip()
            if not p:
                raise sign.SignError("保存先を指定してください")
            if os.path.exists(p) and QMessageBox.question(
                    self, APP_NAME, "同じ名前のファイルがあります。上書きしますか？") != QMessageBox.StandardButton.Yes:
                return
            sign.create_self_signed_pfx(p, self.pw.text(), self.name.text(), self.org.text(), self.email.text())
        except (sign.SignError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        super().accept()

    def pfx_path(self) -> str:
        return self.path.text().strip()

    def password(self) -> str:
        return self.pw.text()


class SignDialog(QDialog):
    def __init__(self, parent=None, pfx: str = "", start_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("署名して保存")
        self.setMinimumWidth(500)
        self._dir = start_dir
        self.pfx = QLineEdit(pfx)
        self.pfx.setPlaceholderText("証明書ファイル（.pfx）")
        pick = QPushButton("選ぶ...")
        pick.clicked.connect(self._pick)
        make = QPushButton("新しく作る...")
        make.clicked.connect(self._make)
        row = QHBoxLayout()
        row.addWidget(self.pfx, 1)
        row.addWidget(pick)
        row.addWidget(make)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("例: 内容を確認しました（任意）")
        self.location = QLineEdit()
        self.visible = QCheckBox("最後のページの右下に署名の枠を表示する")
        form = QFormLayout()
        form.addRow("証明書", row)
        form.addRow("パスワード", self.pw)
        form.addRow("理由", self.reason)
        form.addRow("場所", self.location)
        lay = QVBoxLayout(self)
        lay.addWidget(_hint("今の編集内容に署名して、新しい PDF として保存します（開いている文書は変わりません）。"
                            "署名したあとにそのファイルを編集・保存すると、署名は無効になります。\n"
                            "証明書がなければ「新しく作る」で自分用を作れます。認証局から発行された .pfx も同じように選べます。"))
        lay.addLayout(form)
        lay.addWidget(self.visible)
        lay.addWidget(_buttons(self, "署名して保存..."))

    def _pick(self):
        p, _ = QFileDialog.getOpenFileName(self, "証明書を選ぶ", self.pfx.text() or self._dir, "証明書 (*.pfx *.p12)")
        if p:
            self.pfx.setText(p)

    def _make(self):
        dlg = CreateCertDialog(self, self._dir)
        if dlg.exec():
            self.pfx.setText(dlg.pfx_path())
            self.pw.setText(dlg.password())

    def accept(self):
        if not self.pfx.text().strip():
            QMessageBox.information(self, APP_NAME, "証明書を選ぶか、新しく作ってください")
            return
        if not self.pw.text():
            QMessageBox.information(self, APP_NAME, "パスワードを入力してください")
            return
        super().accept()
