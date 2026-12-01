#!/bin/bash
echo "=== 服务单元怎么配的输出 ==="
systemctl cat ashen-chat 2>/dev/null | grep -iE "StandardOutput|StandardError|ExecStart"
echo
echo "=== 发一个请求，看 print 会不会进 journal ==="
echo "现在时间: $(date '+%H:%M:%S')"
curl -s -X POST http://127.0.0.1:8801/mcp \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":999,"method":"tools/list","params":{}}' \
  --max-time 8 -o /dev/null
sleep 1
echo "--- 刚发的请求有没有留下 [mcp] 日志 ---"
sudo journalctl -u ashen-chat --since "1 minute ago" --no-pager -o cat 2>/dev/null | grep -E "\[mcp\]" | tail -5
echo "--- (如果上面是空的，说明 print 没进 journal) ---"
echo
echo "=== 部署的 server.py 里有没有 [mcp] 日志 ==="
grep -c '\[mcp\]' ~/ashen-chat/server.py
echo
echo "=== 服务实际在跑哪个文件 ==="
sudo ps aux | grep -E "python3.*ashen" | grep -v grep | head -2
