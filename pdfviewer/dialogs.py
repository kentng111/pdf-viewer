"""ページ編集用の小さなダイアログ（結合・分割・範囲選択・差し替え・圧縮）。"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDoubleSpinBox, QPlainTextEdit, QTableWidget, QTableWidgetItem)
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox,
                               QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPushButton, QRadioButton, QSpinBox, QVBoxLayout)

from .document import PdfDocument
from .printing import parse_ranges


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color: palette(placeholder-text);")
    return lab


def _buttons(dlg: QDialog, ok_text: str = "OK") -> QDialogButtonBox:
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    box.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    return box


# ==================================================================== 結合
class FileList(QListWidget):
    """PDF を並べるリスト（エクスプローラーからのドロップ・ドラッグで並べ替え）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)

    def add_files(self, paths):
        for p in paths:
            if p.lower().endswith(".pdf"):
                it = self.addItem(os.path.basename(p)) or self.item(self.count() - 1)
                it.setData(Qt.ItemDataRole.UserRole, os.path.abspath(p))
                it.setToolTip(p)

    def paths(self) -> list[str]:
        return [self.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.count())]

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.add_files([u.toLocalFile() for u in e.mimeData().urls()])
            e.acceptProposedAction()
        else:
            super().dropEvent(e)


class MergeDialog(QDialog):
    def __init__(self, start_dir: str = "", initial: list[str] | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PDF を結合")
        self.resize(560, 460)
        self.start_dir = start_dir
        self.list = FileList()
        self.list.add_files(initial or [])
        b_add = QPushButton("ファイルを追加...")
        b_add.clicked.connect(self._add)
        b_rm = QPushButton("外す")
        b_rm.clicked.connect(lambda: [self.list.takeItem(self.list.row(i)) for i in self.list.selectedItems()])
        b_up = QPushButton("上へ")
        b_up.clicked.connect(lambda: self._move(-1))
        b_down = QPushButton("下へ")
        b_down.clicked.connect(lambda: self._move(1))
        side = QVBoxLayout()
        for b in (b_add, b_rm, None, b_up, b_down):
            side.addSpacing(10) if b is None else side.addWidget(b)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.list, 1)
        row.addLayout(side)
        self.bookmarks = QCheckBox("ファイル名でしおりを作る（各ファイルのしおりはその下に入れる）")
        self.bookmarks.setChecked(True)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("上から順につなげます。ドラッグで並べ替え、エクスプローラーからドロップで追加できます。"))
        lay.addLayout(row, 1)
        lay.addWidget(self.bookmarks)
        lay.addWidget(_hint("結合した結果は新しいタブ（未保存）で開きます。Ctrl+S で保存してください。"))
        self.box = _buttons(self, "結合")
        lay.addWidget(self.box)

    def _add(self):
        files, _ = QFileDialog.getOpenFileNames(self, "結合する PDF", self.start_dir, "PDF (*.pdf)")
        self.list.add_files(files)

    def _move(self, step):
        row = self.list.currentRow()
        new = row + step
        if row >= 0 and 0 <= new < self.list.count():
            it = self.list.takeItem(row)
            self.list.insertItem(new, it)
            self.list.setCurrentRow(new)

    def accept(self):
        if self.list.count() >= 1:
            super().accept()


