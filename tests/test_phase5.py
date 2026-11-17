r"""第5段階の編集モデルのテスト: .venv\Scripts\python tests\test_phase5.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.document import EditError, PdfDocument  # noqa: E402
from pdfviewer.printing import parse_ranges  # noqa: E402


def make_pdf(path, n, label, toc=None, form=False, color=False):
    d = fitz.open()
    for i in range(n):
        p = d.new_page()
        p.insert_text((72, 72), f"{label}{i + 1}", color=(1, 0, 0) if color else (0, 0, 0))
        if color:
            p.draw_rect(fitz.Rect(72, 100, 200, 160), fill=(0, 0, 1))
    if form:
        w = fitz.Widget()
        w.field_type, w.field_name, w.rect, w.field_value = fitz.PDF_WIDGET_TYPE_TEXT, "name", fitz.Rect(72, 200, 300, 224), ""
        d[0].add_widget(w)
        c = fitz.Widget()
        c.field_type, c.field_name, c.rect, c.field_value = fitz.PDF_WIDGET_TYPE_CHECKBOX, "agree", fitz.Rect(72, 240, 90, 258), False
        d[0].add_widget(c)
    if toc:
        d.set_toc(toc)
    d.save(path)
    d.close()


def texts(path):
    with fitz.open(path) as d:
        return [d[i].get_text().strip().split("\n")[0] for i in range(len(d))]


def run():
    tmp = tempfile.mkdtemp()
    a, b, c = (os.path.join(tmp, f"{x}.pdf") for x in "abc")
    make_pdf(a, 4, "A", toc=[[1, "A-top", 1], [2, "A-sub", 3]], form=True)
    make_pdf(b, 3, "B")
    make_pdf(c, 2, "C", color=True)

    assert parse_ranges("1-3, 5, 8-", 9) == [0, 1, 2, 4, 7, 8]
    assert parse_ranges("2,x", 9) is None

    # 結合（ファイル名のしおり付き）
    m = PdfDocument.merge([a, b], bookmarks=True)
    assert m.page_count == 7 and m.path is None and m.is_modified
    out = os.path.join(tmp, "merged.pdf")
    m.save(out)
    with fitz.open(out) as d:
        toc = d.get_toc()
    assert toc == [[1, "a", 1], [2, "A-top", 1], [3, "A-sub", 3], [1, "b", 5]], toc
    m.close()

    doc = PdfDocument.open(a)
    # 差し替え（連続: 枚数が違ってもよい）
    assert doc.replace_pages([1, 2], b, [0, 1, 2]) == [1, 2, 3]
    assert [p.index for p in doc.pages] == [0, 0, 1, 2, 3] and doc.pages[1].src == 1
    doc.undo()
    # 差し替え（飛び飛び: 同じ枚数が必要）
    try:
        doc.replace_pages([0, 2], b, [0])
        raise AssertionError("枚数違いは拒否されるべき")
    except EditError:
        pass
    doc.replace_pages([0, 2], b, [1, 2])
    assert [(p.src, p.index) for p in doc.pages][:3] == [(2, 1), (0, 1), (2, 2)]
    doc.undo()

    # しおりの編集（元に戻せる・保存される）
    entries = doc.outline_entries()
    assert entries[0][:4] == (1, "A-top", 0, 0)
    doc.set_outline(entries + [(1, "新しい", 0, 3, None)])
    assert doc.outline_entries()[-1][1] == "新しい"
    doc.undo()
    assert len(doc.outline_entries()) == 2
    doc.redo()

    # フォーム入力
    fields = {f["name"]: f for f in doc.form_fields()}
    assert set(fields) == {"name", "agree"}
    doc.set_form_value(fields["name"]["key"], "山田", "name")
    doc.set_form_value(fields["agree"]["key"], True, "agree")
    assert {f["name"]: f["value"] for f in doc.form_fields()} == {"name": "山田", "agree": True}
    v0 = doc.page_version(0)
    doc.undo()
    assert {f["name"]: f["value"] for f in doc.form_fields()}["agree"] is False
    assert doc.page_version(0) != v0, "undo で描画し直す"
    doc.redo()
    saved = os.path.join(tmp, "filled.pdf")
    doc.save(saved)
    with fitz.open(saved) as d:
        vals = {w.field_name: w.field_value for w in d[0].widgets()}
        toc = d.get_toc()
    assert vals["name"] == "山田" and vals["agree"] not in (False, "Off"), vals
    assert toc[-1][1] == "新しい"
    assert not doc.is_modified
    doc.close()

    # 白黒（文字は残る・元に戻せる）
    g = PdfDocument.open(c)
    pix0 = g.render(0, 1).pixel(100, 130)
    g.grayscale([0])
    p = g.render(0, 1).pixel(100, 130)
    assert pix0 != p and p[0] == p[1] == p[2], (pix0, p)
    assert "C1" in g.sources[g.pages[0].src].doc[0].get_text()
    g.undo()
    assert g.render(0, 1).pixel(100, 130) == pix0
    # 圧縮して保存
    before, after = g.save_compressed(os.path.join(tmp, "small.pdf"), 100, 60)
    assert after > 0 and texts(os.path.join(tmp, "small.pdf")) == ["C1", "C2"]
    g.close()
    print("all phase5 tests passed")


def test_phase5():
    run()


if __name__ == "__main__":
    run()
