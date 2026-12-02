"""テキストボックスを、ページの上でその場で書く入力欄（別ウィンドウを出さない）。

ページ表示（PageView）の上に、注釈と同じ位置・倍率・フォントで入力欄を重ねる。
枠の外をクリック（入力欄からフォーカスが外れる）か Ctrl+Enter で確定、Esc で取り消し。
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QTextOption
from PySide6.QtWidgets import QFrame, QTextEdit

from . import annot_text

_families: dict[str, str] = {}


def qt_family(name: str) -> str:
    """フォント名（annot_text の名前）→ 画面で使う Qt のフォント名。フォントのファイルを読み込んで同じ字形にする。"""
    path = annot_text.font_path(name)
    if not path:
        return ""
    if path not in _families:
        fid = QFontDatabase.addApplicationFont(path)
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _families[path] = fams[0] if fams else ""
    return _families[path]


def _qcolor(rgb, alpha: int = 255) -> QColor:
    c = QColor.fromRgbF(*[float(v) for v in rgb[:3]])
    c.setAlpha(alpha)
    return c


class InlineTextEditor(QTextEdit):
    finished = Signal(bool)          # True = 確定 / False = 取り消し

    def __init__(self, parent, style: dict, text: str = "", opaque: bool = False):
        super().__init__(parent)
        self.style = dict(style)
        self._done = False
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAcceptRichText(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAnywhere)
        self.setPlaceholderText("ここに文字を入力（枠の外をクリックで確定 / Esc で取り消し）")
        self._opaque = opaque
        self.setPlainText(text)
        self.document().contentsChanged.connect(self._grow)
        self._scale = 1.0
        self._box = QRectF()

    # ---- 見た目
    def apply_style(self, scale: float) -> None:
        """scale = 1pt あたりの画面のピクセル。"""
        self._scale = scale
        st = self.style
        f = QFont(qt_family(st.get("font", "")) or self.font().family())
        f.setPixelSize(max(4, round(float(st.get("fontsize", 12)) * scale)))
        self.setFont(f)
        fill = st.get("fill")
        bg = _qcolor(fill) if fill else (QColor(255, 255, 255) if self._opaque else QColor(255, 255, 255, 0))
        text_c = _qcolor(st.get("color") or (0, 0, 0))
        border = _qcolor((0.2, 0.45, 0.95))
        pad = (annot_text.PAD + max(0.0, float(st.get("width") or 0))) * scale
        self.setStyleSheet(
            f"QTextEdit {{ background: rgba({bg.red()},{bg.green()},{bg.blue()},{bg.alpha()});"
            f" color: {text_c.name()}; border: 1px dashed {border.name()}; padding: 0px; }}")
        self.document().setDocumentMargin(max(0.0, pad - 1))
        opt = self.document().defaultTextOption()
        opt.setAlignment({0: Qt.AlignmentFlag.AlignLeft, 1: Qt.AlignmentFlag.AlignHCenter,
                          2: Qt.AlignmentFlag.AlignRight}.get(int(st.get("align", 0)), Qt.AlignmentFlag.AlignLeft))
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDefaultTextOption(opt)
        self._grow()

    def place(self, box: QRectF, scale: float) -> None:
        """box = 枠の位置（ビューポートの座標）。"""
        self._box = QRectF(box)
        if abs(scale - self._scale) > 1e-6 or not self.font().pixelSize() > 0:
            self.apply_style(scale)
        self._grow()

    def _grow(self) -> None:
        """文字が増えたら下に伸ばす（確定したときの枠も、文字が全部入る高さになる）。"""
        b = self._box
        if b.isNull():
            return
        self.document().setTextWidth(b.width())
        h = max(b.height(), self.document().size().height() + 2)
        self.setGeometry(round(b.x()), round(b.y()), max(20, round(b.width())), round(h))

    # ---- 確定・取り消し
    def finish(self, ok: bool) -> None:
        if self._done:
            return
        self._done = True
        self.finished.emit(ok)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.finish(False)
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.finish(True)
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if e.reason() not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.MenuBarFocusReason,
                              Qt.FocusReason.ActiveWindowFocusReason):
            self.finish(True)          # 枠の外をクリックしたなど → 確定
