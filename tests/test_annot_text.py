r"""テキストボックス注釈のフォント・背景・縁取り・位置: .venv\Scripts\python tests\test_annot_text.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer import annot_text as T  # noqa: E402
from pdfviewer.annots import AnnotSpec  # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402

ok = ng = 0


def check(name, cond):
    global ok, ng
    print(("OK " if cond else "NG ") + name)
    ok, ng = ok + bool(cond), ng + (not cond)


def color_at(pix, x, y):
    return pix.pixel(int(x), int(y))


def run():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    d.new_page()
    d.new_page().set_rotation(90)
    d.save(path)
    d.close()

    check("既定のフォントは Noto Sans JP（なければ代わり）", T.font_name("") in T.FALLBACK_FONTS)
    check("知らないフォントは代わりのフォントになる", T.font_path("そんなフォントはない") == T.font_path(""))
    lines = T.wrap("あいうえお、かきくけこ", T.font_path(""), T.font_path(""), 10, 50)
    check("幅で折り返す", len(lines) >= 2 and all(T._width(s, T.font_path(""), T.font_path(""), 10) <= 52 for s in lines))
    check("句読点は行の頭に来ない", not any(s.startswith("、") for s in lines))
    check("改行はそのまま", len(T.wrap("a\nb", None, None, 10, 500)) == 2)

    doc = PdfDocument.open(path)
    spec = AnnotSpec("freetext", doc.pages[0].src, doc.pages[0].index, rect=(100, 100, 300, 200),
                     text="注釈の文字", color=(0.8, 0, 0), fontsize=16, width=0)
    key = doc.add_annot(spec)
    page = doc.sources[spec.src].doc[spec.index]
    pix = page.get_pixmap()
    # 文字が描かれている（枠の中に赤っぽい点がある）
    reds = sum(1 for x in range(100, 300, 2) for y in range(100, 200, 2)
               if (lambda c: c[0] > 150 and c[1] < 100)(color_at(pix, x, y)))
    check("選んだ色で文字が描かれる", reds > 10)
    check("文字はほかのビューア用に /Contents にも入る",
          any((a.info or {}).get("content") == "注釈の文字" for a in page.annots()))

    # 背景・行の背景・縁取り・位置
    k2 = doc.edit_text(key, fill=(1, 1, 0), align=2, valign=2)
    check("同じキーのまま変えられる", k2 == key and doc.annots[key].align == 2 and doc.annots[key].fill == (1, 1, 0))
    pix = page.get_pixmap()
    check("ボックスの背景色", color_at(pix, 105, 105)[:3] == (255, 255, 0))
    # 右下に寄せたので、左上には文字がない・右下にはある
    def red_in(x0, y0, x1, y1):
        return sum(1 for x in range(x0, x1, 2) for y in range(y0, y1, 2)
                   if (lambda c: c[0] > 150 and c[1] < 100 and c[2] < 100)(color_at(pix, x, y)))
    check("右下に合わせる", red_in(200, 160, 300, 200) > 5 and red_in(100, 100, 200, 150) == 0)
    doc.edit_text(key, fill=None, text_bg=(0, 0, 1), align=0, valign=0)
    pix = page.get_pixmap()
    blue = sum(1 for x in range(100, 200, 2) for y in range(100, 130, 2) if color_at(pix, x, y)[:3] == (0, 0, 255))
    check("文字の行だけの背景（左上）", blue > 20 and color_at(pix, 290, 190)[:3] == (255, 255, 255))
    doc.edit_text(key, text_bg=None, halo=(0, 1, 0))
    pix = page.get_pixmap()
    green = sum(1 for x in range(100, 200) for y in range(100, 130)
                if (lambda c: c[1] > 150 and c[0] < 120 and c[2] < 120)(color_at(pix, x, y)))
    check("縁取り（文字のまわりだけに色）", 5 < green < 1500)
    doc.edit_text(key, font="MS Gothic", fontsize=20)
    doc.edit_text(key, width=2)
    pix = page.get_pixmap()
    check("枠線（太さ > 0）", color_at(pix, 100, 150)[:3] == (204, 0, 0) or color_at(pix, 101, 150)[:3] == (204, 0, 0))
    doc.undo()
    check("フォントと文字サイズを変えられる", doc.annots[key].font == "MS Gothic" and doc.annots[key].fontsize == 20)
    doc.undo()
    check("元に戻せる", doc.annots[key].font == "" and doc.annots[key].halo == (0, 1, 0))

    # 回転したページ
    spec2 = AnnotSpec("freetext", doc.pages[1].src, doc.pages[1].index, rect=(100, 100, 200, 300),
                      text="回転", color=(0, 0, 0), fontsize=14)
    doc.add_annot(spec2)
    p2 = doc.sources[spec2.src].doc[spec2.index]
    check("回転したページでも文字として読める", "回転" in p2.get_text())

    # 保存して開き直す → 同じ設定が読める・変えられる
    out = os.path.join(tmp, "b.pdf")
    doc.save(out)
    size = os.path.getsize(out)
    check("フォントは使った文字だけ埋め込む（小さい）", size < 400_000)
    doc2 = PdfDocument.open(out)
    anns = [a for a in doc2.page_annots(0) if a["kind"] == "freetext"]
    check("保存したテキストボックスを読める", len(anns) == 1)
    xkey = anns[0]["key"]
    st = doc2.text_spec(xkey)
    check("開き直しても設定が残る", st is not None and st.halo == (0, 1, 0) and st.text == "注釈の文字")
    nkey = doc2.edit_text(xkey, text="書き直し")
    check("開き直したものも書き直せる（このアプリの注釈に置き換え）", nkey.startswith("n")
          and [a["key"] for a in doc2.page_annots(0) if a["kind"] == "freetext"] == [nkey])
    check("書き直した文字", doc2.text_spec(nkey).text == "書き直し" and doc2.text_spec(nkey).halo == (0, 1, 0))
    doc2.undo()
    check("元に戻すと元の注釈に戻る", [a["key"] for a in doc2.page_annots(0) if a["kind"] == "freetext"] == [xkey])
    doc2.update_annot(xkey, move=(10, 0))
    pg = doc2.sources[0].doc[0]
    a = [x for x in pg.annots() if x.type[0] == fitz.PDF_ANNOT_FREE_TEXT][0]
    sd = doc2.sources[0].doc
    ap = sd.xref_stream(int(sd.xref_get_key(a.xref, "AP/N")[1].split()[0]))
    check("動かしても同じ見た目（自分で描いた見た目のまま）", T.read_style(sd, a.xref) is not None and ap.startswith(b"q ")
          and abs(a.rect.x0 - 110) < 1)
    print(f"結果: OK {ok} / NG {ng}")


if __name__ == "__main__":
    run()
    sys.exit(1 if ng else 0)
