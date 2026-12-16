# -*- coding: utf-8 -*-
"""平台分发：保留跨平台 Toast 解析函数，服务本体按平台选择。"""
from __future__ import annotations

import sys

from .notify_common import filetime_to_epoch, toast_body, toast_first_text, toast_texts  # noqa: F401

if sys.platform == "darwin":
    from .notify_mac import NotifyService, thunderbird_profile  # noqa: F401
else:
    from .notify_win import NotifyService, thunderbird_profile  # noqa: F401

__all__ = ["NotifyService", "thunderbird_profile", "filetime_to_epoch", "toast_body", "toast_first_text", "toast_texts"]