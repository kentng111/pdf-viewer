"""設定画面。"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QRadioButton, QSpinBox, QTabWidget,
                               QVBoxLayout, QWidget)

from . import APP_NAME, file_assoc, theme
from .settings import Settings


def _radio_row(options: list[tuple[str, str]], current: str):
    row = QHBoxLayout()
    group = QButtonGroup()
    for i, (value, label) in enumerate(options):
        rb = QRadioButton(label)
        rb.setProperty("value", value)
        rb.setChecked(value == current)
        group.addButton(rb, i)
        row.addWidget(rb)
    row.addStretch(1)
    return row, group


def _value(group: QButtonGroup) -> str:
    b = group.checkedButton()
    return b.property("value") if b else ""


class SettingsDialog(QDialog):
    applied = Signal()      # 「適用」を押した（設定を保存したので、画面に反映してほしい）

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("設定")
        self.setMinimumWidth(520)

        # ---- 外観
        look = QGroupBox("外観")
        form = QFormLayout(look)
        row, self.g_theme = _radio_row(
            [("system", "Windows に合わせる"), ("light", "ライト"), ("dark", "ダーク")],
            settings.get("theme"))
        form.addRow("テーマ", row)
        # テーマ色（選択・強調・ウィンドウ上部の色。アプリのアイコンの色は変わらない）
        self.accent = QColor(settings.get("accent_color"))
        if not self.accent.isValid():
            self.accent = QColor(theme.DEFAULT_ACCENT)
        arow = QHBoxLayout()
        self.accent_buttons = []
        for name, hexv in theme.ACCENT_PRESETS:
            b = QPushButton()
            b.setFixedSize(26, 26)
            b.setToolTip(name)
            b.clicked.connect(lambda _=False, h=hexv: self._set_accent(h))
            arow.addWidget(b)
            self.accent_buttons.append((b, hexv))
        self.b_accent_other = QPushButton("好きな色...")
        self.b_accent_other.clicked.connect(self._pick_accent)
        arow.addWidget(self.b_accent_other)
        self.accent_label = QLabel()
        arow.addWidget(self.accent_label)
        arow.addStretch(1)
        form.addRow("テーマ色", arow)
        self._set_accent(self.accent)
        row, self.g_tb = _radio_row(
            [("icon", "アイコンのみ"), ("icon_text", "アイコンとテキスト")],
            settings.get("toolbar_style"))
        form.addRow("ボタンの表示", row)
        row, self.g_size = _radio_row([("small", "小"), ("medium", "中"), ("large", "大")],
                                      settings.get("icon_size"))
        form.addRow("アイコンの大きさ", row)
        row, self.g_font = _radio_row([("small", "小"), ("medium", "中"), ("large", "大")],
                                      settings.get("ui_font_size"))
        form.addRow("メニュー・ツールバーの文字", row)

        # ---- 表示
        view = QGroupBox("ファイルを開いたとき")
        form2 = QFormLayout(view)
        self.zoom = QComboBox()
        for value, label in (("fit_width", "幅に合わせる"), ("fit_page", "ページ全体"), ("fit_content", "余白を除いて幅に合わせる"), ("actual", "実寸 (100%)")):
            self.zoom.addItem(label, value)
        self.zoom.setCurrentIndex(max(0, self.zoom.findData(settings.get("default_zoom"))))
        form2.addRow("既定の表示倍率", self.zoom)
        self.restore = QCheckBox("前回最後に見たページと倍率で開く")
        self.restore.setChecked(bool(settings.get("restore_last_page")))
        form2.addRow("", self.restore)
        self.auto_reload = QCheckBox("ファイルが外部で更新されたら自動で読み直す")
        self.auto_reload.setChecked(bool(settings.get("auto_reload")))
        form2.addRow("", self.auto_reload)
        self.restore_session = QCheckBox("前回開いていたタブを起動時に開く")
        self.restore_session.setChecked(bool(settings.get("restore_session")))
        form2.addRow("", self.restore_session)
        self.recent_max = QSpinBox()
        self.recent_max.setRange(5, 50)
        self.recent_max.setValue(int(settings.get("recent_max")))
        form2.addRow("最近使ったファイルの件数", self.recent_max)
        self.autosave = QSpinBox()
        self.autosave.setRange(10, 3600)
        self.autosave.setSuffix(" 秒ごと")
        self.autosave.setValue(int(settings.get("autosave_sec")))
        form2.addRow("自動保存（復旧用）の間隔", self.autosave)
        self.backup = QCheckBox("上書き保存の前に、元のファイルを .bak として残す")
        self.backup.setChecked(bool(settings.get("make_backup")))
        form2.addRow("", self.backup)
        lay0 = settings.get("layout") or {}
        self.l_facing = QCheckBox("見開きで並べる")
        self.l_cont = QCheckBox("続けてスクロールする")
        self.l_cover = QCheckBox("見開きのとき表紙を単独にする")
        self.l_rtl = QCheckBox("右綴じ（右から左へ読む）")
        for cb, k, d in ((self.l_facing, "facing", False), (self.l_cont, "continuous", True),
                         (self.l_cover, "cover", True), (self.l_rtl, "rtl", False)):
            cb.setChecked(bool(lay0.get(k, d)))
            form2.addRow("既定のページの並べ方" if cb is self.l_facing else "", cb)
        note = QLabel("並べ方は、開いたことのあるファイルでは前回の状態が優先されます。")
        note.setStyleSheet("color: palette(placeholder-text);")
        form2.addRow("", note)

        # ---- 注釈
        annot = QGroupBox("注釈")
        form3 = QFormLayout(annot)
        self.author = QLineEdit(settings.get("annot_author") or "")
        self.author.setPlaceholderText("空なら Windows のユーザー名")
        form3.addRow("作成者名", self.author)

        # ---- 操作の設定を開く
        more = QGroupBox("ほかの設定")
        hv = QHBoxLayout(more)
        for text, name in (("プレゼンテーションの設定...", "present_settings_dialog"),
                           ("ショートカットのカスタマイズ...", "customize_shortcuts"),
                           ("ツールバーのカスタマイズ...", "customize_toolbar")):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, n=name: self._open_other(n))
            hv.addWidget(b)
        hv.addStretch(1)

        # ---- 関連付け
        assoc = QGroupBox("Windows との連携")
        v = QVBoxLayout(assoc)
        self.assoc_state = QLabel()
        v.addWidget(self.assoc_state)
        btns = QHBoxLayout()
        self.b_reg = QPushButton("「プログラムから開く」に登録")
        self.b_unreg = QPushButton("登録を解除")
        self.b_default = QPushButton("既定のアプリの設定を開く...")
        self.b_reg.clicked.connect(self._register)
        self.b_unreg.clicked.connect(self._unregister)
        self.b_default.clicked.connect(file_assoc.open_default_apps_settings)
        for b in (self.b_reg, self.b_unreg, self.b_default):
            btns.addWidget(b)
        btns.addStretch(1)
        v.addLayout(btns)
        note = QLabel("登録すると PDF の右クリック →「プログラムから開く」に表示されます。"
                      "PDF をダブルクリックで開く既定のアプリにするには、Windows の設定で選んでください。"
                      "あわせて、エクスプローラーの「大アイコン」などの表示で、PDF の1ページ目の絵と右下にページ数を表示します"
                      "（既定のアプリにしたとき）。変更されるのはこのユーザーの設定だけです。")
        note.setWordWrap(True)
        note.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(note)
        # スタートメニュー・デスクトップ
        self.lnk_state = QLabel()
        v.addWidget(self.lnk_state)
        lbtns = QHBoxLayout()
        self.b_start = QPushButton("スタートメニューに追加")
        self.b_desk = QPushButton("デスクトップに追加")
        self.b_lnk_rm = QPushButton("ショートカットを削除")
        self.b_start.clicked.connect(lambda: self._shortcut("start"))
        self.b_desk.clicked.connect(lambda: self._shortcut("desktop"))
        self.b_lnk_rm.clicked.connect(self._remove_shortcuts)
        for b in (self.b_start, self.b_desk, self.b_lnk_rm):
            lbtns.addWidget(b)
        lbtns.addStretch(1)
        v.addLayout(lbtns)
        note2 = QLabel("タスクバーに置くには、スタートメニューの項目（または起動中のタスクバーのアイコン）を右クリックして"
                       "「タスクバーにピン留めする」を選んでください（Windows の仕様で、アプリからはピン留めできません）。")
        note2.setWordWrap(True)
        note2.setStyleSheet("color: palette(placeholder-text);")
        v.addWidget(note2)
        self._update_assoc()

        SB = QDialogButtonBox.StandardButton
        box = QDialogButtonBox(SB.Ok | SB.Cancel | SB.Apply)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        self.b_apply = box.button(SB.Apply)
        self.b_apply.setText("適用")
        self.b_apply.clicked.connect(self._apply_now)

        self.tabs = QTabWidget()
        for title, widgets in (("全般", (view,)), ("表示", (look,)), ("注釈", (annot,)),
                               ("Windows との連携", (assoc,)), ("ほかの設定", (more,))):
            page = QWidget()
            pl = QVBoxLayout(page)
            for w in widgets:
                pl.addWidget(w)
            pl.addStretch(1)
            self.tabs.addTab(page, title)
        lay = QVBoxLayout(self)
        lay.addWidget(self.tabs)
        lay.addWidget(box)

    def _apply_now(self) -> None:
        """ウィンドウを開いたまま、今の設定を保存して画面に反映する。"""
        self.apply()
        self.applied.emit()

    def _set_accent(self, value) -> None:
        c = QColor(value)
        if not c.isValid():
            return
        self.accent = c
        for b, hexv in self.accent_buttons:
            on = QColor(hexv).name() == c.name()
            b.setStyleSheet(f"QPushButton {{ background: {hexv}; border-radius: 13px; "
                            f"border: {'3px solid palette(text)' if on else '1px solid #888'}; }}")
        self.accent_label.setText(f"現在: {c.name()}")

    def _pick_accent(self) -> None:
        c = QColorDialog.getColor(self.accent, self, "テーマ色")
        if c.isValid():
            self._set_accent(c)

    def _open_other(self, name: str):
        """プレゼン・ショートカット・ツールバーの設定を、主ウィンドウの機能で開く。"""
        win = self.parent()
        if win is not None and hasattr(win, name):
            getattr(win, name)()

    def _update_assoc(self):
        reg = file_assoc.is_registered()
        text = "状態: 登録済み" if reg else "状態: 未登録"
        if file_assoc.thumbnail_dll():
            text += ("　／　エクスプローラーの表紙表示: "
                     + ("登録済み" if file_assoc.thumbnail_registered() else "未登録（「登録し直す」で有効になります）"))
        self.assoc_state.setText(text)
        self.b_reg.setText("登録し直す" if reg else "「プログラムから開く」に登録")
        self.b_unreg.setEnabled(reg)
        self._update_shortcuts()

    def _update_shortcuts(self):
        st, dk = file_assoc.has_shortcut("start"), file_assoc.has_shortcut("desktop")
        parts = [n for n, on in (("スタートメニュー", st), ("デスクトップ", dk)) if on]
        self.lnk_state.setText("ショートカット: " + ("、".join(parts) + " にあり" if parts else "なし"))
        self.b_start.setText("スタートメニューの項目を作り直す" if st else "スタートメニューに追加")
        self.b_desk.setText("デスクトップの項目を作り直す" if dk else "デスクトップに追加")
        self.b_lnk_rm.setEnabled(st or dk)

    def _shortcut(self, where: str):
        try:
            path = file_assoc.create_shortcut(where)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"ショートカットを作れませんでした。\n{e}")
        else:
            QMessageBox.information(self, APP_NAME, f"作成しました:\n{path}")
        self._update_shortcuts()

    def _remove_shortcuts(self):
        for where in ("start", "desktop"):
            try:
                file_assoc.remove_shortcut(where)
            except OSError as e:
                QMessageBox.warning(self, APP_NAME, f"削除できませんでした。\n{e}")
        self._update_shortcuts()

    def _register(self):
        try:
            file_assoc.register()
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"登録できませんでした。\n{e}")
        self._update_assoc()

    def _unregister(self):
        try:
            file_assoc.unregister()
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"解除できませんでした。\n{e}")
        self._update_assoc()

    def apply(self) -> None:
        s = self.settings
        s.set("theme", _value(self.g_theme))
        s.set("accent_color", self.accent.name())
        s.set("toolbar_style", _value(self.g_tb))
        s.set("icon_size", _value(self.g_size))
        s.set("ui_font_size", _value(self.g_font))
        s.set("default_zoom", self.zoom.currentData())
        s.set("restore_last_page", self.restore.isChecked())
        s.set("auto_reload", self.auto_reload.isChecked())
        s.set("restore_session", self.restore_session.isChecked())
        s.set("autosave_sec", self.autosave.value())
        s.set("make_backup", self.backup.isChecked())
        s.set("annot_author", self.author.text().strip())
        s.set("layout", {"facing": self.l_facing.isChecked(), "continuous": self.l_cont.isChecked(),
                         "cover": self.l_cover.isChecked(), "rtl": self.l_rtl.isChecked()})
        s.set("recent_max", self.recent_max.value())
        s.data["recent_files"] = s.recent_files()[: self.recent_max.value()]
        s.save()