# ==================================================================== 分割
class SplitDialog(QDialog):
    def __init__(self, doc: PdfDocument, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PDF を分割")
        self.resize(560, 520)
        self.doc = doc
        n = doc.page_count
        self.r_every = QRadioButton("ページ数ごと")
        self.every = QSpinBox()
        self.every.setRange(1, max(1, n))
        self.every.setValue(min(10, max(1, n // 2)))
        self.every.setSuffix(" ページずつ")
        self.r_each = QRadioButton("1ページずつ")
        self.r_toc = QRadioButton("しおり（いちばん上の階層）ごと")
        self.r_ranges = QRadioButton("範囲を指定（カンマで区切った範囲が1ファイル）")
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("例: 1-3, 4-10, 11-")
        self.g = QButtonGroup(self)
        for b in (self.r_every, self.r_each, self.r_toc, self.r_ranges):
            self.g.addButton(b)
        self.r_every.setChecked(True)
        self.r_toc.setEnabled(bool(self._toc_starts()))

        base = os.path.splitext(os.path.basename(doc.path or "無題.pdf"))[0]
        self.folder = QLineEdit(os.path.dirname(doc.path) if doc.path else os.path.expanduser("~"))
        b_folder = QPushButton("参照...")
        b_folder.clicked.connect(self._browse)
        self.pattern = QLineEdit(base + "_{番号}")
        self.preview = QListWidget()

        form = QFormLayout()
        row = QHBoxLayout()
        row.addWidget(self.r_every)
        row.addWidget(self.every)
        row.addStretch(1)
        form.addRow(row)
        form.addRow(self.r_each)
        form.addRow(self.r_toc)
        form.addRow(self.r_ranges)
        form.addRow(self.ranges)
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(b_folder)
        form.addRow("保存先フォルダ", row)
        form.addRow("ファイル名", self.pattern)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("ファイル名の {番号} は 1, 2, 3… に、{ページ} は「1-10」のようなページ範囲に置き換わります。"))
        lay.addWidget(QLabel("作られるファイル:"))
        lay.addWidget(self.preview, 1)
        lay.addWidget(_buttons(self, "分割"))
        for w in (self.r_every, self.r_each, self.r_toc, self.r_ranges):
            w.toggled.connect(self._update)
        self.every.valueChanged.connect(self._update)
        self.ranges.textEdited.connect(lambda _t: (self.r_ranges.setChecked(True), self._update()))
        self.pattern.textEdited.connect(self._update)
        self._update()

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "保存先フォルダ", self.folder.text())
        if d:
            self.folder.setText(d)
            self._update()

    def _toc_starts(self) -> list[int]:
        starts = set()
        for lvl, _t, src, pno, _to in self.doc.outline_entries():
            if lvl == 1:
                p = self.doc.find_page(src, pno)
                if p is not None:
                    starts.add(p)
        return sorted(starts)

    def groups(self) -> list[list[int]] | None:
        n = self.doc.page_count
        if self.r_each.isChecked():
            return [[i] for i in range(n)]
        if self.r_every.isChecked():
            k = self.every.value()
            return [list(range(i, min(n, i + k))) for i in range(0, n, k)]
        if self.r_toc.isChecked():
            starts = self._toc_starts()
            if not starts:
                return None
            if starts[0] != 0:
                starts.insert(0, 0)
            bounds = starts + [n]
            return [list(range(a, b)) for a, b in zip(bounds, bounds[1:]) if b > a]
        out = []
        for part in [p for p in self.ranges.text().replace("、", ",").split(",") if p.strip()]:
            pages = parse_ranges(part, n)
            if not pages:
                return None
            out.append(pages)
        return out or None

    def paths(self, groups) -> list[str]:
        out = []
        width = len(str(len(groups)))
        for k, g in enumerate(groups, 1):
            rng = f"{g[0] + 1}" if len(g) == 1 else f"{g[0] + 1}-{g[-1] + 1}"
            name = self.pattern.text().replace("{番号}", str(k).zfill(width)).replace("{ページ}", rng)
            name = "".join("_" if c in '\\/:*?"<>|' else c for c in name).strip() or f"part{k}"
            out.append(os.path.join(self.folder.text(), name + ".pdf"))
        return out

    def _update(self):
        self.preview.clear()
        g = self.groups()
        if not g:
            self.preview.addItem("（範囲の指定を確認してください）")
            return
        for path, pages in list(zip(self.paths(g), g))[:200]:
            self.preview.addItem(f"{os.path.basename(path)}    （{len(pages)} ページ）")
        if len(g) > 200:
            self.preview.addItem(f"…ほか {len(g) - 200} ファイル")

    def accept(self):
        if self.groups() and os.path.isdir(self.folder.text()):
            super().accept()


# ==================================================================== 範囲を指定して選択
class RangeSelectDialog(QDialog):
    def __init__(self, n: int, selected: list[int], parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページを選択")
        self.n = n
        self.edit = QLineEdit(self._to_text(selected))
        self.edit.setPlaceholderText("例: 1-5, 8, 10-")
        self.info = QLabel()
        btns = QHBoxLayout()
        for label, fn in (("すべて", lambda: range(n)), ("奇数ページ", lambda: range(0, n, 2)),
                          ("偶数ページ", lambda: range(1, n, 2)),
                          ("選択を反転", lambda: [i for i in range(n) if i not in set(self.pages() or [])])):
            b = QPushButton(label)
            b.clicked.connect(lambda _c=False, f=fn: self.edit.setText(self._to_text(list(f()))))
            btns.addWidget(b)
        self.edit.textChanged.connect(self._update)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"選択するページ（全 {n} ページ）"))
        lay.addWidget(self.edit)
        lay.addLayout(btns)
        lay.addWidget(self.info)
        lay.addWidget(_buttons(self, "選択"))
        self._update()

    @staticmethod
    def _to_text(pages: list[int]) -> str:
        pages = sorted(set(pages))
        parts, start = [], None
        for k, p in enumerate(pages):
            if start is None:
                start = p
            if k + 1 == len(pages) or pages[k + 1] != p + 1:
                parts.append(f"{start + 1}" if start == p else f"{start + 1}-{p + 1}")
                start = None
        return ", ".join(parts)

    def pages(self) -> list[int] | None:
        return parse_ranges(self.edit.text(), self.n)

    def _update(self):
        p = self.pages()
        self.info.setText("書き方が正しくありません（例: 1-5, 8, 10-）" if p is None else f"{len(p)} ページを選択します")

    def accept(self):
        if self.pages():
            super().accept()


# ==================================================================== 差し替え
class ReplaceDialog(QDialog):
    def __init__(self, rows: list[int], path: str, src_count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページを差し替え")
        self.src_count = src_count
        contiguous = rows == list(range(rows[0], rows[-1] + 1))
        sel = f"{rows[0] + 1}" if len(rows) == 1 else (f"{rows[0] + 1}〜{rows[-1] + 1}" if contiguous
                                                      else f"{len(rows)} ページ（飛び飛び）")
        self.edit = QLineEdit(f"1-{min(len(rows), src_count)}" if len(rows) > 1 else "1")
        self.info = QLabel()
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("差し替えるページ", QLabel(f"{sel}（{len(rows)} ページ）"))
        form.addRow("差し替えに使うファイル", QLabel(f"{os.path.basename(path)}（{src_count} ページ）"))
        form.addRow("使うページ", self.edit)
        lay.addLayout(form)
        lay.addWidget(_hint("連続したページを選んだ場合は、枚数が違っても差し替えられます。"
                            "飛び飛びに選んだ場合は同じ枚数を指定してください。Ctrl+Z で元に戻せます。"))
        lay.addWidget(self.info)
        lay.addWidget(_buttons(self, "差し替え"))
        self.edit.textChanged.connect(self._update)
        self._update()

    def pages(self) -> list[int] | None:
        return parse_ranges(self.edit.text(), self.src_count)

    def _update(self):
        p = self.pages()
        self.info.setText("書き方が正しくありません" if not p else f"{len(p)} ページを使います")

    def accept(self):
        if self.pages():
            super().accept()


# ==================================================================== 圧縮
COMPRESS_PRESETS = [("高画質（200dpi・画質85）", 200, 85), ("標準（150dpi・画質75）", 150, 75),
                    ("小さめ（110dpi・画質60）", 110, 60), ("最小（72dpi・画質45）", 72, 45)]


class CompressDialog(QDialog):
    def __init__(self, default_path: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("圧縮して保存")
        self.preset = QComboBox()
        for label, dpi, q in COMPRESS_PRESETS:
            self.preset.addItem(label, (dpi, q))
        self.preset.setCurrentIndex(1)
        self.path = QLineEdit(default_path)
        b = QPushButton("参照...")
        b.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        row.addWidget(b)
        form = QFormLayout()
        form.addRow("圧縮の強さ", self.preset)
        form.addRow("保存先", row)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("画像の解像度と画質を下げ、ファイルの構造を最適化します。"
                            "文字や図形（ベクター）はそのままです。開いているファイルは変更しません。"))
        lay.addWidget(_buttons(self, "保存"))
        self.setMinimumWidth(520)

    def _browse(self):
        p, _ = QFileDialog.getSaveFileName(self, "保存先", self.path.text(), "PDF (*.pdf)")
        if p:
            self.path.setText(p)

    def values(self) -> tuple[str, int, int]:
        dpi, q = self.preset.currentData()
        return self.path.text(), dpi, q


# ==================================================================== 白紙ページ
class BlankPageDialog(QDialog):
    def __init__(self, rows: list[int], parent=None):
        super().__init__(parent)
        self.setWindowTitle("白紙ページを挿入")
        self.after = QRadioButton(f"選んだページの後（{rows[-1] + 1} ページの後）")
        self.before = QRadioButton(f"選んだページの前（{rows[0] + 1} ページの前）")
        self.after.setChecked(True)
        self.g = QButtonGroup(self)
        self.g.addButton(self.after)
        self.g.addButton(self.before)
        self.count = QSpinBox()
        self.count.setRange(1, 100)
        self.size = QComboBox()
        self.size.addItem("隣のページと同じ大きさ", None)
        for name, (w, h) in (("A4 縦", (595, 842)), ("A4 横", (842, 595)), ("A3 縦", (842, 1191)),
                             ("B5 縦", (516, 729)), ("Letter 縦", (612, 792))):
            self.size.addItem(name, (w, h))
        form = QFormLayout()
        form.addRow("位置", self.after)
        form.addRow("", self.before)
        form.addRow("枚数", self.count)
        form.addRow("大きさ", self.size)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_buttons(self, "挿入"))
        self.rows = rows

    def values(self) -> tuple[int, int, tuple | None]:
        at = self.rows[-1] + 1 if self.after.isChecked() else self.rows[0]
        return at, self.count.value(), self.size.currentData()


# ==================================================================== 画像の挿入・画像から PDF
class ImageFitDialog(QDialog):
    def __init__(self, n: int, title: str = "画像をページとして挿入", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.a4 = QRadioButton("A4 の用紙に収める（横長の画像は横向きのページ）")
        self.orig = QRadioButton("画像の大きさのまま（解像度の情報がなければ 96dpi とみなす）")
        self.a4.setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.a4)
        g.addButton(self.orig)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"{n} 枚の画像を、1枚ずつ 1 ページにします。"))
        lay.addWidget(self.a4)
        lay.addWidget(self.orig)
        lay.addWidget(_buttons(self, "OK"))

    def fit(self) -> str:
        return "a4" if self.a4.isChecked() else "image"


