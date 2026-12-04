"""ページのタグ（PDF の中に保存）の確認。

  .venv\\Scripts\\python tests\\test_page_tags.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pymupdf as fitz                     # noqa: E402

from pdfviewer import page_tags as T       # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402

ok = ng = 0


def check(name, cond):
    global ok, ng
    print(("OK " if cond else "NG ") + name)
    if cond:
        ok += 1
    else:
        ng += 1


tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "a.pdf")
d = fitz.open()
for k in range(5):
    d.new_page().insert_text((72, 72), f"page {k + 1}")
d.save(src)
d.close()

# 部品
check("split_text: 区切りと重複", T.split_text(" 図面、確認, 図面 ,,\n修正 ") == ("図面", "確認", "修正"))

doc = PdfDocument.open(src)
check("最初はタグなし・未変更", doc.all_tags() == [] and not doc.is_modified)

doc.add_tags([0, 2], ["図面", "確認"])
doc.add_tags([2, 4], ["修正"])
check("page_tags", doc.page_tags(2) == ("図面", "確認", "修正"))
check("all_tags の数", dict(doc.all_tags()) == {"図面": 2, "確認": 2, "修正": 2})
check("pages_with_tag", doc.pages_with_tag("修正") == [2, 4] and doc.pages_with_tag() == [0, 2, 4])
check("変更あり", doc.is_modified)

# 並べ替えてもページに付いてくる
doc.move([4], 0)
check("移動してもタグが付いてくる", doc.page_tags(0) == ("修正",) and doc.pages_with_tag("修正") == [0, 3])

# 元に戻す・やり直し
doc.undo()
check("元に戻す（移動）", doc.pages_with_tag("修正") == [2, 4])
doc.undo()
check("元に戻す（タグ）", doc.pages_with_tag("修正") == [])
doc.redo()
check("やり直し", doc.pages_with_tag("修正") == [2, 4])

doc.remove_tags([2], ["確認"])
check("外す", doc.page_tags(2) == ("図面", "修正"))
doc.rename_tag("図面", "修正")
check("名前の変更（同じ名前はまとめる）", doc.page_tags(2) == ("修正",) and doc.page_tags(0) == ("修正", "確認"))
doc.delete_tag("確認")
check("削除", "確認" not in dict(doc.all_tags()))

# 回転などページの中身を作り替える編集のあとも残る
doc.grayscale([0])
check("白黒にしてもタグが残る", doc.page_tags(0) == ("修正",))

# 保存して開き直す
out = os.path.join(tmp, "b.pdf")
doc.save(out)
check("保存で未変更に", not doc.is_modified)
doc.close()
d2 = PdfDocument.open(out)
check("開き直してもタグがある", dict(d2.all_tags()) == {"修正": 3} and d2.pages_with_tag("修正") == [0, 2, 4])
check("ファイルを直接読んでも同じ", T.read(d2.sources[0].doc, 2) == ("修正",))

# 開き直した文書でタグを全部外して保存 → ファイルから消える
d2.set_tags([0, 2, 4], [])
check("全部外す", d2.all_tags() == [])
out2 = os.path.join(tmp, "c.pdf")
d2.save(out2)
d2.close()
d3 = fitz.open(out2)
check("外したタグはファイルにも残らない", all(T.read(d3, k) == () for k in range(d3.page_count)))
d3.close()

# 別の文書へコピーしても付いてくる
a = PdfDocument.open(out)
b = PdfDocument.open(src)
b.insert_from(a, [2], 0)
check("別の文書へのコピー", b.page_tags(0) == ("修正",) and b.page_tags(1) == ())
a.close()
b.close()

# ---- 色タグ（v0.25）
R, G, B = T.DEFAULT_COLORS[0], T.DEFAULT_COLORS[2], T.DEFAULT_COLORS[3]
check("色の判定", T.is_color(R) and not T.is_color("図面") and T.norm_color("#e53935") == "#E53935")
c = PdfDocument.open(src)
c.add_tags([1], ["文字のタグ"])
c.toggle_color([0, 1], "#e53935")
check("色を付ける（小文字でも同じ色）", c.page_colors(0) == (R,) and c.page_colors(1) == (R,))
check("文字のタグは色に出ないが残る", "文字のタグ" in c.page_tags(1))
c.toggle_color([1, 2], G)
c.toggle_color([3], B)
check("色が1つでも付いたページ", c.pages_with_colors() == [0, 1, 2, 3])
check("赤か青（どれか）", c.pages_with_colors([R, B]) == [0, 1, 3])
check("緑だけ", c.pages_with_colors([G]) == [1, 2])
check("使われている色の順", c.doc_colors() == [R, G, B])
c.toggle_color([0, 1], R)
check("全部に付いていれば外す", c.pages_with_colors([R]) == [])
c.toggle_color([1, 2], G)
check("ほかは残る", c.pages_with_colors([G]) == [] and c.page_colors(3) == (B,))
c.toggle_color([1], R)
c.toggle_color([1], B)
c.clear_colors([1])
check("色をすべて外しても文字のタグは残る", c.page_colors(1) == () and c.page_tags(1) == ("文字のタグ",))
c.undo()
check("元に戻す", c.page_colors(1) == (R, B))
out3 = os.path.join(tmp, "d.pdf")
c.save(out3)
c.close()
e = PdfDocument.open(out3)
check("色タグも保存される", e.page_colors(1) == (R, B) and e.page_colors(3) == (B,))
e.close()

# ほかのビューア（PDFium）でも普通に開けること
try:
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtWidgets import QApplication
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    q = QPdfDocument()
    q.load(out)
    check("PDFium で開ける", q.pageCount() == 5)
    q.close()
except ImportError:
    print("-- QtPdf がないので PDFium の確認は省略")

print(f"\n{ok} OK / {ng} NG")
sys.exit(1 if ng else 0)
