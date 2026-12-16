# -*- coding: utf-8 -*-
"""在 macOS 上生成 dist/Wisland.app（原生 .app 包裹，LSUIElement=true 不占 Dock）。"""
from __future__ import annotations

import os
import shutil
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLIST_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Wisland</string>
  <key>CFBundleDisplayName</key><string>Wisland</string>
  <key>CFBundleIdentifier</key><string>com.wisland.macos</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundleExecutable</key><string>Wisland</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>LSUIElement</key><true/>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSPrincipalClass</key><string>NSApplication</string>
  <key>NSMicrophoneUsageDescription</key><string>Wisland 使用麦克风进行实时字幕识别。</string>
  <key>NSAppleEventsUsageDescription</key><string>Wisland 读取 Spotify / 音乐 App 的播放状态并控制播放。</string>
  <key>NSHumanReadableCopyright</key><string>Wisland</string>
</dict>
</plist>
"""


def main() -> int:
    app = ROOT / "dist" / "Wisland.app"
    contents = app / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    if app.exists():
        shutil.rmtree(app)
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)
    (contents / "Info.plist").write_text(PLIST_TEMPLATE, encoding="utf-8")

    py = ROOT / ".venv" / "bin" / "python"
    if not py.exists():
        py = Path(sys.executable)
    launcher = macos / "Wisland"
    launcher.write_text(
        "#!/bin/bash\n"
        f'cd "{ROOT}"\n'
        'export WISLAND_APP=1\n'
        f'exec "{py}" "{ROOT / "run.pyw"}" "$@"\n',
        encoding="utf-8",
    )
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    print(f"已生成 {app}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())