# ==================================================================== 両面スキャンの並べ替え
class DuplexDialog(QDialog):
    def __init__(self, n: int, selected: list[int], parent=None):
        super().__init__(parent)
        self.setWindowTitle("両面スキャンの並べ替え")
        self.r_all = QRadioButton(f"すべてのページ（{n} ページ）")
        self.r_sel = QRadioButton(f"選んだページ（{len(selected)} ページ）")
        self.r_sel.setEnabled(len(selected) >= 2)
        (self.r_sel if len(selected) >= 2 else self.r_all).setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.r_all)
        g.addButton(self.r_sel)
        self.reverse = QCheckBox("裏面は最後のページから逆の順に入っている（束を裏返してスキャンした場合）")
        self.reverse.setChecked(True)
        self.example = QLabel()
        self.example.setStyleSheet("color: palette(placeholder-text);")
        self.reverse.toggled.connect(self._update)
        lay = QVBoxLayout(self)
        lay.addWidget(_hint("片面スキャナーで表面の束 → 裏面の束の順に読み込んだ PDF を、"
                            "1, 2, 3 … のページ順に直します（前半が表面、後半が裏面）。"))
        lay.addWidget(self.r_all)
        lay.addWidget(self.r_sel)
        lay.addWidget(self.reverse)
        lay.addWidget(self.example)
        lay.addWidget(_buttons(self, "並べ替え"))
        self._update()

    def _update(self, *_a):
        if self.reverse.isChecked():
            self.example.setText("例: 今の並び 表1 表3 表5 裏6 裏4 裏2 → 1 2 3 4 5 6")
        else:
            self.example.setText("例: 今の並び 表1 表3 表5 裏2 裏4 裏6 → 1 2 3 4 5 6")

    def use_selection(self) -> bool:
        return self.r_sel.isChecked()


# ==================================================================== 共通: 対象ページの選択・保存先フォルダ
def _scope_widgets(dlg, n: int, current: int, selected: list[int]):
    """「すべて / 今のページ / 選んだページ / 指定」のラジオボタン一式を作る。"""
    dlg.r_all = QRadioButton(f"すべて（{n} ページ）")
    dlg.r_cur = QRadioButton(f"今のページ（{current + 1}）")
    dlg.r_sel = QRadioButton(f"サムネイルで選んだページ（{len(selected)} ページ）")
    dlg.r_sel.setEnabled(len(selected) > 1)
    dlg.r_rng = QRadioButton("ページ指定")
    dlg.rng = QLineEdit()
    dlg.rng.setPlaceholderText("例: 1-5, 8")
    dlg.rng.textEdited.connect(lambda _t: dlg.r_rng.setChecked(True))
    g = QButtonGroup(dlg)
    for b in (dlg.r_all, dlg.r_cur, dlg.r_sel, dlg.r_rng):
        g.addButton(b)
    (dlg.r_sel if len(selected) > 1 else dlg.r_all).setChecked(True)
    dlg._scope = (n, current, sorted(selected))
    box = QVBoxLayout()
    box.addWidget(dlg.r_all)
    box.addWidget(dlg.r_cur)
    box.addWidget(dlg.r_sel)
    row = QHBoxLayout()
    row.addWidget(dlg.r_rng)
    row.addWidget(dlg.rng, 1)
    box.addLayout(row)
    return box


