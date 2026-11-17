"""Windows の「プログラムから開く」への登録（HKEY_CURRENT_USER のみ、管理者権限不要）。

登録すると .pdf の右クリック →「プログラムから開く」に PDF1 が出る。
スタートメニュー・デスクトップへのショートカットもここで作る（タスクバーへのピン留めは Windows の仕様で
アプリからはできないため、スタートメニューの項目を右クリック →「タスクバーにピン留めする」）。
既定のアプリにするかどうかは Windows の仕様上、利用者が「設定 > 既定のアプリ」で選ぶ。
"""
from __future__ import annotations

import os
import subprocess
import sys

from . import APP_NAME

PROGID = "PdfViewer.Document"
_CLASSES = r"Software\Classes"


def app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def open_command() -> tuple[str, str]:
    """(登録するコマンド, アイコンの場所) を返す。exe 化前は pythonw + main.py。"""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        return f'"{exe}" "%1"', f'"{exe}",0'
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    main = os.path.join(app_dir(), "main.py")
    return f'"{pyw}" "{main}" "%1"', ""


def is_registered() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"{_CLASSES}\{PROGID}\shell\open\command") as k:
            value, _ = winreg.QueryValueEx(k, "")
        return value == open_command()[0]
    except OSError:
        return False


def register() -> None:
    import winreg
    cmd, ico = open_command()
    hk = winreg.HKEY_CURRENT_USER
    with winreg.CreateKey(hk, rf"{_CLASSES}\{PROGID}") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "PDF ドキュメント")
    with winreg.CreateKey(hk, rf"{_CLASSES}\{PROGID}\shell\open") as k:
        winreg.SetValueEx(k, "FriendlyAppName", 0, winreg.REG_SZ, APP_NAME)
    with winreg.CreateKey(hk, rf"{_CLASSES}\{PROGID}\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
    if ico:
        with winreg.CreateKey(hk, rf"{_CLASSES}\{PROGID}\DefaultIcon") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, ico)
    with winreg.CreateKey(hk, rf"{_CLASSES}\.pdf\OpenWithProgids") as k:
        winreg.SetValueEx(k, PROGID, 0, winreg.REG_NONE, b"")
    register_thumbnail()
    _notify()


# ==================================================================== エクスプローラーのサムネイル
# shellthumb\PdfThumb.cs（assets\PdfThumb.dll）を COM のサムネイル ハンドラーとして登録する。
# PDF を既定のアプリにしたとき、エクスプローラーの大きいアイコン表示で 1ページ目 + 右下にページ数を出す。
THUMB_CLSID = "{6B3A1F52-8D0C-4E7A-9C41-5A2E7D90B3C8}"
_THUMB_HANDLER = "{e357fccd-a995-4576-b01f-234630154e96}"      # IThumbnailProvider
_THUMB_ASSEMBLY = "PdfThumb, Version=1.0.0.0, Culture=neutral, PublicKeyToken=null"


def thumbnail_dll() -> str:
    """同梱の PdfThumb.dll の場所（なければ空）。"""
    base = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    cands = [os.path.join(base, "PdfThumb.dll")] if base else []
    cands += [os.path.join(app_dir(), "PdfThumb.dll"), os.path.join(app_dir(), "assets", "PdfThumb.dll")]
    return next((p for p in cands if os.path.isfile(p)), "")


def _thumb_command() -> tuple[str, str]:
    """サムネイルを作るときに DLL が呼ぶ (プログラム, 先頭の引数)。"""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    return sys.executable, f'"{os.path.join(app_dir(), "main.py")}"'


def thumbnail_registered() -> bool:
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            rf"{_CLASSES}\{PROGID}\ShellEx\{_THUMB_HANDLER}") as k:
            if winreg.QueryValueEx(k, "")[0] != THUMB_CLSID:
                return False
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{_CLASSES}\CLSID\{THUMB_CLSID}") as k:
            return winreg.QueryValueEx(k, "Exe")[0] == _thumb_command()[0]
    except OSError:
        return False


