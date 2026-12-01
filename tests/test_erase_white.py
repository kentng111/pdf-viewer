r"""白塗り消去（範囲の中身を消して白くする）のテスト: .venv\Scripts\python tests\test_erase_white.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer import annots as A  # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402


def page_of(doc, i):
    ref = doc.pages[i]
    return doc.sources[ref.src].doc[ref.index]


def run():
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    for i in range(2):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), "Secret public", fontsize=14)
        p.insert_text((72, 300), "Keep this", fontsize=14)
        pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 40), False)
        pix.clear_with(0)       # 黒い画像
        p.insert_image(fitz.Rect(300, 80, 360, 140), pixmap=pix)
        p.draw_rect(fitz.Rect(300, 160, 360, 220), color=(1, 0, 0), fill=(1, 0, 0))
    d[1].set_rotation(90)
    d.save(a)
    d.close()
    doc = PdfDocument.open(a)

    # 通常ページ: 文字・画像・図形のある範囲を消す
    doc.erase_area(0, (60, 80, 400, 230))
    pg = page_of(doc, 0)
    t = pg.get_text()
    assert "Secret" not in t and "Keep this" in t, t
    assert not pg.get_images(), "image must be removed"
    pix = pg.get_pixmap(clip=fitz.Rect(300, 80, 360, 220), dpi=72)
    assert min(pix.samples) == 255, "area must be pure white (nothing underneath)"
    doc.undo()
    assert "Secret" in page_of(doc, 0).get_text()
    doc.redo()

    # 注釈の白塗り（見た目だけ）の下は残るが、消去は残さない、の対比
    # 回転ページ: 表示座標で指定して、隣のページに影響しない
    pg1 = page_of(doc, 1)
    vis = fitz.Rect(pg1.search_for("Secret")[0])      # 表示座標（回転後）
    vis = fitz.Rect(vis) * pg1.rotation_matrix       # 検索結果は回転前 → 表示座標へ
    vis.normalize()
    doc.erase_area(1, tuple(vis + (-2, -2, 2, 2)))
    t1 = page_of(doc, 1).get_text()
    assert "Secret" not in t1 and "Keep this" in t1, t1

    # 実行前の墨消しの範囲は巻き込まれず、残る
    ref = doc.pages[0]
    doc.add_annot(A.AnnotSpec("redact", ref.src, ref.index, rect=(70, 280, 200, 310)))
    doc.erase_area(0, (60, 80, 400, 230))
    assert doc.pending_redactions()
    assert "Keep this" in page_of(doc, 0).get_text()
    print("OK")


if __name__ == "__main__":
    run()
