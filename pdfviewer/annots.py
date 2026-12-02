"""注釈の作成・読み取り・変更（PyMuPDF だけを使う。UI 非依存）。

座標はすべて PDF の「回転前」のページ座標（PyMuPDF の注釈 API と同じ）。
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import pymupdf as fitz

from .measure_calc import value_text

KIND_LABELS = {
    "highlight": "ハイライト", "underline": "下線", "strikeout": "取り消し線", "note": "付箋",
    "freetext": "テキストボックス", "rect": "四角", "circle": "円", "line": "線", "arrow": "矢印",
    "ink": "ペン", "stamp": "スタンプ", "redact": "墨消しの範囲", "whiteout": "白塗り",
    "measure": "距離", "measure_area": "面積",
}
LABEL_FONTSIZE = 9.0                              # 距離・面積の札の文字の大きさ（pt）
MEASURE_KINDS = ("measure", "measure_area")     # 距離（折れ線）・面積（多角形）。点は points に並べる
MARKUP = ("highlight", "underline", "strikeout")
# PDF の注釈の種類 → (このアプリでの種類, 表示名)
TYPE_KIND = {
    fitz.PDF_ANNOT_HIGHLIGHT: "highlight", fitz.PDF_ANNOT_UNDERLINE: "underline",
    fitz.PDF_ANNOT_STRIKE_OUT: "strikeout", fitz.PDF_ANNOT_TEXT: "note",
    fitz.PDF_ANNOT_FREE_TEXT: "freetext", fitz.PDF_ANNOT_SQUARE: "rect", fitz.PDF_ANNOT_CIRCLE: "circle",
    fitz.PDF_ANNOT_LINE: "line", fitz.PDF_ANNOT_INK: "ink", fitz.PDF_ANNOT_STAMP: "stamp",
    fitz.PDF_ANNOT_REDACT: "redact",
}
SKIP_TYPES = (fitz.PDF_ANNOT_LINK, fitz.PDF_ANNOT_WIDGET, fitz.PDF_ANNOT_POPUP)
# 位置を動かせる種類（矩形で位置が決まるもの）。線は両端の座標で動かす
MOVABLE = ("note", "freetext", "rect", "circle", "stamp", "redact")
# 角のつまみで大きさを変えられる種類
RESIZABLE = ("freetext", "rect", "circle", "stamp", "ink", "redact", "whiteout")
# 線の端の形（PDF の LE_*）
LINE_ENDS = [
    (fitz.PDF_ANNOT_LE_NONE, "なし"), (fitz.PDF_ANNOT_LE_OPEN_ARROW, "矢印（開）"),
    (fitz.PDF_ANNOT_LE_CLOSED_ARROW, "矢印（塗り）"), (fitz.PDF_ANNOT_LE_R_OPEN_ARROW, "逆矢印（開）"),
    (fitz.PDF_ANNOT_LE_R_CLOSED_ARROW, "逆矢印（塗り）"), (fitz.PDF_ANNOT_LE_CIRCLE, "丸"),
    (fitz.PDF_ANNOT_LE_SQUARE, "四角"), (fitz.PDF_ANNOT_LE_DIAMOND, "ひし形"),
    (fitz.PDF_ANNOT_LE_BUTT, "縦線"), (fitz.PDF_ANNOT_LE_SLASH, "斜線"),
]


# 注釈のコピー置き場（アプリ内。タブ・文書をまたいで貼れる）。origin = (文書の id, src, index)
CLIP: dict = {"specs": [], "origin": None, "pasted": 0}

# 回転できる種類。ANGLE_KINDS は角度 angle で持つもの、あとは点を回す
ANGLE_KINDS = ("rect", "circle", "stamp", "ink")
ROTATABLE = ANGLE_KINDS + ("line", "arrow") + MEASURE_KINDS
# 線の種類（四角・円・線・矢印・ペン・距離・面積）。(名前, 線と間の長さを太さの何倍にするか)。空 = 実線
DASH_STYLES = [("実線", ()), ("破線", (4, 2)), ("長い破線", (8, 3)), ("点線", (1, 2)), ("一点鎖線", (8, 3, 1, 3))]
STYLED_KINDS = ("rect", "circle", "line", "arrow", "ink") + MEASURE_KINDS     # 線の種類・透明度を持てる種類
HEAD_ARROW_L, HEAD_ARROW_HALF = 8.8, 4.5      # MuPDF の標準の矢印（長さ・半幅は線の太さの何倍か）


def dash_array(index: int, width: float) -> list[int]:
    """線の種類の番号 → PDF の破線の指定（整数。太さに比例して長くする）。実線は空のリスト。"""
    if not 0 <= index < len(DASH_STYLES):
        return []
    k = max(float(width), 1.0)
    return [max(1, round(v * k)) for v in DASH_STYLES[index][1]]


def rotate_point_fn(deg: float, pivot: tuple):
    """pivot まわりに deg 度（y が下向きの座標で時計回り）回す関数。"""
    import math
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    px, py = pivot

    def rot(q):
        dx, dy = q[0] - px, q[1] - py
        return (px + dx * c - dy * s, py + dx * s + dy * c)
    return rot


def _rotated_corners(rect, angle: float, n_ellipse: int = 0) -> list:
    """枠 rect を中心まわりに angle 度回した輪郭の点（n_ellipse > 0 なら楕円を n 点で近似）。"""
    import math
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rot = rotate_point_fn(angle, (cx, cy))
    if n_ellipse:
        a, b = (x1 - x0) / 2, (y1 - y0) / 2
        base = [(cx + a * math.cos(2 * math.pi * k / n_ellipse), cy + b * math.sin(2 * math.pi * k / n_ellipse))
                for k in range(n_ellipse)]
    else:
        base = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [rot(q) for q in base]


def _rotated_stamp(png: bytes, rect, angle: float) -> tuple[bytes, tuple]:
    """スタンプの画像を回して (新しい PNG, 回したあとの外枠) を返す（画像の中心は rect の中心）。"""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QImage, QTransform
    img = QImage.fromData(png).convertToFormat(QImage.Format.Format_ARGB32)
    bw, bh = rect[2] - rect[0], rect[3] - rect[1]
    if bw > 0 and bh > 0:         # 枠の縦横比に合わせて伸ばしてから回す（大きさを変えたスタンプ）
        k = img.width() / bw
        img = img.scaled(max(1, round(bw * k)), max(1, round(bh * k)), Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    out = img.transformed(QTransform().rotate(angle), Qt.TransformationMode.SmoothTransformation)
    # 回したあとの外枠は、元の枠の四隅を回して求める
    pts = _rotated_corners(rect, angle)
    xs, ys = zip(*pts)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    out.save(buf, "PNG")
    return bytes(ba), (min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class AnnotSpec:
    """このアプリで追加した注釈の中身（変更できない値。元に戻すの記録にそのまま使う）。"""
    kind: str
    src: int
    index: int
    rect: tuple = (0, 0, 0, 0)          # 位置（回転前のページ座標）
    points: tuple = ()                  # 線: 2点 / ペン: 線の列 / ハイライト等: 行ごとの矩形
    color: tuple = (1.0, 0.85, 0.0)
    fill: tuple | None = None
    width: float = 1.5
    opacity: float = 1.0
    text: str = ""
    fontsize: float = 12.0
    image: bytes = b""                  # スタンプの画像（PNG）
    author: str = ""
    le_start: int = 0                   # 線・矢印の始点の形（LINE_ENDS）
    le_end: int = 0                     # 終点の形
    scale: float = 0.0                  # 距離・面積: 実際の mm / ページの 1pt（0 = 縮尺なし）
    angle: float = 0.0                  # 四角・円・スタンプ・ペン: 中心まわりの回転（度。時計回りが正）。rect・points は回す前の形
    dash: int = 0                       # 線の種類（DASH_STYLES の番号。0 = 実線）
    head: float = 1.0                   # 矢印の先の大きさ（標準 = 1.0 の何倍か）
    # テキストボックスの見た目（annot_text.py が描く）
    font: str = ""                      # フォント名（"" = 既定の Noto Sans JP）
    align: int = 0                      # 横の位置 0 左 / 1 中央 / 2 右
    valign: int = 0                     # 縦の位置 0 上 / 1 中央 / 2 下
    halo: tuple | None = None           # 縁取りの色（文字1つ1つのまわり）
    text_bg: tuple | None = None        # 文字の行だけの背景色（マーカーのように）

    def corners(self) -> list:
        """回転後の枠の四隅 [左上, 右上, 左下, 右下]（回転前のページ座標）。"""
        x0, y0, x1, y1 = self.rect
        rot = rotate_point_fn(self.angle, ((x0 + x1) / 2, (y0 + y1) / 2))
        return [rot(q) for q in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]

    def rotated(self, deg: float, pivot: tuple | None = None) -> "AnnotSpec":
        """pivot（回転前のページ座標。省略で注釈の中心）のまわりに deg 度（時計回り）回した注釈。"""
        x0, y0, x1, y1 = self.rect
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        px, py = pivot if pivot is not None else (cx, cy)
        rot = rotate_point_fn(deg, (px, py))
        if self.kind in ANGLE_KINDS:                  # 形はそのまま、中心だけ動かして角度を足す
            nx, ny = rot((cx, cy))
            out = self.moved(nx - cx, ny - cy)        # ペンは点も一緒に動く
            return replace(out, angle=(self.angle + deg) % 360)
        if self.kind in ("line", "arrow") + MEASURE_KINDS:
            pts = tuple(rot(q) for q in self.points)
            xs, ys = zip(*pts)
            return replace(self, points=pts, rect=(min(xs), min(ys), max(xs), max(ys)))
        return self

    def moved(self, dx: float, dy: float) -> "AnnotSpec":
        x0, y0, x1, y1 = self.rect
        pts = self.points
        if self.kind == "ink":
            pts = tuple(tuple((x + dx, y + dy) for x, y in s) for s in pts)
        elif self.kind in ("line", "arrow") + MEASURE_KINDS:
            pts = tuple((x + dx, y + dy) for x, y in pts)
        elif self.kind in MARKUP:
            pts = tuple((a + dx, b + dy, c + dx, d + dy) for a, b, c, d in pts)
        return replace(self, rect=(x0 + dx, y0 + dy, x1 + dx, y1 + dy), points=pts)

    def resized_rotated(self, fixed: tuple, moved: tuple) -> "AnnotSpec":
        """回した注釈の大きさを、回す前の枠の向きのまま変える。fixed = 動かさない角、moved = つかんだ角の新しい位置
        （どちらも回転前のページ座標）。"""
        import math
        t = math.radians(self.angle)
        ux, uy, vx, vy = math.cos(t), math.sin(t), -math.sin(t), math.cos(t)
        dx, dy = moved[0] - fixed[0], moved[1] - fixed[1]
        w, h = abs(dx * ux + dy * uy), abs(dx * vx + dy * vy)
        cx, cy = (moved[0] + fixed[0]) / 2, (moved[1] + fixed[1]) / 2
        return self.resized((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))

    def resized(self, rect: tuple) -> "AnnotSpec":
        """大きさを変える（ペンは線も同じ比率で伸び縮み）。"""
        ox0, oy0, ox1, oy1 = self.rect
        nx0, ny0, nx1, ny1 = rect
        pts = self.points
        if self.kind == "ink" and ox1 > ox0 and oy1 > oy0:
            sx, sy = (nx1 - nx0) / (ox1 - ox0), (ny1 - ny0) / (oy1 - oy0)
            pts = tuple(tuple((nx0 + (x - ox0) * sx, ny0 + (y - oy0) * sy) for x, y in st) for st in pts)
        return replace(self, rect=tuple(rect), points=pts)


def measure_text(spec: "AnnotSpec") -> str:
    """距離・面積の注釈に書く結果の文字（点と縮尺から作る）。"""
    return value_text("area" if spec.kind == "measure_area" else "length", list(spec.points),
                      spec.scale or None)


def label_rect(page: fitz.Page, spec: "AnnotSpec", text: str) -> fitz.Rect:
    """結果の札の位置（回転前のページ座標）。長さは最後の線分の端、面積は重心の上に置く。"""
    from .measure_calc import label_anchor
    m = page.rotation_matrix
    disp = [tuple(fitz.Point(q) * m) for q in spec.points]
    at = label_anchor("area" if spec.kind == "measure_area" else "length", disp) or disp[0]
    fs = LABEL_FONTSIZE
    w = fitz.get_text_length(text, fontname="japan", fontsize=fs) + 8
    box = fitz.Rect(at[0] - w / 2, at[1] - fs * 2.0 - 6, at[0] + w / 2, at[1] - 6)
    r = box * page.derotation_matrix
    r.normalize()
    return r


def create_label(page: fitz.Page, spec: "AnnotSpec") -> int:
    """距離・面積の結果を書いた札（テキストボックスの注釈）を作って xref を返す。
    線・多角形の注釈と対で、点を変えたときは一緒に作り直される（document の _sync_annots）。"""
    text = measure_text(spec)
    a = page.add_freetext_annot(
        label_rect(page, spec, text), text, fontsize=LABEL_FONTSIZE, fontname="japan",
        text_color=tuple(c * 0.55 for c in spec.color), fill_color=(1, 1, 1),
        align=fitz.TEXT_ALIGN_CENTER, rotate=page.rotation)
    a.set_info(title=spec.author)
    a.update()
    return a.xref


def find(page: fitz.Page, xref: int):
    for a in page.annots():
        if a.xref == xref:
            return a
    return None


def _needs_cjk(text: str) -> bool:
    return any(ord(c) > 0x2000 for c in text)


def create(page: fitz.Page, spec: AnnotSpec) -> int:
    """spec のとおり注釈を作って xref を返す。"""
    k = spec.kind
    r = fitz.Rect(spec.rect)
    if k in MARKUP:
        quads = [fitz.Rect(q) for q in spec.points] or [r]
        a = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
             "strikeout": page.add_strikeout_annot}[k](quads)
        a.set_colors(stroke=spec.color)
    elif k == "note":
        a = page.add_text_annot(fitz.Point(r.x0, r.y0), spec.text or "", icon="Note")
        a.set_colors(stroke=spec.color)
    elif k == "freetext":     # 見た目は最後に annot_text で描き直す（ここでは文字と色の情報を入れておく）
        a = page.add_freetext_annot(
            r, spec.text or "", fontsize=spec.fontsize,
            fontname="japan" if _needs_cjk(spec.text) else "helv",
            text_color=spec.color, fill_color=spec.fill,
            align=spec.align if spec.align in (0, 1, 2) else 0,
            rotate=page.rotation)     # 回転したページでも文字が正立するように
    elif k in ("rect", "circle") and spec.angle % 360:     # 回した四角・円は多角形の注釈で作る
        pts = _rotated_corners(spec.rect, spec.angle, 0 if k == "rect" else 72)
        a = page.add_polygon_annot([fitz.Point(q) for q in pts])
        a.set_colors(stroke=spec.color, fill=spec.fill)
        _set_border(a, spec)
    elif k in ("rect", "circle"):
        a = (page.add_rect_annot if k == "rect" else page.add_circle_annot)(r)
        a.set_colors(stroke=spec.color, fill=spec.fill)
        _set_border(a, spec)
    elif k == "whiteout":                      # 白塗り: 枠なしの白い四角（見た目だけ隠す）
        a = page.add_rect_annot(r)
        a.set_colors(stroke=(1, 1, 1), fill=spec.fill or (1, 1, 1))
        a.set_border(width=0)
    elif k == "redact":                        # 墨消しの範囲（「墨消しを実行」で中身ごと消す）
        a = page.add_redact_annot(r, fill=(0, 0, 0))
    elif k in ("line", "arrow"):
        p1, p2 = spec.points
        le0 = le1 = 0
        a = page.add_line_annot(fitz.Point(p1), fitz.Point(p2))
        a.set_colors(stroke=spec.color, fill=spec.color)   # 塗りの矢印は線と同じ色で塗る
        _set_border(a, spec)
        le0, le1 = spec.le_start, spec.le_end
        if k == "arrow" and le0 == le1 == fitz.PDF_ANNOT_LE_NONE:
            le1 = fitz.PDF_ANNOT_LE_OPEN_ARROW     # 矢印なのに両端なしなら終点を矢印に
        a.set_line_ends(le0, le1)
    elif k == "ink":
        strokes = spec.points
        if spec.angle % 360:                       # 回したペンは、点を枠の中心まわりに回して描く
            rot = rotate_point_fn(spec.angle, ((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2))
            strokes = tuple(tuple(rot(q) for q in st) for st in strokes)
        a = page.add_ink_annot([list(st) for st in strokes])
        a.set_colors(stroke=spec.color)
        _set_border(a, spec)
    elif k in MEASURE_KINDS:
        pts = [fitz.Point(q) for q in spec.points]
        a = page.add_polyline_annot(pts) if k == "measure" else page.add_polygon_annot(pts)
        a.set_colors(stroke=spec.color)
        _set_border(a, spec)
    elif k == "stamp":
        if spec.angle % 360 and spec.image:      # 回したスタンプ: 画像を回して、外枠の大きさで貼る
            png, box = _rotated_stamp(spec.image, spec.rect, spec.angle)
            r = fitz.Rect(box)
            spec = replace(spec, image=png)
        a = page.add_stamp_annot(r, stamp=0)
    else:
        raise ValueError(k)
    if spec.opacity < 1:
        a.set_opacity(spec.opacity)
    info = {"title": spec.author}
    if k in MEASURE_KINDS:
        info["content"] = measure_text(spec)      # 結果は文字として注釈のコメントに入る（他のビューアでも読める）
    elif k not in ("freetext",):
        info["content"] = spec.text or ""
    a.set_info(**info)
    a.update()
    xref = a.xref
    if k in ("line", "arrow") and abs(spec.head - 1.0) > 1e-6 and (le0 or le1):
        _custom_line_ends(page, a, spec, le0, le1)
    if k == "freetext":
        from .annot_text import apply_appearance
        apply_appearance(page, a, spec)
    if k == "stamp" and spec.image:
        a.set_rect(r)     # update() で既定スタンプの縦横比に変わるので、指定の大きさに戻してから画像を貼る
        _set_stamp_image(a, spec.image)
    return xref


def _set_border(a, spec: AnnotSpec) -> None:
    """線の太さと種類（実線・破線など）を注釈に書く。"""
    d = dash_array(spec.dash, spec.width)
    a.set_border(width=spec.width, dashes=d or None)


def _le_ops(style: int, tip, ox: float, oy: float, length: float, half: float) -> tuple[str, list]:
    """線の端の形を描く PDF の命令と、描く点の一覧。tip = 端の点、(ox, oy) = 線の外向きの単位ベクトル。
    PDF の座標（y が上向き）で書く。"""
    nx, ny = -oy, ox
    T = (tip[0], tip[1])

    def pt(a, b):
        return f"{a:.3f} {b:.3f}"

    def at(du, dv):
        return (T[0] + ox * du + nx * dv, T[1] + oy * du + ny * dv)
    LE = fitz
    if style in (LE.PDF_ANNOT_LE_OPEN_ARROW, LE.PDF_ANNOT_LE_CLOSED_ARROW):
        w1, w2 = at(-length, half), at(-length, -half)
        path = f"{pt(*w1)} m {pt(*T)} l {pt(*w2)} l " + ("h b" if style == LE.PDF_ANNOT_LE_CLOSED_ARROW else "S")
        return path, [w1, w2, T]
    if style in (LE.PDF_ANNOT_LE_R_OPEN_ARROW, LE.PDF_ANNOT_LE_R_CLOSED_ARROW):
        w1, w2, ap = at(0, half), at(0, -half), at(-length, 0)
        path = f"{pt(*w1)} m {pt(*ap)} l {pt(*w2)} l " + ("h b" if style == LE.PDF_ANNOT_LE_R_CLOSED_ARROW else "S")
        return path, [w1, w2, ap]
    if style == LE.PDF_ANNOT_LE_CIRCLE:
        k = 0.5523 * half
        c = [at(half, 0), at(0, half), at(-half, 0), at(0, -half)]
        h = [(at(half, k), at(k, half)), (at(-k, half), at(-half, k)), (at(-half, -k), at(-k, -half)),
             (at(k, -half), at(half, -k))]
        path = f"{pt(*c[0])} m " + " ".join(
            f"{pt(*h[i][0])} {pt(*h[i][1])} {pt(*c[(i + 1) % 4])} c" for i in range(4)) + " h b"
        return path, c
    if style == LE.PDF_ANNOT_LE_SQUARE:
        c = [at(half, half), at(half, -half), at(-half, -half), at(-half, half)]
        return f"{pt(*c[0])} m " + " ".join(f"{pt(*q)} l" for q in c[1:]) + " h b", c
    if style == LE.PDF_ANNOT_LE_DIAMOND:
        c = [at(half, 0), at(0, half), at(-half, 0), at(0, -half)]
        return f"{pt(*c[0])} m " + " ".join(f"{pt(*q)} l" for q in c[1:]) + " h b", c
    if style == LE.PDF_ANNOT_LE_BUTT:
        c = [at(0, half), at(0, -half)]
        return f"{pt(*c[0])} m {pt(*c[1])} l S", c
    if style == LE.PDF_ANNOT_LE_SLASH:
        dx, dy = ox * 0.5 + nx * 0.866, oy * 0.5 + ny * 0.866
        c = [(T[0] + dx * half, T[1] + dy * half), (T[0] - dx * half, T[1] - dy * half)]
        return f"{pt(*c[0])} m {pt(*c[1])} l S", c
    return "", []


def _custom_line_ends(page, a, spec: AnnotSpec, le0: int, le1: int) -> None:
    """矢印の先の大きさを標準以外にするとき、線の見た目（AP）を自分で書き直す（MuPDF の矢印は太さ固定の倍率のため）。"""
    import math
    inv = ~page.transformation_matrix                  # 回転前のページ座標 → PDF の座標（y が上向き）
    (x1, y1), (x2, y2) = spec.points
    P1, P2 = fitz.Point(x1, y1) * inv, fitz.Point(x2, y2) * inv
    n = math.hypot(P2.x - P1.x, P2.y - P1.y)
    if n == 0:
        return
    ux, uy = (P2.x - P1.x) / n, (P2.y - P1.y) / n
    w = max(spec.width, 0.1)
    length, half = HEAD_ARROW_L * w * spec.head, HEAD_ARROW_HALF * w * spec.head
    col = " ".join(f"{c:g}" for c in spec.color[:3])
    dash = dash_array(spec.dash, spec.width)
    ops = ["q"]
    if spec.opacity < 1:
        ops.append("/H gs")
    ops.append(f"[{' '.join(map(str, dash))}] 0 d {w:g} w {col} RG {col} rg")
    ops.append(f"{P1.x:.3f} {P1.y:.3f} m {P2.x:.3f} {P2.y:.3f} l S")
    ops.append("[] 0 d")
    pts = [(P1.x, P1.y), (P2.x, P2.y)]
    for style, tip, o in ((le0, P1, (-ux, -uy)), (le1, P2, (ux, uy))):
        path, ext = _le_ops(style, (tip.x, tip.y), o[0], o[1], length, half)
        if path:
            ops.append(path)
            pts += ext
    ops.append("Q")
    doc = page.parent
    ap = int(doc.xref_get_key(a.xref, "AP/N")[1].split()[0])
    pad = w + 2
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    box = f"[{min(xs) - pad:.3f} {min(ys) - pad:.3f} {max(xs) + pad:.3f} {max(ys) + pad:.3f}]"
    doc.update_stream(ap, "\n".join(ops).encode())
    doc.xref_set_key(ap, "BBox", box)
    doc.xref_set_key(a.xref, "Rect", box)


def _set_stamp_image(annot, png: bytes) -> None:
    m = fitz.mupdf
    pix = fitz.Pixmap(png)
    img = m.fz_new_image_from_pixmap(pix.this, m.FzImage())
    m.pdf_set_annot_stamp_image(annot.this, img)
    fix_stamp_appearance(annot.parent.parent, annot.xref)


def fix_stamp_appearance(doc, xref: int) -> bool:
    """スタンプの見た目（AP）を、ほかのビューアでも表示される形に書き直す。

    MuPDF の pdf_set_annot_stamp_image は見た目を「画像だけ持った辞書」（描く命令のない /AP /N）で残す。
    MuPDF 自身は描けるが、ほかのビューア（Acrobat・ブラウザなど）では何も出ない。
    画像を枠いっぱいに描く命令を持ったフォーム XObject に置き換える。直したら True。"""
    try:
        if doc.xref_get_key(xref, "Subtype")[1] != "/Stamp":
            return False
        t, _v = doc.xref_get_key(xref, "AP/N")
        if t != "dict":
            return False
        it, iv = doc.xref_get_key(xref, "AP/N/Resources/XObject/I")
        if it != "xref":
            return False
        rt, rv = doc.xref_get_key(xref, "Rect")
        x0, y0, x1, y1 = (float(v) for v in rv.strip("[] ").split())
    except Exception:
        return False
    w, h = abs(x1 - x0), abs(y1 - y0)
    if w <= 0 or h <= 0:
        return False
    res = f"/XObject<</I {iv}>>"
    ops = f"q {w:.4f} 0 0 {h:.4f} 0 0 cm /I Do Q"
    ct, cv = doc.xref_get_key(xref, "CA")          # 透明度
    if ct == "real" or ct == "int":
        res += f"/ExtGState<</H<</CA {cv}/ca {cv}>>>>"
        ops = "/H gs " + ops
    n = doc.get_new_xref()
    doc.update_object(n, f"<</Type/XObject/Subtype/Form/BBox[0 0 {w:.4f} {h:.4f}]"
                         f"/Matrix[1 0 0 1 0 0]/Resources<<{res}>>>>")
    doc.update_stream(n, ops.encode(), new=True)
    doc.xref_set_key(xref, "AP", f"<</N {n} 0 R>>")
    return True


def fix_stamp_appearances(doc) -> int:
    """文書の中のスタンプの見た目をすべて直す（保存前に呼ぶ）。直した数を返す。"""
    count = 0
    for page in doc:
        for a in page.annots(types=[fitz.PDF_ANNOT_STAMP]):
            if fix_stamp_appearance(doc, a.xref):
                count += 1
    return count


# ---------------------------------------------------------------- 既存の注釈（ファイルにあったもの）
def read_props(annot) -> tuple:
    colors = annot.colors or {}
    info = annot.info or {}
    return tuple(sorted({
        "rect": tuple(annot.rect),
        "stroke": tuple(colors.get("stroke") or ()) or None,
        "fill": tuple(colors.get("fill") or ()) or None,
        "width": float((annot.border or {}).get("width") or 0),
        "opacity": float(annot.opacity if annot.opacity is not None and annot.opacity >= 0 else 1),
        "content": info.get("content", ""),
        "hidden": bool(annot.flags & fitz.PDF_ANNOT_IS_HIDDEN),
        **_line_props(annot),
    }.items()))


def _line_props(annot) -> dict:
    if annot.type[0] != fitz.PDF_ANNOT_LINE:
        return {}
    v = annot.vertices or []
    return {"points": tuple(tuple(p) for p in v[:2]) if len(v) >= 2 else None,
            "le": tuple(annot.line_ends or (0, 0))}


def apply_props(annot, props: dict) -> None:
    """読み取った値（read_props の形）を注釈に書き戻す。元に戻す・削除（非表示）に使う。"""
    # 変わった項目だけ書き戻す（update() のたびに枠の分だけ矩形が広がるので、無駄に動かさない）
    kind = TYPE_KIND.get(annot.type[0])
    cur = dict(read_props(annot))
    changed = False
    r_new, r_cur = props.get("rect"), cur.get("rect")
    if kind in MOVABLE and r_new and r_cur and max(abs(a - b) for a, b in zip(r_new, r_cur)) > 0.5:
        annot.set_rect(fitz.Rect(r_new))
        changed = True
    if (props.get("stroke"), props.get("fill")) != (cur.get("stroke"), cur.get("fill")):
        try:
            annot.set_colors(stroke=props.get("stroke"), fill=props.get("fill"))
            changed = True
        except Exception:
            pass
    if (kind not in ("note", "stamp", "freetext") + MARKUP and props.get("width") is not None
            and abs(props["width"] - cur.get("width", 0)) > 1e-6):
        try:
            annot.set_border(width=props["width"])
            changed = True
        except Exception:
            pass
    if abs(props.get("opacity", 1) - cur.get("opacity", 1)) > 1e-6:
        try:
            annot.set_opacity(props.get("opacity", 1))
            changed = True
        except Exception:
            pass
    if kind == "line":   # 線: 両端の位置と端の形
        if props.get("points") and props.get("points") != cur.get("points"):
            (x0, y0), (x1, y1) = props["points"]
            m = fitz.mupdf
            m.pdf_set_annot_line(annot.this, m.FzPoint(x0, y0), m.FzPoint(x1, y1))
            changed = True
        if props.get("le") and tuple(props["le"]) != tuple(cur.get("le") or ()):
            annot.set_line_ends(*props["le"])
            changed = True
    if props.get("content", "") != cur.get("content", ""):
        annot.set_info(content=props.get("content", ""))
        changed = True
    if bool(props.get("hidden")) != cur.get("hidden"):
        flags = annot.flags
        flags = flags | fitz.PDF_ANNOT_IS_HIDDEN if props.get("hidden") else flags & ~fitz.PDF_ANNOT_IS_HIDDEN
        annot.set_flags(flags)
    if changed and kind != "stamp":       # スタンプは見た目（画像）を作り直さない
        annot.update()
        if kind == "freetext":
            redraw_text(annot)


def text_spec(doc, annot) -> "AnnotSpec | None":
    """このアプリで書いたテキストボックス（ファイルにあるもの）の設定から AnnotSpec を作る。ほかは None。"""
    from .annot_text import read_style
    st = read_style(doc, annot.xref)
    if st is None:
        return None

    def col(v):
        return tuple(float(c) for c in v) if v else None
    info = annot.info or {}
    return AnnotSpec("freetext", 0, 0, rect=tuple(annot.rect), text=info.get("content", ""),
                     color=col(st.get("color")) or (0.0, 0.0, 0.0), fill=col(st.get("fill")),
                     width=float(st.get("width") or 0), fontsize=float(st.get("size") or 12),
                     opacity=float(annot.opacity if annot.opacity is not None and annot.opacity >= 0 else 1),
                     author=info.get("title", ""), font=str(st.get("font") or ""),
                     align=int(st.get("align") or 0), valign=int(st.get("valign") or 0),
                     halo=col(st.get("halo")), text_bg=col(st.get("bg")))


def redraw_text(annot) -> None:
    page = annot.parent
    spec = text_spec(page.parent, annot)
    if spec is not None:
        from .annot_text import apply_appearance
        apply_appearance(page, annot, spec)


def describe(annot) -> tuple[str, str]:
    """(種類, 表示名)"""
    kind = TYPE_KIND.get(annot.type[0])
    if kind:
        return kind, KIND_LABELS[kind]
    return "other", annot.type[1]
