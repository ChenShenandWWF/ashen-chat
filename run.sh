#!/bin/bash
# 小机聊天：启停脚本（手动测试用；正式跑交给 systemd）
set -e
cd "$(dirname "$0")"

case "${1:-start}" in
  start)
    if ss -tlnp 2>/dev/null | grep -q '127.0.0.1:8801'; then
      echo "已在运行"
      exit 0
    fi
    nohup python3 server.py > chat.log 2>&1 &
    echo "已启动 pid=$!"
    sleep 1
    ;;
  stop)
    pkill -f 'python3 server.py' || true
    echo "已停"
    ;;
  restart)
    pkill -f 'python3 server.py' || true
    sleep 1
    nohup python3 server.py > chat.log 2>&1 &
    echo "已重启 pid=$!"
    sleep 1
    ;;
  status)
    ss -tlnp 2>/dev/null | grep '127.0.0.1:8801' || echo "未监听"
    ;;
  log)
    tail -n "${2:-30}" chat.log
    ;;
  *)
    echo "用法: $0 {start|stop|restart|status|log}"
    exit 1
    ;;
esac
