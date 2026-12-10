"""PDF のページ編集モデル（UI 非依存）。

編集は「どのソースPDFの何ページ目を、追加で何度回転して表示するか」
という PageRef のリストとして保持する。元ファイルは保存するまで一切変更しない。
元に戻す／やり直しは、次の3つをまとめた「状態」のスナップショットを積むだけなので軽い。
  - ページの並び（PageRef のリスト）
  - しおり（編集したときだけ。それまでは元ファイルのしおりを使う）
  - フォームの入力値
  - 注釈（追加したもの・元からあるものへの変更や削除）
  - ページのタグ（変えたページだけ。それ以外はファイルに書かれたタグ）
"""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from typing import Callable, Iterable, NamedTuple, Sequence

import pymupdf as fitz

from . import annots as A
from . import page_tags as T


class PageRef(NamedTuple):
    src: int        # PdfDocument.sources のインデックス
    index: int      # ソースPDF内のページ番号（0始まり）
    rot: int = 0    # ユーザーが追加した回転（0/90/180/270）


@dataclass
class Source:
    path: str
    doc: fitz.Document
    password: str | None = None        # 開くときに入力したパスワード
    encryption: str = ""               # 元のファイルの暗号化（"" なら暗号化なし）
    permissions: int | None = None     # 元のファイルの許可ビット（None なら暗号化なし。値は負になることもある）


class EditError(Exception):
    """利用者に表示してよい編集エラー。"""


class PasswordRequired(EditError):
    def __init__(self, path: str):
        super().__init__(f"パスワードが必要です: {os.path.basename(path)}")
        self.path = path


_KEEP = object()   # _apply で「変更しない」を表す

_META_KEYS = ("title", "author", "subject", "keywords", "creator",
              "producer", "creationDate", "modDate")


def _context(line: str, word: str, width: int = 28) -> str:
    """検索結果一覧に出す、ヒット箇所の前後の文字列。"""
    line = " ".join(line.split())
    k = line.lower().find(word.lower())
    if k < 0:
        return line[: width * 2]
    start = max(0, k - width)
    end = min(len(line), k + len(word) + width)
    return ("…" if start else "") + line[start:end] + ("…" if end < len(line) else "")


def _source_toc(doc: fitz.Document) -> list[tuple]:
    """PDF のしおり → [(レベル, タイトル, ページ(0始まり), 移動先y or None)]"""
    try:
        toc = doc.get_toc(simple=False)
    except Exception:
        return []
    out = []
    for item in toc:
        dest = item[3] if len(item) > 3 and isinstance(item[3], dict) else {}
        to = dest.get("to")
        out.append((item[0], item[1], item[2] - 1, float(to.y) if to is not None else None))
    return out


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")
PAPER_SIZES = {"A4": (595.0, 842.0), "A3": (842.0, 1191.0), "A5": (420.0, 595.0), "B4": (729.0, 1032.0),
               "B5": (516.0, 729.0), "Letter": (612.0, 792.0)}


def is_image(path: str) -> bool:
    return path.lower().endswith(IMAGE_EXTS)


def make_image_doc(paths: Sequence[str], fit: str = "a4") -> fitz.Document:
    """画像1枚 = 1ページの PDF をメモリ上に作る。

    fit="a4": A4 の用紙（画像の縦横に合わせて縦 / 横）に収める
    fit="image": 画像の大きさのまま（解像度情報がなければ 96dpi とみなす）
    """
    out = fitz.open()
    for path in paths:
        try:
            pix = fitz.Pixmap(path)
        except Exception as e:
            out.close()
            raise EditError(f"画像を読み込めません: {os.path.basename(path)}\n{e}") from e
        w_px, h_px = pix.width, pix.height
        dpi = pix.xres if pix.xres and pix.xres > 1 else 96
        del pix
        if fit == "image":
            pw, ph = w_px * 72 / dpi, h_px * 72 / dpi
            page = out.new_page(width=pw, height=ph)
            page.insert_image(page.rect, filename=path)
        else:
            pw, ph = PAPER_SIZES["A4"]
            if w_px > h_px:
                pw, ph = ph, pw
            page = out.new_page(width=pw, height=ph)
            margin = 18
            box = fitz.Rect(margin, margin, pw - margin, ph - margin)
            page.insert_image(box, filename=path, keep_proportion=True)
    return out


def load_pdf(path: str, password: str | None = None) -> fitz.Document:
    """PDF をメモリに読み込んで開く（ファイルをロックしないので上書き保存できる）。"""
    with open(path, "rb") as f:
        data = f.read()
    # PDF の印がないもの（画像など）を MuPDF に渡すと「修復」されて中身のないページができ、
    # そのページを触るとアプリごと落ちる（access violation）。開く前に断る。
    if b"%PDF" not in data[:1024]:
        raise EditError(f"PDF ではありません: {os.path.basename(path)}")
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:  # 壊れたファイルなど
        raise EditError(f"PDF を開けません: {os.path.basename(path)}\n{e}") from e
    if doc.needs_pass:
        if password is None or not doc.authenticate(password):
            doc.close()
            raise PasswordRequired(path)
    if doc.page_count == 0:
        doc.close()
        raise EditError(f"ページがありません: {os.path.basename(path)}")
    return doc


