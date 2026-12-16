# -*- coding: utf-8 -*-
"""macOS 原生窗口 / 输入集成（PyObjC）。所有调用都容忍 PyObjC 缺失，便于离屏测试。"""
from __future__ import annotations

import os

from PySide6 import QtCore


def _ns_window(widget):
    """把 Qt 顶层窗口对应的 NSView 指针转换成 NSWindow。"""
    try:
        import objc
        for raw in (widget.windowHandle().winId() if widget.windowHandle() else 0, widget.winId()):
            if not raw:
                continue
            try:
                view = objc.objc_object(c_void_p=int(raw))
                win = view.window()
                if win is not None:
                    return win
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return None


def configure_floating_window(widget) -> bool:
    """把 Qt 无边框透明窗口调整成跨越桌面 / 全屏空间的悬浮面板。"""
    win = _ns_window(widget)
    if win is None:
        return False
    try:
        from AppKit import (
            NSColor, NSFloatingWindowLevel,
            NSWindowCollectionBehaviorCanJoinAllSpaces,
            NSWindowCollectionBehaviorFullScreenAuxiliary,
            NSWindowCollectionBehaviorStationary,
        )
        win.setOpaque_(False)
        win.setHasShadow_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setLevel_(NSFloatingWindowLevel)
        behavior = (NSWindowCollectionBehaviorCanJoinAllSpaces
                    | NSWindowCollectionBehaviorFullScreenAuxiliary
                    | NSWindowCollectionBehaviorStationary)
        win.setCollectionBehavior_(behavior)
        win.setAcceptsMouseMovedEvents_(True)
        win.setReleasedWhenClosed_(False)
        try:
            win.setHidesOnDeactivate_(False)
        except Exception:  # noqa: BLE001
            pass
        return True
    except Exception:  # noqa: BLE001
        return False


def set_ignores_mouse(widget, on: bool) -> bool:
    win = _ns_window(widget)
    if win is None:
        return False
    try:
        win.setIgnoresMouseEvents_(bool(on))
        return True
    except Exception:  # noqa: BLE001
        return False


def set_capture_excluded(widget, excluded: bool) -> bool:
    """NSWindowSharingNone 让自身不进入系统截图/录屏。"""
    win = _ns_window(widget)
    if win is None:
        return False
    try:
        try:
            from AppKit import NSWindowSharingNone, NSWindowSharingReadOnly
            mode = NSWindowSharingNone if excluded else NSWindowSharingReadOnly
        except Exception:  # noqa: BLE001
            mode = 0 if excluded else 1
        win.setSharingType_(mode)
        return True
    except Exception:  # noqa: BLE001
        return False


def window_number(widget) -> int:
    win = _ns_window(widget)
    if win is None:
        return 0
    try:
        return int(win.windowNumber())
    except Exception:  # noqa: BLE001
        return 0


def window_is_key(widget) -> bool:
    win = _ns_window(widget)
    if win is None:
        try:
            from PySide6 import QtWidgets
            return QtWidgets.QApplication.activeWindow() is widget
        except Exception:  # noqa: BLE001
            return False
    try:
        return bool(win.isKeyWindow())
    except Exception:  # noqa: BLE001
        return False


def frontmost_pid() -> int:
    try:
        from AppKit import NSWorkspace
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(app.processIdentifier()) if app is not None else 0
    except Exception:  # noqa: BLE001
        return 0


def activate_window(widget) -> bool:
    """让灵动岛获得输入焦点；同时把 App 激活。"""
    try:
        from AppKit import NSApp
        NSApp.activateIgnoringOtherApps_(True)
    except Exception:  # noqa: BLE001
        pass
    win = _ns_window(widget)
    try:
        if win is not None:
            win.makeKeyAndOrderFront_(None)
        widget.activateWindow()
        widget.raise_()
        return True
    except Exception:  # noqa: BLE001
        return False


def hide_dock_icon() -> bool:
    """以菜单栏 accessory 模式运行，不占用 Dock。"""
    try:
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory
        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        return True
    except Exception:  # noqa: BLE001
        return False


def order_front(widget) -> bool:
    win = _ns_window(widget)
    if win is None:
        return False
    try:
        win.orderFrontRegardless()
        return True
    except Exception:  # noqa: BLE001
        return False


