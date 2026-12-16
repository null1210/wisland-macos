# -*- coding: utf-8 -*-
"""macOS 原生音量（CoreAudio）与内置屏幕亮度（CoreDisplay）。"""
from __future__ import annotations

import ctypes
import time
import traceback

from PySide6 import QtCore

from wisland.core.bg import ui

# ---------------- CoreAudio 常量 ----------------
def _fourcc(s: str) -> int:
    return int.from_bytes(s.encode("ascii"), "big")


class _Address(ctypes.Structure):
    _fields_ = [("mSelector", ctypes.c_uint32), ("mScope", ctypes.c_uint32), ("mElement", ctypes.c_uint32)]


_GLOBAL = _fourcc("glob")
_OUTPUT = _fourcc("outp")
_SYSTEM = 1
_DEFAULT_OUTPUT = _fourcc("dout")
_VOLUME = _fourcc("volm")
_MUTE = _fourcc("mute")
_ELEMENT_MAIN = 0


class _CoreAudio:
    def __init__(self):
        self.ok = False
        self.lib = None
        try:
            lib = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
            lib.AudioObjectGetPropertyData.argtypes = [
                ctypes.c_uint32, ctypes.POINTER(_Address), ctypes.c_uint32, ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
            ]
            lib.AudioObjectGetPropertyData.restype = ctypes.c_int32
            lib.AudioObjectSetPropertyData.argtypes = [
                ctypes.c_uint32, ctypes.POINTER(_Address), ctypes.c_uint32, ctypes.c_void_p,
                ctypes.c_uint32, ctypes.c_void_p,
            ]
            lib.AudioObjectSetPropertyData.restype = ctypes.c_int32
            lib.AudioObjectIsPropertySettable.argtypes = [
                ctypes.c_uint32, ctypes.POINTER(_Address), ctypes.POINTER(ctypes.c_uint32),
            ]
            lib.AudioObjectIsPropertySettable.restype = ctypes.c_int32
            self.lib = lib
            self.ok = True
        except Exception:  # noqa: BLE001
            self.ok = False

    def default_output(self) -> int:
        if not self.ok:
            return 0
        addr = _Address(_DEFAULT_OUTPUT, _GLOBAL, _ELEMENT_MAIN)
        dev = ctypes.c_uint32(0)
        size = ctypes.c_uint32(4)
        st = self.lib.AudioObjectGetPropertyData(_SYSTEM, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(dev))
        return int(dev.value) if st == 0 else 0

    def _get(self, dev: int, selector: int, scope: int, elem: int, fmt):
        addr = _Address(selector, scope, elem)
        val = fmt(0)
        size = ctypes.c_uint32(ctypes.sizeof(fmt))
        st = self.lib.AudioObjectGetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.byref(size), ctypes.byref(val))
        return val.value if st == 0 else None

    def _set(self, dev: int, selector: int, scope: int, elem: int, fmt, value) -> bool:
        addr = _Address(selector, scope, elem)
        val = fmt(value)
        st = self.lib.AudioObjectSetPropertyData(dev, ctypes.byref(addr), 0, None, ctypes.sizeof(fmt), ctypes.byref(val))
        return st == 0

    def get_volume(self, dev: int) -> float | None:
        if not self.ok or not dev:
            return None
        for elem in (0, 1, 2):
            v = self._get(dev, _VOLUME, _OUTPUT, elem, ctypes.c_float)
            if v is not None:
                return max(0.0, min(1.0, float(v)))
        return None

    def set_volume(self, dev: int, value: float) -> bool:
        if not self.ok or not dev:
            return False
        value = max(0.0, min(1.0, float(value)))
        for elem in (0, 1, 2):
            if self._get(dev, _VOLUME, _OUTPUT, elem, ctypes.c_float) is not None:
                return self._set(dev, _VOLUME, _OUTPUT, elem, ctypes.c_float, value)
        return False

    def get_muted(self, dev: int) -> bool:
        if not self.ok or not dev:
            return False
        for elem in (0, 1, 2):
            v = self._get(dev, _MUTE, _OUTPUT, elem, ctypes.c_uint32)
            if v is not None:
                return bool(v)
        return False

    def set_muted(self, dev: int, muted: bool) -> bool:
        if not self.ok or not dev:
            return False
        for elem in (0, 1, 2):
            if self._get(dev, _MUTE, _OUTPUT, elem, ctypes.c_uint32) is not None:
                return self._set(dev, _MUTE, _OUTPUT, elem, ctypes.c_uint32, 1 if muted else 0)
        return False


