# -*- coding: utf-8 -*-
"""macOS 原生系统服务：Wi-Fi / 蓝牙、窗口管理、全屏检测、快捷键与性能监控。"""
from __future__ import annotations

import ctypes
import os
import subprocess
import threading
import time
import traceback
from collections import deque
from pathlib import Path

from PySide6 import QtCore, QtGui

from wisland.core.bg import launch, ui
from wisland.core.platform import open_path, reveal_path
from wisland.platform.macos.window import MacInputBridge


# ======================================================================
# 无线 / 蓝牙
# ======================================================================
def _wifi_device() -> str:
    try:
        out = subprocess.run(["networksetup", "-listallhardwareports"], capture_output=True, text=True,
                             timeout=4).stdout
        lines = out.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("Hardware Port:") and ("Wi-Fi" in line or "AirPort" in line):
                for nxt in lines[i + 1:i + 3]:
                    if nxt.startswith("Device:"):
                        return nxt.split(":", 1)[1].strip()
    except Exception:  # noqa: BLE001
        pass
    return "en0"


class RadioService(QtCore.QObject):
    """changed(dict): {wifi_on, wifi_ssid, wifi_signal, bt_on, wifi_available, bt_available}"""
    changed = QtCore.Signal(dict)
    POLL_S = 30.0

    def __init__(self, parent=None):
        super().__init__(parent)
        ui(lambda: None)
        self.state: dict = {"wifi_on": False, "wifi_ssid": "", "wifi_signal": None,
                            "bt_on": False, "wifi_available": False, "bt_available": False}
        self._wifi_dev = ""
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_emit = None
        self._io = None
        try:
            self._io = ctypes.CDLL("/System/Library/Frameworks/IOBluetooth.framework/IOBluetooth")
            self._io.IOBluetoothPreferenceGetControllerPowerState.restype = ctypes.c_int
            self._io.IOBluetoothPreferenceGetControllerPowerState.argtypes = []
            self._io.IOBluetoothPreferenceSetControllerPowerState.argtypes = [ctypes.c_int]
            self._io.IOBluetoothPreferenceSetControllerPowerState.restype = None
        except Exception:  # noqa: BLE001
            self._io = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wisland-radio", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None

    def refresh(self):
        threading.Thread(target=self._poll, name="wisland-radio-refresh", daemon=True).start()

    def _poll(self):
        st = dict(self.state)
        st.update(wifi_on=False, bt_on=False, wifi_available=False, bt_available=False,
                  wifi_ssid="", wifi_signal=None)
        if not self._wifi_dev:
            self._wifi_dev = _wifi_device()
        try:
            r = subprocess.run(["networksetup", "-getairportpower", self._wifi_dev],
                               capture_output=True, text=True, timeout=4)
            if r.returncode == 0:
                low = (r.stdout or "").lower()
                if "on" in low or "开" in low:
                    st["wifi_available"] = True
                    st["wifi_on"] = low.rstrip().endswith("on") or low.rstrip().endswith("开启") or " on" in low
                elif "off" in low or "关" in low:
                    st["wifi_available"] = True
                    st["wifi_on"] = False
        except Exception:  # noqa: BLE001
            pass
        if self._io is not None:
            try:
                bt = int(self._io.IOBluetoothPreferenceGetControllerPowerState())
                st["bt_available"] = True
                st["bt_on"] = bool(bt)
            except Exception:  # noqa: BLE001
                pass
        self.state = st
        if st != self._last_emit:
            self._last_emit = dict(st)
            self.changed.emit(dict(st))

    def _run(self):
        while not self._stop.is_set():
            try:
                self._poll()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            self._stop.wait(self.POLL_S)

    def set_wifi(self, on: bool):
        def go():
            if not self._wifi_dev:
                self._wifi_dev = _wifi_device()
            try:
                subprocess.run(["networksetup", "-setairportpower", self._wifi_dev, "on" if on else "off"],
                               capture_output=True, timeout=6)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            time.sleep(0.4)
            self._poll()
        threading.Thread(target=go, name="wisland-wifi-set", daemon=True).start()

    def set_bluetooth(self, on: bool):
        def go():
            if self._io is None:
                return
            try:
                self._io.IOBluetoothPreferenceSetControllerPowerState(1 if on else 0)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            time.sleep(0.5)
            self._poll()
        threading.Thread(target=go, name="wisland-bt-set", daemon=True).start()


