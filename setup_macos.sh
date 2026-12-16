#!/bin/bash
# Wisland macOS 一键安装 / 启动脚本
set -e
cd "$(dirname "$0")"

PY="${PYTHON_BIN:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "找不到 python3。请先安装 Python 3.10 或更高版本（https://www.python.org/downloads/macos/）"
  exit 1
fi
if ! "$PY" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'; then
  echo "Python 版本过低，需要 3.10 或更高版本。当前：$("$PY" --version)"
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo ">>> 创建虚拟环境 .venv"
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install --upgrade pip
echo ">>> 安装 macOS 依赖（首次需要几分钟）"
pip install -r requirements-macos.txt

chmod +x run_macos.command 2>/dev/null || true
python packaging/build_macos_app.py

echo ""
echo "安装完成。"
echo "启动方式："
echo "  1) 双击 dist/Wisland.app（推荐，会作为菜单栏 / 灵动岛应用运行）"
echo "  2) 或双击项目目录里的 run_macos.command"
echo ""
echo "首次启动请到菜单栏的 wisland 图标 → macOS 权限，按提示授予：屏幕录制、辅助功能、麦克风。"