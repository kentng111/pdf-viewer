r"""第13段階（G05 電子署名）のモデルのテスト: .venv\Scripts\python tests\test_phase13_sign.py"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pymupdf as fitz  # noqa: E402

from pdfviewer import sign as S  # noqa: E402
from pdfviewer.document import PdfDocument  # noqa: E402


def run():
    tmp = tempfile.mkdtemp()
    src = os.path.join(tmp, "a.pdf")
    d = fitz.open()
    for i in range(2):
        d.new_page().insert_text((72, 100), f"Page {i + 1}", fontsize=14)
    d.save(src)
    d.close()

    # ---- 自己署名の証明書を作る
    pfx = os.path.join(tmp, "me.pfx")
    S.create_self_signed_pfx(pfx, "pw123", "山田 太郎", "個人", "me@example.com")
    assert os.path.getsize(pfx) > 500
    assert S.signer_name(pfx, "pw123").find("山田") >= 0
    for bad in (lambda: S.load_signer(pfx, "wrong"), lambda: S.create_self_signed_pfx(pfx, "", "x")):
        try:
            bad()
            raise AssertionError("SignError が出るはず")
        except S.SignError:
            pass

    # ---- 署名（見えない署名 / 見える署名）
    out1 = os.path.join(tmp, "signed1.pdf")
    S.sign_pdf(src, out1, pfx, "pw123", reason="確認", location="東京")
    v = S.verify(out1)
    assert len(v) == 1 and v[0].intact and not v[0].trusted and "山田" in v[0].signer, v
    out2 = os.path.join(tmp, "signed2.pdf")
    S.sign_pdf(src, out2, pfx, "pw123", visible=True)
    v = S.verify(out2)
    assert len(v) == 1 and v[0].intact, v
    r = fitz.open(out2)
    assert "Digitally signed" in r[1].get_text() and "Page 1" in r[0].get_text()
    r.close()

    # ---- 書き換えると無効になる
    bad = os.path.join(tmp, "tampered.pdf")
    data = bytearray(open(out1, "rb").read())
    i = data.index(b"Page 1") if b"Page 1" in data else -1
    if i >= 0:
        data[i + 5] = ord("9")
    else:   # 内容が圧縮されている: ページの内容の先頭付近を壊す
        j = data.index(b"stream") + 12
        data[j] ^= 0xFF
    open(bad, "wb").write(bytes(data))
    try:
        v = S.verify(bad)
        assert not v or not v[0].intact, v
    except S.SignError:
        pass   # 壊れて読めない場合もエラーでよい

    # ---- 署名のないファイル / 同じパス
    assert S.verify(src) == []
    try:
        S.sign_pdf(src, src, pfx, "pw123")
        raise AssertionError("同じパスはエラー")
    except S.SignError:
        pass

    # ---- 編集モデルから: 今の編集状態を一時ファイルに出して署名
    doc = PdfDocument.open(src)
    doc.delete([0])
    tmp_copy = os.path.join(tmp, "edit.pdf")
    doc.save_copy_as(tmp_copy)
    out3 = os.path.join(tmp, "signed3.pdf")
    S.sign_pdf(tmp_copy, out3, pfx, "pw123")
    r = fitz.open(out3)
    assert r.page_count == 1 and "Page 2" in r[0].get_text()
    r.close()
    assert S.verify(out3)[0].intact
    doc.close()
    print("test_phase13_sign: OK")


if __name__ == "__main__":
    run()