def _scope_pages(dlg) -> list[int] | None:
    n, current, selected = dlg._scope
    if dlg.r_cur.isChecked():
        return [current]
    if dlg.r_sel.isChecked():
        return selected
    if dlg.r_rng.isChecked():
        return parse_ranges(dlg.rng.text(), n)
    return list(range(n))


def _folder_row(dlg, start: str):
    dlg.folder = QLineEdit(start)
    b = QPushButton("参照...")

    def browse():
        d = QFileDialog.getExistingDirectory(dlg, "保存先フォルダ", dlg.folder.text())
        if d:
            dlg.folder.setText(d)

    b.clicked.connect(browse)
    row = QHBoxLayout()
    row.addWidget(dlg.folder, 1)
    row.addWidget(b)
    return row


def _safe_name(name: str, fallback: str) -> str:
    bad = set('\\/:*?"<>|')
    return "".join("_" if c in bad else c for c in name).strip() or fallback


# ==================================================================== ページを画像で書き出し
class ExportImagesDialog(QDialog):
    def __init__(self, n: int, current: int, selected: list[int], start_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページを画像で書き出し")
        self.setMinimumWidth(520)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.fmt = QComboBox()
        self.fmt.addItem("PNG（劣化なし）", "png")
        self.fmt.addItem("JPEG（ファイルが小さい）", "jpg")
        form.addRow("形式", self.fmt)
        self.dpi = QComboBox()
        for d, label in ((72, "72 dpi（画面・小さめ）"), (96, "96 dpi"), (150, "150 dpi（標準）"),
                         (200, "200 dpi"), (300, "300 dpi（印刷向け）"), (600, "600 dpi（高精細）")):
            self.dpi.addItem(label, d)
        self.dpi.setCurrentIndex(2)
        form.addRow("解像度", self.dpi)
        self.quality = QSpinBox()
        self.quality.setRange(10, 100)
        self.quality.setValue(90)
        self.quality.setSuffix(" %")
        form.addRow("JPEG の画質", self.quality)
        form.addRow("保存先フォルダ", _folder_row(self, start_dir))
        self.pattern = QLineEdit("{名前}_p{ページ}")
        form.addRow("ファイル名", self.pattern)
        self.fmt.currentIndexChanged.connect(lambda _i: self.quality.setEnabled(self.fmt.currentData() == "jpg"))
        self.quality.setEnabled(False)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("ファイル名の {名前} は PDF のファイル名、{ページ} はページ番号に置き換わります。"
                            "注釈は表示中なら一緒に書き出されます。"))
        lay.addWidget(_buttons(self, "書き出し"))

    def pages(self):
        return _scope_pages(self)

    def accept(self):
        if self.pages() and os.path.isdir(self.folder.text()):
            super().accept()


# ==================================================================== 埋め込み画像の一括抽出
class ExtractImagesDialog(QDialog):
    def __init__(self, n: int, current: int, selected: list[int], start_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("埋め込み画像を取り出し")
        self.setMinimumWidth(500)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.min_px = QSpinBox()
        self.min_px.setRange(1, 2000)
        self.min_px.setValue(32)
        self.min_px.setSuffix(" px 未満は除く")
        form.addRow("小さい画像", self.min_px)
        form.addRow("保存先フォルダ", _folder_row(self, start_dir))
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("PDF の中の写真やイラストを、元の形式（JPEG・PNG など）のまま取り出します。"
                            "同じ画像が複数のページにあっても1回だけ保存します。"))
        lay.addWidget(_buttons(self, "取り出し"))

    def pages(self):
        return _scope_pages(self)

    def accept(self):
        if self.pages() and os.path.isdir(self.folder.text()):
            super().accept()


