r"""第9段階（書き出しと文書情報）の編集モデルのテスト: .venv\Scripts\python tests\test_phase9.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer.annots import AnnotSpec  # noqa: E402
from pdfviewer.document import PasswordRequired, PdfDocument  # noqa: E402


def run():
    tmp = tempfile.mkdtemp()
    a = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    for i in range(3):
        p = d.new_page()
        p.insert_text((72, 72), f"Page {i + 1}")
    img = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 120, 80), False)
    img.set_rect(img.irect, (10, 200, 30))
    d[0].insert_image(fitz.Rect(100, 100, 220, 180), pixmap=img)
    d[1].insert_image(fitz.Rect(100, 100, 220, 180), pixmap=img)        # 同じ画像を別ページにも
    tiny = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 8, 8), False)
    d[2].insert_image(fitz.Rect(10, 10, 18, 18), pixmap=tiny)           # 小さすぎる画像
    d.embfile_add("memo.txt", "添付の中身".encode("utf-8"), filename="memo.txt", desc="メモ")
    d[1].add_file_annot(fitz.Point(300, 300), b"annot-data", "data.bin")
    d.set_metadata({"title": "元のタイトル", "author": "元の作者"})
    d.save(a)
    d.close()

    doc = PdfDocument.open(a)
    # 文書の情報（元に戻せる・保存される）
    assert doc.metadata()["title"] == "元のタイトル"
    doc.set_metadata({"title": "新しいタイトル", "keywords": "テスト"})
    assert doc.metadata()["title"] == "新しいタイトル" and doc.is_modified
    doc.undo()
    assert doc.metadata()["title"] == "元のタイトル" and not doc.is_modified
    doc.redo()

    # 添付ファイル
    att = doc.attachments()
    names = sorted(x["filename"] for x in att)
    assert names == ["data.bin", "memo.txt"], names
    memo = [x for x in att if x["filename"] == "memo.txt"][0]
    assert doc.attachment_data(memo).decode("utf-8") == "添付の中身"
    ann = [x for x in att if x["kind"] == "annot"][0]
    assert ann["page"] == 1 and doc.attachment_data(ann) == b"annot-data"

    # ページを画像で書き出し
    folder = os.path.join(tmp, "img")
    os.makedirs(folder)
    files = doc.export_page_images([0, 2], folder, "{名前}_p{ページ}", "png", 72)
    assert [os.path.basename(f) for f in files] == ["a_p1.png", "a_p3.png"], files
    assert fitz.Pixmap(files[0]).width == 612 or fitz.Pixmap(files[0]).width == 595
    jpg = doc.export_page_images([1], folder, "x{ページ}", "jpg", 150, 80)
    assert jpg[0].endswith("x2.jpg") and fitz.Pixmap(jpg[0]).width > 1000

    # 埋め込み画像の取り出し（重複と小さい画像は除く）
    ex_dir = os.path.join(tmp, "ex")
    os.makedirs(ex_dir)
    got = doc.extract_embedded_images(range(3), ex_dir, min_px=32)
    assert len(got) == 1 and fitz.Pixmap(got[0]).width == 120, got

    # フラット化（注釈が絵になり、注釈としては消える）
    doc.add_annot(AnnotSpec("rect", 0, 0, rect=(300, 300, 400, 380), color=(1, 0, 0), width=3))
    assert any(x["kind"] == "rect" for x in doc.page_annots(0))
    doc.flatten([0])
    assert not doc.page_annots(0)
    assert doc.render(0, 1).pixel(300, 340) != (255, 255, 255)      # 枠は絵として残る
    doc.undo()
    assert any(x["kind"] == "rect" for x in doc.page_annots(0))

    # パスワードを付けて保存 → 開くのにパスワードが要る、印刷だけ許可
    enc = os.path.join(tmp, "enc.pdf")
    doc.save_copy_as(enc, {"user_pw": "pass", "owner_pw": "owner", "permissions": fitz.PDF_PERM_PRINT})
    try:
        PdfDocument.open(enc)
        raise AssertionError("パスワードが必要なはず")
    except PasswordRequired:
        pass
    e = PdfDocument.open(enc, "pass")
    assert e.source_encrypted() and "文字のコピー" in e.source_restrictions() and "印刷" not in e.source_restrictions()
    assert e.metadata()["title"] == "新しいタイトル"
    # 制限を外して保存
    free = os.path.join(tmp, "free.pdf")
    e.save_copy_as(free, None)
    f = PdfDocument.open(free)
    assert not f.source_encrypted() and f.page_count == 3
    # 保存時のパスワード指定（以後の上書き保存でも付く）
    e.encryption = {"user_pw": "new", "permissions": -1}
    e.save(enc)
    try:
        PdfDocument.open(enc, "pass")
        raise AssertionError("古いパスワードでは開けないはず")
    except PasswordRequired:
        pass
    assert PdfDocument.open(enc, "new").page_count == 3
    print("all phase9 tests passed")


def test_phase9():
    run()


if __name__ == "__main__":
    run()
