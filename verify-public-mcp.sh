#!/bin/bash
# 验证公网路径 https://YOUR_HOST:8443/chat/mcp 能跑 MCP
set -e
cd ~/ashen-chat
TOK=$(cat ~/.secrets/ashen-chat.token)

echo "=== 1. POST /chat/mcp initialize ==="
curl -s --max-time 10 -X POST https://YOUR_HOST:8443/chat/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
echo ""

echo "=== 2. POST /chat/mcp tools/list ==="
curl -s --max-time 10 -X POST https://YOUR_HOST:8443/chat/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | head -c 300
echo ""

echo "=== 3. POST /chat/mcp tools/call chat_me（带 token）==="
curl -s --max-time 10 -X POST https://YOUR_HOST:8443/chat/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H "Authorization: Bearer $TOK" \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"chat_me","arguments":{}}}'
echo ""
