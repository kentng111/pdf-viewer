"""計測: 縮尺を決めて、ページの上で長さ・面積を測る（PDF の中身は変えない。画面に重ねて表示するだけ）。

- 点はページ座標（page.rect の座標系 = pt）で持つ。1pt = 25.4/72 mm の紙の上の長さに、縮尺 N（1:N）を掛けると実際の長さ
- 縮尺は 1:N で決めるほか、図面の中の長さが分かっている2点を測って決められる（PDF が拡大・縮小されていても使える）
"""
from __future__ import annotations

import math
import re

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QLabel, QRadioButton,
                               QVBoxLayout)

MM_PER_PT = 25.4 / 72            # 紙の上の 1pt は何 mm か
TSUBO_M2 = 3.305785              # 1坪 = 約 3.3058 ㎡
PRESETS = ["1:1", "1:2", "1:5", "1:10", "1:20", "1:25", "1:30", "1:50", "1:100", "1:150", "1:200",
           "1:250", "1:300", "1:500", "1:1000", "1:2000", "1:2500", "1:5000"]
COLOR = QColor(232, 89, 12)      # 計測の線の色（オレンジ）


# ---------------------------------------------------------------- 文字 ⇔ 数値
def parse_ratio(text: str) -> float | None:
    """「1:100」「1：100」「1/100」「100」→ 100.0（1:N の N）。読めなければ None。"""
    t = (text or "").strip().translate(str.maketrans("０１２３４５６７８９：．", "0123456789:."))
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)\s*[:/]\s*)?(\d+(?:\.\d+)?)", t)
    if not m:
        return None
    left = float(m.group(1)) if m.group(1) else 1.0
    right = float(m.group(2))
    if left <= 0 or right <= 0:
        return None
    return right / left


def parse_length_mm(text: str) -> float | None:
    """「3600」「3600mm」「3.6m」「360cm」→ mm。単位なしは mm。読めなければ None。"""
    t = (text or "").strip().lower().replace(",", "").replace("，", "")
    t = t.translate(str.maketrans("０１２３４５６７８９．", "0123456789."))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(mm|cm|m|ミリ|センチ|メートル)?", t)
    if not m:
        return None
    v = float(m.group(1))
    unit = {"cm": 10, "センチ": 10, "m": 1000, "メートル": 1000}.get(m.group(2) or "mm", 1)
    return v * unit if v > 0 else None


def fmt_length(mm: float) -> str:
    """実際の長さを読みやすく。1m 以上は m も添える。"""
    if mm >= 1000:
        return f"{mm:,.0f} mm（{mm / 1000:,.2f} m）"
    return f"{mm:,.1f} mm"


def fmt_area(mm2: float) -> str:
    """実際の面積を ㎡ と坪で。"""
    m2 = mm2 / 1e6
    if m2 >= 0.01:
        return f"{m2:,.2f} ㎡（{m2 / TSUBO_M2:,.2f} 坪）"
    return f"{mm2:,.0f} mm²"


