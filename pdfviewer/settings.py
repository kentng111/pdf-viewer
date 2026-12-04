"""アプリ設定の保存と読み込み（JSON）。

保存先: %APPDATA%\\pdf-viewer\\settings.json
（環境変数 PDFVIEWER_SETTINGS_DIR で変更可。テスト用）
SumatraPDF の設定ファイルとは無関係。
"""
from __future__ import annotations

import json
import os
import tempfile
import time

DEFAULTS: dict = {
    "theme": "system",            # system / light / dark
    "accent_color": "#52db2c",    # テーマ色（アイコンの色は変わらない）
    "toolbar_style": "icon_text", # icon / icon_text
    "icon_size": "small",         # small / medium / large
    "menu_orders": {},            # メニュー名 -> 項目の並び（menu_order.py）
    "ui_font_size": "small",     # メニューバー・ツールバーの文字: small / medium / large
    "default_zoom": "fit_width",  # fit_width / fit_page / actual
    "restore_last_page": True,
    "show_sidebar": True,
    "sidebar_width": 210,
    "sign_pfx": "",               # 最後に使った署名用の証明書（パスワードは保存しない）
    "recent_max": 20,
    "recent_files": [],
    "last_pages": {},             # 正規化パス -> {"page", "zoom_mode", "zoom", "t"}
    "page_color": "normal",       # normal / invert / dark / sepia
    "layout": {"facing": False, "continuous": True, "cover": True, "rtl": False},
    "tool": "hand",               # hand / text / area
    "print_scaling": "shrink",    # fit / shrink / actual
    "print_opts": {},             # 印刷ダイアログで最後に選んだ設定
    "print_devmodes": {},         # プリンター名 -> ドライバーの詳細設定（DEVMODE の base64）
    "tb_theme_added": False,      # ツールバーにテーマ切り替えを一度追加した（v0.10.0）
    "toolbar_items": None,        # None なら初期状態（toolbar.DEFAULT_ITEMS）
    "toolbar_styles": None,       # ボタンごとの表示形式（None なら toolbar.DEFAULT_STYLES）
    "make_backup": True,          # 上書き保存の前に .bak を作る
    "autosave_sec": 60,           # 自動保存の間隔（秒）
    "annot_colors": {},           # 注釈の種類ごとの色（未設定は既定の色）
    "annot_width": 1.5,           # 線の太さ（pt）
    "annot_opacity": 1.0,         # 新しく描く図形の不透明度（1.0 = 不透明。蛍光ペンの色は 0.4）
    "annot_dash": 0,              # 線の種類（annots.DASH_STYLES の番号）
    "annot_head": 1.0,            # 矢印の先の大きさ（標準 = 1.0 の何倍か）
    "text_font": "Noto Sans JP",  # テキストボックスのフォント
    "text_size": 12.0,            # テキストボックスの文字サイズ（pt）
    "text_align": 0,              # 横の位置 0 左 / 1 中央 / 2 右
    "text_valign": 0,             # 縦の位置 0 上 / 1 中央 / 2 下
    "text_fill": None,            # ボックスの背景色（None = なし）
    "text_halo": None,            # 縁取りの色
    "text_bg": None,              # 文字の行だけの背景色
    "annot_author": "",           # 注釈の作成者名（空なら Windows のユーザー名）
    "update_repo": "",            # 更新を取ってくる GitHub のリポジトリ（ユーザー名/リポジトリ名）
    "update_auto": True,          # 起動時に新しい版がないか調べる（リポジトリを入れたときだけ）
    "annot_toolbar": False,       # 注釈ツールバーを表示（初期はオフ）
    "tb_cover_added": False,      # ツールバーに表紙の切り替えを一度追加した
    "annot_tb_migrated": False,   # 注釈ツールバーのボタン追加・初期オフへの切り替えを一度行った（v0.11.0）
    "stamp": "approved",          # スタンプの種類
    "stamp_text": "",
    "stamp_image": "",
    "stamp_date": True,           # 決まったスタンプに日付を入れる
    "custom_stamps": [],          # マイスタンプ（stamp_dialog で作成）
    "favorites": {},              # お気に入りの位置 {正規化したパス: [{"name", "page", "frac"}]}
    "measure_scales": {},         # 文書ごとの計測の縮尺 {正規化したパス: {"mm_per_pt", "label"}}
    "line_ends": {},              # 線・矢印の端の形 {"line": [始点, 終点], "arrow": [...]}
    "navigator": True,            # 拡大時にページ全体の位置を表示
    "grid_size": 180,             # 一覧ビューのサムネイルの幅（px）
    "split_vertical": False,      # 分割表示の向き（False = 左右 / True = 上下）
    "split_sync": False,          # 分割表示で2つの表示を一緒にスクロールする
    "details_header": "",         # 詳細ビューの列の並び・幅・表示（Qt の保存形式）
    "shortcuts": {},              # ショートカットの変更 {機能id: "Ctrl+X;..."}
    "restore_session": True,      # 前回開いていたタブを起動時に開く
    "present_screen": "auto",     # プレゼンを出す画面（auto / 画面の名前）
    "presenter_view": True,       # 2画面のとき発表者ビューを手元に出す
    "present_timer": True,        # 発表画面に経過時間を出す
    "present_auto_sec": 0,        # 自動送り（秒。0 でしない）
    "present_loop": False,        # 自動送りで最後まで行ったら最初に戻る
    "laser_color": "#ff2020",
    "laser_tool_color": "#ff2020",  # レーザーポインター（ツール）の色。注釈の色・プレゼンのレーザーとは別
    "annot_tools_pos": None,      # 注釈ツールウィンドウの位置 [x, y]
    "laser_seconds": 1.5,         # レーザーポインター（ツール）の軌跡が消えるまでの秒数
    "session": {},                # {"files": [...], "current": パス}
    "auto_reload": True,
    "sidebar_tab": 0,             # 0=ページ 1=しおり（v0.23 まで。いまは sidebar_page を使う）
    "tag_colors": ["#E53935", "#FB8C00", "#43A047", "#1E88E5", "#8E24AA"],   # 色タグの色（赤・オレンジ・緑・青・紫＋追加した色）
    "sidebar_page": "",           # 最後に開いていたサイドバーのタブの名前（ページ・タグ・しおり…）
    "geometry": "",
    "window_state": "",
}
LAST_PAGES_MAX = 300


