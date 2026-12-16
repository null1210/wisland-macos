# -*- coding: utf-8 -*-
"""macOS 原生媒体会话：通过 AppleScript 接入 Spotify 与 Apple Music（Music.app）。

相比轮询系统私有框架，AppleScript 是 Apple 官方自动化接口，稳定且能拿到播放进度；
首次使用时 macOS 会弹出「自动化」授权提示。浏览器内网页播放器未接入时返回空会话。
"""
from __future__ import annotations

import subprocess
import threading
import time
import traceback

from PySide6 import QtCore, QtGui

from wisland.core.config import cfg

POLL_S = 0.8
SEP = "\x1f"


def _empty_state() -> dict:
    return {
        "has_session": False, "app_id": "", "app_name": "", "title": "", "artist": "",
        "album": "", "playing": False, "position": 0.0, "duration": 0.0,
        "stamp": time.monotonic(), "can_prev": False, "can_next": False, "song_id": "", "source": "",
    }


def _osa(script: str, timeout: float = 4.0) -> str:
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            return ""
        return (r.stdout or "").strip()
    except Exception:  # noqa: BLE001
        return ""


def _read_spotify() -> dict | None:
    script = """
if application "Spotify" is running then
  tell application "Spotify"
    set st to player state as string
    if st is "stopped" then return "STATE" & (ASCII character 31) & "stopped"
    set t to current track
    return "TRACK" & (ASCII character 31) & st & (ASCII character 31) & ¬
      (name of t) & (ASCII character 31) & (artist of t) & (ASCII character 31) & ¬
      (album of t) & (ASCII character 31) & (duration of t) & (ASCII character 31) & ¬
      (player position as string) & (ASCII character 31) & (artwork url of t)
  end tell
end if
return ""
"""
    out = _osa(script)
    if not out:
        return None
    parts = out.split(SEP)
    if len(parts) < 2 or parts[0] == "STATE":
        return None
    if parts[1] == "stopped":
        return None
    if len(parts) < 8:
        return None
    _, state, title, artist, album, dur_ms, pos, artwork = parts[:8]
    try:
        duration = float(dur_ms or 0) / 1000.0
    except ValueError:
        duration = 0.0
    try:
        position = float(pos or 0)
    except ValueError:
        position = 0.0
    return {
        "app_id": "spotify.mac", "app_name": "Spotify", "title": title, "artist": artist,
        "album": album, "playing": state == "playing", "position": position, "duration": duration,
        "can_prev": True, "can_next": True, "song_id": f"{title}-{artist}",
        "source": "applescript", "cover": artwork or "",
    }


def _read_music() -> dict | None:
    script = """
if application "Music" is running then
  tell application "Music"
    set st to player state as string
    if st is "stopped" then return "STATE" & (ASCII character 31) & "stopped"
    set t to current track
    return "TRACK" & (ASCII character 31) & st & (ASCII character 31) & ¬
      (name of t) & (ASCII character 31) & (artist of t) & (ASCII character 31) & ¬
      (album of t) & (ASCII character 31) & (duration of t) & (ASCII character 31) & ¬
      (player position as string)
  end tell
end if
return ""
"""
    out = _osa(script)
    if not out:
        return None
    parts = out.split(SEP)
    if len(parts) < 2 or parts[0] == "STATE":
        return None
    if parts[1] == "stopped" or len(parts) < 7:
        return None
    _, state, title, artist, album, dur_s, pos = parts[:7]
    try:
        duration = float(dur_s or 0)
    except ValueError:
        duration = 0.0
    try:
        position = float(pos or 0)
    except ValueError:
        position = 0.0
    return {
        "app_id": "music.mac", "app_name": "音乐", "title": title, "artist": artist,
        "album": album, "playing": state == "playing", "position": position, "duration": duration,
        "can_prev": True, "can_next": True, "song_id": f"{title}-{artist}",
        "source": "applescript", "cover": "",
    }


def _running_names() -> set[str]:
    out = set()
    try:
        import psutil
        for p in psutil.process_iter(["name"]):
            out.add((p.info.get("name") or "").lower())
    except Exception:  # noqa: BLE001
        pass
    return out


def _download_cover(url: str):
    if not url:
        return None
    try:
        import httpx
        r = httpx.get(url, timeout=8, follow_redirects=True)
        r.raise_for_status()
        img = QtGui.QImage.fromData(r.content)
        return None if img.isNull() else img
    except Exception:  # noqa: BLE001
        return None


class MediaService(QtCore.QObject):
    changed = QtCore.Signal(dict)
    cover_changed = QtCore.Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state: dict = _empty_state()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._track_key = None
        self._last_emit = None
        self._last_cover_url = None
        self._active_app = ""

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wisland-media", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None

    def _run(self):
        while not self._stop.is_set():
            try:
                self._poll()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            self._stop.wait(POLL_S)

    def _poll(self):
        names = _running_names()
        st = None
        app = ""
        if "spotify" in names:
            st = _read_spotify()
            app = "spotify.mac" if st else ""
        if st is None and ("music" in names or "itunes" in names):
            st = _read_music()
            app = "music.mac" if st else ""
        if st is None:
            self._publish(_empty_state())
            return
        st["stamp"] = time.monotonic()
        self._active_app = app
        self._publish(st)
        key = st.get("song_id")
        if key != self._track_key:
            self._track_key = key
            url = st.get("cover") or ""
            self._last_cover_url = url
            img = _download_cover(url) if url else None
            self.cover_changed.emit(img)

    def _publish(self, st: dict, force: bool = False):
        cmp = {k: v for k, v in st.items() if k not in ("stamp", "position")}
        prev = self.state
        drift = False
        if prev.get("has_session") and st.get("has_session"):
            expect = prev.get("position", 0.0)
            if prev.get("playing"):
                expect += st["stamp"] - prev.get("stamp", st["stamp"])
            drift = abs(expect - st["position"]) > 1.5
        self.state = st
        if force or drift or cmp != self._last_emit:
            self._last_emit = cmp
            self.changed.emit(dict(st))

    # ---------------- 控制 ----------------
    def _run_async(self, script: str):
        def work():
            _osa(script, 3.0)
            time.sleep(0.12)
            if not self._stop.is_set():
                try:
                    self._poll()
                except Exception:  # noqa: BLE001
                    pass
        threading.Thread(target=work, name="wisland-media-cmd", daemon=True).start()

    def _cmd(self, verb: str):
        app = self._active_app or ("spotify.mac" if "spotify.mac" in str(self.state.get("app_id")) else "music.mac")
        target = "Spotify" if app == "spotify.mac" else "Music"
        self._run_async(f'tell application "{target}" to {verb}')

    def play_pause(self):
        self._cmd("playpause")

    def next(self):
        self._cmd("next track")

    def prev(self):
        self._cmd("previous track")

    def seek(self, seconds: float):
        target = "Spotify" if self._active_app == "spotify.mac" else "Music"
        pos = max(0.0, float(seconds))
        self._run_async(f'tell application "{target}" to set player position to {pos:.3f}')