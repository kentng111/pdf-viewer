"""計測の計算と文字の整形（UI 非依存。注釈の作成・書き出しからも使う）。

- 点はページ座標（pt）で持つ。1pt = 25.4/72 mm の紙の上の長さに、縮尺 N（1:N）を掛けると実際の長さ
"""
from __future__ import annotations

import math
import re

MM_PER_PT = 25.4 / 72            # 紙の上の 1pt は何 mm か
TSUBO_M2 = 3.305785              # 1坪 = 約 3.3058 ㎡
PRESETS = ["1:1", "1:2", "1:5", "1:10", "1:20", "1:25", "1:30", "1:50", "1:100", "1:150", "1:200",
           "1:250", "1:300", "1:500", "1:1000", "1:2000", "1:2500", "1:5000"]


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


SNAP_DEG = 15                    # Shift を押しているときの角度の刻み


def snap_angle(a, b, step_deg: float = SNAP_DEG) -> tuple[float, float]:
    """a から見て b を、いちばん近い 15° 刻みの向きに寄せる（Shift を押しているとき）。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    r = math.hypot(dx, dy)
    if r == 0:
        return b
    step = math.radians(step_deg)
    ang = round(math.atan2(dy, dx) / step) * step
    return a[0] + r * math.cos(ang), a[1] + r * math.sin(ang)


def value_text(mode: str, pts, mm_per_pt: float | None) -> str:
    """計測結果の文字。mode は "length" / "area"。縮尺が未設定（None / 0）なら紙の上の寸法。"""
    scale = mm_per_pt if mm_per_pt and mm_per_pt > 0 else None
    if mode == "length":
        v = polyline_length(pts)
        return fmt_length(v * scale) if scale else f"紙上 {v * MM_PER_PT:,.1f} mm"
    v = polygon_area(pts)
    return fmt_area(v * scale ** 2) if scale else f"紙上 {v * MM_PER_PT ** 2:,.0f} mm²"


def total_text(mode: str, point_lists, mm_per_pt: float | None) -> str:
    """同じ種類の合計（2件以上で縮尺があるときだけ）。"""
    lists = list(point_lists)
    if len(lists) < 2 or not mm_per_pt or mm_per_pt <= 0:
        return ""
    if mode == "length":
        return f"合計 {fmt_length(sum(polyline_length(p) for p in lists) * mm_per_pt)}（{len(lists)} か所）"
    return f"合計 {fmt_area(sum(polygon_area(p) for p in lists) * mm_per_pt ** 2)}（{len(lists)} か所）"


def label_anchor(mode: str, pts):
    """結果の文字を置く位置（ページ座標）。面積は重心の平均、長さは最後の線分の中点（2点なら中点）。"""
    if not pts:
        return None
    if mode == "area" and len(pts) >= 3:
        return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    if len(pts) >= 2:
        a, b = pts[-2], pts[-1]
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) if len(pts) == 2 else tuple(b)
    return None


def square_corner(a, b) -> tuple[float, float]:
    """a を固定した対角 b を、縦横が同じ長さ（正方形・正円）になる位置に寄せる。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = max(abs(dx), abs(dy))
    return a[0] + (n if dx >= 0 else -n), a[1] + (n if dy >= 0 else -n)