class PdfDocument:
    MAX_UNDO = 200

    def __init__(self) -> None:
        self.sources: list[Source] = []
        self.pages: list[PageRef] = []
        self.path: str | None = None
        self._undo: list[tuple[str, tuple]] = []
        self._redo: list[tuple[str, tuple]] = []
        self._saved_state: tuple | None = None
        # しおり: None なら元ファイル（sources[0]）のしおり。編集後は
        # (レベル, タイトル, ソース番号, ソース内ページ, 移動先y or None) のタプル
        self.toc: tuple | None = None
        self.meta: tuple | None = None      # 文書の情報（タイトル等）を編集したときだけ ((キー, 値), ...)
        # リンクの追加・削除（保存時に書き込む。ページを並べ替えても移動先が正しくなるように）
        #   追加: (id, ソース, ページ, 回転前の矩形, 移動先)  移動先は ("page", ソース, ページ) か ("uri", URL)
        #   削除: (ソース, ページ, 回転前の矩形を丸めたもの)
        self.links_edit: tuple = ((), ())
        self._link_seq = 0
        self.encryption: dict | None = None # 保存時に付けるパスワード {"user_pw", "owner_pw", "permissions"}
        self.encryption_decided = False     # 元が暗号化ファイルのとき、保存方法を決めたか
        # フォーム: {(ソース番号, ソース内ページ, widget xref): 値}
        self.forms: dict = {}
        self._form_orig: dict = {}
        self._page_ver: dict = {}     # (ソース, ページ) -> 版数（フォーム・注釈の変更で描画し直すため）
        # 注釈: {キー: 値}。キーは "n連番"（このアプリで追加: 値は AnnotSpec）か
        # "xソース:ページ:xref"（元からある注釈: 値は変更後の属性。hidden=True は削除）
        self.annots: dict = {}
        self._annot_orig: dict = {}   # 元からある注釈の、最初に変更する前の属性
        self._key_xref: dict = {}     # 追加した注釈のキー -> 今の xref
        self._aux_xref: dict = {}     # 距離・面積の注釈のキー -> 結果の札（テキストボックス）の xref
        self._annot_seq = 0
        self.show_annots = True       # 注釈を表示するか（A08）
        self._listeners: list[Callable[[], None]] = []
        # 別の文書から入れたページの元の場所: (ソース番号, ソース内ページ) -> (ファイル名, ページ番号 1始まり)
        self.origins: dict[tuple[int, int], tuple[str, int]] = {}
        # 未保存の文書の仮の名前（画像から開いたとき: 画像と同じ場所の「名前.pdf」）。タブ名と保存先の初期値に使う
        self.suggested_path: str | None = None
        self._size_cache: dict[tuple[int, int], tuple[float, float]] = {}
        self._link_cache: dict[tuple[int, int], list[dict]] = {}
        self._label_cache: dict[tuple[int, int], str] = {}
        # タグ: 変えたページだけ (ソース, ページ) -> タグのタプル。それ以外はソースのページに書かれたもの
        self.tags: dict[tuple[int, int], tuple] = {}
        self._tag_cache: dict[tuple[int, int], tuple] = {}

    # ------------------------------------------------------------ 開く/閉じる
    @classmethod
    def open(cls, path: str, password: str | None = None) -> "PdfDocument":
        d = cls()
        src = d._add_source(path, password)
        d.pages = [PageRef(src, i) for i in range(d.sources[src].doc.page_count)]
        d.path = os.path.abspath(path)
        d._saved_state = d._state()
        return d

    @classmethod
    def from_images(cls, paths: Sequence[str], fit: str = "a4") -> "PdfDocument":
        """画像ファイルから新しい（未保存の）PDF を作る。"""
        d = cls()
        src = d._add_doc(make_image_doc(paths, fit), paths[0])
        d.pages = [PageRef(src, i) for i in range(d.sources[src].doc.page_count)]
        d.path = None
        return d

    @classmethod
    def blank(cls, size: tuple[float, float], count: int = 1) -> "PdfDocument":
        """白紙ページだけの新しい（未保存の）PDF を作る。size=(幅, 高さ) pt。"""
        tmp = fitz.open()
        for _ in range(max(1, count)):
            tmp.new_page(width=size[0], height=size[1])
        d = cls()
        src = d._add_doc(tmp, "blank.pdf")
        d.pages = [PageRef(src, i) for i in range(max(1, count))]
        d.path = None
        return d

    def page_origin(self, i: int) -> tuple[str, int, bool]:
        """ページの元の場所（ファイル名, ページ番号 1始まり, 別の文書から来たか）。"""
        ref = self.pages[i]
        o = self.origins.get((ref.src, ref.index))
        if o:
            return o[0], o[1], True
        name = os.path.basename(self.sources[ref.src].path)
        if name == "blank.pdf":
            name = "白紙"
        return name, ref.index + 1, False

    def copy_within(self, indices: Sequence[int], at: int) -> list[int]:
        """選んだページのコピーを位置 at（0..N）に入れる。"""
        idx = self._check(indices)
        at = max(0, min(at, len(self.pages)))
        refs = [self.pages[i] for i in idx]
        self._apply(f"{len(refs)} ページコピー", self.pages[:at] + refs + self.pages[at:])
        return list(range(at, at + len(refs)))

    def _add_doc(self, doc: fitz.Document, path: str) -> int:
        """メモリ上で作った PDF をソースとして加える（保存時に一緒に書き出される）。"""
        data = doc.tobytes(garbage=1, deflate=True)
        doc.close()
        self.sources.append(Source(os.path.abspath(path), fitz.open(stream=data, filetype="pdf")))
        return len(self.sources) - 1

    @classmethod
    def merge(cls, paths: Sequence[str], passwords=None, bookmarks: bool = True) -> "PdfDocument":
        """複数の PDF をつなげた新しい（未保存の）文書を作る。

        bookmarks=True ならファイル名のしおりを作り、各ファイルのしおりをその下に入れる。
        passwords: パス -> パスワード の辞書（必要なものだけ）
        """
        d = cls()
        toc = []
        for path in paths:
            src = d._add_source(path, (passwords or {}).get(path))
            doc = d.sources[src].doc
            d.pages.extend(PageRef(src, i) for i in range(doc.page_count))
            if bookmarks:
                toc.append((1, os.path.splitext(os.path.basename(path))[0], src, 0, None))
                for lvl, title, pno, to in _source_toc(doc):
                    toc.append((lvl + 1, title, src, pno, to))
        if bookmarks:
            d.toc = tuple(toc)
        d.path = None
        return d

    def close(self) -> None:
        for s in self.sources:
            s.doc.close()
        self.sources.clear()
        self.pages.clear()
        self._listeners.clear()

    def _add_source(self, path: str, password: str | None = None) -> int:
        doc = load_pdf(path, password)
        meta = doc.metadata or {}
        enc = meta.get("encryption") or ""
        self.sources.append(Source(os.path.abspath(path), doc, password, enc, doc.permissions if enc else None))
        return len(self.sources) - 1

    # ------------------------------------------------------------ 通知
    def add_listener(self, fn: Callable[[], None]) -> None:
        self._listeners.append(fn)

    def _notify(self) -> None:
        for fn in list(self._listeners):
            fn()

    # ------------------------------------------------------------ 参照
    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def is_modified(self) -> bool:
        return self._state() != self._saved_state

    def page_version(self, i: int):
        ref = self.pages[i]
        return self._page_ver.get((ref.src, ref.index), 0), self.show_annots

    def page_size(self, i: int) -> tuple[float, float]:
        """表示上のページサイズ（pt、回転適用後）。"""
        ref = self.pages[i]
        key = (ref.src, ref.index)
        size = self._size_cache.get(key)
        if size is None:
            r = self.sources[ref.src].doc[ref.index].rect
            size = (r.width, r.height)
            self._size_cache[key] = size
        if ref.rot in (90, 270):
            return size[1], size[0]
        return size

    def _page_and_matrix(self, ref: PageRef, zoom: float, extra_rot: int = 0):
        page = self.sources[ref.src].doc[ref.index]
        mat = fitz.Matrix(zoom, zoom).prerotate((ref.rot + extra_rot) % 360)
        return page, mat

    def render(self, i: int, zoom: float, extra_rot: int = 0) -> fitz.Pixmap:
        """ページ全体を描画する。zoom は 1pt あたりのピクセル数。

        extra_rot は表示だけの回転（ファイルには反映しない）。
        """
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        return page.get_pixmap(matrix=mat, alpha=False, annots=self.show_annots)

    def render_region(self, i: int, zoom: float,
                      x0: float, y0: float, x1: float, y1: float, extra_rot: int = 0):
        """ページの一部だけ描画する（高倍率時用）。

        座標はページ左上を原点とした描画ピクセル座標。
        戻り値: (pixmap, 描画されたピクセル領域の左上 x, y)
        """
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        bbox = page.rect * mat
        clip = fitz.Rect(x0 + bbox.x0, y0 + bbox.y0,
                         x1 + bbox.x0, y1 + bbox.y0) * ~mat
        pix = page.get_pixmap(matrix=mat, clip=clip, alpha=False, annots=self.show_annots)
        return pix, pix.x - bbox.x0, pix.y - bbox.y0

    # ------------------------------------------------------------ 座標変換・リンク
    # 「ページ座標」は page.rect の座標系（リンク・しおりの移動先と同じ）。
    # 「表示座標」はページ左上を原点とした、倍率 zoom・回転適用後の座標。
    def display_to_page(self, i: int, zoom: float, x: float, y: float,
                        extra_rot: int = 0) -> tuple[float, float]:
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        bbox = page.rect * mat
        p = fitz.Point(x + bbox.x0, y + bbox.y0) * ~mat
        return p.x, p.y

    def page_to_display(self, i: int, zoom: float, x: float, y: float,
                        extra_rot: int = 0) -> tuple[float, float]:
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        bbox = page.rect * mat
        p = fitz.Point(x, y) * mat
        return p.x - bbox.x0, p.y - bbox.y0

    def display_transform(self, i: int, zoom: float, extra_rot: int = 0):
        """ページ座標 → 表示座標の変換に使う (行列, 左上オフセット)。繰り返し変換する描画用。"""
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        bbox = page.rect * mat
        return mat, (bbox.x0, bbox.y0)

    def links(self, i: int) -> list[dict]:
        """ページのリンク（元からあるもの − 削除したもの ＋ 追加したもの）。from は表示と同じ座標系。"""
        ref = self.pages[i]
        key = (ref.src, ref.index)
        if key not in self._link_cache:
            try:
                self._link_cache[key] = self.sources[ref.src].doc[ref.index].get_links()
            except Exception:
                self._link_cache[key] = []
        added, removed = self.links_edit
        if not added and not removed:
            return self._link_cache[key]
        page = self.sources[ref.src].doc[ref.index]
        rm = {r[2] for r in removed if (r[0], r[1]) == key}
        out = [ln for ln in self._link_cache[key] if self._link_key(page, ln["from"]) not in rm]
        for lid, src, index, rect, target in added:
            if (src, index) != key:
                continue
            ln = {"from": fitz.Rect(rect) * page.rotation_matrix, "_id": lid}
            if target[0] == "uri":
                ln.update(kind=fitz.LINK_URI, uri=target[1])
            else:
                ln.update(kind=fitz.LINK_GOTO, page=-1, _target=(target[1], target[2]))
            out.append(ln)
        return out

    @staticmethod
    def _link_key(page, rect) -> tuple:
        """リンクを見分けるための、回転前の座標を丸めた矩形。"""
        r = fitz.Rect(rect) * page.derotation_matrix
        r.normalize()
        return (round(r.x0), round(r.y0), round(r.x1), round(r.y1))

    def add_link(self, i: int, rect, target: tuple, replace_link: dict | None = None) -> bool:
        """リンクを追加（replace_link を渡すとそのリンクを置き換える）。rect は表示と同じ座標系。
        target: ("page", 表示中のページ番号) / ("uri", URL)"""
        ref = self.pages[i]
        page = self.sources[ref.src].doc[ref.index]
        u = fitz.Rect(rect) * page.derotation_matrix
        u.normalize()
        if target[0] == "page":
            tref = self.pages[target[1]]
            tgt = ("page", tref.src, tref.index)
        else:
            tgt = ("uri", str(target[1]))
        added, removed = self.links_edit
        added, removed = list(added), list(removed)
        if replace_link is not None:
            if "_id" in replace_link:
                added = [a for a in added if a[0] != replace_link["_id"]]
            else:
                removed.append((ref.src, ref.index, self._link_key(page, replace_link["from"])))
        self._link_seq += 1
        added.append((self._link_seq, ref.src, ref.index, tuple(u), tgt))
        desc = "リンクを変更" if replace_link is not None else "リンクを追加"
        return self._apply(desc, links=(tuple(added), tuple(removed)))

    def delete_link(self, i: int, link: dict) -> bool:
        ref = self.pages[i]
        page = self.sources[ref.src].doc[ref.index]
        added, removed = self.links_edit
        if "_id" in link:
            added = tuple(a for a in added if a[0] != link["_id"])
        else:
            removed = tuple(removed) + ((ref.src, ref.index, self._link_key(page, link["from"])),)
        return self._apply("リンクを削除", links=(tuple(added), tuple(removed)))

    def _write_links(self, refs: list[PageRef], out: fitz.Document) -> None:
        """保存時: 削除したリンクを消し、追加したリンクを今の並びでのページ番号で書き込む。"""
        added, removed = self.links_edit
        if not added and not removed:
            return
        first: dict[tuple[int, int], int] = {}
        for k, r in enumerate(refs):
            first.setdefault((r.src, r.index), k)
        rm = {}
        for src, index, key in removed:
            rm.setdefault((src, index), set()).add(key)
        for k, r in enumerate(refs):
            page = out[k]
            keys = rm.get((r.src, r.index))
            if keys:
                for ln in [ln for ln in page.get_links() if self._link_key(page, ln["from"]) in keys]:
                    page.delete_link(ln)
            for _lid, src, index, rect, target in added:
                if (src, index) != (r.src, r.index):
                    continue
                if target[0] == "uri":
                    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(rect), "uri": target[1]})
                elif (target[1], target[2]) in first:
                    page.insert_link({"kind": fitz.LINK_GOTO, "from": fitz.Rect(rect),
                                      "page": first[(target[1], target[2])], "to": fitz.Point(0, 0)})

    def find_page(self, src: int, index: int) -> int | None:
        """ソースPDFの index ページが、今の並びで何ページ目にあるか（最初の1つ）。"""
        for i, ref in enumerate(self.pages):
            if ref.src == src and ref.index == index:
                return i
        return None

    def page_label(self, i: int) -> str:
        """PDF に設定された論理ページ番号（i, ii, A-1 など）。無ければ空文字。"""
        ref = self.pages[i]
        key = (ref.src, ref.index)
        if key not in self._label_cache:
            try:
                self._label_cache[key] = self.sources[ref.src].doc[ref.index].get_label() or ""
            except Exception:
                self._label_cache[key] = ""
        return self._label_cache[key]

    # ------------------------------------------------------------ タグ
    def _src_tags(self, src: int, index: int) -> tuple:
        key = (src, index)
        if key not in self._tag_cache:
            self._tag_cache[key] = T.read(self.sources[src].doc, index)
        return self._tag_cache[key]

    def _tags_of(self, ref: PageRef) -> tuple:
        key = (ref.src, ref.index)
        return self.tags[key] if key in self.tags else self._src_tags(*key)

    def page_tags(self, i: int) -> tuple:
        """ページ i のタグ。"""
        return self._tags_of(self.pages[i])

    def all_tags(self) -> list[tuple[str, int]]:
        """文書にあるタグと、それが付いたページ数（名前順）。"""
        count: dict[str, int] = {}
        for ref in self.pages:
            for t in self._tags_of(ref):
                count[t] = count.get(t, 0) + 1
        return sorted(count.items(), key=lambda kv: kv[0].casefold())

    def pages_with_tag(self, tag: str | None = None) -> list[int]:
        """タグ tag が付いたページ（None ならタグが1つでも付いたページ）。"""
        return [i for i, ref in enumerate(self.pages)
                if (tag in self._tags_of(ref) if tag is not None else self._tags_of(ref))]

    def _change_tags(self, refs, fn, desc: str) -> bool:
        new = dict(self.tags)
        for ref in refs:
            old = self._tags_of(ref)
            tags = T.clean(fn(old))
            key = (ref.src, ref.index)
            if tags == self._src_tags(*key):
                new.pop(key, None)
            else:
                new[key] = tags
        return self._apply(desc, tags=new)

    def add_tags(self, indices: Sequence[int], tags) -> bool:
        """選んだページにタグを付ける。"""
        idx = self._check(indices)
        tags = T.clean(tags)
        if not tags:
            return False
        return self._change_tags([self.pages[i] for i in idx], lambda old: old + tags,
                                 f"{len(idx)} ページにタグ「{'、'.join(tags)}」を付ける")

    def remove_tags(self, indices: Sequence[int], tags) -> bool:
        """選んだページからタグを外す。"""
        idx = self._check(indices)
        drop = set(T.clean(tags))
        return self._change_tags([self.pages[i] for i in idx],
                                 lambda old: tuple(t for t in old if t not in drop),
                                 f"{len(idx)} ページのタグを外す")

    def edit_tags(self, indices: Sequence[int], add=(), remove=()) -> bool:
        """選んだページに add を付け、remove を外す（1回の「元に戻す」で戻る）。"""
        idx = self._check(indices)
        add, drop = T.clean(add), set(T.clean(remove)) - set(T.clean(add))
        return self._change_tags([self.pages[i] for i in idx],
                                 lambda old: tuple(t for t in old if t not in drop) + add,
                                 f"{len(idx)} ページのタグを変更")

    def set_tags(self, indices: Sequence[int], tags) -> bool:
        """選んだページのタグをそっくり置き換える。"""
        idx = self._check(indices)
        tags = T.clean(tags)
        return self._change_tags([self.pages[i] for i in idx], lambda old: tags,
                                 f"{len(idx)} ページのタグを変更")

    def rename_tag(self, old: str, new: str) -> bool:
        """文書全体でタグの名前を変える（同じ名前が既にあればまとめる）。"""
        new_t = T.clean([new])
        if not new_t or new_t[0] == old:
            return False
        return self._change_tags(self.pages,
                                 lambda tags: tuple(new_t[0] if t == old else t for t in tags),
                                 f"タグ「{old}」を「{new_t[0]}」に変更")

    def delete_tag(self, tag: str) -> bool:
        """文書全体からタグを消す。"""
        return self._change_tags(self.pages, lambda tags: tuple(t for t in tags if t != tag),
                                 f"タグ「{tag}」を削除")

    # ---- 色タグ（"#RRGGBB" のタグ）
    def page_colors(self, i: int) -> tuple:
        """ページ i の色タグ（付けた順）。"""
        return T.colors_of(self.page_tags(i))

    def doc_colors(self) -> list[str]:
        """この文書で使われている色（最初に出てきた順）。"""
        seen: dict[str, None] = {}
        for ref in self.pages:
            for c in T.colors_of(self._tags_of(ref)):
                seen.setdefault(c, None)
        return list(seen)

    def pages_with_colors(self, colors=None) -> list[int]:
        """colors のどれかが付いたページ（None なら色が1つでも付いたページ）。"""
        want = None if colors is None else {T.norm_color(c) for c in colors}
        out = []
        for i, ref in enumerate(self.pages):
            have = T.colors_of(self._tags_of(ref))
            if have and (want is None or want.intersection(have)):
                out.append(i)
        return out

    def toggle_color(self, indices, color: str) -> bool:
        """選んだページに色を付ける。全部に付いていれば外す。"""
        c = T.norm_color(color)
        if not c:
            return False
        idx = self._check(indices)
        if all(c in self.page_tags(i) for i in idx):
            return self._change_tags([self.pages[i] for i in idx],
                                     lambda old: tuple(t for t in old if t != c),
                                     f"{len(idx)} ページの色タグを外す")
        return self._change_tags([self.pages[i] for i in idx], lambda old: old + (c,),
                                 f"{len(idx)} ページに色タグを付ける")

    def clear_colors(self, indices) -> bool:
        """選んだページの色タグを全部外す（文字のタグは残す）。"""
        idx = self._check(indices)
        return self._change_tags([self.pages[i] for i in idx],
                                 lambda old: tuple(t for t in old if not T.is_color(t)),
                                 f"{len(idx)} ページの色タグをすべて外す")

    def _write_tags(self, refs: list[PageRef], out: fitz.Document) -> None:
        """タグを書き出すページに書く（ページのコピーでは引き継がれないため）。"""
        for k, ref in enumerate(refs):
            tags = self._tags_of(ref)
            if tags:
                try:
                    T.write(out, k, tags)
                except Exception:
                    pass

    # ------------------------------------------------------------ テキスト
    # PyMuPDF のテキスト座標は「回転前」の座標系なので、rotation_matrix で
    # page.rect の座標系（表示・リンクと同じ）に変換してから使う。
    def page_chars(self, i: int) -> list[tuple[fitz.Rect, str, int]]:
        """ページの文字を読み順に [(矩形, 文字, 行番号)] で返す（キャッシュ付き）。"""
        ref = self.pages[i]
        key = (ref.src, ref.index)
        cache = self.__dict__.setdefault("_char_cache", {})
        if key not in cache:
            page = self.sources[ref.src].doc[ref.index]
            m = page.rotation_matrix
            out, line_no = [], 0
            try:
                rd = page.get_text("rawdict")
            except Exception:
                rd = {"blocks": []}
            for b in rd["blocks"]:
                if b.get("type") != 0:
                    continue
                for ln in b["lines"]:
                    for sp in ln["spans"]:
                        for ch in sp["chars"]:
                            out.append((fitz.Rect(ch["bbox"]) * m, ch["c"], line_no))
                    line_no += 1
            if len(cache) > 50:
                cache.pop(next(iter(cache)))
            cache[key] = out
        return cache[key]

    def search_page(self, i: int, text: str) -> list[tuple[fitz.Rect, str]]:
        """ページ内を検索して [(表示座標系の矩形, 前後の文脈)] を返す（大文字小文字は区別しない）。"""
        ref = self.pages[i]
        page = self.sources[ref.src].doc[ref.index]
        try:
            hits = page.search_for(text)
        except Exception:
            return []
        out = []
        m = page.rotation_matrix
        width = page.mediabox.width + page.mediabox.x0 + 1000
        for r in hits:
            try:
                line = page.get_textbox(fitz.Rect(-1000, r.y0 + 1, width, r.y1 - 1)).replace("\n", " ")
            except Exception:
                line = ""
            out.append((r * m, _context(line, text)))
        return out

    def render_clip(self, i: int, rect: fitz.Rect, zoom: float, extra_rot: int = 0) -> fitz.Pixmap:
        """ページの一部（page.rect 座標系の rect）を描画する。範囲指定の画像コピー用。"""
        page, mat = self._page_and_matrix(self.pages[i], zoom, extra_rot)
        return page.get_pixmap(matrix=mat, clip=rect, alpha=False, annots=self.show_annots)

    def outline(self) -> list:
        """しおり（[(レベル, タイトル, ソース番号, ソース内ページ, 移動先y or None)]）。"""
        return self.outline_entries()

    # ------------------------------------------------------------ 元に戻す
    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo_text(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_text(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    def _state(self) -> tuple:
        return (tuple(self.pages), self.toc, tuple(sorted(self.forms.items(), key=lambda kv: kv[0])),
                tuple(sorted(self.annots.items(), key=lambda kv: kv[0])), self.meta, self.links_edit,
                tuple(sorted(self.tags.items())))

    def _set_state(self, state: tuple) -> None:
        pages, toc, forms, annots, meta, links_edit, tags = state
        self.links_edit = links_edit
        self.tags = dict(tags)
        self.pages = list(pages)
        self.toc = toc
        self.meta = meta
        self._sync_forms(dict(forms))
        self._sync_annots(dict(annots))

    def undo(self) -> str | None:
        if not self._undo:
            return None
        desc, state = self._undo.pop()
        self._redo.append((desc, self._state()))
        self._set_state(state)
        self._notify()
        return desc

    def redo(self) -> str | None:
        if not self._redo:
            return None
        desc, state = self._redo.pop()
        self._undo.append((desc, self._state()))
        self._set_state(state)
        self._notify()
        return desc

    def _apply(self, desc: str, new_pages: Iterable[PageRef] | None = None,
               toc=_KEEP, forms: dict | None = None, annots: dict | None = None, meta=_KEEP,
               links=_KEEP, tags: dict | None = None) -> bool:
        new = (tuple(new_pages) if new_pages is not None else tuple(self.pages),
               self.toc if toc is _KEEP else toc,
               tuple(sorted((forms if forms is not None else self.forms).items(), key=lambda kv: kv[0])),
               tuple(sorted((annots if annots is not None else self.annots).items(), key=lambda kv: kv[0])),
               self.meta if meta is _KEEP else meta,
               self.links_edit if links is _KEEP else links,
               tuple(sorted((tags if tags is not None else self.tags).items())))
        if new == self._state():
            return False
        self._undo.append((desc, self._state()))
        del self._undo[:-self.MAX_UNDO]
        self._redo.clear()
        self._set_state(new)
        self._notify()
        return True

    # ------------------------------------------------------------ 編集操作
    def _check(self, indices: Sequence[int]) -> list[int]:
        idx = sorted(set(indices))
        if not idx:
            raise EditError("ページが選択されていません")
        if idx[0] < 0 or idx[-1] >= len(self.pages):
            raise IndexError("ページ番号が範囲外です")
        return idx

    def delete(self, indices: Sequence[int]) -> int:
        """削除して、削除後にフォーカスすべきページ番号を返す。"""
        idx = self._check(indices)
        if len(idx) >= len(self.pages):
            raise EditError("すべてのページを削除することはできません")
        drop = set(idx)
        self._apply(f"{len(idx)} ページ削除",
                    (p for i, p in enumerate(self.pages) if i not in drop))
        return min(idx[0], len(self.pages) - 1)

    def rotate(self, indices: Sequence[int], degrees: int) -> list[int]:
        idx = self._check(indices)
        sel = set(idx)
        new = [p._replace(rot=(p.rot + degrees) % 360) if i in sel else p
               for i, p in enumerate(self.pages)]
        self._apply(f"{len(idx)} ページ回転", new)
        return idx

    def move(self, indices: Sequence[int], dest: int) -> list[int]:
        """選択ページを dest（移動前のリストでの挿入位置 0..N）へ移動する。"""
        idx = self._check(indices)
        dest = max(0, min(dest, len(self.pages)))
        sel = set(idx)
        moving = [self.pages[i] for i in idx]
        rest = [p for i, p in enumerate(self.pages) if i not in sel]
        pos = dest - sum(1 for i in idx if i < dest)
        self._apply(f"{len(idx)} ページ移動", rest[:pos] + moving + rest[pos:])
        return list(range(pos, pos + len(moving)))

    def duplicate(self, indices: Sequence[int]) -> list[int]:
        """選択ページの複製を、選択範囲の最後のページの直後に挿入する。"""
        idx = self._check(indices)
        copies = [self.pages[i] for i in idx]
        pos = idx[-1] + 1
        self._apply(f"{len(idx)} ページ複製",
                    self.pages[:pos] + copies + self.pages[pos:])
        return list(range(pos, pos + len(copies)))

    def insert_pdf(self, path: str, at: int, password: str | None = None) -> list[int]:
        """別PDFの全ページを位置 at に挿入する。"""
        at = max(0, min(at, len(self.pages)))
        src = self._add_source(path, password)
        refs = [PageRef(src, i) for i in range(self.sources[src].doc.page_count)]
        self._apply(f"{os.path.basename(path)} を挿入",
                    self.pages[:at] + refs + self.pages[at:])
        return list(range(at, at + len(refs)))

    def insert_blank(self, at: int, count: int = 1, size: tuple | None = None) -> list[int]:
        """白紙ページを at に count 枚入れる。size=(幅, 高さ) pt。省略時は隣のページと同じ大きさ。"""
        at = max(0, min(at, len(self.pages)))
        if size is None:
            near = min(max(0, at - 1), len(self.pages) - 1) if self.pages else None
            size = self.page_size(near) if near is not None else PAPER_SIZES["A4"]
        tmp = fitz.open()
        for _ in range(max(1, count)):
            tmp.new_page(width=size[0], height=size[1])
        src = self._add_doc(tmp, self.sources[0].path if self.sources else "blank.pdf")
        refs = [PageRef(src, i) for i in range(max(1, count))]
        self._apply(f"白紙ページを {len(refs)} 枚挿入", self.pages[:at] + refs + self.pages[at:])
        return list(range(at, at + len(refs)))

    def insert_images(self, paths: Sequence[str], at: int, fit: str = "a4") -> list[int]:
        """画像ファイルを1枚ずつページとして at に入れる。"""
        at = max(0, min(at, len(self.pages)))
        src = self._add_doc(make_image_doc(paths, fit), paths[0])
        refs = [PageRef(src, i) for i in range(self.sources[src].doc.page_count)]
        self._apply(f"画像を {len(refs)} ページ挿入", self.pages[:at] + refs + self.pages[at:])
        return list(range(at, at + len(refs)))

    def interleave(self, indices: Sequence[int] | None = None, reverse_back: bool = True) -> list[int]:
        """両面スキャンの並べ替え。前半を表面、後半を裏面として交互に並べる。

        裏面の束を裏返してスキャンした場合（最後のページから順に入っている）は reverse_back=True。
        """
        idx = list(range(len(self.pages))) if not indices else self._check(indices)
        if len(idx) < 2:
            raise EditError("2ページ以上必要です")
        if idx != list(range(idx[0], idx[-1] + 1)):
            raise EditError("連続したページを選んでください（表面の束と裏面の束が続けて入っている範囲）")
        block = [self.pages[i] for i in idx]
        half = (len(block) + 1) // 2
        front, back = block[:half], block[half:]
        if reverse_back:
            back = back[::-1]
        mixed = []
        for k in range(half):
            mixed.append(front[k])
            if k < len(back):
                mixed.append(back[k])
        new = self.pages[:idx[0]] + mixed + self.pages[idx[-1] + 1:]
        self._apply(f"{len(idx)} ページを両面の順に並べ替え", new)
        return idx

    def reverse(self, indices: Sequence[int] | None = None) -> list[int]:
        """選んだページ（なければ全ページ）の順番を逆にする。飛び飛びの選択なら、その位置の中で逆にする。"""
        idx = list(range(len(self.pages))) if not indices or len(indices) < 2 else self._check(indices)
        new = list(self.pages)
        for i, ref in zip(idx, [self.pages[i] for i in reversed(idx)]):
            new[i] = ref
        self._apply(f"{len(idx)} ページを逆順に", new)
        return idx

    def insert_from(self, other: "PdfDocument", rows: Sequence[int], at: int,
                    replace: int | None = None, track_origin: bool = False) -> list[int]:
        """別の文書（別タブ）のページを、今の見た目のまま（回転・注釈込み）コピーして入れる。
        replace にページ番号を渡すと、そのページを入れたページで置き換える。"""
        rows = list(rows)
        if not rows:
            raise EditError("ページが選択されていません")
        out = other.build(rows, with_toc=False)
        src = self._add_doc(out, other.path or "copy.pdf")
        refs = [PageRef(src, i) for i in range(len(rows))]
        if track_origin:      # 元の場所（ファイル名・ページ）を覚える（ページ集め用）
            for k, r in enumerate(rows):
                name, no, _f = other.page_origin(r)
                self.origins[(src, k)] = (name, no)
        return self._put_refs(refs, at, replace, "別のタブから")

    def insert_pdf_bytes(self, data: bytes, at: int, replace: int | None = None,
                         name: str = "drop.pdf") -> list[int]:
        """PDF のデータ（別ウィンドウからドラッグされたページなど）を入れる。replace は insert_from と同じ。"""
        try:
            doc = fitz.open(stream=data, filetype="pdf")
        except Exception as e:
            raise EditError("ドロップされたページを読み込めませんでした") from e
        if doc.page_count == 0:
            doc.close()
            raise EditError("ドロップされたページがありません")
        self.sources.append(Source(os.path.abspath(name), doc))
        src = len(self.sources) - 1
        refs = [PageRef(src, i) for i in range(doc.page_count)]
        return self._put_refs(refs, at, replace, "別のウィンドウから")

    def _put_refs(self, refs: list, at: int, replace: int | None, where: str) -> list[int]:
        if replace is not None and 0 <= replace < len(self.pages):
            self._apply(f"{replace + 1} ページを{where}の {len(refs)} ページと差し替え",
                        self.pages[:replace] + refs + self.pages[replace + 1:])
            return list(range(replace, replace + len(refs)))
        at = max(0, min(at, len(self.pages)))
        self._apply(f"{len(refs)} ページを{where}コピー", self.pages[:at] + refs + self.pages[at:])
        return list(range(at, at + len(refs)))

    def page_details(self, i: int) -> dict:
        """詳細ビュー用: ページごとの情報（重いものはソースのページ単位でキャッシュ）。"""
        ref = self.pages[i]
        page = self.sources[ref.src].doc[ref.index]
        key = (ref.src, ref.index, self.page_version(i))
        cache = self.__dict__.setdefault("_detail_cache", {})
        info = cache.get(key)
        if info is None:
            try:
                text = page.get_text()
            except Exception:
                text = ""
            try:
                fonts = len(page.get_fonts())
                images = len(page.get_images())
            except Exception:
                fonts = images = 0
            try:
                csize = sum(len(self.sources[ref.src].doc.xref_stream_raw(x) or b"")
                            for x in page.get_contents())
            except Exception:
                csize = 0
            mb, cb = page.mediabox, page.cropbox
            info = {
                "chars": len("".join(text.split())), "words": len(text.split()),
                "fonts": fonts, "images": images,
                "annots": sum(1 for a in page.annots() if a.type[0] not in A.SKIP_TYPES),
                "widgets": sum(1 for _ in page.widgets()),
                "content": csize,
                "cropped": abs(mb.width - cb.width) > 0.5 or abs(mb.height - cb.height) > 0.5,
                "first_line": next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:80],
            }
            cache[key] = info
        w, h = self.page_size(i)
        return dict(info, width=w, height=h, rotation=(page.rotation + ref.rot) % 360, label=self.page_label(i),
                    links=len(self.links(i)), source=self.sources[ref.src].path or "",
                    source_page=ref.index + 1)

    def replace_pages(self, indices: Sequence[int], path: str, src_pages: Sequence[int] | None = None,
                      password: str | None = None) -> list[int]:
        """選択ページを別PDFのページと差し替える。

        選択が連続していれば、その範囲を新しいページ（枚数は自由）で置き換える。
        飛び飛びの選択なら、同じ枚数のページを1対1で差し替える。
        """
        idx = self._check(indices)
        loaded = load_pdf(path, password)     # 条件を確かめてからソースに加える
        n = loaded.page_count
        src_pages = list(range(n)) if src_pages is None else [p for p in src_pages if 0 <= p < n]
        contiguous = idx == list(range(idx[0], idx[-1] + 1))
        if not src_pages:
            loaded.close()
            raise EditError("差し替えるページがありません")
        if not contiguous and len(src_pages) != len(idx):
            loaded.close()
            raise EditError(f"飛び飛びに選んだ {len(idx)} ページを差し替えるには、"
                            f"同じ {len(idx)} ページを指定してください（今は {len(src_pages)} ページ）")
        self.sources.append(Source(os.path.abspath(path), loaded))
        src = len(self.sources) - 1
        refs = [PageRef(src, p) for p in src_pages]
        if contiguous:
            new = self.pages[:idx[0]] + refs + self.pages[idx[-1] + 1:]
            result = list(range(idx[0], idx[0] + len(refs)))
        else:
            if len(refs) != len(idx):
                raise EditError(f"飛び飛びに選んだ {len(idx)} ページを差し替えるには、"
                                f"同じ {len(idx)} ページを指定してください（今は {len(refs)} ページ）")
            new = list(self.pages)
            for i, r in zip(idx, refs):
                new[i] = r
            result = idx
        self._apply(f"{len(idx)} ページを差し替え", new)
        return result

    # ------------------------------------------------------------ 第12段階: 内容の編集
    def add_annots(self, specs: list, desc: str) -> list[str]:
        """注釈をまとめて追加（元に戻すは1回で全部戻る）。"""
        annots = dict(self.annots)
        keys = []
        for spec in specs:
            self._annot_seq += 1
            key = f"n{self._annot_seq}"
            annots[key] = spec
            keys.append(key)
        self._apply(desc, annots=annots)
        return keys

    def pending_redactions(self) -> list[str]:
        return [k for k, v in self.annots.items() if k.startswith("n") and v is not None and v.kind == "redact"]

    def apply_redactions(self) -> int:
        """墨消しの範囲にある文字・画像・図形を本当に消し、黒く塗る（元に戻せる）。戻り値: 処理したページ数"""
        keys = self.pending_redactions()
        if not keys:
            raise EditError("墨消しの範囲がありません。墨消しツールで範囲を指定してください")
        targets = {(self.annots[k].src, self.annots[k].index) for k in keys}
        idx = [i for i, r in enumerate(self.pages) if (r.src, r.index) in targets]
        if not idx:
            raise EditError("墨消しの範囲があるページが見つかりません")
        out = self.build(idx, with_toc=False)      # 範囲（Redact 注釈）ごと書き出した複製
        try:
            for page in out:
                page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
        new_doc = fitz.open(stream=data, filetype="pdf")
        self.sources.append(Source(self.sources[self.pages[idx[0]].src].path, new_doc))
        s_i = len(self.sources) - 1
        new = list(self.pages)
        for k, i in enumerate(idx):
            new[i] = PageRef(s_i, k)
        annots = {k: v for k, v in self.annots.items() if k not in keys}
        self._apply(f"{len(idx)} ページを墨消し", new, annots=annots)
        return len(idx)

    def erase_area(self, i: int, rect) -> list[int]:
        """範囲（表示と同じ座標系）の文字・画像・図形を本当に消して白く塗る。すぐ実行（元に戻せる）。"""
        def fn(page, _i):
            r = self._unrot(page, fitz.Rect(rect))
            if r.is_empty:
                raise EditError("範囲が小さすぎます")
            for a in list(page.annots(types=[fitz.PDF_ANNOT_REDACT])):
                page.delete_annot(a)          # 実行前の墨消しの範囲を巻き込まない（複製側だけ）
            page.add_redact_annot(r, fill=(1, 1, 1))
            page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_PIXELS)
        return self._transform([i], fn, "範囲を白塗り（中身を消去）")

    def put_text(self, i: int, rect, text: str, fontsize: float = 12.0, color: tuple = (0, 0, 0)) -> list[int]:
        """ページの中身として文字を書き込む（注釈ではない）。rect は表示と同じ座標系。"""
        cjk = any(ord(c) > 0x2000 for c in text)

        def fn(page, _i):
            vr = page.rect
            r = fitz.Rect(rect)
            for _ in range(20):               # 入りきらなければ下へ広げる
                rc = page.insert_textbox(self._unrot(page, r), text, fontsize=fontsize,
                                         fontname="japan" if cjk else "helv", color=color,
                                         rotate=page.rotation)
                if rc >= 0 or r.y1 >= vr.y1:
                    break
                r.y1 = min(vr.y1, r.y1 + fontsize * 1.5)

        return self._transform([i], fn, "文字を書き込み")

    def put_image(self, i: int, rect, path: str) -> list[int]:
        """ページの中身として画像を貼る（縦横比は保つ）。"""
        try:
            fitz.Pixmap(path)
        except Exception as e:
            raise EditError(f"画像を読み込めません: {os.path.basename(path)}") from e

        def fn(page, _i):
            page.insert_image(self._unrot(page, fitz.Rect(rect)), filename=path, rotate=page.rotation,
                              keep_proportion=True)

        return self._transform([i], fn, "画像を貼り付け")

    # ------------------------------------------------------------ 第11段階: ページの加工
    # 座標はすべて「表示と同じ座標系」（page.rect: 回転適用後、左上原点、pt）で受け取り、
    # 書き込むときに derotation_matrix で回転前の座標に直す（文字・画像は rotate=ページの回転）。
    def content_bbox(self, i: int) -> fitz.Rect:
        """ページの白くない部分を囲む矩形（表示と同じ座標系）。何もなければページ全体。"""
        ref = self.pages[i]
        key = (ref, self.page_version(i))
        cache = self.__dict__.setdefault("_bbox_cache", {})
        if key in cache:
            return fitz.Rect(cache[key])
        zoom = 0.5
        pix = self.render(i, zoom)
        gray = fitz.Pixmap(fitz.csGRAY, pix)
        w, h, st, sm = gray.width, gray.height, gray.stride, gray.samples
        rows = [y for y in range(h) if min(sm[y * st:y * st + w]) < 235]
        if not rows:
            r = fitz.Rect(0, 0, *self.page_size(i))
        else:
            cols = [x for x in range(w) if min(sm[x:x + st * h:st]) < 235]
            r = fitz.Rect(cols[0] / zoom, rows[0] / zoom, (cols[-1] + 1) / zoom, (rows[-1] + 1) / zoom)
            pw, ph = self.page_size(i)
            r &= fitz.Rect(0, 0, pw, ph)
        if len(cache) > 500:
            cache.clear()
        cache[key] = tuple(r)
        return r

    def _transform(self, idx: list[int], fn, desc: str) -> list[int]:
        """選んだページを書き出した複製に fn(page, 表示中のページ番号) で手を加え、差し替える（元に戻せる）。"""
        out = self.build(idx, with_toc=False)
        try:
            for k, i in enumerate(idx):
                fn(out[k], i)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
        new_doc = fitz.open(stream=data, filetype="pdf")
        self.sources.append(Source(self.sources[self.pages[idx[0]].src].path, new_doc))
        src = len(self.sources) - 1
        new = list(self.pages)
        for k, i in enumerate(idx):
            new[i] = PageRef(src, k)
        self._apply(desc, new)
        return idx

    @staticmethod
    def _unrot(page: fitz.Page, rect: fitz.Rect) -> fitz.Rect:
        r = fitz.Rect(rect) * page.derotation_matrix
        r.normalize()
        return r

    def crop(self, indices: Sequence[int], margins: tuple | None = None, auto: bool = False,
             pad: float = 6.0) -> list[int]:
        """トリミング。margins=(上, 下, 左, 右) pt で切り取るか、auto=True で白い余白を自動で切り取る。"""
        idx = self._check(indices)
        boxes = {}
        for i in idx:
            pw, ph = self.page_size(i)
            if auto:
                r = self.content_bbox(i) + (-pad, -pad, pad, pad)
                r &= fitz.Rect(0, 0, pw, ph)
            else:
                t, b, l, rr = margins or (0, 0, 0, 0)
                r = fitz.Rect(l, t, pw - rr, ph - b)
            if r.width < 20 or r.height < 20:
                raise EditError(f"{i + 1} ページの切り取り範囲が小さすぎます")
            boxes[i] = r

        def fn(page, i):
            u = self._unrot(page, boxes[i])
            cb = page.cropbox            # 既にトリミングされていれば、その左上からの位置にする
            page.set_cropbox(fitz.Rect(cb.x0 + u.x0, cb.y0 + u.y0, cb.x0 + u.x1, cb.y0 + u.y1))

        return self._transform(idx, fn, f"{len(idx)} ページをトリミング")

    def _flat_copy(self, idx: list[int]) -> fitz.Document:
        """選んだページを、注釈を焼き込み・回転をなくした（見た目どおりの）複製にする。"""
        out = self.build(idx, with_toc=False)
        out.bake(annots=True, widgets=True)
        for page in out:
            if page.rotation:
                page.remove_rotation()
        return out

    def resize(self, indices: Sequence[int], size: tuple, orientation: str = "auto") -> list[int]:
        """ページの大きさを変える（中身は縦横比を保って拡大縮小）。注釈は焼き込まれる。"""
        idx = self._check(indices)
        src = self._flat_copy(idx)
        out = fitz.open()
        try:
            for k in range(len(idx)):
                sp = src[k]
                w, h = size
                land = sp.rect.width > sp.rect.height if orientation == "auto" else orientation == "landscape"
                if land != (w > h):
                    w, h = h, w
                page = out.new_page(width=w, height=h)
                page.show_pdf_page(page.rect, src, k, keep_proportion=True)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
            src.close()
        new_doc = fitz.open(stream=data, filetype="pdf")
        self.sources.append(Source(self.sources[self.pages[idx[0]].src].path, new_doc))
        s_i = len(self.sources) - 1
        new = list(self.pages)
        for k, i in enumerate(idx):
            new[i] = PageRef(s_i, k)
        self._apply(f"{len(idx)} ページの大きさを変更", new)
        return idx

    NUP_GRID = {2: (2, 1), 4: (2, 2), 6: (3, 2), 8: (4, 2), 9: (3, 3), 16: (4, 4)}

    def nup_document(self, n: int, size: tuple = (595.0, 842.0), orientation: str = "auto",
                     order: str = "lr", border: bool = False, gap: float = 8.0) -> "PdfDocument":
        """N アップ（1枚に n ページ）の新しい（未保存の）文書を作る。order: lr=左→右, tb=上→下, rl=右→左"""
        idx = list(range(self.page_count))
        src = self._flat_copy(idx)
        long_, short = self.NUP_GRID.get(n, (2, 1))
        pw0, ph0 = src[0].rect.width, src[0].rect.height
        cand = []
        for land in (False, True):          # 用紙の向き × 列と行の割り当てで、ページが一番大きく入るもの
            w, h = (max(size), min(size)) if land else (min(size), max(size))
            if orientation != "auto" and land != (orientation == "landscape"):
                continue
            for cols, rows in ((long_, short), (short, long_)):
                cw, ch = (w - gap * (cols + 1)) / cols, (h - gap * (rows + 1)) / rows
                cand.append((min(cw / pw0, ch / ph0), w, h, cols, rows))
        _sc, W, H, cols, rows = max(cand)
        out = fitz.open()
        try:
            per = cols * rows
            for start in range(0, len(idx), per):
                page = out.new_page(width=W, height=H)
                cw, ch = (W - gap * (cols + 1)) / cols, (H - gap * (rows + 1)) / rows
                for j in range(per):
                    k = start + j
                    if k >= len(idx):
                        break
                    if order == "tb":
                        c, r = j // rows, j % rows
                    else:
                        r, c = j // cols, j % cols
                        if order == "rl":
                            c = cols - 1 - c
                    cell = fitz.Rect(gap + c * (cw + gap), gap + r * (ch + gap),
                                     gap + c * (cw + gap) + cw, gap + r * (ch + gap) + ch)
                    sp = src[k].rect
                    sc = min(cell.width / sp.width, cell.height / sp.height)
                    tw, th = sp.width * sc, sp.height * sc
                    tgt = fitz.Rect(cell.x0 + (cell.width - tw) / 2, cell.y0 + (cell.height - th) / 2, 0, 0)
                    tgt.x1, tgt.y1 = tgt.x0 + tw, tgt.y0 + th
                    page.show_pdf_page(tgt, src, k)
                    if border:
                        page.draw_rect(tgt, color=(0.5, 0.5, 0.5), width=0.6)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
            src.close()
        d = PdfDocument()
        d.sources.append(Source(self.path or "nup.pdf", fitz.open(stream=data, filetype="pdf")))
        d.pages = [PageRef(0, i) for i in range(d.sources[0].doc.page_count)]
        d.path = None
        return d

    POSITIONS = {"tl": (0, 0), "tc": (1, 0), "tr": (2, 0), "bl": (0, 1), "bc": (1, 1), "br": (2, 1)}

    def add_page_numbers(self, indices: Sequence[int], template: str = "{n}", position: str = "bc",
                         start: int = 1, fontsize: float = 10.0, margin: float = 24.0,
                         color: tuple = (0, 0, 0)) -> list[int]:
        """ページ番号・ヘッダー / フッター。template の {n} {total} {date} {file} を置き換える。"""
        import datetime
        idx = self._check(indices)
        total = start + len(idx) - 1
        file = os.path.splitext(os.path.basename(self.path or "無題"))[0]
        date = datetime.date.today().strftime("%Y/%m/%d")
        texts = {i: template.replace("{n}", str(start + k)).replace("{total}", str(total))
                 .replace("{date}", date).replace("{file}", file) for k, i in enumerate(idx)}
        hx, vy = self.POSITIONS.get(position, (1, 1))

        def fn(page, i):
            text = texts[i]
            cjk = any(ord(c) > 0x2000 for c in text)
            font = fitz.Font("japan") if cjk else fitz.Font("helv")
            tw = font.text_length(text, fontsize)
            vr = page.rect
            x = (margin, (vr.width - tw) / 2, vr.width - margin - tw)[hx]
            y = margin + fontsize if vy == 0 else vr.height - margin
            pt = fitz.Point(x, y) * page.derotation_matrix
            page.insert_text(pt, text, fontsize=fontsize, fontname="japan" if cjk else "helv",
                             color=color, rotate=page.rotation)

        return self._transform(idx, fn, f"{len(idx)} ページに番号・文字を追加")

    def add_watermark(self, indices: Sequence[int], png: bytes, ratio: float, size: float = 0.6,
                      position: str = "center", behind: bool = False) -> list[int]:
        """透かし画像（透明 PNG）を貼る。size はページの幅（短い辺）に対する割合。"""
        idx = self._check(indices)

        def fn(page, i):
            vr = page.rect
            w = min(vr.width, vr.height) * size
            h = w / ratio
            if h > vr.height * 0.95:
                h = vr.height * 0.95
                w = h * ratio
            cx = vr.width / 2
            cy = {"top": h / 2 + 30, "bottom": vr.height - h / 2 - 30}.get(position, vr.height / 2)
            r = fitz.Rect(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            page.insert_image(self._unrot(page, r), stream=png, rotate=page.rotation, overlay=not behind)

        return self._transform(idx, fn, f"{len(idx)} ページに透かしを追加")

    # ------------------------------------------------------------ 第9段階: 文書情報・暗号化・取り出し
    def metadata(self) -> dict:
        """今の文書の情報（編集していれば編集後の値）。"""
        if self.meta is not None:
            return dict(self.meta)
        if not self.sources:
            return {}
        m = self.sources[0].doc.metadata or {}
        return {k: m.get(k, "") or "" for k in _META_KEYS}

    def set_metadata(self, values: dict) -> bool:
        cur = self.metadata()
        new = {k: str(values.get(k, cur.get(k, "")) or "") for k in _META_KEYS}
        return self._apply("文書の情報を変更", meta=tuple(sorted(new.items())))

    def source_encrypted(self) -> bool:
        """元のファイルがパスワードや制限付きだったか。"""
        return bool(self.sources) and bool(self.sources[0].encryption)

    def source_restrictions(self) -> list[str]:
        """元のファイルで禁止されていた操作（表示用）。"""
        if not self.source_encrypted():
            return []
        perm = self.sources[0].permissions
        names = [(fitz.PDF_PERM_PRINT, "印刷"), (fitz.PDF_PERM_COPY, "文字のコピー"),
                 (fitz.PDF_PERM_MODIFY, "変更"), (fitz.PDF_PERM_ANNOTATE, "注釈"),
                 (fitz.PDF_PERM_FORM, "フォーム入力")]
        return [n for bit, n in names if perm is not None and not perm & bit]

    def _save_opts(self, encryption: dict | None = _KEEP) -> dict:
        enc = self.encryption if encryption is _KEEP else encryption
        opts = {"garbage": 1, "deflate": True}
        if enc:
            perms = int(enc.get("permissions", -1))
            import secrets
            opts.update(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=enc.get("user_pw") or "",
                        owner_pw=enc.get("owner_pw") or secrets.token_hex(16), permissions=perms)
        return opts

    def save_copy_as(self, path: str, encryption: dict | None = None) -> None:
        """今の状態を別のファイルに書き出す（パスワード付き / 制限を外して など）。開いている文書は変えない。"""
        out = self.build()
        try:
            self._write(out, os.path.abspath(path), **self._save_opts(encryption))
        finally:
            out.close()

    def flatten(self, indices: Sequence[int]) -> list[int]:
        """選んだページの注釈・フォームをページに焼き込む（以後は編集できない普通の絵・文字になる）。"""
        idx = self._check(indices)
        out = self.build(idx, with_toc=False)
        try:
            out.bake(annots=True, widgets=True)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
        flat = fitz.open(stream=data, filetype="pdf")
        self.sources.append(Source(self.sources[self.pages[idx[0]].src].path, flat))
        src = len(self.sources) - 1
        new = list(self.pages)
        for k, i in enumerate(idx):
            new[i] = PageRef(src, k)
        self._apply(f"{len(idx)} ページをフラット化", new)
        return idx

    def attachments(self) -> list[dict]:
        """添付ファイルの一覧（文書に付いたものと、ページ上の添付ファイル注釈）。"""
        out, seen_src, seen_page = [], set(), set()
        for i, ref in enumerate(self.pages):
            if ref.src not in seen_src:
                seen_src.add(ref.src)
                d = self.sources[ref.src].doc
                try:
                    names = d.embfile_names()
                except Exception:
                    names = []
                for name in names:
                    try:
                        info = d.embfile_info(name)
                    except Exception:
                        info = {}
                    out.append({"kind": "doc", "src": ref.src, "name": name,
                                "filename": info.get("ufilename") or info.get("filename") or name,
                                "size": int(info.get("size") or info.get("length") or 0),
                                "desc": info.get("description") or "", "page": None})
            if (ref.src, ref.index) in seen_page:
                continue
            seen_page.add((ref.src, ref.index))
            page = self.sources[ref.src].doc[ref.index]
            for a in page.annots():
                if a.type[0] == fitz.PDF_ANNOT_FILE_ATTACHMENT:
                    info = a.file_info or {}
                    out.append({"kind": "annot", "src": ref.src, "name": info.get("filename") or "添付",
                                "filename": info.get("filename") or "attachment",
                                "size": int(info.get("size") or info.get("length") or 0),
                                "desc": info.get("description") or "", "page": i,
                                "index": ref.index, "xref": a.xref})
        return out

    def attachment_data(self, item: dict) -> bytes:
        d = self.sources[item["src"]].doc
        if item["kind"] == "doc":
            return d.embfile_get(item["name"])
        page = d[item["index"]]
        for a in page.annots():
            if a.xref == item["xref"]:
                return a.get_file()
        raise EditError("添付ファイルが見つかりません")

    def export_page_images(self, indices: Sequence[int], folder: str, pattern: str, fmt: str = "png",
                           dpi: int = 150, quality: int = 90, progress=None) -> list[str]:
        """ページを画像ファイルに書き出す。pattern の {名前} はファイル名、{ページ} はページ番号に置き換え。"""
        base = os.path.splitext(os.path.basename(self.path or "無題.pdf"))[0]
        width = len(str(self.page_count))
        out = []
        for k, i in enumerate(indices):
            if progress is not None and progress(k, len(indices)) is False:
                break
            name = pattern.replace("{名前}", base).replace("{ページ}", str(i + 1).zfill(width))
            name = "".join("_" if c in '\\/:*?"<>|' else c for c in name) or f"page{i + 1}"
            path = os.path.join(folder, name + (".jpg" if fmt == "jpg" else ".png"))
            pix = self.render(i, dpi / 72)
            if fmt == "jpg":
                pix.save(path, jpg_quality=int(quality))
            else:
                pix.save(path)
            out.append(path)
        return out

    def extract_embedded_images(self, indices: Sequence[int], folder: str, min_px: int = 32) -> list[str]:
        """ページに埋め込まれている画像を、元の形式のまま取り出す（同じ画像は1回だけ）。"""
        base = os.path.splitext(os.path.basename(self.path or "無題.pdf"))[0]
        seen, out = set(), []
        for i in indices:
            ref = self.pages[i]
            d = self.sources[ref.src].doc
            try:
                images = d[ref.index].get_images(full=True)
            except Exception:
                continue
            for k, img in enumerate(images):
                xref = img[0]
                if (ref.src, xref) in seen:
                    continue
                seen.add((ref.src, xref))
                try:
                    info = d.extract_image(xref)
                except Exception:
                    continue
                if not info or min(info.get("width", 0), info.get("height", 0)) < min_px:
                    continue
                ext = info.get("ext") or "png"
                path = os.path.join(folder, f"{base}_p{i + 1}_{k + 1}.{ext}")
                with open(path, "wb") as f:
                    f.write(info["image"])
                out.append(path)
        return out

    def grayscale(self, indices: Sequence[int]) -> list[int]:
        """選択ページを白黒（グレースケール）にする。文字は文字のまま残る（検索・選択できる）。"""
        idx = self._check(indices)
        out = self.build(idx, with_toc=False)
        try:
            out.recolor(1)
            data = out.tobytes(garbage=1, deflate=True)
        finally:
            out.close()
        gray = fitz.open(stream=data, filetype="pdf")
        base = self.sources[self.pages[idx[0]].src].path
        self.sources.append(Source(base, gray))
        src = len(self.sources) - 1
        new = list(self.pages)
        for k, i in enumerate(idx):
            new[i] = PageRef(src, k)
        self._apply(f"{len(idx)} ページを白黒に", new)
        return idx

    def ocr(self, indices: Sequence[int], language: str = "jpn+eng", skip_text: bool = True,
            dpi: int = 300, progress=None) -> list[int]:
        """スキャンしたページを文字認識し、見えない文字を重ねる（見た目はそのまま・検索やコピーができる）。
        skip_text=True なら、すでに文字があるページは飛ばす。progress(完了数, 全体) が False を返すと中止（何も変更しない）。
        """
        from . import ocr as O
        if not O.tessdata_dir():
            raise EditError("文字認識用のデータ（tessdata）が見つかりません。README の「文字認識」を参照してください")
        idx = self._check(indices)
        todo = [i for i in idx if not (skip_text and self._has_text(i))]
        if not todo:
            raise EditError("文字認識が必要なページがありません（すべてすでに文字があります）")
        state = {"n": 0}

        def fn(page, i):
            if progress and progress(state["n"], len(todo)) is False:
                raise EditError("文字認識を中止しました")
            O.ocr_page(page, language, dpi)
            state["n"] += 1

        self._transform(todo, fn, f"{len(todo)} ページを文字認識")
        if progress:
            progress(len(todo), len(todo))
        return todo

    def _has_text(self, i: int) -> bool:
        ref = self.pages[i]
        return len(self.sources[ref.src].doc[ref.index].get_text("text").strip()) >= 10

    # ------------------------------------------------------------ しおり
    def outline_entries(self) -> list[tuple]:
        """しおり: [(レベル, タイトル, ソース番号, ソース内ページ, 移動先y or None)]"""
        if self.toc is not None:
            return list(self.toc)
        if not self.sources:
            return []
        return [(lvl, title, 0, pno, to) for lvl, title, pno, to in _source_toc(self.sources[0].doc)]

    def set_outline(self, entries: Sequence[tuple], desc: str = "しおりを編集") -> bool:
        clean, prev = [], 0
        for lvl, title, src, pno, to in entries:   # レベルの飛びを直す
            lvl = max(1, min(int(lvl), prev + 1))
            clean.append((lvl, str(title), int(src), int(pno), to))
            prev = lvl
        return self._apply(desc, toc=tuple(clean))

    # ------------------------------------------------------------ フォーム
    def form_fields(self) -> list[dict]:
        """入力欄の一覧（表示中の並びで最初に出てくるページのもの）。"""
        out, seen = [], set()
        types = {fitz.PDF_WIDGET_TYPE_TEXT: "text", fitz.PDF_WIDGET_TYPE_CHECKBOX: "checkbox",
                 fitz.PDF_WIDGET_TYPE_RADIOBUTTON: "radio", fitz.PDF_WIDGET_TYPE_COMBOBOX: "combo",
                 fitz.PDF_WIDGET_TYPE_LISTBOX: "list"}
        for i, ref in enumerate(self.pages):
            if (ref.src, ref.index) in seen:
                continue
            seen.add((ref.src, ref.index))
            page = self.sources[ref.src].doc[ref.index]
            try:
                widgets = list(page.widgets())
            except Exception:
                continue
            for w in widgets:
                kind = types.get(w.field_type)
                if kind is None:
                    continue
                key = (ref.src, ref.index, w.xref)
                value = w.field_value
                if kind in ("checkbox", "radio"):
                    value = value not in (False, "Off", "", None)
                out.append({"page": i, "key": key, "name": w.field_name or "", "label": w.field_label or "",
                            "type": kind, "value": value, "choices": list(w.choice_values or []),
                            "rect": fitz.Rect(w.rect) * page.rotation_matrix,
                            "readonly": bool(w.field_flags & 1)})
        return out

    def set_form_value(self, key: tuple, value, name: str = "") -> bool:
        if key not in self._form_orig:
            self._form_orig[key] = self._read_widget(key)
        forms = dict(self.forms)
        if value == self._form_orig[key]:
            forms.pop(key, None)       # 元の値に戻したら「変更なし」
        else:
            forms[key] = value
        return self._apply(f"入力: {name}" if name else "フォーム入力", forms=forms)

    def _widget(self, key):
        src, pno, xref = key
        page = self.sources[src].doc[pno]
        for w in page.widgets():
            if w.xref == xref:
                return page, w
        return page, None

    def _read_widget(self, key):
        _page, w = self._widget(key)
        if w is None:
            return None
        v = w.field_value
        if w.field_type in (fitz.PDF_WIDGET_TYPE_CHECKBOX, fitz.PDF_WIDGET_TYPE_RADIOBUTTON):
            return v not in (False, "Off", "", None)
        return v

    def _sync_forms(self, new: dict) -> None:
        """フォームの値をメモリ上のソースPDFに反映する（描画・保存にそのまま使われる）。"""
        for key in set(self.forms) | set(new):
            value = new.get(key, self._form_orig.get(key))
            if self.forms.get(key, self._form_orig.get(key)) == value:
                continue
            page, w = self._widget(key)
            if w is None:
                continue
            w.field_value = value
            w.update()
            self._page_ver[(key[0], key[1])] = self._page_ver.get((key[0], key[1]), 0) + 1
            del page
        self.forms = new

    # ------------------------------------------------------------ 注釈
    def _bump(self, src: int, index: int) -> None:
        self._page_ver[(src, index)] = self._page_ver.get((src, index), 0) + 1

    @staticmethod
    def _parse_key(key: str) -> tuple[int, int, int]:
        src, index, xref = key[1:].split(":")
        return int(src), int(index), int(xref)

    def _sync_annots(self, new: dict) -> None:
        """注釈の状態をメモリ上のソースPDFに反映する（描画・保存にそのまま使われる）。"""
        for key in sorted(set(self.annots) | set(new)):
            old_v, new_v = self.annots.get(key), new.get(key)
            if old_v == new_v:
                continue
            if key.startswith("n"):
                spec = old_v or new_v
                page = self.sources[spec.src].doc[spec.index]
                if old_v is not None and key in self._key_xref:
                    a = A.find(page, self._key_xref.pop(key))
                    if a is not None:
                        page.delete_annot(a)
                    lab = self._aux_xref.pop(key, None)
                    if lab is not None:
                        a = A.find(page, lab)
                        if a is not None:
                            page.delete_annot(a)
                if new_v is not None:
                    page = self.sources[new_v.src].doc[new_v.index]
                    self._key_xref[key] = A.create(page, new_v)
                    if new_v.kind in A.MEASURE_KINDS:
                        self._aux_xref[key] = A.create_label(page, new_v)
                self._bump(spec.src, spec.index)
                if new_v is not None:
                    self._bump(new_v.src, new_v.index)
            else:
                src, index, xref = self._parse_key(key)
                page = self.sources[src].doc[index]
                a = A.find(page, xref)
                if a is not None:
                    A.apply_props(a, dict(new_v if new_v is not None else self._annot_orig[key]))
                self._bump(src, index)
        self.annots = new

    def _key_for(self, src: int, index: int, xref: int) -> str:
        for key, x in self._key_xref.items():
            if x == xref:
                spec = self.annots.get(key)
                if spec is not None and spec.src == src and spec.index == index:
                    return key
        return f"x{src}:{index}:{xref}"

    def page_annots(self, i: int) -> list[dict]:
        """表示中の i ページにある注釈（削除したものは除く）。rect は表示と同じ座標系。"""
        ref = self.pages[i]
        page = self.sources[ref.src].doc[ref.index]
        m = page.rotation_matrix
        out = []
        labels = {x for k, x in self._aux_xref.items()          # 距離・面積の札は、線の注釈の一部として扱う
                  if self.annots.get(k) is not None and (self.annots[k].src, self.annots[k].index) == (ref.src, ref.index)}
        for a in page.annots():
            if a.type[0] in A.SKIP_TYPES or a.xref in labels:
                continue
            key = self._key_for(ref.src, ref.index, a.xref)
            if key.startswith("x"):
                v = self.annots.get(key)
                if v is not None and dict(v).get("hidden"):
                    continue
            kind, label = A.describe(a)
            spec = self.annots.get(key) if key.startswith("n") else None
            if spec is not None:            # 追加したものは作ったときの種類（矢印など）で
                kind, label = spec.kind, A.KIND_LABELS.get(spec.kind, label)
            info = a.info or {}
            colors = a.colors or {}
            points, le = None, None
            if kind in A.MEASURE_KINDS and spec is not None:     # 距離・面積: すべての点
                points = tuple(tuple(fitz.Point(q) * m) for q in spec.points)
            elif kind in ("line", "arrow"):   # 線の両端（表示と同じ座標系）と端の形
                v = list(spec.points) if spec is not None else (a.vertices or [])[:2]
                if len(v) == 2:
                    points = tuple(tuple(fitz.Point(q) * m) for q in v)
                le = (spec.le_start, spec.le_end) if spec is not None else tuple(a.line_ends or (0, 0))
            box, pad = self._annot_box(page, a, kind, spec, m)
            out.append({
                "key": key, "page": i, "kind": kind, "label": label,
                "rect": fitz.Rect(a.rect) * m, "content": info.get("content", ""),
                "author": info.get("title", ""), "color": tuple(colors.get("stroke") or colors.get("fill") or ()),
                "movable": key.startswith("n") or kind in A.MOVABLE or kind == "line",
                "editable": kind != "other", "points": points, "le": le,
                "angle": spec.angle if spec is not None else 0.0,
                "rotatable": spec is not None and kind in A.ROTATABLE,
                # 回した注釈の、回す前の枠の四隅（表示と同じ座標系。左上・右上・左下・右下）
                "corners": (tuple(tuple(fitz.Point(q) * m) for q in spec.corners())
                            if spec is not None and spec.angle % 360 and kind in A.ANGLE_KINDS else None),
                "dash": spec.dash if spec is not None and kind in A.STYLED_KINDS else None,
                "head": spec.head if spec is not None and kind in ("line", "arrow") else None,
                "width": float((a.border or {}).get("width") or 0),
                "opacity": float(a.opacity if a.opacity is not None and a.opacity >= 0 else 1),
                # 選択枠（Illustrator のように線の中心＝図形そのものの範囲）と、
                # 大きさを変えるときに枠 → 注釈の位置へ直す差（左・上・右・下。どちらも表示と同じ座標系）
                "box": box, "pad": pad,
            })
        return out

    @staticmethod
    def _annot_box(page, a, kind: str, spec, m) -> tuple:
        """注釈の選択枠（線の太さを含まない図形の範囲）と、spec.rect（なければ注釈の Rect）との差。"""
        rect = fitz.Rect(a.rect) * m
        base = fitz.Rect(spec.rect) * m if spec is not None else rect
        if spec is not None and spec.angle % 360 and kind in A.ANGLE_KINDS:     # 回したもの: 回す前の枠の四隅の外枠
            pts = [fitz.Point(q) * m for q in spec.corners()]
            box = fitz.Rect(min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))
            return box, (0.0, 0.0, 0.0, 0.0)
        t = a.type[0]
        if kind == "ink" or t == fitz.PDF_ANNOT_INK:          # ペン: 点の範囲
            if spec is not None:
                box = fitz.Rect(spec.rect) * m
            else:
                pts = [fitz.Point(q) * m for st in (a.vertices or []) for q in (st if st and isinstance(st[0], (tuple, list)) else [st])]
                box = (fitz.Rect(min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))
                       if pts else rect)
        elif t in (fitz.PDF_ANNOT_SQUARE, fitz.PDF_ANNOT_CIRCLE):    # 四角・円: Rect から線の太さの半分（/RD）内側
            rd = None
            try:
                v = page.parent.xref_get_key(a.xref, "RD")
                if v[0] == "array":
                    rd = [float(x) for x in v[1].strip("[]").split()]
            except Exception:
                rd = None
            if not rd or len(rd) != 4:
                w = float((a.border or {}).get("width") or 0) / 2
                rd = [w, w, w, w]
            r0 = fitz.Rect(a.rect)        # RD は回転前の PDF の向き（左・上・右・下）
            box = fitz.Rect(r0.x0 + rd[0], r0.y0 + rd[1], r0.x1 - rd[2], r0.y1 - rd[3])
            box = (box if box.is_valid and not box.is_empty else r0) * m
        else:
            box = rect
        return box, (base.x0 - box.x0, base.y0 - box.y0, base.x1 - box.x1, base.y1 - box.y1)

    def all_annots(self) -> list[dict]:
        out, seen = [], set()
        for i, ref in enumerate(self.pages):
            if (ref.src, ref.index) in seen:
                continue
            seen.add((ref.src, ref.index))
            out.extend(self.page_annots(i))
        return out

    def add_annot(self, spec: "A.AnnotSpec") -> str:
        self._annot_seq += 1
        key = f"n{self._annot_seq}"
        annots = dict(self.annots)
        annots[key] = spec
        self._apply(f"{A.KIND_LABELS.get(spec.kind, '注釈')}を追加", annots=annots)
        return key

    def duplicate_annot(self, key: str, move: tuple = (0.0, 0.0)) -> str | None:
        """このアプリで追加した注釈を複製する（move は回転前のページ座標での移動量）。元からある注釈は None。"""
        spec = self.annots.get(key) if key.startswith("n") else None
        if spec is None:
            return None
        self._annot_seq += 1
        new_key = f"n{self._annot_seq}"
        annots = dict(self.annots)
        annots[new_key] = spec.moved(*move)
        self._apply(f"{A.KIND_LABELS.get(spec.kind, '注釈')}を複製", annots=annots)
        return new_key

    def rotate_annot(self, key: str, degrees: float, pivot: tuple | None = None) -> bool:
        """このアプリで追加した注釈を degrees 度（時計回り）回す。pivot は回転前のページ座標（省略で注釈の中心）。
        回せない注釈（元からあるもの・文字など）は False。"""
        spec = self.annots.get(key) if key.startswith("n") else None
        if spec is None or spec.kind not in A.ROTATABLE or abs(degrees) < 1e-9:
            return False
        annots = dict(self.annots)
        annots[key] = spec.rotated(degrees, pivot)
        return self._apply(f"{A.KIND_LABELS.get(spec.kind, '注釈')}を回転", annots=annots)

    def paste_annots(self, specs: Sequence["A.AnnotSpec"], i: int, move: tuple = (0.0, 0.0)) -> list[str]:
        """コピーした注釈を i ページに貼る。座標はそのまま（同じ位置）。move は回転前のページ座標でのずらし量。
        別の文書から来た注釈でもよい（置き先のページに付け替える）。作った注釈のキーを返す。"""
        if not specs or not 0 <= i < len(self.pages):
            return []
        ref = self.pages[i]
        annots, keys = dict(self.annots), []
        for s in specs:
            self._annot_seq += 1
            key = f"n{self._annot_seq}"
            from dataclasses import replace as _r
            annots[key] = _r(s, src=ref.src, index=ref.index).moved(*move)
            keys.append(key)
        label = A.KIND_LABELS.get(specs[0].kind, "注釈") if len(specs) == 1 else "注釈"
        self._apply(f"{label}を貼り付け", annots=annots)
        return keys

    def measure_specs(self, kind: str | None = None) -> list:
        """追加した距離・面積の注釈 [(キー, AnnotSpec)]（kind を決めればその種類だけ）。"""
        return [(k, v) for k, v in self.annots.items()
                if k.startswith("n") and v is not None and v.kind in A.MEASURE_KINDS
                and (kind is None or v.kind == kind)]

    def delete_measure_annots(self) -> int:
        """距離・面積の注釈をすべて削除する（元に戻せる）。消した数を返す。"""
        keys = [k for k, _v in self.measure_specs()]
        if not keys:
            return 0
        annots = {k: v for k, v in self.annots.items() if k not in keys}
        self._apply("計測の結果を消す", annots=annots)
        return len(keys)

    def _orig_props(self, key: str) -> tuple:
        if key not in self._annot_orig:
            src, index, xref = self._parse_key(key)
            page = self.sources[src].doc[index]   # 注釈を使う間はページを保持しておく（解放されると落ちる）
            a = A.find(page, xref)
            self._annot_orig[key] = A.read_props(a) if a is not None else ()
            del a, page
        return self._annot_orig[key]

    def resize_rotated(self, key: str, fixed: tuple, moved: tuple, desc: str = "注釈の大きさを変更") -> bool:
        """回した注釈の大きさを、回す前の枠の向きのまま変える（fixed = 動かさない角、moved = つかんだ角。回転前のページ座標）。"""
        spec = self.annots.get(key) if key.startswith("n") else None
        if spec is None or spec.kind not in A.ANGLE_KINDS:
            return False
        annots = dict(self.annots)
        annots[key] = spec.resized_rotated(fixed, moved)
        return self._apply(desc, annots=annots)

    def update_annot(self, key: str, *, move: tuple | None = None, color=None, fill=_KEEP,
                     width=None, opacity=None, text=None, points=None, le=None, rect=None,
                     dash=None, head=None, desc: str = "注釈を変更") -> bool:
        """注釈を変更する。move は回転前のページ座標での移動量 (dx, dy)。"""
        annots = dict(self.annots)
        if key.startswith("n"):
            spec = annots[key]
            if move:
                spec = spec.moved(*move)
            if rect is not None:
                spec = spec.resized(tuple(rect))
            changes = {}
            if color is not None:
                changes["color"] = tuple(color)
            if fill is not _KEEP:
                changes["fill"] = tuple(fill) if fill else None
            if width is not None:
                changes["width"] = float(width)
            if opacity is not None:
                changes["opacity"] = float(opacity)
            if text is not None:
                changes["text"] = text
            if points is not None:      # 線の両端を付け替え
                p = tuple(tuple(q) for q in points)
                xs, ys = zip(*p)
                changes["points"] = p
                changes["rect"] = (min(xs), min(ys), max(xs), max(ys))
            if le is not None:
                changes["le_start"], changes["le_end"] = int(le[0]), int(le[1])
            if dash is not None and spec.kind in A.STYLED_KINDS:
                changes["dash"] = int(dash)
            if head is not None and spec.kind in ("line", "arrow"):
                changes["head"] = max(0.2, float(head))
            from dataclasses import replace as _r
            annots[key] = _r(spec, **changes)
        else:
            props = dict(annots.get(key) or self._orig_props(key))
            if move and props.get("rect"):
                x0, y0, x1, y1 = props["rect"]
                props["rect"] = (x0 + move[0], y0 + move[1], x1 + move[0], y1 + move[1])
            if rect is not None and props.get("rect"):
                props["rect"] = tuple(rect)
            if move and props.get("points"):
                props["points"] = tuple((x + move[0], y + move[1]) for x, y in props["points"])
            if points is not None:
                props["points"] = tuple(tuple(q) for q in points)
            if le is not None:
                props["le"] = (int(le[0]), int(le[1]))
            if color is not None:
                props["stroke"] = tuple(color)
            if fill is not _KEEP:
                props["fill"] = tuple(fill) if fill else None
            if width is not None:
                props["width"] = float(width)
            if opacity is not None:
                props["opacity"] = float(opacity)
            if text is not None:
                props["content"] = text
            annots[key] = tuple(sorted(props.items()))
        return self._apply(desc, annots=annots)

    TEXT_FIELDS = ("text", "font", "fontsize", "align", "valign", "halo", "text_bg", "fill", "color", "width",
                   "rect", "opacity")

    def text_spec(self, key: str):
        """テキストボックスの設定（AnnotSpec）。このアプリで書いたものなら、ファイルにあったものも返す。"""
        if key.startswith("n"):
            spec = self.annots.get(key)
            return spec if spec is not None and spec.kind == "freetext" else None
        src, index, xref = self._parse_key(key)
        page = self.sources[src].doc[index]         # 注釈はページが生きている間だけ使える
        a = A.find(page, xref)
        if a is None or A.TYPE_KIND.get(a.type[0]) != "freetext":
            return None
        spec = A.text_spec(self.sources[src].doc, a)
        from dataclasses import replace as _r
        return _r(spec, src=src, index=index) if spec is not None else None

    def edit_text(self, key: str, desc: str = "テキストボックスを変更", **changes) -> str | None:
        """テキストボックスの文字・フォント・色・位置などを変える（changes は AnnotSpec の項目名）。
        ファイルにあった（このアプリで書いた）ものは、このアプリの注釈に置き換えて変える。変えた後のキーを返す。"""
        spec = self.text_spec(key)
        if spec is None:
            return None
        from dataclasses import replace as _r
        changes = {k: v for k, v in changes.items() if k in self.TEXT_FIELDS}
        for k in ("halo", "text_bg", "fill", "color"):
            if changes.get(k) is not None:
                changes[k] = tuple(float(c) for c in changes[k])
        if "rect" in changes:
            changes["rect"] = tuple(float(v) for v in changes["rect"])
        new = _r(spec, **changes)
        if new == spec:
            return key
        annots = dict(self.annots)
        if key.startswith("x"):              # 元の注釈は隠して（保存で取り除く）、同じものをこのアプリの注釈として作る
            props = dict(annots.get(key) or self._orig_props(key))
            props["hidden"] = True
            annots[key] = tuple(sorted(props.items()))
            self._annot_seq += 1
            key = f"n{self._annot_seq}"
        annots[key] = new
        self._apply(desc, annots=annots)
        return key

    def delete_annot(self, key: str) -> bool:
        annots = dict(self.annots)
        if key.startswith("n"):
            annots.pop(key, None)
        else:     # 元からある注釈は非表示にしておき、保存時に取り除く（元に戻せるように）
            props = dict(annots.get(key) or self._orig_props(key))
            props["hidden"] = True
            annots[key] = tuple(sorted(props.items()))
        return self._apply("注釈を削除", annots=annots)

    def to_unrotated(self, i: int, x: float, y: float) -> tuple[float, float]:
        """表示と同じ座標系（page.rect）→ 回転前のページ座標。"""
        ref = self.pages[i]
        p = fitz.Point(x, y) * self.sources[ref.src].doc[ref.index].derotation_matrix
        return p.x, p.y

    def annot_spec(self, key: str):
        v = self.annots.get(key)
        return v if key.startswith("n") else None

    # ------------------------------------------------------------ 保存
    def build(self, indices: Sequence[int] | None = None, with_toc: bool = True) -> fitz.Document:
        """現在の編集状態（または指定ページのみ）から新しい PDF を組み立てる。"""
        refs = list(self.pages) if indices is None else [self.pages[i] for i in indices]
        out = fitz.open()
        i = 0
        while i < len(refs):  # 同じソースの連続ページはまとめて挿入（高速化）
            j = i
            while (j + 1 < len(refs) and refs[j + 1].src == refs[i].src
                   and refs[j + 1].index == refs[j].index + 1):
                j += 1
            out.insert_pdf(self.sources[refs[i].src].doc,
                           from_page=refs[i].index, to_page=refs[j].index)
            i = j + 1
        for k, ref in enumerate(refs):
            if ref.rot:
                page = out[k]
                page.set_rotation((page.rotation + ref.rot) % 360)
        self._drop_deleted_annots(refs, out)
        A.fix_stamp_appearances(out)      # 以前の版で押したスタンプも、ほかのビューアで見えるように
        self._write_links(refs, out)
        if self.sources:
            meta = self.metadata()
            meta = {k: v for k, v in meta.items() if v}
            try:
                out.set_metadata(meta)
            except Exception:
                pass
            if with_toc:
                self._copy_toc(refs, out)
        self._copy_page_labels(refs, out)
        self._write_tags(refs, out)
        return out

    def _copy_page_labels(self, refs: list[PageRef], out: fitz.Document) -> None:
        """ページラベル（i, ii, A-1 など）を、並べ替え・削除後のページに付け直す。

        ページのコピーではラベルが引き継がれないため。ページごとに元の規則から番号を求め、
        続き番号になっている所はまとめて1つの規則にする。
        """
        rules_by_src: dict[int, list] = {}

        def rule_for(src: int, index: int):
            if src not in rules_by_src:
                try:
                    rules_by_src[src] = sorted(self.sources[src].doc.get_page_labels(),
                                               key=lambda r: r.get("startpage", 0))
                except Exception:
                    rules_by_src[src] = []
            best = None
            for r in rules_by_src[src]:
                if r.get("startpage", 0) <= index:
                    best = r
            if best is None:
                return None
            return (best.get("prefix", ""), best.get("style", ""),
                    best.get("firstpagenum", 1) + index - best.get("startpage", 0))

        per_page = [rule_for(r.src, r.index) for r in refs]
        if not any(per_page):
            return
        rules, prev = [], None
        for k, lab in enumerate(per_page):
            lab = lab or ("", "", 1)
            cont = prev is not None and lab[:2] == prev[:2] and lab[2] == prev[2] + 1
            if not cont:
                rules.append({"startpage": k, "prefix": lab[0], "style": lab[1], "firstpagenum": max(1, lab[2])})
            prev = lab
        try:
            out.set_page_labels(rules)
        except Exception:
            pass

    def _drop_deleted_annots(self, refs: list[PageRef], out: fitz.Document) -> None:
        """削除した（非表示にしておいた）元からある注釈を、書き出すファイルから取り除く。"""
        deleted: dict[tuple[int, int], list] = {}
        for key, v in self.annots.items():
            if key.startswith("x") and dict(v).get("hidden"):
                src, index, _x = self._parse_key(key)
                deleted.setdefault((src, index), []).append(fitz.Rect(dict(v).get("rect") or (0, 0, 0, 0)))
        if not deleted:
            return
        for k, ref in enumerate(refs):
            rects = deleted.get((ref.src, ref.index))
            if not rects:
                continue
            page = out[k]
            doomed = [a.xref for a in page.annots()
                      if a.flags & fitz.PDF_ANNOT_IS_HIDDEN
                      and any(abs(a.rect.x0 - r.x0) < 3 and abs(a.rect.y0 - r.y0) < 3 for r in rects)]
            for xref in doomed:
                a = A.find(page, xref)
                if a is not None:
                    page.delete_annot(a)

    def _copy_toc(self, refs: list[PageRef], out: fitz.Document) -> None:
        """しおりを、ページ移動後の位置に付け替えて書き込む。"""
        entries = self.outline_entries()
        if not entries:
            return
        first: dict[tuple[int, int], int] = {}
        for k, r in enumerate(refs):
            first.setdefault((r.src, r.index), k)
        new_toc, prev = [], 0
        for lvl, title, src, pno, to in entries:
            if (src, pno) not in first:
                continue  # 削除されたページへのしおりは捨てる
            lvl = min(lvl, prev + 1)
            item = [lvl, title, first[(src, pno)] + 1]
            if to is not None:
                item.append({"kind": fitz.LINK_GOTO, "to": fitz.Point(0, to)})
            new_toc.append(item)
            prev = lvl
        try:
            out.set_toc(new_toc)
        except Exception:
            pass

    @staticmethod
    def _write(out: fitz.Document, path: str, **opts) -> None:
        """一時ファイルに書いてから置き換える（途中で失敗しても元ファイルは無事）。"""
        folder = os.path.dirname(path) or "."
        fd, tmp = tempfile.mkstemp(suffix=".pdf.tmp", dir=folder)
        os.close(fd)
        try:
            out.save(tmp, **(opts or {"garbage": 1, "deflate": True}))
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise

    def save(self, path: str, backup: bool = False) -> str | None:
        """保存する。backup=True かつ既存ファイルがあれば直前に <名前>.bak を作る。

        戻り値: 作成したバックアップのパス（なければ None）
        """
        path = os.path.abspath(path)
        out = self.build()
        bak = None
        try:
            if backup and os.path.exists(path):
                bak = path + ".bak"
                shutil.copy2(path, bak)
            self._write(out, path, **self._save_opts())
        finally:
            out.close()
        self.path = path
        self._saved_state = self._state()
        self._notify()
        return bak

    def save_compressed(self, path: str, dpi: int, quality: int) -> tuple[int, int]:
        """画像の解像度と画質を下げ、構造を最適化して別名保存する。

        戻り値: (元ファイルのバイト数 or 0, 保存後のバイト数)
        """
        out = self.build()
        try:
            out.rewrite_images(dpi_threshold=int(dpi * 1.2), dpi_target=dpi, quality=quality)
            self._write(out, os.path.abspath(path), garbage=4, deflate=True, use_objstms=1)
        finally:
            out.close()
        before = os.path.getsize(self.path) if self.path and os.path.exists(self.path) else 0
        return before, os.path.getsize(path)

    def save_copy(self, path: str) -> None:
        """今の状態をコピーとして書き出す（自動保存用。保存済み扱いにはしない）。"""
        out = self.build()
        try:
            self._write(out, os.path.abspath(path))
        finally:
            out.close()

    def extract(self, indices: Sequence[int], path: str) -> None:
        """指定ページだけを新しい PDF として保存する（編集状態は変えない）。"""
        idx = self._check(indices)
        out = self.build(idx)
        try:
            self._write(out, os.path.abspath(path))
        finally:
            out.close()
