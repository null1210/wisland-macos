# -*- coding: utf-8 -*-
"""跨平台通知解析工具函数（Windows Toast XML / FILETIME）。"""
from __future__ import annotations

import html
import re
import time

_FILETIME_EPOCH_DIFF = 116444736000000000
_TEXT_RE = re.compile(r"<text\b[^>]*>(.*?)</text>", re.S | re.I)


def filetime_to_epoch(ft) -> float:
    try:
        ft = int(ft)
    except (TypeError, ValueError):
        return time.time()
    if ft <= 0:
        return time.time()
    return (ft - _FILETIME_EPOCH_DIFF) / 1e7


def toast_texts(payload) -> list[str]:
    try:
        s = payload.decode("utf-8", "replace") if isinstance(payload, (bytes, bytearray)) else str(payload or "")
        out = []
        for m in _TEXT_RE.finditer(s):
            t = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
            if t:
                out.append(t[:500])
        return out
    except Exception:  # noqa: BLE001
        return []


def toast_first_text(payload) -> str:
    items = toast_texts(payload)
    return items[0][:40] if items else ""


def toast_body(payload) -> str:
    items = toast_texts(payload)
    body = []
    for text in items[1:]:
        if text not in body:
            body.append(text)
    return "\n".join(body)[:500]