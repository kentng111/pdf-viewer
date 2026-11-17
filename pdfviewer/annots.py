"""注釈の作成・読み取り・変更（PyMuPDF だけを使う。UI 非依存）。

座標はすべて PDF の「回転前」のページ座標（PyMuPDF の注釈 API と同じ）。
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import pymupdf as fitz

KIND_LABELS = {
    "highlight": "ハイライト", "underline": "下線", "strikeout": "取り消し線", "note": "付箋",
    "freetext": "テキストボックス", "rect": "四角", "circle": "円", "line": "線", "arrow": "矢印",
    "ink": "ペン", "stamp": "スタンプ", "redact": "墨消しの範囲", "whiteout": "白塗り",
}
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

    def moved(self, dx: float, dy: float) -> "AnnotSpec":
        x0, y0, x1, y1 = self.rect
        pts = self.points
        if self.kind == "ink":
            pts = tuple(tuple((x + dx, y + dy) for x, y in s) for s in pts)
        elif self.kind in ("line", "arrow"):
            pts = tuple((x + dx, y + dy) for x, y in pts)
        elif self.kind in MARKUP:
            pts = tuple((a + dx, b + dy, c + dx, d + dy) for a, b, c, d in pts)
        return replace(self, rect=(x0 + dx, y0 + dy, x1 + dx, y1 + dy), points=pts)

    def resized(self, rect: tuple) -> "AnnotSpec":
        """大きさを変える（ペンは線も同じ比率で伸び縮み）。"""
        ox0, oy0, ox1, oy1 = self.rect
        nx0, ny0, nx1, ny1 = rect
        pts = self.points
        if self.kind == "ink" and ox1 > ox0 and oy1 > oy0:
            sx, sy = (nx1 - nx0) / (ox1 - ox0), (ny1 - ny0) / (oy1 - oy0)
            pts = tuple(tuple((nx0 + (x - ox0) * sx, ny0 + (y - oy0) * sy) for x, y in st) for st in pts)
        return replace(self, rect=tuple(rect), points=pts)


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
    elif k == "freetext":
        a = page.add_freetext_annot(
            r, spec.text or "", fontsize=spec.fontsize,
            fontname="japan" if _needs_cjk(spec.text) else "helv",
            text_color=spec.color, fill_color=spec.fill,
            border_color=spec.color if spec.width > 0 and spec.fill is not None else None,
            border_width=spec.width if spec.fill is not None else 0,
            rotate=page.rotation)     # 回転したページでも文字が正立するように
    elif k in ("rect", "circle"):
        a = (page.add_rect_annot if k == "rect" else page.add_circle_annot)(r)
        a.set_colors(stroke=spec.color, fill=spec.fill)
        a.set_border(width=spec.width)
    elif k == "whiteout":                      # 白塗り: 枠なしの白い四角（見た目だけ隠す）
        a = page.add_rect_annot(r)
        a.set_colors(stroke=(1, 1, 1), fill=spec.fill or (1, 1, 1))
        a.set_border(width=0)
    elif k == "redact":                        # 墨消しの範囲（「墨消しを実行」で中身ごと消す）
        a = page.add_redact_annot(r, fill=(0, 0, 0))
    elif k in ("line", "arrow"):
        p1, p2 = spec.points
        a = page.add_line_annot(fitz.Point(p1), fitz.Point(p2))
        a.set_colors(stroke=spec.color, fill=spec.color)   # 塗りの矢印は線と同じ色で塗る
        a.set_border(width=spec.width)
        le0, le1 = spec.le_start, spec.le_end
        if k == "arrow" and le0 == le1 == fitz.PDF_ANNOT_LE_NONE:
            le1 = fitz.PDF_ANNOT_LE_OPEN_ARROW     # 矢印なのに両端なしなら終点を矢印に
        a.set_line_ends(le0, le1)
    elif k == "ink":
        a = page.add_ink_annot([list(s) for s in spec.points])
        a.set_colors(stroke=spec.color)
        a.set_border(width=spec.width)
    elif k == "stamp":
        a = page.add_stamp_annot(r, stamp=0)
    else:
        raise ValueError(k)
    if spec.opacity < 1:
        a.set_opacity(spec.opacity)
    info = {"title": spec.author}
    if k not in ("freetext",):
        info["content"] = spec.text or ""
    a.set_info(**info)
    a.update()
    xref = a.xref
    if k == "stamp" and spec.image:
        a.set_rect(r)     # update() で既定スタンプの縦横比に変わるので、指定の大きさに戻してから画像を貼る
        _set_stamp_image(a, spec.image)
    return xref


def _set_stamp_image(annot, png: bytes) -> None:
    m = fitz.mupdf
    pix = fitz.Pixmap(png)
    img = m.fz_new_image_from_pixmap(pix.this, m.FzImage())
    m.pdf_set_annot_stamp_image(annot.this, img)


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


def describe(annot) -> tuple[str, str]:
    """(種類, 表示名)"""
    kind = TYPE_KIND.get(annot.type[0])
    if kind:
        return kind, KIND_LABELS[kind]
    return "other", annot.type[1]