class MacInputBridge(QtCore.QObject):
    """应用级全局事件监听：滚轮、穿透模式下的右键、全局热键。

    macOS 的全局键盘/鼠标监听需要「辅助功能」权限；未授权时自动静默降级，
    窗口自身仍可通过 Qt 事件正常交互。
    """
    wheel = QtCore.Signal(int)
    right_click = QtCore.Signal(QtCore.QPoint)

    _FLAGS = {"ctrl": 1 << 18, "control": 1 << 18, "alt": 1 << 19, "option": 1 << 19,
              "shift": 1 << 17, "cmd": 1 << 20, "command": 1 << 20, "win": 1 << 20, "meta": 1 << 20}

    # ANSI 物理键码（与键盘布局无关）
    KEYCODES = {
        "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
        "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19,
        "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "o": 31,
        "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
        "space": 49, "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97,
        "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._island = None
        self._hotkeys: dict[int, str] = {}
        self._wheel_monitor = None
        self._right_monitor = None
        self._key_monitor = None

    def install_wheel(self, island):
        if self._island is not None or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        self._island = island
        try:
            from AppKit import NSEvent, NSEventMaskScrollWheel

            def on_scroll(ev):
                try:
                    isl = self._island
                    if isl is None or not isl.isVisible() or isl.expanded:
                        return
                    from PySide6 import QtGui
                    pos = QtGui.QCursor.pos()
                    if isl._inside(pos):
                        d = ev.scrollingDeltaY()
                        if d:
                            QtCore.QTimer.singleShot(0, lambda: isl.wheel_compact.emit(1 if d > 0 else -1))
                except Exception:  # noqa: BLE001
                    pass

            self._wheel_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                NSEventMaskScrollWheel, on_scroll)
        except Exception:  # noqa: BLE001
            self._wheel_monitor = None

    def install_passthrough_right_click(self, island):
        if not island.passthrough():
            self.remove_passthrough_right_click()
            return
        if self._right_monitor is not None or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        try:
            from AppKit import NSEvent, NSEventMaskRightMouseDown, NSEventMaskRightMouseUp, NSEventTypeRightMouseUp

            def on_right(ev):
                try:
                    if not island.isVisible() or not island.passthrough():
                        return
                    if ev.type() == NSEventTypeRightMouseUp:
                        from PySide6 import QtGui
                        pos = QtGui.QCursor.pos()
                        if island._inside(pos):
                            QtCore.QTimer.singleShot(0, lambda p=QtCore.QPoint(pos): island.menu_requested.emit(p))
                except Exception:  # noqa: BLE001
                    pass

            self._right_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(
                NSEventMaskRightMouseDown | NSEventMaskRightMouseUp, on_right)
        except Exception:  # noqa: BLE001
            self._right_monitor = None

    def remove_passthrough_right_click(self):
        if self._right_monitor is not None:
            try:
                from AppKit import NSEvent
                NSEvent.removeMonitor_(self._right_monitor)
            except Exception:  # noqa: BLE001
                pass
            self._right_monitor = None

    def set_hotkeys(self, island, mapping: dict[str, str]):
        """mapping: 动作名 -> 'Ctrl+Alt+I' 之类的热键串。"""
        self._hotkeys.clear()
        for action, spec in (mapping or {}).items():
            parsed = self._parse(spec)
            if parsed is not None:
                self._hotkeys[parsed] = action
        if self._key_monitor is not None or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return
        if not self._hotkeys:
            return
        try:
            from AppKit import NSEvent, NSEventMaskKeyDown

            def on_key(ev):
                try:
                    key = (int(ev.keyCode()), self._mask(ev.modifierFlags()))
                    action = self._hotkeys.get(key)
                    if action:
                        QtCore.QTimer.singleShot(0, lambda a=action: island.hotkey.emit(a))
                except Exception:  # noqa: BLE001
                    pass

            self._key_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, on_key)
        except Exception:  # noqa: BLE001
            self._key_monitor = None

    @classmethod
    def _parse(cls, spec: str):
        parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
        if not parts:
            return None
        mods = 0
        key = None
        for p in parts:
            if p in cls._FLAGS:
                mods |= cls._FLAGS[p]
            else:
                key = p
        code = cls.KEYCODES.get(key)
        if code is None:
            return None
        return code, cls._mask(mods)

    @staticmethod
    def _mask(flags) -> int:
        mask = 0
        if flags & (1 << 18):
            mask |= 1 << 18          # control
        if flags & (1 << 19):
            mask |= 1 << 19          # option
        if flags & (1 << 17):
            mask |= 1 << 17          # shift
        if flags & (1 << 20):
            mask |= 1 << 20          # command
        return mask

    def stop(self):
        try:
            from AppKit import NSEvent
            for m in (self._wheel_monitor, self._right_monitor, self._key_monitor):
                if m is not None:
                    NSEvent.removeMonitor_(m)
        except Exception:  # noqa: BLE001
            pass
        self._wheel_monitor = self._right_monitor = self._key_monitor = None