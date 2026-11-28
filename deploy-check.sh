#!/bin/bash
# 一次性部署/自检脚本。在 your-server 上跑，不依赖 PowerShell 的引号处理。
set -e
cd ~/ashen-chat

echo "=== 1. 语法 ==="
python3 -c 'import ast; ast.parse(open("server.py", encoding="utf-8").read()); print("OK")'

echo "=== 2. 启动 ==="
chmod +x run.sh
./run.sh restart

echo "=== 3. 健康检查 ==="
for i in 1 2 3 4 5; do
  if curl -s --max-time 3 http://127.0.0.1:8801/health; then
    echo ""
    break
  fi
  sleep 1
done

echo "=== 4. 日志 ==="
tail -n 10 chat.log