# ==================================================================== 添付ファイル
class AttachmentsDialog(QDialog):
    def __init__(self, doc: PdfDocument, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QHeaderView, QTreeWidget, QTreeWidgetItem
        self.setWindowTitle("添付ファイル")
        self.resize(620, 360)
        self.doc = doc
        self.items = doc.attachments()
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["ファイル名", "大きさ", "場所", "説明"])
        self.tree.setRootIsDecorated(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for k, it in enumerate(self.items):
            size = f"{it['size'] / 1024:.1f} KB" if it["size"] >= 1024 else f"{it['size']} バイト"
            where = "文書に添付" if it["kind"] == "doc" else f"{it['page'] + 1} ページの注釈"
            row = QTreeWidgetItem([it["filename"], size, where, it["desc"]])
            row.setData(0, Qt.ItemDataRole.UserRole, k)
            self.tree.addTopLevelItem(row)
        if self.items:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.tree.itemDoubleClicked.connect(lambda *_a: self.save_selected())
        b_save = QPushButton("選んだファイルを保存...")
        b_save.clicked.connect(self.save_selected)
        b_all = QPushButton("すべてフォルダに保存...")
        b_all.clicked.connect(lambda: self.save_all())
        self.info = QLabel("添付ファイルはありません" if not self.items else f"{len(self.items)} 個の添付ファイル")
        row = QHBoxLayout()
        row.addWidget(self.info, 1)
        row.addWidget(b_save)
        row.addWidget(b_all)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(self.tree, 1)
        lay.addLayout(row)
        lay.addWidget(_hint("添付ファイルは保存してから開いてください（プログラムが含まれている場合があるため、"
                            "このアプリからは直接開きません）。"))
        lay.addWidget(box)
        b_save.setEnabled(bool(self.items))
        b_all.setEnabled(bool(self.items))

    def _write(self, item, path):
        with open(path, "wb") as f:
            f.write(self.doc.attachment_data(item))

    def save_selected(self):
        cur = self.tree.currentItem()
        if cur is None:
            return
        item = self.items[cur.data(0, Qt.ItemDataRole.UserRole)]
        start = os.path.join(os.path.dirname(self.doc.path or ""), item["filename"])
        path, _ = QFileDialog.getSaveFileName(self, "添付ファイルを保存", start)
        if path:
            self._write(item, path)
            self.info.setText(f"保存しました: {os.path.basename(path)}")

    def save_all(self, folder: str | None = None) -> list[str]:
        folder = folder or QFileDialog.getExistingDirectory(self, "保存先フォルダ", os.path.dirname(self.doc.path or ""))
        if not folder:
            return []
        out = []
        for it in self.items:
            path = os.path.join(folder, _safe_name(it["filename"], "attachment"))
            stem, ext = os.path.splitext(path)
            k = 2
            while os.path.exists(path):          # 同じ名前は (2), (3) … を付ける
                path = f"{stem} ({k}){ext}"
                k += 1
            self._write(it, path)
            out.append(path)
        self.info.setText(f"{len(out)} 個を保存しました: {folder}")
        return out


# ==================================================================== パスワード・制限
class PasswordDialog(QDialog):
    """保存時に付けるパスワードと許可する操作を決める。"""

    def __init__(self, user_pw: str = "", parent=None):
        super().__init__(parent)
        import pymupdf as fitz
        self.setWindowTitle("パスワード・制限を設定")
        self.setMinimumWidth(480)
        self.user = QLineEdit(user_pw)
        self.user.setEchoMode(QLineEdit.EchoMode.Password)
        self.user.setPlaceholderText("空なら、開くときのパスワードなし")
        self.user2 = QLineEdit(user_pw)
        self.user2.setEchoMode(QLineEdit.EchoMode.Password)
        self.owner = QLineEdit()
        self.owner.setEchoMode(QLineEdit.EchoMode.Password)
        self.owner.setPlaceholderText("制限を変えるときのパスワード（空なら推測できないものを自動で設定）")
        self.perms = []
        perm_box = QVBoxLayout()
        for bit, label in ((fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ, "印刷"),
                           (fitz.PDF_PERM_COPY, "文字や画像のコピー"),
                           (fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_ASSEMBLE, "ページの変更・並べ替え"),
                           (fitz.PDF_PERM_ANNOTATE, "注釈の追加"),
                           (fitz.PDF_PERM_FORM, "フォーム入力")):
            cb = QCheckBox(label)
            cb.setChecked(True)
            self.perms.append((bit, cb))
            perm_box.addWidget(cb)
        self.info = QLabel()
        self.info.setStyleSheet("color: palette(placeholder-text);")
        form = QFormLayout()
        form.addRow("開くときのパスワード", self.user)
        form.addRow("（確認）", self.user2)
        form.addRow("権限パスワード", self.owner)
        form.addRow("許可する操作", perm_box)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("AES-256 で暗号化します。パスワードを忘れると開けなくなるので注意してください。"
                            "操作の制限は対応したソフトだけが守る取り決めで、完全な保護ではありません。"))
        lay.addWidget(self.info)
        lay.addWidget(_buttons(self, "OK"))

    def values(self) -> dict:
        import secrets
        perm = 0
        for bit, cb in self.perms:
            if cb.isChecked():
                perm |= bit
        # 権限パスワードを開くパスワードと同じにすると、開いた人が制限を無視できてしまうので、
        # 空のときは推測できない値を自動で付ける（このアプリの「外して保存」では外せる）
        owner = self.owner.text() or secrets.token_hex(16)
        return {"user_pw": self.user.text(), "owner_pw": owner, "permissions": perm}

    def accept(self):
        if self.user.text() != self.user2.text():
            self.info.setText("確認のパスワードが一致しません")
            return
        if not self.user.text() and all(cb.isChecked() for _b, cb in self.perms):
            self.info.setText("開くときのパスワードを入れるか、禁止する操作を選んでください")
            return
        super().accept()


# ==================================================================== プレゼンテーションの設定
class PresentSettingsDialog(QDialog):
    def __init__(self, settings, screens: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle("プレゼンテーションの設定")
        self.setMinimumWidth(500)
        self.settings = settings
        self.screen_box = QComboBox()
        self.screen_box.addItem("自動（ほかの画面があればそちら、なければこの画面）", "auto")
        for k, sc in enumerate(screens):
            g = sc.geometry()
            self.screen_box.addItem(f"画面 {k + 1}: {sc.name()}（{g.width()}×{g.height()}）", sc.name())
        self.screen_box.setCurrentIndex(max(0, self.screen_box.findData(settings.get("present_screen"))))
        self.presenter = QCheckBox("発表者ビューを手元の画面に出す（2画面のとき）")
        self.presenter.setChecked(bool(settings.get("presenter_view")))
        self.timer = QCheckBox("経過時間を発表画面の右上に出す（T キーで切り替え）")
        self.timer.setChecked(bool(settings.get("present_timer")))
        self.auto = QSpinBox()
        self.auto.setRange(0, 3600)
        self.auto.setSuffix(" 秒ごと（0 で自動送りしない）")
        self.auto.setValue(int(settings.get("present_auto_sec")))
        self.loop = QCheckBox("最後まで行ったら最初に戻る（展示・ループ再生向け）")
        self.loop.setChecked(bool(settings.get("present_loop")))
        self.laser = QComboBox()
        for name, hexv in (("赤", "#ff2020"), ("緑", "#20d040"), ("青", "#3070ff"), ("黄", "#ffd000")):
            self.laser.addItem(name, hexv)
        self.laser.setCurrentIndex(max(0, self.laser.findData(settings.get("laser_color"))))
        form = QFormLayout()
        form.addRow("表示する画面", self.screen_box)
        form.addRow("", self.presenter)
        form.addRow("", self.timer)
        form.addRow("自動送り", self.auto)
        form.addRow("", self.loop)
        form.addRow("レーザーポインターの色", self.laser)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("発表中のキー: L レーザーポインター / D ペン / E 書き込みを消す / T タイマー / "
                            "R タイマーを 0 に / A 自動送りの一時停止 / H 操作の一覧 / Esc 終了"))
        lay.addWidget(_buttons(self, "OK"))

    def apply(self):
        s = self.settings
        s.set("present_screen", self.screen_box.currentData())
        s.set("presenter_view", self.presenter.isChecked())
        s.set("present_timer", self.timer.isChecked())
        s.set("present_auto_sec", self.auto.value())
        s.set("present_loop", self.loop.isChecked())
        s.set("laser_color", self.laser.currentData())
        s.save()


