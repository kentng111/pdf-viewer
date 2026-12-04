"""ページのタグを PDF の中に読み書きする（UI 非依存）。

置き場所はページの辞書の /PieceInfo /PDF1 /Private /Tags（PDF の仕様で「アプリ専用のデータ」を
入れてよいとされている場所）。中身はタグの JSON 配列（ASCII にエスケープした文字列）。
ほかのビューアはこの場所を読まないので、表示や印刷には影響しない。
"""
from __future__ import annotations

import json
import time

import fitz

PIECE = "PieceInfo/PDF1"
TAGS_KEY = PIECE + "/Private/Tags"
MAX_LEN = 40          # タグ1つの長さの上限


def clean(tags) -> tuple[str, ...]:
    """前後の空白を取り、空と重複を除いた（順番はそのまま）タプルにする。"""
    out: list[str] = []
    for t in tags or ():
        t = " ".join(str(t).split())[:MAX_LEN]
        if t and t not in out:
            out.append(t)
    return tuple(out)


def split_text(text: str) -> tuple[str, ...]:
    """入力欄の文字（カンマ・読点・改行区切り）をタグのタプルにする。"""
    for sep in ("、", "，", "\n", ";", "；"):
        text = text.replace(sep, ",")
    return clean(text.split(","))


def read(doc: fitz.Document, index: int) -> tuple[str, ...]:
    """ページ index に書かれたタグ（なければ空）。"""
    try:
        kind, value = doc.xref_get_key(doc[index].xref, TAGS_KEY)
    except Exception:
        return ()
    if kind != "string":
        return ()
    try:
        data = json.loads(value)
    except (ValueError, TypeError):
        return ()
    return clean(data) if isinstance(data, list) else ()


def write(doc: fitz.Document, index: int, tags) -> None:
    """ページ index にタグを書く（空なら消す）。"""
    xref = doc[index].xref
    tags = clean(tags)
    if not tags:
        try:
            if doc.xref_get_key(xref, "PieceInfo")[0] != "null":
                doc.xref_set_key(xref, PIECE, "null")
        except Exception:
            pass
        return
    doc.xref_set_key(xref, TAGS_KEY, fitz.get_pdf_str(json.dumps(list(tags), ensure_ascii=True)))
    stamp = time.strftime("D:%Y%m%d%H%M%S")
    doc.xref_set_key(xref, PIECE + "/LastModified", fitz.get_pdf_str(stamp))


# ---------------------------------------------------------------- 色タグ
# 色タグは "#RRGGBB"（大文字）のタグ。それ以外の文字のタグ（v0.24）は画面に出さないが、ファイルには残す。
DEFAULT_COLORS = ("#E53935", "#FB8C00", "#43A047", "#1E88E5", "#8E24AA")   # 赤・オレンジ・緑・青・紫


def is_color(tag: str) -> bool:
    if len(tag) != 7 or tag[0] != "#":
        return False
    try:
        int(tag[1:], 16)
    except ValueError:
        return False
    return True


def norm_color(value) -> str | None:
    """"#e53935" / QColor の name() などを "#E53935" にそろえる。色でなければ None。"""
    s = str(value or "").strip().upper()
    return s if is_color(s) else None


def colors_of(tags) -> tuple[str, ...]:
    return tuple(t for t in tags if is_color(t))
