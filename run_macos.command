#!/bin/bash
# 双击启动 Wisland（开发模式，使用项目内 .venv）
cd "$(dirname "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "还没有安装依赖，请先双击运行 setup_macos.sh（或在终端执行 bash setup_macos.sh）"
  read -r -p "按回车退出..." _
  exit 1
fi
exec ".venv/bin/python" run.pyw "$@"