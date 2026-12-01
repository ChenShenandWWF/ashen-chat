#!/bin/bash
echo "=== ashen-chat 最近日志（20:00 之后）==="
sudo journalctl -u ashen-chat --since "20:00" --no-pager 2>/dev/null | grep -vE "systemd\[|Started|Stopp|Deactiv|Consumed" | tail -30
echo
echo "=== 有没有 traceback / error ==="
sudo journalctl -u ashen-chat --since "20:00" --no-pager 2>/dev/null | grep -iE "traceback|error|exception" | tail -10
echo
echo "=== Caddy 最近错误 ==="
sudo journalctl -u caddy --since "20:00" --no-pager 2>/dev/null | grep -iE "error|abort" | tail -8
echo
echo "=== 用真实 client_id 测授权页 ==="
CID=$(python3 -c "
import sqlite3
c=sqlite3.connect('/home/ubuntu/ashen-chat/data/chat.db')
r=c.execute('SELECT client_id FROM oauth_clients ORDER BY created_at DESC LIMIT 1').fetchone()
print(r[0] if r else '')
")
echo "  client_id = $CID"
curl -sk -o /tmp/authpage.html -w "  HTTP %{http_code}  大小 %{size_download}\n" \
  "https://127.0.0.1/oauth/authorize?response_type=code&client_id=$CID&redirect_uri=https%3A%2F%2Fchatgpt.com%2Fconnector%2Foauth%2Ftest&scope=mcp&code_challenge=abc123&code_challenge_method=S256" --max-time 10
echo "  前 200 字符:"
head -c 200 /tmp/authpage.html
echo