# ======================================================================
# 窗口
# ======================================================================
_SKIP_OWNERS = {"Window Server", "Dock", "Control Center", "Notification Center", "Spotlight",
                "SystemUIServer", "TextInputMenuAgent", "Finder", "loginwindow"}


def _ns_app(pid: int):
    try:
        from AppKit import NSRunningApplication
        return NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))
    except Exception:  # noqa: BLE001
        return None


def _process_name(pid: int) -> str:
    try:
        app = _ns_app(pid)
        if app is not None:
            name = app.localizedName() or ""
            if name:
                return f"{name}.app"
    except Exception:  # noqa: BLE001
        pass
    try:
        import psutil
        return psutil.Process(int(pid)).name()
    except Exception:  # noqa: BLE001
        return ""


def _pid_from_exe(exe: str) -> list[int]:
    low = os.path.basename(exe or "").lower()
    if low.endswith(".app"):
        low = low[:-4]
    out = []
    if not low:
        return out
    try:
        import psutil
        for p in psutil.process_iter(["name", "pid"]):
            name = (p.info.get("name") or "").lower()
            if name == low or name == low + ".app" or name == (low + ".exe"):
                out.append(int(p.info["pid"]))
    except Exception:  # noqa: BLE001
        pass
    return out


def _qframeless():
    return None


