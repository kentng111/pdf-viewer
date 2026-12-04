"""アプリで使う自作アイコン（テーマにない機能の分）をコードで描く。

make(name, color) で QIcon を返す。色はテーマの文字色を渡すとライト/ダーク両方で見やすい。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

ACCENT = QColor(31, 120, 230)
RED = QColor(210, 40, 40)


def _page(p, x, y, w, h, fill=None):
    """右上が折れた紙。"""
    path = QPainterPath()
    f = min(w, h) * 0.3
    path.moveTo(x, y)
    path.lineTo(x + w - f, y)
    path.lineTo(x + w, y + f)
    path.lineTo(x + w, y + h)
    path.lineTo(x, y + h)
    path.closeSubpath()
    if fill is not None:
        p.fillPath(path, fill)
    p.drawPath(path)


def _arrow(p, x1, y1, x2, y2, head=5):
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    import math
    a = math.atan2(y2 - y1, x2 - x1)
    for s in (2.6, -2.6):
        p.drawLine(QPointF(x2, y2), QPointF(x2 - head * math.cos(a + s / 2.2), y2 - head * math.sin(a + s / 2.2)))


def _text(p, rect, s, px=12, bold=True):
    f = QFont(p.font())
    f.setPixelSize(px)
    f.setBold(bold)
    p.setFont(f)
    p.drawText(QRectF(*rect), Qt.AlignmentFlag.AlignCenter, s)


def _draw(p: QPainter, name: str, c: QColor):
    pen = QPen(c, 2.0)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    n = name
    # ---- ツール
    if n == "hand":
        for x, top in ((9, 9), (14, 5), (19, 6), (24, 10)):
            p.drawLine(x, top, x, 18)
        p.drawArc(6, 10, 22, 20, 180 * 16, 180 * 16)
        p.drawLine(6, 20, 3, 15)
    elif n == "text":
        p.drawLine(16, 6, 16, 26)
        p.drawLine(11, 5, 21, 5)
        p.drawLine(11, 27, 21, 27)
    elif n == "area":
        p.setPen(QPen(c, 2.0, Qt.PenStyle.DashLine))
        p.drawRect(5, 7, 22, 18)
    elif n == "highlight":
        p.fillRect(4, 14, 24, 10, QColor(255, 220, 40, 200))
        p.drawLine(6, 20, 26, 20)
    elif n in ("underline", "strikeout"):
        _text(p, (0, 0, 32, 28), "U" if n == "underline" else "S", 20)
        y = 27 if n == "underline" else 15
        p.setPen(QPen(RED, 2.4))
        p.drawLine(7, y, 25, y)
    elif n == "note":
        p.drawRect(6, 6, 20, 18)
        p.drawLine(10, 24, 10, 29)
        p.drawLine(10, 29, 15, 24)
        p.drawLine(10, 12, 22, 12)
        p.drawLine(10, 17, 19, 17)
    elif n == "freetext":
        p.setPen(QPen(c, 1.4, Qt.PenStyle.DashLine))
        p.drawRect(4, 6, 24, 20)
        p.setPen(QPen(c, 2.4))
        p.drawLine(11, 11, 21, 11)
        p.drawLine(16, 11, 16, 22)
    elif n == "rect":
        p.drawRect(6, 8, 20, 16)
    elif n == "circle":
        p.drawEllipse(6, 7, 20, 18)
    elif n == "line":
        p.drawLine(6, 26, 26, 6)
    elif n == "arrow":
        _arrow(p, 6, 26, 25, 7, 8)
    elif n == "ink":
        path = QPainterPath()
        path.moveTo(4, 22)
        path.cubicTo(9, 6, 14, 30, 19, 14)
        path.cubicTo(22, 6, 26, 12, 28, 18)
        p.drawPath(path)
    elif n == "stamp":
        p.setPen(QPen(RED, 2.2))
        p.drawRoundedRect(4, 9, 24, 15, 4, 4)
        _text(p, (4, 9, 24, 15), "印", 10)
    elif n == "eye":
        path = QPainterPath()
        path.moveTo(3, 16)
        path.quadTo(16, 3, 29, 16)
        path.quadTo(16, 29, 3, 16)
        p.drawPath(path)
        p.setBrush(c)
        p.drawEllipse(12, 12, 8, 8)
    elif n == "list":
        for y in (8, 16, 24):
            p.drawEllipse(5, y - 1, 3, 3)
            p.drawLine(12, y, 27, y)
    # ---- ファイル・ページ
    elif n == "extract":
        _page(p, 4, 4, 16, 22)
        _arrow(p, 14, 18, 28, 18, 5)
    elif n == "split":
        _page(p, 3, 5, 11, 16)
        _page(p, 18, 11, 11, 16)
        p.setPen(QPen(c, 1.4, Qt.PenStyle.DashLine))
        p.drawLine(16, 3, 16, 29)
    elif n == "merge":
        _page(p, 3, 4, 11, 15)
        _page(p, 18, 4, 11, 15)
        _arrow(p, 9, 21, 15, 28, 4)
        _arrow(p, 23, 21, 17, 28, 4)
    elif n == "compress":
        _page(p, 9, 8, 14, 18)
        _arrow(p, 16, 2, 16, 8, 4)
        _arrow(p, 16, 31, 16, 26, 4)
    elif n == "settings":
        p.drawEllipse(11, 11, 10, 10)
        import math
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(16 + 8 * math.cos(a), 16 + 8 * math.sin(a)),
                       QPointF(16 + 12 * math.cos(a), 16 + 12 * math.sin(a)))
    elif n == "find_next" or n == "find_prev":
        p.drawEllipse(4, 4, 14, 14)
        p.drawLine(16, 16, 21, 21)
        if n == "find_next":
            _arrow(p, 20, 26, 29, 26, 4)
        else:
            _arrow(p, 29, 26, 20, 26, 4)
    elif n == "dup":
        _page(p, 4, 3, 15, 19)
        _page(p, 12, 10, 15, 19, QColor(c.red(), c.green(), c.blue(), 40))
    elif n in ("ins_before", "ins_after"):
        _page(p, 8, 8, 16, 20)
        p.setPen(QPen(ACCENT, 2.4))
        y = 4 if n == "ins_before" else 30
        p.drawLine(4, y, 28, y)
    elif n == "replace":
        _page(p, 3, 6, 12, 16)
        _page(p, 17, 10, 12, 16)
        p.drawArc(8, 0, 16, 12, 30 * 16, 120 * 16)
        _arrow(p, 22, 4, 24, 7, 3)
    elif n in ("gray", "gray_all"):
        p.setBrush(QColor(140, 140, 140))
        p.drawEllipse(6, 6, 20, 20)
        p.setBrush(QColor(230, 230, 230))
        p.drawPie(6, 6, 20, 20, 90 * 16, 180 * 16)
    elif n == "sign":
        _page(p, 4, 3, 17, 22)
        p.setPen(QPen(c, 2))
        p.drawLine(8, 10, 16, 10)
        p.drawLine(8, 14, 14, 14)
        p.drawArc(14, 17, 8, 5, 0, 180 * 16)
        p.drawLine(15, 22, 28, 12)
    elif n == "ocr":
        _page(p, 5, 3, 16, 22)
        p.setPen(QPen(c, 2))
        p.drawLine(9, 10, 17, 10)
        p.drawLine(9, 14, 17, 14)
        p.drawLine(9, 18, 14, 18)
        p.drawEllipse(17, 17, 8, 8)
        p.drawLine(23, 23, 28, 28)
    elif n in ("select_all", "select_range"):
        p.setPen(QPen(c, 1.6, Qt.PenStyle.DashLine))
        p.drawRect(3, 3, 26, 26)
        p.setPen(QPen(c, 2))
        if n == "select_all":
            p.drawRect(9, 9, 14, 14)
        else:
            _text(p, (3, 3, 26, 26), "1-5", 10)
    elif n == "add_bookmark" or n == "outline":
        path = QPainterPath()
        path.moveTo(9, 4)
        path.lineTo(23, 4)
        path.lineTo(23, 28)
        path.lineTo(16, 22)
        path.lineTo(9, 28)
        path.closeSubpath()
        p.drawPath(path)
        if n == "add_bookmark":
            p.setPen(QPen(ACCENT, 2.4))
            p.drawLine(24, 6, 30, 6)
            p.drawLine(27, 3, 27, 9)
    # ---- 表示
    elif n == "fit_page":
        _page(p, 9, 5, 14, 22)
        for x1, y1, x2, y2 in ((2, 2, 7, 2), (2, 2, 2, 7), (30, 30, 25, 30), (30, 30, 30, 25)):
            p.drawLine(x1, y1, x2, y2)
    elif n == "actual":
        _text(p, (0, 0, 32, 32), "1:1", 12)
    elif n == "sidebar":
        p.drawRect(3, 5, 26, 22)
        p.drawLine(11, 5, 11, 27)
    elif n in ("next_tab", "prev_tab"):
        p.drawRect(3, 10, 26, 17)
        p.drawLine(3, 10, 3, 6)
        p.drawLine(3, 6, 13, 6)
        p.drawLine(13, 6, 15, 10)
        if n == "next_tab":
            _arrow(p, 10, 19, 22, 19, 4)
        else:
            _arrow(p, 22, 19, 10, 19, 4)
    elif n in ("tb_icon", "tb_text"):
        p.drawRect(3, 9, 12, 12)
        if n == "tb_text":
            for y in (12, 18):
                p.drawLine(18, y, 29, y)
    elif n in ("icon_small", "icon_large"):
        s = 8 if n == "icon_small" else 18
        p.drawRect(int(16 - s / 2), int(16 - s / 2), s, s)
    elif n in ("theme_system", "theme_light", "theme_dark"):
        if n == "theme_light":
            p.drawEllipse(10, 10, 12, 12)
            import math
            for k in range(8):
                a = k * math.pi / 4
                p.drawLine(QPointF(16 + 9 * math.cos(a), 16 + 9 * math.sin(a)),
                           QPointF(16 + 13 * math.cos(a), 16 + 13 * math.sin(a)))
        elif n == "theme_dark":
            path = QPainterPath()
            path.addEllipse(6, 6, 20, 20)
            cut = QPainterPath()
            cut.addEllipse(12, 2, 20, 20)
            p.setBrush(c)
            p.drawPath(path.subtracted(cut))
        else:
            p.drawRect(3, 6, 26, 17)
            p.drawLine(11, 27, 21, 27)
            p.drawLine(16, 23, 16, 27)
    elif n == "single":
        _page(p, 9, 4, 14, 24)
    elif n == "continuous":
        _page(p, 9, 1, 14, 13)
        _page(p, 9, 18, 14, 13)
    elif n == "facing":
        _page(p, 2, 6, 13, 19)
        _page(p, 17, 6, 13, 19)
    elif n == "facing_cont":
        for x in (2, 17):
            _page(p, x, 1, 13, 12)
            _page(p, x, 18, 13, 12)
    elif n == "cover":
        _page(p, 10, 2, 12, 12)
        _page(p, 3, 18, 12, 12)
        _page(p, 17, 18, 12, 12)
    elif n == "rtl":
        _page(p, 2, 8, 12, 17)
        _page(p, 18, 8, 12, 17)
        _arrow(p, 26, 4, 6, 4, 4)
    elif n in ("vrot_cw", "vrot_ccw"):
        p.drawArc(6, 6, 20, 20, 40 * 16, 280 * 16)
        if n == "vrot_cw":
            _arrow(p, 22, 8, 25, 10, 5)
        else:
            _arrow(p, 10, 8, 7, 10, 5)
        p.drawEllipse(14, 14, 4, 4)
    elif n.startswith("color_"):
        bg, fg = {"color_normal": (QColor(255, 255, 255), QColor(0, 0, 0)),
                  "color_dark": (QColor(31, 33, 37), QColor(214, 216, 220)),
                  "color_invert": (QColor(0, 0, 0), QColor(255, 255, 255)),
                  "color_sepia": (QColor(244, 236, 216), QColor(59, 47, 32))}[n]
        p.setPen(QPen(QColor(128, 128, 128), 1.4))
        _page(p, 6, 3, 20, 26, bg)
        p.setPen(QPen(fg, 2))
        for y in (12, 17, 22):
            p.drawLine(10, y, 21, y)
    elif n == "exit_full":
        for x1, y1, x2, y2 in ((4, 12, 12, 12), (12, 4, 12, 12), (28, 20, 20, 20), (20, 28, 20, 20)):
            p.drawLine(x1, y1, x2, y2)
    elif n == "present_cur":
        p.drawRect(3, 5, 26, 18)
        p.setBrush(c)
        p.drawPolygon(QPolygonF([QPointF(13, 9), QPointF(21, 14), QPointF(13, 19)]))
        p.drawLine(16, 23, 16, 28)
    elif n == "navigator":
        p.drawRect(3, 3, 26, 26)
        p.setPen(QPen(ACCENT, 2.2))
        p.drawRect(15, 15, 10, 8)
    elif n == "toolbar_custom":
        p.drawRect(3, 6, 26, 9)
        for x in (7, 13, 19):
            p.drawRect(x, 9, 3, 3)
        _arrow(p, 10, 27, 22, 20, 4)
    elif n == "annot_color":
        for k, col in enumerate((QColor(230, 60, 60), QColor(60, 160, 60), QColor(60, 110, 230))):
            p.setBrush(col)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(4 + k * 8, 10 if k != 1 else 4, 13, 13)
    elif n == "stamp_custom":
        p.setPen(QPen(RED, 2.2))
        p.drawRoundedRect(3, 8, 20, 14, 3, 3)
        p.setPen(QPen(c, 2))
        p.drawLine(22, 26, 29, 19)
        p.drawLine(25, 16, 30, 21)
    elif n == "stamp_image":
        p.drawRect(3, 6, 26, 20)
        p.drawEllipse(8, 10, 5, 5)
        p.drawPolyline(QPolygonF([QPointF(5, 24), QPointF(13, 17), QPointF(18, 21), QPointF(23, 15), QPointF(28, 22)]))
    elif n == "stamp_date":
        p.drawRect(4, 6, 24, 22)
        p.drawLine(4, 12, 28, 12)
        _text(p, (4, 12, 24, 16), "14", 10)
    elif n == "annot_toolbar":
        p.drawRect(3, 4, 26, 8)
        p.drawRect(3, 18, 26, 8)
        p.setPen(QPen(RED, 2))
        p.drawLine(7, 22, 12, 22)
    elif n == "line_ends":
        p.drawLine(5, 16, 27, 16)
        p.setBrush(c)
        p.drawEllipse(3, 13, 6, 6)
        p.drawPolygon(QPolygonF([QPointF(22, 11), QPointF(29, 16), QPointF(22, 21)]))
    elif n == "theme_toggle":          # 左半分が白抜き・右半分が塗りの丸（ライト / ダーク）
        p.drawEllipse(6, 6, 20, 20)
        half = QPainterPath()
        half.moveTo(16, 6)
        half.arcTo(6, 6, 20, 20, 90, -180)
        half.closeSubpath()
        p.setBrush(c)
        p.drawPath(half)
    elif n == "shortcuts":
        p.drawRoundedRect(3, 8, 26, 16, 3, 3)
        for x in (7, 12, 17, 22):
            p.drawRect(x, 12, 3, 3)
        p.drawLine(9, 19, 23, 19)
    elif n == "palette":
        p.drawRoundedRect(3, 5, 26, 22, 3, 3)
        _text(p, (3, 5, 26, 22), ">_", 12)
    elif n == "compare":
        _page(p, 3, 4, 12, 18)
        _page(p, 17, 10, 12, 18)
        p.setPen(QPen(RED, 2))
        p.drawLine(19, 17, 27, 17)
        p.drawLine(5, 11, 13, 11)
    elif n == "blank_page":
        _page(p, 7, 4, 18, 24)
        p.setPen(QPen(ACCENT, 2.4))
        p.drawLine(24, 22, 30, 22)
        p.drawLine(27, 19, 27, 25)
    elif n == "image_page":
        _page(p, 5, 3, 22, 26)
        p.drawEllipse(10, 9, 4, 4)
        p.drawPolyline(QPolygonF([QPointF(8, 25), QPointF(14, 17), QPointF(18, 21), QPointF(21, 18), QPointF(25, 25)]))
    elif n == "image_pdf":
        p.drawRect(2, 5, 14, 12)
        p.drawPolyline(QPolygonF([QPointF(3, 16), QPointF(8, 11), QPointF(15, 16)]))
        _arrow(p, 17, 11, 22, 11, 3)
        _page(p, 21, 12, 9, 14)
    elif n == "duplex":
        _page(p, 3, 4, 11, 15)
        _page(p, 18, 4, 11, 15)
        _text(p, (3, 4, 11, 15), "表", 8)
        _text(p, (18, 4, 11, 15), "裏", 8)
        p.drawArc(6, 18, 20, 12, 200 * 16, 140 * 16)
        _arrow(p, 23, 27, 25, 24, 3)
    elif n == "reverse":
        _arrow(p, 6, 10, 26, 10, 4)
        _arrow(p, 26, 22, 6, 22, 4)
    elif n in ("prev_file", "next_file"):
        _page(p, 10, 5, 13, 18)
        if n == "next_file":
            _arrow(p, 18, 27, 30, 27, 4)
        else:
            _arrow(p, 14, 27, 2, 27, 4)
    elif n == "export_images":
        _page(p, 3, 4, 13, 18)
        _arrow(p, 15, 13, 21, 13, 3)
        p.drawRect(20, 8, 10, 10)
        p.drawPolyline(QPolygonF([QPointF(20, 17), QPointF(24, 13), QPointF(30, 17)]))
    elif n == "extract_images":
        p.drawRect(4, 4, 18, 14)
        p.drawEllipse(8, 7, 4, 4)
        p.drawPolyline(QPolygonF([QPointF(5, 17), QPointF(11, 12), QPointF(15, 15), QPointF(21, 10)]))
        _arrow(p, 22, 20, 28, 28, 4)
    elif n == "attachment":
        path = QPainterPath()
        path.moveTo(20, 9)
        path.lineTo(11, 18)
        path.cubicTo(8, 21, 11, 25, 14, 22)
        path.lineTo(24, 12)
        path.cubicTo(28, 8, 23, 3, 19, 7)
        path.lineTo(8, 18)
        path.cubicTo(3, 23, 10, 31, 16, 25)
        path.lineTo(24, 17)
        p.drawPath(path)
    elif n in ("lock", "unlock"):
        p.drawRoundedRect(7, 15, 18, 13, 2, 2)
        if n == "lock":
            p.drawArc(10, 5, 12, 16, 0, 180 * 16)
        else:
            p.drawArc(14, 3, 12, 16, 0, 180 * 16)
        p.drawEllipse(15, 20, 2, 3)
    elif n in ("flatten", "flatten_all"):
        _page(p, 6, 3, 20, 26)
        p.setPen(QPen(RED, 2))
        p.drawRect(10, 9, 9, 7)
        p.setPen(QPen(c, 2))
        _arrow(p, 15, 18, 15, 25, 3)
    elif n == "present_settings":
        p.drawRect(3, 5, 22, 15)
        p.drawLine(14, 20, 14, 25)
        p.drawEllipse(20, 18, 9, 9)
        p.drawLine(24, 16, 24, 18)
        p.drawLine(24, 27, 24, 29)
    elif n == "crop":
        p.drawLine(9, 3, 9, 23)
        p.drawLine(9, 23, 29, 23)
        p.drawLine(3, 9, 23, 9)
        p.drawLine(23, 9, 23, 29)
    elif n == "resize":
        _page(p, 3, 10, 12, 18)
        _page(p, 15, 2, 15, 22)
        _arrow(p, 10, 8, 14, 4, 3)
    elif n == "nup":
        p.drawRect(2, 6, 28, 20)
        for x in (4, 17):
            _page(p, x, 9, 11, 14)
    elif n == "page_numbers":
        _page(p, 6, 2, 20, 27)
        _text(p, (6, 18, 20, 10), "12", 9)
    elif n == "watermark":
        _page(p, 6, 2, 20, 27)
        p.setPen(QPen(QColor(150, 150, 150), 2.2))
        p.drawLine(9, 24, 23, 8)
        p.drawLine(12, 26, 25, 12)
    elif n == "fit_content":
        _page(p, 9, 3, 14, 26)
        p.setPen(QPen(ACCENT, 2))
        p.drawRect(12, 8, 8, 14)
        _arrow(p, 7, 15, 2, 15, 3)
        _arrow(p, 25, 15, 30, 15, 3)
    elif n == "redact":
        _page(p, 5, 2, 22, 28)
        p.fillRect(8, 11, 15, 4, QColor(20, 20, 20))
        p.fillRect(8, 18, 11, 4, QColor(20, 20, 20))
    elif n == "apply_redact":
        _page(p, 3, 2, 20, 26)
        p.fillRect(6, 10, 13, 4, QColor(20, 20, 20))
        p.fillRect(6, 17, 10, 4, QColor(20, 20, 20))
        p.setPen(QPen(RED, 2.6))
        p.drawLine(19, 23, 23, 27)
        p.drawLine(23, 27, 30, 18)
    elif n == "redact_hits":
        p.drawEllipse(3, 3, 14, 14)
        p.drawLine(15, 15, 20, 20)
        p.fillRect(17, 19, 13, 5, QColor(20, 20, 20))
        p.fillRect(17, 26, 9, 4, QColor(20, 20, 20))
    elif n == "whiteout":
        _page(p, 5, 2, 22, 28)
        p.setPen(QPen(QColor(150, 150, 150), 1.2, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255))
        p.drawRect(8, 11, 15, 10)
    elif n == "erase_white":
        _page(p, 5, 2, 22, 28)
        p.fillRect(8, 8, 15, 3, QColor(90, 90, 90))
        p.setPen(QPen(RED, 1.6, Qt.PenStyle.DashLine))
        p.setBrush(QColor(255, 255, 255))
        p.drawRect(8, 13, 15, 10)
        p.setPen(QPen(RED, 2.2))
        p.drawLine(11, 16, 20, 21)
        p.drawLine(20, 16, 11, 21)
    elif n == "put_text":
        _page(p, 5, 2, 22, 28)
        _text(p, (5, 7, 22, 20), "A", 15)
        p.setPen(QPen(ACCENT, 2))
        p.drawLine(9, 25, 23, 25)
    elif n == "put_image":
        _page(p, 5, 2, 22, 28)
        p.setPen(QPen(ACCENT, 1.8))
        p.drawRect(8, 10, 16, 12)
        p.drawLine(9, 21, 14, 15)
        p.drawLine(14, 15, 18, 19)
        p.drawLine(18, 19, 23, 13)
    elif n == "link":
        p.setPen(QPen(c, 2.4))
        p.drawRoundedRect(3, 12, 15, 8, 4, 4)
        p.setPen(QPen(ACCENT, 2.4))
        p.drawRoundedRect(14, 12, 15, 8, 4, 4)
    elif n == "zoom":
        p.drawEllipse(4, 4, 17, 17)
        p.setPen(QPen(c, 3.2))
        p.drawLine(19, 19, 28, 28)
        p.setPen(QPen(ACCENT, 2))
        p.drawRect(8, 8, 9, 9)
    elif n in ("fav_add", "fav_manage"):
        path = QPainterPath()
        import math
        for k in range(10):
            r = 12 if k % 2 == 0 else 5
            a = -math.pi / 2 + k * math.pi / 5
            q = QPointF(15 + r * math.cos(a), 15 + r * math.sin(a))
            path.moveTo(q) if k == 0 else path.lineTo(q)
        path.closeSubpath()
        p.setBrush(QColor(250, 190, 30))
        p.drawPath(path)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if n == "fav_add":
            p.setPen(QPen(ACCENT, 2.6))
            p.drawLine(25, 21, 25, 31)
            p.drawLine(20, 26, 30, 26)
        else:
            for y in (24, 28):
                p.drawLine(20, y, 30, y)
    elif n == "mode_page":
        _page(p, 8, 3, 16, 26)
        p.drawLine(11, 12, 21, 12)
        p.drawLine(11, 16, 21, 16)
        p.drawLine(11, 20, 18, 20)
    elif n == "mode_grid":
        for x in (4, 17):
            for y in (4, 17):
                p.drawRect(x, y, 11, 11)
    elif n == "mode_details":
        for y in (6, 13, 20, 27):
            p.drawRect(3, y - 2, 4, 4)
            p.drawLine(10, y, 29, y)
    elif n in ("new_window", "move_window"):
        p.drawRect(3, 7, 20, 18)
        p.drawLine(3, 11, 23, 11)
        p.setPen(QPen(ACCENT, 2.4))
        if n == "new_window":
            p.drawLine(25, 3, 25, 13)
            p.drawLine(20, 8, 30, 8)
        else:
            _arrow(p, 16, 20, 29, 9, 4)
    elif n == "split_view":          # 枠を左右に分けて、両側に文字の行
        p.drawRect(3, 5, 26, 22)
        p.setPen(QPen(ACCENT, 2.4))
        p.drawLine(16, 5, 16, 27)
        p.setPen(QPen(c, 1.4))
        for y in (11, 16, 21):
            p.drawLine(6, y, 13, y)
            p.drawLine(19, y, 26, y)
    elif n == "split_orient":        # 上下に分けた枠と、向きを変える矢印
        p.drawRect(3, 3, 18, 18)
        p.setPen(QPen(ACCENT, 2.2))
        p.drawLine(3, 12, 21, 12)
        p.setPen(QPen(c, 1.8))
        _arrow(p, 25, 8, 25, 28, 4)
    elif n == "split_sync":          # 2つの縦長の枠と、両方をつなぐ上下の矢印
        p.drawRect(3, 4, 10, 24)
        p.drawRect(19, 4, 10, 24)
        p.setPen(QPen(ACCENT, 2.2))
        _arrow(p, 8, 10, 8, 23, 4)
        _arrow(p, 24, 10, 24, 23, 4)
        p.drawLine(9, 16, 23, 16)
    elif n == "measure":          # 定規
        p.save()
        p.translate(16, 16)
        p.rotate(-35)
        p.drawRoundedRect(-14, -5, 28, 10, 2, 2)
        p.setPen(QPen(ACCENT, 1.6))
        for k in range(-10, 12, 5):
            p.drawLine(k, -5, k, 0 if k % 10 else 2)
        p.restore()
    elif n == "meas_scale":       # 縮尺（1:N と寸法線）
        _text(p, (2, 3, 28, 15), "1:N", 13)
        p.setPen(QPen(ACCENT, 2))
        p.drawLine(5, 24, 27, 24)
        p.drawLine(5, 20, 5, 28)
        p.drawLine(27, 20, 27, 28)
    elif n == "measure_area":     # 面積（多角形）
        poly = QPolygonF([QPointF(6, 22), QPointF(9, 8), QPointF(21, 5), QPointF(27, 19), QPointF(16, 27)])
        p.setBrush(QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 70))
        p.drawPolygon(poly)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif n == "meas_clear":       # 計測を消す（多角形に×）
        p.drawPolygon(QPolygonF([QPointF(5, 22), QPointF(8, 9), QPointF(19, 6), QPointF(23, 18), QPointF(14, 25)]))
        p.setPen(QPen(ACCENT, 2.4))
        p.drawLine(21, 21, 29, 29)
        p.drawLine(29, 21, 21, 29)
    elif n == "laser":            # レーザーポインター（光の点と消えていく軌跡）
        p.setPen(QPen(ACCENT, 1.6))
        p.drawLine(5, 26, 10, 21)
        p.setPen(QPen(ACCENT, 2.4))
        p.drawLine(10, 21, 16, 15)
        p.setPen(QPen(ACCENT, 3.4))
        p.drawLine(16, 15, 21, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ACCENT)
        p.drawEllipse(QPointF(24, 7), 4.5, 4.5)
        p.setBrush(Qt.BrushStyle.NoBrush)
    elif n == "tag":
        path = QPainterPath()          # 値札の形（左上に穴）
        path.moveTo(4, 6)
        path.lineTo(15, 6)
        path.lineTo(28, 19)
        path.lineTo(19, 28)
        path.lineTo(6, 15)
        path.closeSubpath()
        p.setBrush(QColor(ACCENT.red(), ACCENT.green(), ACCENT.blue(), 60))
        p.drawPath(path)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(9, 10, 4, 4)
    elif n == "quit":
        p.drawRect(4, 4, 16, 24)
        _arrow(p, 14, 16, 29, 16, 4)
    else:
        p.drawRect(6, 6, 20, 20)


def make(name: str, color: QColor) -> QIcon:
    ic = QIcon()
    for size in (32, 64):
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 32, size / 32)
        _draw(p, name, color)
        p.end()
        ic.addPixmap(pm)
    return ic
