#!/usr/bin/env bash
# 停止占用端口的 Aura Margin（默认 17860）
set -u
PORT="${AURA_MARGIN_PORT:-17860}"
if command -v lsof >/dev/null 2>&1; then
  PIDS="$(lsof -ti tcp:"$PORT" || true)"
  if [ -z "$PIDS" ]; then
    echo "Aura Margin 没有在端口 $PORT 上运行。"
    exit 0
  fi
  # shellcheck disable=SC2086
  kill $PIDS
  echo "已停止：$PIDS"
  exit 0
fi
echo "没有 lsof；请在启动窗口按 Ctrl+C 停止。"
