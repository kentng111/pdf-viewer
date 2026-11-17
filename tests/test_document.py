r"""編集モデルの自動テスト: .venv\Scripts\python -m pytest tests  または  python tests\test_document.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.document import EditError, PdfDocument  # noqa: E402


def make_pdf(path, n, label, toc=None):
    d = fitz.open()
    for i in range(n):
        p = d.new_page()
        p.insert_text((72, 72), f"{label}{i + 1}")
    if toc:
        d.set_toc(toc)
    d.save(path)
    d.close()


def texts(path):
    with fitz.open(path) as d:
        return [d[i].get_text().strip() for i in range(len(d))], [d[i].rotation for i in range(len(d))]


def run():
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    b = os.path.join(tmp, "b.pdf")
    make_pdf(a, 5, "A", toc=[[1, "top", 1], [2, "child", 3], [1, "end", 5]])
    make_pdf(b, 2, "B")
    orig = open(a, "rb").read()

    doc = PdfDocument.open(a)
    assert doc.page_count == 5 and not doc.is_modified

    assert doc.move([0], 3) == [2]                      # A1 を A3 の後ろへ
    assert [p.index for p in doc.pages] == [1, 2, 0, 3, 4]
    assert doc.move([3, 4], 0) == [0, 1]
    assert [p.index for p in doc.pages] == [3, 4, 1, 2, 0]
    doc.undo(); doc.undo()
    assert not doc.is_modified, "全部 undo したら未変更に戻る"
    doc.redo()
    assert [p.index for p in doc.pages] == [1, 2, 0, 3, 4]
    doc.undo()

    doc.rotate([1], 90); doc.rotate([1], 90); doc.rotate([2], -90)
    assert doc.page_size(1) == doc.page_size(0)          # 180度はサイズ同じ
    assert doc.page_size(2) == (doc.page_size(0)[1], doc.page_size(0)[0])
    assert doc.delete([0, 4]) == 0
    try:
        doc.delete(list(range(doc.page_count)))
        raise AssertionError("全削除は拒否されるべき")
    except EditError:
        pass
    doc.insert_pdf(b, 1)
    doc.duplicate([0])
    assert open(a, "rb").read() == orig, "保存前に元ファイルは変わらない"

    bak = doc.save(a, backup=True)
    assert bak == a + ".bak" and open(bak, "rb").read() == orig
    t, rot = texts(a)
    assert t == ["A2", "A2", "B1", "B2", "A3", "A4"], t
    assert rot == [180, 180, 0, 0, 270, 0], rot
    with fitz.open(a) as d:
        toc = d.get_toc()
    assert toc == [[1, "child", 5]], toc                 # A1/A5 のしおりは消え、A3 は5ページ目へ
    assert not doc.is_modified

    # ページラベル（i, ii, 1, 2...）は並べ替え・削除しても番号が引き継がれる
    lab = os.path.join(tmp, "lab.pdf")
    d = fitz.open()
    for _ in range(5):
        d.new_page()
    d.set_page_labels([{"startpage": 0, "prefix": "", "style": "r", "firstpagenum": 1},
                       {"startpage": 2, "prefix": "", "style": "D", "firstpagenum": 1}])
    d.save(lab)
    d.close()
    ld = PdfDocument.open(lab)
    ld.delete([1])
    ld.move([3], 0)       # 元の5ページ目（ラベル 3）を先頭へ
    ld.save(lab, backup=False)
    with fitz.open(lab) as d:
        labels = [d[i].get_label() for i in range(len(d))]
    assert labels == ["3", "i", "1", "2"], labels
    ld.close()

    doc.extract([2, 3], os.path.join(tmp, "x.pdf"))
    assert texts(os.path.join(tmp, "x.pdf"))[0] == ["B1", "B2"]

    doc.undo()                                           # 保存後も undo できる
    assert doc.is_modified
    doc.save(a, backup=True)
    assert texts(a)[0] == ["A2", "B1", "B2", "A3", "A4"]
    assert texts(a + ".bak")[0] == ["A2", "A2", "B1", "B2", "A3", "A4"]
    doc.close()
    print("all document tests passed")


def test_document():
    run()


if __name__ == "__main__":
    run()
