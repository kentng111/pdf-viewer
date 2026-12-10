"""1ファイル = 1タブ。サムネイル欄とページビュー、そのファイルへの編集・保存を受け持つ。"""
from __future__ import annotations

import os
import uuid

from PySide6.QtCore import QByteArray, QFileSystemWatcher, QMimeData, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QStackedWidget

PAGES_CLIP_MIME = "application/x-pdfviewer-pages-clip"   # クリップボードに置くコピーしたページ（PDF データ）
from PySide6.QtWidgets import (QFileDialog, QInputDialog, QLineEdit, QMessageBox,
                               QSplitter, QTabWidget, QVBoxLayout, QWidget)

from . import APP_NAME
from .annot_panel import AnnotEditDialog, AnnotPanel
from . import annots as annots_mod
from .annots import STYLED_KINDS, AnnotSpec
from .dialogs import (CropDialog, NupDialog, PageNumberDialog, ResizeDialog, WatermarkDialog)
from .dialogs import LinkDialog, PutTextDialog
from .dialogs import (AttachmentsDialog, BlankPageDialog, CompressDialog, DuplexDialog,
                      ExportImagesDialog, ExtractImagesDialog, ImageFitDialog, PasswordDialog,
                      RangeSelectDialog, ReplaceDialog, SplitDialog)
from .document import EditError, PasswordRequired, PdfDocument, is_image, load_pdf
from .forms import FormPanel
from .outline import OutlinePanel
from .page_views import PageDetailsView, PageGridView
from .search import SearchBar, SearchEngine, SearchResultsPanel
from . import color_tags
from .color_tags import ColorFilterBar, fill_color_menu
from .thumbnails import ThumbnailModel, ThumbnailView
from .viewer import PageView

TAB_MIME = "application/x-pdfviewer-tab"   # タブ見出しのドラッグ


def ask_password(parent, fn, path):
    """fn(password) を呼び、パスワードが必要なら入力を求めて再試行する。キャンセルで None。"""
    password = None
    while True:
        try:
            return fn(password)
        except PasswordRequired:
            password, ok = QInputDialog.getText(
                parent, APP_NAME, f"{os.path.basename(path)} のパスワード:",
                QLineEdit.EchoMode.Password)
            if not ok:
                return None


# 書いたら掌ツールに戻る注釈（計測・レーザー・内容の編集は続けて使うので含めない）
PLACE_ONCE_KINDS = ("highlight", "underline", "strikeout", "note", "freetext", "rect", "circle",
                    "line", "arrow", "ink", "stamp")