# ==================================================================== 第11段階: ページの加工
MM = 72 / 25.4
PAPERS = [("A4", (595.0, 842.0)), ("A3", (842.0, 1191.0)), ("A5", (420.0, 595.0)), ("B4 (JIS)", (729.0, 1032.0)),
          ("B5 (JIS)", (516.0, 729.0)), ("Letter", (612.0, 792.0)), ("Legal", (612.0, 1008.0))]


def _mm_spin(value: float, maximum: float = 300) -> "QDoubleSpinBox":
    from PySide6.QtWidgets import QDoubleSpinBox
    sp = QDoubleSpinBox()
    sp.setRange(0, maximum)
    sp.setDecimals(1)
    sp.setSuffix(" mm")
    sp.setValue(value)
    return sp


def _paper_combo() -> QComboBox:
    box = QComboBox()
    for name, size in PAPERS:
        box.addItem(name, size)
    return box


def _orient_combo() -> QComboBox:
    box = QComboBox()
    for k, v in (("auto", "ページに合わせる（横長は横向き）"), ("portrait", "縦"), ("landscape", "横")):
        box.addItem(v, k)
    return box


class CropDialog(QDialog):
    def __init__(self, n: int, current: int, selected: list[int], detected: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("トリミング（余白の切り取り）")
        self.setMinimumWidth(500)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.r_auto = QRadioButton("白い余白を自動で切り取る")
        self.r_manual = QRadioButton("切り取る幅を指定する")
        self.r_auto.setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.r_auto)
        g.addButton(self.r_manual)
        self.pad = _mm_spin(2.0, 50)
        row = QHBoxLayout()
        row.addWidget(self.r_auto)
        row.addWidget(QLabel("中身の周りに残す余白"))
        row.addWidget(self.pad)
        row.addStretch(1)
        form.addRow("方法", row)
        self.top, self.bottom, self.left, self.right = (_mm_spin(10.0) for _ in range(4))
        grid = QHBoxLayout()
        for label, sp in (("上", self.top), ("下", self.bottom), ("左", self.left), ("右", self.right)):
            grid.addWidget(QLabel(label))
            grid.addWidget(sp)
            sp.valueChanged.connect(lambda _v: self.r_manual.setChecked(True))
        form.addRow(self.r_manual)
        form.addRow("", grid)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        if detected:
            lay.addWidget(_hint(detected))
        lay.addWidget(_hint("ページの見える範囲（トリミング枠）を変えます。中身は消えないので、Ctrl+Z で元に戻せます。"))
        lay.addWidget(_buttons(self, "トリミング"))

    def pages(self):
        return _scope_pages(self)

    def margins_pt(self) -> tuple:
        return tuple(sp.value() * MM for sp in (self.top, self.bottom, self.left, self.right))

    def accept(self):
        if self.pages():
            super().accept()


class ResizeDialog(QDialog):
    def __init__(self, n: int, current: int, selected: list[int], parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページの大きさを変更")
        self.setMinimumWidth(480)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.paper = _paper_combo()
        form.addRow("用紙", self.paper)
        self.orient = _orient_combo()
        form.addRow("向き", self.orient)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("中身は縦横比を保ったまま拡大・縮小して、用紙の中央に置きます。"
                            "注釈はページに焼き込まれます（Ctrl+Z で元に戻せます）。"))
        lay.addWidget(_buttons(self, "変更"))

    def pages(self):
        return _scope_pages(self)

    def accept(self):
        if self.pages():
            super().accept()


class NupDialog(QDialog):
    def __init__(self, n_pages: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("N アップで新しい PDF を作成")
        self.setMinimumWidth(460)
        self.n = QComboBox()
        for k in (2, 4, 6, 8, 9, 16):
            self.n.addItem(f"{k} ページ", k)
        self.n.setCurrentIndex(0)
        self.paper = _paper_combo()
        self.orient = _orient_combo()
        self.orient.setItemText(0, "自動（ページが大きく入る向き）")
        self.order = QComboBox()
        for k, v in (("lr", "左から右、上から下"), ("tb", "上から下、左から右"), ("rl", "右から左（右綴じ）")):
            self.order.addItem(v, k)
        self.border = QCheckBox("ページの周りに枠線を引く")
        self.gap = _mm_spin(3.0, 30)
        self.info = QLabel()
        self.n.currentIndexChanged.connect(self._update)
        form = QFormLayout()
        form.addRow("1枚に", self.n)
        form.addRow("用紙", self.paper)
        form.addRow("向き", self.orient)
        form.addRow("並べる順", self.order)
        form.addRow("間隔", self.gap)
        form.addRow("", self.border)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.info)
        lay.addWidget(_hint("結果は新しいタブ（未保存）で開きます。開いている文書は変わりません。"))
        lay.addWidget(_buttons(self, "作成"))
        self.n_pages = n_pages
        self._update()

    def _update(self, *_a):
        k = self.n.currentData()
        self.info.setText(f"{self.n_pages} ページ → {(self.n_pages + k - 1) // k} 枚")


