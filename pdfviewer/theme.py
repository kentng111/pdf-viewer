"""見た目まわり: テーマ（ライト/ダーク）、アイコン、アプリアイコン、スタイルシート。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QIcon, QPainter,
                           QPainterPath, QPalette, QPixmap)
from PySide6.QtWidgets import QApplication, QStyleFactory

# アプリ全体のテーマ色（選択・フォーカス・チェックなどの強調色。設定の「テーマ色」で変えられる。
# アプリのアイコンの色（ICON_COLOR）は変わらない）
DEFAULT_ACCENT = "#52db2c"
ACCENT = QColor(DEFAULT_ACCENT)
ACCENT_PRESETS = [("緑", "#52db2c"), ("青", "#3b82f6"), ("水色", "#22b8cf"), ("紫", "#8b5cf6"),
                  ("ピンク", "#ec4899"), ("オレンジ", "#f59e0b")]
ICON_SIZES = {"small": 18, "medium": 22, "large": 28}
# メニューバー・ツールバーの文字の大きさ（pt）
FONT_SIZES = {"small": 9, "medium": 10, "large": 12}
_ui_font = "small"

_SCHEMES = {
    "system": Qt.ColorScheme.Unknown,
    "light": Qt.ColorScheme.Light,
    "dark": Qt.ColorScheme.Dark,
}

# 必要最低限のスタイル調整（windows11 スタイルの見た目を崩さない範囲）
STYLESHEET = """
QToolBar#main_toolbar { border: none; spacing: 2px; padding: 2px 6px; }
QToolBar#main_toolbar QToolButton { padding: 3px 5px; border-radius: 4px; }
QMenuBar { padding: 0px; spacing: 0px; }
QMenuBar::item { padding: 2px 8px; margin: 0px; border-radius: 4px; background: transparent; }
QMenuBar::item:selected { background: palette(midlight); }
QMenuBar::item:pressed { background: palette(mid); }
QTabWidget#doc_tabs::pane { border: none; }
QStatusBar QLabel { padding: 0 6px; }
QWidget#start_page QLabel#start_title { font-size: 22pt; font-weight: 600; }
QWidget#start_page QLabel#start_hint { color: palette(placeholder-text); }
QWidget#start_page QListWidget { border: none; background: transparent; font-size: 11pt; }
QWidget#start_page QListWidget::item { padding: 8px 10px; border-radius: 6px; }
QWidget#start_page QPushButton#start_open { padding: 8px 22px; font-size: 11pt; }
"""


def full_stylesheet() -> str:
    pt = FONT_SIZES.get(_ui_font, FONT_SIZES["small"])
    css = STYLESHEET + f"QMenuBar, QToolBar QToolButton {{ font-size: {pt}pt; }}\n" + checked_css()
    if not is_dark():     # ライトのときは、メニュー・ツールバー・下のバーを白に
        css += ("QMenuBar, QToolBar, QStatusBar { background: #ffffff; }\n"
                "QStatusBar::item { border: none; }\n")
    return css


def checked_css() -> str:
    """ツールバーで今使っている設定のボタン（チェック状態）を、押されているように見せる。
    スタイルシートで角を丸めると標準の「押された」見た目が出なくなるため、テーマ色で描く。
    枠の 1px のぶん内側の余白を減らして、ボタンの大きさを変えない。"""
    r, g, b = ACCENT.red(), ACCENT.green(), ACCENT.blue()
    fill = 0.30 if is_dark() else 0.22
    return (f"QToolBar QToolButton:checked {{ background: rgba({r},{g},{b},{fill}); "
            f"border: 1px solid rgba({r},{g},{b},0.85); border-radius: 4px; }}\n"
            "QToolBar#main_toolbar QToolButton:checked { padding: 2px 4px; }\n"
            f"QToolBar QToolButton:checked:hover {{ background: rgba({r},{g},{b},{fill + 0.12:.2f}); }}\n")


def set_ui_font(key: str) -> None:
    """メニューバー・ツールバーの文字の大きさ（small / medium / large）。"""
    global _ui_font
    _ui_font = key if key in FONT_SIZES else "small"
    refresh_stylesheet()


def _luma(c: QColor) -> float:
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()


def _mix(c: QColor, other: QColor, ratio: float) -> QColor:
    """c に other を ratio（0〜1）だけ混ぜる。"""
    return QColor(*(round(a * (1 - ratio) + b * ratio) for a, b in
                    ((c.red(), other.red()), (c.green(), other.green()), (c.blue(), other.blue()))))


def set_accent(value) -> None:
    """テーマ色を変えて、画面全体とタイトルバーに反映する（不正な値は既定の色）。"""
    global ACCENT
    c = QColor(value) if value else QColor()
    ACCENT = c if c.isValid() else QColor(DEFAULT_ACCENT)
    apply_accent()
    refresh_stylesheet()
    refresh_titlebars()


def base_palette(dark: bool) -> QPalette:
    """ライト / ダークの配色を自前で全部決める（スタイルの標準配色は古い灰色で、ダークにもならないため）。"""
    R, G = QPalette.ColorRole, QPalette.ColorGroup
    if dark:
        v = {R.Window: "#202020", R.WindowText: "#ffffff", R.Base: "#2b2b2b", R.AlternateBase: "#323232",
             R.Text: "#ffffff", R.Button: "#2d2d2d", R.ButtonText: "#ffffff", R.ToolTipBase: "#2b2b2b",
             R.ToolTipText: "#ffffff", R.PlaceholderText: "#9a9a9a", R.BrightText: "#ff6060",
             R.Light: "#4d4d4d", R.Midlight: "#3c3c3c", R.Mid: "#1f1f1f", R.Dark: "#141414", R.Shadow: "#000000"}
        disabled = "#7a7a7a"
    else:
        v = {R.Window: "#ffffff", R.WindowText: "#1a1a1a", R.Base: "#ffffff", R.AlternateBase: "#f6f6f6",
             R.Text: "#1a1a1a", R.Button: "#f5f5f5", R.ButtonText: "#1a1a1a", R.ToolTipBase: "#ffffff",
             R.ToolTipText: "#1a1a1a", R.PlaceholderText: "#7a7a7a", R.BrightText: "#d00000",
             R.Light: "#ffffff", R.Midlight: "#e9e9e9", R.Mid: "#c8c8c8", R.Dark: "#a0a0a0", R.Shadow: "#696969"}
        disabled = "#a0a0a0"
    pal = QPalette()
    for role, c in v.items():
        pal.setColor(role, QColor(c))
    for role in (R.WindowText, R.Text, R.ButtonText):
        pal.setColor(G.Disabled, role, QColor(disabled))
    return pal


def apply_accent() -> None:
    """Windows の強調色の代わりに、アプリのテーマ色を選択・フォーカスなどに使う。

    今のライト/ダークに合わせた標準の配色を土台にするので、テーマを切り替えるたびに呼び直す。
    """
    app = QApplication.instance()
    if app is None:
        return
    pal = base_palette(is_dark())
    pal.setColor(QPalette.ColorRole.Highlight, ACCENT)
    pal.setColor(QPalette.ColorRole.HighlightedText,
                 QColor(16, 24, 8) if _luma(ACCENT) > 150 else QColor(255, 255, 255))
    pal.setColor(QPalette.ColorRole.Link, ACCENT if is_dark() else ACCENT.darker(170))
    if hasattr(QPalette.ColorRole, "Accent"):
        pal.setColor(QPalette.ColorRole.Accent, ACCENT)
    app.setPalette(pal)


# ---------------------------------------------------------------- ウィンドウ上部（タイトルバー）の色
def titlebar_color() -> QColor:
    """タイトルバーの色: テーマ色を、ライトでは白寄りに薄く、ダークでは黒寄りに暗くしたもの。"""
    return _mix(ACCENT, QColor(0, 0, 0), 0.55) if is_dark() else _mix(ACCENT, QColor(255, 255, 255), 0.45)


def apply_titlebar(widget) -> None:
    """Windows 11 のタイトルバーの色と文字色を、アプリのテーマ色に合わせる（それ以外の環境では何もしない）。"""
    import sys
    if sys.platform != "win32" or QGuiApplication.platformName() != "windows":
        return
    try:
        import ctypes
        from ctypes import wintypes
        c = titlebar_color()
        text = QColor(255, 255, 255) if _luma(c) < 140 else QColor(20, 20, 20)
        hwnd = wintypes.HWND(int(widget.winId()))
        dwm = ctypes.windll.dwmapi
        dark = ctypes.c_int(1 if is_dark() else 0)         # 最小化・閉じるボタンの絵も合わせる
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark), 4)     # DWMWA_USE_IMMERSIVE_DARK_MODE
        for attr, col in ((35, c), (36, text)):     # DWMWA_CAPTION_COLOR / DWMWA_TEXT_COLOR
            val = ctypes.c_uint(col.red() | (col.green() << 8) | (col.blue() << 16))   # 0x00BBGGRR
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4)
    except Exception:
        pass


def refresh_titlebars() -> None:
    app = QApplication.instance()
    if app is None:
        return
    for w in app.topLevelWidgets():
        if w.isWindow() and w.isVisible():
            apply_titlebar(w)


class _TitlebarFilter(QObject):
    """ウィンドウやダイアログが表示されるたびにタイトルバーの色を付ける。"""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show and getattr(obj, "isWindow", None) and obj.isWindow():
            apply_titlebar(obj)
        return False


_titlebar_filter = None


def _scheme_changed(*_):
    apply_accent()
    refresh_stylesheet()
    refresh_titlebars()


def setup_style(app: QApplication) -> None:
    if "windows11" in [k.lower() for k in QStyleFactory.keys()]:
        app.setStyle("windows11")
    global _titlebar_filter
    apply_accent()
    QGuiApplication.styleHints().colorSchemeChanged.connect(_scheme_changed)
    _titlebar_filter = _TitlebarFilter(app)
    app.installEventFilter(_titlebar_filter)
    app.setStyleSheet(full_stylesheet())
    app.setWindowIcon(app_icon())


def apply_theme(theme: str) -> None:
    """system / light / dark を反映（Qt 6.8 以降）。"""
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(_SCHEMES.get(theme, Qt.ColorScheme.Unknown))
    apply_accent()
    refresh_stylesheet()
    refresh_titlebars()


def refresh_stylesheet() -> None:
    """スタイルシートを貼り直して、全ウィジェットに新しい配色を行き渡らせる。

    アプリ全体にスタイルシートがあると、テーマ切替時に一部のウィジェット
    （タブバー・リストなど）が古い配色のまま残るため。
    """
    app = QApplication.instance()
    if app is not None:
        app.setStyleSheet("")
        app.setStyleSheet(full_stylesheet())


def is_dark() -> bool:
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def icon_foreground() -> QColor:
    """自作アイコンの線の色。ウィジェットのパレットは切り替え直後に古いことがあるので、今のテーマから直接決める。"""
    return QColor("#ffffff") if is_dark() else QColor("#1a1a1a")


def viewer_background() -> QColor:
    return QColor(36, 38, 43) if is_dark() else QColor(214, 218, 225)


def icon(name: str) -> QIcon:
    """Qt のテーマアイコン（Windows 11 では Segoe Fluent Icons）。"""
    try:
        return QIcon.fromTheme(getattr(QIcon.ThemeIcon, name))
    except AttributeError:
        return QIcon()


def app_icon() -> QIcon:
    """アプリのアイコンをコードで描く（外部ファイル不要）。"""
    ic = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(_draw_icon(size))
    return ic


ICON_COLOR = QColor(0x2A, 0x8A, 0x0F)      # アプリのアイコンの色


def _draw_icon(size: int) -> QPixmap:
    """アプリのアイコン: 角をとても大きく丸めた緑の四角に、角がめくれた白い紙。"""
    from PySide6.QtGui import QLinearGradient
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    s = size / 64
    p.setPen(Qt.PenStyle.NoPen)
    g = QLinearGradient(0, 3 * s, 0, 61 * s)
    g.setColorAt(0, QColor(0x3A, 0x9E, 0x1C))
    g.setColorAt(1, ICON_COLOR)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(2 * s, 2 * s, 60 * s, 60 * s), 26 * s, 26 * s)
    x, y, w, h, r, c = 19, 12, 26, 40, 6, 11
    page = QPainterPath()                      # 右下がめくれた紙（角は丸く）
    page.moveTo((x + r) * s, y * s)
    page.lineTo((x + w - r) * s, y * s)
    page.quadTo((x + w) * s, y * s, (x + w) * s, (y + r) * s)
    page.lineTo((x + w) * s, (y + h - c) * s)
    page.lineTo((x + w - c) * s, (y + h) * s)
    page.lineTo((x + r) * s, (y + h) * s)
    page.quadTo(x * s, (y + h) * s, x * s, (y + h - r) * s)
    page.lineTo(x * s, (y + r) * s)
    page.quadTo(x * s, y * s, (x + r) * s, y * s)
    p.fillPath(page, QColor(255, 255, 255))
    curl = QPainterPath()
    curl.moveTo((x + w) * s, (y + h - c) * s)
    curl.lineTo((x + w - c) * s, (y + h) * s)
    curl.quadTo((x + w - c + 1) * s, (y + h - c + 1) * s, (x + w) * s, (y + h - c) * s)
    p.fillPath(curl, QColor(196, 226, 188))
    if size >= 32:                             # 小さいときは線を省いてつぶれないように
        p.setBrush(ICON_COLOR)
        for dy, lw in ((11, 15), (18, 15), (25, 9)):
            p.drawRoundedRect(QRectF((x + 6) * s, (y + dy) * s, lw * s, 3.4 * s), 1.7 * s, 1.7 * s)
    p.end()
    return pm


def save_ico(path: str, sizes=(16, 20, 24, 32, 40, 48, 64, 128, 256)) -> None:
    """アプリのアイコンを .ico に書き出す（exe・ショートカット用。中身は PNG）。"""
    import struct
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    blobs = []
    for sz in sizes:
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        _draw_icon(sz).save(buf, "PNG")
        buf.close()
        blobs.append((sz, bytes(ba)))
    out = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    for sz, data in blobs:
        out += struct.pack("<BBBBHHII", sz % 256, sz % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    with open(path, "wb") as f:
        f.write(out + b"".join(d for _s, d in blobs))
