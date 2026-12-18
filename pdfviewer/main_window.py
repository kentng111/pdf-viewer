"""メインウィンドウ: タブ・メニュー・ツールバー・起動画面・設定の反映。"""
from __future__ import annotations

import os
import subprocess

import datetime
import getpass

from PySide6.QtCore import QByteArray, QEvent, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QColorDialog, QComboBox, QFileDialog, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu,
                               QMessageBox, QStackedWidget, QTabBar, QTabWidget, QToolBar,
                               QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from . import APP_NAME, icons, menu_order, recovery, stamps, theme
from .annot_panel import dash_combo, line_end_combo, swatch
from .annot_tools import AnnotToolWindow
from .text_controls import TextStyleControls, select_nearest
from .annots import KIND_LABELS
from .palette import CommandPalette
from .shortcut_dialog import FIXED_KEYS, ShortcutDialog, display_label
from .stamp_dialog import StampDialog
from .dialogs import MergeDialog
from .document import IMAGE_EXTS, EditError, PasswordRequired, PdfDocument, is_image
from .thumbnails import MIME as THUMB_MIME, ThumbnailView
from .document_tab import DocumentTab, ask_password
from .presentation import PresentationWindow, PresenterView
from .print_dialog import PrintDialog
from .properties import PropertiesDialog
from .toolbar import DEFAULT_ITEMS, DEFAULT_STYLES, SEP, ToolbarDialog
from .settings import Settings
from .settings_dialog import SettingsDialog
from .start_page import StartPage
from .collect_tab import CollectTab
from .new_pdf_dialog import NewPdfDialog
from .viewer import PageView

ZOOM_PRESETS = ["幅に合わせる", "余白を除いて幅に合わせる", "ページ全体", "50%", "75%", "100%", "125%",
                "150%", "200%", "300%", "400%"]
REMEMBERED_TOOLS = ("hand", "text", "area")     # 次回の起動でも選んだままにするツール
ZOOM_MODES = {"fit_width": PageView.FIT_WIDTH, "fit_page": PageView.FIT_PAGE, "fit_content": PageView.FIT_CONTENT, "actual": PageView.CUSTOM}
ANNOT_TOOLS = ["highlight", "underline", "strikeout", "note", "freetext", "rect", "circle",
               "line", "arrow", "ink", "stamp"]
# 第12段階: 内容の編集・拡大鏡（名前, 説明）
CONTENT_TOOLS = {
    "redact": ("墨消し", "ドラッグした範囲を墨消しの範囲にする。「墨消しを実行」で中身ごと消える"),
    "whiteout": ("白塗り", "ドラッグした範囲を白で隠す（下の文字や画像は残る）"),
    "erase_white": ("白塗り消去", "ドラッグした範囲の文字・画像・図形を本当に消して白くする（すぐ実行。Ctrl+Z で戻せる）"),
    "put_text": ("文字の書き込み", "ドラッグした範囲に、ページの中身として文字を書き込む"),
    "put_image": ("画像の貼り付け", "ドラッグした範囲に、ページの中身として画像を貼る"),
    "link": ("リンク", "ドラッグしてリンクを作る。既存のリンクをクリックすると変更・削除"),
    "zoom": ("拡大鏡", "ドラッグした範囲を画面いっぱいに拡大。クリックで少し拡大"),
}
# 計測（クリックで点を打って長さ・面積を測る）
MEASURE_TOOLS = {
    "measure": ("長さを測る", "クリックで点を打って長さを測る。ダブルクリックで確定"),
    "measure_area": ("面積を測る", "クリックで点を打って囲んだ面積を測る。最初の点かダブルクリックで確定"),
}
# レーザーポインター（ドラッグした軌跡が少しして消える。PDF には残らない）
LASER_TOOLS = {
    "laser": ("レーザーポインター", "ドラッグすると光の軌跡が出て、少しすると消える（PDF には残らない）"),
}
LASER_SECONDS = (0.5, 1.0, 1.5, 2.0, 3.0, 5.0)      # レーザーポインターの軌跡が消えるまで
LASER_COLORS = [("赤", "#ff2020"), ("オレンジ", "#ff9020"), ("黄", "#ffe020"), ("緑", "#20e040"),
                ("水色", "#20c8ff"), ("青", "#2080ff"), ("ピンク", "#ff40c0")]
ANNOT_DEFAULT_COLORS = {
    "measure": (0.91, 0.35, 0.05), "measure_area": (0.91, 0.35, 0.05),
    "highlight": (1.0, 0.92, 0.23), "underline": (0.1, 0.55, 0.2), "strikeout": (0.85, 0.1, 0.1),
    "note": (1.0, 0.8, 0.0), "freetext": (0.0, 0.0, 0.0), "rect": (0.9, 0.1, 0.1),
    "circle": (0.9, 0.1, 0.1), "line": (0.9, 0.1, 0.1), "arrow": (0.9, 0.1, 0.1),
    "ink": (0.1, 0.3, 0.9), "stamp": (0.8, 0.1, 0.1),
}
# 蛍光ペンのような半透明の色（名前, 色, 不透明度）。選ぶと色と透明度がいっしょに変わる
HIGHLIGHTER_SWATCHES = [("蛍光 黄", (1.0, 0.95, 0.0), 0.4), ("蛍光 ピンク", (1.0, 0.3, 0.7), 0.4),
                        ("蛍光 緑", (0.3, 1.0, 0.3), 0.4), ("蛍光 水色", (0.2, 0.85, 1.0), 0.4),
                        ("蛍光 オレンジ", (1.0, 0.6, 0.1), 0.4)]
HEAD_SIZES = (0.5, 0.75, 1.0, 1.5, 2.0, 3.0)         # 矢印の先の大きさ（標準の何倍か）
TRANSPARENCIES = (0, 20, 40, 60, 80)                 # 透明度（%）
SWATCHES = [("黄", (1.0, 0.92, 0.23)), ("緑", (0.3, 0.8, 0.3)), ("水色", (0.3, 0.8, 1.0)),
            ("ピンク", (1.0, 0.5, 0.75)), ("オレンジ", (1.0, 0.6, 0.1)), ("赤", (0.9, 0.1, 0.1)),
            ("青", (0.1, 0.3, 0.9)), ("黒", (0.0, 0.0, 0.0))]


def _same_file_key(path: str) -> str:
    """同じファイルかを比べるための形（大文字小文字・短い名前・リンクの違いをならす）。"""
    try:
        p = os.path.realpath(path)
    except (OSError, ValueError):
        p = os.path.abspath(path)
    return os.path.normcase(p)


