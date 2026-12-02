"""テキストボックス注釈の見た目（フォント・文字サイズ・背景・縁取り・文字の位置）。UI 非依存。

PDF のテキストボックス注釈は、標準ではごく少ないフォントしか使えない。そこで見た目（AP）を自分で描く:
一時文書のページに、選んだフォントで文字を書き（使った文字だけ埋め込む）、それを注釈の見た目として差し込む。
文字そのものは注釈の /Contents にも入るので、ほかのビューアでも読める。
このアプリの設定は注釈の /PDF1Text（JSON）に入れておき、開き直しても同じ見た目で作り直せるようにする。
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache

import fitz

DEFAULT_FONT = "Noto Sans JP"
# 見つからないときに順に試すフォント（他の PC では Noto Sans JP がないことがある）
FALLBACK_FONTS = ("Noto Sans JP", "Yu Gothic Regular", "Meiryo", "BIZ UDGothic", "MS Gothic")
# ファイルの方を優先するフォント（可変フォントの既定は細字になるため、普通の太さのファイルを使う）
PREFERRED_FILES = {"Noto Sans JP": ("NotoSansJPN-Regular.ttf", "NotoSansJP-Regular.ttf", "NotoSansJP-Regular.otf")}
STYLE_KEY = "PDF1Text"          # 注釈の辞書に入れる、このアプリの設定
ALIGN_NAMES = ("左", "中央", "右")
VALIGN_NAMES = ("上", "中央", "下")
PAD = 3.0                       # 枠と文字のすきま
LINE = 1.35                     # 行の高さ（文字サイズの何倍か）
HALO = 0.18                     # 縁取りの太さ（文字サイズの何倍か）
# 行の頭に来てはいけない文字（前の行の終わりにぶら下げる）
NO_LINE_START = set("、。，．,.)）」』】〕〉》！？!?ー・：；:;ぁぃぅぇぉっゃゅょァィゥェォッャュョ々ゝゞヽヾ")


# ---------------------------------------------------------------- フォントの一覧
def _font_dirs() -> list[str]:
    win = os.environ.get("WINDIR", r"C:\Windows")
    local = os.environ.get("LOCALAPPDATA", "")
    return [os.path.join(win, "Fonts")] + ([os.path.join(local, "Microsoft", "Windows", "Fonts")] if local else [])


@lru_cache(maxsize=1)
def font_files() -> dict[str, str]:
    """{フォント名: ファイルのパス}（Windows に入っている TrueType / OpenType）。"""
    out: dict[str, str] = {}
    try:
        import winreg
    except ImportError:          # Windows 以外
        return out
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
        except OSError:
            continue
        i = 0
        while True:
            try:
                name, value, _t = winreg.EnumValue(key, i)
            except OSError:
                break
            i += 1
            if not isinstance(value, str) or not value.lower().endswith((".ttf", ".ttc", ".otf")):
                continue
            path = value if os.path.isabs(value) else os.path.join(_font_dirs()[0], value)
            if not os.path.exists(path):
                continue
            fam = name.split("(")[0].split(" & ")[0].strip()      # TTC は最初の書体だけ使える
            if fam and fam not in out:
                out[fam] = path
    for fam, files in PREFERRED_FILES.items():
        for d in _font_dirs():
            for f in files:
                p = os.path.join(d, f)
                if os.path.exists(p):
                    out[fam] = p
                    break
            else:
                continue
            break
    return out


def font_path(name: str) -> str | None:
    """フォント名 → ファイル。見つからなければ代わりのフォント。どれもなければ None（内蔵の日本語フォント）。"""
    files = font_files()
    for n in ((name or DEFAULT_FONT),) + FALLBACK_FONTS:
        if n in files:
            return files[n]
    return None


def font_name(name: str) -> str:
    """実際に使われるフォントの名前（代わりのフォントを含む。どれもなければ ""）。"""
    files = font_files()
    for n in ((name or DEFAULT_FONT),) + FALLBACK_FONTS:
        if n in files:
            return n
    return ""


@lru_cache(maxsize=16)
def _font(path: str | None) -> fitz.Font:
    return fitz.Font(fontfile=path) if path else fitz.Font("japan")


# ---------------------------------------------------------------- 文字の並べ方
def _runs(text: str, main: str | None, fb: str | None) -> list[tuple[str | None, str]]:
    """文字列を、使うフォントごとのかたまりに分ける（選んだフォントにない文字は代わりのフォントで）。"""
    fm = _font(main)
    out: list[tuple[str | None, str]] = []
    for ch in text:
        p = main if (main is None or fm.has_glyph(ord(ch)) or ch in " \t") else fb
        if out and out[-1][0] == p:
            out[-1] = (p, out[-1][1] + ch)
        else:
            out.append((p, ch))
    return out


def _width(text: str, main: str | None, fb: str | None, size: float) -> float:
    return sum(_font(p).text_length(t, fontsize=size) for p, t in _runs(text, main, fb))


def wrap(text: str, main: str | None, fb: str | None, size: float, width: float) -> list[str]:
    """枠の幅に合わせて行に分ける。英数字の単語はなるべく空白で切り、句読点は行の頭に来ないようにする。"""
    lines: list[str] = []
    for para in (text or "").split("\n"):
        cur = ""
        for ch in para:
            if cur and ch in NO_LINE_START and _width(cur + ch, main, fb, size) > width and len(cur) > 1:
                lines.append(cur[:-1])              # 句読点を行の頭にしないよう、前の1文字ごと次の行へ
                cur = cur[-1] + ch
            elif cur and ch not in NO_LINE_START and _width(cur + ch, main, fb, size) > width:
                cut = cur.rfind(" ")
                if ch.isascii() and ch.isalnum() and cut > 0 and cur[cut + 1:].isascii():
                    lines.append(cur[:cut])
                    cur = cur[cut + 1:] + ch
                else:
                    lines.append(cur)
                    cur = "" if ch == " " else ch
            else:
                cur += ch
        lines.append(cur)
    return lines


def layout(spec, w: float, h: float) -> list[tuple[str, float, float, float]]:
    """[(行の文字, 左端 x, 行の上端 y, 行の幅)]（枠の左上を原点、表示の向き）。"""
    main = font_path(spec.font)
    fb = font_path("")
    size = max(1.0, spec.fontsize)
    pad = PAD + max(0.0, spec.width)
    lines = wrap(spec.text, main, fb, size, max(size, w - 2 * pad))
    lh = size * LINE
    total = lh * len(lines)
    top = {0: pad, 1: (h - total) / 2, 2: h - pad - total}.get(spec.valign, pad)
    out = []
    for k, ln in enumerate(lines):
        lw = _width(ln, main, fb, size)
        x = {0: pad, 1: (w - lw) / 2, 2: w - pad - lw}.get(spec.align, pad)
        out.append((ln, x, top + k * lh, lw))
    return out


def needed_height(spec, w: float) -> float:
    """枠の幅 w で、文字が全部入る高さ。"""
    main, fb = font_path(spec.font), font_path("")
    size = max(1.0, spec.fontsize)
    pad = PAD + max(0.0, spec.width)
    n = len(wrap(spec.text, main, fb, size, max(size, w - 2 * pad)))
    return n * size * LINE + 2 * pad


# ---------------------------------------------------------------- 描く
def draw(page: fitz.Page, spec) -> None:
    """page（枠と同じ大きさ、表示の向き）に、背景・枠・文字を描く。"""
    w, h = page.rect.width, page.rect.height
    if spec.fill is not None:
        page.draw_rect(page.rect, color=None, fill=spec.fill, width=0)
    if spec.width > 0:
        d = spec.width / 2
        page.draw_rect(fitz.Rect(d, d, w - d, h - d), color=spec.color, width=spec.width)
    main, fb = font_path(spec.font), font_path("")
    size = max(1.0, spec.fontsize)
    lh = size * LINE
    items = layout(spec, w, h)
    if spec.text_bg is not None:                  # 文字の行だけに背景（マーカーのように）
        for ln, x, y, lw in items:
            if ln.strip():
                page.draw_rect(fitz.Rect(x - size * 0.15, y, x + lw + size * 0.15, y + lh),
                               color=None, fill=spec.text_bg, width=0)
    names: dict[str | None, str] = {}

    def fname(p):
        if p not in names:
            names[p] = f"F{len(names)}" if p else "japan"
        return names[p]
    base = (lh - size) / 2 + size * 0.88          # 行の上端から文字の基準線まで
    layers = []
    if spec.halo is not None:                     # 縁取り: 文字の輪郭を太い線で先に描く
        layers.append(dict(color=spec.halo, render_mode=1, border_width=HALO * 2))
    layers.append(dict(color=spec.color, render_mode=0))
    for opts in layers:
        for ln, x, y, _lw in items:
            cx = x
            for p, t in _runs(ln, main, fb):
                if t.strip():
                    page.insert_text(fitz.Point(cx, y + base), t, fontsize=size, fontname=fname(p),
                                     fontfile=p, **opts)
                cx += _font(p).text_length(t, fontsize=size)


_REF = re.compile(rb"(\d+) 0 R")


def _copy_object(src: fitz.Document, xref: int, dst: fitz.Document, memo: dict) -> int:
    """src の xref の物（とそこから参照される物すべて）を dst に写して、dst での xref を返す。"""
    if xref in memo:
        return memo[xref]
    new = dst.get_new_xref()
    memo[xref] = new
    obj = src.xref_object(xref, compressed=True).encode("latin-1")
    obj = _REF.sub(lambda m: b"%d 0 R" % _copy_object(src, int(m.group(1)), dst, memo), obj)
    stream = src.xref_stream(xref) if src.xref_is_stream(xref) else None
    if stream is not None:                        # 圧縮は写した先でやり直す
        obj = re.sub(rb"/(Filter|DecodeParms|Length)(?!\w)\s*(/\w+|\[[^\]]*\]|<<.*?>>|\d+( 0 R)?)", b"", obj, flags=re.S)
    dst.update_object(new, obj.decode("latin-1"))
    if stream is not None:
        dst.update_stream(new, stream)
    return new


def render_ops(doc: fitz.Document, page: fitz.Page, r: fitz.Rect, spec) -> tuple[bytes, str]:
    """見た目を描いて doc に取り込み、(見た目の命令, 使う資源の辞書) を返す。
    r は回転前の枠（ページ座標）。表示で文字が正立するように、ページの回転に合わせて置く。"""
    tmp = fitz.open()
    disp = r * page.rotation_matrix
    disp.normalize()
    dw, dh = disp.width, disp.height
    tp = tmp.new_page(width=dw, height=dh)
    draw(tp, spec)
    try:
        tmp.subset_fonts()                        # 使った文字だけ埋め込む
    except Exception:
        pass
    tp = tmp[0]
    ops = tp.read_contents()
    t, res = tmp.xref_get_key(tp.xref, "Resources")
    if t == "xref":
        res = tmp.xref_object(int(res.split()[0]), compressed=True)
    memo: dict = {}
    res = _REF.sub(lambda m: b"%d 0 R" % _copy_object(tmp, int(m.group(1)), doc, memo),
                   res.encode("latin-1")).decode("latin-1")
    # 一時ページの PDF 座標（y 上向き）→ 注釈の見た目の座標（回転前の枠の左下が原点、y 上向き）
    der = page.derotation_matrix

    def f(x, y_up):
        u = fitz.Point(disp.x0 + x, disp.y0 + (dh - y_up)) * der
        return u.x - r.x0, r.y1 - u.y
    o, ex, ey = f(0, 0), f(1, 0), f(0, 1)
    m = (ex[0] - o[0], ex[1] - o[1], ey[0] - o[0], ey[1] - o[1], o[0], o[1])
    head = "q " + " ".join(f"{v:.4f}" for v in m) + " cm\n"
    return head.encode() + ops + b"\nQ\n", res


def apply_appearance(page: fitz.Page, annot, spec) -> None:
    """注釈の見た目を、spec のとおり描いたものに差し替える。設定も注釈に書いておく。"""
    doc = page.parent
    r = fitz.Rect(annot.rect)                     # 回転前の枠
    ops, res = render_ops(doc, page, r, spec)
    ap = doc.xref_get_key(annot.xref, "AP/N")
    if ap[0] != "xref":
        return
    apx = int(ap[1].split()[0])
    doc.update_stream(apx, ops)                   # 透明度は注釈の /CA が全体に効く
    doc.xref_set_key(apx, "Resources", res.strip())
    doc.xref_set_key(apx, "BBox", f"[0 0 {r.width:g} {r.height:g}]")
    doc.xref_set_key(apx, "Matrix", "[1 0 0 1 0 0]")
    doc.xref_set_key(annot.xref, STYLE_KEY, fitz.get_pdf_str(json.dumps(style_dict(spec))))


# ---------------------------------------------------------------- 設定の読み書き
def style_dict(spec) -> dict:
    return {"font": spec.font, "size": spec.fontsize, "align": spec.align, "valign": spec.valign,
            "color": list(spec.color), "fill": list(spec.fill) if spec.fill else None,
            "halo": list(spec.halo) if spec.halo else None,
            "bg": list(spec.text_bg) if spec.text_bg else None, "width": spec.width}


def read_style(doc: fitz.Document, xref: int) -> dict | None:
    """このアプリで書いたテキストボックス（注釈の xref）なら設定を返す。"""
    try:
        t, v = doc.xref_get_key(xref, STYLE_KEY)
    except Exception:
        return None
    if t != "string":
        return None
    try:
        d = json.loads(v)
        return d if isinstance(d, dict) else None
    except ValueError:
        return None