def register_thumbnail() -> bool:
    """サムネイル ハンドラーを登録する。DLL が見つからなければ何もしない（False）。"""
    dll = thumbnail_dll()
    if not dll:
        return False
    import winreg
    hk = winreg.HKEY_CURRENT_USER
    exe, args = _thumb_command()
    root = rf"{_CLASSES}\CLSID\{THUMB_CLSID}"
    codebase = "file:///" + dll.replace("\\", "/")
    with winreg.CreateKey(hk, root) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "PDF1 thumbnail provider")
        winreg.SetValueEx(k, "Exe", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(k, "Args", 0, winreg.REG_SZ, args)
    for sub in (r"\InprocServer32", rf"\InprocServer32\1.0.0.0"):
        with winreg.CreateKey(hk, root + sub) as k:
            if sub.endswith("32"):
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "mscoree.dll")
                winreg.SetValueEx(k, "ThreadingModel", 0, winreg.REG_SZ, "Both")
            winreg.SetValueEx(k, "Class", 0, winreg.REG_SZ, "PdfThumb.Provider")
            winreg.SetValueEx(k, "Assembly", 0, winreg.REG_SZ, _THUMB_ASSEMBLY)
            winreg.SetValueEx(k, "RuntimeVersion", 0, winreg.REG_SZ, "v4.0.30319")
            winreg.SetValueEx(k, "CodeBase", 0, winreg.REG_SZ, codebase)
    with winreg.CreateKey(hk, rf"{_CLASSES}\{PROGID}\ShellEx\{_THUMB_HANDLER}") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, THUMB_CLSID)
    return True


def unregister() -> None:
    import winreg
    hk = winreg.HKEY_CURRENT_USER
    _delete_tree(hk, rf"{_CLASSES}\CLSID\{THUMB_CLSID}")
    _delete_tree(hk, rf"{_CLASSES}\{PROGID}")
    try:
        with winreg.OpenKey(hk, rf"{_CLASSES}\.pdf\OpenWithProgids", 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, PROGID)
    except OSError:
        pass
    _notify()


def open_default_apps_settings() -> None:
    os.startfile("ms-settings:defaultapps")


def _delete_tree(root, path: str) -> None:
    import winreg
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _delete_tree(root, rf"{path}\{sub}")
        winreg.DeleteKey(root, path)
    except OSError:
        pass


def _notify() -> None:
    """エクスプローラーに関連付けの変更を知らせる。"""
    try:
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)
    except Exception:
        pass


# ==================================================================== ショートカット（スタートメニュー・デスクトップ）
def _shortcut_dirs() -> dict:
    return {
        "start": os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
        "desktop": os.path.join(os.environ.get("USERPROFILE", ""), "Desktop"),
    }


def shortcut_path(where: str = "start") -> str:
    return os.path.join(_shortcut_dirs()[where], f"{APP_NAME}.lnk")


def has_shortcut(where: str = "start") -> bool:
    return os.path.exists(shortcut_path(where))


def launch_target() -> tuple[str, str, str]:
    """(起動するプログラム, 引数, アイコン)。exe 化前は pythonw + main.py。"""
    if getattr(sys, "frozen", False):
        return sys.executable, "", sys.executable + ",0"
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.exists(pyw):
        pyw = sys.executable
    root = app_dir()
    return pyw, f'"{os.path.join(root, "main.py")}"', os.path.join(root, "assets", "app.ico")


def create_shortcut(where: str = "start") -> str:
    """ショートカット（.lnk）を作る。このユーザーのスタートメニュー / デスクトップだけ。"""
    target, args, icon = launch_target()
    path = shortcut_path(where)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    env = dict(os.environ, MK_LNK=path, MK_TARGET=target, MK_ARGS=args, MK_ICON=icon,
               MK_DIR=os.path.dirname(target) if getattr(sys, "frozen", False) else app_dir(),
               MK_DESC=f"{APP_NAME} - PDF ビューア・ページ編集")
    script = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:MK_LNK); "
              "$s.TargetPath = $env:MK_TARGET; $s.Arguments = $env:MK_ARGS; "
              "$s.IconLocation = $env:MK_ICON; $s.WorkingDirectory = $env:MK_DIR; "
              "$s.Description = $env:MK_DESC; $s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       env=env, capture_output=True, text=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0 or not os.path.exists(path):
        raise OSError((r.stderr or r.stdout or "ショートカットを作れませんでした").strip())
    return path


def remove_shortcut(where: str = "start") -> None:
    path = shortcut_path(where)
    if os.path.exists(path):
        os.remove(path)