class WindowService(QtCore.QObject):
    notice = QtCore.Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._own_pid = os.getpid()
        self._windows: dict[int, dict] = {}
        self._icons: dict[int, QtGui.QImage | None] = {}

    def start(self):
        pass

    def stop(self):
        pass

    # ---------------- 枚举 ----------------
    def list_windows(self) -> list[dict]:
        try:
            import Quartz
            from AppKit import NSWorkspace
        except Exception:  # noqa: BLE001
            return []
        try:
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            front_pid = int(front.processIdentifier()) if front is not None else 0
        except Exception:  # noqa: BLE001
            front_pid = 0
        opts = (Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements)
        try:
            raw = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
        except Exception:  # noqa: BLE001
            return []
        out = []
        seen: set[int] = set()
        for info in raw:
            try:
                layer = int(info.get("kCGWindowLayer", 0) or 0)
                if layer != 0:
                    continue
                pid = int(info.get("kCGWindowOwnerPID", 0) or 0)
                if not pid or pid == self._own_pid or pid in seen:
                    continue
                owner = str(info.get("kCGWindowOwnerName") or "")
                if owner in _SKIP_OWNERS:
                    continue
                bounds = info.get("kCGWindowBounds") or {}
                w = float(bounds.get("Width", 0) or 0)
                h = float(bounds.get("Height", 0) or 0)
                if w < 120 or h < 60:
                    continue
                num = int(info.get("kCGWindowNumber", 0) or 0)
                if not num:
                    continue
                title = str(info.get("kCGWindowName") or owner).strip() or owner
                exe = _process_name(pid)
                seen.add(pid)
                self._windows[num] = {"hwnd": num, "title": title, "exe": exe, "pid": pid,
                                      "icon": self._icon(pid, owner), "active": pid == front_pid}
                out.append(self._windows[num])
            except Exception:  # noqa: BLE001
                continue
        return out

    def _icon(self, pid: int, owner: str = ""):
        if pid in self._icons:
            return self._icons[pid]
        img = None
        try:
            app = _ns_app(pid)
            nsimg = app.icon() if app is not None else None
            if nsimg is not None:
                tiff = nsimg.TIFFRepresentation()
                if tiff is not None:
                    q = QtGui.QImage.fromData(bytes(tiff))
                    if not q.isNull():
                        img = q
        except Exception:  # noqa: BLE001
            img = None
        self._icons[pid] = img
        return img

    # ---------------- 操作 ----------------
    def activate(self, hwnd: int) -> bool:
        try:
            info = self._windows.get(int(hwnd), {})
            pid = int(info.get("pid") or 0)
            if not pid:
                try:
                    import Quartz
                    raw = Quartz.CGWindowListCopyWindowInfo(
                        Quartz.kCGWindowListOptionIncludingWindow, int(hwnd)) or []
                    if raw:
                        pid = int(raw[0].get("kCGWindowOwnerPID", 0) or 0)
                except Exception:  # noqa: BLE001
                    pass
            if not pid:
                return False
            app = _ns_app(pid)
            if app is None:
                return False
            try:
                app.unhide()
            except Exception:  # noqa: BLE001
                pass
            from AppKit import NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps
            ok = bool(app.activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps))
            # 借助辅助功能把指定窗口抬到最前（已授辅助功能权限时生效）
            try:
                from ApplicationServices import AXUIElementCreateApplication, AXUIElementPerformAction, \
                    AXUIElementSetAttributeValue
                ax_app = AXUIElementCreateApplication(pid)
                AXUIElementSetAttributeValue(ax_app, "AXFrontmost", True)
                wins = self._ax_windows(ax_app)
                title = info.get("title") or ""
                for w in wins:
                    wt = self._ax_attr(w, "AXTitle") or ""
                    if not title or wt == title:
                        AXUIElementPerformAction(w, "AXRaise")
                        break
            except Exception:  # noqa: BLE001
                pass
            return ok
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _ax_windows(ax_app):
        try:
            from ApplicationServices import AXUIElementCopyAttributeValue
            err, val = AXUIElementCopyAttributeValue(ax_app, "AXWindows", None)
            return list(val) if err == 0 and val else []
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _ax_attr(el, name: str):
        try:
            from ApplicationServices import AXUIElementCopyAttributeValue
            err, val = AXUIElementCopyAttributeValue(el, name, None)
            return val if err == 0 else None
        except Exception:  # noqa: BLE001
            return None

    def find_app_window(self, exe: str) -> int | None:
        exe = os.path.basename(exe or "").lower()
        if not exe:
            return None
        stem = exe[:-4] if exe.endswith(".app") else exe
        for w in self._windows.values():
            name = os.path.basename(w.get("exe") or "").lower()
            if name in (exe, stem + ".app", stem, stem + ".exe"):
                return int(w["hwnd"])
        for w in self.list_windows():
            name = os.path.basename(w.get("exe") or "").lower()
            if name in (exe, stem + ".app", stem, stem + ".exe"):
                return int(w["hwnd"])
        return None

    def find_hidden_main_window(self, exe: str, titles: list[str]) -> int | None:
        return self.find_app_window(exe)

    def _process_running(self, exe: str) -> bool:
        return bool(_pid_from_exe(exe))

    def _focus_later(self, exe: str, hk: str = ""):
        h = self.find_app_window(exe)
        if h:
            self.activate(h)
        else:
            self.notice.emit(f"没能唤出窗口：请确认该应用已在运行（快捷键 {hk}）")

    def show_hidden(self, hwnd: int) -> bool:
        return self.activate(hwnd)

    def restore_running(self, exe: str) -> bool:
        h = self.find_app_window(exe)
        if h and self.activate(h):
            return True
        pids = _pid_from_exe(exe)
        if pids:
            app = _ns_app(pids[0])
            if app is not None:
                app.unhide()
                from AppKit import NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps
                return bool(app.activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps))
        return False

    def open_or_focus(self, path: str, exe: str | None = None, args=None) -> str:
        """应用已打开 -> 切到它；否则用系统 open 启动。"""
        p = str(path or "")
        name = exe or ""
        if not name and p.lower().endswith(".app"):
            name = os.path.basename(p)
        if name and self.restore_running(name):
            return "focused"
        try:
            if p.lower().startswith(("http://", "https://")):
                cmd = ["open", p]
            elif p.endswith(".app"):
                cmd = ["open", "-a", p]
            else:
                cmd = ["open", p]
            if isinstance(args, str):
                args = args.split()
            if args:
                if p.endswith(".app"):
                    cmd = ["open", "-na", p, "--args", *args]
                else:
                    cmd.extend(list(args))
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "launched"
        except Exception:  # noqa: BLE001
            return "failed"

    def close(self, hwnd: int) -> bool:
        try:
            info = self._windows.get(int(hwnd), {})
            pid = int(info.get("pid") or 0)
            if not pid:
                return False
            try:
                from ApplicationServices import AXUIElementCreateApplication, AXUIElementPerformAction
                ax_app = AXUIElementCreateApplication(pid)
                wins = self._ax_windows(ax_app)
                title = info.get("title") or ""
                for w in wins:
                    wt = self._ax_attr(w, "AXTitle") or ""
                    if not title or wt == title:
                        btn = self._ax_attr(w, "AXCloseButton")
                        if btn is not None:
                            return bool(AXUIElementPerformAction(btn, "AXPress") == 0)
            except Exception:  # noqa: BLE001
                pass
            self.activate(hwnd)
            return send_hotkey("Cmd+W")
        except Exception:  # noqa: BLE001
            return False

    def foreground_is_fullscreen(self, own_hwnd=None) -> bool:
        try:
            import Quartz
            from AppKit import NSWorkspace
            front = NSWorkspace.sharedWorkspace().frontmostApplication()
            if front is None:
                return False
            pid = int(front.processIdentifier())
            if pid == self._own_pid:
                return False
            name = (front.localizedName() or "").lower()
            if name in ("finder", "dock", "window server"):
                return False
            raw = Quartz.CGWindowListCopyWindowInfo(
                Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                Quartz.kCGNullWindowID) or []
            for info in raw:
                if int(info.get("kCGWindowOwnerPID", 0) or 0) != pid:
                    continue
                if int(info.get("kCGWindowLayer", 0) or 0) != 0:
                    continue
                b = info.get("kCGWindowBounds") or {}
                w, h = float(b.get("Width", 0)), float(b.get("Height", 0))
                if w < 200 or h < 150:
                    continue
                try:
                    disp = Quartz.CGMainDisplayID()
                    db = Quartz.CGDisplayBounds(disp)
                    dw, dh = float(db.size.width), float(db.size.height)
                except Exception:  # noqa: BLE001
                    return False
                return w >= dw - 2 and h >= dh - 2
            return False
        except Exception:  # noqa: BLE001
            return False


