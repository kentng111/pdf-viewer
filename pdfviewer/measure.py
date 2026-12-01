"""計測: 縮尺を決めて、ページの上で長さ・面積を測る。

測り終えた結果は「距離」「面積」の注釈になる（document.py / annots.py。PDF に書かれ、あとから点を動かせる）。
ここは、縮尺と今測っている途中の点・その描画・縮尺の設定画面だけを持つ。計算は measure_calc.py。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QLabel, QRadioButton,
                               QVBoxLayout)

from .measure_calc import (MM_PER_PT, PRESETS, TSUBO_M2, fmt_area, fmt_length, parse_length_mm,  # noqa: F401
                           parse_ratio, polygon_area, polyline_length, snap_angle, value_text)

COLOR = QColor(232, 89, 12)      # 計測の線の初期の色（オレンジ）


def label_box(p: QPainter, at: QPointF, text: str, color: QColor = COLOR) -> None:
    """結果の文字を、at の上に白い札で描く。"""
    f = QFont(p.font())
    f.setPointSizeF(max(f.pointSizeF(), 9.5))
    f.setBold(True)
    p.setFont(f)
    fm = QFontMetricsF(f)
    w, h = fm.horizontalAdvance(text) + 12, fm.height() + 6
    box = QRectF(at.x() - w / 2, at.y() - h - 8, w, h)
    p.setPen(QPen(color, 1.2))
    p.setBrush(QColor(255, 255, 255, 235))
    p.drawRoundedRect(box, 4, 4)
    p.setPen(color.darker(170))
    p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class Measurements:
    """縮尺と、今測っている途中の点（測り終えたものは注釈になるので、ここには残らない）。"""
    MIN_POINTS = {"length": 2, "area": 3}

    def __init__(self):
        self.mm_per_pt: float | None = None     # 実際の mm / ページの 1pt（None = 縮尺が未設定）
        self.label = ""
        self.color = QColor(COLOR)              # 測っている途中の線の色（注釈の色に合わせる）
        self.cur: dict | None = None            # 今測っている途中 {"page", "mode", "pts"}
        self.hover: tuple[float, float] | None = None
        self.calibrating = False                # True のあいだは、2点を測って縮尺を決める

    # ---- 縮尺
    def set_scale(self, mm_per_pt: float | None, label: str = "") -> None:
        self.mm_per_pt = mm_per_pt if mm_per_pt and mm_per_pt > 0 else None
        self.label = label if self.mm_per_pt else ""

    def set_ratio(self, n: float) -> None:
        self.set_scale(MM_PER_PT * n, f"1:{n:g}")

    def real_length(self, pt: float) -> float | None:
        return None if self.mm_per_pt is None else pt * self.mm_per_pt

    def real_area(self, pt2: float) -> float | None:
        return None if self.mm_per_pt is None else pt2 * self.mm_per_pt ** 2

    # ---- 点を打つ
    def add_point(self, page: int, pt: tuple[float, float], mode: str) -> bool:
        """点を足す。別のページ・別の種類を測っている途中なら、そのまま続けるため False。"""
        if self.cur is not None and (self.cur["page"] != page or self.cur["mode"] != mode):
            return False
        if self.cur is None:
            self.cur = {"page": page, "mode": mode, "pts": []}
        self.cur["pts"].append(pt)
        return True

    def undo_point(self) -> None:
        if self.cur:
            self.cur["pts"].pop()
            if not self.cur["pts"]:
                self.cur = None

    def cancel(self) -> None:
        self.cur = None
        self.hover = None
        self.calibrating = False

    clear = cancel

    def finish(self) -> dict | None:
        """途中のものを取り出して返す（注釈にするのは呼び出し側）。点が足りなければ捨てて None。"""
        c, self.cur, self.hover = self.cur, None, None
        if not c or len(c["pts"]) < self.MIN_POINTS[c["mode"]]:
            return None
        return c

    # ---- 文字
    def value_text(self, item: dict, extra=None) -> str:
        """1つの計測結果の文字。縮尺が未設定なら紙の上の寸法。extra は途中の仮の点。"""
        pts = list(item["pts"]) + ([extra] if extra else [])
        return value_text(item["mode"], pts, self.mm_per_pt)

    # ---- 描画（測っている途中のものだけ）
    def paint(self, p: QPainter, page: int, to_view, line_px: float = 2.0) -> None:
        """page のページで測っている途中を描く。to_view(x, y) = ページ座標 → 画面の座標（QPointF）。"""
        c = self.cur
        if c and c["page"] == page:
            self._paint_one(p, c, to_view, self.hover, line_px)

    def _paint_one(self, p, it, to_view, hover, line_px) -> None:
        pts = list(it["pts"])
        shown = pts + ([hover] if hover is not None else [])
        if not shown:
            return
        col = self.color
        vp = [to_view(*q) for q in shown]
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(col, line_px)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if it["mode"] == "area" and len(vp) >= 3:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 45))
            p.drawPolygon(QPolygonF(vp))
            p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        for a, b in zip(vp, vp[1:]):
            p.drawLine(a, b)
        if it["mode"] == "area" and len(vp) >= 3:      # 閉じる線は破線
            p.setPen(QPen(col, max(1.0, line_px * 0.6), Qt.PenStyle.DashLine))
            p.drawLine(vp[-1], vp[0])
        p.setPen(QPen(col, 1.5))
        p.setBrush(QColor(255, 255, 255))
        for q in vp[:len(pts)]:
            p.drawEllipse(q, 3.5, 3.5)
        text = self.value_text(it, hover)
        if self.mm_per_pt is None:
            text += "（縮尺が未設定）"
        if it["mode"] == "area" and len(vp) >= 3:
            at = QPointF(sum(q.x() for q in vp) / len(vp), sum(q.y() for q in vp) / len(vp))
        elif len(vp) >= 2:
            at = (vp[-1] + vp[-2]) / 2 if len(vp) == 2 else vp[-1]
        else:
            return
        label_box(p, at, text, col)


# ---------------------------------------------------------------- 縮尺の設定画面
class ScaleDialog(QDialog):
    """縮尺の決め方を選ぶ。ratio が決まれば choice == "ratio"、2点を測るなら "calibrate"。"""

    def __init__(self, current_label: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("縮尺の設定")
        self.choice = ""
        self.ratio = 0.0
        lay = QVBoxLayout(self)
        cur = QLabel(f"今の縮尺: {current_label}" if current_label else "今の縮尺: 未設定")
        lay.addWidget(cur)
        self.r_ratio = QRadioButton("縮尺（1:N）で決める")
        self.r_ratio.setChecked(True)
        lay.addWidget(self.r_ratio)
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.addItems(PRESETS)
        self.combo.setCurrentText(current_label if current_label.startswith("1:") and
                                  parse_ratio(current_label) else "1:100")
        lay.addWidget(self.combo)
        note = QLabel("図面の用紙の大きさのまま（100%）の PDF のときに使えます。\n"
                      "拡大・縮小された PDF や縮尺が分からないときは、下の方法にしてください。")
        note.setWordWrap(True)
        lay.addWidget(note)
        self.r_cal = QRadioButton("図面の中の、長さが分かる2か所をクリックして決める（寸法線など）")
        lay.addWidget(self.r_cal)
        self.combo.editTextChanged.connect(lambda _t: self.r_ratio.setChecked(True))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _ok(self):
        if self.r_cal.isChecked():
            self.choice = "calibrate"
            return self.accept()
        n = parse_ratio(self.combo.currentText())
        if n is None:
            self.combo.setFocus()
            self.combo.lineEdit().selectAll()
            return
        self.choice, self.ratio = "ratio", n
        self.accept()
