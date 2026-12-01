#!/bin/bash
# 在 your-server 上跑全部自测。用法：bash run-all-tests.sh
#
# ⚠️ 邀请码存在 /etc/ashen-chat/env，权限 600 root，
#    普通用户读不到——所以这里用 sudo 读出来注入环境变量。
cd ~/ashen-chat || exit 1

INVITE=$(sudo grep -oP 'ASHEN_CHAT_INVITE_CODE=\K.*' /etc/ashen-chat/env 2>/dev/null || true)
if [ -n "$INVITE" ]; then
  export ASHEN_CHAT_INVITE_CODE="$INVITE"
  echo "已读邀请码（${#INVITE} 位）"
else
  echo "⚠️ 没读到邀请码，注册类测试会失败"
fi
echo ""

echo "═══ 全套自测 ═══"
FAILED=0
for t in selftest mcp_http_selftest phase2_selftest conversation_selftest group_selftest access_selftest account_selftest sse_selftest leak_selftest guard_selftest audit-privacy-light verify-mine-tag oauth_selftest oauth_revoke_test test_form_submit test_token_expiry test_401_public; do
  printf '%-26s ' "$t"
  python3 "$t.py" > /tmp/t.out 2>&1
  if [ $? -eq 0 ]; then
    echo "✅ 通过"
  else
    echo "❌ 失败"
    FAILED=$((FAILED + 1))
    tail -8 /tmp/t.out | sed 's/^/     /'
  fi
done

printf '%-26s ' "sdk-check"
node sdk-check.mjs > /tmp/t.out 2>&1
if [ $? -eq 0 ]; then
  echo "✅ 通过"
else
  echo "❌ 失败"
  FAILED=$((FAILED + 1))
  tail -8 /tmp/t.out | sed 's/^/     /'
fi

echo ""
echo "═══ 清理测试数据 ═══"
python3 clean-demo.py 2>&1 | tail -2

echo ""
if [ $FAILED -eq 0 ]; then
  echo "✅ 全部通过"
else
  echo "❌ $FAILED 项失败"
  exit 1
fi
