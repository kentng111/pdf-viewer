"""エクスプローラーのサムネイル用: PDF の1ページ目を PNG にし、ページ数を .n ファイルに書く。

PDF1.exe --thumbnail 入力.pdf 出力.png 大きさ  の形で呼ばれる（shellthumb\\PdfThumb.cs から）。
PySide6 を読み込まないので速い。終了コード 0 = 成功。
"""
from __future__ import annotations


def run(pdf: str, out: str, size: int) -> int:
    try:
        import pymupdf as fitz
        doc = fitz.open(pdf)
        if doc.needs_pass or doc.page_count < 1:
            return 2
        page = doc[0]
        r = page.rect
        longest = max(r.width, r.height)
        if longest <= 0:
            return 3
        scale = max(0.05, min(size / longest, 8.0))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        pix.save(out)
        with open(out + ".n", "w", encoding="ascii") as f:
            f.write(str(doc.page_count))
        return 0
    except Exception:
        return 1
