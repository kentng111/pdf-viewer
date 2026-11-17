"""OCR（文字認識）: スキャンした PDF に、見えない文字を重ねて検索・コピーできるようにする。

Tesseract 本体は PyMuPDF に組み込まれているので、必要なのは言語データ（tessdata フォルダ）だけ。
置き場所は「アプリと同じ場所の tessdata」→「vendor\\tesseract\\tessdata」→ 環境変数 TESSDATA_PREFIX の順に探す。
UI 非依存（テストから直接呼べる）。
"""
from __future__ import annotations

import os
import sys
from typing import Callable

import pymupdf as fitz

LANGS = {"jpn": "日本語", "eng": "英語"}   # 画面に出す名前（ファイルは <言語>.traineddata）
FONT_NAME = "ocrtxt"


def _candidates() -> list[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    roots = []
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        roots += [os.path.join(base, "tessdata"), os.path.join(base, "_internal", "tessdata")]
    roots += [os.path.join(os.path.dirname(here), "vendor", "tesseract", "tessdata")]
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        roots.append(env)
    return roots


def tessdata_dir() -> str | None:
    """言語データのあるフォルダ。見つからなければ None。"""
    for d in _candidates():
        if os.path.isdir(d) and any(f.endswith(".traineddata") for f in os.listdir(d)):
            return d
    return None


def available_languages() -> list[str]:
    d = tessdata_dir()
    if not d:
        return []
    have = {f[:-len(".traineddata")] for f in os.listdir(d) if f.endswith(".traineddata")}
    return [c for c in LANGS if c in have]


def page_has_text(page: fitz.Page, min_chars: int = 10) -> bool:
    return len(page.get_text("text").strip()) >= min_chars


def recognize(page: fitz.Page, language: str, dpi: int = 300, tessdata: str | None = None) -> list[tuple]:
    """ページを表示された向きのまま認識し、[(x0, y0, x1, y1, 単語)] を表示座標で返す。"""
    tessdata = tessdata or tessdata_dir()
    if not tessdata:
        raise RuntimeError("文字認識用のデータ（tessdata）が見つかりません")
    pix = page.get_pixmap(dpi=dpi)            # ページの回転込みの見た目
    tmp = fitz.open()
    try:
        tp = tmp.new_page(width=page.rect.width, height=page.rect.height)
        tp.insert_image(tp.rect, pixmap=pix)
        textpage = tp.get_textpage_ocr(dpi=dpi, language=language, tessdata=tessdata, full=True)
        return [(w[0], w[1], w[2], w[3], w[4]) for w in textpage.extractWORDS()]
    finally:
        tmp.close()


_font_buffer: bytes | None = None


def add_invisible_text(page: fitz.Page, words: list[tuple]) -> int:
    """認識した単語を、画面に見えない文字（render_mode=3）としてページに書き込む。"""
    global _font_buffer
    if not words:
        return 0
    if _font_buffer is None:
        _font_buffer = fitz.Font("cjk").buffer
    page.insert_font(fontname=FONT_NAME, fontbuffer=_font_buffer)
    n = 0
    for x0, y0, x1, y1, w in words:
        h = y1 - y0
        if not w.strip() or h <= 1:
            continue
        # 回転したページでも、表示上の座標にそのまま置けば正立の文字になる
        page.insert_text(fitz.Point(x0, y1 - h * 0.2), w, fontname=FONT_NAME,
                         fontsize=max(2.0, h * 0.9), render_mode=3)
        n += 1
    return n


def ocr_page(page: fitz.Page, language: str, dpi: int = 300, tessdata: str | None = None) -> int:
    """1 ページを認識して見えない文字を書き込む。書き込んだ単語数を返す。"""
    return add_invisible_text(page, recognize(page, language, dpi, tessdata))


def ocr_pages(pages, language: str, dpi: int = 300, progress: Callable[[int, int], bool] | None = None) -> int:
    """複数ページ。progress(完了数, 全体) が False を返したら中止（そこまでの分は書き込み済み）。"""
    total, done, count = len(pages), 0, 0
    for p in pages:
        if progress and progress(done, total) is False:
            break
        count += ocr_page(p, language, dpi)
        done += 1
    if progress:
        progress(done, total)
    return count
