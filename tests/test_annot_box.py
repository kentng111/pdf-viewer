"""注釈の選択枠が図形の線の中心にあるか（Illustrator と同じ）。大きさを変えても線の太さの分ずれていかないか。

  .venv\\Scripts\\python tests\\test_annot_box.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pymupdf as fitz                    # noqa: E402

from pdfviewer import annots as A         # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402

ok = ng = 0


def check(name, cond):
    global ok, ng
    print(("OK " if cond else "NG ") + name)
    if cond:
        ok += 1
    else:
        ng += 1


def near(r, t, eps=0.05):
    return all(abs(a - b) <= eps for a, b in zip(tuple(r), t))


def find(doc, key, i=0):
    return next(a for a in doc.page_annots(i) if a["key"] == key)


def resize_like_viewer(doc, a, box):
    """viewer と同じ計算: 新しい選択枠 + pad → 注釈の位置（表示座標）→ 回転前に直して update_annot。"""
    pl, pt, pr, pb = a["pad"]
    x0, y0, x1, y1 = box[0] + pl, box[1] + pt, box[2] + pr, box[3] + pb
    p0 = doc.to_unrotated(a["page"], x0, y0)
    p1 = doc.to_unrotated(a["page"], x1, y1)
    r = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
    return doc.update_annot(a["key"], rect=r, desc="大きさ")


tmp = tempfile.mkdtemp()
for rot in (0, 90):
    path = os.path.join(tmp, f"b{rot}.pdf")
    d = fitz.open()
    pg = d.new_page()
    pg.set_rotation(rot)
    d.save(path)
    d.close()
    doc = PdfDocument.open(path)
    tag = f"[回転{rot}] "

    # 四角（太さ 6）: 枠は線の中心 = 外枠より 3 内側
    kr = doc.add_annot(A.AnnotSpec("rect", 0, 0, rect=(100, 100, 200, 180), width=6.0))
    a = find(doc, kr)
    r, b = a["rect"], a["box"]
    check(tag + "四角の枠は外枠より線の太さの半分内側", near((b.x0 - r.x0, b.y0 - r.y0, r.x1 - b.x1, r.y1 - b.y1), (3, 3, 3, 3)))
    # 同じ枠で大きさを変えても変わらない（線の太さの分ずつ大きくならない）
    before = tuple(b)
    for _ in range(3):
        resize_like_viewer(doc, find(doc, kr), tuple(find(doc, kr)["box"]))
    check(tag + "四角: 同じ枠で3回大きさを変えても枠が動かない", near(find(doc, kr)["box"], before))
    # 右下を 20 広げる → 枠もちょうど 20 広がる
    bb = find(doc, kr)["box"]
    resize_like_viewer(doc, find(doc, kr), (bb.x0, bb.y0, bb.x1 + 20, bb.y1 + 20))
    nb = find(doc, kr)["box"]
    check(tag + "四角: 枠の角を動かした分だけ枠が変わる", near(nb, (bb.x0, bb.y0, bb.x1 + 20, bb.y1 + 20)))

    # 円
    kc = doc.add_annot(A.AnnotSpec("circle", 0, 0, rect=(300, 100, 400, 180), width=6.0))
    a = find(doc, kc)
    r, b = a["rect"], a["box"]
    check(tag + "円の枠も線の中心", near((b.x0 - r.x0, b.y0 - r.y0, r.x1 - b.x1, r.y1 - b.y1), (3, 3, 3, 3)))

    # ペン: 枠は点の範囲（外枠は太さの2倍ほど広い）
    pts = ((100.0, 300.0), (150.0, 380.0), (200.0, 320.0))
    ki = doc.add_annot(A.AnnotSpec("ink", 0, 0, rect=(100, 300, 200, 380), points=(pts,), width=6.0))
    a = find(doc, ki)
    exp = fitz.Rect(100, 300, 200, 380) * doc.sources[0].doc[0].rotation_matrix
    check(tag + "ペンの枠は点の範囲", near(a["box"], tuple(exp)))
    check(tag + "ペンの外枠は枠より広い", a["rect"].x0 < a["box"].x0 - 1)
    before = tuple(a["box"])
    for _ in range(3):
        resize_like_viewer(doc, find(doc, ki), tuple(find(doc, ki)["box"]))
    check(tag + "ペン: 同じ枠で3回大きさを変えても枠が動かない", near(find(doc, ki)["box"], before))

    # 回した四角: 枠は回す前の四隅の外枠、差は 0
    kq = doc.add_annot(A.AnnotSpec("rect", 0, 0, rect=(100, 500, 200, 580), width=6.0, angle=30))
    a = find(doc, kq)
    check(tag + "回した四角は差 0", near(a["pad"], (0, 0, 0, 0)))
    check(tag + "回した四角の枠は四隅を含む", all(a["box"].x0 - 0.01 <= x <= a["box"].x1 + 0.01
                                                    and a["box"].y0 - 0.01 <= y <= a["box"].y1 + 0.01
                                                    for x, y in a["corners"]))
    doc.close()

print(f"\n{ok} OK / {ng} NG")
sys.exit(1 if ng else 0)
