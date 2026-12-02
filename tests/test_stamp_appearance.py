"""スタンプがほかのビューアでも見えるか（MuPDF 以外の PDFium = QtPdf で描いて確かめる）。

  .venv\\Scripts\\python tests\\test_stamp_appearance.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize          # noqa: E402
from PySide6.QtGui import QColor          # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import pymupdf as fitz                    # noqa: E402

from pdfviewer import annots as A         # noqa: E402
from pdfviewer import stamps              # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402

ok = ng = 0


def check(name, cond):
    global ok, ng
    print(("OK " if cond else "NG ") + name)
    if cond:
        ok += 1
    else:
        ng += 1


def red_pixels_pdfium(path: str) -> int:
    """PDFium（QtPdf）で1ページ目を描き、赤っぽい点の数を返す。"""
    from PySide6.QtPdf import QPdfDocument, QPdfDocumentRenderOptions
    d = QPdfDocument()
    d.load(path)
    opts = QPdfDocumentRenderOptions()
    opts.setRenderFlags(QPdfDocumentRenderOptions.RenderFlag.Annotations)
    img = d.render(0, QSize(612, 792), opts)
    d.close()
    n = 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = QColor(img.pixel(x, y))
            if c.red() > 150 and c.green() < 110 and c.blue() < 110:
                n += 1
    return n


def red_pixels_mupdf(path: str) -> int:
    with fitz.open(path) as d:
        pix = d[0].get_pixmap()
    s = pix.samples
    n = 0
    for k in range(0, len(s), pix.n * 2):
        if s[k] > 150 and s[k + 1] < 110 and s[k + 2] < 110:
            n += 1
    return n


tmp = tempfile.mkdtemp()
png, ratio = stamps.preset_stamp("approved")

# 1) このアプリで押して保存したスタンプ
base = os.path.join(tmp, "base.pdf")
d0 = fitz.open()
d0.new_page()
d0.save(base)
d0.close()
doc = PdfDocument.open(base)
spec = A.AnnotSpec("stamp", 0, 0, rect=(100, 100, 100 + 80 * ratio, 180), image=png)
doc.add_annot(spec)
out_path = os.path.join(tmp, "saved.pdf")
doc.save(out_path)
check("保存したスタンプが PDFium で見える", red_pixels_pdfium(out_path) > 200)
check("保存したスタンプが MuPDF で見える", red_pixels_mupdf(out_path) > 200)
with fitz.open(out_path) as d:
    a = next(d[0].annots())
    check("見た目（AP/N）が描く命令を持つ", d.xref_get_key(a.xref, "AP/N")[0] == "xref")

# 2) 以前の版で押した（壊れた見た目の）スタンプは、保存し直すと直る
old = os.path.join(tmp, "old.pdf")
d1 = fitz.open()
p = d1.new_page()
a = p.add_stamp_annot(fitz.Rect(100, 100, 100 + 80 * ratio, 180), stamp=0)
a.update()
a.set_rect(fitz.Rect(100, 100, 100 + 80 * ratio, 180))
m = fitz.mupdf
m.pdf_set_annot_stamp_image(a.this, m.fz_new_image_from_pixmap(fitz.Pixmap(png).this, m.FzImage()))
d1.save(old)
d1.close()
check("（前提）以前の形は PDFium で見えない", red_pixels_pdfium(old) < 50)
doc2 = PdfDocument.open(old)
fixed = os.path.join(tmp, "fixed.pdf")
doc2.save(fixed)
check("保存し直すと PDFium で見える", red_pixels_pdfium(fixed) > 200)

# 3) 透明度つき
d3 = fitz.open()
p = d3.new_page()
A.create(p, A.AnnotSpec("stamp", 0, 0, rect=(100, 100, 100 + 80 * ratio, 180), image=png, opacity=0.5))
op = os.path.join(tmp, "op.pdf")
d3.save(op)
d3.close()
check("半透明のスタンプも PDFium で見える", red_pixels_pdfium(op) > 100)

# 4) 正円・文字の大きさ
_png, r = stamps.make(stamps.options(text="承認", shape="circle"))
check("正円のスタンプは縦横比 1", abs(r - 1.0) < 0.01)
_png, r = stamps.make(stamps.options(text="社外\n秘", shape="circle", date="none"))
check("2行の正円も縦横比 1", abs(r - 1.0) < 0.01)
small = stamps.render(stamps.options(text="承認", date="none", size=50))
big = stamps.render(stamps.options(text="承認", date="none", size=200))
check("文字の大きさで画像の大きさが変わる", big.width() > small.width() * 1.5)
d_small = stamps.render(stamps.options(text="承認", date_size=60))
d_big = stamps.render(stamps.options(text="承認", date_size=200))
check("日付の大きさで画像の高さが変わる", d_big.height() > d_small.height())
check("古い設定（size なし）も描ける", not stamps.render({"text": "済", "shape": "rounded"}).isNull())

# 5) Shift で縦横比を保つ（ページ表示の計算）
from PySide6.QtCore import QPointF   # noqa: E402

from pdfviewer.viewer import PageView  # noqa: E402

c = [QPointF(0, 0), QPointF(200, 0), QPointF(0, 100), QPointF(200, 100)]     # 幅 200・高さ 100
q = PageView._keep_ratio(c, 3, QPointF(400, 120))       # 右下をつかんで動かす
check("Shift: 縦横比 2:1 を保つ", abs(q.x() / q.y() - 2.0) < 0.01)
q = PageView._keep_ratio(c, 0, QPointF(-100, -10))      # 左上をつかむ（右下が固定）
check("Shift: 左上の角でも比率を保つ", abs((200 - q.x()) / (100 - q.y()) - 2.0) < 0.01)
import math   # noqa: E402
t = math.radians(30)
rot = [QPointF(x * math.cos(t) - y * math.sin(t), x * math.sin(t) + y * math.cos(t)) for x, y in
       ((0, 0), (200, 0), (0, 100), (200, 100))]
q = PageView._keep_ratio(rot, 3, QPointF(300, 300))
du = q.x() * math.cos(t) + q.y() * math.sin(t)
dv = -q.x() * math.sin(t) + q.y() * math.cos(t)
check("Shift: 回した図形でも比率を保つ", abs(du / dv - 2.0) < 0.01)

print(f"結果: OK {ok} / NG {ng}")
sys.exit(1 if ng else 0)