class AudioService(QtCore.QObject):
    volume_changed = QtCore.Signal(float, bool)   # (0..1, muted)

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self._ca = _CoreAudio()
        self._dev = 0
        self._vol = 0.0
        self._muted = False
        self._last_emit = None
        self._last_probe = 0.0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._poll)
        self._running = False

    def start(self):
        self._running = True
        self._poll(force_emit=True)
        self._timer.start()

    def stop(self):
        self._running = False
        self._timer.stop()

    def _probe_device(self) -> int:
        now = time.monotonic()
        if self._dev and now - self._last_probe < 2.0:
            return self._dev
        self._last_probe = now
        dev = self._ca.default_output()
        if dev != self._dev:
            self._dev = dev
        return self._dev

    def _poll(self, force_emit: bool = False):
        if not self._ca.ok:
            return
        try:
            dev = self._probe_device()
            vol = self._ca.get_volume(dev)
            muted = self._ca.get_muted(dev)
            if vol is None:
                return
            self._vol, self._muted = float(vol), bool(muted)
            key = (round(self._vol, 3), self._muted)
            if force_emit or key != self._last_emit:
                self._last_emit = key
                self.volume_changed.emit(self._vol, self._muted)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def available(self) -> bool:
        return bool(self._ca.ok and self._dev)

    def volume(self) -> float:
        return self._vol

    def set_volume(self, v: float):
        v = max(0.0, min(1.0, float(v)))
        dev = self._probe_device()
        if self._ca.set_volume(dev, v):
            self._vol = v
            self._last_emit = (round(v, 3), self._muted)
        else:
            self._vol = v
        self._notify_soon()

    def muted(self) -> bool:
        return self._muted

    def set_muted(self, b: bool):
        dev = self._probe_device()
        self._ca.set_muted(dev, bool(b))
        self._muted = bool(b)
        self._last_emit = (round(self._vol, 3), self._muted)
        self._notify_soon()

    def toggle_mute(self):
        self.set_muted(not self._muted)

    def step(self, delta: float):
        self.set_volume(self._vol + float(delta))

    def peak(self) -> float:
        return 0.0

    def _notify_soon(self):
        self.volume_changed.emit(float(self._vol), bool(self._muted))


# ---------------- 亮度 ----------------
class _CoreDisplay:
    def __init__(self):
        self.ok = False
        self.lib = None
        self.cg = None
        try:
            import Quartz
            self.cg = Quartz
        except Exception:  # noqa: BLE001
            Quartz = None
        try:
            lib = ctypes.CDLL("/System/Library/Frameworks/CoreDisplay.framework/CoreDisplay")
            lib.CoreDisplay_Display_GetUserBrightness.argtypes = [ctypes.c_uint32]
            lib.CoreDisplay_Display_GetUserBrightness.restype = ctypes.c_double
            lib.CoreDisplay_Display_SetUserBrightness.argtypes = [ctypes.c_uint32, ctypes.c_double]
            lib.CoreDisplay_Display_SetUserBrightness.restype = ctypes.c_int
            self.lib = lib
            self.ok = True
        except Exception:  # noqa: BLE001
            self.ok = False

    def builtin_display(self) -> int:
        try:
            import Quartz
            max_disp = 16
            arr = (ctypes.c_uint32 * max_disp)()
            count = ctypes.c_uint32(0)
            st = Quartz.CGGetOnlineDisplayList(max_disp, arr, ctypes.byref(count))
            if st != 0:
                return 0
            for i in range(int(count.value)):
                d = int(arr[i])
                if bool(Quartz.CGDisplayIsBuiltin(d)):
                    return d
            return int(arr[0]) if count.value else 0
        except Exception:  # noqa: BLE001
            return 0

    def get(self, disp: int) -> int | None:
        if not self.ok or not disp:
            return None
        try:
            v = float(self.lib.CoreDisplay_Display_GetUserBrightness(disp))
            if v <= 0.0001:
                return None
            return int(max(0, min(100, round(v * 100))))
        except Exception:  # noqa: BLE001
            return None

    def set(self, disp: int, value: int) -> bool:
        if not self.ok or not disp:
            return False
        try:
            self.lib.CoreDisplay_Display_SetUserBrightness(disp, max(0.0, min(1.0, value / 100.0)))
            return True
        except Exception:  # noqa: BLE001
            return False


class BrightnessService(QtCore.QObject):
    """monitors: [{id, name, brightness(int 0..100 或 None), method("core_display"|None), device}]"""
    changed = QtCore.Signal(list)
    DEBOUNCE_MS = 120

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self._cd = _CoreDisplay()
        self._disp = 0
        self.monitors: list[dict] = []
        self._pending: int | None = None
        self._debounce = QtCore.QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(self.DEBOUNCE_MS)
        self._debounce.timeout.connect(self._flush)

    def start(self):
        self.refresh()

    def stop(self):
        self._debounce.stop()

    def refresh(self):
        self._disp = self._cd.builtin_display()
        b = self._cd.get(self._disp)
        mons = []
        if b is not None:
            mons.append({"id": "coredisplay#0", "device": str(self._disp), "desc": "内置显示器",
                         "brightness": b, "method": "core_display", "name": "内置显示器", "num": 1})
        self.monitors = mons
        self._emit()

    def _emit(self):
        self.changed.emit([{"id": m["id"], "name": m["name"], "brightness": m["brightness"]}
                           for m in self.monitors])

    def set(self, monitor_id, value):
        value = int(max(0, min(100, round(value))))
        for m in self.monitors:
            if monitor_id is None or m["id"] == monitor_id:
                m["brightness"] = value
        self._pending = value
        self._emit()
        if not self._debounce.isActive():
            self._debounce.start()

    def _flush(self):
        if self._pending is None:
            return
        value = self._pending
        self._pending = None
        if self._cd.set(self._disp, value):
            for m in self.monitors:
                m["brightness"] = value
            self._emit()