class MainWindow(QMainWindow):
    _update_found = Signal(str)       # 起動時の確認で新しい版が見つかった（別スレッドから）

    def __init__(self, settings: Settings | None = None):
        super().__init__()
        self._update_found.connect(lambda v: self.statusBar().showMessage(
            f"新しいバージョン {v} があります（ヘルプ → 更新を確認）", 20000))
        self.settings = settings or Settings()
        if self.settings.get("tool") not in REMEMBERED_TOOLS:
            self.settings.set("tool", "hand")

        self.tabs = QTabWidget(self)
        self.tabs.setTabBar(DropTabBar(self))      # ページをタブへドラッグできるタブバー
        self.tabs.setObjectName("doc_tabs")
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.tabs.tabCloseRequested.connect(lambda i: self.close_tab(self.tabs.widget(i)))
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self._homes: list[StartPage] = []          # 「+」で開くホームのタブ（と最初の画面）
        self.start = self._make_home()

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self.start)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self._create_actions()
        self._create_menus()
        self._create_toolbar()
        self._create_statusbar()

        self._assign_icons()
        self._capture_default_shortcuts()
        self._apply_shortcuts()
        # メニューバーを隠した全画面中もショートカットが効くよう、ウィンドウにも登録する
        for a in self.findChildren(QAction):
            if a is not self.a_delete and not a.shortcut().isEmpty() and a not in self.actions():
                self.addAction(a)

        self.setAcceptDrops(True)
        self.resize(1200, 900)
        self._restore_window()
        if self.settings.broken:
            QTimer.singleShot(0, lambda: self.statusBar().showMessage(
                "設定ファイルを読めなかったため、初期設定で起動しました（元のファイルは settings.json.bad に残してあります）", 15000))
        self.apply_settings()
        # Windows 側のテーマが変わったとき（「Windows に合わせる」設定時）
        QGuiApplication.styleHints().colorSchemeChanged.connect(
            lambda _: QTimer.singleShot(0, self._on_scheme_changed))
        self._refresh_recent()
        self._update_ui()
        self._autosave_timer = QTimer(self, interval=max(10, int(self.settings.get("autosave_sec"))) * 1000)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start()

    # ================================================================ 構築
    def _act(self, text, slot, shortcut=None, icon=None, icon_text=None, context=None) -> QAction:
        a = QAction(text, self)
        if shortcut is not None:
            seqs = shortcut if isinstance(shortcut, (list, tuple)) else [shortcut]
            a.setShortcuts([QKeySequence(s) for s in seqs])
        if icon:
            a.setIcon(theme.icon(icon))
        if icon_text:
            a.setIconText(icon_text)
        if context is not None:
            a.setShortcutContext(context)
        a.triggered.connect(slot)
        tip = text.rstrip(".")
        if a.shortcut().toString():
            tip += f"  ({a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
        a.setToolTip(tip)
        return a

    def _tab_call(self, name: str, *args):
        """現在のタブのメソッドを呼ぶアクション用。"""
        def run():
            tab = self.current_tab()
            if tab:
                getattr(tab, name)(*args)
        return run

    def _view_call(self, name: str, *args):
        def run():
            tab = self.current_tab()
            if tab:
                getattr(tab.active_view, name)(*args)
        return run

    def _edit_call(self, name: str, *args):
        """元に戻す・保存など: 操作の対象の表示に出ている文書のタブで行う。"""
        def run():
            tab = self.current_tab()
            if tab:
                getattr(tab.edit_tab(), name)(*args)
        return run

    def _create_actions(self):
        K = QKeySequence.StandardKey
        T = self._tab_call
        Vw = self._view_call
        self.a_open = self._act("開く...", self.open_dialog, K.Open, "DocumentOpen", "開く")
        self.a_save = self._act("上書き保存", self._edit_call("save"), K.Save, "DocumentSave", "保存")
        self.a_save_as = self._act("名前を付けて保存...", self._edit_call("save_as"), "Ctrl+Shift+S", "DocumentSaveAs")
        self.a_extract = self._act("選択ページを抽出...", T("extract_selected"), "Ctrl+E")
        self.a_close_tab = self._act("タブを閉じる", lambda: self.close_tab(self.current_tab()),
                                     ["Ctrl+W", "Ctrl+F4"], "WindowClose")
        self.a_show_folder = self._act("エクスプローラーで表示", self.show_in_folder, None, "FolderOpen")
        self.a_settings = self._act("設定...", self.open_settings, "Ctrl+,")
        self.a_about = self._act("バージョン情報...", self.show_about)
        self.a_update = self._act("更新を確認...", self.show_update)
        self.a_help_keys = self._act("操作の一覧...", self.show_key_help, "F1")
        self.a_open_log = self._act("エラーの記録（error.log）を開く", self.open_error_log)
        self.a_open_settings_dir = self._act("設定のフォルダを開く", self.open_settings_dir)
        self.a_quit = self._act("終了", self.close, "Ctrl+Q", "ApplicationExit")
        # ---- 表示方法（ページ / 一覧 / 詳細）・ウィンドウ
        self.g_mode = QActionGroup(self)
        self.mode_actions = {}
        for key, label, sc, short in (("page", "ページ表示", "Ctrl+Shift+1", "ページ"),
                                      ("grid", "一覧表示（サムネイルを並べる）", "Ctrl+Shift+2", "一覧"),
                                      ("details", "詳細表示（ページごとの情報）", "Ctrl+Shift+3", "詳細")):
            a = self._act(label, lambda _=False, k=key: self.set_view_mode(k), sc, None, short)
            a.setCheckable(True)
            self.g_mode.addAction(a)
            self.mode_actions[key] = a
        self.mode_actions["page"].setChecked(True)
        self.a_mode_page, self.a_mode_grid, self.a_mode_details = (self.mode_actions[k]
                                                                    for k in ("page", "grid", "details"))
        self.a_new_window = self._act("新しいウィンドウ", self.new_window, "Ctrl+N")
        self.a_new_pdf = self._act("PDF を新規作成...", self.new_pdf, None, None, "新規作成")
        self.a_collect = self._act("ページを集める", self.open_collect_tab, None, None, "ページ集め")
        self.a_home_tab = self._act("新しいタブ（ホーム）", self.open_home_tab, "Ctrl+T", None, "ホーム")
        self.a_move_window = self._act("このタブを新しいウィンドウに移す", self.move_tab_to_new_window)
        # ---- 第13段階: 分割表示
        self.a_split_view = self._act("画面を分割（同じ文書の2か所を並べる）", self._toggle_split,
                                      "Ctrl+Shift+D", None, "分割表示")
        self.a_split_view.setCheckable(True)
        self.a_split_orient = self._act("分割を上下に並べる", lambda: self._set_pref(
            "split_vertical", self.a_split_orient.isChecked()), None, None, "上下に分割")
        self.a_split_orient.setCheckable(True)
        self.a_split_sync = self._act("分割した2つを一緒にスクロール", lambda: self._set_pref(
            "split_sync", self.a_split_sync.isChecked()), None, None, "スクロール連動")
        self.a_split_sync.setCheckable(True)

        self.a_undo = self._act("元に戻す", self._edit_call("undo"), "Ctrl+Z", "EditUndo", "元に戻す")
        self.a_redo = self._act("やり直し", self._edit_call("redo"), ["Ctrl+Y", "Ctrl+Shift+Z"], "EditRedo", "やり直し")

        # Delete はサムネイル欄にフォーカスがあるときだけ（各タブのサムネイル欄に追加する）
        self.a_delete = self._act("削除", T("delete_selected"), "Delete", "EditDelete", "削除",
                                  Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.a_rot_cw = self._act("右に90°回転", T("rotate_selected", 90), "Ctrl+R",
                                  "ObjectRotateRight", "右回転")
        self.a_rot_ccw = self._act("左に90°回転", T("rotate_selected", -90), "Ctrl+Shift+R",
                                   "ObjectRotateLeft", "左回転")
        self.a_dup = self._act("複製", T("duplicate_selected"), "Ctrl+D", "EditCopy")
        self.a_ins_after = self._act("ここに別PDFを挿入（このページの後）...",
                                     T("insert_pdf_dialog", True), "Ctrl+I", "InsertImage")
        self.a_ins_before = self._act("このページの前に別PDFを挿入...", T("insert_pdf_dialog", False))
        self.a_select_all = self._act("すべてのページを選択",
                                      lambda: self.current_tab() and self.current_tab().thumbs.selectAll())

        self.a_zoom_in = self._act("拡大", Vw("zoom_by", 1.25), ["Ctrl++", "Ctrl+=", "Ctrl+;"], "ZoomIn", "拡大")
        self.a_zoom_out = self._act("縮小", Vw("zoom_by", 1 / 1.25), "Ctrl+-", "ZoomOut", "縮小")
        self.a_fit_width = self._act("幅に合わせる", Vw("fit_width"), "Ctrl+2", "ZoomFitBest")
        self.a_fit_page = self._act("ページ全体", Vw("fit_page"), "Ctrl+0")
        self.a_actual = self._act("実寸 (100%)", Vw("set_zoom_percent", 100), "Ctrl+1")
        for a in (self.a_fit_width, self.a_fit_page, self.a_actual):   # 今の倍率のものを押された表示に
            a.setCheckable(True)
            a.triggered.connect(lambda _=False: QTimer.singleShot(0, self._sync_zoom_checks))
        self.a_sidebar = self._act("サムネイル欄", self._toggle_sidebar, "F12")
        self.a_sidebar.setCheckable(True)
        self.a_next_tab = self._act("次のタブ", lambda: self._cycle_tab(1), ["Ctrl+Tab", "Ctrl+PgDown"])
        self.a_prev_tab = self._act("前のタブ", lambda: self._cycle_tab(-1), ["Ctrl+Shift+Tab", "Ctrl+PgUp"])

        # ツールバーの表示形式（アイコンのみ / アイコンとテキスト）と大きさ
        self.g_tbstyle = QActionGroup(self)
        self.a_tb_icon = QAction("アイコンのみ", self, checkable=True)
        self.a_tb_text = QAction("アイコンとテキスト", self, checkable=True)
        for a, v in ((self.a_tb_icon, "icon"), (self.a_tb_text, "icon_text")):
            self.g_tbstyle.addAction(a)
            a.triggered.connect(lambda _=False, v=v: self._set_pref("toolbar_style", v))
        self.g_tbsize = QActionGroup(self)
        self.a_ic_small = QAction("アイコン 小", self, checkable=True)
        self.a_ic_medium = QAction("アイコン 中", self, checkable=True)
        self.a_ic_large = QAction("アイコン 大", self, checkable=True)
        for a, v in ((self.a_ic_small, "small"), (self.a_ic_medium, "medium"), (self.a_ic_large, "large")):
            self.g_tbsize.addAction(a)
            a.triggered.connect(lambda _=False, v=v: self._set_pref("icon_size", v))
        self.g_uifont = QActionGroup(self)
        self.uifont_actions = {}
        for v, label in (("small", "文字 小"), ("medium", "文字 中"), ("large", "文字 大")):
            a = QAction(label, self, checkable=True)
            self.g_uifont.addAction(a)
            a.triggered.connect(lambda _=False, v=v: self._set_pref("ui_font_size", v))
            self.uifont_actions[v] = a
        self.g_theme = QActionGroup(self)
        self.theme_actions = {}
        for v, label in (("system", "Windows に合わせる"), ("light", "ライト"), ("dark", "ダーク")):
            a = QAction(label, self, checkable=True)
            self.g_theme.addAction(a)
            a.triggered.connect(lambda _=False, v=v: self._set_pref("theme", v))
            self.theme_actions[v] = a
        self.a_theme_toggle = self._act("ライト / ダークを切り替え", self.toggle_theme, None, None, "テーマ")

        # ---- 移動・表示（第3段階）
        self.a_back = self._act("戻る", Vw("go_back"), "Alt+Left", "GoPrevious", "戻る")
        self.a_fwd = self._act("進む", Vw("go_forward"), "Alt+Right", "GoNext", "進む")
        self.g_layout = QActionGroup(self)
        self.layout_actions = {}
        for key, label, sc in (("single", "単ページ", "Ctrl+6"), ("continuous", "連続", "Ctrl+7"),
                               ("facing", "見開き", "Ctrl+8"), ("facing_cont", "見開き（連続）", "Ctrl+9")):
            a = self._act(label, lambda _=False, k=key: self._set_layout_mode(k), sc)
            a.setCheckable(True)
            self.g_layout.addAction(a)
            self.layout_actions[key] = a
        self.a_cover = self._act("見開きで表紙を単独表示", lambda: self._set_layout_flag("cover"))
        self.a_cover.setCheckable(True)
        self.a_rtl = self._act("右綴じ（右から左へ）", lambda: self._set_layout_flag("rtl"))
        self.a_rtl.setCheckable(True)
        # R = 反時計回り（Archicad の回転の正の向き）、Shift+R = 時計回り
        self.a_vrot_cw = self._act("表示を右に回転", Vw("rotate_view", 90), ["Shift+R", "Ctrl+Shift+Right"])
        self.a_vrot_ccw = self._act("表示を左に回転", Vw("rotate_view", -90), ["R", "Ctrl+Shift+Left"])
        self.g_color = QActionGroup(self)
        self.color_actions = {}
        for key, label in (("normal", "通常"), ("dark", "ダーク（暗い背景・明るい文字）"),
                           ("invert", "色を反転"), ("sepia", "セピア")):
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self._set_pref("page_color", k))
            self.g_color.addAction(a)
            self.color_actions[key] = a
        # ---- ツール（手のひら / テキスト選択 / 範囲を画像でコピー）
        self.g_tool = QActionGroup(self)
        self.tool_actions = {}
        for key, label in (("hand", "手のひらツール（ドラッグでスクロール）"),
                           ("text", "テキスト選択ツール（ドラッグで文字を選んでコピー）"),
                           ("area", "範囲コピーツール（ドラッグした範囲を画像でコピー）")):
            a = self._act(label, lambda _=False, k=key: self._set_pref("tool", k))
            a.setCheckable(True)
            a.setIcon(self._tool_icon(key))
            self.g_tool.addAction(a)
            self.tool_actions[key] = a
        # 注釈ツール（同じグループ: どれか1つだけ選ばれる）
        tips = {"highlight": "文字をドラッグして色を付ける", "underline": "文字をドラッグして下線を引く",
                "strikeout": "文字をドラッグして取り消し線を引く", "note": "クリックした所に付箋を貼る",
                "freetext": "ドラッグした範囲に文字を書き込む", "rect": "ドラッグして四角を描く",
                "circle": "ドラッグして円を描く", "line": "ドラッグして線を引く", "arrow": "ドラッグして矢印を引く",
                "ink": "ドラッグして自由に描く", "stamp": "クリックした所にスタンプを押す"}
        for key in ANNOT_TOOLS:
            a = self._act(f"{KIND_LABELS[key]}（{tips[key]}）", lambda _=False, k=key: self._set_pref("tool", k),
                          None, None, KIND_LABELS[key])
            a.setCheckable(True)
            a.setIcon(self._tool_icon(key))
            self.g_tool.addAction(a)
            self.tool_actions[key] = a
        for key, (label, tip) in CONTENT_TOOLS.items():
            a = self._act(f"{label}（{tip}）", lambda _=False, k=key: self._set_pref("tool", k), None, None, label)
            a.setCheckable(True)
            a.setIcon(self._tool_icon(key))
            self.g_tool.addAction(a)
            self.tool_actions[key] = a
        for key, (label, tip) in MEASURE_TOOLS.items():
            a = self._act(f"{label}（{tip}）", lambda _=False, k=key: self._set_pref("tool", k), None, None, label)
            a.setCheckable(True)
            a.setIcon(self._tool_icon(key))
            self.g_tool.addAction(a)
            self.tool_actions[key] = a
        for key, (label, tip) in LASER_TOOLS.items():
            a = self._act(f"{label}（{tip}）", lambda _=False, k=key: self._set_pref("tool", k), "Ctrl+Alt+L", None, label)
            a.setCheckable(True)
            a.setIcon(self._tool_icon(key))
            self.g_tool.addAction(a)
            self.tool_actions[key] = a
        self.a_meas_scale = self._act("縮尺を変更...", self.set_measure_scale, None, None, "縮尺を変更")
        self.a_meas_clear = self._act("距離・面積をすべて消す", self.clear_measurements, None, None, "計測を消す")
        self.a_laser_color = self._act("レーザーポインターの色...", self._pick_laser_color, None, None, "レーザーの色")
        self.laser_time_menu = QMenu("レーザーポインターの消える時間", self)
        self.g_laser_time = QActionGroup(self)
        self.laser_time_actions = {}
        for sec in LASER_SECONDS:
            a = QAction(f"{sec:g} 秒", self, checkable=True)
            a.triggered.connect(lambda _=False, v=sec: self._set_pref("laser_seconds", v))
            self.g_laser_time.addAction(a)
            self.laser_time_menu.addAction(a)
            self.laser_time_actions[sec] = a
        T12 = self._tab_call
        self.a_apply_redact = self._act("墨消しを実行...", T12("apply_redactions"), None, None, "墨消し実行")
        self.a_redact_hits = self._act("検索結果をすべて墨消しの範囲にする", T12("redact_search_hits"))
        self.a_fav_add = self._act("今の位置をお気に入りに追加...", self.add_favorite, "Ctrl+Shift+F", None, "お気に入り")
        self.a_fav_manage = self._act("お気に入りの管理...", self.manage_favorites)
        self.a_annot_visible = self._act("注釈を表示", self._toggle_annots, "Ctrl+Shift+H")
        self.a_annot_visible.setCheckable(True)
        self.a_annot_visible.setChecked(True)
        self.a_annot_panel = self._act("注釈の一覧", self._show_annot_panel, "Ctrl+Shift+N")
        self.a_annot_toolbar = self._act("注釈ツールを表示 / 非表示", lambda: self._set_pref(
            "annot_toolbar", self.a_annot_toolbar.isChecked()))
        self.a_annot_toolbar.setCheckable(True)
        self.a_annot_color = self._act("注釈の色...", self._pick_annot_color)
        self.a_stamp_designer = self._act("スタンプを作成・編集...", self._stamp_designer)
        self.a_stamp_image = self._act("画像ファイルをスタンプにする...", self._custom_stamp_image)
        self.a_stamp_date = self._act("決まったスタンプに日付を入れる", lambda: self._set_pref(
            "stamp_date", self.a_stamp_date.isChecked()))
        self.a_stamp_date.setCheckable(True)
        self.g_stamp = QActionGroup(self)
        self.stamp_actions = {}
        for pid, label, _o in stamps.PRESETS:
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=pid: self._choose_stamp(k))
            self.g_stamp.addAction(a)
            self.stamp_actions[pid] = a
        self._stamp_cache = {}
        # ---- 第7段階など
        self.a_navigator = self._act("ナビゲーター（拡大時にページ全体の位置を表示）",
                                     lambda: self._set_pref("navigator", self.a_navigator.isChecked()), "Ctrl+Shift+V")
        self.a_navigator.setCheckable(True)
        self.a_shortcuts = self._act("ショートカットのカスタマイズ...", self.customize_shortcuts)
        self.a_palette = self._act("コマンドパレット...", self.show_palette, ["Ctrl+K", "Ctrl+Shift+P"])
        self.a_compare = self._act("PDF を比較...", self.compare_dialog)
        # ---- 第8段階
        self.a_blank = self._act("白紙ページを挿入...", T("insert_blank_dialog"), "Ctrl+Shift+Return", None, "白紙")
        self.a_ins_images = self._act("画像をページとして挿入...", T("insert_images_dialog", True), None, None, "画像挿入")
        self.a_from_images = self._act("画像から PDF を作成...", self.pdf_from_images_dialog)
        self.a_duplex = self._act("両面スキャンの並べ替え...", T("duplex_dialog"), None, None, "両面")
        self.a_reverse = self._act("逆順に並べ替え", T("reverse_pages"), None, None, "逆順")
        self.a_prev_file = self._act("フォルダ内の前のファイル", lambda: self.open_sibling(-1), "Ctrl+Shift+PgUp")
        self.a_next_file = self._act("フォルダ内の次のファイル", lambda: self.open_sibling(1), "Ctrl+Shift+PgDown")
        # ---- 第9段階
        self.a_export_images = self._act("ページを画像で書き出し...", T("export_images_dialog"))
        self.a_extract_images = self._act("埋め込み画像を取り出し...", T("extract_images_dialog"))
        self.a_attachments = self._act("添付ファイル...", T("attachments_dialog"))
        self.a_protect = self._act("パスワード・制限を付けて保存...", T("protect_dialog"))
        self.a_unprotect = self._act("パスワード・制限を外して保存...", T("unprotect_dialog"))
        self.a_flatten = self._act("選択ページをフラット化（注釈を焼き込む）", T("flatten_dialog", False))
        self.a_flatten_all = self._act("すべてのページをフラット化", T("flatten_dialog", True))
        # ---- 第11段階
        self.a_crop = self._act("トリミング（余白の切り取り）...", T("crop_dialog"), None, None, "トリミング")
        self.a_resize = self._act("ページの大きさを変更...", T("resize_dialog"))
        self.a_nup = self._act("N アップで新しい PDF を作成...", self.nup_dialog)
        self.a_page_numbers = self._act("ページ番号・ヘッダー / フッター...", T("page_numbers_dialog"))
        self.a_watermark = self._act("透かしを入れる...", T("watermark_dialog"))
        self.a_fit_content = self._act("余白を除いて幅に合わせる", Vw("fit_content"), "Ctrl+3")
        # ---- 第4段階
        self.a_find = self._act("検索...", T("show_search"), K.Find, "EditFind", "検索")
        self.a_find_next = self._act("次を検索", T("find_next", 1), "F3")
        self.a_find_prev = self._act("前を検索", T("find_next", -1), "Shift+F3")
        self.a_copy = self._act("コピー", self._copy, K.Copy, "EditCopy")
        self.a_paste_annot = self._act("注釈を貼り付け（同じ位置）", self._paste_annot, K.Paste, "EditPaste")
        self.a_print = self._act("印刷...", self.print_current, K.Print, "DocumentPrint", "印刷")
        self.a_props = self._act("文書のプロパティ...", self.show_properties, "Alt+Return", "DocumentProperties")
        self.a_fullscreen = self._act("全画面表示", self.toggle_fullscreen, "F11", "ViewFullscreen", "全画面")
        self.a_exit_full = self._act("全画面を終了", self.exit_fullscreen, "Esc")
        self.a_exit_full.setEnabled(False)
        self.a_present = self._act("プレゼンテーション（最初から）", lambda: self.start_presentation(True),
                                   "F5", "MediaPlaybackStart", "プレゼン")
        self.a_present_cur = self._act("プレゼンテーション（現在のページから）",
                                       lambda: self.start_presentation(False), "Shift+F5")
        self.a_outline = self._act("しおりを表示", self._show_outline, "Ctrl+B")
        self.a_tags = self._act("色タグを付ける / 外す...", T("color_menu"), "Ctrl+Shift+T", None, "色タグ")
        self.a_present_settings = self._act("プレゼンテーションの設定...", self.present_settings_dialog)
        # ---- 第5段階
        self.a_merge = self._act("PDF を結合...", self.merge_dialog, "Ctrl+Shift+M", "ListAdd", "結合")
        self.a_split = self._act("分割...", T("split_dialog"), None, None, "分割")
        self.a_select_range = self._act("ページ範囲を選択...", T("select_range_dialog"), "Ctrl+Shift+A",
                                        "EditSelectAll", "範囲選択")
        self.a_replace = self._act("ページを差し替え...", T("replace_dialog"), None, "ViewRefresh", "差し替え")
        self.a_gray = self._act("選択ページを白黒に", T("grayscale_dialog", False), None, None, "白黒")
        self.a_gray_all = self._act("すべてのページを白黒に", T("grayscale_dialog", True))
        self.a_ocr = self._act("選択ページを文字認識（OCR）...", T("ocr_dialog", False), None, None, "文字認識")
        self.a_ocr_all = self._act("すべてのページを文字認識（OCR）...", T("ocr_dialog", True))
        self.a_sign = self._act("電子署名して保存...", T("sign_dialog"), None, None, "署名")
        self.a_verify_sig = self._act("電子署名を確認...", T("verify_dialog"))
        self.a_compress = self._act("圧縮して保存...", T("compress_dialog"), None, None, "圧縮")
        self.a_add_bookmark = self._act("今のページにしおりを追加...", self._add_bookmark, "Ctrl+Shift+B")
        self.a_toolbar_custom = self._act("ツールバーのカスタマイズ...", self.customize_toolbar)
        self.a_menu_custom = self._act("メニューの並べ替え...", self.customize_menus)

        for a in (self.a_next_tab, self.a_prev_tab, self.a_exit_full):
            self.addAction(a)

    def _tool_icon(self, kind: str):
        """自作アイコン（icons.py）。線の色はテーマの文字色に合わせる。"""
        return icons.make(kind, theme.icon_foreground())

    def showEvent(self, e):
        super().showEvent(e)
        # 仮想デスクトップごとの振り分け用に、このアプリのウィンドウだと分かる目印を付ける
        from . import vdesktop
        vdesktop.mark_window(int(self.winId()))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange) and hasattr(self, "_default_shortcuts"):
            # 配色が変わったら、アイコンの線の色も合わせて描き直す（起動直後の暗い配色にも対応）
            QTimer.singleShot(0, self._apply_colors)

    @staticmethod
    def _fill(menu: QMenu, items):
        for a in items:
            if a is None:
                menu.addSeparator()
            elif isinstance(a, QMenu):
                menu.addMenu(a)
            else:
                menu.addAction(a)

    def show_about(self):
        import sys
        from . import __version__
        from PySide6.QtCore import qVersion
        import pymupdf as fitz
        QMessageBox.information(
            self, APP_NAME,
            f"{APP_NAME}  バージョン {__version__}\n\n"
            f"場所: {os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.getcwd()}\n"
            f"Qt {qVersion()} / PyMuPDF {fitz.VersionBind}")

    def show_update(self, auto_check: bool = False):
        from .update_dialog import UpdateDialog
        UpdateDialog(self, self.settings, auto_check).exec()

    def _startup_update_check(self):
        """起動時にこっそり新しい版を調べ、あればステータスバーで知らせる（ネットワークがなければ何もしない）。"""
        import threading
        from . import updater
        repo = updater.normalize_repo(self.settings.get("update_repo") or "")
        if not repo or not self.settings.get("update_auto") or not getattr(self, "primary", True):
            return

        def run():
            try:
                info = updater.check(repo)
            except Exception:
                return
            if info["newer"]:
                self._update_found.emit(info["version"])
        threading.Thread(target=run, daemon=True).start()

    def show_key_help(self):
        """操作の一覧: メニューの機能とそのショートカット、固定のキー。"""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QPlainTextEdit
        lines = ["【ショートカット（ショートカットのカスタマイズで変更できます）】"]
        for k, a in self._action_ids().items():
            keys = "、".join(q.toString() for q in a.shortcuts())
            if keys:
                lines.append(f"{keys:<22}{a.text().replace('&', '')}")
        lines += ["", "【固定のキー（ページ表示）】"] + [f"{k:<22}{d}" for k, d in FIXED_KEYS]
        dlg = QDialog(self)
        dlg.setWindowTitle("操作の一覧")
        dlg.resize(560, 560)
        lay = QVBoxLayout(dlg)
        box = QPlainTextEdit("\n".join(lines))
        box.setReadOnly(True)
        f = box.font()
        f.setFamily("Consolas")
        box.setFont(f)
        lay.addWidget(box)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        dlg.exec()

    def open_error_log(self):
        import sys
        base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else \
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base, "error.log")
        if os.path.exists(path):
            os.startfile(path)
        else:
            self.statusBar().showMessage("エラーの記録はまだありません（エラーは起きていません）", 5000)

    def open_settings_dir(self):
        from .settings import settings_dir
        folder = settings_dir()
        os.makedirs(folder, exist_ok=True)
        os.startfile(folder)

    def _create_menus(self):
        self.recent_menu = QMenu("最近使ったファイル", self)
        self.recent_menu.setIcon(theme.icon("DocumentOpenRecent"))
        m = self.menuBar().addMenu("ファイル(&F)")
        save_kind_menu = QMenu("保存の種類", self)
        self._fill(save_kind_menu, (self.a_compress, self.a_protect, self.a_unprotect, self.a_sign))
        export_menu = QMenu("書き出し", self)
        self._fill(export_menu, (self.a_extract, self.a_split, self.a_export_images, self.a_extract_images,
                                 self.a_attachments))
        self._fill(m, (self.a_open, self.a_home_tab, self.a_new_pdf, self.a_collect, self.recent_menu,
                       self.a_prev_file, self.a_next_file, None,
                       self.a_new_window, self.a_move_window, None,
                       self.a_merge, self.a_from_images, None, self.a_save, self.a_save_as,
                       save_kind_menu, self.a_verify_sig, export_menu, None,
                       self.a_print, self.a_props, None,
                       self.a_show_folder, self.a_close_tab, None,
                       self.a_compare, None, self.a_settings, self.a_shortcuts, None, self.a_quit))
        help_menu = self.menuBar().addMenu("ヘルプ(&H)")
        self._fill(help_menu, (self.a_help_keys, None, self.a_open_log, self.a_open_settings_dir, None, self.a_update, self.a_about))
        m = self.menuBar().addMenu("編集(&E)")
        tool_menu = QMenu("ツール", self)
        self._fill(tool_menu, list(self.tool_actions.values()))
        self._fill(m, (self.a_undo, self.a_redo, None, self.a_copy, self.a_paste_annot, None, self.a_find,
                       self.a_find_next, self.a_find_prev, None, tool_menu))
        m = self.menuBar().addMenu("ページ(&P)")
        self._fill(m, (self.a_rot_cw, self.a_rot_ccw, None, self.a_delete, self.a_dup, None,
                       self.a_blank, self.a_ins_images, self.a_ins_before, self.a_ins_after, self.a_replace, None,
                       self.a_reverse, self.a_duplex, None,
                       self.a_crop, self.a_resize, self.a_page_numbers, self.a_watermark, self.a_nup, None,
                       self.a_gray, self.a_gray_all, self.a_flatten, self.a_flatten_all, self.a_ocr, self.a_ocr_all, None,
                       self.a_extract, self.a_split, None,
                       self.a_select_all, self.a_select_range, None, self.a_add_bookmark, self.a_tags))
        self.toolbar_menu = QMenu("ツールバー", self)
        self._fill(self.toolbar_menu, (self.a_toolbar_custom, None, self.a_tb_icon, self.a_tb_text, None,
                                       self.a_ic_small, self.a_ic_medium, self.a_ic_large, None,
                                       *self.uifont_actions.values()))
        theme_menu = QMenu("テーマ", self)
        self._fill(theme_menu, list(self.theme_actions.values()))
        m = self.menuBar().addMenu("表示(&V)")
        layout_menu = QMenu("ページの並べ方", self)
        self._fill(layout_menu, list(self.layout_actions.values()) + [None, self.a_cover, self.a_rtl])
        color_menu = QMenu("ページの色", self)
        self._fill(color_menu, list(self.color_actions.values()))
        split_menu = QMenu("分割表示", self)
        self.split_menu = split_menu
        self.split_doc_menu = QMenu("片側に表示する文書", self)
        self.split_doc_menu.aboutToShow.connect(self._rebuild_split_doc_menu)
        self._fill(split_menu, (self.a_split_view, self.split_doc_menu, None,
                                self.a_split_orient, self.a_split_sync))
        self._fill(m, (self.a_zoom_in, self.a_zoom_out, None, self.a_fit_width, self.a_fit_content, self.a_fit_page,
                       self.a_actual, None, layout_menu, self.a_vrot_cw, self.a_vrot_ccw, color_menu,
                       None, self.a_fullscreen, self.a_present, self.a_present_cur, self.a_present_settings, None,
                       self.a_mode_page, self.a_mode_grid, self.a_mode_details, split_menu, None,
                       self.a_navigator, self.a_sidebar, self.a_outline, self.toolbar_menu, theme_menu, self.a_theme_toggle, None,
                       self.a_palette, self.a_menu_custom, None, self.a_next_tab, self.a_prev_tab))
        m = self.menuBar().addMenu("移動(&G)")
        self.fav_menu = QMenu("お気に入りの位置", self)
        self.fav_menu.aboutToShow.connect(self._rebuild_fav_menu)
        self._fav_actions = []            # Ctrl+Alt+1〜9。メニューを開かなくても、押した時点のタブのお気に入りへ移る
        for k in range(9):
            fa = QAction(self)
            fa.setShortcut(f"Ctrl+Alt+{k + 1}")
            fa.triggered.connect(lambda _=False, n=k: self._go_favorite_no(n))
            self.addAction(fa)
            self._fav_actions.append(fa)
        self._fill(m, (self.a_back, self.a_fwd, None, self.a_fav_add, self.fav_menu, self.a_fav_manage))
        m = self.menuBar().addMenu("注釈(&A)")
        stamp_menu = QMenu("スタンプの種類", self)
        self.stamp_menu = stamp_menu
        self._rebuild_stamp_menu()
        self._fill(m, [self.tool_actions[k] for k in ANNOT_TOOLS[:3]] + [None]
                   + [self.tool_actions[k] for k in ANNOT_TOOLS[3:]]
                   + [None, self.tool_actions["measure"], self.tool_actions["measure_area"], self.a_meas_scale,
                      self.a_meas_clear, None, self.tool_actions["laser"], self.a_laser_color,
                      self.laser_time_menu, None,
                      stamp_menu, self.a_annot_color, None, self.a_annot_visible, self.a_annot_panel,
                      self.a_annot_toolbar, None,
                      self.tool_actions["hand"]])
        m = self.menuBar().addMenu("内容の編集(&C)")
        self._fill(m, [self.tool_actions["redact"], self.a_redact_hits, self.a_apply_redact, None,
                       self.tool_actions["whiteout"], self.tool_actions["erase_white"], self.tool_actions["put_text"], self.tool_actions["put_image"],
                       None, self.tool_actions["link"], None, self.tool_actions["zoom"], self.tool_actions["hand"]])
        m = self.menuBar().addMenu("計測(&M)")
        self._fill(m, [self.tool_actions["measure"], self.tool_actions["measure_area"], None,
                       self.a_meas_scale, self.a_meas_clear, None,
                       self.tool_actions["hand"]])
        # 並べ替え用に、各メニューの初期の中身を覚えて、保存した並びを反映する
        self._menu_default = {}
        for top in self.menuBar().actions():
            if top.menu() is not None:
                self._menu_default[menu_order.menu_key(top.text())] = (top.menu(), menu_order.snapshot(top.menu()))
        self._apply_menu_order()

    def _apply_menu_order(self):
        orders = self.settings.get("menu_orders") or {}
        for name, (menu, default) in self._menu_default.items():
            menu_order.apply(menu, default, orders.get(name))

    def customize_menus(self):
        dlg = menu_order.MenuOrderDialog(self._menu_default, self.settings.get("menu_orders") or {}, self)
        if dlg.exec():
            self.settings.set("menu_orders", dlg.result_orders())
            self.settings.save()
            self._apply_menu_order()

    def _create_toolbar(self):
        tb = self.addToolBar("メイン")
        self.toolbar = tb
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        tb.customContextMenuRequested.connect(lambda pos: self.toolbar_menu.exec(tb.mapToGlobal(pos)))
        self.zoom_box = QComboBox(self)
        self.zoom_box.setEditable(True)
        self.zoom_box.addItems(ZOOM_PRESETS)
        self.zoom_box.setMinimumContentsLength(8)
        self.zoom_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.zoom_box.setToolTip("表示倍率")
        self.zoom_box.activated.connect(lambda i: self._apply_zoom_text(self.zoom_box.itemText(i)))
        self.zoom_box.lineEdit().returnPressed.connect(
            lambda: self._apply_zoom_text(self.zoom_box.currentText()))
        self.page_edit = QLineEdit(self)
        self.page_edit.setFixedWidth(52)
        self.page_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.page_edit.setToolTip("ページ番号を入力して Enter")
        self.page_edit.returnPressed.connect(self._jump_to_page)
        self.page_total = QLabel(" / 0 ")
        # 入力欄もツールバーに自由に置けるよう QWidgetAction にしておく
        self.w_zoom = QWidgetAction(self)
        self.w_zoom.setDefaultWidget(self.zoom_box)
        page_box = QWidget(self)
        pl = QHBoxLayout(page_box)
        pl.setContentsMargins(4, 0, 4, 0)
        pl.setSpacing(0)
        pl.addWidget(self.page_edit)
        pl.addWidget(self.page_total)
        self.w_page = QWidgetAction(self)
        self.w_page.setDefaultWidget(page_box)
        self._build_registry()
        self._add_theme_button_once()
        self._annot_toolbar_once()
        self._cover_button_once()
        self.rebuild_toolbar()
        self._create_annot_toolbar()

    def _create_annot_toolbar(self):
        """注釈ツールウィンドウ（別ウィンドウ）: ツール・色・太さ・端の形・レーザーをまとめる。
        メインのツールバーの「注釈ツールを表示 / 非表示」で出し入れする。"""
        w = AnnotToolWindow(self)
        w.setObjectName("annot_toolbar")
        w.closed.connect(self._on_tools_closed)
        w.moved.connect(self._store_tools_pos)
        self.annot_toolbar = w
        w.add_title("選ぶ・文字")
        w.add_actions([self.tool_actions["hand"], self.tool_actions["text"], self.tool_actions["area"]])
        w.add_title("注釈")
        buttons = w.add_actions([self.tool_actions[k] for k in ANNOT_TOOLS])
        btn = buttons.get(self.tool_actions["stamp"])
        if btn is not None:   # スタンプボタンの横の▼で種類を選ぶ
            btn.setMenu(self.stamp_menu)
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        w.add_title("距離・面積（縮尺を決めてから）")
        w.add_actions([self.tool_actions[k] for k in MEASURE_TOOLS] + [self.a_meas_scale, self.a_meas_clear])
        w.add_title("内容の編集")
        w.add_actions([self.tool_actions[k] for k in CONTENT_TOOLS])
        # ---- 色・太さ・線の端
        w.add_title("色・太さ・線の端")
        self.color_btn = QToolButton(self)
        self.color_btn.setToolTip("注釈の色（いま選んでいるツールの色）")
        self.color_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cm = QMenu(self)
        for name, rgb in SWATCHES:
            cm.addAction(swatch(rgb, 16), name, lambda c=rgb: self._set_annot_color(c))
        cm.addSection("蛍光ペン（半透明）")
        for name, rgb, op in HIGHLIGHTER_SWATCHES:
            cm.addAction(swatch(rgb, 16), name, lambda c=rgb, o=op: self._set_annot_color(c, o))
        cm.addSeparator()
        cm.addAction(self.a_annot_color)
        self.color_btn.setMenu(cm)
        self.width_box = QComboBox(self)
        self.width_box.setToolTip("線の太さ（四角・円・線・矢印・ペン・距離・面積）")
        for wd in (8.0, 5.0, 3.0, 2.0, 1.5, 1.0, 0.5):   # 大きい順（上へ回す・↑ で大きく）
            self.width_box.addItem(f"{wd:g} pt", wd)
        self.width_box.activated.connect(lambda _i: self._set_width())
        w.add_row("色", self.color_btn, "太さ", self.width_box)
        # 線・矢印の始点 / 終点の形（新しく描く線と、選択中の線に使う）
        self.le_start_box, self.le_end_box = line_end_combo(0, True), line_end_combo(4, True)
        self.le_start_box.setToolTip("線・矢印の始点の形")
        self.le_end_box.setToolTip("線・矢印の終点の形")
        for box in (self.le_start_box, self.le_end_box):
            box.setIconSize(QSize(40, 20))
            box.activated.connect(lambda _i: self._set_line_ends())
        w.add_row("始点", self.le_start_box, "終点", self.le_end_box)
        # 線の種類・矢印の大きさ・透明度（新しく描く図形と、選択中の図形に使う）
        self.dash_box = dash_combo(0, True)
        self.dash_box.setIconSize(QSize(60, 20))
        self.dash_box.setToolTip("線の種類（四角・円・線・矢印・ペン・距離・面積）")
        self.dash_box.activated.connect(lambda _i: self._set_dash())
        self.head_box = QComboBox(self)
        self.head_box.setToolTip("矢印・線の端の形の大きさ（100% が標準）")
        for hs in reversed(HEAD_SIZES):
            self.head_box.addItem(f"{hs * 100:.0f}%", hs)
        self.head_box.activated.connect(lambda _i: self._set_head())
        w.add_row("線の種類", self.dash_box, "矢印", self.head_box)
        self.opacity_box = QComboBox(self)
        self.opacity_box.setToolTip("透明度（大きいほど透ける。蛍光ペンのようにしたいときは 60% など）")
        for t in reversed(TRANSPARENCIES):
            self.opacity_box.addItem(f"{t}%" + ("（不透明）" if t == 0 else ""), t)
        self.opacity_box.activated.connect(lambda _i: self._set_opacity())
        w.add_row("透明度", self.opacity_box)
        # ---- テキストボックス（フォント・サイズ・位置・背景・縁取り）
        w.add_title("テキストボックス")
        tc = self.text_ctl = TextStyleControls(w)
        tc.changed.connect(self._set_text_style)
        w.add_row("フォント", tc.font_box)
        w.add_row("サイズ", tc.size_box, "位置", tc.align_widget)
        w.add_row("背景", tc.color_buttons["fill"], "縁取り", tc.color_buttons["halo"],
                  "文字の背景", tc.color_buttons["text_bg"])
        # ---- レーザーポインター（色・時間は注釈とは別）
        w.add_title("レーザーポインター")
        self.laser_color_btn = QToolButton(self)
        self.laser_color_btn.setToolTip("レーザーポインターの色（注釈の色とは別）")
        self.laser_color_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        lm = QMenu(self)
        for name, hexv in LASER_COLORS:
            from PySide6.QtGui import QColor as _QC
            c = _QC(hexv)
            lm.addAction(swatch((c.redF(), c.greenF(), c.blueF()), 16), name, lambda h=hexv: self._set_laser_color(h))
        lm.addSeparator()
        lm.addAction(self.a_laser_color)
        self.laser_color_btn.setMenu(lm)
        self.laser_time_box = QComboBox(self)
        self.laser_time_box.setToolTip("軌跡が消えるまでの時間")
        for sec in reversed(LASER_SECONDS):
            self.laser_time_box.addItem(f"{sec:g} 秒", sec)
        self.laser_time_box.activated.connect(lambda _i: self._set_pref("laser_seconds", self.laser_time_box.currentData()))
        w.add_row(w.make_button(self.tool_actions["laser"]), "色", self.laser_color_btn, "消える", self.laser_time_box)
        # ---- 表示
        w.add_title("表示")
        w.add_actions([self.a_annot_visible, self.a_annot_panel])

    def _place_tools(self):
        """注釈ツールウィンドウを、前回の位置（なければメインウィンドウの右上）に置く。"""
        w = self.annot_toolbar
        pos = self.settings.get("annot_tools_pos")
        pt = None
        if isinstance(pos, (list, tuple)) and len(pos) == 2:
            pt = QPoint(int(pos[0]), int(pos[1]))
            if not any(sc.availableGeometry().contains(pt) for sc in QGuiApplication.screens()):
                pt = None                                   # 画面の外（モニターを外したなど）なら置き直す
        if pt is None:
            w.adjustSize()
            pt = self.mapToGlobal(QPoint(max(0, self.width() - w.sizeHint().width() - 30), 110))
        w.move(pt)

    def _on_tools_closed(self):
        if not getattr(self, "_closing", False):
            self._set_pref("annot_toolbar", False)

    def _store_tools_pos(self, pos):
        self.settings.set("annot_tools_pos", [int(pos[0]), int(pos[1])])
        self.settings.save()

    def _set_laser_color(self, hexv: str):
        self._set_pref("laser_tool_color", hexv)

    def _pick_laser_color(self):
        from PySide6.QtGui import QColor
        c = QColorDialog.getColor(QColor(self.settings.get("laser_tool_color") or "#ff2020"), self, "レーザーポインターの色")
        if c.isValid():
            self._set_laser_color(c.name())

    def _build_registry(self):
        """ツールバーに置ける機能の一覧（id → QAction）。"""
        R = [("open", self.a_open), ("save", self.a_save), ("save_as", self.a_save_as),
             ("print", self.a_print), ("props", self.a_props), ("merge", self.a_merge),
             ("split", self.a_split), ("compress", self.a_compress), ("extract", self.a_extract),
             ("close_tab", self.a_close_tab), ("show_folder", self.a_show_folder),
             ("settings", self.a_settings),
             ("undo", self.a_undo), ("redo", self.a_redo), ("copy", self.a_copy),
             ("find", self.a_find), ("find_next", self.a_find_next), ("find_prev", self.a_find_prev),
             ("tool_hand", self.tool_actions["hand"]), ("tool_text", self.tool_actions["text"]),
             ("tool_area", self.tool_actions["area"]),
             ("rot_ccw", self.a_rot_ccw), ("rot_cw", self.a_rot_cw), ("delete", self.a_delete),
             ("dup", self.a_dup), ("ins_before", self.a_ins_before), ("ins_after", self.a_ins_after),
             ("replace", self.a_replace), ("gray", self.a_gray), ("ocr", self.a_ocr), ("select_all", self.a_select_all),
             ("select_range", self.a_select_range), ("add_bookmark", self.a_add_bookmark),
             ("zoom_out", self.a_zoom_out), ("zoom_box", self.w_zoom), ("zoom_in", self.a_zoom_in),
             ("fit_width", self.a_fit_width), ("fit_page", self.a_fit_page), ("actual", self.a_actual),
             ("page_box", self.w_page), ("back", self.a_back), ("fwd", self.a_fwd),
             ("single", self.layout_actions["single"]), ("continuous", self.layout_actions["continuous"]),
             ("facing", self.layout_actions["facing"]), ("facing_cont", self.layout_actions["facing_cont"]),
             ("cover", self.a_cover), ("rtl", self.a_rtl), ("vrot_cw", self.a_vrot_cw), ("vrot_ccw", self.a_vrot_ccw),
             ("fullscreen", self.a_fullscreen), ("present", self.a_present),
             ("present_cur", self.a_present_cur), ("present_settings", self.a_present_settings),
             ("sidebar", self.a_sidebar), ("outline", self.a_outline),
             ("tags", self.a_tags),
             ("annot_visible", self.a_annot_visible), ("annot_panel", self.a_annot_panel),
             ("navigator", self.a_navigator), ("palette", self.a_palette), ("compare", self.a_compare),
             ("mode_page", self.a_mode_page), ("mode_grid", self.a_mode_grid),
             ("mode_details", self.a_mode_details), ("new_window", self.a_new_window), ("new_pdf", self.a_new_pdf),
             ("collect", self.a_collect), ("home_tab", self.a_home_tab),
             ("move_window", self.a_move_window),
             ("split_view", self.a_split_view), ("split_orient", self.a_split_orient),
             ("split_sync", self.a_split_sync),
             ("blank", self.a_blank), ("ins_images", self.a_ins_images), ("from_images", self.a_from_images),
             ("duplex", self.a_duplex), ("reverse", self.a_reverse),
             ("prev_file", self.a_prev_file), ("next_file", self.a_next_file),
             ("export_images", self.a_export_images), ("extract_images", self.a_extract_images),
             ("attachments", self.a_attachments), ("protect", self.a_protect), ("sign", self.a_sign), ("unprotect", self.a_unprotect),
             ("flatten", self.a_flatten), ("crop", self.a_crop), ("resize", self.a_resize),
             ("nup", self.a_nup), ("page_numbers", self.a_page_numbers), ("watermark", self.a_watermark),
             ("fit_content", self.a_fit_content),
             ("shortcuts", self.a_shortcuts), ("stamp_designer", self.a_stamp_designer),
             ("annot_color", self.a_annot_color), ("toolbar_custom", self.a_toolbar_custom),
             ("theme_toggle", self.a_theme_toggle), ("annot_toolbar", self.a_annot_toolbar)]
        R += [(f"tool_{k}", self.tool_actions[k]) for k in ANNOT_TOOLS]
        R += [(f"tool_{k}", self.tool_actions[k]) for k in CONTENT_TOOLS]
        R += [(f"tool_{k}", self.tool_actions[k]) for k in MEASURE_TOOLS]
        R += [("meas_scale", self.a_meas_scale), ("meas_clear", self.a_meas_clear)]
        R += [(f"tool_{k}", self.tool_actions[k]) for k in LASER_TOOLS]
        R += [("apply_redact", self.a_apply_redact), ("redact_hits", self.a_redact_hits),
              ("fav_add", self.a_fav_add), ("fav_manage", self.a_fav_manage)]
        self.tb_registry = dict(R)

    def _registry_labels(self) -> dict:
        out = {}
        for key, a in self.tb_registry.items():
            if key == "zoom_box":
                out[key] = ("表示倍率（入力欄）", theme.icon("ZoomFitBest"))
            elif key == "page_box":
                out[key] = ("ページ番号（入力欄）", theme.icon("GoDown"))
            else:
                out[key] = (a.text().split("：")[0].rstrip("."), a.icon())
        return out

    def _add_theme_button_once(self):
        """保存済みのツールバーにも、テーマ切り替えのボタンを一度だけ足す（外した後は足し直さない）。"""
        s = self.settings
        if s.get("tb_theme_added"):
            return
        items = s.get("toolbar_items")
        if items is not None and "theme_toggle" not in items:
            s.set("toolbar_items", list(items) + [SEP, "theme_toggle"])
            styles = s.get("toolbar_styles")
            if styles is not None:
                s.set("toolbar_styles", {**styles, "theme_toggle": "icon"})
        s.set("tb_theme_added", True)
        s.save()

    def _annot_toolbar_once(self):
        """注釈ツールバーを初期オフにし、切り替えボタンをツールバーに足す（保存済みの設定にも一度だけ）。"""
        s = self.settings
        if s.get("annot_tb_migrated"):
            return
        s.set("annot_toolbar", False)
        items = s.get("toolbar_items")
        if items is not None and "annot_toolbar" not in items:
            items = list(items)
            at = items.index("tool_area") + 1 if "tool_area" in items else len(items)
            items.insert(at, "annot_toolbar")
            s.set("toolbar_items", items)
            styles = s.get("toolbar_styles")
            if styles is not None:
                s.set("toolbar_styles", {**styles, "annot_toolbar": "icon"})
        s.set("annot_tb_migrated", True)
        s.save()

    def _cover_button_once(self):
        """表紙の単独表示の切り替えボタンを、保存済みのツールバーにも一度だけ足す。"""
        s = self.settings
        if s.get("tb_cover_added"):
            return
        items = s.get("toolbar_items")
        if items is not None and "cover" not in items:
            items = list(items)
            at = items.index("fwd") + 1 if "fwd" in items else len(items)
            items.insert(at, "cover")
            s.set("toolbar_items", items)
            styles = s.get("toolbar_styles")
            if styles is not None:
                s.set("toolbar_styles", {**styles, "cover": "icon"})
        s.set("tb_cover_added", True)
        s.save()

    def rebuild_toolbar(self):
        """設定（並びとボタンごとの表示形式）どおりにツールバーを作り直す。"""
        s = self.settings
        items = s.get("toolbar_items") or DEFAULT_ITEMS
        styles = s.get("toolbar_styles")
        styles = DEFAULT_STYLES if styles is None else styles
        tb = self.toolbar
        tb.clear()
        for key in items:
            if key == SEP:
                tb.addSeparator()
            elif key in self.tb_registry:
                tb.addAction(self.tb_registry[key])
        icon_only = s.get("toolbar_style") == "icon"
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly if icon_only
                              else Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for key in items:
            a = self.tb_registry.get(key)
            btn = tb.widgetForAction(a) if a is not None and key not in ("zoom_box", "page_box") else None
            if btn is None or not hasattr(btn, "setToolButtonStyle"):
                continue
            st = styles.get(key, "auto")
            if a.icon().isNull():
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)   # アイコンがない機能は文字で
            elif st == "icon":
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            elif st == "text":
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)

    def customize_toolbar(self):
        s = self.settings
        styles = s.get("toolbar_styles")
        dlg = ToolbarDialog(self._registry_labels(), s.get("toolbar_items") or DEFAULT_ITEMS,
                            DEFAULT_STYLES if styles is None else styles, self)
        if dlg.exec():
            s.set("toolbar_items", dlg.items())
            s.set("toolbar_styles", dlg.result_styles())
            s.save()
            self.rebuild_toolbar()

    def _create_statusbar(self):
        self.status_page = QLabel()
        self.status_zoom = QLabel()
        self.statusBar().addPermanentWidget(self.status_page)
        self.statusBar().addPermanentWidget(self.status_zoom)
        # エクスプローラーのように、右下で表示方法を切り替える
        self.mode_buttons = []
        for k in ("page", "grid", "details"):
            b = QToolButton(self)
            b.setDefaultAction(self.mode_actions[k])
            b.setAutoRaise(True)
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            b.setIconSize(QSize(16, 16))
            self.statusBar().addPermanentWidget(b)
            self.mode_buttons.append(b)

    # ================================================================ 設定の反映
    def apply_settings(self, full: bool = True):
        """設定を画面に反映する。full=False はテーマとツールバーの作り直しを省く（ツールの切り替えなど軽い変更用）。"""
        s = self.settings
        if full:
            theme.set_accent(s.get("accent_color"))
            theme.apply_theme(s.get("theme"))
        self.theme_actions.get(s.get("theme"), self.theme_actions["system"]).setChecked(True)
        icon_only = s.get("toolbar_style") == "icon"
        (self.a_tb_icon if icon_only else self.a_tb_text).setChecked(True)
        if full:
            self.rebuild_toolbar()
        px = theme.ICON_SIZES.get(s.get("icon_size"), theme.ICON_SIZES["small"])
        self.toolbar.setIconSize(QSize(px, px))
        if hasattr(self, "annot_toolbar"):
            self.annot_toolbar.setIconSize(QSize(px, px))
        if hasattr(self, "_autosave_timer"):
            self._autosave_timer.setInterval(max(10, int(s.get("autosave_sec"))) * 1000)
        {"large": self.a_ic_large, "medium": self.a_ic_medium}.get(
            s.get("icon_size"), self.a_ic_small).setChecked(True)
        self.uifont_actions.get(s.get("ui_font_size"), self.uifont_actions["small"]).setChecked(True)
        if full:
            theme.set_ui_font(s.get("ui_font_size"))
        self.a_sidebar.setChecked(bool(s.get("show_sidebar")))
        self.color_actions.get(s.get("page_color"), self.color_actions["normal"]).setChecked(True)
        self.tool_actions.get(s.get("tool"), self.tool_actions["hand"]).setChecked(True)
        if hasattr(self, "annot_toolbar"):
            want = bool(s.get("annot_toolbar"))
            if want and not self.annot_toolbar.isVisible():
                self._place_tools()
            self.annot_toolbar.setVisible(want)
            self.a_annot_toolbar.setChecked(want)
            from PySide6.QtGui import QColor as _QC
            lc = _QC(s.get("laser_tool_color") or "#ff2020")
            self.laser_color_btn.setIcon(swatch((lc.redF(), lc.greenF(), lc.blueF()), 18))
            k = self.laser_time_box.findData(float(s.get("laser_seconds") or 1.5))
            self.laser_time_box.setCurrentIndex(max(0, k))
            self.laser_time_actions.get(float(s.get("laser_seconds") or 1.5), self.laser_time_actions[1.5]).setChecked(True)
            tool = s.get("tool")
            self.color_btn.setIcon(swatch(self._annot_color(self._current_annot_kind()), 18))
            if getattr(self, "text_ctl", None) is not None:
                self.text_ctl.set_values(self._text_style())
            select_nearest(self.width_box, float(s.get("annot_width")))
            st = s.get("stamp") or "approved"
            if st in self.stamp_actions:
                self.stamp_actions[st].setChecked(True)
            self.a_stamp_date.setChecked(bool(s.get("stamp_date")))
            le = self._line_ends_for(self._line_kind())
            self.le_start_box.setCurrentIndex(max(0, self.le_start_box.findData(le[0])))
            self.le_end_box.setCurrentIndex(max(0, self.le_end_box.findData(le[1])))
            self.dash_box.setCurrentIndex(max(0, self.dash_box.findData(int(s.get("annot_dash") or 0))))
            hs = float(s.get("annot_head") or 1.0)
            select_nearest(self.head_box, hs)
            tr = round((1 - float(s.get("annot_opacity") or 1.0)) * 100)
            select_nearest(self.opacity_box, tr)
        self.a_navigator.setChecked(bool(s.get("navigator")))
        for tab in self.all_tabs():
            tab.set_sidebar(bool(s.get("show_sidebar")))
            self._apply_tab_prefs(tab)
        self._apply_colors()

    def _annot_color(self, kind: str) -> tuple:
        c = (self.settings.get("annot_colors") or {}).get(kind)
        return tuple(c) if c else ANNOT_DEFAULT_COLORS.get(kind, (0.9, 0.1, 0.1))

    def _annot_style(self, kind: str):
        return self._annot_color(kind), float(self.settings.get("annot_width"))

    def _apply_tab_prefs(self, tab: DocumentTab):
        s = self.settings
        tool = s.get("tool")
        from PySide6.QtGui import QColor
        for v in tab.views:
            v.set_page_color(s.get("page_color"))
            v.set_tool(tool)
            v.annot_color = QColor.fromRgbF(*self._annot_color(tool)[:3])
            v.meas.color = QColor.fromRgbF(*self._annot_color("measure_area" if tool == "measure_area" else "measure")[:3])
            v.laser_color = QColor(s.get("laser_tool_color") or "#ff2020")
            v.laser_life = float(s.get("laser_seconds") or 1.5)
            v.annot_width = float(s.get("annot_width"))
            v.annot_alpha = float(s.get("annot_opacity") or 1.0)       # 描いている途中の見た目
            v.annot_dash = int(s.get("annot_dash") or 0)
            v.set_navigator(bool(s.get("navigator")))
        tab.set_split_vertical(bool(s.get("split_vertical")))
        tab.set_scroll_sync(bool(s.get("split_sync")))
        tab.annot_style = self._annot_style
        tab.draw_extras = self._draw_extras
        tab.text_style = self._text_style
        tab.stamp_provider = self._stamp_image
        tab.annot_author = s.get("annot_author") or getpass.getuser()
        tab.make_backup = bool(s.get("make_backup"))
        tab.line_ends = self._line_ends_for
        tab.grid.set_thumb_width(int(s.get("grid_size")))
        tab.details.restore_header_state(s.get("details_header") or "")
        self._push_measure_scale(tab)
        tab.auto_reload = bool(s.get("auto_reload"))

    def _on_scheme_changed(self):
        theme.refresh_stylesheet()
        self._apply_colors()

    def _apply_colors(self):
        bg = theme.viewer_background()
        for k, a in self.tool_actions.items():
            a.setIcon(self._tool_icon(k))
        if hasattr(self, "_default_shortcuts"):     # テーマが変わったら線の色を合わせて描き直す
            self._assign_icons()
        for tab in self.all_tabs():
            for v in tab.views:
                v.set_background(bg)
            tab.thumbs.viewport().update()

    def toggle_theme(self):
        """今の見た目（ライト / ダーク）の反対にする（「Windows に合わせる」のときも、今の見た目の反対）。"""
        self._set_pref("theme", "light" if theme.is_dark() else "dark")

    def _set_pref(self, key: str, value):
        self.settings.set(key, value)
        self.settings.save()
        self.apply_settings(full=key in ("theme", "toolbar_style", "icon_size", "ui_font_size"))
        if key == "tool":
            self._set_pref_tool_hook(value)

    def open_settings(self):
        dlg = SettingsDialog(self.settings, self)
        dlg.applied.connect(lambda: (self.apply_settings(), self._refresh_recent()))   # 「適用」
        if dlg.exec():
            dlg.apply()
            self.apply_settings()
            self._refresh_recent()

    def _restore_window(self):
        s = self.settings
        try:
            if s.get("geometry"):
                self.restoreGeometry(QByteArray.fromBase64(s.get("geometry").encode()))
            if s.get("window_state"):
                self.restoreState(QByteArray.fromBase64(s.get("window_state").encode()))
        except Exception:
            pass

    def _save_window(self):
        s = self.settings
        s.set("geometry", bytes(self.saveGeometry().toBase64()).decode())
        s.set("window_state", bytes(self.saveState().toBase64()).decode())
        tab = self.current_tab()
        if tab and tab.sidebar_width():
            s.set("sidebar_width", tab.sidebar_width())

    # ================================================================ タブ
    def _make_home(self) -> StartPage:
        h = StartPage(self)
        h.openRequested.connect(self.open_dialog)
        h.fileRequested.connect(lambda p: self.open_files([p]))
        h.removeRequested.connect(self._remove_recent)
        h.clearRequested.connect(self._clear_recent)
        h.newRequested.connect(self.new_pdf)
        h.collectRequested.connect(self.open_collect_tab)
        self._homes.append(h)
        return h

    def open_home_tab(self):
        """「+」: ホーム（ファイルを開く・新規作成・ページ集め・最近のファイル）のタブを開く。"""
        for i in range(self.tabs.count()):
            if self.tabs.widget(i) in self._homes[1:]:
                self.tabs.setCurrentIndex(i)
                return
        h = self._make_home()
        h.set_recent(self.settings.recent_files())
        i = self.tabs.addTab(h, "ホーム")
        self.tabs.setCurrentIndex(i)
        self.stack.setCurrentWidget(self.tabs)
        self._update_ui()

    def _drop_home_tab(self):
        """ファイルを開いたら、ホームのタブは閉じる。"""
        for h in self._homes[1:]:
            i = self.tabs.indexOf(h)
            if i >= 0:
                self.tabs.removeTab(i)
                self._homes.remove(h)
                h.deleteLater()

    def new_pdf(self):
        """白紙の PDF（用紙・向き・枚数を選ぶ）を新しいタブで作る。"""
        dlg = NewPdfDialog(self)
        if not dlg.exec():
            return
        size, n = dlg.values()
        tab = self._add_tab(PdfDocument.blank(size, n))
        self._apply_initial_view(tab)
        self._update_ui()

    def open_collect_tab(self):
        """ページ集めのタブを開く（なければ作る）。"""
        for t in self.collect_tabs():
            self.tabs.setCurrentWidget(t)
            self._drop_home_tab()
            return
        prev = self.tabs.currentWidget()
        t = CollectTab(self)
        t.message.connect(self.statusBar().showMessage)
        t.stateChanged.connect(lambda t=t: self._on_collect_state(t))
        i = self.tabs.addTab(t, t.title())
        self.tabs.setCurrentIndex(i)
        self.stack.setCurrentWidget(self.tabs)
        if prev in self._homes[1:]:
            self._drop_home_tab()
        self._update_ui()

    def collect_tabs(self) -> list[CollectTab]:
        return [self.tabs.widget(i) for i in range(self.tabs.count())
                if isinstance(self.tabs.widget(i), CollectTab)]

    def _on_collect_state(self, t: CollectTab):
        i = self.tabs.indexOf(t)
        if i >= 0:
            self.tabs.setTabText(i, t.title())

    def current_tab(self) -> DocumentTab | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, DocumentTab) else None

    def all_tabs(self) -> list[DocumentTab]:
        return [w for w in (self.tabs.widget(i) for i in range(self.tabs.count()))
                if isinstance(w, DocumentTab)]

    def _find_tab(self, path: str) -> DocumentTab | None:
        key = _same_file_key(path)
        for tab in self.all_tabs():
            if tab.path and _same_file_key(tab.path) == key:
                return tab
        return None

    def has_open_file(self, path: str) -> bool:
        """このウィンドウのタブでそのファイルを開いているか（ほかの起動からの問い合わせ用）。"""
        return self._find_tab(path) is not None

    def close_other_tabs(self, keep: DocumentTab):
        for t in list(self.all_tabs()):
            if t is not keep and not self.close_tab(t):
                break       # 保存の確認でキャンセルされたら、そこで止める

    def _cycle_tab(self, step: int):
        n = self.tabs.count()
        if n > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % n)

    def _add_tab(self, doc: PdfDocument) -> DocumentTab:
        tab = DocumentTab(doc, self)
        tab.thumbs.addAction(self.a_delete)
        tab.set_sidebar(bool(self.settings.get("show_sidebar")), int(self.settings.get("sidebar_width")))
        tab.stateChanged.connect(lambda t=tab: self._on_tab_state(t))
        tab.pageChanged.connect(lambda i, t=tab: t is self.current_tab() and self._show_page(i))
        tab.zoomChanged.connect(lambda z, t=tab: t is self.current_tab() and self._show_zoom(z))
        tab.message.connect(self.statusBar().showMessage)
        tab.annotPlaced.connect(lambda: self.tool_actions["hand"].trigger())
        tab.thumbMenuRequested.connect(self._thumb_menu)
        tab.viewModeChanged.connect(lambda _m, t=tab: t is self.current_tab() and self._update_mode_actions())
        tab.grid.sizeChanged.connect(lambda w: self.settings.set("grid_size", int(w)))
        tab.details.headerStateChanged.connect(lambda st: self.settings.set("details_header", st))
        self._wire_view(tab, tab.views[0])
        tab.viewAdded.connect(lambda v, t=tab: (self._wire_view(t, v), self._apply_tab_prefs(t)))
        tab.activeViewChanged.connect(lambda t=tab: t is self.current_tab() and self._update_ui())
        tab.splitChanged.connect(lambda t=tab: t is self.current_tab() and self._update_split_actions())
        tab.set_tag_colors(self._tag_colors())
        tab.color_filter.addRequested.connect(self._add_tag_color)
        tab.color_filter.removeRequested.connect(self._remove_tag_color)
        self._restore_sidebar_page(tab)
        tab.sidebar.currentChanged.connect(
            lambda i, t=tab: self.settings.set("sidebar_page", t.sidebar.tabText(i)))
        self._apply_tab_prefs(tab)
        prev = self.tabs.currentWidget()
        idx = self.tabs.addTab(tab, tab.title())
        self.tabs.setTabToolTip(idx, doc.path or "")
        self.tabs.setCurrentIndex(idx)
        self.stack.setCurrentWidget(self.tabs)
        if prev in self._homes[1:]:
            self._drop_home_tab()
        return tab

    def _wire_view(self, tab: DocumentTab, v: PageView):
        """タブのページ表示（分割表示の2つ目も）をステータスバーなどにつなぐ。"""
        v.set_background(theme.viewer_background())
        v.historyChanged.connect(lambda t=tab, v=v: t is self.current_tab() and v is t.active_view and self._update_nav())
        v.linkHovered.connect(lambda text: self.statusBar().showMessage(text) if text
                              else self.statusBar().clearMessage())
        v.message.connect(lambda text: self.statusBar().showMessage(text, 5000))
        v.openFileRequested.connect(self._open_linked_file)
        v.annotSelected.connect(lambda _k, t=tab, v=v: v is t.active_view and self._sync_annot_controls())
        v.measureScaleNeeded.connect(self.set_measure_scale)
        v.measureCalibrated.connect(self._finish_calibration)
        v.context_menu_hook = self._fill_view_menu

    def _fill_view_menu(self, m: QMenu, v: PageView):
        """ページ上の右クリックメニューに足す項目。"""
        tab = self.current_tab()
        if tab is None:
            return
        if v.has_selection():
            for kind, label in (("highlight", "選択した文字をハイライト"), ("underline", "選択した文字に下線"),
                                ("strikeout", "選択した文字に取り消し線")):
                m.addAction(self._tool_icon(kind), label, lambda k=kind: v.apply_markup(k))
            m.addSeparator()
        sel = v.selected_annot()
        if sel is not None:
            key = sel["key"]
            m.addAction("注釈を編集...", lambda: v.annotEditRequested.emit(key))
            cm = m.addMenu("注釈の色")
            for name, rgb in (("黄", (1.0, 0.9, 0.0)), ("赤", (0.9, 0.1, 0.1)), ("緑", (0.1, 0.7, 0.2)),
                              ("青", (0.1, 0.3, 0.9)), ("黒", (0.0, 0.0, 0.0))):
                cm.addAction(name, lambda c=rgb: self._recolor_annot(tab, v, key, c))
            m.addAction("注釈をコピー", lambda: tab.copy_annot(v))
            m.addAction("注釈を削除", lambda: v.annotDeleteRequested.emit(key))
            m.addSeparator()
        from .annots import CLIP
        if CLIP["specs"]:
            m.addAction("注釈を貼り付け（同じ位置）", lambda: tab.paste_annot(v))
            m.addSeparator()
        m.addAction(self.a_add_bookmark)
        m.addAction(self.a_fav_add)

    def _recolor_annot(self, tab: DocumentTab, v: PageView, key, rgb):
        owner = tab._owner_of(v)
        if owner.doc.text_spec(key) is not None:
            owner.edit_text_style(key, color=tuple(rgb))
            return
        if owner.doc.update_annot(key, color=rgb, desc="注釈の色を変更"):
            owner._after_annot(key)

    def _toggle_split(self):
        tab = self.current_tab()
        if not tab:
            return
        if tab.view_mode != "page":
            self.set_view_mode("page")
        tab.set_split(self.a_split_view.isChecked())
        self._update_split_actions()
        if tab.is_split():
            self.statusBar().showMessage("画面を分割しました。クリックした方の表示が操作の対象になります"
                                         "（もう一度 Ctrl+Shift+D で元に戻ります）", 6000)

    def _update_split_actions(self):
        tab = self.current_tab()
        self.a_split_view.setEnabled(tab is not None)
        self.a_split_view.setChecked(bool(tab and tab.is_split()))
        self.a_split_orient.setChecked(bool(self.settings.get("split_vertical")))
        self.a_split_sync.setChecked(bool(self.settings.get("split_sync")))

    def close_tab(self, tab: DocumentTab | None) -> bool:
        if tab is None:
            return False
        if not isinstance(tab, DocumentTab):       # ホーム・ページ集めのタブ
            self.tabs.setCurrentWidget(tab)
            if isinstance(tab, CollectTab):
                if not tab.maybe_save():
                    return False
                tab.close_documents()
            self.tabs.removeTab(self.tabs.indexOf(tab))
            if tab in self._homes[1:]:
                self._homes.remove(tab)
            tab.deleteLater()
            if self.tabs.count() == 0:
                self._refresh_recent()
                self.stack.setCurrentWidget(self.start)
            self._update_ui()
            return True
        self.tabs.setCurrentWidget(tab)
        if not tab.maybe_save():
            return False
        self._remember_page(tab)
        self.settings.save()
        recovery.remove(tab.recovery_key)
        for t in self.all_tabs():
            if t is not tab:
                t.linked_tab_closing(tab)
        tab.detach_split()
        self.tabs.removeTab(self.tabs.indexOf(tab))
        tab.close_document()
        tab.deleteLater()
        if self.tabs.count() == 0:
            self._refresh_recent()
            self.stack.setCurrentWidget(self.start)
        self._update_ui()
        return True

    def _on_tab_changed(self, _index: int):
        self._update_ui()
        tab = self.current_tab()
        if tab:
            state = self.settings.get("details_header") or ""
            if state and tab.details.header_state() != state:
                tab.details.restore_header_state(state)
            if tab.grid.model.tw != int(self.settings.get("grid_size")):
                tab.grid.set_thumb_width(int(self.settings.get("grid_size")))
            {"page": tab.view, "grid": tab.grid.list, "details": tab.details}[tab.view_mode].setFocus()

    # ---- 表示方法・ウィンドウ
    def set_view_mode(self, mode: str):
        tab = self.current_tab()
        if tab:
            tab.set_view_mode(mode)
        self._update_mode_actions()

    def _update_mode_actions(self):
        tab = self.current_tab()
        mode = tab.view_mode if tab else "page"
        self.mode_actions[mode].setChecked(True)
        for a in self.mode_actions.values():
            a.setEnabled(tab is not None)

    def _launch_window(self, path: str | None = None, extra: list[str] | None = None) -> bool:
        """このアプリを別のウィンドウ（別のプロセス）で起動する。"""
        import sys
        from PySide6.QtCore import QProcess
        args = ["--new-window"] + list(extra or []) + ([path] if path else [])
        if getattr(sys, "frozen", False):
            prog = sys.executable
        else:
            prog = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            if not os.path.exists(prog):
                prog = sys.executable
            main = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py")
            args = [main] + args
        ok = QProcess.startDetached(prog, args)
        ok = ok[0] if isinstance(ok, tuple) else ok
        if not ok:
            QMessageBox.warning(self, APP_NAME, "新しいウィンドウを起動できませんでした。")
        return bool(ok)

    def new_window(self):
        self._launch_window()

    def move_tab_to_new_window(self, tab: DocumentTab | None = None, pos=None) -> bool:
        """タブを新しいウィンドウ（別のプロセス）に移す。未保存の変更は一時ファイルにして持っていく。
        pos（画面上の位置）を渡すと、新しいウィンドウをそこに出す。"""
        tab = tab or self.current_tab()
        if not tab:
            return False
        extra = [f"--page={tab.view.current_page()}"]
        if pos is not None:
            extra.append(f"--pos={pos.x()},{pos.y()}")
        carry = None
        if tab.doc.is_modified or not tab.path:
            if tab.doc.source_encrypted():
                # パスワード付きのファイルは、編集中の内容を暗号化せずに一時ファイルへ書きたくないので保存してもらう
                ans = QMessageBox.question(self, APP_NAME, "パスワード付きのファイルに未保存の変更があります。"
                                           "保存してから新しいウィンドウに移しますか？")
                if ans != QMessageBox.StandardButton.Yes or not tab.save():
                    return False
            else:
                import tempfile
                import uuid
                folder = os.path.join(tempfile.gettempdir(), "pdf-viewer")
                os.makedirs(folder, exist_ok=True)
                carry = os.path.join(folder, f"carry_{uuid.uuid4().hex}.pdf")
                try:
                    tab.doc.save_copy_as(carry)
                except Exception as e:
                    QMessageBox.warning(self, APP_NAME, f"新しいウィンドウに移せませんでした。\n{type(e).__name__}: {e}")
                    return False
                extra += [f"--carry={carry}", f"--as={tab.path or ''}"]
        ok = self._launch_window(None if carry else tab.path, extra)
        if not ok:
            if carry:
                try:
                    os.remove(carry)
                except OSError:
                    pass
            return False
        if carry:
            tab.doc._saved_state = tab.doc._state()   # 内容は新しいウィンドウに渡したので、閉じるときに聞かない
        self.close_tab(tab)
        return True

    def open_carried(self, temp: str, orig: str | None, page: int | None = None) -> bool:
        """別のウィンドウから移ってきた、編集中の内容（一時ファイル）を開く。保存先は元のファイル。"""
        try:
            doc = PdfDocument.open(temp)
        except (EditError, OSError, PasswordRequired) as e:
            QMessageBox.warning(self, APP_NAME, f"移ってきた文書を開けませんでした。\n{e}")
            return False
        finally:
            try:
                os.remove(temp)
            except OSError:
                pass
        doc.path = os.path.abspath(orig) if orig else None
        doc._saved_state = None              # 未保存の変更あり（保存すると元のファイルに書く）
        tab = self._add_tab(doc)
        self._apply_initial_view(tab)
        if page is not None:
            tab.view.restore_state(max(0, min(page, doc.page_count - 1)), tab.view.fit_mode(), tab.view.zoom_percent())
        self._on_tab_state(tab)
        self._update_ui()
        return True

    def drag_tab(self, tab: DocumentTab, back_to: DocumentTab | None):
        """タブ見出しをタブバーの外へドラッグした。ページの上に落とせば分割の片側に表示、
        ウィンドウの外に落とせば新しいウィンドウで開く。"""
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QCursor, QDrag
        from .document_tab import TAB_MIME
        if tab not in self.all_tabs():
            return
        if back_to is not None and back_to is not tab and back_to in self.all_tabs():
            self.tabs.setCurrentWidget(back_to)   # 元のタブに戻して、そのページの上に落とせるようにする
        md = QMimeData()
        md.setData(TAB_MIME, tab.drag_key.encode())
        drag = QDrag(self.tabs.tabBar())
        drag.setMimeData(md)
        pm = tab.views[0].viewport().grab()
        if not pm.isNull():
            drag.setPixmap(pm.scaledToWidth(220, Qt.TransformationMode.SmoothTransformation))
        result = drag.exec(Qt.DropAction.LinkAction | Qt.DropAction.MoveAction)
        # どこにも受け取られず、ウィンドウの外で離した → 新しいウィンドウで開く
        # （ウィンドウの中の落とせない場所なら何もしない）
        if result == Qt.DropAction.IgnoreAction:
            pos = QCursor.pos()
            if not self.frameGeometry().contains(pos):
                self.move_tab_to_new_window(tab, pos)

    def _on_tab_state(self, tab: DocumentTab):
        i = self.tabs.indexOf(tab)
        if i >= 0:
            self.tabs.setTabText(i, tab.title())
            self.tabs.setTabToolTip(i, tab.path or "")
        cur = self.current_tab()
        if cur is not None and (tab is cur or cur.linked_tab() is tab):
            self._update_ui()

    def _choose_split_document(self, other):
        """分割表示メニュー: 片側に表示する文書を選ぶ（other は DocumentTab / None=この文書 / "file"=ファイルを開く）。"""
        tab = self.current_tab()
        if not tab:
            return
        if tab.view_mode != "page":
            self.set_view_mode("page")
        if other == "file":
            start = os.path.dirname(tab.path) if tab.path else ""
            path, _ = QFileDialog.getOpenFileName(self, "片側に表示する PDF", start, "PDF (*.pdf)")
            if not path:
                return
            if not self.open_file(path):
                return
            other = self.current_tab()
            self.tabs.setCurrentWidget(tab)
        tab.show_in_split(other)
        self._update_ui()

    def _rebuild_split_doc_menu(self):
        m = self.split_doc_menu
        m.clear()
        tab = self.current_tab()
        if not tab:
            return
        linked = tab.linked_tab() if tab.is_split() else None
        a = m.addAction("この文書", lambda: self._choose_split_document(None))
        a.setCheckable(True)
        a.setChecked(tab.is_split() and linked is None)
        others = [t for t in self.all_tabs() if t is not tab]
        if others:
            m.addSeparator()
        for t in others:
            a = m.addAction(t.title(), lambda t=t: self._choose_split_document(t))
            a.setCheckable(True)
            a.setChecked(linked is t)
            a.setToolTip(t.path or "")
        m.addSeparator()
        m.addAction(theme.icon("DocumentOpen"), "ファイルを開いて表示...",
                    lambda: self._choose_split_document("file"))

    def _remember_page(self, tab: DocumentTab):
        if tab.path:
            v = tab.view
            self.settings.set_last_page(tab.path, v.current_page(), v.fit_mode(), v.zoom_percent(),
                                        v.layout_options())

    # ================================================================ 状態表示
    def _update_ui(self):
        tab = self.current_tab()
        has = tab is not None
        doc = tab.doc if has else None
        edoc = tab.edit_tab().doc if has else None        # 元に戻す・保存の対象
        adoc = tab.active_doc() if has else None          # クリックした方の表示の文書
        for a in (self.a_save_as, self.a_extract, self.a_delete, self.a_rot_cw, self.a_rot_ccw,
                  self.a_dup, self.a_ins_after, self.a_ins_before, self.a_select_all,
                  self.a_zoom_in, self.a_zoom_out, self.a_fit_width, self.a_fit_page,
                  self.a_actual, self.a_close_tab):
            a.setEnabled(has)
        self.a_show_folder.setEnabled(bool(has and doc.path))
        self.a_save.setEnabled(bool(has and edoc.is_modified))
        for a, label, ok, desc in (
                (self.a_undo, "元に戻す", has and edoc.can_undo(), has and edoc.undo_text()),
                (self.a_redo, "やり直し", has and edoc.can_redo(), has and edoc.redo_text())):
            a.setEnabled(bool(ok))
            a.setText(label + (f"：{desc}" if ok else ""))   # メニューには内容も表示
            a.setIconText(label)                             # ツールバーは固定
            a.setToolTip(a.text())
        for a in (self.a_apply_redact, self.a_redact_hits,
                  self.a_crop, self.a_resize, self.a_nup, self.a_page_numbers, self.a_watermark,
                  self.a_fit_content,
                  self.a_export_images, self.a_extract_images, self.a_attachments, self.a_protect,
                  self.a_sign, self.a_verify_sig,
                  self.a_unprotect, self.a_flatten, self.a_flatten_all,
                  self.a_blank, self.a_ins_images, self.a_duplex, self.a_reverse,
                  self.a_prev_file, self.a_next_file,
                  self.a_annot_visible, self.a_annot_panel, self.a_compare,
                  self.a_split, self.a_select_range, self.a_replace, self.a_gray, self.a_gray_all,
                  self.a_ocr, self.a_ocr_all, self.a_compress, self.a_add_bookmark,
                  self.a_find, self.a_find_next, self.a_find_prev, self.a_copy, self.a_paste_annot, self.a_print,
                  self.a_props, *self.tool_actions.values(),
                  self.a_vrot_cw, self.a_vrot_ccw, self.a_present, self.a_present_cur,
                  self.a_outline, self.a_tags,
                  *self.layout_actions.values(), self.a_cover, self.a_rtl):
            a.setEnabled(has)
        if has:
            opt = tab.active_view.layout_options()
            if opt["continuous"]:
                key = "facing_cont" if opt["facing"] else "continuous"
            else:
                key = "facing" if opt["facing"] else "single"
            self.layout_actions[key].setChecked(True)
            self.a_cover.setChecked(opt["cover"])
            self.a_rtl.setChecked(opt["rtl"])
        if has:
            self.a_annot_visible.setChecked(tab.doc.show_annots)
        self._update_nav()
        self._update_mode_actions()
        self._update_split_actions()
        self.a_move_window.setEnabled(bool(has))
        self.zoom_box.setEnabled(has)
        self.page_edit.setEnabled(has)
        if has:
            self.setWindowTitle(f"{tab.title()} - {APP_NAME}")
            self.page_total.setText(f" / {adoc.page_count} ")
            self._show_page(tab.active_view.current_page())
            self._show_zoom(tab.active_view.zoom_percent())
        else:
            self.setWindowTitle(APP_NAME)
            self.page_total.setText(" / 0 ")
            self.page_edit.setText("")
            self.status_page.setText("")
            self.status_zoom.setText("")
            self._sync_zoom_checks()
            self.zoom_box.setEditText("")

    def _update_nav(self):
        tab = self.current_tab()
        self.a_back.setEnabled(bool(tab and tab.active_view.can_go_back()))
        self.a_fwd.setEnabled(bool(tab and tab.active_view.can_go_forward()))

    def _show_page(self, i: int):
        tab = self.current_tab()
        if not tab:
            return
        doc = tab.active_doc()
        self.page_edit.setText(str(i + 1))
        self.page_total.setText(f" / {doc.page_count} ")
        label = doc.page_label(i)
        extra = f"（{label}）" if label and label != str(i + 1) else ""
        self.status_page.setText(f"{i + 1}{extra} / {doc.page_count} ページ")

    def _show_zoom(self, percent: float):
        tab = self.current_tab()
        self.status_zoom.setText(f"{percent:.0f}%")
        self.zoom_box.blockSignals(True)
        mode = tab.active_view.fit_mode() if tab else PageView.CUSTOM
        if mode == PageView.FIT_WIDTH:
            self.zoom_box.setEditText("幅に合わせる")
        elif mode == PageView.FIT_CONTENT:
            self.zoom_box.setEditText("余白を除いて幅に合わせる")
        elif mode == PageView.FIT_PAGE:
            self.zoom_box.setEditText("ページ全体")
        else:
            self.zoom_box.setEditText(f"{percent:.0f}%")
        self.zoom_box.blockSignals(False)
        self._sync_zoom_checks(mode, percent)

    def _sync_zoom_checks(self, mode=None, percent=None):
        """「幅に合わせる」「ページ全体」「実寸」のボタンを、今の表示の倍率に合わせて押された表示にする。"""
        tab = self.current_tab()
        if mode is None:
            mode = tab.active_view.fit_mode() if tab else None
            percent = tab.active_view.zoom_percent() if tab else None
        self.a_fit_width.setChecked(tab is not None and mode == PageView.FIT_WIDTH)
        self.a_fit_page.setChecked(tab is not None and mode == PageView.FIT_PAGE)
        self.a_actual.setChecked(tab is not None and mode == PageView.CUSTOM
                                 and percent is not None and round(percent) == 100)

    def _apply_zoom_text(self, text: str):
        tab = self.current_tab()
        if not tab:
            return
        v = tab.active_view
        if text == "幅に合わせる":
            v.fit_width()
        elif text == "余白を除いて幅に合わせる":
            v.fit_content()
        elif text == "ページ全体":
            v.fit_page()
        else:
            try:
                v.set_zoom_percent(float(text.replace("%", "").strip()))
            except ValueError:
                self._show_zoom(v.zoom_percent())
        v.setFocus()

    def _jump_to_page(self):
        tab = self.current_tab()
        if tab:
            text = self.page_edit.text().strip()
            try:
                tab.active_view.navigate_to(int(text) - 1)
            except ValueError:
                # 数字以外は PDF の論理ページ番号（i, ii, A-1 など）として探す
                doc = tab.active_doc()
                for i in range(doc.page_count):
                    if doc.page_label(i).lower() == text.lower():
                        tab.active_view.navigate_to(i)
                        break
                else:
                    self.statusBar().showMessage(f"ページ「{text}」は見つかりません", 3000)
            tab.view.setFocus()

    def _toggle_sidebar(self):
        self._set_pref("show_sidebar", self.a_sidebar.isChecked())

    # ---- 注釈
    def _set_pref_tool_hook(self, tool: str):
        """ハイライト等を選んだとき、すでに文字が選ばれていればすぐ付ける。"""
        tab = self.current_tab()
        if tab and tool in ("highlight", "underline", "strikeout") and tab.active_view.has_selection():
            tab.active_view.apply_markup(tool)

    # ---- 計測（縮尺・長さ・面積）
    def _measure_owner(self) -> DocumentTab | None:
        tab = self.current_tab()
        return tab.edit_tab() if tab else None

    def _saved_scale(self, tab: DocumentTab):
        """この文書の縮尺 (mm/pt, 表示名)。保存されたファイルは設定から、無題はそのタブだけ。"""
        v = getattr(tab, "measure_scale", None)
        if v is None and tab.path:
            d = (self.settings.get("measure_scales") or {}).get(os.path.normcase(os.path.abspath(tab.path)))
            if isinstance(d, dict) and d.get("mm_per_pt"):
                v = (float(d["mm_per_pt"]), str(d.get("label", "")))
        return v

    def _push_measure_scale(self, tab: DocumentTab):
        v = self._saved_scale(tab)
        for view in tab.views:
            if view.doc is tab.doc:
                view.meas.set_scale(*(v if v else (None, "")))

    def _store_measure_scale(self, tab: DocumentTab, mm_per_pt: float, label: str):
        tab.measure_scale = (mm_per_pt, label)
        if tab.path:
            d = dict(self.settings.get("measure_scales") or {})
            d[os.path.normcase(os.path.abspath(tab.path))] = {"mm_per_pt": mm_per_pt, "label": label}
            if len(d) > 200:                       # 古いものから捨てる
                d = dict(list(d.items())[-200:])
            self.settings.set("measure_scales", d)
            self.settings.save()
        for view in tab._own_views():
            view.meas.set_scale(mm_per_pt, label)
            view.viewport().update()

    def set_measure_scale(self):
        """縮尺を設定する（1:N、または図面の中の長さが分かる2点から）。"""
        tab = self._measure_owner()
        if tab is None:
            return
        from .measure import ScaleDialog
        v = self._saved_scale(tab)
        dlg = ScaleDialog(v[1] if v else "", self)
        if not dlg.exec():
            return
        if dlg.choice == "ratio":
            from .measure import MM_PER_PT
            self._store_measure_scale(tab, MM_PER_PT * dlg.ratio, f"1:{dlg.ratio:g}")
            self.statusBar().showMessage(f"縮尺を 1:{dlg.ratio:g} にしました。計測メニューから長さ・面積を測れます", 6000)
        elif dlg.choice == "calibrate":
            self._set_pref("tool", "measure")
            tab.active_view.start_calibration()

    def _finish_calibration(self, pt_len: float):
        """2点を測り終えたあと、その実際の長さを聞いて縮尺にする。"""
        from PySide6.QtWidgets import QInputDialog
        from .measure import MM_PER_PT, parse_length_mm
        tab = self._measure_owner()
        if tab is None:
            return
        text, ok = QInputDialog.getText(
            self, "縮尺の設定", "その2点の実際の長さを入力してください\n（例: 3600　3600mm　3.6m。単位なしは mm）")
        if not ok:
            return
        mm = parse_length_mm(text)
        if mm is None:
            QMessageBox.warning(self, APP_NAME, "長さを読み取れませんでした。「3600」「3.6m」のように入力してください。")
            return
        per_pt = mm / pt_len
        n = per_pt / MM_PER_PT
        self._store_measure_scale(tab, per_pt, f"約 1:{n:.4g}（2点から設定）")
        self.statusBar().showMessage(f"縮尺を 約 1:{n:.4g} にしました。計測メニューから長さ・面積を測れます", 6000)

    def clear_measurements(self):
        """距離・面積の注釈をすべて消す（測っている途中のものも捨てる）。"""
        tab = self.current_tab()
        if tab is None:
            return
        for view in tab.views:
            view.meas.cancel()
            view.viewport().update()
        tab.edit_tab().clear_measure_annots()

    def _toggle_annots(self):
        tab = self.current_tab()
        if tab:
            tab.set_annots_visible(self.a_annot_visible.isChecked())

    def _show_annot_panel(self):
        tab = self.current_tab()
        if tab:
            if not self.a_sidebar.isChecked():
                self.a_sidebar.setChecked(True)
                self._toggle_sidebar()
            tab.sidebar.setCurrentWidget(tab.annot_panel)

    def _current_annot_kind(self) -> str:
        tool = self.settings.get("tool")
        if tool in MEASURE_TOOLS:
            return tool
        return tool if tool in ANNOT_TOOLS else "rect"

    TEXT_PREFS = {"font": "text_font", "fontsize": "text_size", "align": "text_align", "valign": "text_valign",
                  "fill": "text_fill", "halo": "text_halo", "text_bg": "text_bg"}

    def _text_style(self) -> dict:
        """新しく書くテキストボックスの見た目（設定から）。"""
        s = self.settings
        out = {k: s.get(p) for k, p in self.TEXT_PREFS.items()}
        out["font"] = out["font"] or ""
        out["fontsize"] = float(out["fontsize"] or 12)
        out["align"], out["valign"] = int(out["align"] or 0), int(out["valign"] or 0)
        for k in ("fill", "halo", "text_bg"):
            out[k] = tuple(out[k]) if out[k] else None
        out["color"] = tuple(self._annot_color("freetext"))
        out["opacity"] = float(s.get("annot_opacity") or 1.0)
        out["width"] = 0.0
        return out

    def _set_text_style(self, changes: dict):
        """ツールウィンドウのテキストボックスの設定が変わった: 書いている途中の入力欄 → 選んでいるテキストボックス →
        次に書くものの設定 の順に効かせる（書いている途中は、次に書くものの設定も変える）。"""
        tab = self.current_tab()
        v = tab.active_view if tab else None
        editing = v is not None and v.text_editor() is not None
        if editing:
            v.set_text_style(**changes)
        else:
            sel, owner = self._selected_for_edit()
            if sel is not None and sel.get("kind") == "freetext" and owner.doc.text_spec(sel["key"]) is not None:
                owner.edit_text_style(sel["key"], **changes)
                return
        for k, val in changes.items():
            if k in self.TEXT_PREFS:
                self.settings.set(self.TEXT_PREFS[k], list(val) if isinstance(val, tuple) else val)
        self.settings.save()
        if not editing:
            self.text_ctl.set_values(self._text_style())

    def _draw_extras(self, kind: str) -> dict:
        """新しく描く図形の 透明度・線の種類・矢印の大きさ（設定から）。"""
        s = self.settings
        out = {"opacity": float(s.get("annot_opacity") or 1.0), "dash": int(s.get("annot_dash") or 0)}
        if kind in ("line", "arrow"):
            out["head"] = float(s.get("annot_head") or 1.0)
        return out

    def _selected_for_edit(self):
        """手のひらツールで選んでいる注釈（なければ None）と、その文書のタブ。"""
        tab = self.current_tab()
        sel = tab.active_view.selected_annot() if tab else None
        if sel is not None and self.settings.get("tool") == "hand":
            return sel, tab.edit_tab()
        return None, None

    WIDTH_KINDS = ("rect", "circle", "line", "arrow", "ink", "measure", "measure_area")

    def _set_width(self):
        v = float(self.width_box.currentData())
        sel, owner = self._selected_for_edit()
        if sel is not None and sel.get("kind") in self.WIDTH_KINDS:
            if owner.doc.update_annot(sel["key"], width=v, desc="線の太さを変更"):
                owner._after_annot(sel["key"])
            return
        self._set_pref("annot_width", v)

    def _sync_annot_controls(self, *_):
        """手のひらツールで注釈を選んだら、色・太さ・線の種類・透明度の表示をその注釈の値に合わせる
        （選び直すと、次に描くものの設定に戻る）。"""
        try:
            sel, _owner = self._selected_for_edit()
            if sel is None:
                self.apply_settings(full=False)
                return
            if sel.get("color"):
                self.color_btn.setIcon(swatch(tuple(sel["color"]), 18))
            if sel.get("kind") in self.WIDTH_KINDS and sel.get("width"):
                select_nearest(self.width_box, sel["width"])
            if sel.get("dash") is not None:
                self.dash_box.setCurrentIndex(max(0, self.dash_box.findData(int(sel["dash"]))))
            if sel.get("head") is not None:
                hs = float(sel["head"])
                select_nearest(self.head_box, hs)
            if sel.get("kind") == "freetext" and getattr(self, "text_ctl", None) is not None:
                spec = _owner.doc.text_spec(sel["key"])
                if spec is not None:
                    from dataclasses import asdict
                    self.text_ctl.set_values(asdict(spec))
                    self.color_btn.setIcon(swatch(tuple(spec.color), 18))     # 文字の色
            tr = round((1 - float(sel.get("opacity") or 1.0)) * 100)
            select_nearest(self.opacity_box, tr)
        except Exception:
            pass

    def _set_dash(self):
        v = self.dash_box.currentData()
        sel, owner = self._selected_for_edit()
        if sel is not None and sel.get("dash") is not None:
            if owner.doc.update_annot(sel["key"], dash=v, desc="線の種類を変更"):
                owner._after_annot(sel["key"])
            return
        self._set_pref("annot_dash", int(v))

    def _set_head(self):
        v = float(self.head_box.currentData())
        sel, owner = self._selected_for_edit()
        if sel is not None and sel.get("head") is not None:
            if owner.doc.update_annot(sel["key"], head=v, desc="矢印の大きさを変更"):
                owner._after_annot(sel["key"])
            return
        self._set_pref("annot_head", v)

    def _set_opacity(self):
        op = 1 - int(self.opacity_box.currentData()) / 100
        sel, owner = self._selected_for_edit()
        if sel is not None:
            if owner.doc.update_annot(sel["key"], opacity=op, desc="透明度を変更"):
                owner._after_annot(sel["key"])
            return
        self._set_pref("annot_opacity", op)

    def _set_annot_color(self, rgb, opacity=None):
        """色を変える（選んでいる注釈、なければ次から描く図形）。opacity を渡すと透明度もいっしょに（蛍光ペンの色）。"""
        tab = self.current_tab()
        sel = tab.active_view.selected_annot() if tab else None
        if tab and tab.active_view.text_editor() is not None:      # 書いている途中の文字の色
            tab.active_view.set_text_style(color=tuple(rgb))
            colors = dict(self.settings.get("annot_colors") or {})
            colors["freetext"] = list(rgb)
            self.settings.set("annot_colors", colors)
            return
        if sel is not None and self.settings.get("tool") == "hand":
            owner = tab.edit_tab()
            if sel.get("kind") == "freetext" and owner.doc.text_spec(sel["key"]) is not None:
                owner.edit_text_style(sel["key"], color=tuple(rgb),
                                      **({"opacity": float(opacity)} if opacity is not None else {}))
                return
            if owner.doc.update_annot(sel["key"], color=rgb, opacity=opacity, desc="注釈の色を変更"):   # 選択中の注釈の色を変える
                owner._after_annot(sel["key"])
            return
        colors = dict(self.settings.get("annot_colors") or {})
        colors[self._current_annot_kind()] = list(rgb)
        if opacity is not None:
            self.settings.set("annot_opacity", float(opacity))
        self._set_pref("annot_colors", colors)

    def _pick_annot_color(self):
        from PySide6.QtGui import QColor
        cur = self._annot_color(self._current_annot_kind())
        c = QColorDialog.getColor(QColor.fromRgbF(*cur[:3]), self, "注釈の色")
        if c.isValid():
            self._set_annot_color((c.redF(), c.greenF(), c.blueF()))

    def _choose_stamp(self, key: str):
        self.settings.set("stamp", key)
        self._set_pref("tool", "stamp")
        self._rebuild_stamp_menu()

    def _rebuild_stamp_menu(self):
        """スタンプの種類メニュー: 決まったスタンプ・マイスタンプ・作成・画像。"""
        m = self.stamp_menu
        m.clear()
        cur = self.settings.get("stamp") or "approved"
        m.addSection("決まったスタンプ")
        for pid, a in self.stamp_actions.items():
            a.setChecked(pid == cur)
            png, _r = stamps.preset_stamp(pid, bool(self.settings.get("stamp_date")))
            a.setIcon(self._stamp_icon(png))
            m.addAction(a)
        m.addAction(self.a_stamp_date)
        saved = self.settings.get("custom_stamps") or []
        if saved:
            m.addSection("マイスタンプ")
            for k, st in enumerate(saved):
                png, _r = stamps.make(st)
                act = m.addAction(self._stamp_icon(png), st.get("name") or f"スタンプ{k + 1}",
                                  lambda k=k: self._choose_stamp(f"custom:{k}"))
                act.setCheckable(True)
                act.setChecked(cur == f"custom:{k}")
        m.addSeparator()
        m.addAction(self.a_stamp_designer)
        m.addAction(self.a_stamp_image)

    @staticmethod
    def _stamp_icon(png: bytes):
        from PySide6.QtGui import QIcon, QPixmap
        pm = QPixmap()
        pm.loadFromData(png)
        return QIcon(pm.scaled(48, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def _stamp_designer(self):
        saved = self.settings.get("custom_stamps") or []
        cur = self.settings.get("stamp") or ""
        sel = int(cur.split(":")[1]) if cur.startswith("custom:") else 0
        dlg = StampDialog(saved, sel, self)
        if dlg.exec():
            self.settings.set("custom_stamps", dlg.stamps_list)
            self._stamp_cache.clear()
            self._choose_stamp(f"custom:{dlg.selected}")

    def _custom_stamp_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "スタンプにする画像", "",
                                              "画像 (*.png *.jpg *.jpeg *.bmp *.gif)")
        if path:
            self.settings.set("stamp_image", path)
            self._choose_stamp("image")

    def _stamp_image(self):
        """今のスタンプの画像 (PNG, 縦横比)。日付入りは日ごとに作り直す。"""
        s = self.settings
        kind = s.get("stamp") or "approved"
        saved = s.get("custom_stamps") or []
        key = (kind, s.get("stamp_image"), bool(s.get("stamp_date")), datetime.date.today(), repr(saved))
        if key not in self._stamp_cache:
            if kind.startswith("custom:"):
                k = int(kind.split(":")[1])
                res = stamps.make(saved[k]) if 0 <= k < len(saved) else stamps.preset_stamp("approved")
            elif kind == "image":
                res = stamps.image_stamp(s.get("stamp_image") or "")
                if res is None:
                    QMessageBox.warning(self, APP_NAME, "スタンプの画像を読み込めませんでした。")
                    return None
            else:
                res = stamps.preset_stamp(kind, bool(s.get("stamp_date")))
            self._stamp_cache[key] = res
        return self._stamp_cache[key]

    # ---- 線の端の形
    def _line_kind(self) -> str:
        tool = self.settings.get("tool")
        return "line" if tool == "line" else "arrow"

    def _line_ends_for(self, kind: str) -> tuple:
        v = (self.settings.get("line_ends") or {}).get(kind)
        return tuple(v) if v else ((0, 0) if kind == "line" else (0, 4))

    def _set_line_ends(self):
        le = (self.le_start_box.currentData(), self.le_end_box.currentData())
        tab = self.current_tab()
        sel = tab.active_view.selected_annot() if tab else None
        if sel is not None and sel.get("points") is not None and self.settings.get("tool") == "hand":
            owner = tab.edit_tab()
            if owner.doc.update_annot(sel["key"], le=le, desc="線の端の形を変更"):   # 選択中の線を変える
                owner._after_annot(sel["key"])
            return
        ends = dict(self.settings.get("line_ends") or {})
        ends[self._line_kind()] = list(le)
        self._set_pref("line_ends", ends)

    # ---- 第7段階: ショートカット・コマンドパレット・比較
    def _action_ids(self) -> dict:
        """ショートカットを変えられる機能 {id: QAction}（属性名から自動で作る）。"""
        out = {}
        for name, val in vars(self).items():
            if name.startswith("a_") and isinstance(val, QAction) and val.text():
                out[name[2:]] = val
        for prefix, group in (("tool_", self.tool_actions), ("layout_", self.layout_actions),
                              ("color_", self.color_actions), ("theme_", self.theme_actions)):
            for k, a in group.items():
                out[prefix + k] = a
        return out

    def _capture_default_shortcuts(self):
        self._default_shortcuts = {k: list(a.shortcuts()) for k, a in self._action_ids().items()}

    def _apply_shortcuts(self):
        over = self.settings.get("shortcuts") or {}
        for k, a in self._action_ids().items():
            if k in over:
                seqs = [QKeySequence(x) for x in over[k].split(";") if x]
            else:
                seqs = self._default_shortcuts.get(k, [])
            a.setShortcuts(seqs)
            tip = a.text().split("：")[0].rstrip(".")
            if seqs:
                tip += f"  ({seqs[0].toString(QKeySequence.SequenceFormat.NativeText)})"
            a.setToolTip(tip)
            if seqs and a is not self.a_delete and a not in self.actions():
                self.addAction(a)     # メニューを隠した全画面中も効くように

    def customize_shortcuts(self):
        ids = self._action_ids()
        current = {k: list(a.shortcuts()) for k, a in ids.items()}
        dlg = ShortcutDialog(ids, self._default_shortcuts, current, self)
        if dlg.exec():
            self.settings.set("shortcuts", dlg.overrides())
            self.settings.save()
            self._apply_shortcuts()

    def show_palette(self):
        entries = []
        seen = set()
        for k, a in sorted(self._action_ids().items(), key=lambda kv: kv[1].text()):
            if a in seen or a is self.a_palette:
                continue
            seen.add(a)
            label = display_label(k, a)
            sc = "、".join(q.toString(QKeySequence.SequenceFormat.NativeText) for q in a.shortcuts())
            entries.append((label, a.icon(), sc, a.trigger, a.isEnabled()))
        for path in self.settings.recent_files()[:10]:
            entries.append((f"最近使ったファイル: {os.path.basename(path)}", theme.icon("DocumentOpenRecent"), "",
                            lambda p=path: self.open_files([p]), True))
        for tab in self.all_tabs():
            entries.append((f"タブ: {tab.title()}", theme.icon("WindowNew"), "",
                            lambda t=tab: self.tabs.setCurrentWidget(t), True))
        self._palette = CommandPalette(entries, self)
        self._palette.popup(self)

    def compare_dialog(self):
        tab = self.current_tab()
        if not tab:
            return
        start = os.path.dirname(tab.path) if tab.path else ""
        path, _ = QFileDialog.getOpenFileName(self, f"「{tab.title().rstrip('*')}」と比べる PDF", start, "PDF (*.pdf)")
        if not path:
            return
        from .compare import open_compare
        try:
            self._compare = open_compare(self, tab.doc, tab.title().rstrip("*"), path)
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")

    # ---- アイコン（テーマにない機能は自作アイコンを割り当てる）
    def _assign_icons(self):
        names = {
            "extract": "extract", "split": "split", "compress": "compress", "settings": "settings",
            "find_next": "find_next", "find_prev": "find_prev", "dup": "dup", "ins_before": "ins_before",
            "ins_after": "ins_after", "replace": "replace", "gray": "gray", "gray_all": "gray_all", "ocr": "ocr", "ocr_all": "ocr", "sign": "sign",
            "select_all": "select_all", "select_range": "select_range", "add_bookmark": "add_bookmark",
            "fit_page": "fit_page", "actual": "actual", "sidebar": "sidebar", "next_tab": "next_tab",
            "prev_tab": "prev_tab", "tb_icon": "tb_icon", "tb_text": "tb_text", "ic_small": "icon_small",
            "ic_large": "icon_large", "cover": "cover", "rtl": "rtl", "vrot_cw": "vrot_cw",
            "vrot_ccw": "vrot_ccw", "exit_full": "exit_full", "present_cur": "present_cur",
            "outline": "outline", "merge": "merge", "toolbar_custom": "toolbar_custom",
            "annot_color": "annot_color", "stamp_designer": "stamp_custom", "stamp_image": "stamp_image",
            "stamp_date": "stamp_date", "annot_toolbar": "annot_toolbar", "navigator": "navigator",
            "mode_page": "mode_page", "mode_grid": "mode_grid", "mode_details": "mode_details",
            "new_window": "new_window", "move_window": "move_window",
            "new_pdf": "image_pdf", "collect": "merge", "home_tab": "new_window",
            "split_view": "split_view", "split_orient": "split_orient", "split_sync": "split_sync",
            "shortcuts": "shortcuts", "palette": "palette", "compare": "compare",
            "blank": "blank_page", "ins_images": "image_page", "from_images": "image_pdf",
            "duplex": "duplex", "reverse": "reverse", "prev_file": "prev_file", "next_file": "next_file",
            "present_settings": "present_settings",
            "export_images": "export_images", "extract_images": "extract_images", "attachments": "attachment",
            "protect": "lock", "unprotect": "unlock", "flatten": "flatten", "flatten_all": "flatten_all",
            "crop": "crop", "resize": "resize", "nup": "nup", "page_numbers": "page_numbers",
            "watermark": "watermark", "fit_content": "fit_content", "tags": "tag",
            "apply_redact": "apply_redact", "redact_hits": "redact_hits", "fav_add": "fav_add",
            "fav_manage": "fav_manage",
            "annot_visible": "eye", "annot_panel": "list", "theme_toggle": "theme_toggle",
            "meas_scale": "meas_scale", "meas_clear": "meas_clear", "laser_color": "annot_color",
        }
        for attr, icon_name in names.items():
            a = getattr(self, "a_" + attr, None)
            if a is not None:
                a.setIcon(self._tool_icon(icon_name))
        for k, a in self.layout_actions.items():
            a.setIcon(self._tool_icon(k))
        for k, a in self.color_actions.items():
            a.setIcon(self._tool_icon("color_" + k))
        for k, a in self.theme_actions.items():
            a.setIcon(self._tool_icon("theme_" + k))
        for k, a in self.tool_actions.items():
            a.setIcon(self._tool_icon(k))
        self.toolbar_menu.setIcon(self._tool_icon("toolbar_custom"))
        if hasattr(self, "stamp_menu"):
            self.stamp_menu.setIcon(self._tool_icon("stamp"))
        if hasattr(self, "split_menu"):
            self.split_menu.setIcon(self._tool_icon("split_view"))

    # ---- コピー・印刷・プロパティ
    def _copy(self):
        tab = self.current_tab()
        if not tab:
            return
        if tab.pages_focused():                    # 左のページ一覧にいるときはページをコピー
            tab.copy_pages()
            return
        v = tab.active_view
        if v.selected_annot() is not None and not v.has_selection():    # 注釈を選んでいるときは注釈をコピー
            tab.copy_annot(v)
        elif not v.copy_selection():
            self.statusBar().showMessage("テキストが選択されていません（テキスト選択ツールでドラッグして選びます）", 4000)

    def _paste_annot(self):
        tab = self.current_tab()
        if tab:
            if tab.pages_focused():                # 左のページ一覧にいるときはページを貼り付け
                tab.paste_pages()
            else:
                tab.paste_annot(tab.active_view)

    def print_current(self):
        tab = self.current_tab()
        if tab:
            PrintDialog(tab.doc, tab.view.current_page(), tab.thumbs.selected_rows(), self.settings,
                        tab.title().rstrip("*"), self).exec()

    def _add_bookmark(self):
        tab = self.current_tab()
        if tab:
            self._show_outline()
            tab.outline.add()

    def merge_dialog(self):
        tab = self.current_tab()
        start = os.path.dirname(tab.path) if tab and tab.path else ""
        initial = [tab.path] if tab and tab.path else []
        dlg = MergeDialog(start, initial, self)
        if not dlg.exec():
            return
        paths = dlg.list.paths()
        passwords = {}
        for p in paths:            # パスワード付きのものは先に聞いておく
            try:
                from .document import load_pdf
                load_pdf(p).close()
            except PasswordRequired:
                from PySide6.QtWidgets import QInputDialog
                pw, ok = QInputDialog.getText(self, APP_NAME, f"{os.path.basename(p)} のパスワード:",
                                              QLineEdit.EchoMode.Password)
                if not ok:
                    return
                passwords[p] = pw
            except (EditError, OSError) as e:
                QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")
                return
        try:
            doc = PdfDocument.merge(paths, passwords, dlg.bookmarks.isChecked())
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"結合できませんでした。\n{e}")
            return
        new = self._add_tab(doc)
        self._apply_initial_view(new)
        self._update_ui()
        self.statusBar().showMessage(f"{len(paths)} 個のファイルを結合しました（{doc.page_count} ページ）。"
                                     "Ctrl+S で保存してください", 8000)

    # ---- 自動保存・復旧
    def _autosave(self):
        for tab in self.all_tabs():
            if tab.doc.is_modified:
                state = tab.doc._state()
                if getattr(tab, "_autosaved_state", None) != state:
                    try:
                        recovery.save(tab.recovery_key, tab.doc, tab.title().rstrip("*"))
                        tab._autosaved_state = state
                    except Exception:
                        pass
            elif getattr(tab, "_autosaved_state", None) is not None:
                recovery.remove(tab.recovery_key)
                tab._autosaved_state = None

    def check_recovery(self):
        """前回保存されずに終了したファイルがあれば復元するか聞く。"""
        items = recovery.list_all()
        if not items:
            return
        lines = []
        for m in items[:10]:
            t = datetime.datetime.fromtimestamp(m.get("time", 0)).strftime("%m/%d %H:%M")
            lines.append(f"・{m.get('title') or '無題'}（{m.get('pages', '?')} ページ、{t}）")
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("前回、保存されずに終了したファイルがあります。復元しますか？")
        box.setInformativeText("\n".join(lines))
        b_restore = box.addButton("復元する", QMessageBox.ButtonRole.AcceptRole)
        b_discard = box.addButton("破棄する", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("あとで", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_discard:
            for m in items:
                recovery.remove(m["key"])
        elif box.clickedButton() is b_restore:
            for m in items:
                self._restore(m)

    def _restore(self, m: dict):
        try:
            doc = PdfDocument.open(m["file"])
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"復元できませんでした。\n{e}")
            return
        original = m.get("path")
        doc.path = original if original and os.path.exists(os.path.dirname(original)) else None
        doc._saved_state = None          # 未保存の扱い（Ctrl+S で元の場所に保存できる）
        tab = self._add_tab(doc)
        tab.view.restore_state(0, PageView.FIT_WIDTH, 100)
        recovery.remove(m["key"])
        self._update_ui()
        self.statusBar().showMessage(f"復元しました: {m.get('title')}（保存するまで元のファイルは変わりません）", 8000)

    def show_properties(self):
        tab = self.current_tab()
        if tab:
            dlg = PropertiesDialog(tab.doc, tab.view.current_page(), self)
            if dlg.exec() and tab.doc.set_metadata(dlg.values()):
                tab.stateChanged.emit()
                self.statusBar().showMessage("文書の情報を変更しました（保存でファイルに書き込まれます）", 5000)

    # ---- ページの並べ方
    def _set_layout_mode(self, key: str):
        tab = self.current_tab()
        if not tab:
            return
        facing = key in ("facing", "facing_cont")
        continuous = key in ("continuous", "facing_cont")
        tab.active_view.set_layout(facing=facing, continuous=continuous)
        self._save_layout_default(tab)

    def _set_layout_flag(self, flag: str):
        tab = self.current_tab()
        if not tab:
            return
        value = (self.a_cover if flag == "cover" else self.a_rtl).isChecked()
        tab.active_view.set_layout(**{flag: value})
        self._save_layout_default(tab)

    def _save_layout_default(self, tab: DocumentTab):
        # 並べ方はファイルごとに覚える（_remember_page）。全体の既定は設定画面で選ぶ
        self._update_ui()

    def _restore_sidebar_page(self, tab):
        """最後に開いていたサイドバーのタブ（名前で覚える。v0.23 までの番号も読む）。"""
        name = self.settings.get("sidebar_page") or ""
        if not name:
            old = ("ページ", "しおり", "検索", "フォーム", "注釈")
            k = int(self.settings.get("sidebar_tab") or 0)
            name = old[k] if 0 <= k < len(old) else "ページ"
        for i in range(tab.sidebar.count()):
            if tab.sidebar.tabText(i) == name and tab.sidebar.isTabVisible(i):
                tab.sidebar.setCurrentIndex(i)
                return

    # ---- 色タグの色の一覧（設定 tag_colors。すべての文書で共通）
    def _tag_colors(self) -> list[str]:
        from .page_tags import norm_color
        return [c for c in (norm_color(x) for x in self.settings.get("tag_colors") or []) if c]

    def _set_tag_colors(self, colors):
        self.settings.set("tag_colors", list(colors))
        self.settings.save()
        for t in self.all_tabs():
            t.set_tag_colors(colors)

    def _add_tag_color(self):
        from PySide6.QtGui import QColor
        c = QColorDialog.getColor(QColor("#607D8B"), self, "色タグに使う色を追加")
        if not c.isValid():
            return
        from .page_tags import norm_color
        cur = self._tag_colors()
        new = norm_color(c.name())
        if new and new not in cur:
            self._set_tag_colors(cur + [new])

    def _remove_tag_color(self, color: str):
        """色の一覧から外す（ページに付いた印はそのまま。その文書を開いている間は一覧にも残る）。"""
        self._set_tag_colors([c for c in self._tag_colors() if c != color])

    def _show_outline(self):
        tab = self.current_tab()
        if tab:
            if not self.a_sidebar.isChecked():
                self.a_sidebar.setChecked(True)
                self._toggle_sidebar()
            tab.sidebar.setCurrentWidget(tab.outline)
            tab.outline.setFocus()

    def _open_linked_file(self, path: str, page: int):
        if self.open_file(path):
            tab = self.current_tab()
            if tab:
                QTimer.singleShot(0, lambda: tab.view.navigate_to(page))

    # ---- 全画面・プレゼンテーション
    def toggle_fullscreen(self):
        if self.isFullScreen():
            return self.exit_fullscreen()
        self._was_maximized = self.isMaximized()
        self._full_hidden = [w for w in (self.menuBar(), self.toolbar, self.annot_toolbar, self.statusBar(),
                                         self.tabs.tabBar()) if w.isVisible()]
        for w in self._full_hidden:
            w.hide()
        self.a_exit_full.setEnabled(True)
        self.showFullScreen()

    def exit_fullscreen(self):
        if not self.isFullScreen():
            return
        for w in getattr(self, "_full_hidden", ()):
            w.show()
        self._full_hidden = []
        self.a_exit_full.setEnabled(False)
        if getattr(self, "_was_maximized", False):
            self.showMaximized()
        else:
            self.showNormal()

    def start_presentation(self, from_start: bool):
        tab = self.current_tab()
        if not tab:
            return
        start = 0 if from_start else tab.view.current_page()
        target, presenter_screen = self._present_screens()
        s = self.settings
        options = {"show_timer": bool(s.get("present_timer")), "auto_sec": int(s.get("present_auto_sec")),
                   "loop": bool(s.get("present_loop")), "laser_color": s.get("laser_color")}
        win = PresentationWindow(tab.doc, start, target, tab.view.view_rotation(), options)
        win.finished.connect(lambda page, t=tab: t.view.go_to_page(page) if t in self.all_tabs() else None)
        self._presentation = win
        win.start()
        self._presenter = None
        if presenter_screen is not None:
            pv = PresenterView(win, presenter_screen)
            pv.showMaximized()
            self._presenter = pv
            win.activateWindow()

    def _present_screens(self):
        """(発表画面を出す画面, 発表者ビューを出す画面 or None)"""
        screens = QGuiApplication.screens()
        mine = self.screen()
        choice = self.settings.get("present_screen") or "auto"
        target = next((sc for sc in screens if sc.name() == choice), None) if choice != "auto" else None
        if target is None:
            others = [sc for sc in screens if sc is not mine]
            target = others[0] if others else mine
        presenter = None
        if self.settings.get("presenter_view") and target is not mine and len(screens) > 1:
            presenter = mine
        return target, presenter

    def present_settings_dialog(self):
        from .dialogs import PresentSettingsDialog
        dlg = PresentSettingsDialog(self.settings, QGuiApplication.screens(), self)
        if dlg.exec():
            dlg.apply()

    def show_in_folder(self):
        tab = self.current_tab()
        if tab and tab.path and os.path.exists(tab.path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(tab.path)])

    # ================================================================ 開く
    def open_dialog(self):
        tab = self.current_tab()
        start = os.path.dirname(tab.path) if tab and tab.path else ""
        if not start and self.settings.recent_files():
            start = os.path.dirname(self.settings.recent_files()[0])
        imgs = " ".join("*" + e for e in IMAGE_EXTS)
        files, _ = QFileDialog.getOpenFileNames(
            self, "PDF を開く", start,
            f"PDF と画像 (*.pdf {imgs});;PDF (*.pdf);;画像 ({imgs});;すべてのファイル (*)")
        if files:
            self.open_files(files)

    def open_files(self, paths: list[str]) -> bool:
        ok = False
        for p in paths:
            ok = self.open_file(p) or ok
        return ok

    def open_file(self, path: str) -> bool:
        path = os.path.abspath(path)
        existing = self._find_tab(path)
        if existing:    # 開き直しても読み込み直さない（保存していない編集を残す）
            self.tabs.setCurrentWidget(existing)
            if existing.doc.is_modified:
                self.statusBar().showMessage(
                    "このファイルはすでに開いています。保存していない編集があるので、開いている内容をそのまま表示しています", 8000)
            return True
        if not os.path.exists(path):
            QMessageBox.warning(self, APP_NAME, f"ファイルが見つかりません。\n{path}")
            self._remove_recent(path)
            return False
        if is_image(path):
            return self._open_image(path)
        try:
            doc = ask_password(self, lambda pw: PdfDocument.open(path, pw), path)
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")
            return False
        if doc is None:
            return False
        tab = self._add_tab(doc)
        self._apply_initial_view(tab)
        n_att = len(doc.attachments())
        if n_att:
            QTimer.singleShot(300, lambda: self.statusBar().showMessage(
                f"この PDF には添付ファイルが {n_att} 個あります（ファイル → 添付ファイル）", 8000))
        self.settings.add_recent(path)
        self.settings.save()
        self._refresh_recent()
        self._update_ui()
        return True

    def _open_image(self, path: str) -> bool:
        """画像1枚を、画像の大きさのままの1ページの新しい（未保存の）PDF として開く。"""
        for t in self.all_tabs():   # 同じ画像から作って未保存のタブがあればそれを出す
            if not t.doc.path and t.doc.suggested_path and \
                    os.path.normcase(t.doc.suggested_path) == os.path.normcase(os.path.splitext(path)[0] + ".pdf"):
                self.tabs.setCurrentWidget(t)
                return True
        try:
            doc = PdfDocument.from_images([path], "image")
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"画像を開けませんでした。\n{e}")
            return False
        doc.suggested_path = os.path.splitext(path)[0] + ".pdf"
        tab = self._add_tab(doc)
        self._apply_initial_view(tab)
        self._update_ui()
        self.statusBar().showMessage("画像から新しい PDF を作りました（未保存）。Ctrl+S で保存できます", 8000)
        return True

    def _apply_initial_view(self, tab: DocumentTab):
        s = self.settings
        last = s.last_page(tab.path) if tab.path and s.get("restore_last_page") else None   # 未保存の新規文書はパスなし
        layout = dict(s.get("layout"))
        if last and isinstance(last.get("layout"), dict):
            layout.update(last["layout"])     # ファイルごとに覚えた並べ方（右綴じなど）
        tab.view.set_layout(**{k: layout.get(k) for k in ("facing", "continuous", "cover", "rtl")})
        if last:
            tab.view.restore_state(int(last.get("page", 0)), int(last.get("zoom_mode", 0)),
                                   float(last.get("zoom", 100)))
        else:
            mode = ZOOM_MODES.get(s.get("default_zoom"), PageView.FIT_WIDTH)
            tab.view.restore_state(0, mode, 100.0)

    def receive_files(self, files: list[str]):
        """別のプロセス（2回目の起動）から渡されたファイルを開いて前面に出る。"""
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()
        if files:
            self.open_files(files)

    # ================================================================ 最近使ったファイル
    def _refresh_recent(self):
        files = self.settings.recent_files()
        for h in self._homes:
            h.set_recent(files)
        self.recent_menu.clear()
        for i, p in enumerate(files):
            label = f"&{i + 1}  {os.path.basename(p)}" if i < 9 else f"    {os.path.basename(p)}"
            a = self.recent_menu.addAction(label, lambda p=p: self.open_files([p]))
            a.setToolTip(p)
            a.setStatusTip(p)
        if files:
            self.recent_menu.addSeparator()
            self.recent_menu.addAction("履歴を消去", self._clear_recent)
        else:
            self.recent_menu.addAction("（履歴なし）").setEnabled(False)

    def _remove_recent(self, path: str):
        self.settings.remove_recent(path)
        self.settings.save()
        self._refresh_recent()

    def _clear_recent(self):
        ans = QMessageBox.question(self, APP_NAME, "最近使ったファイルの履歴をすべて消します。よろしいですか？\n"
                                   "（ファイルそのものは消えません）")
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.settings.clear_recent()
        self.settings.save()
        self._refresh_recent()

    # ================================================================ ウィンドウ
    def closeEvent(self, e):
        self._closing = True        # 注釈ツールウィンドウが一緒に閉じても、「非表示」にした扱いにしない
        try:
            self._close_event(e)
        finally:
            if not e.isAccepted():
                self._closing = False

    def _close_event(self, e):
        shown = self.current_tab()     # 保存確認でタブを切り替える前に、見ていたタブを覚えておく
        n = len(self.all_tabs())
        forget = False          # 「はい」: 開いているタブを記憶せずに終了 / 「いいえ」: 記憶して終了
        if n >= 2 and getattr(self, "primary", True):
            box = QMessageBox(QMessageBox.Icon.Question, APP_NAME,
                              f"開いている {n} 個のタブをすべて閉じて、アプリを終了しますか？\n"
                              "「はい」: タブを記憶せずに終了　「いいえ」: タブを記憶して終了（次回開き直す）", parent=self)
            yes = box.addButton("はい", QMessageBox.ButtonRole.YesRole)
            no = box.addButton("いいえ", QMessageBox.ButtonRole.NoRole)
            box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(no)
            box.exec()
            if box.clickedButton() not in (yes, no):
                e.ignore()
                return
            forget = box.clickedButton() is yes
        for ct in self.collect_tabs():
            self.tabs.setCurrentWidget(ct)
            if not ct.maybe_save():
                if shown is not None:
                    self.tabs.setCurrentWidget(shown)
                e.ignore()
                return
        for tab in self.all_tabs():
            self.tabs.setCurrentWidget(tab)
            if not tab.maybe_save():
                if shown is not None:
                    self.tabs.setCurrentWidget(shown)
                e.ignore()
                return
        # 次回の起動で開き直すタブ（保存済みのファイルだけ）。「新しいウィンドウ」で開いた分は覚えない
        if getattr(self, "primary", True):
            self.settings.set("session", {
                "files": [] if forget else [t.path for t in self.all_tabs() if t.path],
                "current": None if forget or shown is None else shown.path})
        for tab in self.all_tabs():
            self._remember_page(tab)
            recovery.remove(tab.recovery_key)
        self.exit_fullscreen()      # 全画面のまま保存すると、次回ツールバーが消えたままになる
        if self.settings.get("tool") not in REMEMBERED_TOOLS:
            self.settings.set("tool", "hand")     # 墨消しなどの危ないツールは次回に持ち越さない
        if getattr(self, "primary", True):
            self._save_window()
            self.settings.save()
        else:
            self.settings.save(skip=("geometry", "window_state", "sidebar_width", "session"))
        e.accept()

    def dragEnterEvent(self, e):
        if any(u.toLocalFile().lower().endswith(".pdf") or is_image(u.toLocalFile()) for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = [u.toLocalFile() for u in e.mimeData().urls()]
        pdfs = [f for f in urls if f.lower().endswith(".pdf")]
        images = [f for f in urls if is_image(f)]
        if pdfs or images:
            e.acceptProposedAction()
            # ドロップ元（エクスプローラー）を待たせないよう、イベント後に開く
            if pdfs:
                QTimer.singleShot(0, lambda: self.open_files(pdfs))
            if images:   # 画像は新しい PDF にまとめる
                QTimer.singleShot(0, lambda: self.pdf_from_images(images, "a4"))

    # ---- 第8段階
    # ---- 第12段階: お気に入りの位置
    def _fav_key(self, tab):
        return os.path.normcase(os.path.abspath(tab.path)) if tab and tab.path else None

    def _favorites(self, tab) -> list[dict]:
        key = self._fav_key(tab)
        return list((self.settings.get("favorites") or {}).get(key, [])) if key else []

    def _save_favorites(self, tab, items: list[dict]):
        favs = dict(self.settings.get("favorites") or {})
        key = self._fav_key(tab)
        if items:
            favs[key] = items
        else:
            favs.pop(key, None)
        self.settings.set("favorites", favs)
        self.settings.save()

    def add_favorite(self):
        tab = self.current_tab()
        if not tab:
            return
        if not tab.path:
            self.statusBar().showMessage("保存していない文書にはお気に入りを付けられません（先に保存してください）", 5000)
            return
        page, frac = tab.view._position()
        name, ok = QInputDialog.getText(self, "お気に入りに追加", "名前:", text=f"{page + 1} ページ")
        if not ok:
            return
        items = self._favorites(tab)
        items.append({"name": name.strip() or f"{page + 1} ページ", "page": page, "frac": round(frac, 4)})
        self._save_favorites(tab, items)
        self.statusBar().showMessage(f"お気に入りに追加しました: {items[-1]['name']}", 4000)

    def go_favorite(self, item: dict):
        tab = self.current_tab()
        if not tab:
            return
        page = max(0, min(int(item["page"]), tab.doc.page_count - 1))
        tab.view._push_history()
        tab.view._restore_position((page, float(item.get("frac", 0.0))))

    def _go_favorite_no(self, n: int):
        items = self._favorites(self.current_tab())
        if n < len(items):
            self.go_favorite(items[n])

    def _rebuild_fav_menu(self):
        self.fav_menu.clear()
        tab = self.current_tab()
        items = self._favorites(tab)
        if not items:
            a = self.fav_menu.addAction("（この文書のお気に入りはありません）")
            a.setEnabled(False)
            return
        for k, it in enumerate(items):
            label = f"{it['name']}　（{it['page'] + 1} ページ）"
            a = self.fav_menu.addAction(self._tool_icon("fav_manage"), label)
            if k < 9:
                a.setText(label + f"	Ctrl+Alt+{k + 1}")
            a.triggered.connect(lambda _=False, x=it: self.go_favorite(x))

    def manage_favorites(self):
        from .dialogs import FavoritesDialog
        tab = self.current_tab()
        if not tab or not tab.path:
            return
        dlg = FavoritesDialog(self._favorites(tab), self)
        if dlg.exec():
            self._save_favorites(tab, dlg.items())

    def nup_dialog(self):
        tab = self.current_tab()
        if not tab:
            return
        doc = tab.nup_dialog()
        if doc is None:
            return
        new = self._add_tab(doc)
        self._apply_initial_view(new)
        self._update_ui()
        self.statusBar().showMessage(f"N アップの PDF を作りました（{doc.page_count} 枚）。Ctrl+S で保存してください", 8000)

    def pdf_from_images_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "PDF にする画像（選んだ順にページになります）", "",
                                                "画像 (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
        if not files:
            return
        from .dialogs import ImageFitDialog
        dlg = ImageFitDialog(len(files), "画像から PDF を作成", self)
        if dlg.exec():
            self.pdf_from_images(files, dlg.fit())

    def pdf_from_images(self, files: list[str], fit: str):
        try:
            doc = PdfDocument.from_images(files, fit)
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        tab = self._add_tab(doc)
        self._apply_initial_view(tab)
        self._update_ui()
        self.statusBar().showMessage(f"{len(files)} 枚の画像から PDF を作りました。Ctrl+S で保存してください", 8000)

    def open_sibling(self, step: int):
        """同じフォルダの前 / 次の PDF（名前順。数字は数として比べる）を、今のタブの代わりに開く。"""
        import re
        tab = self.current_tab()
        if not tab or not tab.path:
            return
        folder = os.path.dirname(tab.path)
        key = lambda name: [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]
        try:
            names = sorted((n for n in os.listdir(folder) if n.lower().endswith(".pdf")), key=key)
        except OSError:
            return
        cur = os.path.basename(tab.path)
        if cur not in names:
            return
        k = names.index(cur) + step
        if not (0 <= k < len(names)):
            self.statusBar().showMessage("これより" + ("前" if step < 0 else "後") + "のファイルはありません", 3000)
            return
        target = os.path.join(folder, names[k])
        existing = self._find_tab(target)
        if existing:
            self.tabs.setCurrentWidget(existing)
            return
        if not tab.maybe_save():
            return
        pos = self.tabs.indexOf(tab)
        tab.doc._saved_state = tab.doc._state()     # 保存済み / 破棄済みなので閉じる時に聞かない
        if self.open_file(target):
            new = self.current_tab()
            self.tabs.tabBar().moveTab(self.tabs.indexOf(new), pos)
            self.close_tab(tab)
            self.tabs.setCurrentWidget(new)

    def restore_session(self):
        """前回開いていたタブを開き直す（設定でオフにできる）。"""
        if not self.settings.get("restore_session"):
            return
        sess = self.settings.get("session") or {}
        files = [f for f in sess.get("files", []) if isinstance(f, str) and os.path.exists(f)]
        if not files:
            return
        for f in files:
            self.open_file(f)
        cur = sess.get("current")
        if cur:
            t = self._find_tab(cur)
            if t:
                self.tabs.setCurrentWidget(t)

    def receive_pages_on_tab(self, index: int, src_view, rows: list, move: bool):
        """タブ見出しにドロップされたページを、そのタブの最後に入れる。"""
        tab = self.tabs.widget(index)
        if isinstance(tab, DocumentTab):
            self.tabs.setCurrentWidget(tab)
            tab.receive_pages(src_view, rows, tab.doc.page_count, move)

    def _thumb_menu(self, global_pos, src=None):
        tab = self.current_tab()
        if not tab:
            return
        src = src or tab.thumbs
        row = src.row_at_global(global_pos)
        if row >= 0 and row not in src.selected_rows():
            src.select_rows([row], row)          # 選択はサイドバー・一覧・詳細でそろう
        m = QMenu(self)
        if src is not tab.thumbs and row >= 0:
            m.addAction(self._tool_icon("mode_page"), "このページを開く", lambda: tab.open_page(row))
            m.addSeparator()
        n = len(tab.thumbs.selected_rows())
        if n > 1:
            m.addSection(f"{n} ページ選択中")
        m.addAction("ページをコピー", tab.copy_pages)
        pa = m.addAction("コピーしたページを後ろに貼り付け", tab.paste_pages)
        pa.setEnabled(tab.clipboard_has_pages())
        m.addSeparator()
        self._fill(m, (self.a_delete, None, self.a_rot_cw, self.a_rot_ccw, None, self.a_extract,
                       self.a_blank, self.a_ins_images, self.a_ins_before, self.a_ins_after, self.a_dup, None,
                       self.a_reverse, self.a_duplex, None))
        cm = m.addMenu(self._tool_icon("tag"), "色タグ")
        tab.fill_color_menu(cm)
        m.addSeparator()
        self._fill(m, (self.a_select_all,))
        from . import color_tags
        color_tags.exec_menu(m, global_pos)


class DropTabBar(QTabBar):
    """サムネイルをドラッグしてタブ見出しの上に来るとそのタブに切り替わる。見出しにドロップすると末尾に追加。"""

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setAcceptDrops(True)
        self._press = None        # (押した位置, 押したタブ, 押す前に表示していたタブ)
        # 最後のタブの右に「+」（ホームのタブを開く）
        self.plus = QToolButton(self)
        self.plus.setText("+")
        self.plus.setAutoRaise(True)
        self.plus.setToolTip("新しいタブ（ホーム）  Ctrl+T")
        self.plus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus.setFixedSize(26, 26)
        f = self.plus.font()
        f.setPointSize(f.pointSize() + 3)
        self.plus.setFont(f)
        self.plus.clicked.connect(window.open_home_tab)
        self.setExpanding(False)
        QTimer.singleShot(0, self._place_plus)

    def _place_plus(self):
        n = self.count()
        x = self.tabRect(n - 1).right() + 4 if n else 4
        x = max(0, min(x, max(0, self.width() - 30)))
        self.plus.move(x, max(0, (self.height() - self.plus.height()) // 2))
        self.plus.raise_()

    def tabLayoutChange(self):
        super().tabLayoutChange()
        self._place_plus()

    def tabInserted(self, i):
        super().tabInserted(i)
        QTimer.singleShot(0, self._place_plus)

    def tabRemoved(self, i):
        super().tabRemoved(i)
        QTimer.singleShot(0, self._place_plus)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_plus()

    # ---- タブ見出しをタブバーの外へドラッグ（ページの上 → 分割の片側に表示 / ウィンドウの外 → 新しいウィンドウ）
    def mousePressEvent(self, e):
        self._press = None
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position().toPoint()
            i = self.tabAt(pos)
            if i >= 0:
                tabs = self.window.tabs
                self._press = (pos, tabs.widget(i), tabs.currentWidget())
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._press is not None and e.buttons() & Qt.MouseButton.LeftButton:
            y = e.position().toPoint().y()
            margin = max(24, self.height())
            if y < -margin or y > self.height() + margin:   # タブバーから上下に十分離れた
                _pos, tab, back_to = self._press
                self._press = None
                from PySide6.QtCore import QEvent
                from PySide6.QtGui import QMouseEvent
                # タブの並べ替え（Qt の動作）をここで終わらせてから、自前のドラッグを始める
                super().mouseReleaseEvent(QMouseEvent(
                    QEvent.Type.MouseButtonRelease, e.position(), e.globalPosition(),
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, e.modifiers()))
                QTimer.singleShot(0, lambda: self.window.drag_tab(tab, back_to))
                return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._press = None
        super().mouseReleaseEvent(e)

    def contextMenuEvent(self, e):
        i = self.tabAt(e.pos())
        if i < 0:
            return
        win = self.window
        tab = win.tabs.widget(i)
        m = QMenu(self)
        m.addAction("閉じる", lambda: win.close_tab(tab))
        others = m.addAction("ほかのタブを閉じる", lambda: win.close_other_tabs(tab))
        others.setEnabled(win.tabs.count() > 1)
        m.addSeparator()
        m.addAction("新しいウィンドウに移す", lambda: win.move_tab_to_new_window(tab))
        has_path = bool(tab.path and os.path.exists(tab.path))
        a = m.addAction("エクスプローラーで表示",
                        lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(tab.path)]))
        a.setEnabled(has_path)
        a = m.addAction("パスをコピー", lambda: QGuiApplication.clipboard().setText(os.path.normpath(tab.path)))
        a.setEnabled(bool(tab.path))
        m.exec(e.globalPos())

    def dragEnterEvent(self, e):
        if e.mimeData().hasFormat(THUMB_MIME) and isinstance(e.source(), ThumbnailView):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not e.mimeData().hasFormat(THUMB_MIME):
            e.ignore()
            return
        i = self.tabAt(e.position().toPoint())
        if i >= 0 and i != self.currentIndex():
            self.setCurrentIndex(i)          # 見出しの上に来たらそのタブを表示（そのままサムネイル欄へ運べる）
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()

    def dropEvent(self, e):
        i = self.tabAt(e.position().toPoint())
        src = e.source()
        if i < 0 or not isinstance(src, ThumbnailView):
            e.ignore()
            return
        rows = [int(x) for x in bytes(e.mimeData().data(THUMB_MIME)).decode().split(",") if x]
        move = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        QTimer.singleShot(0, lambda: self.window.receive_pages_on_tab(i, src, rows, move))
