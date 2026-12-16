# -*- coding: utf-8 -*-
"""macOS 屏幕背景捕获：只抓取自己窗口下方的桌面画面，天然排除自身。"""
from __future__ import annotations

import ctypes

from PySide6 import QtCore, QtGui

from wisland.platform.macos.permissions import screen_capture_trusted


def _cfdata_bytes(cfdata) -> bytes:
    for fn in ("tobytes", "bytes"):
        try:
            obj = getattr(cfdata, fn, None)
            if callable(obj):
                return obj()
        except Exception:  # noqa: BLE001
            pass
    try:
        return bytes(cfdata)
    except Exception:  # noqa: BLE001
        pass
    try:
        import Quartz
        ptr = Quartz.CFDataGetBytePtr(cfdata)
        n = int(Quartz.CFDataGetLength(cfdata))
        if ptr and n > 0:
            return ctypes.string_at(ptr, n)
    except Exception:  # noqa: BLE001
        pass
    return b""


def capture_below_window(r: QtCore.QRect, tw: int, th: int, window_number: int = 0) -> QtGui.QImage | None:
    """截取全局逻辑矩形 r 下方（本窗口之下）的画面，缩放到 tw×th。线程安全。"""
    if r.width() < 2 or r.height() < 2 or not screen_capture_trusted():
        return None
    try:
        import Quartz
        rect = Quartz.CGRectMake(float(r.x()), float(r.y()), float(r.width()), float(r.height()))
        if window_number:
            option = Quartz.kCGWindowListOptionOnScreenBelowWindow
            win = int(window_number)
        else:
            option = Quartz.kCGWindowListOptionOnScreenOnly
            win = int(Quartz.kCGNullWindowID)
        img_opt = getattr(Quartz, "kCGWindowImageBestResolution", 0)
        cg = Quartz.CGWindowListCreateImage(rect, option, win, img_opt)
        if cg is None:
            cg = Quartz.CGWindowListCreateImage(rect, option, win, getattr(Quartz, "kCGWindowImageDefault", 0))
        if cg is None:
            return None
        w = int(Quartz.CGImageGetWidth(cg))
        h = int(Quartz.CGImageGetHeight(cg))
        bpr = int(Quartz.CGImageGetBytesPerRow(cg))
        if w <= 0 or h <= 0 or bpr <= 0:
            return None
        provider = Quartz.CGImageGetDataProvider(cg)
        if provider is None:
            return None
        data = _cfdata_bytes(Quartz.CGDataProviderCopyData(provider))
        if len(data) < bpr * h:
            return None
        qimg = QtGui.QImage(data, w, h, bpr, QtGui.QImage.Format.Format_ARGB32_Premultiplied).copy()
        if qimg.isNull():
            return None
        if qimg.width() != tw or qimg.height() != th:
            qimg = qimg.scaled(tw, th, QtCore.Qt.AspectRatioMode.IgnoreAspectRatio,
                               QtCore.Qt.TransformationMode.SmoothTransformation)
        return qimg
    except Exception:  # noqa: BLE001
        return None