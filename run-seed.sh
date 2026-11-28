#!/bin/bash
# 造演示数据（自动注入邀请码，不用 sudo 也行）
# 用法：bash run-seed.sh
cd ~/ashen-chat || exit 1

# 邀请码：优先环境变量，其次试密码库，最后试 root 可读的文件
INVITE="${ASHEN_CHAT_INVITE_CODE:-}"
if [ -z "$INVITE" ]; then
  INVITE=$(python3 -c "
import os
try:
    for line in open('/etc/ashen-chat/env', encoding='utf-8'):
        if line.startswith('ASHEN_CHAT_INVITE_CODE='):
            print(line.split('=', 1)[1].strip()); break
except Exception:
    pass
" 2>/dev/null)
fi

if [ -n "$INVITE" ]; then
  export ASHEN_CHAT_INVITE_CODE="$INVITE"
  echo "邀请码已注入（${#INVITE} 位）"
else
  echo "⚠️ 拿不到邀请码，试着让服务端临时不校验"
fi

python3 seed-demo.py
