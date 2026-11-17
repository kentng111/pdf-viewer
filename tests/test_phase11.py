r"""第11段階（ページの加工）の編集モデルのテスト: .venv\Scripts\python tests\test_phase11.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.document import PdfDocument  # noqa: E402


def words(doc, i):
    ref = doc.pages[i]
    p = doc.sources[ref.src].doc[ref.index]
    m = p.rotation_matrix
    return [(w[4], fitz.Rect(w[:4]) * m) for w in p.get_text("words")]


def red_png(w=100, h=50):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pix.set_rect(fitz.IRect(0, 0, w // 2, h), (255, 0, 0))
    pix.set_rect(fitz.IRect(w // 2, 0, w, h), (0, 0, 255))
    return pix.tobytes("png"), w / h


def run():
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    for i in range(4):
        p = d.new_page(width=595, height=842)
        p.draw_rect(fitz.Rect(150, 200, 450, 600), color=(0, 0, 0), fill=(0.2, 0.2, 0.2))
        p.insert_text((160, 190), f"Page{i + 1}", fontsize=12)
    d[1].set_rotation(90)
    d.save(a)
    d.close()
    doc = PdfDocument.open(a)

    # 余白の検出（表示座標）
    bb = doc.content_bbox(0)
    assert abs(bb.x0 - 150) < 4 and abs(bb.y1 - 600) < 4 and bb.y0 < 190, bb
    bb1 = doc.content_bbox(1)                       # 回転ページは表示上の座標
    assert doc.page_size(1) == (842, 595) and bb1.width > bb1.height, bb1

    # 自動トリミング → ページが中身の大きさに、文字はそのまま
    doc.crop([0, 1], auto=True, pad=6)
    w0, h0 = doc.page_size(0)
    assert abs(w0 - (bb.width + 12)) < 3 and abs(h0 - (bb.height + 12)) < 3, (w0, h0)
    assert doc.page_size(1)[0] > doc.page_size(1)[1]
    assert any(t == "Page1" for t, _r in words(doc, 0))
    # 2回目（余白指定）もずれない
    doc.crop([0], margins=(10, 10, 10, 10))
    assert abs(doc.page_size(0)[0] - (w0 - 20)) < 1
    doc.undo()
    doc.undo()
    assert doc.page_size(0) == (595, 842)

    # 大きさ変更（A3 へ。回転ページは横向きの A3）
    doc.resize([0, 1], (842, 1191))
    assert doc.page_size(0) == (842, 1191) and doc.page_size(1) == (1191, 842), (doc.page_size(0), doc.page_size(1))
    t = dict(words(doc, 0))
    assert "Page1" in t and t["Page1"].x0 > 200      # 拡大されて右へ
    doc.undo()

    # ページ番号（回転ページでも表示の下中央に、左から右へ）
    doc.add_page_numbers(range(4), "- {n} / {total} -", "bc", start=1, fontsize=10, margin=20)
    for i in range(4):
        pw, ph = doc.page_size(i)
        nums = [r for t2, r in words(doc, i) if t2 == f"{i + 1}"]
        assert nums, (i, words(doc, i))
        r = nums[0]
        assert abs(r.y1 - (ph - 20)) < 6 and abs((r.x0 + r.x1) / 2 - pw / 2) < 40, (i, r, pw, ph)
    doc.undo()
    doc.add_page_numbers([0], "ページ {n}", "tr", start=5)
    t = [t2 for t2, _r in words(doc, 0)]
    assert "ページ" in " ".join(t) and "5" in t, t
    doc.undo()

    # 透かし（回転ページでも左が赤・右が青のまま）
    png, ratio = red_png()
    doc.add_watermark([0, 1], png, ratio, size=0.5)
    for i in (0, 1):
        pw, ph = doc.page_size(i)
        pix = doc.render(i, 1)
        left = pix.pixel(int(pw / 2 - pw * 0.1), int(ph / 2))
        right = pix.pixel(int(pw / 2 + pw * 0.1), int(ph / 2))
        assert left[0] > 200 and right[2] > 200, (i, left, right)
    doc.undo()

    # N アップ（4ページ → 2アップで 2枚、横向き A4）
    n = doc.nup_document(2)
    assert n.page_count == 2 and n.page_size(0) == (842, 595) and n.path is None
    t = [t2 for t2, _r in words(n, 0)]
    assert "Page1" in t and "Page2" in t, t
    n4 = doc.nup_document(4, border=True)
    assert n4.page_count == 1
    out = os.path.join(tmp, "nup.pdf")
    n4.save(out)
    print("all phase11 tests passed")


def test_phase11():
    run()


if __name__ == "__main__":
    run()
