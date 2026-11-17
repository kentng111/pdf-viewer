r"""エクスプローラー用サムネイル（--thumbnail モードと DLL の登録処理）のテスト。
実行: .venv\Scripts\python tests\test_thumbnail.py"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import pymupdf  # noqa: E402

from pdfviewer import file_assoc, thumb_cli  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("OK  " if ok else "NG  ") + name)
    fails += 0 if ok else 1


tmp = tempfile.mkdtemp()
pdf = os.path.join(tmp, "a.pdf")
d = pymupdf.open()
for _ in range(5):
    d.new_page(width=400, height=600).insert_text((50, 80), "x")
d.save(pdf)
d.close()

out = os.path.join(tmp, "o.png")
check("run が成功", thumb_cli.run(pdf, out, 200) == 0)
pix = pymupdf.Pixmap(out)
check("長い辺が指定の大きさ", max(pix.width, pix.height) == 200 and pix.height > pix.width)
check("ページ数ファイル", open(out + ".n").read() == "5")

# main.py の --thumbnail（画面を出さずに終了する）
out2 = os.path.join(tmp, "o2.png")
r = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), "--thumbnail", pdf, out2, "128"],
                   timeout=60)
check("main.py --thumbnail が終了コード 0", r.returncode == 0 and os.path.exists(out2))

# 暗号化 PDF や壊れたファイルは失敗（エクスプローラーは通常のアイコンを出す）
enc = os.path.join(tmp, "e.pdf")
d = pymupdf.open()
d.new_page()
d.save(enc, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
check("暗号化 PDF は失敗", thumb_cli.run(enc, os.path.join(tmp, "e.png"), 100) != 0)
bad = os.path.join(tmp, "bad.pdf")
open(bad, "wb").write(b"not a pdf")
check("壊れたファイルは失敗", thumb_cli.run(bad, os.path.join(tmp, "b.png"), 100) != 0)

dll = file_assoc.thumbnail_dll()
check("PdfThumb.dll がある（shellthumb\build.bat で作る）", bool(dll))
os._exit(1 if fails else 0)