class PageNumberDialog(QDialog):
    TEMPLATES = ["{n}", "- {n} -", "{n} / {total}", "{n} ページ", "Page {n}", "{file}", "{date}"]

    def __init__(self, n: int, current: int, selected: list[int], parent=None):
        super().__init__(parent)
        self.setWindowTitle("ページ番号・ヘッダー / フッター")
        self.setMinimumWidth(520)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.template = QComboBox()
        self.template.setEditable(True)
        self.template.addItems(self.TEMPLATES)
        self.template.setCurrentIndex(1)
        form.addRow("入れる文字", self.template)
        self.pos = {}
        grid = QVBoxLayout()
        g = QButtonGroup(self)
        for row_keys, label in ((("tl", "tc", "tr"), "上（ヘッダー）"), (("bl", "bc", "br"), "下（フッター）")):
            row = QHBoxLayout()
            row.addWidget(QLabel(label))
            for key, name in zip(row_keys, ("左", "中央", "右")):
                rb = QRadioButton(name)
                g.addButton(rb)
                self.pos[key] = rb
                row.addWidget(rb)
            row.addStretch(1)
            grid.addLayout(row)
        self.pos["bc"].setChecked(True)
        form.addRow("位置", grid)
        self.start = QSpinBox()
        self.start.setRange(0, 99999)
        self.start.setValue(1)
        form.addRow("最初の番号", self.start)
        self.size = QSpinBox()
        self.size.setRange(5, 72)
        self.size.setValue(10)
        self.size.setSuffix(" pt")
        form.addRow("文字の大きさ", self.size)
        self.margin = _mm_spin(10.0, 80)
        form.addRow("端からの距離", self.margin)
        self.color = QComboBox()
        for name, rgb in (("黒", (0, 0, 0)), ("灰色", (0.45, 0.45, 0.45)), ("青", (0.1, 0.3, 0.8)), ("赤", (0.8, 0.1, 0.1))):
            self.color.addItem(name, rgb)
        form.addRow("色", self.color)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(_hint("{n} はページ番号、{total} は最後の番号、{file} はファイル名、{date} は今日の日付に"
                            "置き換わります。ヘッダーとフッターの両方を入れるときは2回に分けて実行してください。"))
        lay.addWidget(_buttons(self, "追加"))

    def pages(self):
        return _scope_pages(self)

    def position(self) -> str:
        return next(k for k, rb in self.pos.items() if rb.isChecked())

    def accept(self):
        if self.pages() and self.template.currentText().strip():
            super().accept()


class WatermarkDialog(QDialog):
    def __init__(self, n: int, current: int, selected: list[int], parent=None):
        super().__init__(parent)
        from . import stamps
        self._stamps = stamps
        self.setWindowTitle("透かし")
        self.setMinimumWidth(560)
        form = QFormLayout()
        form.addRow("ページ", _scope_widgets(self, n, current, selected))
        self.r_text = QRadioButton("文字")
        self.r_image = QRadioButton("画像")
        self.r_text.setChecked(True)
        g = QButtonGroup(self)
        g.addButton(self.r_text)
        g.addButton(self.r_image)
        row = QHBoxLayout()
        row.addWidget(self.r_text)
        row.addWidget(self.r_image)
        row.addStretch(1)
        form.addRow("種類", row)
        self.text = QLineEdit("社外秘")
        form.addRow("文字", self.text)
        self.color = QComboBox()
        for name, hexv in (("灰色", "#808080"), ("赤", "#d02020"), ("青", "#2050c0"), ("黒", "#000000")):
            self.color.addItem(name, hexv)
        form.addRow("文字の色", self.color)
        self.angle = QSpinBox()
        self.angle.setRange(-90, 90)
        self.angle.setValue(-45)
        self.angle.setSuffix(" 度")
        form.addRow("角度", self.angle)
        self.image_path = QLineEdit()
        b = QPushButton("参照...")
        b.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.image_path, 1)
        row.addWidget(b)
        form.addRow("画像ファイル", row)
        self.opacity = QSpinBox()
        self.opacity.setRange(3, 100)
        self.opacity.setValue(25)
        self.opacity.setSuffix(" %")
        form.addRow("濃さ", self.opacity)
        self.size = QSpinBox()
        self.size.setRange(10, 100)
        self.size.setValue(70)
        self.size.setSuffix(" %（ページの幅に対して）")
        form.addRow("大きさ", self.size)
        self.position = QComboBox()
        for k, v in (("center", "中央"), ("top", "上"), ("bottom", "下")):
            self.position.addItem(v, k)
        form.addRow("位置", self.position)
        self.behind = QCheckBox("ページの中身の後ろに置く（文字の上に重ならない）")
        form.addRow("", self.behind)
        self.preview = QLabel()
        self.preview.setFixedHeight(140)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setStyleSheet("background: white; border: 1px solid #bbb;")
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(self.preview)
        self.info = QLabel()
        lay.addWidget(self.info)
        lay.addWidget(_buttons(self, "追加"))
        for w in (self.text,):
            w.textChanged.connect(self._update)
        for w in (self.color, self.position):
            w.currentIndexChanged.connect(self._update)
        for w in (self.angle, self.opacity):
            w.valueChanged.connect(self._update)
        for w in (self.r_text, self.r_image):
            w.toggled.connect(self._update)
        self.image_path.textChanged.connect(lambda _t: (self.r_image.setChecked(True), self._update()))
        self._update()

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "透かしにする画像", "", "画像 (*.png *.jpg *.jpeg *.bmp *.gif)")
        if p:
            self.image_path.setText(p)

    def watermark(self):
        """(PNG, 縦横比) または None"""
        op = self.opacity.value() / 100
        if self.r_image.isChecked():
            return self._stamps.watermark_image(self.image_path.text(), op) if self.image_path.text() else None
        if not self.text.text().strip():
            return None
        return self._stamps.watermark_text(self.text.text(), self.color.currentData(), op, self.angle.value())

    def _update(self, *_a):
        from PySide6.QtGui import QPixmap
        wm = self.watermark()
        if not wm:
            self.preview.setPixmap(QPixmap())
            self.info.setText("文字を入れるか、画像を選んでください")
            return
        self.info.setText("")
        pm = QPixmap()
        pm.loadFromData(wm[0])
        self.preview.setPixmap(pm.scaled(400, 130, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))

    def pages(self):
        return _scope_pages(self)

    def accept(self):
        if self.pages() and self.watermark():
            super().accept()


