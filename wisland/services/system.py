# -*- coding: utf-8 -*-
"""平台分发：macOS 使用原生实现，Windows 保持原实现。"""
from __future__ import annotations

import sys

if sys.platform == "darwin":
    from wisland.platform.macos.system import PerfService, RadioService, WindowService, send_hotkey
else:
    from .system_win import PerfService, RadioService, WindowService, send_hotkey  # noqa: F401

__all__ = ["PerfService", "RadioService", "WindowService", "send_hotkey"]