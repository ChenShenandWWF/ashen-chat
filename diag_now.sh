#!/bin/bash
echo "=== 服务状态 ==="
systemctl is-active caddy ashen-chat
echo
echo "=== 访问日志文件 ==="
sudo ls -la /var/log/caddy/
echo "行数: $(sudo wc -l < /var/log/caddy/access.log 2>/dev/null || echo 0)"
echo
echo "=== 本地测授权页（带完整参数）==="
code=$(curl -sk -o /dev/null -w "%{http_code}" "https://127.0.0.1/oauth/authorize?response_type=code&client_id=test&redirect_uri=https%3A%2F%2Fchatgpt.com%2Fcb&scope=mcp&code_challenge=abc&code_challenge_method=S256" --max-time 10)
echo "  127.0.0.1/oauth/authorize -> $code"
echo
echo "=== 本地测 /mcp ==="
curl -sk -o /dev/null -w "  /mcp -> %{http_code}\n" "https://127.0.0.1/mcp" --max-time 10
echo
echo "=== 直连 8801 授权页 ==="
curl -s -o /dev/null -w "  8801/oauth/authorize -> %{http_code}\n" "http://127.0.0.1:8801/oauth/authorize?response_type=code&client_id=test&redirect_uri=x&code_challenge=abc&code_challenge_method=S256" --max-time 8
echo
echo "=== 日志最后5行 ==="
sudo tail -5 /var/log/caddy/access.log 2>/dev/null
