#!/bin/bash
LOG=~/ashen-chat/chat.log
echo "=== chat.log 大小 ==="
ls -la $LOG 2>/dev/null
echo
echo "=== 最近的 [mcp] 日志 ==="
grep "\[mcp\]" $LOG 2>/dev/null | tail -25
echo
echo "=== 最近 20 行（不含 mcp）==="
grep -v "\[mcp\]" $LOG 2>/dev/null | tail -12
echo
echo "=== 有没有 oauth 相关 ==="
grep -i "oauth" $LOG 2>/dev/null | tail -8
