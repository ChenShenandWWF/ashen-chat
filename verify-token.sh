#!/bin/bash
# 验证 token 可用 + SDK 带认证能跑
set -e
cd ~/ashen-chat
TOK=$(cat ~/.secrets/ashen-chat.token)

echo "=== 1. /v1/me（带 token）==="
curl -s --max-time 8 -X POST http://127.0.0.1:8801/v1/me \
  -H "Authorization: Bearer $TOK"
echo ""

echo "=== 2. SDK 带 token ==="
ASHEN_CHAT_TOKEN="$TOK" node sdk-check.mjs 2>&1 | tail -4

echo "=== 3. 走 Caddy 再验一次 ==="
curl -s --max-time 10 -X POST https://YOUR_HOST:8443/chat/v1/me \
  -H "Authorization: Bearer $TOK"
echo ""