class DocumentTab(QWidget):
    stateChanged = Signal()          # タイトル・変更有無・元に戻せるか などが変わった
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    message = Signal(str, int)       # ステータスバーに出す (文言, ミリ秒)
    thumbMenuRequested = Signal(QPoint, object)   # (画面上の位置, 右クリックされた一覧)
    viewModeChanged = Signal(str)                 # "page" / "grid" / "details"
    reloaded = Signal()
    viewAdded = Signal(object)                    # 分割表示で2つ目のページ表示を作った
    activeViewChanged = Signal()                  # 操作の対象になるページ表示が変わった
    splitChanged = Signal()                       # 分割表示のオン / オフ・向き・連動が変わった
    annotPlaced = Signal()                        # 注釈を1つ書いた（主ウィンドウが掌ツールに戻す）

    def __init__(self, doc: PdfDocument, parent=None):
        super().__init__(parent)
        self.doc = doc
        self._syncing = False

        # ページ表示は分割表示のとき2つになる。self.view は操作の対象（最後にクリックした方）
        self.views: list[PageView] = [PageView(self)]
        self._active = 0
        self._split = False
        self._scroll_sync = False
        self._sync_offset = 0
        self._sync_busy = False
        self._linked: DocumentTab | None = None     # 分割の片側に表示している別のタブ
        self.foreign_views: list[PageView] = []     # 別のタブでこの文書を表示しているページ表示
        self._event_view: PageView | None = None    # 処理中の依頼を出したページ表示
        self.drag_key = uuid.uuid4().hex             # タブ見出しのドラッグで使う識別子
        self.thumb_model = ThumbnailModel(self)
        self.thumbs = ThumbnailView(self)
        self.thumbs.setModel(self.thumb_model)
        self.thumb_model.updated.connect(self.thumbs.viewport().update)

        self.outline = OutlinePanel(self)
        self.outline.navigate.connect(lambda page, y: self.view.navigate_to(page, y))
        self.sidebar = QTabWidget(self)
        self.sidebar.setDocumentMode(True)
        # 「ページ」タブ = 色タグの絞り込みボタン ＋ サムネイル
        self.color_filter = ColorFilterBar(self)
        self.color_filter.changed.connect(self.apply_color_filter)
        self.tag_colors: list[str] = []             # 主ウィンドウが設定（設定 tag_colors）
        self.pages_box = QWidget(self)
        pl = QVBoxLayout(self.pages_box)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(0)
        pl.addWidget(self.color_filter)
        pl.addWidget(self.thumbs, 1)
        self.sidebar.addTab(self.pages_box, "ページ")
        self.thumbs.colorToggled.connect(self._on_hover_color)
        # 作り直したあと（ページ構成の変更）も絞り込みを掛け直す（QListView は隠した行を忘れる）
        self.thumb_model.modelReset.connect(self.apply_color_filter)
        self.sidebar.addTab(self.outline, "しおり")

        # 検索（ビューの上の検索バー ＋ サイドバーの結果一覧）
        self.search_bar = SearchBar(self)
        self.search_bar.hide()
        self.search_panel = SearchResultsPanel(self)
        self.sidebar.addTab(self.search_panel, "検索")
        # フォーム入力
        self.form_panel = FormPanel(self)
        self.sidebar.addTab(self.form_panel, "フォーム")
        self.form_panel.valueChanged.connect(self._on_form_value)
        self.form_panel.navigate.connect(lambda page, y: self.view.navigate_to(page, y))
        # しおりの編集
        self.outline.current_page = lambda: self.view.current_page()
        self.outline.edited.connect(self._on_outline_edited)
        self.recovery_key = uuid.uuid4().hex   # 自動保存ファイルの名前
        # 注釈
        self.annot_panel = AnnotPanel(self)
        self.sidebar.addTab(self.annot_panel, "注釈")
        self.annot_panel.activated.connect(self._on_annot_activated)
        self.annot_panel.editRequested.connect(self.edit_annot)
        self.annot_panel.deleteRequested.connect(self.delete_annot)
        self.annot_panel.visibilityChanged.connect(self.set_annots_visible)
        self._wire_view(self.views[0])
        self.line_ends = lambda kind: (0, 4 if kind == "arrow" else 0)   # 主ウィンドウが設定
        # 主ウィンドウが設定する: 種類 -> (色, 太さ) / スタンプ画像 (PNG, 縦横比) / 作成者名
        self.annot_style = lambda kind: ((1.0, 0.0, 0.0), 1.5)
        self.text_style = lambda: {}             # 主ウィンドウが設定: 新しく書くテキストボックスの見た目（AnnotSpec の項目名）
        self.draw_extras = lambda kind: {}       # 主ウィンドウが設定: 新しく描く図形の 透明度(opacity)・線の種類(dash)・矢印の大きさ(head)
        self.stamp_provider = lambda: None
        self.annot_author = ""
        self.make_backup = True      # 主ウィンドウが設定する
        self.engine = SearchEngine(self)
        self._hit = -1
        self._search_from = 0
        self.search_bar.searchRequested.connect(self.run_search)
        self.search_bar.nextRequested.connect(lambda: self.find_next(1))
        self.search_bar.prevRequested.connect(lambda: self.find_next(-1))
        self.search_bar.closed.connect(self._on_search_closed)
        self.engine.hitsAdded.connect(self._on_hits_added)
        self.engine.progress.connect(self._on_search_progress)
        self.engine.finished.connect(self._on_search_finished)
        self.search_panel.hitActivated.connect(self.go_hit)
        right = QWidget(self)
        rlay = QVBoxLayout(right)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(0)
        rlay.addWidget(self.search_bar)
        self.view_split = QSplitter(Qt.Orientation.Horizontal, self)
        self.view_split.setChildrenCollapsible(False)
        self.view_split.addWidget(self.views[0])
        rlay.addWidget(self.view_split, 1)

        # 表示方法: ページ表示 / 一覧 / 詳細
        self.grid = PageGridView(self)
        self.details = PageDetailsView(self)
        self.center = QStackedWidget(self)
        self.center.addWidget(right)
        self.center.addWidget(self.grid)
        self.center.addWidget(self.details)
        self.view_mode = "page"
        self._mirroring = False

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(self.center)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.splitter)

        self.thumbs.selectionModel().currentChanged.connect(self._on_thumb_current)
        for lst in (self.thumbs, self.grid.list):
            lst.customContextMenuRequested.connect(
                lambda pos, l=lst: self.thumbMenuRequested.emit(l.viewport().mapToGlobal(pos), l))
            lst.pagesMoved.connect(self._on_pages_moved)
            lst.pagesFromOtherView.connect(
                lambda view, rows, at, move, rep: QTimer.singleShot(
                    0, lambda: self.receive_pages(view, rows, at, move, rep)))
            lst.filesDropped.connect(
                lambda files, row, rep: QTimer.singleShot(0, lambda: self.drop_files(files, row, rep)))
            lst.pdfDataDropped.connect(
                lambda data, row, rep: QTimer.singleShot(0, lambda: self.receive_pdf_data(data, row, rep)))
            lst.pagesDraggedOut.connect(lambda rows: QTimer.singleShot(0, lambda: self.pages_moved_out(rows)))
            lst.selectionModel().selectionChanged.connect(lambda *_a, l=lst: self._mirror(l))
        self.details.customContextMenuRequested.connect(
            lambda pos: self.thumbMenuRequested.emit(self.details.viewport().mapToGlobal(pos), self.details))
        self.details.selectionModel().selectionChanged.connect(lambda *_a: self._mirror(self.details))
        self.grid.list.doubleClicked.connect(lambda idx: self.open_page(idx.row()))
        self.details.activatedRow.connect(self.open_page)

        self.thumb_model.set_document(doc)
        self.grid.set_document(doc)
        self.details.set_document(doc)
        self.view.set_document(doc)
        self.outline.set_document(doc)
        self.form_panel.set_document(doc)
        self._update_form_tab()
        self.annot_panel.set_document(doc)

        # 外部でファイルが更新されたら自動で読み直す（LaTeX などで作り直した PDF 向け）
        self.auto_reload = True
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(lambda _p: self._reload_timer.start())
        self._reload_timer = QTimer(self, singleShot=True, interval=600)
        self._reload_timer.timeout.connect(self._check_reload)
        self._reload_tries = 0
        self._own_stamp = None
        self._watch(doc.path)

    # ================================================================ ページ表示（分割表示）
    # views[0] はいつもこのタブの文書。views[1]（分割したときだけ）は、このタブの文書か、
    # 別のタブの文書（self._linked）を表示する。別のタブの文書を出している表示は、その文書のタブの
    # foreign_views にも登録され、そちらの編集で一緒に描き直される。
    @property
    def view(self) -> PageView:
        """このタブの文書を表示している、操作の対象のページ表示（タブ内の編集はこれを使う）。"""
        v = self.views[self._active]
        return v if v.doc is self.doc else self.views[0]

    @property
    def active_view(self) -> PageView:
        """最後にクリックしたページ表示（別のタブの文書を表示していることもある）。"""
        return self.views[self._active]

    def active_doc(self) -> PdfDocument:
        return self.active_view.doc or self.doc

    def edit_tab(self) -> "DocumentTab":
        """元に戻す・保存などの対象のタブ（操作の対象の表示に出ている文書のタブ）。"""
        return self._owner_of(self.active_view)

    def linked_tab(self) -> "DocumentTab | None":
        return self._linked

    def _owner_of(self, v: PageView) -> "DocumentTab":
        if self._linked is not None and v.doc is self._linked.doc and v.doc is not self.doc:
            return self._linked
        return self

    def _own_views(self) -> list[PageView]:
        """この文書を表示しているページ表示（別のタブで表示しているものも含む）。"""
        return [v for v in self.views if v.doc is self.doc] + list(self.foreign_views)

    def _route(self, v: PageView, name: str):
        """ページ表示からの依頼を、その表示に出ている文書のタブで処理する。"""
        def call(*args):
            owner = self._owner_of(v)
            owner._event_view = v
            try:
                getattr(owner, name)(*args)
            finally:
                owner._event_view = None
        return call

    def _wire_view(self, v: PageView):
        v.form_hit = lambda page, x, y, v=v: (self.form_panel.field_at(page, x, y)
                                              if v.doc is self.doc else None)
        v.formFieldClicked.connect(self._on_form_clicked)
        for sig, name in ((v.annotRequested, "_on_annot_requested"), (v.annotMoveRequested, "_on_annot_move"),
                          (v.annotCopyRequested, "_on_annot_copy"), (v.annotRotateRequested, "_on_annot_rotate"),
                          (v.annotRotResizeRequested, "_on_annot_rot_resize"),
                          (v.annotEditRequested, "edit_annot"), (v.annotDeleteRequested, "delete_annot"),
                          (v.annotEndpointRequested, "_on_annot_endpoint"),
                          (v.annotResizeRequested, "_on_annot_resize"), (v.linkEditRequested, "edit_link"),
                          (v.textEditFinished, "_on_text_done")):
            sig.connect(self._route(v, name))
        v.annotSelected.connect(lambda key, v=v: key is not None and self._owner_of(v).annot_panel.select_key(key))
        v.currentPageChanged.connect(lambda i, v=v: self._on_any_view_page(v, i))
        v.zoomChanged.connect(lambda z, v=v: v is self.active_view and self.zoomChanged.emit(z))
        v.currentPageChanged.connect(lambda _i, v=v: self._sync_from(v))
        v.verticalScrollBar().valueChanged.connect(lambda _x, v=v: self._sync_from(v))
        v.installEventFilter(self)
        v.viewport().installEventFilter(self)
        v.viewport().setAcceptDrops(True)

    def _on_any_view_page(self, v: PageView, i: int):
        if v is self.active_view:
            self.pageChanged.emit(i)
        if v is self.view and v.doc is self.doc:
            self._on_view_page(i)

    def eventFilter(self, obj, e):
        from PySide6.QtCore import QEvent
        t = e.type()
        k = next((k for k, v in enumerate(self.views) if obj is v or obj is v.viewport()), None)
        if k is None:
            return False
        # クリック・フォーカスで、そちらのページ表示を操作の対象にする
        if self._split and t in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn):
            self.set_active_view(k)
        # タブ見出しをページの上にドラッグ: その文書を分割の片側に出す
        elif t in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and e.mimeData().hasFormat(TAB_MIME):
            e.setDropAction(Qt.DropAction.LinkAction)
            e.accept()
            return True
        elif t == QEvent.Type.Drop and e.mimeData().hasFormat(TAB_MIME):
            other = self._tab_from_mime(e.mimeData())
            e.setDropAction(Qt.DropAction.LinkAction)
            e.accept()
            if other is not None:
                QTimer.singleShot(0, lambda: self.show_in_split(other))
            return True
        return False

    def _tab_from_mime(self, md) -> "DocumentTab | None":
        key = bytes(md.data(TAB_MIME)).decode()
        win = self.window()
        tabs = win.all_tabs() if hasattr(win, "all_tabs") else [self]
        return next((t for t in tabs if t.drag_key == key), None)

    def is_split(self) -> bool:
        return self._split

    def split_vertical(self) -> bool:
        return self.view_split.orientation() == Qt.Orientation.Vertical

    def scroll_sync(self) -> bool:
        return self._scroll_sync

    def set_split(self, on: bool):
        """ページ表示を2つ並べる / 1つに戻す。2つ目は今の表示と同じ文書・位置・倍率で始める。"""
        on = bool(on)
        if on == self._split:
            return
        v1 = self.views[0]
        if on:
            if len(self.views) == 1:
                v2 = PageView(self)
                self.views.append(v2)
                self._wire_view(v2)
                self.view_split.addWidget(v2)
                v2.set_document(self.doc)
                self.viewAdded.emit(v2)      # 主ウィンドウが色・ツールなどの設定を合わせる
            v2 = self.views[1]
            self._set_second_doc(None)
            self._copy_view_state(v1, v2)
            v2.set_search_hits(dict(v1._hits), v1._cur_hit)
            self._split = True
            v2.show()
            total = (self.view_split.height() if self.split_vertical() else self.view_split.width()) or 800
            self.view_split.setSizes([total // 2, total - total // 2])
            self._sync_offset = 0
        else:
            self._split = False
            if self._active != 0:
                self.set_active_view(0)
            self._set_second_doc(None)
            self.views[1].hide()
            v1.setFocus()
        self._update_view_frames()
        self.splitChanged.emit()

    @staticmethod
    def _copy_view_state(src: PageView, dst: PageView, same_doc: bool = True):
        dst.set_layout(**src.layout_options())
        if dst.view_rotation() != src.view_rotation():
            dst.rotate_view(src.view_rotation() - dst.view_rotation())
        page = src.current_page() if same_doc else 0
        dst.restore_state(page, src.fit_mode(), src.zoom_percent())

    def show_in_split(self, other: "DocumentTab | None"):
        """分割の片側（2つ目の表示）に、別のタブの文書を出す。None か自分ならこのタブの文書に戻す。"""
        if other is self:
            other = None
        if not self._split:
            self.set_split(True)
        v2 = self.views[1]
        if other is self._linked and (other is not None or v2.doc is self.doc):
            self.set_active_view(1)
            return
        self._set_second_doc(other)
        self._copy_view_state(self.views[0], v2, same_doc=other is None)
        if other is None:
            v2.set_search_hits(dict(self.views[0]._hits), self.views[0]._cur_hit)
        self._sync_offset = v2.current_page() - self.views[0].current_page()
        self._active = 0                     # 必ず切り替えの通知を出す
        self.set_active_view(1)
        self.splitChanged.emit()
        name = os.path.basename(other.path) if other is not None and other.path else (
            "無題" if other is not None else "この文書")
        self.message.emit(f"分割の片側に「{name}」を表示しました（クリックした方が操作の対象になります）", 5000)

    def _set_second_doc(self, other: "DocumentTab | None"):
        if len(self.views) < 2:
            return
        v2 = self.views[1]
        if self._linked is not None:
            if v2 in self._linked.foreign_views:
                self._linked.foreign_views.remove(v2)
            self._linked = None
        if other is None:
            if v2.doc is not self.doc:
                v2.set_document(self.doc)
        else:
            self._linked = other
            other.foreign_views.append(v2)
            v2.set_document(other.doc)
            v2.set_search_hits({}, None)

    def linked_tab_closing(self, other: "DocumentTab"):
        """片側に表示していたタブが閉じられる: このタブの文書に戻す。"""
        if self._linked is other:
            self._set_second_doc(None)
            if self._split:
                self._copy_view_state(self.views[0], self.views[1])
            self._update_view_frames()
            self.activeViewChanged.emit()
            self.splitChanged.emit()

    def linked_doc_replaced(self, other: "DocumentTab"):
        """片側に表示しているタブの文書が読み直された。"""
        if self._linked is other and len(self.views) > 1:
            v2 = self.views[1]
            page = v2.current_page()
            v2.set_document(other.doc)
            v2.go_to_page(min(page, other.doc.page_count - 1))

    def detach_split(self):
        """このタブを閉じるとき: 別のタブへの登録を外す。"""
        self._set_second_doc(None)

    def set_split_vertical(self, vertical: bool):
        if bool(vertical) == self.split_vertical():
            return
        self.view_split.setOrientation(Qt.Orientation.Vertical if vertical else Qt.Orientation.Horizontal)
        if self._split:
            total = self.view_split.height() if vertical else self.view_split.width()
            if total > 0:
                self.view_split.setSizes([total // 2, total - total // 2])
        self.splitChanged.emit()

    def set_scroll_sync(self, on: bool):
        """オンにした時点の2つの表示のずれ（ページ数）を保ったまま、一緒にスクロールする。"""
        if bool(on) == self._scroll_sync:
            return
        self._scroll_sync = bool(on)
        if len(self.views) > 1:
            self._sync_offset = self.views[1].current_page() - self.views[0].current_page()
        self.splitChanged.emit()

    def set_active_view(self, k: int):
        if not (0 <= k < len(self.views)) or k == self._active:
            return
        if k > 0 and not self._split:
            return
        self._active = k
        v = self.active_view
        self._update_view_frames()
        if v.doc is self.doc:
            self._on_view_page(v.current_page())
        self.pageChanged.emit(v.current_page())
        self.zoomChanged.emit(v.zoom_percent())
        self.activeViewChanged.emit()

    def _update_view_frames(self):
        """分割中は、操作の対象になっている方を色の枠で示す。"""
        for k, v in enumerate(self.views):
            if self._split:
                color = "palette(highlight)" if k == self._active else "transparent"
                v.setStyleSheet(f"QAbstractScrollArea {{ border: 2px solid {color}; }}")
            else:
                v.setStyleSheet("")

    def _sync_from(self, src: PageView):
        if not (self._split and self._scroll_sync) or self._sync_busy or len(self.views) < 2:
            return
        dst = self.views[1] if src is self.views[0] else self.views[0]
        if not src._rows or not dst._rows or not dst.doc or not dst.doc.page_count:
            return
        page, frac = src._position()
        off = self._sync_offset if src is self.views[0] else -self._sync_offset
        target = page + off
        n = dst.doc.page_count
        if target < 0:
            target, frac = 0, 0.0
        elif target >= n:
            target, frac = n - 1, 0.0
        self._sync_busy = True
        try:
            dst._restore_position((target, frac))
        finally:
            self._sync_busy = False

    # ================================================================ 情報
    @property
    def path(self) -> str | None:
        return self.doc.path

    def title(self) -> str:
        p = self.doc.path or self.doc.suggested_path
        name = os.path.basename(p) if p else "無題"
        return name + ("*" if self.doc.is_modified else "")

    def set_sidebar(self, visible: bool, width: int | None = None):
        self.sidebar.setVisible(visible)
        if width:
            self.splitter.setSizes([width, max(400, self.width() - width)])

    def sidebar_width(self) -> int:
        return self.splitter.sizes()[0] if self.sidebar.isVisible() else 0

    def close_document(self):
        """タブを閉じる: 文書を閉じる前に、表示・一覧・検索をすべて文書から切り離す。

        先に文書を閉じる（ページの並びが空になる）と、タブが消えるまでの間に待っていた描画
        （PageView._render_next など）が閉じた文書のページを読みに行き、IndexError になっていた。
        """
        self._reload_timer.stop()
        files = self._watcher.files()
        if files:
            self._watcher.removePaths(files)
        self.engine.stop()
        for v in dict.fromkeys(self.views + list(self.foreign_views)):
            v._render_timer.stop()
            v.set_document(None)
        self.thumb_model.set_document(None)
        self.grid.set_document(None)
        self.details.set_document(None)
        self.outline.set_document(None)
        self.form_panel.set_document(None)
        self.annot_panel.set_document(None)
        self.doc.close()

    # ================================================================ 同期
    def _on_view_page(self, i: int):
        self.outline.highlight_page(i)
        # 複数選択中でなければ、サムネイルの選択を表示ページに追従させる
        if not self._syncing and len(self.thumbs.selected_rows()) <= 1:
            self._syncing = True
            try:
                self.thumbs.select_rows([i])
            finally:
                self._syncing = False

    def _on_thumb_current(self, current, _previous):
        if self._syncing or not current.isValid():
            return
        self._syncing = True
        try:
            self.view.navigate_to(current.row())
        finally:
            self._syncing = False

    # ================================================================ 編集
    def target_rows(self) -> list[int]:
        return self.thumbs.selected_rows() or [self.view.current_page()]

    def _after_edit(self, select: list[int] | None = None, focus: int | None = None):
        self._syncing = True
        try:
            self._refresh_models()
            active = self.view
            for v in self._own_views():
                v.document_changed(focus if v is active else None)
            if select:
                self.thumbs.select_rows(select, focus if focus is not None else select[0])
        finally:
            self._syncing = False
        self.outline.rebuild()
        self._update_color_list()
        self.form_panel.refresh_values()
        self.annot_panel.refresh()
        self._each_view(lambda v: v.refresh_annots())
        self._rerun_search()
        self.stateChanged.emit()

    def _each_view(self, fn):
        for v in self._own_views():
            fn(v)

    def _edit(self, fn):
        try:
            return fn()
        except EditError as e:
            QMessageBox.information(self, APP_NAME, str(e))
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"ファイルを読み込めませんでした。\n{e}")
        return None

    def delete_selected(self):
        rows = self.target_rows()
        focus = self._edit(lambda: self.doc.delete(rows))
        if focus is not None:
            self._after_edit([focus], focus)
            self.message.emit(f"{len(rows)} ページを削除しました（Ctrl+Z で元に戻せます）", 4000)

    def rotate_selected(self, degrees: int):
        rows = self.target_rows()
        cur = self.view.current_page()
        res = self._edit(lambda: self.doc.rotate(rows, degrees))
        if res is not None:
            self._after_edit(res, cur if cur in res else res[0])

    def duplicate_selected(self):
        res = self._edit(lambda: self.doc.duplicate(self.target_rows()))
        if res is not None:
            self._after_edit(res, res[0])

    def _on_pages_moved(self, rows: list, dest: int):
        res = self._edit(lambda: self.doc.move(rows, dest))
        if res is not None:
            self._after_edit(res, res[0])

    def insert_pdf_dialog(self, after: bool = True):
        rows = self.target_rows()
        at = rows[-1] + 1 if after else rows[0]
        start = os.path.dirname(self.doc.path) if self.doc.path else ""
        files, _ = QFileDialog.getOpenFileNames(self, "挿入する PDF", start, "PDF (*.pdf)")
        if files:
            self.insert_files(files, at)

    def insert_files(self, files: list[str], at: int):
        images = [f for f in files if is_image(f)]
        files = [f for f in files if not is_image(f)]
        inserted: list[int] = []
        if images:                         # ドロップされた画像は A4 に収めて1枚ずつページに
            res = self._edit(lambda: self.doc.insert_images(images, at, "a4"))
            if res:
                inserted = list(res)
                at = res[-1] + 1
        for path in files:
            res = self._edit(lambda: ask_password(
                self, lambda pw: self.doc.insert_pdf(path, at, pw), path))
            if res:
                inserted = list(range(inserted[0] if inserted else res[0], res[-1] + 1))
                at = res[-1] + 1
        if inserted:
            self._after_edit(inserted, inserted[0])
            self.message.emit(f"{len(inserted)} ページを挿入しました", 4000)

    # ================================================================ 色タグ
    def set_tag_colors(self, colors):
        """色の一覧（設定）を受け取る。主ウィンドウが呼ぶ。"""
        self.tag_colors = list(colors)
        self._update_color_list()

    def all_colors(self) -> list[str]:
        """並べる色: 設定の色 ＋ この文書で使われているそのほかの色。"""
        doc_colors = self.doc.doc_colors() if self.doc and self.doc.sources else []
        return list(dict.fromkeys(self.tag_colors + doc_colors))

    def _update_color_list(self):
        colors = self.all_colors()
        self.thumb_model.palette_colors = colors
        self.color_filter.set_colors(colors)
        self.apply_color_filter()

    def apply_color_filter(self):
        """「ページ」タブで、絞り込みに合わないページを隠す。"""
        doc = self.doc if self.doc and self.doc.sources else None
        rows = self.color_filter.visible_rows(doc)
        n = self.thumb_model.rowCount()
        for r in range(n):
            self.thumbs.setRowHidden(r, rows is not None and r not in rows)

    def _after_colors(self, msg: str):
        self._update_color_list()
        self.thumbs.viewport().update()
        self.grid.list.viewport().update()
        m = self.details.model_
        if m.rowCount():
            col = m.column_of("colors")
            m.dataChanged.emit(m.index(0, col), m.index(m.rowCount() - 1, col))
        self.stateChanged.emit()
        self.message.emit(msg + "（Ctrl+Z で元に戻せます）", 4000)

    def toggle_color(self, rows, color: str):
        rows = list(rows)
        if rows and self._edit(lambda: self.doc.toggle_color(rows, color)):
            on = all(color in self.doc.page_colors(r) for r in rows)
            self._after_colors(f"{len(rows)} ページに色タグを付けました" if on
                               else f"{len(rows)} ページの色タグを外しました")

    def clear_colors(self, rows):
        rows = list(rows)
        if rows and self._edit(lambda: self.doc.clear_colors(rows)):
            self._after_colors(f"{len(rows)} ページの色タグをすべて外しました")

    def _on_hover_color(self, row: int, color: str):
        """サムネイルにマウスを乗せて出した色の丸をクリック: そのページ（選択中のページの1つなら選択全部）。"""
        sel = self.thumbs.selected_rows()
        rows = sel if row in sel and len(sel) > 1 else [row]
        self.toggle_color(rows, color)

    def fill_color_menu(self, m, rows=None):
        rows = list(rows or self.target_rows())
        fill_color_menu(m, self.all_colors(), [self.doc.page_colors(r) for r in rows],
                        lambda c: self.toggle_color(rows, c), lambda: self.clear_colors(rows))

    def color_menu(self):
        """Ctrl+Shift+T: 選んだページの色タグのメニューをマウスの位置に出す。"""
        from PySide6.QtGui import QCursor
        from PySide6.QtWidgets import QMenu
        m = QMenu(self)
        rows = self.target_rows()
        m.addSection(f"{rows[0] + 1} ページの色タグ" if len(rows) == 1 else f"{len(rows)} ページの色タグ")
        self.fill_color_menu(m, rows)
        color_tags.exec_menu(m, QCursor.pos())

    def undo(self):
        if self.doc.undo() is not None:
            self._after_edit()

    def redo(self):
        if self.doc.redo() is not None:
            self._after_edit()

    # ================================================================ 保存
    def maybe_save(self) -> bool:
        """未保存の変更があれば確認する。続行してよければ True。"""
        if not self.doc.is_modified:
            return True
        r = QMessageBox.question(
            self, APP_NAME, f"{self.title().rstrip('*')} への変更を保存しますか？",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if r == QMessageBox.StandardButton.Save:
            return self.save()
        return r == QMessageBox.StandardButton.Discard

    def save(self) -> bool:
        if not self.doc.path:
            return self.save_as()
        if not self.doc.is_modified:
            self.message.emit("変更はありません", 3000)
            return True
        if not self._decide_encryption():
            return False
        return self._save_to(self.doc.path, backup=True)

    def _decide_encryption(self) -> bool:
        """元がパスワード / 制限付きのファイルなら、保存のしかたを一度だけ確認する。"""
        d = self.doc
        if not d.source_encrypted() or d.encryption_decided or d.encryption:
            return True
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("このファイルはパスワードまたは操作の制限が付いていました。保存のしかたを選んでください。")
        limits = d.source_restrictions()
        if limits:
            box.setInformativeText(f"元の制限: {'・'.join(limits)} が禁止")
        b_keep = box.addButton("パスワードを付けて保存...", QMessageBox.ButtonRole.AcceptRole)
        b_free = box.addButton("パスワード・制限なしで保存", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_keep:
            dlg = PasswordDialog(d.sources[0].password or "", self)
            if not dlg.exec():
                return False
            d.encryption = dlg.values()
        elif box.clickedButton() is not b_free:
            return False
        d.encryption_decided = True
        return True

    def save_as(self) -> bool:
        path, _ = QFileDialog.getSaveFileName(self, "名前を付けて保存",
                                              self.doc.path or self.doc.suggested_path or "", "PDF (*.pdf)")
        if not path:
            return False
        same = self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path)
        if not self._decide_encryption():
            return False
        return self._save_to(path, backup=bool(same))

    def _save_to(self, path: str, backup: bool) -> bool:
        try:
            old = self.doc.path
            bak = self.doc.save(path, backup=backup and self.make_backup)
            if old != self.doc.path:
                self._watch(self.doc.path, old)
            self._own_stamp = self._stamp()   # 自分の保存は再読み込みの対象にしない
            from . import recovery
            recovery.remove(self.recovery_key)
            self._autosaved_state = None
        except Exception as e:
            QMessageBox.warning(self, APP_NAME,
                                f"保存できませんでした。\n{path}\n\n{type(e).__name__}: {e}\n\n"
                                "他のアプリでファイルを開いていないか確認してください。")
            return False
        self.stateChanged.emit()
        msg = f"保存しました: {path}"
        if bak:
            msg += f"（バックアップ: {os.path.basename(bak)}）"
        self.message.emit(msg, 6000)
        return True

    def extract_selected(self):
        rows = self.target_rows()
        base = os.path.splitext(self.doc.path or "無題.pdf")[0]
        suffix = f"_p{rows[0] + 1}" if len(rows) == 1 else f"_p{rows[0] + 1}-{rows[-1] + 1}"
        path, _ = QFileDialog.getSaveFileName(self, f"{len(rows)} ページを抽出して保存",
                                              base + suffix + ".pdf", "PDF (*.pdf)")
        if not path:
            return
        if self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path):
            QMessageBox.information(self, APP_NAME, "開いているファイル自体には抽出できません。別の名前を指定してください。")
            return
        try:
            self.doc.extract(rows, path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"抽出できませんでした。\n{type(e).__name__}: {e}")
            return
        self.message.emit(f"{len(rows)} ページを抽出しました: {path}", 6000)

    # ================================================================ 自動再読み込み
    def _stamp(self):
        try:
            st = os.stat(self.doc.path)
            return st.st_mtime_ns, st.st_size
        except (OSError, TypeError):
            return None

    def _watch(self, path: str | None, old: str | None = None):
        if old and old in self._watcher.files():
            self._watcher.removePath(old)
        if path and os.path.exists(path):
            self._watcher.addPath(path)
            self._own_stamp = self._stamp()

    def _check_reload(self):
        path = self.doc.path
        if not path:
            return
        if not os.path.exists(path):        # 書き換え途中（いったん削除→作成）など
            if self._reload_tries < 10:
                self._reload_tries += 1
                self._reload_timer.start()
            return
        if path not in self._watcher.files():
            self._watcher.addPath(path)     # 置き換え保存されると監視が外れるため付け直す
        stamp = self._stamp()
        if stamp == self._own_stamp:
            return
        if not self.auto_reload:
            return
        if self.doc.is_modified:
            self._own_stamp = stamp
            self.message.emit("ファイルが外部で変更されました（未保存の編集があるため再読み込みしていません）", 8000)
            return
        try:
            new = PdfDocument.open(path)
        except PasswordRequired:
            return
        except (EditError, OSError):
            if self._reload_tries < 10:     # 書き込み途中の可能性があるので少し待って再試行
                self._reload_tries += 1
                self._reload_timer.start()
            return
        self._reload_tries = 0
        own = [v for v in self.views if v.doc is self.doc]
        states = [(v.current_page(), v.fit_mode(), v.zoom_percent()) for v in own]
        old = self.doc
        self.doc = new
        self.thumb_model.set_document(new)
        self.grid.set_document(new)
        self.details.set_document(new)
        for v, (page, mode, zoom) in zip(own, states):
            v.set_document(new)
            v.restore_state(min(page, new.page_count - 1), mode, zoom)
        for v in list(self.foreign_views):    # 別のタブの分割表示で見ているもの
            tab = v.parent()
            while tab is not None and not isinstance(tab, DocumentTab):
                tab = tab.parent()
            if tab is not None:
                tab.linked_doc_replaced(self)
        self.outline.set_document(new)
        self._update_color_list()
        self.form_panel.set_document(new)
        self._update_form_tab()
        self.annot_panel.set_document(new)
        old.close()
        self._own_stamp = stamp
        self._rerun_search()
        self.message.emit("外部での変更を読み込みました", 4000)
        self.reloaded.emit()
        self.stateChanged.emit()

    # ================================================================ 検索
    def show_search(self):
        """Ctrl+F: 検索バーを開く。短い選択文字列があればそれで検索する。"""
        text = self.view.selected_text()
        text = text if text and "\n" not in text and len(text) <= 80 else None
        self.search_bar.open_bar(text)
        if text:
            self.run_search(text)

    def run_search(self, text: str):
        text = text.strip()
        self._hit = -1
        self._search_from = self.view.current_page()
        self._each_view(lambda v: v.set_search_hits({}, None))
        if not text:
            self.engine.stop()
            self.search_bar.status.setText("")
            self.search_panel.show_placeholder("Ctrl+F で検索すると、ここに結果が並びます")
            return
        self.search_panel.show_placeholder(f"「{text}」を検索しています...")
        if self.sidebar.isVisible():
            self.sidebar.setCurrentWidget(self.search_panel)
        self.engine.start(self.doc, text)

    def _rerun_search(self):
        if self.engine.text and self.search_bar.isVisible():
            self.run_search(self.engine.text)

    def _on_hits_added(self, n: int):
        hits = self.engine.hits
        self.search_panel.append_hits(hits, len(hits) - n, self.doc.page_label)
        cur = (hits[self._hit][0], hits[self._hit][1]) if self._hit >= 0 else None
        self._each_view(lambda v: v.set_search_hits(self.engine.by_page, cur))
        if self._hit < 0:
            # 今見ているページ以降で最初に見つかったものへ移動
            for k in range(len(hits) - n, len(hits)):
                if hits[k][0] >= self._search_from:
                    self.go_hit(k)
                    break
        self._update_search_status()

    def _on_search_progress(self, done: int, total: int):
        if not self.engine.hits:
            self.search_bar.status.setText(f"検索中... {done} / {total} ページ")

    def _on_search_finished(self):
        if not self.engine.text:
            return
        if not self.engine.hits:
            self.search_panel.show_placeholder(f"「{self.engine.text}」は見つかりませんでした")
        elif self._hit < 0:
            self.go_hit(0)
        self._update_search_status()

    def _update_search_status(self):
        hits = self.engine.hits
        if not hits:
            self.search_bar.status.setText("見つかりません" if self.engine.done else "検索中...")
            return
        pos = f"{self._hit + 1} / " if self._hit >= 0 else ""
        more = "" if self.engine.done else "（検索中）"
        self.search_bar.status.setText(f"{pos}{len(hits)} 件{more}")

    def find_next(self, step: int = 1):
        if not self.engine.text:
            self.show_search()
            return
        hits = self.engine.hits
        if not hits:
            return
        if self._hit < 0:
            cur = self.view.current_page()
            ks = [k for k, h in enumerate(hits) if (h[0] >= cur if step > 0 else h[0] <= cur)]
            k = (ks[0] if step > 0 else ks[-1]) if ks else (0 if step > 0 else len(hits) - 1)
        else:
            k = (self._hit + step) % len(hits)
        self.go_hit(k)

    def go_hit(self, k: int):
        hits = self.engine.hits
        if not (0 <= k < len(hits)):
            return
        self._hit = k
        page, rect, _ctx = hits[k]
        self._each_view(lambda v: v.set_search_hits(self.engine.by_page, (page, rect)))
        self.view.show_hit(page, rect)
        self.search_panel.select_hit(k)
        self._update_search_status()

    def _on_search_closed(self):
        self.engine.stop()
        self._hit = -1
        self._each_view(lambda v: v.set_search_hits({}, None))
        self.search_panel.show_placeholder("Ctrl+F で検索すると、ここに結果が並びます")
        self.view.setFocus()

    # ================================================================ 第5段階: ページ・文書の編集
    def select_range_dialog(self):
        dlg = RangeSelectDialog(self.doc.page_count, self.thumbs.selected_rows(), self)
        if dlg.exec():
            pages = dlg.pages()
            self.thumbs.select_rows(pages, pages[0])
            self.sidebar.setCurrentWidget(self.pages_box)
            self.message.emit(f"{len(pages)} ページを選択しました", 3000)

    def replace_dialog(self):
        rows = self.target_rows()
        start = os.path.dirname(self.doc.path) if self.doc.path else ""
        path, _ = QFileDialog.getOpenFileName(self, "差し替えに使う PDF", start, "PDF (*.pdf)")
        if not path:
            return
        try:
            src = ask_password(self, lambda pw: load_pdf(path, pw), path)
        except (EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"開けませんでした。\n{e}")
            return
        if src is None:
            return
        count = src.page_count
        src.close()
        dlg = ReplaceDialog(rows, path, count, self)
        if not dlg.exec():
            return
        res = self._edit(lambda: ask_password(
            self, lambda pw: self.doc.replace_pages(rows, path, dlg.pages(), pw), path))
        if res:
            self._after_edit(res, res[0])
            self.message.emit(f"{len(rows)} ページを差し替えました（Ctrl+Z で元に戻せます）", 4000)

    def grayscale_dialog(self, all_pages: bool = False):
        rows = list(range(self.doc.page_count)) if all_pages else self.target_rows()
        r = QMessageBox.question(
            self, APP_NAME,
            f"{len(rows)} ページを白黒（グレースケール）にします。\n"
            "文字は文字のまま残るので、検索やコピーもできます。Ctrl+Z で元に戻せます。")
        if r != QMessageBox.StandardButton.Yes:
            return
        res = self._edit(lambda: self.doc.grayscale(rows))
        if res:
            self._after_edit(res if not all_pages else None, self.view.current_page())
            self.message.emit(f"{len(rows)} ページを白黒にしました", 4000)

    def ocr_dialog(self, all_pages: bool = False):
        """スキャンしたページを文字認識して、検索・コピーできるようにする。"""
        from PySide6.QtWidgets import QApplication, QProgressDialog
        from . import ocr as O
        langs = O.available_languages()
        if not langs:
            QMessageBox.warning(self, APP_NAME, "文字認識に使うデータ（tessdata フォルダ）が見つかりません。\n"
                                "アプリのフォルダに tessdata を置いてください（README の「文字認識」を参照）。")
            return
        rows = list(range(self.doc.page_count)) if all_pages else self.target_rows()
        language = "+".join(langs)
        names = "・".join(O.LANGS[c] for c in langs)
        r = QMessageBox.question(
            self, APP_NAME,
            f"{len(rows)} ページを文字認識します（{names}）。\n"
            "見た目は変わらず、検索やコピーができるようになります。すでに文字があるページは飛ばします。\n"
            "1 ページあたり数秒かかります。Ctrl+Z で元に戻せます。")
        if r != QMessageBox.StandardButton.Yes:
            return
        prog = QProgressDialog("文字認識しています...", "中止", 0, len(rows), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(300)

        def step(k, total):
            prog.setMaximum(total)
            prog.setValue(k)
            QApplication.processEvents()
            return not prog.wasCanceled()

        try:
            res = self.doc.ocr(rows, language=language, progress=step)
        except EditError as e:
            prog.close()
            QMessageBox.information(self, APP_NAME, str(e))
            return
        except Exception as e:
            prog.close()
            QMessageBox.warning(self, APP_NAME, f"文字認識できませんでした。\n{type(e).__name__}: {e}")
            return
        prog.close()
        self._after_edit(res if not all_pages else None, self.view.current_page())
        self.message.emit(f"{len(res)} ページを文字認識しました（Ctrl+Z で元に戻せます）", 5000)

    def split_dialog(self):
        dlg = SplitDialog(self.doc, self)
        if not dlg.exec():
            return
        groups = dlg.groups()
        paths = dlg.paths(groups)
        exist = [p for p in paths if os.path.exists(p)]
        if exist:
            r = QMessageBox.question(self, APP_NAME, f"{len(exist)} 個のファイルがすでにあります。上書きしますか？\n"
                                     + "\n".join(os.path.basename(p) for p in exist[:5]))
            if r != QMessageBox.StandardButton.Yes:
                return
        if self.doc.path and any(os.path.normcase(p) == os.path.normcase(self.doc.path) for p in paths):
            QMessageBox.information(self, APP_NAME, "開いているファイル自体には書き出せません。ファイル名を変えてください。")
            return
        try:
            for g, p in zip(groups, paths):
                self.doc.extract(g, p)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"分割できませんでした。\n{type(e).__name__}: {e}")
            return
        self.message.emit(f"{len(paths)} 個のファイルに分割しました: {os.path.dirname(paths[0])}", 6000)

    def compress_dialog(self):
        base = os.path.splitext(self.doc.path or os.path.join(os.path.expanduser("~"), "無題.pdf"))[0]
        dlg = CompressDialog(base + "_圧縮.pdf", self)
        if not dlg.exec():
            return
        path, dpi, quality = dlg.values()
        if self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path):
            QMessageBox.information(self, APP_NAME, "開いているファイル自体には保存できません。別の名前を指定してください。")
            return
        try:
            before, after = self.doc.save_compressed(path, dpi, quality)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"保存できませんでした。\n{type(e).__name__}: {e}")
            return
        mb = lambda n: f"{n / 1024 / 1024:.2f} MB"
        msg = f"保存しました: {os.path.basename(path)}（{mb(after)}"
        if before:
            msg += f"、元は {mb(before)}・{(1 - after / before) * 100:.0f}% 削減" if after < before else f"、元は {mb(before)}"
        self.message.emit(msg + "）", 8000)

    # ---- フォーム
    def _on_form_value(self, key, value, name):
        if self.doc.set_form_value(key, value, name):
            self._refresh_models()
            self._each_view(lambda v: v.viewport().update())
            self.stateChanged.emit()

    def _update_form_tab(self):
        """入力欄のある PDF のときだけ「フォーム」タブを出す。"""
        self.sidebar.setTabVisible(self.sidebar.indexOf(self.form_panel), self.form_panel.has_fields())

    def _on_form_clicked(self, key):
        self.sidebar.setVisible(True)
        self.sidebar.setCurrentWidget(self.form_panel)
        self.form_panel.focus_field(key)

    # ---- しおり
    def _on_outline_edited(self, entries, desc):
        if self.doc.set_outline(entries, desc):
            sel = getattr(self.outline, "_select_after", None)
            self.outline.rebuild()
            self.outline.select_entry(sel)
            self.stateChanged.emit()

    # ================================================================ 第6段階: 注釈
    def _after_annot(self, select_key=None):
        """注釈だけが変わったとき（サムネイルの選択は崩さずに描き直す）。"""
        self._models_updated()
        self.thumbs.viewport().update()
        self._each_view(lambda v: v.refresh_annots())
        self.annot_panel.refresh(select_key)
        self.stateChanged.emit()

    def _to_unrot_rect(self, i: int, x0, y0, x1, y1) -> tuple:
        ax, ay = self.doc.to_unrotated(i, x0, y0)
        bx, by = self.doc.to_unrotated(i, x1, y1)
        return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))

    def _on_annot_requested(self, kind: str, i: int, data):
        """ビューで描いた図形などから注釈を作る（data は表示と同じ座標系）。"""
        ref = self.doc.pages[i]
        color, width = self.annot_style(kind)
        common = dict(src=ref.src, index=ref.index, color=tuple(color), width=float(width),
                      author=self.annot_author)
        if kind in ("highlight", "underline", "strikeout"):
            rects = tuple(self._to_unrot_rect(i, *r) for r in data)
            xs0, ys0, xs1, ys1 = zip(*rects)
            spec = AnnotSpec(kind, rect=(min(xs0), min(ys0), max(xs1), max(ys1)), points=rects,
                             opacity=0.5 if kind == "highlight" else 1.0, **common)
        elif kind in ("rect", "circle"):
            spec = AnnotSpec(kind, rect=self._to_unrot_rect(i, *data), **common)
        elif kind == "redact":
            spec = AnnotSpec(kind, rect=self._to_unrot_rect(i, *data), **dict(common, color=(1.0, 0.0, 0.0)))
        elif kind == "whiteout":
            spec = AnnotSpec(kind, rect=self._to_unrot_rect(i, *data), fill=(1.0, 1.0, 1.0),
                             **dict(common, color=(1.0, 1.0, 1.0), width=0.0))
        elif kind in ("erase_white", "put_text", "put_image", "link"):
            return self._content_tool(kind, i, data)
        elif kind in ("line", "arrow"):
            p0 = self.doc.to_unrotated(i, *data[0])
            p1 = self.doc.to_unrotated(i, *data[1])
            le0, le1 = self.line_ends(kind)
            spec = AnnotSpec(kind, rect=(min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1])),
                             points=(p0, p1), le_start=le0, le_end=le1, **common)
        elif kind in ("measure", "measure_area"):      # 距離・面積（data = 点のリスト）
            pts = tuple(self.doc.to_unrotated(i, *q) for q in data)
            xs, ys = zip(*pts)
            scale = (self._event_view or self.view).meas.mm_per_pt or 0.0
            spec = AnnotSpec(kind, rect=(min(xs), min(ys), max(xs), max(ys)), points=pts,
                             scale=float(scale), **dict(common, width=max(1.0, float(width))))
        elif kind == "ink":
            pts, last = [], None
            for x, y in data:              # 近すぎる点は間引く
                q = self.doc.to_unrotated(i, x, y)
                if last is None or abs(q[0] - last[0]) + abs(q[1] - last[1]) >= 0.8:
                    pts.append(q)
                    last = q
            if len(pts) < 2:
                return
            xs, ys = zip(*pts)
            spec = AnnotSpec(kind, rect=(min(xs), min(ys), max(xs), max(ys)), points=(tuple(pts),), **common)
        elif kind == "note":
            text, ok = QInputDialog.getMultiLineText(self, "付箋", "メモの内容:")
            if not ok:
                return
            x, y = self.doc.to_unrotated(i, *data)
            spec = AnnotSpec(kind, rect=(x, y, x + 20, y + 20), text=text, **common)
        elif kind == "freetext":           # その場で書く入力欄を出す（確定したら _on_text_done）
            (self._event_view or self.view).begin_text_edit(i, data, self._new_text_style())
            return
        elif kind == "stamp":
            st = self.stamp_provider()
            if not st:
                return
            png, ratio = st
            w = 150.0
            h = w / ratio
            x, y = data
            rect = self._to_unrot_rect(i, x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            if self.doc.pages[i].rot or self.doc.sources[ref.src].doc[ref.index].rotation:
                pass   # 回転ページでも矩形はそのまま（画像は MuPDF が正立させる）
            spec = AnnotSpec(kind, rect=rect, image=png, **common)
        else:
            return
        if spec.kind in STYLED_KINDS:
            from dataclasses import replace as _replace
            spec = _replace(spec, **self.draw_extras(spec.kind))
        key = self.doc.add_annot(spec)
        self._after_annot(key)
        ev = self._event_view or self.view
        if kind in PLACE_ONCE_KINDS:       # 続けて書くことは少ないので、書いたら掌ツールに戻して選んだ状態にする
            self.annotPlaced.emit()
        ev.select_annot_key(key, i, scroll=False) if ev._tool == "hand" else None
        if kind in ("measure", "measure_area"):
            from .annots import measure_text
            from .measure_calc import total_text
            mode = "area" if kind == "measure_area" else "length"
            total = total_text(mode, [list(v.points) for _k, v in self.doc.measure_specs(kind)], spec.scale)
            self.message.emit(f"{'面積' if mode == 'area' else '距離'} {measure_text(spec)}"
                              + (f"　{total}" if total else "") + "　（点をドラッグで変更 / Ctrl+ドラッグで複製）", 8000)

    TEXT_STYLE_KEYS = ("font", "fontsize", "color", "fill", "align", "valign", "halo", "text_bg", "width", "opacity")

    def _new_text_style(self) -> dict:
        st = {"font": "", "fontsize": 12.0, "color": (0.0, 0.0, 0.0), "fill": None, "align": 0, "valign": 0,
              "halo": None, "text_bg": None, "width": 0.0, "opacity": 1.0}
        st.update(self.text_style() or {})
        return st

    def _fit_text_rect(self, spec, disp_rect) -> tuple:
        """文字が全部入るように、枠（表示座標）の高さを広げる。"""
        from .annot_text import needed_height
        x0, y0, x1, y1 = disp_rect
        need = needed_height(spec, x1 - x0)
        return (x0, y0, x1, y0 + need) if y1 - y0 < need - 0.5 else (x0, y0, x1, y1)

    def _on_text_done(self, i: int, rect, text: str, key, style: dict):
        """その場で書いた文字を注釈にする（key があればその注釈の書き直し）。"""
        from dataclasses import replace as _replace
        style = {k: v for k, v in style.items() if k in self.TEXT_STYLE_KEYS}
        for k in ("color", "fill", "halo", "text_bg"):
            if style.get(k) is not None:
                style[k] = tuple(float(c) for c in style[k])
        ev = self._event_view or self.view
        if key is None:
            if not text.strip():
                return
            ref = self.doc.pages[i]
            spec = AnnotSpec("freetext", src=ref.src, index=ref.index, text=text, author=self.annot_author,
                             **{k: v for k, v in style.items() if v is not None or k in ("fill", "halo", "text_bg")})
            spec = _replace(spec, rect=self._to_unrot_rect(i, *self._fit_text_rect(spec, rect)))
            key = self.doc.add_annot(spec)
            self._after_annot(key)
            self.annotPlaced.emit()            # 書いたら掌ツールに戻して、書いたものを選んだ状態に
            ev.select_annot_key(key, i, scroll=False)
            return
        if not text.strip():                   # 文字を全部消したら、注釈も消す
            return self.delete_annot(key)
        cur = self.doc.text_spec(key)
        if cur is None:
            return
        new_spec = _replace(cur, text=text, **style)
        info = self._annot_info(key)
        disp = tuple(info["rect"]) if info else tuple(rect)
        changes = dict(style, text=text, rect=self._to_unrot_rect(i, *self._fit_text_rect(new_spec, disp)))
        new = self.doc.edit_text(key, desc="テキストボックスを書き直し", **changes)
        if new:
            self._after_annot(new)
            ev.select_annot_key(new, i, scroll=False)

    def edit_text_style(self, key, **changes):
        """選んでいるテキストボックスの見た目を変える（ツールウィンドウから）。変えた後のキーを返す。"""
        from dataclasses import replace as _replace
        info = self._annot_info(key)
        cur = self.doc.text_spec(key)
        if cur is None or not info:
            return None
        if "fontsize" in changes or "font" in changes:      # 大きくした文字が入るように枠を広げる
            fit = self._fit_text_rect(_replace(cur, **changes), tuple(info["rect"]))
            if fit != tuple(info["rect"]):
                changes["rect"] = self._to_unrot_rect(info["page"], *fit)
        new = self.doc.edit_text(key, **changes)
        if new:
            self._after_annot(new)
            (self._event_view or self.active_view).select_annot_key(new, info["page"], scroll=False)
        return new

    def _on_annot_move(self, key, i: int, p0, p1):
        a0 = self.doc.to_unrotated(i, *p0)
        a1 = self.doc.to_unrotated(i, *p1)
        if self.doc.update_annot(key, move=(a1[0] - a0[0], a1[1] - a0[1]), desc="注釈を移動"):
            self._after_annot(key)

    def _on_annot_copy(self, key, i: int, p0, p1):
        """Ctrl+ドラッグ: 注釈を複製して、複製した方を選んだ状態にする。"""
        a0 = self.doc.to_unrotated(i, *p0)
        a1 = self.doc.to_unrotated(i, *p1)
        new = self.doc.duplicate_annot(key, (a1[0] - a0[0], a1[1] - a0[1]))
        if new is None:
            self.message.emit("元からある注釈は複製できません", 4000)
            return
        self._after_annot(new)
        (self._event_view or self.view).select_annot_key(new, i, scroll=False)
        self.message.emit("注釈を複製しました（Ctrl+Z で元に戻せます）", 4000)

    def _on_annot_rotate(self, key, i: int, degrees: float, pivot):
        """注釈をつまみで回した（pivot は表示と同じ座標系の回転の中心）。"""
        if self.doc.rotate_annot(key, degrees, self.doc.to_unrotated(i, *pivot)):
            self._after_annot(key)
            (self._event_view or self.view).select_annot_key(key, i, scroll=False)

    def _on_annot_rot_resize(self, key, i: int, fixed, moved):
        """回した注釈の角をつかんで大きさを変えた（回す前の枠の向きのまま）。"""
        if self.doc.resize_rotated(key, self.doc.to_unrotated(i, *fixed), self.doc.to_unrotated(i, *moved)):
            self._after_annot(key)
            (self._event_view or self.view).select_annot_key(key, i, scroll=False)

    def copy_annot(self, view: PageView | None = None) -> bool:
        """選んでいる注釈をコピーする（Ctrl+V で同じ位置に貼れる）。選んでいなければ False。"""
        v = view or self.active_view
        sel = v.selected_annot()
        if sel is None:
            return False
        owner = self._owner_of(v)
        spec = owner.doc.annot_spec(sel["key"])
        if spec is None:
            self.message.emit("元からある注釈はコピーできません（このアプリで追加した注釈はコピーできます）", 5000)
            return True
        ref = owner.doc.pages[sel["page"]]
        annots_mod.CLIP.update(specs=[spec], origin=(id(owner.doc), ref.src, ref.index), pasted=0)
        self.message.emit("注釈をコピーしました（別のページを開いて Ctrl+V で同じ位置に貼り付けられます）", 5000)
        return True

    def paste_annot(self, view: PageView | None = None) -> bool:
        """コピーした注釈を、いま見ているページの同じ位置に貼る。同じページに貼るときだけ少しずらす。"""
        v = view or self.active_view
        clip = annots_mod.CLIP
        if not clip["specs"]:
            self.message.emit("貼り付ける注釈がありません（注釈を選んで Ctrl+C でコピーします）", 4000)
            return False
        owner = self._owner_of(v)
        i = v.current_page()
        if not 0 <= i < owner.doc.page_count:
            return False
        ref = owner.doc.pages[i]
        same = clip["origin"] == (id(owner.doc), ref.src, ref.index)
        if same:
            clip["pasted"] += 1
        d = 12.0 * clip["pasted"] if same else 0.0
        keys = owner.doc.paste_annots(clip["specs"], i, (d, d))
        if not keys:
            return False
        owner._after_annot(keys[-1])
        v.select_annot_key(keys[-1], i, scroll=False)
        self.message.emit(f"{i + 1} ページに注釈を貼り付けました"
                          + ("（同じページなので少しずらしました）" if same else "（同じ位置）")
                          + "（Ctrl+Z で元に戻せます）", 5000)
        return True

    # ---- ページのコピー＆貼り付け（左のページ一覧で Ctrl+C / Ctrl+V。別のウィンドウの PDF にも貼れる）
    def pages_focused(self) -> bool:
        """左のページ一覧（サイドバー・一覧ビュー）にキー入力の焦点があるか。"""
        fw = QApplication.focusWidget()
        return fw is not None and fw in (self.thumbs, self.grid.list)

    def copy_pages(self) -> bool:
        """選んでいるページをクリップボードへ（その時点の見た目のまま PDF データで）。"""
        rows = self.thumbs.selected_rows()
        if not rows:
            self.message.emit("コピーするページが選択されていません", 4000)
            return False
        out = self.doc.build(rows, with_toc=False)
        try:
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
        md = QMimeData()
        md.setData(PAGES_CLIP_MIME, QByteArray(data))
        QApplication.clipboard().setMimeData(md)
        self.message.emit(f"{len(rows)} ページをコピーしました（別の PDF のページ一覧で Ctrl+V で、"
                          "選んだページの後ろに貼り付けられます）", 5000)
        return True

    @staticmethod
    def clipboard_has_pages() -> bool:
        md = QApplication.clipboard().mimeData()       # 空のときは None のことがある
        return bool(md is not None and md.hasFormat(PAGES_CLIP_MIME))

    def paste_pages(self) -> bool:
        """コピーしたページを、選んでいるページの後ろ（選択がなければ末尾）に入れる。"""
        md = QApplication.clipboard().mimeData()
        data = bytes(md.data(PAGES_CLIP_MIME)) if md.hasFormat(PAGES_CLIP_MIME) else b""
        if not data:
            self.message.emit("貼り付けるページがありません（ページ一覧でページを選んで Ctrl+C でコピーします）", 4000)
            return False
        rows = self.thumbs.selected_rows()
        at = rows[-1] + 1 if rows else self.doc.page_count
        self.receive_pdf_data(data, at, -1)
        return True

    def clear_measure_annots(self) -> int:
        """距離・面積の注釈をすべて消す。"""
        n = self.doc.delete_measure_annots()
        if n:
            self._each_view(lambda v: v.select_annot(None))
            self._after_annot()
            self.message.emit(f"距離・面積を {n} 件消しました（Ctrl+Z で元に戻せます）", 4000)
        return n

    def _on_annot_endpoint(self, key, i: int, which: int, pt):
        info = self._annot_info(key)
        if not info or not info.get("points"):
            return
        pts = [list(q) for q in info["points"]]
        pts[which] = list(pt)
        new = tuple(self.doc.to_unrotated(i, *q) for q in pts)
        if self.doc.update_annot(key, points=new, desc="線の端を移動"):
            self._after_annot(key)

    def _on_annot_activated(self, key, page: int):
        self.view.select_annot_key(key, page)

    def _annot_info(self, key):
        for a in self.doc.all_annots():
            if a["key"] == key:
                return a
        return None

    def edit_annot(self, key):
        info = self._annot_info(key)
        if not info or not info["editable"]:
            return
        spec = self.doc.text_spec(key)
        if spec is not None:               # このアプリのテキストボックスは、その場で書き直す
            from dataclasses import asdict
            style = {k: v for k, v in asdict(spec).items() if k in self.TEXT_STYLE_KEYS}
            (self._event_view or self.view).begin_text_edit(info["page"], tuple(info["rect"]), style, key, spec.text)
            return
        spec = self.doc.annot_spec(key)
        width = spec.width if spec else (info.get("width") or None)
        opacity = spec.opacity if spec else info.get("opacity", 1.0)
        dlg = AnnotEditDialog(info, width, opacity, self,
                              dash=info.get("dash"), head=info.get("head"))
        if not dlg.exec():
            return
        v = dlg.values()
        if self.doc.update_annot(key, color=v["color"] if info["kind"] != "stamp" else None,
                                 width=v["width"], opacity=v["opacity"], text=v["text"], le=v.get("le"),
                                 dash=v.get("dash"), head=v.get("head"),
                                 desc=f"{info['label']}を編集"):
            self._after_annot(key)

    def delete_annot(self, key):
        if self.doc.delete_annot(key):
            self._each_view(lambda v: v.select_annot(None))
            self._after_annot()
            self.message.emit("注釈を削除しました（Ctrl+Z で元に戻せます）", 4000)

    def set_annots_visible(self, on: bool):
        self.doc.show_annots = bool(on)
        if self.annot_panel.show_box.isChecked() != bool(on):
            self.annot_panel.show_box.blockSignals(True)
            self.annot_panel.show_box.setChecked(bool(on))
            self.annot_panel.show_box.blockSignals(False)
        self._models_updated()
        self._each_view(lambda v: v.viewport().update())

    # ================================================================ 第8段階: ページの追加と並べ替え
    def insert_blank_dialog(self):
        dlg = BlankPageDialog(self.target_rows(), self)
        if dlg.exec():
            at, count, size = dlg.values()
            res = self._edit(lambda: self.doc.insert_blank(at, count, size))
            if res:
                self._after_edit(res, res[0])
                self.message.emit(f"白紙ページを {count} 枚挿入しました", 4000)

    def insert_images_dialog(self, after: bool = True):
        rows = self.target_rows()
        at = rows[-1] + 1 if after else rows[0]
        start = os.path.dirname(self.doc.path) if self.doc.path else ""
        files, _ = QFileDialog.getOpenFileNames(self, "ページにする画像", start,
                                                "画像 (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)")
        if not files:
            return
        dlg = ImageFitDialog(len(files), parent=self)
        if not dlg.exec():
            return
        res = self._edit(lambda: self.doc.insert_images(files, at, dlg.fit()))
        if res:
            self._after_edit(res, res[0])
            self.message.emit(f"画像を {len(res)} ページ挿入しました", 4000)

    def duplex_dialog(self):
        sel = self.thumbs.selected_rows()
        dlg = DuplexDialog(self.doc.page_count, sel, self)
        if not dlg.exec():
            return
        rows = sel if dlg.use_selection() else None
        res = self._edit(lambda: self.doc.interleave(rows, dlg.reverse.isChecked()))
        if res:
            self._after_edit(res, res[0])
            self.message.emit(f"{len(res)} ページを両面の順に並べ替えました（Ctrl+Z で元に戻せます）", 5000)

    def reverse_pages(self):
        sel = self.thumbs.selected_rows()
        res = self._edit(lambda: self.doc.reverse(sel if len(sel) >= 2 else None))
        if res:
            self._after_edit(res if len(sel) >= 2 else None, self.view.current_page())
            self.message.emit(f"{len(res)} ページを逆の順番にしました", 4000)

    def receive_pages(self, src_view, rows: list, at: int, move: bool, replace: int = -1):
        """別のタブのサムネイル欄からドロップされたページを入れる（move=True なら元のタブから消す）。
        replace >= 0 ならそのページと差し替える。"""
        src_doc = src_view.model().doc
        if src_doc is None:
            return
        if src_doc is self.doc:              # 同じ文書のサイドバー ⇔ 一覧: 並べ替え
            if replace < 0:
                self._on_pages_moved(rows, at)
            return
        res = self._edit(lambda: self.doc.insert_from(src_doc, rows, at, replace if replace >= 0 else None))
        if not res:
            return
        self._after_edit(res, res[0])
        msg = (f"{replace + 1} ページを別のタブの {len(rows)} ページと差し替えました" if replace >= 0
               else f"{len(rows)} ページを別のタブからコピーしました")
        if move:
            src_tab = src_view.parent()
            while src_tab is not None and not isinstance(src_tab, DocumentTab):
                src_tab = src_tab.parent()
            if src_tab is not None:
                if len(rows) >= src_doc.page_count:
                    msg += "（元のタブはすべてのページになるため消していません）"
                else:
                    focus = src_tab._edit(lambda: src_doc.delete(rows))
                    if focus is not None:
                        src_tab._after_edit([focus], focus)
                        msg = f"{len(rows)} ページを別のタブから移動しました"
        self.message.emit(msg + "（Ctrl+Z で元に戻せます）", 5000)

    # ================================================================ 第9段階: 書き出しと文書情報
    def _start_dir(self) -> str:
        return os.path.dirname(self.doc.path) if self.doc.path else os.path.expanduser("~")

    def export_images_dialog(self):
        dlg = ExportImagesDialog(self.doc.page_count, self.view.current_page(), self.thumbs.selected_rows(),
                                 self._start_dir(), self)
        if not dlg.exec():
            return
        from PySide6.QtWidgets import QApplication, QProgressDialog
        pages = dlg.pages()
        prog = QProgressDialog("書き出しています...", "中止", 0, len(pages), self)
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(400)

        def step(k, total):
            prog.setValue(k)
            QApplication.processEvents()
            return not prog.wasCanceled()

        try:
            files = self.doc.export_page_images(pages, dlg.folder.text(), dlg.pattern.text(),
                                                dlg.fmt.currentData(), dlg.dpi.currentData(),
                                                dlg.quality.value(), step)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"書き出せませんでした。\n{type(e).__name__}: {e}")
            return
        finally:
            prog.setValue(len(pages))
        self.message.emit(f"{len(files)} 枚の画像を書き出しました: {dlg.folder.text()}", 6000)

    def extract_images_dialog(self):
        dlg = ExtractImagesDialog(self.doc.page_count, self.view.current_page(), self.thumbs.selected_rows(),
                                  self._start_dir(), self)
        if not dlg.exec():
            return
        try:
            files = self.doc.extract_embedded_images(dlg.pages(), dlg.folder.text(), dlg.min_px.value())
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"取り出せませんでした。\n{type(e).__name__}: {e}")
            return
        if files:
            self.message.emit(f"{len(files)} 個の画像を取り出しました: {dlg.folder.text()}", 6000)
        else:
            QMessageBox.information(self, APP_NAME, "取り出せる画像はありませんでした。")

    def attachments_dialog(self):
        AttachmentsDialog(self.doc, self).exec()

    def protect_dialog(self):
        """パスワード・制限を付けて保存（以後の上書き保存でも付く）。"""
        dlg = PasswordDialog(self.doc.sources[0].password or "" if self.doc.sources else "", self)
        if not dlg.exec():
            return
        path, _ = QFileDialog.getSaveFileName(self, "パスワードを付けて保存", self.doc.path or "", "PDF (*.pdf)")
        if not path:
            return
        old = (self.doc.encryption, self.doc.encryption_decided)
        self.doc.encryption, self.doc.encryption_decided = dlg.values(), True
        same = self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path)
        if not self._save_to(path, backup=bool(same)):
            self.doc.encryption, self.doc.encryption_decided = old
            return
        self.message.emit("パスワードを付けて保存しました（以後の上書き保存でも付きます）", 6000)

    def sign_dialog(self):
        """今の編集内容に電子署名して、新しい PDF として保存する。"""
        import tempfile
        from . import sign
        from .sign_dialog import SignDialog
        win = self.window()
        st = getattr(win, "settings", None)
        dlg = SignDialog(self, st.get("sign_pfx") if st else "", self._start_dir())
        if not dlg.exec():
            return
        base = os.path.splitext(self.doc.path)[0] + "_signed.pdf" if self.doc.path else ""
        path, _ = QFileDialog.getSaveFileName(self, "署名して保存", base, "PDF (*.pdf)")
        if not path:
            return
        if self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path):
            QMessageBox.information(self, APP_NAME, "開いているファイル自体には書き出せません。別のファイル名にしてください。")
            return
        fd, tmp = tempfile.mkstemp(suffix=".pdf", prefix="pdf1sign_")
        os.close(fd)
        try:
            self.doc.save_copy_as(tmp)
            sign.sign_pdf(tmp, path, dlg.pfx.text().strip(), dlg.pw.text(), dlg.reason.text().strip(),
                          dlg.location.text().strip(), dlg.visible.isChecked())
        except (sign.SignError, EditError, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"署名できませんでした。\n{e}")
            return
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        if st:
            st.set("sign_pfx", dlg.pfx.text().strip())
            st.save()
        self.message.emit(f"署名して保存しました: {path}", 6000)

    def verify_dialog(self):
        """開いているファイルの電子署名を確かめる（保存済みのファイルが対象）。"""
        from . import sign
        if not self.doc.path:
            QMessageBox.information(self, APP_NAME, "保存したファイルで確認できます。")
            return
        try:
            sigs = sign.verify(self.doc.path)
        except sign.SignError as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        if not sigs:
            QMessageBox.information(self, APP_NAME, "このファイルには電子署名がありません。")
            return
        lines = []
        for s in sigs:
            state = "有効（書き換えなし）" if s.intact else "無効（署名後に書き換えられています）"
            trust = "信頼された証明書" if s.trusted else "自己署名など（署名者の身元は確認できません）"
            lines.append(f"署名者: {s.signer}\n日時: {s.when}\n状態: {state}\n証明書: {trust}\n{s.note}")
        QMessageBox.information(self, APP_NAME, "\n\n".join(lines))

    def unprotect_dialog(self):
        """パスワード・制限を外して保存。"""
        path, _ = QFileDialog.getSaveFileName(self, "パスワード・制限を外して保存", self.doc.path or "", "PDF (*.pdf)")
        if not path:
            return
        old = (self.doc.encryption, self.doc.encryption_decided)
        self.doc.encryption, self.doc.encryption_decided = None, True
        same = self.doc.path and os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.doc.path)
        if not self._save_to(path, backup=bool(same)):
            self.doc.encryption, self.doc.encryption_decided = old
            return
        self.message.emit("パスワード・制限を外して保存しました", 6000)

    def flatten_dialog(self, all_pages: bool = False):
        rows = list(range(self.doc.page_count)) if all_pages else self.target_rows()
        r = QMessageBox.question(
            self, APP_NAME,
            f"{len(rows)} ページの注釈とフォームをページに焼き込みます（フラット化）。\n"
            "以後は注釈として編集できなくなりますが、どのソフトでも同じ見た目になります。Ctrl+Z で元に戻せます。")
        if r != QMessageBox.StandardButton.Yes:
            return
        res = self._edit(lambda: self.doc.flatten(rows))
        if res:
            self._after_edit(res if not all_pages else None, self.view.current_page())
            self.form_panel.set_document(self.doc)
            self._update_form_tab()
            self.message.emit(f"{len(rows)} ページをフラット化しました", 4000)

    # ================================================================ 第11段階: ページの加工
    def _dlg_args(self):
        return self.doc.page_count, self.view.current_page(), self.thumbs.selected_rows()

    def crop_dialog(self):
        cur = self.view.current_page()
        bb = self.doc.content_bbox(cur)
        pw, ph = self.doc.page_size(cur)
        mm = 25.4 / 72
        info = (f"{cur + 1} ページの白い余白: 上 {bb.y0 * mm:.0f} / 下 {(ph - bb.y1) * mm:.0f} / "
                f"左 {bb.x0 * mm:.0f} / 右 {(pw - bb.x1) * mm:.0f} mm")
        dlg = CropDialog(*self._dlg_args(), info, self)
        if not dlg.exec():
            return
        pages = dlg.pages()
        if dlg.r_auto.isChecked():
            fn = lambda: self.doc.crop(pages, auto=True, pad=dlg.pad.value() * 72 / 25.4)
        else:
            fn = lambda: self.doc.crop(pages, margins=dlg.margins_pt())
        res = self._edit(fn)
        if res:
            self._after_edit(res if len(res) < self.doc.page_count else None, self.view.current_page())
            self.message.emit(f"{len(res)} ページをトリミングしました（Ctrl+Z で元に戻せます）", 5000)

    def resize_dialog(self):
        dlg = ResizeDialog(*self._dlg_args(), self)
        if not dlg.exec():
            return
        pages = dlg.pages()
        res = self._edit(lambda: self.doc.resize(pages, dlg.paper.currentData(), dlg.orient.currentData()))
        if res:
            self._after_edit(res if len(res) < self.doc.page_count else None, self.view.current_page())
            self.message.emit(f"{len(res)} ページを {dlg.paper.currentText()} にしました", 5000)

    def nup_dialog(self):
        """N アップの新しい文書を作って返す（タブにするのは主ウィンドウ）。"""
        dlg = NupDialog(self.doc.page_count, self)
        if not dlg.exec():
            return None
        try:
            return self.doc.nup_document(dlg.n.currentData(), dlg.paper.currentData(), dlg.orient.currentData(),
                                         dlg.order.currentData(), dlg.border.isChecked(), dlg.gap.value() * 72 / 25.4)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"作成できませんでした。\n{type(e).__name__}: {e}")
            return None

    def page_numbers_dialog(self):
        dlg = PageNumberDialog(*self._dlg_args(), self)
        if not dlg.exec():
            return
        pages = dlg.pages()
        res = self._edit(lambda: self.doc.add_page_numbers(
            pages, dlg.template.currentText(), dlg.position(), dlg.start.value(), dlg.size.value(),
            dlg.margin.value() * 72 / 25.4, dlg.color.currentData()))
        if res:
            self._after_edit(res if len(res) < self.doc.page_count else None, self.view.current_page())
            self.message.emit(f"{len(res)} ページに文字を入れました（Ctrl+Z で元に戻せます）", 5000)

    def watermark_dialog(self):
        dlg = WatermarkDialog(*self._dlg_args(), self)
        if not dlg.exec():
            return
        png, ratio = dlg.watermark()
        pages = dlg.pages()
        res = self._edit(lambda: self.doc.add_watermark(pages, png, ratio, dlg.size.value() / 100,
                                                        dlg.position.currentData(), dlg.behind.isChecked()))
        if res:
            self._after_edit(res if len(res) < self.doc.page_count else None, self.view.current_page())
            self.message.emit(f"{len(res)} ページに透かしを入れました（Ctrl+Z で元に戻せます）", 5000)

    # ================================================================ 第12段階: 内容の編集
    def _on_annot_resize(self, key, i: int, rect):
        if self.doc.update_annot(key, rect=self._to_unrot_rect(i, *rect), desc="注釈の大きさを変更"):
            self._after_annot(key)
            (self._event_view or self.view).select_annot_key(key, i, scroll=False)

    def _content_tool(self, kind: str, i: int, rect):
        if kind == "erase_white":
            if self._edit(lambda: self.doc.erase_area(i, rect)):
                self._after_edit(None, i)
                self.message.emit("範囲の中身を消して白くしました（Ctrl+Z で元に戻せます）", 4000)
        elif kind == "put_text":
            dlg = PutTextDialog(self)
            if not dlg.exec() or not dlg.text.toPlainText().strip():
                return
            res = self._edit(lambda: self.doc.put_text(i, rect, dlg.text.toPlainText(), dlg.size.value(),
                                                       dlg.color.currentData()))
            if res:
                self._after_edit(None, i)
                self.message.emit("文字を書き込みました（Ctrl+Z で元に戻せます）", 4000)
        elif kind == "put_image":
            path, _ = QFileDialog.getOpenFileName(self, "貼り付ける画像", "",
                                                  "画像 (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff);;すべて (*.*)")
            if not path:
                return
            res = self._edit(lambda: self.doc.put_image(i, rect, path))
            if res:
                self._after_edit(None, i)
                self.message.emit("画像を貼り付けました（Ctrl+Z で元に戻せます）", 4000)
        elif kind == "link":
            dlg = LinkDialog(self.doc.page_count, self)
            if not dlg.exec() or dlg.target() is None:
                return
            if self._edit(lambda: self.doc.add_link(i, rect, dlg.target())):
                self._after_links()
                self.message.emit("リンクを追加しました（保存すると書き込まれます）", 4000)

    def _after_links(self):
        self._each_view(lambda v: v.viewport().update())
        self.stateChanged.emit()

    def edit_link(self, i: int, ln: dict):
        import pymupdf as fitz
        target = None
        if ln.get("_target"):
            j = self.doc.find_page(*ln["_target"])
            target = ("page", j) if j is not None else None
        elif ln.get("kind") == fitz.LINK_URI:
            target = ("uri", ln.get("uri", ""))
        elif ln.get("kind") == fitz.LINK_GOTO and (ln.get("page") or 0) >= 0:
            j = self.doc.find_page(self.doc.pages[i].src, ln.get("page", 0))
            target = ("page", j) if j is not None else None
        dlg = LinkDialog(self.doc.page_count, self, target, delete_button=True)
        if not dlg.exec():
            return
        if dlg.result_action == "delete":
            if self._edit(lambda: self.doc.delete_link(i, ln)):
                self._after_links()
                self.message.emit("リンクを削除しました", 4000)
            return
        if dlg.target() is not None and dlg.target() != target:
            if self._edit(lambda: self.doc.add_link(i, ln["from"], dlg.target(), replace_link=ln)):
                self._after_links()
                self.message.emit("リンクを変更しました", 4000)

    def redact_search_hits(self):
        """今の検索結果をすべて墨消しの範囲にする（まだ消さない。「墨消しを実行」で消える）。"""
        hits = self.engine.by_page if self.engine else {}
        specs = []
        for i, rects in sorted(hits.items()):
            if not (0 <= i < self.doc.page_count):
                continue
            ref = self.doc.pages[i]
            for r in rects:
                x0, y0, x1, y1 = tuple(r)
                specs.append(AnnotSpec("redact", ref.src, ref.index,
                                       rect=self._to_unrot_rect(i, x0 - 1, y0 - 1, x1 + 1, y1 + 1),
                                       color=(1.0, 0.0, 0.0), author=self.annot_author))
        if not specs:
            QMessageBox.information(self, APP_NAME, "検索結果がありません。先に Ctrl+F で検索してください")
            return
        self.doc.add_annots(specs, f"検索結果 {len(specs)} 件を墨消しの範囲に")
        self._after_annot(None)
        self.message.emit(f"{len(specs)} か所を墨消しの範囲にしました。「墨消しを実行」で本当に消えます", 6000)

    def apply_redactions(self):
        n = len(self.doc.pending_redactions())
        if not n:
            QMessageBox.information(self, APP_NAME, "墨消しの範囲がありません。墨消しツールで範囲を指定してください")
            return
        ans = QMessageBox.question(
            self, APP_NAME, f"{n} か所の範囲にある文字・画像・図形を消して黒く塗ります。\n"
            "保存すると元の内容は復元できません（保存前なら Ctrl+Z で戻せます）。実行しますか？")
        if ans != QMessageBox.StandardButton.Yes:
            return
        res = self._edit(self.doc.apply_redactions)
        if res:
            self._after_edit(None, self.view.current_page())
            self.message.emit(f"{res} ページで墨消しを実行しました", 5000)

    # ================================================================ 表示方法（ページ / 一覧 / 詳細）
    def set_view_mode(self, mode: str):
        idx = {"page": 0, "grid": 1, "details": 2}.get(mode, 0)
        mode = ("page", "grid", "details")[idx]
        if mode == self.view_mode:
            return
        self.view_mode = mode
        self.center.setCurrentIndex(idx)
        if mode == "grid":
            self.grid.list.setFocus()
            cur = self.thumbs.current_row()
            if cur is not None:
                self.grid.list.scrollTo(self.grid.model.index(cur, 0))
        elif mode == "details":
            self.details.setFocus()
        else:
            self.view.setFocus()
        self.viewModeChanged.emit(mode)

    def open_page(self, row: int):
        """一覧・詳細でダブルクリック: ページ表示に切り替えてそのページへ。"""
        self.set_view_mode("page")
        self.view.navigate_to(row)

    def _refresh_models(self):
        self.thumb_model.refresh()
        self.grid.model.refresh()
        self.details.model_.refresh()

    def _models_updated(self):
        self.thumb_model.updated.emit()
        self.grid.model.updated.emit()
        self.details.viewport().update()

    def _mirror(self, src):
        """サイドバー・一覧・詳細の選択をそろえる。"""
        if self._mirroring:
            return
        self._mirroring = True
        try:
            rows = src.selected_rows()
            cur = src.current_row()
            if cur not in rows:
                cur = rows[0] if rows else None
            for v in (self.thumbs, self.grid.list, self.details):
                if v is not src and v.selected_rows() != rows:
                    v.select_rows(rows, cur)
        finally:
            self._mirroring = False

    def drop_files(self, files: list[str], at: int, replace: int = -1):
        """エクスプローラーからのドロップ。PDF 1つをページの真ん中に落としたら差し替え。"""
        pdfs = [f for f in files if not is_image(f)]
        if replace >= 0 and len(files) == 1 and pdfs:
            path = pdfs[0]
            res = self._edit(lambda: ask_password(
                self, lambda pw: self.doc.replace_pages([replace], path, None, pw), path))
            if res:
                self._after_edit(res, res[0])
                self.message.emit(f"{replace + 1} ページを {os.path.basename(path)} と差し替えました"
                                  "（Ctrl+Z で元に戻せます）", 5000)
            return
        self.insert_files(files, at)

    def receive_pdf_data(self, data: bytes, at: int, replace: int = -1):
        """別に起動したこのアプリのウィンドウからドラッグされたページ。"""
        res = self._edit(lambda: self.doc.insert_pdf_bytes(data, at, replace if replace >= 0 else None))
        if not res:
            return
        self._after_edit(res, res[0])
        if replace >= 0:
            self.message.emit(f"{replace + 1} ページを別のウィンドウの {len(res)} ページと差し替えました"
                              "（Ctrl+Z で元に戻せます）", 5000)
        else:
            self.message.emit(f"{len(res)} ページを別のウィンドウから入れました（Ctrl+Z で元に戻せます）", 5000)

    def pages_moved_out(self, rows: list[int]):
        """別のウィンドウへ Shift+ドラッグで移動したページを、この文書から消す。"""
        rows = [r for r in rows if 0 <= r < self.doc.page_count]
        if not rows:
            return
        if len(rows) >= self.doc.page_count:
            self.message.emit("すべてのページになるため、元の文書からは消していません", 5000)
            return
        focus = self._edit(lambda: self.doc.delete(rows))
        if focus is not None:
            self._after_edit([focus], focus)
            self.message.emit(f"{len(rows)} ページを別のウィンドウへ移動しました（Ctrl+Z で元に戻せます）", 5000)
