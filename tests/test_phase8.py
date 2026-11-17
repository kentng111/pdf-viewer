r"""第8段階（ページの追加と並べ替え）の編集モデルのテスト: .venv\Scripts\python tests\test_phase8.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.document import EditError, PdfDocument  # noqa: E402


def make_pdf(path, n, label, size=(595, 842)):
    d = fitz.open()
    for i in range(n):
        d.new_page(width=size[0], height=size[1]).insert_text((72, 72), f"{label}{i + 1}")
    d.save(path)
    d.close()


def make_png(path, w, h):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pix.set_rect(pix.irect, (200, 60, 60))
    pix.save(path)


def labels(doc):
    out = []
    for i in range(doc.page_count):
        ref = doc.pages[i]
        t = doc.sources[ref.src].doc[ref.index].get_text().strip()
        out.append(t or "_")
    return out


def run():
    tmp = tempfile.mkdtemp()
    a, b = os.path.join(tmp, "a.pdf"), os.path.join(tmp, "b.pdf")
    make_pdf(a, 6, "A")
    make_pdf(b, 2, "B", size=(842, 595))
    img_tall, img_wide = os.path.join(tmp, "t.png"), os.path.join(tmp, "w.png")
    make_png(img_tall, 300, 600)
    make_png(img_wide, 800, 400)

    doc = PdfDocument.open(a)
    # 白紙ページ（隣と同じ大きさ）
    assert doc.insert_blank(2, 2) == [2, 3]
    assert labels(doc)[:5] == ["A1", "A2", "_", "_", "A3"] and doc.page_size(2) == (595, 842)
    doc.undo()
    doc.insert_blank(0, 1, (842, 595))
    assert doc.page_size(0) == (842, 595)
    doc.undo()

    # 画像をページとして（A4 に収める: 横長の画像は横向き）
    rows = doc.insert_images([img_tall, img_wide], 1)
    assert rows == [1, 2] and doc.page_size(1) == (595, 842) and doc.page_size(2) == (842, 595)
    doc.undo()
    doc.insert_images([img_wide], 0, fit="image")
    w, h = doc.page_size(0)
    assert abs(w - 800 * 72 / 96) < 1 and abs(h - 400 * 72 / 96) < 1, (w, h)
    doc.undo()

    # 逆順
    doc.reverse()
    assert labels(doc) == ["A6", "A5", "A4", "A3", "A2", "A1"]
    doc.undo()
    doc.reverse([0, 2, 4])
    assert labels(doc) == ["A5", "A2", "A3", "A4", "A1", "A6"]
    doc.undo()

    # 両面スキャン: 表 1,3,5 / 裏（逆順に入っている）6,4,2 → 1..6
    d2 = PdfDocument.open(a)
    d2.pages = [d2.pages[i] for i in (0, 2, 4, 5, 3, 1)]
    d2.interleave()
    assert labels(d2) == ["A1", "A2", "A3", "A4", "A5", "A6"], labels(d2)
    d2.undo()
    d2.interleave(reverse_back=False)
    assert labels(d2) == ["A1", "A6", "A3", "A4", "A5", "A2"], labels(d2)
    try:
        d2.interleave([0, 2])
        raise AssertionError("飛び飛びは拒否されるべき")
    except EditError:
        pass

    # 別の文書からコピー（回転込み）
    other = PdfDocument.open(b)
    other.rotate([1], 90)
    rows = doc.insert_from(other, [1], 6)
    assert rows == [6] and labels(doc)[-1] == "B2" and doc.page_size(6) == (595, 842)
    out = os.path.join(tmp, "out.pdf")
    doc.save(out)
    with fitz.open(out) as d:
        assert len(d) == 7 and d[6].get_text().strip() == "B2"

    # 画像から新しい PDF
    n = PdfDocument.from_images([img_tall, img_wide])
    assert n.page_count == 2 and n.path is None and n.is_modified
    n.save(os.path.join(tmp, "imgs.pdf"))
    print("all phase8 tests passed")


def test_phase8():
    run()


if __name__ == "__main__":
    run()
