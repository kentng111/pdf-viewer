"""プリンタードライバー自身の設定画面（Windows の「印刷設定」）を開き、その設定で印刷する。

Qt の QPrinter にはドライバーの設定（DEVMODE）を直接渡す方法がないため、
QPrinter を作る一瞬だけ「このユーザーの既定の設定」（PRINTER_INFO_9）を差し替え、すぐ元に戻す。
Qt はプリンターを選んだときに既定の設定を読み込み、自分の中に写しを持つ。
"""
from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import wintypes

# DEVMODEW の位置（バイト）
_OFF_SIZE, _OFF_EXTRA, _OFF_FIELDS = 68, 70, 72
_OFF = {"orientation": 76, "paper": 78, "copies": 86, "color": 92, "duplex": 94, "collate": 100}
_FLAG = {"orientation": 0x1, "paper": 0x2, "copies": 0x100, "color": 0x800, "duplex": 0x1000, "collate": 0x8000}

DM_OUT_BUFFER, DM_IN_PROMPT, DM_IN_BUFFER = 2, 4, 8
IDOK = 1
PRINTER_ACCESS_USE = 0x8

available = sys.platform == "win32"

if available:
    _w = ctypes.WinDLL("winspool.drv", use_last_error=True)
    _w.OpenPrinterW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    _w.OpenPrinterW.restype = wintypes.BOOL
    _w.ClosePrinter.argtypes = [wintypes.HANDLE]
    _w.DocumentPropertiesW.argtypes = [wintypes.HWND, wintypes.HANDLE, wintypes.LPCWSTR,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
    _w.DocumentPropertiesW.restype = ctypes.c_long
    _w.GetPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD)]
    _w.GetPrinterW.restype = wintypes.BOOL
    _w.SetPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    _w.SetPrinterW.restype = wintypes.BOOL


class _Printer:
    def __init__(self, name: str):
        self.name = name
        self.h = wintypes.HANDLE()
        if not _w.OpenPrinterW(name, ctypes.byref(self.h), None):
            raise OSError(ctypes.get_last_error(), f"プリンターを開けません: {name}")

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        _w.ClosePrinter(self.h)


def _size(dm: bytes) -> int:
    size, extra = struct.unpack_from("<HH", dm, _OFF_SIZE)
    return size + extra


def _properties(p: _Printer, hwnd: int, dm_in: bytes | None, mode: int) -> tuple[int, bytes | None]:
    n = _w.DocumentPropertiesW(None, p.h, p.name, None, None, 0)
    if n <= 0:
        raise OSError(ctypes.get_last_error(), "プリンターの設定を読めません")
    out = ctypes.create_string_buffer(n)
    buf_in = None
    if dm_in:
        buf_in = ctypes.create_string_buffer(dm_in, max(len(dm_in), n))
        mode |= DM_IN_BUFFER
    r = _w.DocumentPropertiesW(hwnd or None, p.h, p.name, out, buf_in, mode | DM_OUT_BUFFER)
    if r < 0:
        raise OSError(ctypes.get_last_error(), "プリンターの設定を読めません")
    dm = out.raw
    return r, dm[:_size(dm)]


def current(name: str, dm: bytes | None = None) -> bytes:
    """今の設定（dm があればそれをドライバーに確かめさせたもの）。"""
    with _Printer(name) as p:
        return _properties(p, 0, dm, 0)[1]


def edit(name: str, hwnd: int, dm: bytes | None = None) -> bytes | None:
    """ドライバーの設定画面を開く。OK なら新しい設定、キャンセルなら None。"""
    with _Printer(name) as p:
        r, out = _properties(p, hwnd, dm, DM_IN_PROMPT)
    return out if r == IDOK else None


def get_fields(dm: bytes) -> dict:
    """よく使う項目だけ読む（設定されていない項目は入らない）。"""
    fields = struct.unpack_from("<I", dm, _OFF_FIELDS)[0]
    return {k: struct.unpack_from("<h", dm, off)[0] for k, off in _OFF.items() if fields & _FLAG[k]}


def set_fields(dm: bytes, **values) -> bytes:
    b = bytearray(dm)
    fields = struct.unpack_from("<I", b, _OFF_FIELDS)[0]
    for k, v in values.items():
        if v is None:
            continue
        struct.pack_into("<h", b, _OFF[k], int(v))
        fields |= _FLAG[k]
    struct.pack_into("<I", b, _OFF_FIELDS, fields)
    return bytes(b)


def _user_default(p: _Printer) -> bytes | None:
    need = wintypes.DWORD()
    _w.GetPrinterW(p.h, 9, None, 0, ctypes.byref(need))
    if not need.value:
        return None
    buf = ctypes.create_string_buffer(need.value)
    if not _w.GetPrinterW(p.h, 9, buf, need, ctypes.byref(need)):
        return None
    ptr = ctypes.c_void_p.from_buffer(buf).value
    if not ptr:
        return None
    head = ctypes.string_at(ptr, 72)
    return ctypes.string_at(ptr, _size(head))


def _set_user_default(p: _Printer, dm: bytes | None) -> bool:
    keep = ctypes.create_string_buffer(dm, len(dm)) if dm else None
    info = ctypes.c_void_p(ctypes.addressof(keep) if keep is not None else None)   # PRINTER_INFO_9
    return bool(_w.SetPrinterW(p.h, 9, ctypes.byref(info), 0))


def with_settings(name: str, dm: bytes, make):
    """このプリンターの既定を一時的に dm にして make() を呼び、すぐ元に戻す。make() の戻り値を返す。"""
    with _Printer(name) as p:
        old = _user_default(p)
        if not _set_user_default(p, dm):
            raise OSError(ctypes.get_last_error(), "プリンターの設定を反映できません")
        try:
            return make()
        finally:
            _set_user_default(p, old)
