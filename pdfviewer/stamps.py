"""スタンプ画像を作る。

スタンプは「設定（辞書）」から画像（透明背景の PNG）を作る:
  text        文字（改行で複数行）
  date        日付の位置: "none" / "below" / "above"
  date_format 日付の書式（strftime）
  shape       枠: "rounded"（角丸）/ "rect"（四角）/ "ellipse"（楕円）/ "circle"（正円）/ "none"
  size        文字の大きさ（標準 = 100 の %）
  date_size   日付の大きさ（標準 = 100 の %）
  border      枠の太さ（0〜40）
  double      二重枠
  color       色 "#rrggbb"
  bold        太字
  fill        白い背景を付ける
"""
from __future__ import annotations

import datetime
import math

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPen

RED = QColor(200, 30, 30)
BLUE = QColor(30, 70, 180)
DATE_FORMATS = [("%Y.%m.%d", "2026.11.14"), ("%Y/%m/%d", "2026/11/14"), ("%Y年%m月%d日", "2026年11月14日"),
                ("%m/%d", "11/14"), ("%Y-%m-%d", "2026-11-14")]
SHAPES = [("rounded", "角丸の四角"), ("rect", "四角"), ("ellipse", "丸（楕円）"), ("circle", "正円"), ("none", "枠なし")]
ROUND_SHAPES = ("ellipse", "circle")
SIZE_RANGE = (30, 300)        # 文字・日付の大きさ（%）の範囲
DEFAULT = {"text": "承認", "date": "below", "date_format": "%Y.%m.%d", "shape": "rounded",
           "border": 14, "double": False, "color": "#c81e1e", "bold": True, "fill": False,
           "size": 100, "date_size": 100}
PRESETS = [  # (id, メニューの表示, 設定)
    ("approved", "承認", {"text": "承認"}),
    ("checked", "確認済", {"text": "確認済", "color": "#1e46b4"}),
    ("rejected", "却下", {"text": "却下"}),
    ("done", "済", {"text": "済", "shape": "ellipse"}),
    ("draft", "下書き", {"text": "下書き", "color": "#1e46b4"}),
    ("confidential", "社外秘", {"text": "社外秘", "shape": "rect", "double": True}),
    ("date", "日付のみ", {"text": "", "date": "below"}),
]


def _png(img: QImage) -> bytes:
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(data)


def options(base: dict | None = None, **over) -> dict:
    o = dict(DEFAULT)
    o.update(base or {})
    o.update(over)
    return o


def render(opts: dict) -> QImage:
    """設定どおりのスタンプ画像（透明背景）を作る。"""
    o = options(opts)
    color = QColor(o["color"])
    lines = [ln for ln in (o["text"] or "").split("\n")] if o["text"] else []
    date = datetime.date.today().strftime(o["date_format"]) if o["date"] != "none" else ""
    if date and o["date"] == "above":
        rows = [(date, False)] + [(ln, True) for ln in lines]
    elif date:
        rows = [(ln, True) for ln in lines] + [(date, False)]
    else:
        rows = [(ln, True) for ln in lines] or [(" ", True)]
    def pct(v) -> float:
        try:
            return max(SIZE_RANGE[0], min(SIZE_RANGE[1], float(v))) / 100.0
        except (TypeError, ValueError):
            return 1.0
    main_px, date_px = max(8, round(120 * pct(o["size"]))), max(6, round(62 * pct(o["date_size"])))
    f_main = QFont("Yu Gothic UI")
    f_main.setBold(bool(o["bold"]))
    f_main.setPixelSize(main_px)
    f_date = QFont("Yu Gothic UI")
    f_date.setPixelSize(date_px)
    fm_main, fm_date = QFontMetricsF(f_main), QFontMetricsF(f_date)
    width_txt = max([(fm_main if big else fm_date).horizontalAdvance(t) for t, big in rows] + [10])
    heights = [(fm_main if big else fm_date).height() * (0.95 if big else 1.0) for t, big in rows]
    border = max(0.0, float(o["border"])) if o["shape"] != "none" else 0.0
    pad = 40 + border * (2.4 if o["double"] else 1)
    w = int(max(width_txt + pad * 2, 260))
    h = int(sum(heights) + pad * 1.6 + (6 if date and lines else 0))
    if o["shape"] == "ellipse":       # 丸は文字が収まるよう大きめに
        w, h = int(w * 1.25), int(h * 1.25)
        if len(rows) == 1:
            w = h = max(w, h)
    elif o["shape"] == "circle":      # 正円: 文字の四角が円の中に収まる直径
        tw, th = width_txt + 16, sum(heights) * 0.92
        w = h = int(max(math.hypot(tw, th) + border * (4.4 if o["double"] else 2) + 16, 200))
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    frame = QRectF(border / 2 + 4, border / 2 + 4, w - border - 8, h - border - 8)

    def draw_frame(r: QRectF, wid: float):
        p.setPen(QPen(color, wid) if wid > 0 else Qt.PenStyle.NoPen)
        if o["shape"] == "rect":
            p.drawRect(r)
        elif o["shape"] in ROUND_SHAPES:
            p.drawEllipse(r)
        else:
            p.drawRoundedRect(r, min(40, r.height() / 4), min(40, r.height() / 4))

    p.setBrush(QColor(255, 255, 255) if o["fill"] else Qt.BrushStyle.NoBrush)
    if o["shape"] != "none" or o["fill"]:
        draw_frame(frame, border)
    if o["double"] and border > 0 and o["shape"] != "none":
        p.setBrush(Qt.BrushStyle.NoBrush)
        gap = border * 1.4
        draw_frame(frame.adjusted(gap, gap, -gap, -gap), max(2.0, border / 2.5))
    total = sum(heights)
    y = (h - total) / 2
    p.setPen(color)
    for (t, big), hh in zip(rows, heights):
        p.setFont(f_main if big else f_date)
        p.drawText(QRectF(0, y, w, hh), Qt.AlignmentFlag.AlignCenter, t)
        y += hh
    if date and lines and o["shape"] != "none":     # 文字と日付の間に区切り線
        k = len(lines) if o["date"] == "below" else 1
        sep = (h - total) / 2 + sum(heights[:k])
        p.setPen(QPen(color, max(3.0, border / 2.5)))
        if o["shape"] in ROUND_SHAPES:      # 丸い枠: 線の端が枠の少し内側に来るように（弦の長さから）
            ry, rx = frame.height() / 2, frame.width() / 2
            t = min(1.0, abs(sep - frame.center().y()) / max(1.0, ry))
            half = rx * math.sqrt(max(0.0, 1 - t * t)) - border * (2.6 if o["double"] else 1.4)
            inset = max(w * 0.1, w / 2 - max(0.0, half))
        else:
            inset = w * 0.1
        p.drawLine(int(inset), int(sep), int(w - inset), int(sep))
    p.end()
    return img


