# -*- coding: utf-8 -*-
"""平台分发：macOS 使用 CoreAudio/CoreDisplay，Windows 保持原实现。"""
from __future__ import annotations

import sys

if sys.platform == "darwin":
    from wisland.platform.macos.audio import AudioService, BrightnessService
else:
    from .audio_win import AudioService, BrightnessService  # noqa: F401

__all__ = ["AudioService", "BrightnessService"]