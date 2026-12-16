# -*- coding: utf-8 -*-
"""跨平台基础能力：系统判定、打开文件/设置页、进程激活与开机自启。"""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

IS_MAC = sys.platform == "darwin"
IS_WIN = os.name == "nt"
BUNDLE_ID = "com.wisland.macos"
LAUNCH_AGENT = "com.wisland.macos.plist"


def _app_root() -> Path:
    return Path(__file__).resolve().parents[2]


def open_path(path: str) -> bool:
    """用系统默认程序打开文件或文件夹。"""
    try:
        if IS_MAC:
            subprocess.Popen(["open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        if IS_WIN:
            os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
            return True
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:  # noqa: BLE001
        return False


def reveal_path(path: str) -> bool:
    """在文件管理器里定位文件；文件夹则直接打开。"""
    try:
        if IS_MAC:
            if os.path.isdir(path):
                return open_path(path)
            subprocess.Popen(["open", "-R", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        if IS_WIN:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            return True
        return open_path(os.path.dirname(path) if os.path.isfile(path) else path)
    except Exception:  # noqa: BLE001
        return False


def open_settings(kind: str) -> bool:
    """打开系统设置对应面板：wifi / bluetooth / display / notifications / privacy。"""
    if IS_MAC:
        target = {
            "wifi": "x-apple.systempreferences:com.apple.wifi-settings-extension",
            "network": "x-apple.systempreferences:com.apple.preference.network",
            "bluetooth": "x-apple.systempreferences:com.apple.BluetoothSettings",
            "display": "x-apple.systempreferences:com.apple.Displays-Settings.extension",
            "notifications": "x-apple.systempreferences:com.apple.Notifications-Settings.extension",
            "privacy": "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension",
            "screen_recording": "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture",
            "accessibility": "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
            "microphone": "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone",
        }.get(kind, "x-apple.systempreferences:")
        try:
            subprocess.Popen(["open", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except Exception:  # noqa: BLE001
            return False
    if IS_WIN:
        suffix = {"wifi": "network-wifi", "network": "network-wifi", "bluetooth": "bluetooth",
                  "display": "display", "notifications": "notifications"}.get(kind, "")
        try:
            os.startfile("ms-settings:" + suffix)  # type: ignore[attr-defined]  # noqa: S606
            return True
        except Exception:  # noqa: BLE001
            return False
    return False


def mouse_down(buttons=(1, 2)) -> bool:
    """任意鼠标键是否按下；buttons: 1 左键，2 右键，4 中键。"""
    if IS_WIN:
        try:
            import ctypes
            u = ctypes.WinDLL("user32")
            return any(u.GetAsyncKeyState(k) & 0x8000 for k in buttons)
        except Exception:  # noqa: BLE001
            return False
    if IS_MAC:
        try:
            from AppKit import NSEvent
            mask = NSEvent.pressedMouseButtons()
            return any((mask & 1 << (b - 1)) for b in buttons)
        except Exception:  # noqa: BLE001
            return False
    return False


def active_window_matches() -> bool:
    """当前前台窗口是否属于本应用（macOS 主要用 Qt 的 activeWindow 判断）。"""
    if IS_MAC:
        try:
            from AppKit import NSWorkspace
            app = NSWorkspace.sharedWorkspace().frontmostApplication()
            return bool(app and app.processIdentifier() == os.getpid())
        except Exception:  # noqa: BLE001
            return False
    return True


def is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        import psutil
        return psutil.pid_exists(pid) and psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except Exception:  # noqa: BLE001
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


def activate_pid(pid: int) -> bool:
    """把指定进程的窗口带到前台。"""
    if pid <= 0:
        return False
    if IS_MAC:
        try:
            from AppKit import NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            if app is None:
                return False
            return bool(app.activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps))
        except Exception:  # noqa: BLE001
            return False
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes
            u = ctypes.WinDLL("user32")
            found: list[int] = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def cb(hwnd, _lp):
                if not u.IsWindowVisible(hwnd):
                    return True
                title = ctypes.create_unicode_buffer(64)
                u.GetWindowTextW(hwnd, title, 64)
                if title.value.strip().lower() == "wisland":
                    found.append(hwnd)
                    return False
                return True

            u.EnumWindows(cb, 0)
            for hwnd in found:
                u.ShowWindow(hwnd, 9)
                u.SetForegroundWindow(hwnd)
            return bool(found)
        except Exception:  # noqa: BLE001
            return False
    return False


def bring_existing_to_front(pid: int = 0) -> bool:
    if activate_pid(pid):
        return True
    if IS_MAC:
        # 从脚本启动时进程名可能是 Python，按 bundle 再找一遍
        try:
            from AppKit import NSRunningApplication
            apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE_ID)
            if apps:
                from AppKit import NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps
                apps[0].activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps)
                return True
        except Exception:  # noqa: BLE001
            pass
    return False


# ---------------- 开机自启 ----------------

def launch_agent_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / LAUNCH_AGENT


def _mac_autostart_command() -> list[str]:
    root = _app_root()
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        # .app/Contents/MacOS/Wisland -> 找到 .app 本体
        for parent in exe.parents:
            if parent.suffix == ".app":
                return ["/usr/bin/open", "-a", str(parent)]
        return [str(exe)]
    venv_py = root / ".venv" / "bin" / "python"
    python = str(venv_py if venv_py.is_file() else Path(sys.executable))
    return [python, str(root / "run.pyw")]


def autostart_enabled() -> bool:
    if IS_WIN:
        return _win_autostart_enabled()
    if IS_MAC:
        plist = launch_agent_path()
        if not plist.is_file():
            return False
        try:
            data = plistlib.loads(plist.read_bytes())
            return data.get("Label") == BUNDLE_ID and data.get("ProgramArguments") == _mac_autostart_command()
        except Exception:  # noqa: BLE001
            return False
    return False


def set_autostart(on: bool) -> bool:
    if IS_WIN:
        return _win_set_autostart(on)
    if IS_MAC:
        plist = launch_agent_path()
        try:
            plist.parent.mkdir(parents=True, exist_ok=True)
            if on:
                data = {
                    "Label": BUNDLE_ID,
                    "ProgramArguments": _mac_autostart_command(),
                    "WorkingDirectory": str(_app_root()),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                    "LimitLoadToSessionType": "Aqua",
                    "ProcessType": "Interactive",
                    "StandardOutPath": str(_app_root() / "data" / "launchagent.out.log"),
                    "StandardErrorPath": str(_app_root() / "data" / "launchagent.err.log"),
                }
                plist.write_bytes(plistlib.dumps(data))
            else:
                if plist.exists():
                    plist.unlink()
            subprocess.run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}", str(plist)],
                           capture_output=True, timeout=5)
            return True
        except Exception:  # noqa: BLE001
            return False
    return False


def _win_autostart_enabled() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            return winreg.QueryValueEx(k, "wisland")[0].casefold() == _win_autostart_cmd().casefold()
    except OSError:
        return False


def _win_autostart_cmd() -> str:
    root = _app_root()
    pyw = root / "runtime" / "pythonw.exe"
    if pyw.is_file():
        return f'"{pyw}" -B "{root / "run.pyw"}"'
    wscript = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wscript.exe")
    return f'"{wscript}" "{root / "wisland.vbs"}"'


def _win_set_autostart(on: bool) -> bool:
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, "wisland", 0, winreg.REG_SZ, _win_autostart_cmd())
            elif _win_autostart_enabled():
                try:
                    winreg.DeleteValue(k, "wisland")
                except OSError:
                    pass
        return True
    except OSError:
        return False