# ==================================================================== 第12段階: 内容の編集
TEXT_COLORS = [("黒", (0.0, 0.0, 0.0)), ("赤", (0.85, 0.0, 0.0)), ("青", (0.0, 0.2, 0.8)),
               ("緑", (0.0, 0.5, 0.1)), ("灰色", (0.45, 0.45, 0.45)), ("白", (1.0, 1.0, 1.0))]


class PutTextDialog(QDialog):
    """ページに直接書き込む文字（注釈ではなくページの中身になる）。"""

    def __init__(self, parent=None, size: float = 12.0):
        super().__init__(parent)
        self.setWindowTitle("文字を書き込む")
        self.text = QPlainTextEdit()
        self.text.setMinimumSize(360, 110)
        self.size = QDoubleSpinBox()
        self.size.setRange(4, 200)
        self.size.setValue(size)
        self.size.setSuffix(" pt")
        self.color = QComboBox()
        for name, c in TEXT_COLORS:
            self.color.addItem(name, c)
        form = QFormLayout()
        form.addRow("大きさ:", self.size)
        form.addRow("色:", self.color)
        lay = QVBoxLayout(self)
        lay.addWidget(self.text)
        lay.addLayout(form)
        lay.addWidget(_hint("ページの中身として書き込みます（注釈と違って選択・移動はできません。Ctrl+Z で元に戻せます）。"))
        lay.addWidget(_buttons(self, "書き込む"))


class LinkDialog(QDialog):
    """リンクの追加・変更。delete_button=True で「削除」ボタンを出す（押すと result が "delete"）。"""

    def __init__(self, page_count: int, parent=None, target=None, delete_button: bool = False):
        super().__init__(parent)
        self.setWindowTitle("リンク")
        self.result_action = "ok"
        self.r_page = QRadioButton("文書内のページへ移動:")
        self.r_uri = QRadioButton("Web ページ / メール (URL):")
        g = QButtonGroup(self)
        g.addButton(self.r_page)
        g.addButton(self.r_uri)
        self.page = QSpinBox()
        self.page.setRange(1, max(1, page_count))
        self.uri = QLineEdit()
        self.uri.setPlaceholderText("https://...")
        if target and target[0] == "uri":
            self.r_uri.setChecked(True)
            self.uri.setText(target[1])
        else:
            self.r_page.setChecked(True)
            if target:
                self.page.setValue(target[1] + 1)
        self.uri.textEdited.connect(lambda _t: self.r_uri.setChecked(True))
        self.page.valueChanged.connect(lambda _v: self.r_page.setChecked(True))
        form = QFormLayout()
        form.addRow(self.r_page, self.page)
        form.addRow(self.r_uri, self.uri)
        lay = QVBoxLayout(self)
        lay.addLayout(form)
        box = _buttons(self)
        if delete_button:
            b = box.addButton("リンクを削除", QDialogButtonBox.ButtonRole.DestructiveRole)
            b.clicked.connect(self._delete)
        lay.addWidget(box)

    def _delete(self):
        self.result_action = "delete"
        self.accept()

    def target(self):
        if self.r_uri.isChecked():
            u = self.uri.text().strip()
            if not u:
                return None
            if "://" not in u and not u.lower().startswith("mailto:"):
                u = ("mailto:" + u) if "@" in u and "/" not in u else ("https://" + u)
            return ("uri", u)
        return ("page", self.page.value() - 1)


class FavoritesDialog(QDialog):
    """お気に入りの位置の管理（名前の変更・削除・並べ替え）。items: [{"name", "page", "frac"}]"""

    def __init__(self, items: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("お気に入りの位置")
        self.resize(460, 320)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["名前", "ページ"])
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setSectionResizeMode(0, self.table.horizontalHeader().ResizeMode.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._items = [dict(x) for x in items]
        self._fill()
        up, down, rm = QPushButton("上へ"), QPushButton("下へ"), QPushButton("削除")
        up.clicked.connect(lambda: self._move(-1))
        down.clicked.connect(lambda: self._move(1))
        rm.clicked.connect(self._remove)
        side = QVBoxLayout()
        for b in (up, down, rm):
            side.addWidget(b)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.table, 1)
        row.addLayout(side)
        lay = QVBoxLayout(self)
        lay.addLayout(row)
        lay.addWidget(_hint("名前はセルをダブルクリックして変更できます。"))
        lay.addWidget(_buttons(self))

    def _fill(self):
        self.table.setRowCount(len(self._items))
        for r, it in enumerate(self._items):
            self.table.setItem(r, 0, QTableWidgetItem(it["name"]))
            pg = QTableWidgetItem(str(it["page"] + 1))
            pg.setFlags(pg.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(r, 1, pg)

    def _sync(self):
        for r, it in enumerate(self._items):
            item = self.table.item(r, 0)
            if item is not None and item.text().strip():
                it["name"] = item.text().strip()

    def _move(self, d):
        self._sync()
        r = self.table.currentRow()
        if 0 <= r < len(self._items) and 0 <= r + d < len(self._items):
            self._items[r], self._items[r + d] = self._items[r + d], self._items[r]
            self._fill()
            self.table.selectRow(r + d)

    def _remove(self):
        self._sync()
        r = self.table.currentRow()
        if 0 <= r < len(self._items):
            del self._items[r]
            self._fill()

    def items(self) -> list[dict]:
        self._sync()
        return self._items
