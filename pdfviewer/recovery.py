"""自動保存とクラッシュ時の復旧。

未保存の編集があるタブは、一定間隔で %APPDATA%\\pdf-viewer\\recovery に
コピーを書き出す。保存・閉じる（変更を破棄）・正常終了のときに消す。
次回起動時に残っていれば「復元しますか？」と聞く。
"""
from __future__ import annotations

import json
import os
import time

from .settings import settings_dir


def recovery_dir() -> str:
    return os.path.join(settings_dir(), "recovery")


def save(key: str, doc, title: str) -> None:
    d = recovery_dir()
    os.makedirs(d, exist_ok=True)
    pdf = os.path.join(d, key + ".pdf")
    doc.save_copy(pdf)
    meta = {"path": doc.path, "title": title, "time": int(time.time()), "pages": doc.page_count}
    with open(os.path.join(d, key + ".json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)


def remove(key: str) -> None:
    for ext in (".pdf", ".json"):
        try:
            os.remove(os.path.join(recovery_dir(), key + ext))
        except OSError:
            pass


def list_all() -> list[dict]:
    d = recovery_dir()
    out = []
    if not os.path.isdir(d):
        return out
    for name in os.listdir(d):
        if not name.endswith(".json"):
            continue
        key = name[:-5]
        pdf = os.path.join(d, key + ".pdf")
        try:
            with open(os.path.join(d, name), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        if os.path.exists(pdf):
            meta.update(key=key, file=pdf)
            out.append(meta)
    return sorted(out, key=lambda m: m.get("time", 0), reverse=True)
