# Wisland（macOS 原生版）

贴在屏幕边缘的灵动岛式桌面助手：液态玻璃外观、媒体控制、天气 / 股票、代理控制、剪贴板历史、暂存架、下载进度、消息预览、实时字幕与单词本。本仓库是 **macOS 原生移植版**（PySide6 + PyObjC / Quartz / AppKit / CoreAudio），与 Windows 版分开维护。

## 安装（macOS 12 及以上，Apple Silicon / Intel 均可）

1. 安装 Python 3.10 或更高版本（python.org 安装包，或 `brew install python`）。
2. 打开「终端」，进入项目目录并运行：

   ```bash
   cd wisland-macos
   bash setup_macos.sh
   ```

   脚本会创建 `.venv`、安装 `requirements-macos.txt` 里的依赖，并生成 `dist/Wisland.app`。
3. 启动方式（任选）：
   - 双击 `dist/Wisland.app`（推荐，不占用 Dock，以菜单栏 accessory 方式运行）
   - 或双击项目目录里的 `run_macos.command`
   - 或在终端执行 `.venv/bin/python run.pyw`

也可以把 `dist/Wisland.app` 拖进「应用程序」文件夹。移动项目目录后请重新运行一次 `setup_macos.sh`（或重新生成 app），因为 `.app` 内的启动脚本指向项目路径。

## 首次启动：授予权限

启动后会在屏幕边缘出现灵动岛，菜单栏出现 wisland 图标。右键灵动岛 → **macOS 权限**，按需授予：

- **屏幕录制**：液态玻璃 / 毛玻璃背景需要截取自身窗口下方的桌面画面（Quartz `CGWindowListCreateImage`）。未授权时界面仍会显示，但背景为半透明纯色。
- **辅助功能**：全局滚轮切换收起视图、穿透模式下的右键菜单、全局热键、剪贴板粘贴（模拟 ⌘V）。
- **麦克风**：实时字幕。
- **自动化**：控制 Spotify / Apple Music 播放时，系统会弹出一次「自动化」授权。

授权后如未立即生效，请退出并重新启动 Wisland。

## 功能与 macOS 实现

| 功能 | macOS 实现 |
| --- | --- |
| 悬浮灵动岛 / 跨全屏空间 | `NSWindow` 悬浮层级 + `CanJoinAllSpaces` / `FullScreenAuxiliary`，隐藏 Dock 图标 (`LSUIElement` / accessory) |
| 液态玻璃背景 | Quartz `CGWindowListCreateImage(kCGWindowListOptionOnScreenBelowWindow)` 只抓自身窗口下方的画面，排除自身；后台线程抓取 + 模糊 |
| 窗口点击穿透 | `NSWindow.setIgnoresMouseEvents`，穿透时由 `NSEvent` 全局监听响应右键菜单 |
| 全局热键 / 滚轮 | `NSEvent.addGlobalMonitorForEventsMatchingMask`（需辅助功能权限） |
| 音量 | CoreAudio `AudioObjectGetPropertyData/SetPropertyData` 读写默认输出设备音量与静音 |
| 屏幕亮度 | CoreDisplay 读写内置屏幕亮度（外接显示器通常不支持） |
| Wi-Fi / 蓝牙 | `networksetup` 读取 Wi-Fi 状态；IOBluetooth 读写蓝牙开关；不可用时打开系统设置 |
| 窗口切换 / 全屏检测 | Quartz 窗口列表 + Accessibility API 关闭窗口，`NSRunningApplication` 激活应用 |
| 音乐媒体 | AppleScript 接入 Spotify 与 Apple Music，支持播放 / 暂停 / 上一首 / 下一首 / 拖动进度 |
| 消息提醒 | 读取 Apple Mail `.emlx` 与 Thunderbird 邮箱文件变化作为邮件提醒兜底；保留消息页与收起态预览 |
| 下载进度 | 监视 Chrome / Edge / Brave / Vivaldi / Opera / Arc / 夸克等 Chromium 浏览器 History 下载表，以及 `~/Downloads` 里的临时下载文件 |
| 代理控制 | 自动发现 Clash Verge / Clash for Windows / Mihomo Party / Clash Nyanpasu / FlClash / Stash 的配置目录与控制器端口，通过 mihomo 控制 API 切换模式 / 节点 / TUN / 测速；系统代理通过 `networksetup` 读写，读取用 `scutil --proxy` |
| 剪贴板历史 | Qt 剪贴板监听 + 模拟 ⌘V 粘贴 |
| 天气 / 股票 | Open-Meteo / OpenWeather / 腾讯行情（与平台无关） |
| 实时字幕 / 单词本 | sherpa-onnx + SoundCard 麦克风采集（macOS 默认音频源为麦克风），AnkiConnect 同步 |
| 图标 | 内置 Material Symbols Rounded 子集字体（`wisland/assets/MaterialSymbolsRounded.ttf`），无需安装 Segoe Fluent Icons |
| 字体 | 优先加载 `~/Library/Fonts/原神汉字+Whimscape桌面字体.ttf`（可用 `WISLAND_FONT` 覆盖），否则回退苹方 PingFang SC / SF Pro |

## 已知边界

- 浏览器内网页播放器（YouTube / B 站等）的媒体会话未接入 macOS 版；目前只支持 Spotify 与 Apple Music。
- macOS 系统通知中心数据库受 TCC 保护，不读取微信 / QQ 等第三方通知；消息页与预览仍可用于邮件提醒。
- Safari 下载没有接入 Chromium History 监视（仅监视 `~/Downloads` 里的临时文件后缀）。
- 穿透模式下的右键、全局热键 / 滚轮需要「辅助功能」权限；没有权限时窗口内交互仍正常。
- 本仓库在 Windows 环境下完成开发与静态 / 单元测试，**PyObjC / Quartz 相关路径尚未在真实 Mac 上运行验证**；如首次运行遇到平台 API 报错，请附上 `data/wisland.log` 反馈。
- 实时字幕的中文 / 日文模型体积较大，首次使用时会自动下载到 `models/`；不使用实时字幕时可以忽略。

## 开发与测试

```bash
# 运行逻辑测试（离屏 Qt）
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -p "test_*.py"
```

项目结构：

```
wisland/
  app.py                 入口：服务、页面、托盘菜单、生命周期
  core/                  配置、后台线程、跨平台基础工具（platform.py）
  platform/macos/        macOS 原生层：window / system / audio / media / permissions / capture
  services/              业务服务（clash / downloads / clipboard / weather ...，按平台分发）
  ui/                    灵动岛窗口、液态玻璃绘制、页面与控件
  assets/                内置 Material Symbols Rounded 子集字体
requirements-macos.txt   macOS 依赖
setup_macos.sh           一键安装脚本
run_macos.command        开发模式启动器
packaging/build_macos_app.py  生成 dist/Wisland.app
```