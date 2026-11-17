r"""アイコン候補（緑 #52db2c・丸っこい形）を並べた画像を作る: .venv\Scripts\python tools\icon_candidates.py
出力: assets\candidates\cand1.png ... cand5.png と sheet.png（候補を選ぶための一覧）"""
import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QImage, QLinearGradient,
                           QPainter, QPainterPath, QPixmap, QRadialGradient)

GREEN = QColor(0x52, 0xDB, 0x2C)
GREEN_LIGHT = QColor(0x7C, 0xEB, 0x58)
GREEN_DARK = QColor(0x2F, 0xA8, 0x14)
WHITE = QColor(255, 255, 255)


def _pm(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    return pm, p, size / 64


def _grad(s, y0=3, y1=61):
    g = QLinearGradient(0, y0 * s, 0, y1 * s)
    g.setColorAt(0, GREEN_LIGHT)
    g.setColorAt(1, GREEN)
    return g


def _page(p, s, x, y, w, h, r, curl=True, lines=True, line_color=GREEN):
    """角の丸い白い紙。curl=True で右下がめくれる。"""
    path = QPainterPath()
    c = 11
    path.moveTo((x + r) * s, y * s)
    path.lineTo((x + w - r) * s, y * s)
    path.quadTo((x + w) * s, y * s, (x + w) * s, (y + r) * s)
    if curl:
        path.lineTo((x + w) * s, (y + h - c) * s)
        path.lineTo((x + w - c) * s, (y + h) * s)
    else:
        path.lineTo((x + w) * s, (y + h - r) * s)
        path.quadTo((x + w) * s, (y + h) * s, (x + w - r) * s, (y + h) * s)
    path.lineTo((x + r) * s, (y + h) * s)
    path.quadTo(x * s, (y + h) * s, x * s, (y + h - r) * s)
    path.lineTo(x * s, (y + r) * s)
    path.quadTo(x * s, y * s, (x + r) * s, y * s)
    p.fillPath(path, WHITE)
    if curl:
        cp = QPainterPath()
        cp.moveTo((x + w) * s, (y + h - c) * s)
        cp.lineTo((x + w - c) * s, (y + h) * s)
        cp.quadTo((x + w - c + 1) * s, (y + h - c + 1) * s, (x + w) * s, (y + h - c) * s)
        p.fillPath(cp, QColor(200, 240, 188))
    if lines and s * 64 >= 32:
        p.setBrush(line_color)
        for i, (dy, lw) in enumerate(((11, 15), (18, 15), (25, 9))):
            p.drawRoundedRect(QRectF((x + 6) * s, (y + dy) * s, lw * s, 3.4 * s), 1.7 * s, 1.7 * s)


def cand1(size):
    """まる: 真ん丸の緑に、丸い角の白い紙"""
    pm, p, s = _pm(size)
    p.setBrush(_grad(s))
    p.drawEllipse(QRectF(2 * s, 2 * s, 60 * s, 60 * s))
    _page(p, s, 20, 13, 24, 38, 6)
    p.end()
    return pm


def cand2(size):
    """ふわっと四角: 角をとても大きく丸めた四角（スマホのアプリ風）"""
    pm, p, s = _pm(size)
    p.setBrush(_grad(s))
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 26 * s, 26 * s)
    _page(p, s, 19, 12, 26, 40, 6)
    p.end()
    return pm


def cand3(size):
    """ぷっくり: 上にツヤのあるまるい四角と、大きく丸い紙"""
    pm, p, s = _pm(size)
    p.setBrush(_grad(s, 2, 62))
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 22 * s, 22 * s)
    g = QRadialGradient(QPointF(24 * s, 12 * s), 34 * s)
    g.setColorAt(0, QColor(255, 255, 255, 110))
    g.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(g)
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 22 * s, 22 * s)
    # 影
    p.setBrush(QColor(0, 80, 0, 45))
    p.drawRoundedRect(QRectF(19 * s, 15 * s, 27 * s, 41 * s), 9 * s, 9 * s)
    _page(p, s, 18, 11, 27, 41, 9, curl=False, line_color=GREEN)
    p.end()
    return pm


def cand4(size):
    """しるし: 緑のまるに白い太い「P」"""
    pm, p, s = _pm(size)
    p.setBrush(_grad(s))
    p.drawEllipse(QRectF(2 * s, 2 * s, 60 * s, 60 * s))
    p.setPen(WHITE)
    f = QFont("Segoe UI", 1)
    f.setBold(True)
    f.setPixelSize(max(6, int(40 * s)))
    p.setFont(f)
    p.drawText(QRectF(0, 3 * s, 64 * s, 60 * s), int(Qt.AlignmentFlag.AlignCenter), "P")
    p.end()
    return pm


def cand5(size):
    """ふち付きまる: 緑のまるに白い輪、まんなかに小さな紙（シンプル）"""
    pm, p, s = _pm(size)
    p.setBrush(_grad(s))
    p.drawEllipse(QRectF(2 * s, 2 * s, 60 * s, 60 * s))
    if size >= 24:
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QColor(255, 255, 255, 190))
        pen = p.pen()
        pen.setWidthF(2.2 * s)
        p.setPen(pen)
        p.drawEllipse(QRectF(6.5 * s, 6.5 * s, 51 * s, 51 * s))
        p.setPen(Qt.PenStyle.NoPen)
    _page(p, s, 22, 16, 20, 32, 5, lines=False)
    p.setBrush(GREEN_DARK)
    if size >= 32:
        for dy, lw in ((7, 11), (13, 11), (19, 7)):
            p.drawRoundedRect(QRectF(26 * s, (16 + dy) * s, lw * s, 2.6 * s), 1.3 * s, 1.3 * s)
    p.end()
    return pm


CANDIDATES = [("1 まる", cand1), ("2 ふわっと四角", cand2), ("3 ぷっくり", cand3),
              ("4 P のしるし", cand4), ("5 ふち付きまる", cand5)]


def sheet(path):
    cell_w, big = 200, 160
    w, h = cell_w * len(CANDIDATES), 330
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.fillRect(0, 215, w, h - 215, QColor(36, 38, 43))        # 下半分は暗い背景
    f = QFont("Segoe UI", 11)
    f.setBold(True)
    p.setFont(f)
    for i, (name, fn) in enumerate(CANDIDATES):
        x = i * cell_w
        p.drawPixmap(x + (cell_w - big) // 2, 12, fn(big * 2).scaled(big, big, Qt.AspectRatioMode.KeepAspectRatio,
                                                                      Qt.TransformationMode.SmoothTransformation))
        p.setPen(QColor(30, 30, 30))
        p.drawText(QRectF(x, 178, cell_w, 24), int(Qt.AlignmentFlag.AlignCenter), name)
        xx = x + 30
        for sz in (48, 32, 24, 16):
            p.drawPixmap(xx, 235, fn(sz))
            xx += sz + 10
        # 暗い背景での大きいもの
        p.drawPixmap(x + 130, 270, fn(48))
    p.end()
    img.save(path)


if __name__ == "__main__":
    app = QGuiApplication(sys.argv)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "candidates")
    os.makedirs(out, exist_ok=True)
    for i, (_n, fn) in enumerate(CANDIDATES, 1):
        fn(256).save(os.path.join(out, f"cand{i}.png"))
    sheet(os.path.join(out, "sheet.png"))
    print("wrote", out)
