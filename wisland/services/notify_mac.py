# -*- coding: utf-8 -*-
"""macOS 消息提醒：Apple Mail / Thunderbird 邮件文件兜底与本地消息计数。

macOS 的第三方通知数据库受 TCC 保护，无法像 Windows 的 wpndatabase.db 那样稳定读取；
因此原生版优先使用 Apple Mail 的 .emlx 邮箱文件与 Thunderbird 的 INBOX mbox 文件变化检测，
并保留统一的 notified/counts_changed 信号，供消息页和收起态预览使用。
"""
from __future__ import annotations

import configparser
import os
import threading
import time
import traceback
from pathlib import Path

from PySide6 import QtCore

from wisland.core.bg import launch, run_bg, ui
from wisland.core.config import cfg, expand
from wisland.services.notify_common import toast_body, toast_first_text, toast_texts

POLL_MS = 5000
HISTORY_MAX = 50
MAIL_FILE_MS = 10_000
MAIL_TOAST_GRACE_S = 30.0
FLASH_DEDUPE_S = 8.0


def thunderbird_profile() -> Path | None:
    root = Path.home() / "Library" / "Thunderbird"
    ini = root / "profiles.ini"
    if not ini.exists():
        return None
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(ini, encoding="utf-8")
    except Exception:  # noqa: BLE001
        return None
    cand: list[tuple[str, bool]] = []
    for sec in cp.sections():
        if sec.lower().startswith("install") and cp[sec].get("default"):
            cand.append((cp[sec]["default"], True))
    for sec in cp.sections():
        s = cp[sec]
        if s.get("path"):
            cand.append((s["path"], s.get("IsRelative", "1") == "1"))
    for path, rel in cand:
        p = (root / path) if rel else Path(path)
        if (p / "ImapMail").is_dir() or (p / "Mail").is_dir():
            return p
    return None


def inbox_files(profile: Path) -> list[Path]:
    out = []
    for sub in ("ImapMail", "Mail"):
        base = profile / sub
        if not base.is_dir():
            continue
        for dirpath, _dirs, files in os.walk(base):
            for f in files:
                if f in ("INBOX", "Inbox"):
                    out.append(Path(dirpath) / f)
    return out


def _apple_mail_files() -> list[Path]:
    root = Path.home() / "Library" / "Mail"
    out = []
    if not root.is_dir():
        return out
    # 只扫描各版本目录下的 Inbox/收件箱子目录，限制深度避免遍历整个邮箱
    for ver in root.iterdir():
        if not ver.is_dir() or not ver.name.startswith("V"):
            continue
        for account_dir in ver.iterdir():
            if not account_dir.is_dir():
                continue
            for inbox in account_dir.glob("**/Inbox*"):
                if not inbox.is_dir():
                    continue
                try:
                    for p in inbox.glob("*.emlx"):
                        out.append(p)
                except OSError:
                    continue
                if len(out) > 3000:
                    return out
    return out


class NotifyService(QtCore.QObject):
    notified = QtCore.Signal(dict)
    counts_changed = QtCore.Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self.counts: dict[str, int] = {}
        self.history: list[dict] = []
        self._last_by_kind: dict[str, float] = {}
        self._last_mail_toast = 0.0
        self._busy = False
        self._running = False
        self._profile: Path | None = None
        self._mail_state: dict[str, float] | None = None
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)
        self._mail_timer = QtCore.QTimer(self)
        self._mail_timer.setInterval(MAIL_FILE_MS)
        self._mail_timer.timeout.connect(self._mail_tick)

    def start(self):
        self._running = True
        self._timer.start()
        self._mail_timer.start()
        self._mail_tick()

    def stop(self):
        self._running = False
        self._timer.stop()
        self._mail_timer.stop()

    def clear(self, kind: str):
        if self.counts.get(kind):
            self.counts[kind] = 0
            self.counts_changed.emit(dict(self.counts))

    def open(self, kind: str):
        default_app = {"qq": "QQ", "wechat": "WeChat", "mail": "Mail", "feishu": "Feishu",
                       "dingtalk": "DingTalk", "telegram": "Telegram", "slack": "Slack"}.get(kind, "")
        path = cfg.get(f"notify.open.{kind}") or default_app
        if path:
            opener = getattr(self, "opener", None)
            if opener is not None:
                res = opener(expand(path))
                if res != "failed":
                    self.clear(kind)
                    return
            launch(expand(path))
        self.clear(kind)

    def on_flash(self, hwnd: int):
        # macOS 没有 Windows 的 FlashWindow 消息；保留接口兼容 app.py 的信号连接
        return

    def recent_mapped(self, n: int = 3) -> list[dict]:
        return []

    def _emit(self, d: dict):
        kind = d["kind"]
        self._last_by_kind[kind] = time.time()
        if kind == "mail":
            d.pop("sender", None)
            self._last_mail_toast = time.time()
        self.history.insert(0, d)
        del self.history[HISTORY_MAX:]
        self.counts[kind] = self.counts.get(kind, 0) + 1
        self.notified.emit(d)
        self.counts_changed.emit(dict(self.counts))

    def _tick(self):
        # 目前系统通知数据库不可读；保留周期回调，后续可插入其他本地来源。
        return

    # ---------- 邮件文件兜底 ----------
    def _mail_tick(self):
        if self._busy or not self._running:
            return
        self._busy = True
        run_bg(self._scan_mail, on_done=self._on_mail, on_error=lambda e: setattr(self, "_busy", False))

    def _scan_mail(self) -> dict[str, float]:
        state: dict[str, float] = {}
        if self._profile is None:
            self._profile = thunderbird_profile()
        if self._profile is not None:
            for p in inbox_files(self._profile):
                try:
                    state["tb:" + str(p)] = p.stat().st_mtime
                except OSError:
                    continue
        for p in _apple_mail_files():
            try:
                state["mail:" + str(p)] = p.stat().st_mtime
            except OSError:
                continue
        return state

    def _on_mail(self, st):
        self._busy = False
        prev = self._mail_state
        self._mail_state = st
        if prev is None:
            return
        new_files = [k for k in st if k not in prev]
        if new_files and time.time() - self._last_mail_toast > MAIL_TOAST_GRACE_S:
            m = (cfg.get("notify.toast_apps") or {}).get("ThunderbirdToast") or {}
            self._emit({"kind": "mail", "name": "邮件", "source": "file", "time": time.time()})