"""2つの PDF の比較（I06）。

同じページ番号どうしを比べる:
  - 見た目: 2枚の画像を「差の絶対値」で重ね、違う所を赤い枠で示す
  - 文字: 行ごとの差分（削除は赤、追加は緑）
左の一覧に、ページごとの結果（同じ / 違いあり / 片方にしかない）を順に出す。
"""
from __future__ import annotations

import difflib
import html
import os

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QMainWindow, QScrollArea, QSplitter, QTextBrowser,
                               QToolBar, QVBoxLayout, QWidget)

from .document import PdfDocument
from .theme import icon

CELL = 8          # 違いを調べるマス目の大きさ（pt）
DIFF_DPI = 60     # 違いを調べるときの解像度


def page_image(doc: PdfDocument, i: int, zoom: float) -> QImage:
    pix = doc.render(i, zoom)
    return QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()


def diff_cells(a: PdfDocument, ia: int, b: PdfDocument, ib: int) -> list[QRectF]:
    """見た目が違う所（ページ座標 pt の矩形のリスト。a のページの大きさ基準）。"""
    z = DIFF_DPI / 72
    img_a = page_image(a, ia, z).convertToFormat(QImage.Format.Format_RGB32)
    img_b = page_image(b, ib, z).convertToFormat(QImage.Format.Format_RGB32)
    if img_b.size() != img_a.size():
        img_b = img_b.scaled(img_a.size(), Qt.AspectRatioMode.IgnoreAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    p = QPainter(img_a)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, img_b)       # 同じ所は黒、違う所は明るくなる
    p.end()
    w, h = a.page_size(ia)
    cols, rows = max(1, int(w / CELL)), max(1, int(h / CELL))
    small = img_a.scaled(cols, rows, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    cells = []
    for y in range(rows):
        x = 0
        while x < cols:
            c = small.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 30:
                x0 = x
                while x < cols and sum(small.pixelColor(x, y).getRgb()[:3]) > 30:
                    x += 1
                cells.append(QRectF(x0 * w / cols, y * h / rows, (x - x0) * w / cols, h / rows))
            x += 1
    return _merge(cells)


def _merge(rects: list[QRectF]) -> list[QRectF]:
    """縦に隣り合うマスをまとめる（枠の数を減らして見やすく）。"""
    out: list[QRectF] = []
    for r in rects:
        for k, o in enumerate(out):
            if abs(o.left() - r.left()) < 0.5 and abs(o.right() - r.right()) < 0.5 and abs(o.bottom() - r.top()) < 0.5:
                out[k] = o.united(r)
                break
        else:
            out.append(QRectF(r))
    return out


def page_text(doc: PdfDocument, i: int) -> list[str]:
    ref = doc.pages[i]
    try:
        t = doc.sources[ref.src].doc[ref.index].get_text()
    except Exception:
        return []
    return [ln.rstrip() for ln in t.splitlines() if ln.strip()]


class PagePane(QWidget):
    """1ページを幅に合わせて表示し、違う所を赤い枠で示す。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pix: QPixmap | None = None
        self.rects: list[QRectF] = []
        self.page_w = 595.0
        self.message = ""

    def set_page(self, pix, page_w: float, rects):
        self.pix, self.page_w, self.rects, self.message = pix, page_w, rects, ""
        self.updateGeometry()
        self.update()

    def set_message(self, text: str):
        self.pix, self.rects, self.message = None, [], text
        self.update()

    def sizeHint(self):
        if self.pix is None:
            return QSize(300, 300)
        s = self.pix.deviceIndependentSize()
        return QSize(int(s.width()), int(s.height()))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(214, 218, 225))
        if self.pix is None:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        s = self.pix.deviceIndependentSize()
        p.drawPixmap(QRectF(0, 0, s.width(), s.height()), self.pix, QRectF())
        k = s.width() / self.page_w
        p.setPen(QPen(QColor(220, 30, 30), 2))
        p.setBrush(QColor(255, 60, 60, 50))
        for r in self.rects:
            p.drawRect(QRectF(r.x() * k - 2, r.y() * k - 2, r.width() * k + 4, r.height() * k + 4))


class CompareWindow(QMainWindow):
    def __init__(self, a: PdfDocument, b: PdfDocument, name_a: str, name_b: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(f"比較: {name_a}  ↔  {name_b}")
        self.resize(1300, 860)
        self.a, self.b = a, b
        self.n = max(a.page_count, b.page_count)
        self.results: dict[int, tuple[str, list, list]] = {}   # ページ -> (状態, Aの枠, Bの枠)
        self.page = 0

        tb = QToolBar("比較", self)
        tb.setMovable(False)
        self.addToolBar(tb)
        tb.addAction(icon("GoPrevious"), "前のページ", lambda: self.show_page(self.page - 1))
        self.page_label = QLabel()
        tb.addWidget(self.page_label)
        tb.addAction(icon("GoNext"), "次のページ", lambda: self.show_page(self.page + 1))
        tb.addSeparator()
        tb.addAction(icon("GoUp"), "前の違い", lambda: self._jump_diff(-1))
        tb.addAction(icon("GoDown"), "次の違い", lambda: self._jump_diff(1))
        tb.addSeparator()
        tb.addAction(icon("DocumentSaveAs"), "結果を書き出し...", self.export_dialog)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.summary = QLabel()
        tb.addSeparator()
        tb.addWidget(self.summary)

        self.list = QListWidget()
        self.list.setMaximumWidth(210)
        self.list.currentRowChanged.connect(lambda r: r >= 0 and r != self.page and self.show_page(r))
        for i in range(self.n):
            self.list.addItem(QListWidgetItem(f"{i + 1} ページ  …"))

        self.pane_a, self.pane_b = PagePane(), PagePane()
        self.scroll_a, self.scroll_b = QScrollArea(), QScrollArea()
        for sc, pane, title in ((self.scroll_a, self.pane_a, name_a), (self.scroll_b, self.pane_b, name_b)):
            sc.setWidget(pane)
            sc.setWidgetResizable(False)
            sc.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            sc.setToolTip(title)
        # 左右のスクロールを連動させる
        self.scroll_a.verticalScrollBar().valueChanged.connect(self.scroll_b.verticalScrollBar().setValue)
        self.scroll_b.verticalScrollBar().valueChanged.connect(self.scroll_a.verticalScrollBar().setValue)
        col_a, col_b = QWidget(), QWidget()
        for col, sc, title in ((col_a, self.scroll_a, name_a), (col_b, self.scroll_b, name_b)):
            v = QVBoxLayout(col)
            v.setContentsMargins(0, 0, 0, 0)
            lab = QLabel(f"  {title}")
            lab.setStyleSheet("font-weight: bold;")
            v.addWidget(lab)
            v.addWidget(sc, 1)
        self.text = QTextBrowser()
        self.text.setMinimumHeight(140)

        pages = QSplitter(Qt.Orientation.Horizontal)
        pages.addWidget(col_a)
        pages.addWidget(col_b)
        right = QSplitter(Qt.Orientation.Vertical)
        right.addWidget(pages)
        right.addWidget(self.text)
        right.setStretchFactor(0, 4)
        right.setStretchFactor(1, 1)
        body = QSplitter(Qt.Orientation.Horizontal)
        body.addWidget(self.list)
        body.addWidget(right)
        body.setStretchFactor(1, 1)
        self.setCentralWidget(body)

        self._next = 0
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._step)
        self._timer.start()
        QTimer.singleShot(0, lambda: self.show_page(0))

    # ---------------------------------------------------------------- 計算
    def compute(self, i: int):
        if i in self.results:
            return self.results[i]
        if i >= self.a.page_count or i >= self.b.page_count:
            res = ("only_a" if i < self.a.page_count else "only_b", [], [])
        else:
            cells = diff_cells(self.a, i, self.b, i)
            same_text = page_text(self.a, i) == page_text(self.b, i)
            wa, _ha = self.a.page_size(i)
            wb, _hb = self.b.page_size(i)
            k = wb / wa
            cells_b = [QRectF(r.x() * k, r.y() * k, r.width() * k, r.height() * k) for r in cells]
            res = ("same" if not cells and same_text else "diff", cells, cells_b)
        self.results[i] = res
        self._mark(i, res[0])
        return res

    def _mark(self, i: int, state: str):
        label = {"same": "同じ", "diff": "違いあり", "only_a": "左だけ", "only_b": "右だけ"}[state]
        it = self.list.item(i)
        it.setText(f"{i + 1} ページ  {label}")
        it.setForeground(QColor(30, 140, 60) if state == "same" else QColor(210, 40, 40))
        done = len(self.results)
        diffs = sum(1 for r in self.results.values() if r[0] != "same")
        more = "" if done >= self.n else f"（{done}/{self.n} ページ確認済み）"
        self.summary.setText(f"  違いのあるページ: {diffs}{more}")

    def _step(self):
        if self._next < self.n:
            self.compute(self._next)
            self._next += 1
            self._timer.start()

    # ---------------------------------------------------------------- 表示
    def show_page(self, i: int):
        if not (0 <= i < self.n):
            return
        self.page = i
        self.list.blockSignals(True)
        self.list.setCurrentRow(i)
        self.list.blockSignals(False)
        self.page_label.setText(f"  {i + 1} / {self.n}  ")
        state, ra, rb = self.compute(i)
        width = max(200, self.scroll_a.viewport().width() - 10)
        for doc, pane, rects, side in ((self.a, self.pane_a, ra, "左"), (self.b, self.pane_b, rb, "右")):
            if i < doc.page_count:
                w, _h = doc.page_size(i)
                dpr = self.devicePixelRatioF()
                pix = doc.render(i, width / w * dpr)
                pm = QPixmap.fromImage(QImage(pix.samples, pix.width, pix.height, pix.stride,
                                              QImage.Format.Format_RGB888).copy())
                pm.setDevicePixelRatio(dpr)
                pane.set_page(pm, w, rects)
            else:
                pane.set_message(f"{side}のファイルにはこのページがありません")
            pane.adjustSize()
        self._show_text(i)

    def _show_text(self, i: int):
        ta = page_text(self.a, i) if i < self.a.page_count else []
        tb = page_text(self.b, i) if i < self.b.page_count else []
        if ta == tb:
            self.text.setHtml("<p style='color:gray'>このページの文字に違いはありません</p>")
            return
        rows = []
        for ln in difflib.ndiff(ta, tb):
            tag, body = ln[:2], html.escape(ln[2:])
            if tag == "- ":
                rows.append(f"<div style='background:#fde2e2;color:#a40000'>− {body}</div>")
            elif tag == "+ ":
                rows.append(f"<div style='background:#dff3e2;color:#0a6b21'>＋ {body}</div>")
            elif tag == "  ":
                rows.append(f"<div style='color:gray'>&nbsp;&nbsp;{body}</div>")
        self.text.setHtml("<div style='font-family:Consolas, \"Yu Gothic UI\"'>" + "".join(rows) + "</div>")

    def _jump_diff(self, step: int):
        k = self.page + step
        while 0 <= k < self.n:
            if self.compute(k)[0] != "same":
                self.show_page(k)
                return
            k += step

    # ---------------------------------------------------------------- 書き出し
    def report(self, html_out: bool = False) -> str:
        """比較結果（全ページ）をテキスト / HTML にする。"""
        for i in range(self.n):
            self.compute(i)
        label = {"same": "同じ", "diff": "違いあり", "only_a": "左のファイルだけ", "only_b": "右のファイルだけ"}
        diffs = [i for i in range(self.n) if self.results[i][0] != "same"]
        title = self.windowTitle()
        head = [title, f"ページ数: 左 {self.a.page_count} / 右 {self.b.page_count}",
                f"違いのあるページ: {len(diffs)} / {self.n}"]
        blocks = []
        for i in range(self.n):
            state, cells, _cb = self.results[i]
            lines = []
            if state == "diff":
                ta = page_text(self.a, i)
                tb = page_text(self.b, i)
                for ln in difflib.ndiff(ta, tb):
                    if ln[:2] in ("- ", "+ "):
                        lines.append(("−" if ln[0] == "-" else "＋", ln[2:]))
                if cells and not lines:
                    lines.append(("※", f"見た目の違い {len(cells)} か所（文字は同じ）"))
            blocks.append((i, state, lines))
        if not html_out:
            out = head + [""]
            for i, state, lines in blocks:
                out.append(f"■ {i + 1} ページ: {label[state]}")
                out += [f"  {m} {t}" for m, t in lines]
            return "\n".join(out) + "\n"
        esc = html.escape
        rows = []
        for i, state, lines in blocks:
            color = "#1e8c3c" if state == "same" else "#c82828"
            rows.append(f"<h3 style='color:{color}'>{i + 1} ページ: {label[state]}</h3>")
            for m, t in lines:
                bg = "#fde2e2" if m == "−" else ("#dff3e2" if m == "＋" else "#f3f3f3")
                rows.append(f"<div style='background:{bg};font-family:Consolas,\"Yu Gothic UI\"'>{m} {esc(t)}</div>")
        return ("<!doctype html><meta charset='utf-8'><title>比較結果</title>"
                f"<h1>{esc(title)}</h1>" + "".join(f"<p>{esc(h)}</p>" for h in head[1:]) + "".join(rows))

    def export_dialog(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "比較結果を書き出し", "比較結果.txt",
                                              "テキスト (*.txt);;HTML (*.html)")
        if path:
            self.export(path)

    def export(self, path: str):
        text = self.report(html_out=path.lower().endswith((".html", ".htm")))
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(text)
        self.summary.setText(f"  書き出しました: {os.path.basename(path)}")

    def closeEvent(self, e):
        self._timer.stop()
        self.b.close()
        super().closeEvent(e)


def open_compare(parent, doc_a: PdfDocument, name_a: str, path_b: str) -> CompareWindow:
    b = PdfDocument.open(path_b)
    w = CompareWindow(doc_a, b, name_a, os.path.basename(path_b), parent)
    w.show()
    return w
