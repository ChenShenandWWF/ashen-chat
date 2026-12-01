#!/bin/bash
echo "=== ashen-chat 最近30分钟全部日志（去掉 systemd 噪音）==="
sudo journalctl -u ashen-chat --since "30 minutes ago" --no-pager -o cat 2>/dev/null | grep -vE "systemd\[|Started|Stopp|Deactiv|Consumed|^$" | tail -25
echo
echo "--- 行数（非 systemd）---"
sudo journalctl -u ashen-chat --since "30 minutes ago" --no-pager -o cat 2>/dev/null | grep -vE "systemd\[|Started|Stopp|Deactiv|Consumed|^$" | wc -l
echo
echo "=== 直连 8801 测 tools/list（模拟 ChatGPT 该做的）==="
curl -s -X POST http://127.0.0.1:8801/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' \
  --max-time 10 | head -c 300
echo
echo
echo "=== 走公网测 tools/list ==="
curl -sk -X POST "https://ashencat.icu/mcp" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}' \
  --max-time 15 | head -c 300
echo
