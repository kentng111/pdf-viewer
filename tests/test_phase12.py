r"""第12段階（内容の編集）の編集モデルのテスト: .venv\Scripts\python tests\test_phase12.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer import annots as A  # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402


def text(doc, i):
    ref = doc.pages[i]
    return doc.sources[ref.src].doc[ref.index].get_text()


def run():
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    for i in range(3):
        p = d.new_page(width=595, height=842)
        p.insert_text((72, 100), f"Secret{i + 1} public", fontsize=14)
    d[2].set_rotation(90)
    d.save(a)
    d.close()
    doc = PdfDocument.open(a)

    # ---- 墨消し: 範囲指定 → 実行で文字が消える。元に戻せる
    ref = doc.pages[0]
    page = doc.sources[ref.src].doc[ref.index]
    hit = page.search_for("Secret1")[0]
    doc.add_annot(A.AnnotSpec("redact", ref.src, ref.index, rect=tuple(hit)))
    assert doc.pending_redactions()
    assert "Secret1" in text(doc, 0)
    assert doc.apply_redactions() == 1
    assert "Secret1" not in text(doc, 0) and "public" in text(doc, 0), text(doc, 0)
    assert not doc.pending_redactions()
    doc.undo()
    assert "Secret1" in text(doc, 0) and doc.pending_redactions()
    doc.redo()
    try:
        doc.apply_redactions()
        raise AssertionError("no redactions should fail")
    except Exception as e:
        assert "墨消し" in str(e)

    # ---- まとめて追加（元に戻すは1回）
    specs = [A.AnnotSpec("redact", doc.pages[i].src, doc.pages[i].index, rect=(70, 85, 140, 105)) for i in (1, 2)]
    keys = doc.add_annots(specs, "検索結果を墨消しの範囲に")
    assert len(keys) == 2 and len(doc.pending_redactions()) == 2
    doc.undo()
    assert not doc.pending_redactions()

    # ---- 白塗り・保存で残る
    ref = doc.pages[1]
    k = doc.add_annot(A.AnnotSpec("whiteout", ref.src, ref.index, rect=(60, 80, 200, 110), fill=(1, 1, 1)))
    # ---- 大きさの変更
    doc.update_annot(k, rect=(60, 80, 300, 140))
    assert doc.annots[k].rect == (60, 80, 300, 140)
    ink = A.AnnotSpec("ink", 0, 0, rect=(0, 0, 10, 10), points=(((0, 0), (10, 10)),))
    r2 = ink.resized((0, 0, 20, 40))
    assert r2.points == (((0, 0), (20, 40)),), r2.points

    # ---- 直接書き込み（文字・画像。回転ページでも）
    doc.put_text(0, fitz.Rect(72, 300, 400, 340), "Hello 日本語", 14)
    assert "Hello" in text(doc, 0)
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20), False)
    pix.clear_with(200)
    png = os.path.join(tmp, "x.png")
    pix.save(png)
    doc.put_image(2, fitz.Rect(100, 100, 300, 200), png)
    ref = doc.pages[2]
    pg = doc.sources[ref.src].doc[ref.index]
    imgs = pg.get_image_info()
    assert len(imgs) == 1
    bb = fitz.Rect(imgs[0]["bbox"]) * pg.rotation_matrix    # 表示座標で指定範囲内
    assert fitz.Rect(98, 98, 302, 202).contains(bb), bb

    # ---- リンク: 追加・削除・ページを並べ替えても移動先が保たれる
    doc.add_link(0, fitz.Rect(72, 400, 200, 420), ("page", 2))
    doc.add_link(1, fitz.Rect(72, 400, 200, 420), ("uri", "https://example.com/"))
    l0 = doc.links(0)
    assert len(l0) == 1 and l0[0]["_target"] == (doc.pages[2].src, doc.pages[2].index)
    doc.move([2], 0)                   # 移動先のページを先頭へ
    assert doc.links(1)[0]["_target"] == (doc.pages[0].src, doc.pages[0].index)
    out = os.path.join(tmp, "out.pdf")
    doc.save(out)
    o = fitz.open(out)
    # 移動先のページを探す（並べ替え後の「元の3ページ目」）
    found = False
    for pno in range(o.page_count):
        for ln in o[pno].get_links():
            if ln["kind"] == fitz.LINK_GOTO:
                assert "Secret3" in o[ln["page"]].get_text(), ln
                found = True
            if ln["kind"] == fitz.LINK_URI:
                assert ln["uri"] == "https://example.com/"
    assert found
    o.close()

    # 削除・変更（保存後に開き直したもの）
    doc2 = PdfDocument.open(out)
    i_goto = next(i for i in range(doc2.page_count) if any(l["kind"] == fitz.LINK_GOTO for l in doc2.links(i)))
    ln = doc2.links(i_goto)[0]
    doc2.add_link(i_goto, ln["from"], ("uri", "https://changed.example/"), replace_link=ln)
    lk = doc2.links(i_goto)
    assert len(lk) == 1 and lk[0].get("uri") == "https://changed.example/", lk
    doc2.delete_link(i_goto, lk[0])
    assert doc2.links(i_goto) == []
    out2 = os.path.join(tmp, "out2.pdf")
    doc2.save(out2)
    o = fitz.open(out2)
    assert o[i_goto].get_links() == []
    o.close()
    doc2.undo()
    assert len(doc2.links(i_goto)) == 1
    print("all phase12 tests passed")


if __name__ == "__main__":
    run()
