r"""第13段階（T07 文字認識）の編集モデルのテスト: .venv\Scripts\python tests\test_phase13.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer import ocr as O  # noqa: E402
from pdfviewer.document import EditError, PdfDocument  # noqa: E402


def text(doc, i):
    ref = doc.pages[i]
    return doc.sources[ref.src].doc[ref.index].get_text()


def make_scan(path):
    """0: スキャン（画像のみ）/ 1: 文字のあるページ / 2: 画像のみで 90 度回転ありの見た目が正立するページ"""
    src = fitz.open()
    p = src.new_page(width=595, height=842)
    p.insert_text((60, 120), "Hello OCR test 12345", fontsize=30)
    p.insert_text((60, 220), "Second line of the scan", fontsize=30)
    pm = p.get_pixmap(dpi=200)
    d = fitz.open()
    q = d.new_page(width=595, height=842)
    q.insert_image(q.rect, pixmap=pm)
    t = d.new_page(width=595, height=842)
    t.insert_text((72, 100), "Already has text layer", fontsize=14)
    m = d.new_page(width=842, height=595)           # 回転して見る側: 未回転の枠は横長
    one = fitz.open()
    one.new_page(width=595, height=842).insert_image(fitz.Rect(0, 0, 595, 842), pixmap=pm)
    m.show_pdf_page(m.rect, one, 0, rotate=90)
    m.set_rotation(90)
    d.save(path)
    d.close()


def run():
    assert O.tessdata_dir(), "tessdata が見つかりません（vendor\\tesseract\\tessdata）"
    assert "eng" in O.available_languages()
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "scan.pdf")
    make_scan(a)
    doc = PdfDocument.open(a)
    assert text(doc, 0).strip() == "" and "Already" in text(doc, 1)

    # ---- 文字があるページは既定で飛ばす
    done = doc.ocr([0, 1], language="eng")
    assert done == [0], done
    t0 = text(doc, 0)
    assert "Hello" in t0 and "12345" in t0 and "Second" in t0, t0
    assert "Already" in text(doc, 1)

    # 検索できて、位置が文字の見た目と合う（元は y=120 付近にあるので、ベースラインの上 40pt 以内）
    ref = doc.pages[0]
    hit = doc.sources[ref.src].doc[ref.index].search_for("12345")
    assert len(hit) == 1 and 90 < hit[0].y1 < 135, hit

    # 元に戻す・やり直し
    doc.undo()
    assert text(doc, 0).strip() == ""
    doc.redo()
    assert "12345" in text(doc, 0)

    # ---- 全ページが文字ありならエラー
    try:
        doc.ocr([0, 1], language="eng")
        raise AssertionError("EditError が出るはず")
    except EditError:
        pass

    # ---- 回転したページ（表示は正立）でも位置が合う
    doc.ocr([2], language="eng")
    ref = doc.pages[2]
    page = doc.sources[ref.src].doc[ref.index]
    assert page.rotation == 90
    hit = page.search_for("12345")
    assert len(hit) == 1 and hit[0].width > hit[0].height, hit   # 横に長い = 表示上で正立
    r = page.rect
    assert 0 <= hit[0].x0 < r.width and 0 <= hit[0].y0 < r.height

    # ---- 保存して開き直しても残る・見た目（画像）は変わらない
    out = os.path.join(tmp, "out.pdf")
    doc.save(out)
    r = fitz.open(out)
    assert "12345" in r[0].get_text() and len(r[0].get_images()) == 1
    r.close()
    doc.close()

    # ---- 中止すると何も変わらない
    doc = PdfDocument.open(a)
    try:
        doc.ocr([0], language="eng", progress=lambda n, total: False)
        raise AssertionError("中止されるはず")
    except EditError:
        pass
    assert text(doc, 0).strip() == "" and not doc.can_undo()
    doc.close()
    print("test_phase13: OK")


if __name__ == "__main__":
    run()