# ======================================================================
# 键盘
# ======================================================================
def _quartz_key(key: str):
    k = (key or "").strip().lower()
    code = MacInputBridge.KEYCODES.get(k)
    if code is not None:
        return code, False
    if k in ("return", "enter"):
        return 36, False
    if k == "tab":
        return 48, False
    if k in ("delete", "backspace"):
        return 51, False
    if k in ("esc", "escape"):
        return 53, False
    if k in ("left", "right", "down", "up"):
        return {"left": 123, "right": 124, "down": 125, "up": 126}[k], True
    return None, False


def send_hotkey(spec: str) -> bool:
    """通过 Quartz 发送系统级组合键，例如 Ctrl+Alt+W / Cmd+Space。"""
    try:
        import Quartz
        parts = [p.strip().lower() for p in (spec or "").split("+") if p.strip()]
        if not parts:
            return False
        flags = 0
        key = None
        for p in parts:
            if p in ("ctrl", "control"):
                flags |= Quartz.kCGEventFlagMaskControl
            elif p in ("alt", "option"):
                flags |= Quartz.kCGEventFlagMaskAlternate
            elif p == "shift":
                flags |= Quartz.kCGEventFlagMaskShift
            elif p in ("cmd", "command", "win", "meta"):
                flags |= Quartz.kCGEventFlagMaskCommand
            else:
                key = p
        code, extended = _quartz_key(key)
        if code is None:
            return False
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
        down = Quartz.CGEventCreateKeyboardEvent(src, code, True)
        up = Quartz.CGEventCreateKeyboardEvent(src, code, False)
        for ev in (down, up):
            if ev is None:
                return False
            Quartz.CGEventSetFlags(ev, flags)
            if extended:
                Quartz.CGEventSetType(ev, Quartz.kCGEventType(40 if ev == down else 41))
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        return True
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return False