def settings_dir() -> str:
    d = os.environ.get("PDFVIEWER_SETTINGS_DIR")
    if not d:
        d = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "pdf-viewer")
    return d


def norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class Settings:
    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(settings_dir(), "settings.json")
        self.data = dict(DEFAULTS)
        self.broken = False           # 設定ファイルが壊れていて読めなかった（settings.json.bad に退避した）
        loaded = self._read_file()
        if loaded:
            self.data.update(loaded)
        self._base = self._snapshot()  # 読み込み・保存した時点の内容。保存時に「自分が変えた項目」だけを書くために使う

    def _read_file(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                return loaded
            raise ValueError("設定の形式が違います")
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            self._keep_bad_file()
            return {}

    def _keep_bad_file(self):
        """壊れた設定ファイルを消さずに .bad として残す（そのあと既定値で続行）。"""
        try:
            os.replace(self.path, self.path + ".bad")
            self.broken = True
        except OSError:
            pass

    def _snapshot(self) -> dict:
        return {k: json.dumps(v, ensure_ascii=False, sort_keys=True, default=str) for k, v in self.data.items()}

    def get(self, key: str):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key: str, value) -> None:
        self.data[key] = value

    def save(self, skip: tuple = ()) -> None:
        """保存する。別のウィンドウが先に書いた内容を消さないよう、ファイルを読み直して、
        このウィンドウで変えた項目だけを重ねる。skip の項目は書かない（別ウィンドウは位置を保存しない、など）。"""
        folder = os.path.dirname(self.path)
        now = self._snapshot()
        changed = [k for k in self.data if now[k] != self._base.get(k) and k not in skip]
        try:
            os.makedirs(folder, exist_ok=True)
            merged = self._read_file() if os.path.exists(self.path) else {}
            for k in changed:
                merged[k] = self.data[k]
            fd, tmp = tempfile.mkstemp(suffix=".tmp", dir=folder)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            self._base = now
            for k in changed:
                self._base[k] = now[k]
            for k, v in merged.items():       # 他のウィンドウの変更もこちらに取り込む（自分が変えていない項目だけ）
                if k not in changed and k not in skip:
                    self.data[k] = v
            self._base = self._snapshot()
        except OSError:
            pass  # 保存できなくてもアプリは動かす

    # ------------------------------------------------------------ 最近使ったファイル
    def recent_files(self) -> list[str]:
        return [p for p in self.get("recent_files") if isinstance(p, str)]

    def add_recent(self, path: str) -> None:
        path = os.path.abspath(path)
        lst = [p for p in self.recent_files() if norm(p) != norm(path)]
        lst.insert(0, path)
        self.data["recent_files"] = lst[: int(self.get("recent_max"))]

    def remove_recent(self, path: str) -> None:
        self.data["recent_files"] = [p for p in self.recent_files() if norm(p) != norm(path)]

    def clear_recent(self) -> None:
        self.data["recent_files"] = []

    # ------------------------------------------------------------ 最後に見たページ
    def last_page(self, path: str) -> dict | None:
        v = self.get("last_pages").get(norm(path))
        return v if isinstance(v, dict) else None

    def set_last_page(self, path: str, page: int, zoom_mode: int, zoom: float,
                      layout: dict | None = None) -> None:
        pages = dict(self.get("last_pages"))
        pages[norm(path)] = {"page": page, "zoom_mode": zoom_mode,
                             "zoom": round(zoom, 1), "t": int(time.time())}
        if layout:
            pages[norm(path)]["layout"] = layout
        if len(pages) > LAST_PAGES_MAX:  # 古いものから捨てる
            keep = sorted(pages.items(), key=lambda kv: kv[1].get("t", 0))[-LAST_PAGES_MAX:]
            pages = dict(keep)
        self.data["last_pages"] = pages
