"""印刷ダイアログ（設定とプレビュー）。"""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPageLayout, QPageSize, QPainter, QPen
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrinterInfo
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox,
                               QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QProgressDialog, QPushButton, QRadioButton,
                               QSpinBox, QToolButton, QVBoxLayout, QWidget)

import base64

from . import APP_NAME, printer_driver
from .document import PdfDocument
from .printing import (SCALING, PrintOptions, draw_sheet, layout_sheets,
                       parse_ranges, render_to_printer)
from .theme import icon

class PreviewWidget(QWidget):
    """用紙1枚ぶんのプレビュー。点線は印刷できる範囲。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(QSize(360, 420))
        self.doc = None
        self.sheet = None
        self.paper = QRectF(0, 0, 595, 842)   # pt
        self.area = QRectF(18, 18, 559, 806)  # pt（用紙内の位置）
        self.grayscale = False
        self._cache: OrderedDict = OrderedDict()

    def set_sheet(self, doc, sheet, paper: QRectF, area: QRectF, grayscale: bool):
        self.doc, self.sheet, self.paper, self.area, self.grayscale = doc, sheet, paper, area, grayscale
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), self.palette().window())
        pw, ph = self.paper.width(), self.paper.height()
        s = min((self.width() - 30) / pw, (self.height() - 30) / ph)
        ox = (self.width() - pw * s) / 2
        oy = (self.height() - ph * s) / 2
        paper = QRectF(ox, oy, pw * s, ph * s)
        p.fillRect(paper.translated(3, 3), QColor(0, 0, 0, 60))
        p.fillRect(paper, QColor(255, 255, 255))
        area = QRectF(ox + self.area.x() * s, oy + self.area.y() * s, self.area.width() * s, self.area.height() * s)
        if self.doc is not None and self.sheet:
            # 画面上の大きさに合った解像度で描く（1pt = s 論理px）
            dpi = max(30.0, 72 * s * self.devicePixelRatioF())
            draw_sheet(p, self.doc, self.sheet, area.topLeft(), s, dpi, self.grayscale, self._cache)
            while len(self._cache) > 24:
                self._cache.popitem(last=False)
        p.setPen(QPen(QColor(150, 160, 175), 1, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(area)
        p.end()


class PrintDialog(QDialog):
    def __init__(self, doc: PdfDocument, current: int, selected: list[int], settings, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("印刷")
        self.resize(980, 680)
        self.doc, self.current, self.selected, self.settings, self.title = doc, current, sorted(selected), settings, title
        self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self.printer.setDocName(title)
        saved = dict(settings.get("print_opts") or {})
        self._devmodes: dict[str, bytes] = {}   # プリンター名 -> ドライバーの詳細設定
        for k, v in (settings.get("print_devmodes") or {}).items():
            try:
                self._devmodes[k] = base64.b64decode(v)
            except (ValueError, TypeError):
                pass
        self._sheet_index = 0
        self._sheets = []

        # ---- プリンター
        g_pr = QGroupBox("プリンター")
        f_pr = QFormLayout(g_pr)
        self.printer_box = QComboBox()
        names = QPrinterInfo.availablePrinterNames()
        default = QPrinterInfo.defaultPrinterName()
        self.printer_box.addItems(names or ["（プリンターがありません）"])
        last = saved.get("printer")
        pick = last if last in names else default
        if pick in names:
            self.printer_box.setCurrentText(pick)
        self.printer_box.currentTextChanged.connect(self._on_printer)
        b_adv = QPushButton("詳細設定...")
        b_adv.setToolTip("プリンター（ドライバー）自身の設定画面を開く（印刷品質・用紙トレイなど）")
        b_adv.clicked.connect(self._advanced)
        row = QHBoxLayout()
        row.addWidget(self.printer_box, 1)
        row.addWidget(b_adv)
        f_pr.addRow("プリンター", row)
        self.copies = QSpinBox()
        self.copies.setRange(1, 999)
        self.collate = QCheckBox("部単位で印刷")
        self.collate.setChecked(True)
        row = QHBoxLayout()
        row.addWidget(self.copies)
        row.addWidget(self.collate)
        row.addStretch(1)
        f_pr.addRow("部数", row)

        # ---- ページ
        g_pg = QGroupBox("印刷するページ")
        v_pg = QVBoxLayout(g_pg)
        self.r_all = QRadioButton(f"すべて（{doc.page_count} ページ）")
        self.r_cur = QRadioButton(f"現在のページ（{current + 1}）")
        self.r_sel = QRadioButton(f"サムネイルで選んだページ（{len(self.selected)} ページ）")
        self.r_sel.setEnabled(len(self.selected) > 1)
        self.r_range = QRadioButton("ページ指定")
        self.range_edit = QLineEdit()
        self.range_edit.setPlaceholderText("例: 1-5, 8, 10-")
        self.range_edit.textEdited.connect(lambda _t: (self.r_range.setChecked(True), self._update()))
        self.g_pages = QButtonGroup(self)
        for b in (self.r_all, self.r_cur, self.r_sel, self.r_range):
            self.g_pages.addButton(b)
        (self.r_sel if len(self.selected) > 1 else self.r_all).setChecked(True)
        v_pg.addWidget(self.r_all)
        v_pg.addWidget(self.r_cur)
        v_pg.addWidget(self.r_sel)
        row = QHBoxLayout()
        row.addWidget(self.r_range)
        row.addWidget(self.range_edit, 1)
        v_pg.addLayout(row)
        self.subset = QComboBox()
        self.subset.addItems(["すべてのページ", "奇数ページのみ", "偶数ページのみ"])
        self.reverse = QCheckBox("逆の順番で印刷")
        row = QHBoxLayout()
        row.addWidget(self.subset)
        row.addWidget(self.reverse)
        row.addStretch(1)
        v_pg.addLayout(row)

        # ---- レイアウト
        g_ly = QGroupBox("用紙とレイアウト")
        f_ly = QFormLayout(g_ly)
        self.paper_box = QComboBox()
        f_ly.addRow("用紙", self.paper_box)
        self.orient = QComboBox()
        for k, v in (("portrait", "縦"), ("landscape", "横")):
            self.orient.addItem(v, k)
        f_ly.addRow("用紙の向き", self.orient)
        self.scaling = QComboBox()
        for k, v in SCALING.items():
            self.scaling.addItem(v, k)
        self.percent = QDoubleSpinBox()
        self.percent.setRange(5, 400)
        self.percent.setSuffix(" %")
        self.percent.setValue(float(saved.get("percent", 100)))
        row = QHBoxLayout()
        row.addWidget(self.scaling, 1)
        row.addWidget(self.percent)
        f_ly.addRow("拡大縮小", row)
        self.per_sheet = QComboBox()
        for n in (1, 2, 4):
            self.per_sheet.addItem(f"{n} ページ", n)
        f_ly.addRow("1枚に印刷", self.per_sheet)
        self.auto_rotate = QCheckBox("ページを用紙の向きに合わせて回転")
        self.auto_rotate.setChecked(bool(saved.get("auto_rotate", True)))
        f_ly.addRow("", self.auto_rotate)
        self.duplex = QComboBox()
        for k, v in (("none", "片面"), ("long", "両面（長辺とじ）"), ("short", "両面（短辺とじ）")):
            self.duplex.addItem(v, k)
        f_ly.addRow("両面", self.duplex)
        self.color = QComboBox()
        self.color.addItem("カラー", False)
        self.color.addItem("白黒（グレースケール）", True)
        f_ly.addRow("色", self.color)

        # 前回の設定を反映
        self.scaling.setCurrentIndex(max(0, self.scaling.findData(saved.get("scaling", settings.get("print_scaling")))))
        self.per_sheet.setCurrentIndex(max(0, self.per_sheet.findData(saved.get("per_sheet", 1))))
        self.color.setCurrentIndex(1 if saved.get("grayscale") else 0)
        self.duplex.setCurrentIndex(max(0, self.duplex.findData(saved.get("duplex", "none"))))
        self.orient.setCurrentIndex(max(0, self.orient.findData(saved.get("orientation", "portrait"))))

        left = QVBoxLayout()
        for g in (g_pr, g_pg, g_ly):
            left.addWidget(g)
        left.addStretch(1)

        # ---- プレビュー
        self.preview = PreviewWidget()
        b_prev = QToolButton()
        b_prev.setIcon(icon("GoPrevious"))
        b_prev.clicked.connect(lambda: self._go(-1))
        b_next = QToolButton()
        b_next.setIcon(icon("GoNext"))
        b_next.clicked.connect(lambda: self._go(1))
        self.sheet_label = QLabel()
        self.info = QLabel()
        self.info.setStyleSheet("color: palette(placeholder-text);")
        nav = QHBoxLayout()
        nav.addStretch(1)
        nav.addWidget(b_prev)
        nav.addWidget(self.sheet_label)
        nav.addWidget(b_next)
        nav.addStretch(1)
        right = QVBoxLayout()
        right.addWidget(self.preview, 1)
        right.addLayout(nav)
        right.addWidget(self.info, 0, Qt.AlignmentFlag.AlignHCenter)

        self.b_print = QPushButton(icon("DocumentPrint"), "  印刷  ")
        self.b_print.setDefault(True)
        self.b_print.clicked.connect(self._print)
        b_cancel = QPushButton("キャンセル")
        b_cancel.clicked.connect(self.reject)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(self.b_print)
        btns.addWidget(b_cancel)

        body = QHBoxLayout()
        lw = QWidget()
        lw.setLayout(left)
        lw.setMaximumWidth(430)
        body.addWidget(lw)
        body.addLayout(right, 1)
        lay = QVBoxLayout(self)
        lay.addLayout(body, 1)
        lay.addLayout(btns)

        for w in (self.r_all, self.r_cur, self.r_sel, self.r_range, self.reverse, self.auto_rotate):
            w.toggled.connect(lambda _c: self._update())
        for w in (self.subset, self.paper_box, self.orient, self.scaling, self.per_sheet, self.color, self.duplex):
            w.currentIndexChanged.connect(lambda _i: self._update())
        self.percent.valueChanged.connect(lambda _v: self._update())
        self._on_printer(self.printer_box.currentText(), first=True)

    # ---------------------------------------------------------------- プリンター
    def _on_printer(self, name: str, first: bool = False):
        info = QPrinterInfo.printerInfo(name)
        if not info.isNull():
            if not self._load_driver_settings(name):
                self.printer.setPrinterName(name)
        saved = dict(self.settings.get("print_opts") or {})
        want = self.paper_box.currentData() if not first else saved.get("paper")
        self.paper_box.blockSignals(True)
        self.paper_box.clear()
        sizes = info.supportedPageSizes() if not info.isNull() else []
        if not sizes:
            sizes = [QPageSize(QPageSize.PageSizeId.A4), QPageSize(QPageSize.PageSizeId.A3),
                     QPageSize(QPageSize.PageSizeId.B5), QPageSize(QPageSize.PageSizeId.Letter)]
        for ps in sizes:
            self.paper_box.addItem(ps.name(), ps.key())
        k = self.paper_box.findData(want) if want else -1
        if k < 0:   # プリンターの既定の用紙 → なければ A4
            default = info.defaultPageSize() if not info.isNull() else QPageSize(QPageSize.PageSizeId.A4)
            ids = [ps.id() for ps in sizes]
            for pid in (default.id(), QPageSize.PageSizeId.A4):
                if pid in ids and pid != QPageSize.PageSizeId.Custom:
                    k = ids.index(pid)
                    break
            k = max(0, k)
        self.paper_box.setCurrentIndex(k)
        self.paper_box.blockSignals(False)
        modes = info.supportedDuplexModes() if not info.isNull() else []
        self.duplex.setEnabled(any(m in modes for m in (QPrinter.DuplexMode.DuplexLongSide,
                                                         QPrinter.DuplexMode.DuplexShortSide)))
        self._update()

    def _page_size(self) -> QPageSize:
        key = self.paper_box.currentData()
        info = QPrinterInfo.printerInfo(self.printer_box.currentText())
        for ps in (info.supportedPageSizes() if not info.isNull() else []):
            if ps.key() == key:
                return ps
        for pid in (QPageSize.PageSizeId.A4, QPageSize.PageSizeId.A3, QPageSize.PageSizeId.B5,
                    QPageSize.PageSizeId.Letter):
            if QPageSize(pid).key() == key:
                return QPageSize(pid)
        return QPageSize(QPageSize.PageSizeId.A4)

    def _apply_to_printer(self):
        pr = self.printer
        pr.setPageSize(self._page_size())
        pr.setPageOrientation(QPageLayout.Orientation.Landscape if self.orient.currentData() == "landscape"
                              else QPageLayout.Orientation.Portrait)
        pr.setCopyCount(self.copies.value())
        pr.setCollateCopies(self.collate.isChecked())
        d = self.duplex.currentData() if self.duplex.isEnabled() else "none"
        pr.setDuplex({"long": QPrinter.DuplexMode.DuplexLongSide, "short": QPrinter.DuplexMode.DuplexShortSide}
                     .get(d, QPrinter.DuplexMode.DuplexNone))
        pr.setColorMode(QPrinter.ColorMode.GrayScale if self.color.currentData() else QPrinter.ColorMode.Color)

    def _load_driver_settings(self, name: str) -> bool:
        """ドライバーの詳細設定を覚えていれば、それを持った QPrinter に作り直す。"""
        dm = self._devmodes.get(name)
        if not dm or not printer_driver.available:
            return False

        def make():
            pr = QPrinter(QPrinter.PrinterMode.HighResolution)
            pr.setPrinterName(name)
            return pr
        try:
            pr = printer_driver.with_settings(name, printer_driver.current(name, dm), make)
        except OSError:
            return False
        pr.setDocName(self.title)
        self.printer = pr
        return True

    def _advanced(self):
        """プリンタードライバー自身の設定画面を開く。使えなければ Windows 標準の印刷画面。"""
        name = self.printer_box.currentText()
        if printer_driver.available and not QPrinterInfo.printerInfo(name).isNull():
            try:
                self._driver_dialog(name)
                return
            except OSError:
                pass
        self._windows_dialog()

    def _driver_dialog(self, name: str):
        self._apply_to_printer()
        dm = self._devmodes.get(name) or printer_driver.current(name)
        d = self.duplex.currentData() if self.duplex.isEnabled() else None
        dm = printer_driver.set_fields(
            dm,
            orientation=2 if self.orient.currentData() == "landscape" else 1,
            paper=self._page_size().windowsId() or None,
            copies=self.copies.value(), collate=1 if self.collate.isChecked() else 0,
            color=1 if self.color.currentData() else 2,
            duplex={"none": 1, "long": 2, "short": 3}.get(d) if d else None)
        out = printer_driver.edit(name, int(self.winId()), dm)
        if out is None:
            return
        self._devmodes[name] = out
        self._load_driver_settings(name)
        f = printer_driver.get_fields(out)
        if "orientation" in f:
            self.orient.setCurrentIndex(1 if f["orientation"] == 2 else 0)
        if f.get("paper"):
            pid = QPageSize.id(f["paper"])
            if pid != QPageSize.PageSizeId.Custom:
                k = self.paper_box.findData(QPageSize(pid).key())
                if k >= 0:
                    self.paper_box.setCurrentIndex(k)
        if f.get("copies", 0) > 0:
            self.copies.setValue(f["copies"])
        if "collate" in f:
            self.collate.setChecked(f["collate"] == 1)
        if "color" in f:
            self.color.setCurrentIndex(1 if f["color"] == 1 else 0)
        if "duplex" in f and self.duplex.isEnabled():
            self.duplex.setCurrentIndex(max(0, self.duplex.findData({2: "long", 3: "short"}.get(f["duplex"], "none"))))
        self._update()

    def _windows_dialog(self):
        """Windows 標準の印刷画面でプリンター固有の設定（用紙トレイなど）をする。"""
        self._apply_to_printer()
        dlg = QPrintDialog(self.printer, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            k = self.printer_box.findText(self.printer.printerName())
            if k >= 0:
                self.printer_box.blockSignals(True)
                self.printer_box.setCurrentIndex(k)
                self.printer_box.blockSignals(False)
            self.copies.setValue(self.printer.copyCount())
            k = self.paper_box.findData(self.printer.pageLayout().pageSize().key())
            if k >= 0:
                self.paper_box.setCurrentIndex(k)
            self.orient.setCurrentIndex(1 if self.printer.pageLayout().orientation() == QPageLayout.Orientation.Landscape else 0)
            self._update()

    # ---------------------------------------------------------------- 計算
    def options(self) -> PrintOptions | None:
        n = self.doc.page_count
        if self.r_cur.isChecked():
            pages = [self.current]
        elif self.r_sel.isChecked():
            pages = list(self.selected)
        elif self.r_range.isChecked():
            pages = parse_ranges(self.range_edit.text(), n)
            if pages is None:
                return None
        else:
            pages = list(range(n))
        sub = self.subset.currentIndex()
        if sub == 1:
            pages = [p for p in pages if p % 2 == 0]   # 1, 3, 5 ... ページ
        elif sub == 2:
            pages = [p for p in pages if p % 2 == 1]
        if self.reverse.isChecked():
            pages.reverse()
        return PrintOptions(pages=pages, scaling=self.scaling.currentData(), percent=self.percent.value(),
                            per_sheet=self.per_sheet.currentData(), auto_rotate=self.auto_rotate.isChecked(),
                            grayscale=bool(self.color.currentData()))

    def _update(self):
        self.percent.setEnabled(self.scaling.currentData() == "custom" and self.per_sheet.currentData() == 1)
        self.scaling.setEnabled(self.per_sheet.currentData() == 1)
        self._apply_to_printer()
        opts = self.options()
        layout = self.printer.pageLayout()
        paper = layout.fullRect(QPageLayout.Unit.Point)
        area = layout.paintRect(QPageLayout.Unit.Point)
        if opts is None:
            self._sheets = []
            self.info.setText("ページ指定の書き方が正しくありません（例: 1-5, 8, 10-）")
        else:
            self._sheets = layout_sheets(self.doc, opts, area.width(), area.height())
            pages = len(opts.pages)
            mm = f"{paper.width() / 72 * 25.4:.0f}×{paper.height() / 72 * 25.4:.0f} mm"
            self.info.setText(f"{pages} ページ → 用紙 {len(self._sheets)} 枚 × {self.copies.value()} 部（{mm}）")
        self.b_print.setEnabled(bool(self._sheets))
        self._sheet_index = min(self._sheet_index, max(0, len(self._sheets) - 1))
        self._show_sheet(paper, area, opts)

    def _show_sheet(self, paper=None, area=None, opts=None):
        if paper is None:
            layout = self.printer.pageLayout()
            paper = layout.fullRect(QPageLayout.Unit.Point)
            area = layout.paintRect(QPageLayout.Unit.Point)
            opts = self.options()
        sheet = self._sheets[self._sheet_index] if self._sheets else None
        self.preview.set_sheet(self.doc, sheet, QRectF(0, 0, paper.width(), paper.height()),
                               QRectF(area), bool(opts and opts.grayscale))
        total = len(self._sheets)
        self.sheet_label.setText(f" {self._sheet_index + 1 if total else 0} / {total} 枚 ")

    def _go(self, step: int):
        if self._sheets:
            self._sheet_index = max(0, min(len(self._sheets) - 1, self._sheet_index + step))
            self._show_sheet()

    # ---------------------------------------------------------------- 印刷
    def _save_choices(self):
        self.settings.set("print_opts", {
            "printer": self.printer_box.currentText(), "paper": self.paper_box.currentData(),
            "orientation": self.orient.currentData(), "scaling": self.scaling.currentData(),
            "percent": self.percent.value(), "per_sheet": self.per_sheet.currentData(),
            "auto_rotate": self.auto_rotate.isChecked(), "grayscale": bool(self.color.currentData()),
            "duplex": self.duplex.currentData()})
        self.settings.set("print_devmodes", {k: base64.b64encode(v).decode("ascii")
                                             for k, v in self._devmodes.items()})
        self.settings.save()

    def _print(self):
        opts = self.options()
        if not opts or not opts.pages:
            return
        self._apply_to_printer()
        self._save_choices()
        sheets = len(self._sheets)
        prog = QProgressDialog("印刷しています...", "中止", 0, sheets, self)
        prog.setWindowTitle("印刷")
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(300)

        def step(k, total):
            prog.setValue(k)
            prog.setLabelText(f"印刷しています... {k + 1} / {total} 枚")
            QApplication.processEvents()
            return not prog.wasCanceled()

        ok = render_to_printer(self.printer, self.doc, opts, step)
        prog.setValue(sheets)
        if not ok and not prog.wasCanceled():
            QMessageBox.warning(self, APP_NAME, "印刷を開始できませんでした。プリンターの状態を確認してください。")
            return
        self.accept()
