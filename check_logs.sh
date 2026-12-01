#!/bin/bash
# 查两个问题：
#   1. Caddy 有没有收到 /mcp 请求
#   2. ashen-chat 有没有处理过 MCP 请求
echo "=== Caddy 最近日志里跟 mcp 有关的 ==="
sudo journalctl -u caddy --since "1 hour ago" --no-pager 2>/dev/null | grep -i "mcp" | tail -15
echo
echo "=== Caddy 日志总行数（1小时）==="
sudo journalctl -u caddy --since "1 hour ago" --no-pager 2>/dev/null | wc -l
echo
echo "=== ashen-chat 有没有 print 输出 ==="
sudo journalctl -u ashen-chat --since "1 hour ago" --no-pager 2>/dev/null | grep -vE "systemd|Started|Stopp|Deactiv|Consumed" | tail -20
echo
echo "=== Caddy 访问日志文件在哪 ==="
ls -la /var/log/caddy/ 2>/dev/null | head -5
