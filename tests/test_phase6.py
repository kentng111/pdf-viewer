r"""第6段階（注釈）の編集モデルのテスト: .venv\Scripts\python tests\test_phase6.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from pdfviewer.annots import AnnotSpec  # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402
from pdfviewer.stamps import preset_stamp  # noqa: E402


def make_pdf(path):
    d = fitz.open()
    for i in range(3):
        p = d.new_page()
        p.insert_text((72, 100), f"Hello page {i + 1}", fontsize=20)
    d[0].add_rect_annot(fitz.Rect(300, 300, 400, 380)).update()     # 元からある注釈
    d[2].set_rotation(90)
    d.save(path)
    d.close()


def white(pix, x, y):
    return pix.pixel(x, y) == (255, 255, 255)


def run():
    app = QGuiApplication.instance() or QGuiApplication([])  # スタンプ画像を Qt で作るため
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    make_pdf(a)
    doc = PdfDocument.open(a)
    assert [x["kind"] for x in doc.page_annots(0)] == ["rect"]

    # ハイライト（文字の矩形から）
    words = doc.sources[0].doc[0].search_for("Hello")
    k1 = doc.add_annot(AnnotSpec("highlight", 0, 0, rect=tuple(words[0]), points=(tuple(words[0]),),
                                 color=(1, 1, 0)))
    pix = doc.render(0, 1)
    c = pix.pixel(int(words[0].x0) + 3, int(words[0].y0) + 3)
    assert c[2] < 200 and c[0] > 200, c          # 黄色くなった
    # 図形・線・ペン・付箋・テキストボックス・スタンプ
    doc.add_annot(AnnotSpec("rect", 0, 1, rect=(100, 200, 200, 260), color=(1, 0, 0), width=3))
    doc.add_annot(AnnotSpec("arrow", 0, 1, rect=(100, 300, 300, 300), points=((100, 300), (300, 320)), color=(0, 0, 1)))
    doc.add_annot(AnnotSpec("ink", 0, 1, rect=(100, 400, 200, 450), points=(((100, 400), (150, 450), (200, 400)),)))
    doc.add_annot(AnnotSpec("note", 0, 1, rect=(400, 100, 420, 120), text="メモです"))
    doc.add_annot(AnnotSpec("freetext", 0, 1, rect=(100, 500, 400, 540), text="日本語のテキスト", color=(0, 0, 0)))
    png, ratio = preset_stamp("approved")
    ks = doc.add_annot(AnnotSpec("stamp", 0, 1, rect=(300, 600, 300 + 60 * ratio, 660), image=png))
    kinds = sorted(x["kind"] for x in doc.page_annots(1))
    assert kinds == ["arrow", "freetext", "ink", "note", "rect", "stamp"], kinds
    pix = doc.render(1, 1)
    assert not white(pix, 150, 200)                  # 四角の枠
    assert any(not white(pix, x, y) for x in range(302, 300 + int(60 * ratio) - 2, 3)
               for y in range(602, 658, 3)), "stamp drawn"
    ft = [x for x in doc.page_annots(1) if x["kind"] == "freetext"][0]
    assert any(not white(pix, x, y) for x in range(105, 300, 3) for y in range(505, 535, 3)), "freetext text drawn"

    # 回転したページ: 表示座標 → 回転前の座標に直して追加すると、表示上の同じ場所に出る
    x0, y0 = doc.to_unrotated(2, 50, 50)
    x1, y1 = doc.to_unrotated(2, 150, 120)
    r = fitz.Rect(x0, y0, x1, y1)
    r.normalize()
    doc.add_annot(AnnotSpec("rect", 0, 2, rect=tuple(r), color=(1, 0, 0), width=4))
    pix = doc.render(2, 1)
    assert not white(pix, 50, 85) and white(pix, 300, 300), "rect on rotated page at displayed position"
    shown = [x for x in doc.page_annots(2) if x["kind"] == "rect"][0]["rect"]
    assert abs(shown.x0 - 50) < 3 and abs(shown.y0 - 50) < 3, shown

    # 変更（移動・色）と元に戻す
    y_before = [x for x in doc.page_annots(1) if x["kind"] == "stamp"][0]["rect"].y0
    doc.update_annot(ks, move=(0, -100))
    st = [x for x in doc.page_annots(1) if x["kind"] == "stamp"][0]["rect"]
    assert abs(st.y0 - (y_before - 100)) < 2, st
    doc.undo()
    st = [x for x in doc.page_annots(1) if x["kind"] == "stamp"][0]["rect"]
    assert abs(st.y0 - y_before) < 2, st
    doc.update_annot(k1, color=(0, 1, 0))
    doc.undo()

    # 元からある注釈の削除（元に戻せる・保存すると消える）
    orig = doc.page_annots(0)[0]["key"] if doc.page_annots(0)[0]["kind"] == "rect" else doc.page_annots(0)[1]["key"]
    doc.delete_annot(orig)
    assert [x["kind"] for x in doc.page_annots(0)] == ["highlight"]
    doc.undo()
    assert sorted(x["kind"] for x in doc.page_annots(0)) == ["highlight", "rect"]
    doc.redo()

    # 表示 / 非表示
    doc.show_annots = False
    assert white(doc.render(1, 1), 150, 200)
    doc.show_annots = True

    out = os.path.join(tmp, "out.pdf")
    doc.save(out)
    with fitz.open(out) as d:
        p0 = [x.type[1] for x in d[0].annots()]
        p1 = sorted(x.type[1] for x in d[1].annots())
    assert p0 == ["Highlight"], p0
    assert p1 == ["FreeText", "Ink", "Line", "Square", "Stamp", "Text"], p1

    # 全部元に戻すと未変更
    while doc.can_undo():
        doc.undo()
    assert sorted(x["kind"] for x in doc.page_annots(1)) == []
    doc.close()
    print("all phase6 tests passed")


def test_phase6():
    run()


if __name__ == "__main__":
    run()
