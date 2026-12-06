#!/usr/bin/env bash
# Aura Margin · macOS / Linux 启动脚本
set -euo pipefail
cd "$(dirname "$0")/backend"

if ! command -v python3 >/dev/null 2>&1; then
  echo "需要 Python 3.11+：先安装 python3（python.org 或 brew install python），再运行 bash start.sh"
  exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
  echo "首次启动：创建虚拟环境并安装依赖，需要联网，大约一分钟…"
  python3 -m venv .venv
  ./.venv/bin/python -m pip install --upgrade pip
  ./.venv/bin/python -m pip install -r requirements.txt
fi

exec ./.venv/bin/python run.py