def make(opts: dict) -> tuple[bytes, float]:
    """(PNG, 縦横比 幅/高さ)"""
    img = render(opts)
    return _png(img), img.width() / max(1, img.height())


def preset_options(preset_id: str, with_date: bool = True) -> dict:
    for pid, _label, o in PRESETS:
        if pid == preset_id:
            o = options(o)
            if not with_date and o["text"]:
                o["date"] = "none"
            return o
    return options()


def preset_stamp(preset_id: str, with_date: bool = True) -> tuple[bytes, float]:
    return make(preset_options(preset_id, with_date))


def text_stamp(text: str, color: QColor = RED, with_date: bool = True) -> tuple[bytes, float]:
    return make(options(text=text, color=color.name(), date="below" if with_date else "none"))


def image_stamp(path: str) -> tuple[bytes, float] | None:
    """画像ファイル（PNG / JPEG など）をスタンプにする。大きすぎる画像は縮小。"""
    img = QImage(path)
    if img.isNull():
        return None
    if max(img.width(), img.height()) > 1600:
        img = img.scaled(1600, 1600, Qt.AspectRatioMode.KeepAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    img = img.convertToFormat(QImage.Format.Format_ARGB32)
    return _png(img), img.width() / max(1, img.height())


# ==================================================================== 透かし
def watermark_text(text: str, color: str = "#888888", opacity: float = 0.3, angle: float = -45,
                   bold: bool = True) -> tuple[bytes, float]:
    """斜めの文字の透かし（透明背景の PNG, 縦横比）。"""
    from PySide6.QtGui import QFontMetricsF, QTransform
    f = QFont("Yu Gothic UI")
    f.setBold(bold)
    f.setPixelSize(200)
    fm = QFontMetricsF(f)
    lines = (text or " ").split("\n")
    tw = max(fm.horizontalAdvance(ln) for ln in lines) + 40
    th = fm.height() * len(lines) + 20
    box = QTransform().rotate(angle).mapRect(QRectF(-tw / 2, -th / 2, tw, th))
    w, h = int(box.width()) + 8, int(box.height()) + 8
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.translate(w / 2, h / 2)
    p.rotate(angle)
    c = QColor(color)
    c.setAlphaF(max(0.02, min(1.0, opacity)))
    p.setPen(c)
    p.setFont(f)
    p.drawText(QRectF(-tw / 2, -th / 2, tw, th), Qt.AlignmentFlag.AlignCenter, "\n".join(lines))
    p.end()
    return _png(img), w / h


def watermark_image(path: str, opacity: float = 0.3) -> tuple[bytes, float] | None:
    """画像ファイルを薄くした透かし。"""
    src = QImage(path)
    if src.isNull():
        return None
    if max(src.width(), src.height()) > 1600:
        src = src.scaled(1600, 1600, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    img = QImage(src.size(), QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setOpacity(max(0.02, min(1.0, opacity)))
    p.drawImage(0, 0, src)
    p.end()
    return _png(img), img.width() / max(1, img.height())