# ======================================================================
# 性能
# ======================================================================
class PerfService(QtCore.QObject):
    updated = QtCore.Signal(dict)
    INTERVAL = 1.0
    HISTORY = 60

    def __init__(self, parent=None, per_core: bool = True):
        super().__init__(parent)
        ui(lambda: None)
        self.per_core = per_core
        self.state: dict = {}
        self.history = {k: deque(maxlen=self.HISTORY) for k in ("cpu", "mem", "gpu", "net_up", "net_down")}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._procs: dict[int, object] = {}
        self._proc_lock = threading.Lock()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wisland-perf", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None

    def _run(self):
        import psutil
        psutil.cpu_percent(None)
        if self.per_core:
            psutil.cpu_percent(None, percpu=True)
        last_t = time.monotonic()
        net0 = psutil.net_io_counters()
        try:
            disk0 = psutil.disk_io_counters()
        except Exception:  # noqa: BLE001
            disk0 = None
        while not self._stop.wait(self.INTERVAL):
            try:
                now = time.monotonic()
                dt = max(1e-3, now - last_t)
                last_t = now
                cpu = psutil.cpu_percent(None)
                cores = psutil.cpu_percent(None, percpu=True) if self.per_core else []
                vm = psutil.virtual_memory()
                net = psutil.net_io_counters()
                up = max(0.0, (net.bytes_sent - net0.bytes_sent) / dt)
                down = max(0.0, (net.bytes_recv - net0.bytes_recv) / dt)
                net0 = net
                dr = dw = 0.0
                try:
                    disk = psutil.disk_io_counters()
                    if disk and disk0:
                        dr = max(0.0, (disk.read_bytes - disk0.read_bytes) / dt)
                        dw = max(0.0, (disk.write_bytes - disk0.write_bytes) / dt)
                    disk0 = disk
                except Exception:  # noqa: BLE001
                    pass
                h = self.history
                h["cpu"].append(cpu)
                h["mem"].append(vm.percent)
                h["gpu"].append(0.0)
                h["net_up"].append(up)
                h["net_down"].append(down)
                st = {"cpu": cpu, "cpu_per_core": cores, "mem_pct": vm.percent,
                      "mem_used": vm.total - vm.available, "mem_total": vm.total,
                      "gpu": None, "gpu_mem": None, "net_up": up, "net_down": down,
                      "disk_r": dr, "disk_w": dw,
                      "history": {k: list(v) for k, v in h.items()}}
                self.state = st
                self.updated.emit(st)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def top_processes(self, n: int = 5, by: str = "cpu") -> list[dict]:
        import psutil
        ncpu = psutil.cpu_count() or 1
        rows = []
        with self._proc_lock:
            seen = set()
            for p in psutil.process_iter():
                pid = p.pid
                if pid == 0:
                    continue
                seen.add(pid)
                proc = self._procs.get(pid)
                if proc is None:
                    proc = p
                    self._procs[pid] = proc
                    try:
                        proc.cpu_percent(None)
                    except Exception:  # noqa: BLE001
                        pass
                    continue
                try:
                    with proc.oneshot():
                        c = proc.cpu_percent(None) / ncpu
                        mem = proc.memory_info().rss
                        name = proc.name()
                    rows.append({"name": name, "pid": pid, "cpu": c, "mem": mem})
                except Exception:  # noqa: BLE001
                    continue
            for pid in list(self._procs):
                if pid not in seen:
                    del self._procs[pid]
        key = "mem" if by == "mem" else "cpu"
        rows.sort(key=lambda r: r[key], reverse=True)
        return rows[:n]