# ---------------------------------------------------------------- 計算
def polyline_length(pts) -> float:
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def polygon_area(pts) -> float:
    """多角形の面積（靴ひも公式）。"""
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for k in range(n):
        x1, y1 = pts[k]
        x2, y2 = pts[(k + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def snap_angle(a, b) -> tuple[float, float]:
    """a から見て b を、いちばん近い 45° 刻みの向きに寄せる（Shift を押しているとき）。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    r = math.hypot(dx, dy)
    if r == 0:
        return b
    ang = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
    return a[0] + r * math.cos(ang), a[1] + r * math.sin(ang)


class Measurements:
    """ページ上の計測結果と、今測っている途中の点。縮尺も持つ。"""
    MIN_POINTS = {"length": 2, "area": 3}

    def __init__(self):
        self.mm_per_pt: float | None = None     # 実際の mm / ページの 1pt（None = 縮尺が未設定）
        self.label = ""
        self.items: list[dict] = []             # 測り終えたもの {"page", "mode", "pts"}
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

    def finish(self) -> dict | None:
        """途中のものを確定して返す。点が足りなければ捨てて None。"""
        c, self.cur, self.hover = self.cur, None, None
        if not c or len(c["pts"]) < self.MIN_POINTS[c["mode"]]:
            return None
        self.items.append(c)
        return c

    def clear(self) -> None:
        self.items.clear()
        self.cancel()

    # ---- 文字
    def value_text(self, item: dict, extra=None) -> str:
        """1つの計測結果の文字。縮尺が未設定なら紙の上の寸法。extra は途中の仮の点。"""
        pts = list(item["pts"]) + ([extra] if extra else [])
        if item["mode"] == "length":
            v = polyline_length(pts)
            r = self.real_length(v)
            return fmt_length(r) if r is not None else f"紙上 {v * MM_PER_PT:,.1f} mm"
        v = polygon_area(pts)
        r = self.real_area(v)
        return fmt_area(r) if r is not None else f"紙上 {v * MM_PER_PT ** 2:,.0f} mm²"

    def total_text(self, mode: str) -> str:
        """同じ種類の合計（2件以上のとき）。"""
        items = [i for i in self.items if i["mode"] == mode]
        if len(items) < 2 or self.mm_per_pt is None:
            return ""
        if mode == "length":
            return f"合計 {fmt_length(sum(polyline_length(i['pts']) for i in items) * self.mm_per_pt)}（{len(items)} か所）"
        return f"合計 {fmt_area(sum(polygon_area(i['pts']) for i in items) * self.mm_per_pt ** 2)}（{len(items)} か所）"

    # ---- 描画
    def paint(self, p: QPainter, page: int, to_view, line_px: float = 2.0) -> None:
        """page のページにある計測を描く。to_view(x, y) = ページ座標 → 画面の座標（QPointF）。"""
        for it in self.items:
            if it["page"] == page:
                self._paint_one(p, it, to_view, None, line_px, False)
        c = self.cur
        if c and c["page"] == page:
            self._paint_one(p, c, to_view, self.hover, line_px, True)

    def _paint_one(self, p, it, to_view, hover, line_px, active) -> None:
        pts = list(it["pts"])
        shown = pts + ([hover] if hover is not None else [])
        if not shown:
            return
        vp = [to_view(*q) for q in shown]
        p.setBrush(Qt.BrushStyle.NoBrush)
        pen = QPen(COLOR, line_px)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        if it["mode"] == "area" and len(vp) >= 3:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(COLOR.red(), COLOR.green(), COLOR.blue(), 45))
            p.drawPolygon(QPolygonF(vp))
            p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        closed = it["mode"] == "area" and (not active or len(vp) >= 3)
        for a, b in zip(vp, vp[1:]):
            p.drawLine(a, b)
        if closed and len(vp) >= 3:
            if active:
                p.setPen(QPen(COLOR, max(1.0, line_px * 0.6), Qt.PenStyle.DashLine))
            p.drawLine(vp[-1], vp[0])
        p.setPen(QPen(COLOR, 1.5))
        p.setBrush(QColor(255, 255, 255))
        for q in vp[:len(pts)]:
            p.drawEllipse(q, 3.5, 3.5)
        if len(shown) < self.MIN_POINTS[it["mode"]] and not active:
            return
        text = self.value_text(it, hover)
        if self.mm_per_pt is None:
            text += "（縮尺が未設定）"
        if it["mode"] == "area" and len(vp) >= 3:
            at = QPointF(sum(q.x() for q in vp) / len(vp), sum(q.y() for q in vp) / len(vp))
        elif len(vp) >= 2:
            at = (vp[-1] + vp[-2]) / 2 if len(vp) == 2 else vp[-1]
        else:
            return
        self._label(p, at, text)

    @staticmethod
    def _label(p: QPainter, at: QPointF, text: str) -> None:
        f = QFont(p.font())
        f.setPointSizeF(max(f.pointSizeF(), 9.5))
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetricsF(f)
        w, h = fm.horizontalAdvance(text) + 12, fm.height() + 6
        box = QRectF(at.x() - w / 2, at.y() - h - 8, w, h)
        p.setPen(QPen(COLOR, 1.2))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(box, 4, 4)
        p.setPen(QColor(150, 50, 0))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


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
