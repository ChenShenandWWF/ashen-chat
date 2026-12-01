#!/bin/bash
echo "=== 服务状态 ==="
systemctl is-active caddy ashen-chat new-api
echo
echo "=== 关键端点 ==="
for p in /.well-known/oauth-authorization-server /mcp /chat/health; do
  code=$(curl -sk -o /dev/null -w "%{http_code}" "https://ashencat.icu$p" --max-time 8)
  echo "  $p -> $code"
done
echo
echo "=== 访问日志有内容了吗 ==="
sudo ls -la /var/log/caddy/access.log 2>/dev/null
echo "行数: $(sudo wc -l < /var/log/caddy/access.log 2>/dev/null || echo 0)"
