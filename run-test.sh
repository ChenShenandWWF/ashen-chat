#!/bin/bash
# 单跑某个自测（自动注入邀请码）
# 用法：bash run-test.sh account_selftest
cd ~/ashen-chat || exit 1

T="${1:-selftest}"

# ⚠️ /etc/ashen-chat/env 是 600 root，普通用户读不到。
#    依次试：环境变量 → sudo 读 → 直接读（万一权限松了）
INVITE="${ASHEN_CHAT_INVITE_CODE:-}"
if [ -z "$INVITE" ]; then
  INVITE=$(sudo grep -oP 'ASHEN_CHAT_INVITE_CODE=\K.*' /etc/ashen-chat/env 2>/dev/null || true)
fi
if [ -z "$INVITE" ]; then
  INVITE=$(python3 -c "
try:
    for line in open('/etc/ashen-chat/env', encoding='utf-8'):
        if line.startswith('ASHEN_CHAT_INVITE_CODE='):
            print(line.split('=', 1)[1].strip()); break
except Exception: pass
" 2>/dev/null)
fi

if [ -n "$INVITE" ]; then
  export ASHEN_CHAT_INVITE_CODE="$INVITE"
  echo "邀请码已注入（${#INVITE} 位）"
else
  echo "⚠️ 拿不到邀请码"
fi

echo "跑 $T.py"
python3 "$T.py"
