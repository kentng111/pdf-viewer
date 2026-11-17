"""印刷の計算と描画（印刷ダイアログのプレビューと実際の印刷で同じ計算を使う）。

ページを印刷用の解像度（最大 300dpi）で画像にしてプリンターへ送る。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPageLayout, QPainter
from PySide6.QtPrintSupport import QPrinter

from .document import PdfDocument

MAX_DPI = 300
SCALING = {"fit": "用紙に合わせる", "shrink": "大きいページだけ縮小", "actual": "実寸 (100%)",
           "custom": "倍率を指定"}


@dataclass
class PrintOptions:
    pages: list[int] = field(default_factory=list)   # 印刷するページ（この順）
    scaling: str = "shrink"
    percent: float = 100.0          # scaling == "custom" のとき
    per_sheet: int = 1              # 1枚に何ページ（1 / 2 / 4）
    auto_rotate: bool = True        # 用紙の向きに合わせてページを回す
    grayscale: bool = False


def parse_ranges(text: str, n: int) -> list[int] | None:
    """「1-3, 5, 8-」→ [0,1,2,4,7,...]（0始まり）。書式が誤っていれば None。"""
    text = text.replace("、", ",").replace("，", ",").replace("－", "-").replace("〜", "-").replace("~", "-")
    out: list[int] = []
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        m = re.fullmatch(r"(\d*)\s*-\s*(\d*)", part)
        if m:
            a = int(m.group(1)) if m.group(1) else 1
            b = int(m.group(2)) if m.group(2) else n
        elif part.isdigit():
            a = b = int(part)
        else:
            return None
        if a < 1 or b < a:
            return None
        out.extend(i - 1 for i in range(a, min(b, n) + 1))
    seen = set()
    return [i for i in out if not (i in seen or seen.add(i))]


def layout_sheets(doc: PdfDocument, opts: PrintOptions, area_w: float, area_h: float):
    """印刷可能範囲（pt）にページを割り付ける。

    戻り値: 用紙ごとの [(ページ, 印刷可能範囲内の矩形 QRectF (pt), 90度回すか)]
    """
    n = max(1, opts.per_sheet)
    if n == 1:
        cells = [QRectF(0, 0, area_w, area_h)]
    elif n == 2:   # 長い辺を2分割
        if area_w >= area_h:
            cells = [QRectF(0, 0, area_w / 2, area_h), QRectF(area_w / 2, 0, area_w / 2, area_h)]
        else:
            cells = [QRectF(0, 0, area_w, area_h / 2), QRectF(0, area_h / 2, area_w, area_h / 2)]
    else:          # 2×2
        cw, ch = area_w / 2, area_h / 2
        cells = [QRectF(0, 0, cw, ch), QRectF(cw, 0, cw, ch), QRectF(0, ch, cw, ch), QRectF(cw, ch, cw, ch)]
    gap = 6 if n > 1 else 0
    sheets = []
    for start in range(0, len(opts.pages), n):
        sheet = []
        for page, cell in zip(opts.pages[start:start + n], cells):
            cell = cell.adjusted(gap, gap, -gap, -gap)
            w, h = doc.page_size(page)
            rotate = opts.auto_rotate and (w > h) != (cell.width() > cell.height()) and abs(w - h) > 1
            if rotate:
                w, h = h, w
            fit = min(cell.width() / w, cell.height() / h)
            if n > 1 or opts.scaling == "fit":
                scale = fit
            elif opts.scaling == "actual":
                scale = 1.0
            elif opts.scaling == "custom":
                scale = max(0.05, opts.percent / 100)
            else:
                scale = min(1.0, fit)
            tw, th = w * scale, h * scale
            sheet.append((page, QRectF(cell.center().x() - tw / 2, cell.center().y() - th / 2, tw, th), rotate))
        sheets.append(sheet)
    return sheets


def page_image(doc: PdfDocument, page: int, rect_pt: QRectF, rotate: bool, dpi: float,
               grayscale: bool) -> QImage:
    """ページを rect_pt の大きさで dpi の解像度の画像にする。"""
    w, h = doc.page_size(page)
    if rotate:
        w, h = h, w
    zoom = rect_pt.width() / w * dpi / 72
    pix = doc.render(page, max(0.05, zoom), 90 if rotate else 0)
    img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
    if grayscale:
        img = img.convertToFormat(QImage.Format.Format_Grayscale8)
    return img


def draw_sheet(painter: QPainter, doc: PdfDocument, sheet, origin: QPointF, px_per_pt: float,
               dpi: float, grayscale: bool, image_cache=None) -> None:
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    for page, r, rotate in sheet:
        key = (doc.pages[page], round(r.width(), 1), rotate, round(dpi), grayscale)
        img = image_cache.get(key) if image_cache is not None else None
        if img is None:
            img = page_image(doc, page, r, rotate, dpi, grayscale)
            if image_cache is not None:
                image_cache[key] = img
        target = QRectF(origin.x() + r.x() * px_per_pt, origin.y() + r.y() * px_per_pt,
                        r.width() * px_per_pt, r.height() * px_per_pt)
        painter.drawImage(target, img)


def render_to_printer(printer: QPrinter, doc: PdfDocument, opts: PrintOptions, progress=None) -> bool:
    """opts のとおり printer に描く。progress(k, 全枚数) が False を返したら中止。成功で True。"""
    area = printer.pageLayout().paintRect(QPageLayout.Unit.Point)
    sheets = layout_sheets(doc, opts, area.width(), area.height())
    painter = QPainter()
    if not painter.begin(printer):
        return False
    try:
        res = printer.resolution()
        dpi = min(res, MAX_DPI)
        for k, sheet in enumerate(sheets):
            if progress is not None and progress(k, len(sheets)) is False:
                printer.abort()
                return False
            if k:
                printer.newPage()
            draw_sheet(painter, doc, sheet, QPointF(0, 0), res / 72, dpi, opts.grayscale)
        return True
    finally:
        painter.end()
