r"""一覧・詳細ビュー用の編集モデルのテスト（別ウィンドウからのページ・差し替え・ページ情報）:
.venv\Scripts\python tests\test_views.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.document import PdfDocument  # noqa: E402


def make(path, n, prefix, size=(595, 842)):
    d = fitz.open()
    for i in range(n):
        p = d.new_page(width=size[0], height=size[1])
        p.insert_text((72, 100), f"{prefix}{i + 1} hello world", fontsize=14)
    d.save(path)
    d.close()


def texts(doc):
    out = []
    for r in doc.pages:
        t = doc.sources[r.src].doc[r.index].get_text().split()
        out.append(t[0] if t else "")
    return out


def run():
    tmp = tempfile.mkdtemp()
    a, b = os.path.join(tmp, "a.pdf"), os.path.join(tmp, "b.pdf")
    make(a, 4, "A")
    make(b, 3, "B", (842, 595))
    da, db = PdfDocument.open(a), PdfDocument.open(b)

    # 別ウィンドウから: PDF データで挿入・差し替え
    out = db.build([0, 2], with_toc=False)
    data = out.tobytes()
    out.close()
    res = da.insert_pdf_bytes(data, 1)
    assert res == [1, 2] and texts(da) == ["A1", "B1", "B3", "A2", "A3", "A4"], texts(da)
    da.undo()
    res = da.insert_pdf_bytes(data, 0, replace=2)
    assert res == [2, 3] and texts(da) == ["A1", "A2", "B1", "B3", "A4"], texts(da)
    da.undo()
    assert texts(da) == ["A1", "A2", "A3", "A4"]
    try:
        da.insert_pdf_bytes(b"not a pdf", 0)
        raise AssertionError("bad data should fail")
    except Exception as e:
        assert "読み込めません" in str(e), e

    # 同じアプリの別タブから差し替え
    res = da.insert_from(db, [1], 0, replace=0)
    assert res == [0] and texts(da) == ["B2", "A2", "A3", "A4"], texts(da)
    da.save(os.path.join(tmp, "out.pdf"))
    o = fitz.open(os.path.join(tmp, "out.pdf"))
    assert o.page_count == 4 and o[0].rect.width > o[0].rect.height
    o.close()

    # ページの情報
    info = da.page_details(1)
    assert info["chars"] > 5 and info["words"] == 3 and info["fonts"] == 1, info
    assert info["first_line"].startswith("A2") and info["source_page"] == 2
    assert round(info["width"]) == 595 and info["rotation"] == 0
    assert da.page_details(0)["width"] > da.page_details(0)["height"]
    da.rotate([1], 90)
    assert da.page_details(1)["rotation"] == 90
    print("all views tests passed")


if __name__ == "__main__":
    run()
