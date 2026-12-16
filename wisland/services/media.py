# -*- coding: utf-8 -*-
"""平台分发：macOS 使用 AppleScript 媒体桥，Windows 保持 SMTC 实现。"""
from __future__ import annotations

import sys

if sys.platform == "darwin":
    from wisland.platform.macos.media import MediaService  # noqa: F401
else:
    from .media_win import MediaService  # noqa: F401

__all__ = ["MediaService"]