"""Windows の仮想デスクトップ: このアプリのウィンドウのうち、今見ているデスクトップにあるものを探す。

- このアプリのメインウィンドウには `mark_window(hwnd)` で目印（ウィンドウのプロパティ）を付ける
- `app_window_pids(current_only=True)` は、目印の付いたウィンドウの持ち主のプロセス番号を
  手前のウィンドウから順に返す（Windows 以外や調べられないときは None）
- 今のデスクトップにあるかは IVirtualDesktopManager.IsWindowOnCurrentVirtualDesktop で調べる
"""
from __future__ import annotations

import os
import sys

PROP = "PDF1.MainWindow"
_CLSID = "{AA509086-5CA9-4C25-8F95-589D3C07B48A}"   # VirtualDesktopManager
_IID = "{A5CD92FF-29BE-454C-8D04-D82879FB3F1B}"     # IVirtualDesktopManager
_manager = None


def _ok() -> bool:
    return sys.platform == "win32"


def mark_window(hwnd: int) -> bool:
    """このアプリのメインウィンドウだと分かるよう、目印を付ける。"""
    if not _ok() or not hwnd:
        return False
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    u32.SetPropW.argtypes = (wintypes.HWND, wintypes.LPCWSTR, wintypes.HANDLE)
    return bool(u32.SetPropW(hwnd, PROP, 1))


def _desktop_manager():
    """IVirtualDesktopManager の関数 IsWindowOnCurrentVirtualDesktop を返す（使えなければ None）。"""
    global _manager
    if _manager is not None:
        return _manager or None
    _manager = False
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                        ("d", ctypes.c_ubyte * 8)]

        ole = ctypes.windll.ole32
        ole.CoInitializeEx(None, 2)      # すでに初期化済みでも問題ない
        clsid, iid = GUID(), GUID()
        ole.CLSIDFromString(_CLSID, ctypes.byref(clsid))
        ole.CLSIDFromString(_IID, ctypes.byref(iid))
        ptr = ctypes.c_void_p()
        hr = ole.CoCreateInstance(ctypes.byref(clsid), None, 1 | 4, ctypes.byref(iid), ctypes.byref(ptr))
        if hr != 0 or not ptr.value:
            return None
        vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, wintypes.HWND, ctypes.POINTER(wintypes.BOOL))
        fn = proto(vtbl[3])
        this = ptr.value

        def on_current(hwnd: int) -> bool | None:
            res = wintypes.BOOL()
            if fn(this, hwnd, ctypes.byref(res)) != 0:
                return None
            return bool(res.value)

        _manager = on_current
        return on_current
    except Exception:
        return None


def is_on_current_desktop(hwnd: int) -> bool | None:
    """そのウィンドウが今見ているデスクトップにあれば True（調べられなければ None）。"""
    fn = _desktop_manager() if _ok() else None
    return fn(hwnd) if fn and hwnd else None


def app_window_pids(current_only: bool = True) -> list[int] | None:
    """目印の付いたウィンドウ（ほかのプロセス）の持ち主を、手前のものから順に返す。"""
    if not _ok():
        return None
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        u32.GetPropW.argtypes = (wintypes.HWND, wintypes.LPCWSTR)
        u32.GetPropW.restype = wintypes.HANDLE
        me = os.getpid()
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _lp):
            if u32.IsWindowVisible(hwnd) and u32.GetPropW(hwnd, PROP):
                pid = wintypes.DWORD()
                u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value and pid.value != me and pid.value not in found:
                    # 調べられないとき（None）は今のデスクトップにあるものとして扱う
                    if not current_only or is_on_current_desktop(hwnd) is not False:
                        found.append(pid.value)
            return True

        u32.EnumWindows(each, 0)
        return found
    except Exception:
        return None
