"""文書のプロパティ（ファイル情報・メタデータ・ページサイズ・フォント）。"""
from __future__ import annotations

import datetime
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
                               QLabel, QLineEdit, QListWidget, QVBoxLayout)

from .document import PdfDocument

PAPER = {  # 名前: (幅mm, 高さmm)
    "A3": (297, 420), "A4": (210, 297), "A5": (148, 210), "B4 (JIS)": (257, 364),
    "B5 (JIS)": (182, 257), "Letter": (215.9, 279.4), "Legal": (215.9, 355.6),
    "はがき": (100, 148),
}


def paper_name(w_pt: float, h_pt: float) -> str:
    w, h = w_pt / 72 * 25.4, h_pt / 72 * 25.4
    for name, (pw, ph) in PAPER.items():
        if abs(w - pw) < 2 and abs(h - ph) < 2:
            return f"{name} 縦"
        if abs(w - ph) < 2 and abs(h - pw) < 2:
            return f"{name} 横"
    return ""


def pdf_date(s: str) -> str:
    """PDF の日付文字列（D:20240131123000+09'00'）を読みやすく。"""
    if not s:
        return ""
    t = s[2:] if s.startswith("D:") else s
    try:
        d = datetime.datetime.strptime(t[:14].ljust(14, "0"), "%Y%m%d%H%M%S")
        return d.strftime("%Y/%m/%d %H:%M:%S")
    except ValueError:
        return s


def human_size(n: int) -> str:
    for unit in ("バイト", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "バイト" else f"{n:,.1f} {unit}"
        n /= 1024
    return str(n)


def collect_fonts(doc: PdfDocument, limit_pages: int = 500) -> list[str]:
    src = doc.sources[0].doc
    names = {}
    for pno in range(min(src.page_count, limit_pages)):
        try:
            for f in src.get_page_fonts(pno):
                base = f[3] or f[4] or "(名前なし)"
                if "+" in base[:7]:
                    base = base.split("+", 1)[1]      # 埋め込みサブセットの接頭辞を外す
                embedded = "埋め込み" if f[1] not in ("n/a", "") else "埋め込みなし"
                names[base] = f"{base}  （{f[2]}、{embedded}）"
        except Exception:
            pass
    return sorted(names.values(), key=str.lower)


class PropertiesDialog(QDialog):
    def __init__(self, doc: PdfDocument, current: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("文書のプロパティ")
        self.setMinimumWidth(560)
        src = doc.sources[0].doc
        meta = src.metadata or {}
        path = doc.path or doc.sources[0].path

        def val(text):
            lab = QLabel(text or "—")
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lab.setWordWrap(True)
            return lab

        g1 = QGroupBox("ファイル")
        f1 = QFormLayout(g1)
        f1.addRow("場所", val(path))
        try:
            st = os.stat(path)
            f1.addRow("サイズ", val(human_size(st.st_size)))
            f1.addRow("更新日時", val(datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y/%m/%d %H:%M:%S")))
        except OSError:
            pass
        f1.addRow("PDF のバージョン", val(meta.get("format", "")))
        enc = meta.get("encryption") or "なし"
        limits = doc.source_restrictions()
        if limits:
            enc += f"（禁止: {'・'.join(limits)}）"
        f1.addRow("暗号化", val(enc))
        f1.addRow("ページ数", val(f"{doc.page_count}" + ("（編集中）" if doc.is_modified else "")))
        w, h = doc.page_size(current)
        mm = f"{w / 72 * 25.4:.0f} × {h / 72 * 25.4:.0f} mm"
        name = paper_name(w, h)
        f1.addRow(f"ページサイズ（{current + 1} ページ）", val(mm + (f"（{name}）" if name else "")))

        g2 = QGroupBox("文書の情報（書き換えて「変更を反映」→ 保存でファイルに書き込み。Ctrl+Z で戻せます）")
        f2 = QFormLayout(g2)
        cur = doc.metadata()
        self.edits = {}
        for key, label in (("title", "タイトル"), ("author", "作成者"), ("subject", "サブタイトル"),
                           ("keywords", "キーワード"), ("creator", "作成アプリ"),
                           ("producer", "PDF 変換"), ):
            ed = QLineEdit(cur.get(key, ""))
            self.edits[key] = ed
            f2.addRow(label, ed)
        f2.addRow("作成日時", val(pdf_date(meta.get("creationDate", ""))))
        f2.addRow("更新日時", val(pdf_date(meta.get("modDate", ""))))

        g3 = QGroupBox("使われているフォント")
        v3 = QVBoxLayout(g3)
        fonts = QListWidget()
        fonts.addItems(collect_fonts(doc) or ["（なし）"])
        fonts.setMinimumHeight(120)
        v3.addWidget(fonts)

        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Close)
        box.button(QDialogButtonBox.StandardButton.Ok).setText("変更を反映")
        box.rejected.connect(self.reject)
        box.accepted.connect(self.accept)
        lay = QVBoxLayout(self)
        for wdg in (g1, g2, g3, box):
            lay.addWidget(wdg)

    def values(self) -> dict:
        return {k: ed.text().strip() for k, ed in self.edits.items()}
