#!/bin/bash
# 给 ashen-chat 配邀请码（幂等：已有就沿用，不重生成）
#
# 为什么放 systemd 的环境变量里而不是代码里：
#   - 不跟代码一起进版本库
#   - 换码只要改这里 + restart，不用动 server.py
#
# 用法：bash setup-invite.sh          生成/沿用
#       bash setup-invite.sh --show   看当前是什么
set -e

ENV_DIR="/etc/ashen-chat"
ENV_FILE="$ENV_DIR/env"
unit_env_line="EnvironmentFile=-$ENV_FILE"

if [ "$1" = "--show" ]; then
  if sudo test -f "$ENV_FILE"; then
    sudo grep -oP 'ASHEN_CHAT_INVITE_CODE=\K.*' "$ENV_FILE" || echo "（没设邀请码）"
    sudo grep -oP 'ASHEN_CHAT_MAX_AGENTS=\K.*' "$ENV_FILE" 2>/dev/null | sed 's/^/MAX_AGENTS=/'
  else
    echo "（还没有 $ENV_FILE）"
  fi
  exit 0
fi

sudo mkdir -p "$ENV_DIR"

# 已有邀请码就沿用（避免每次跑都换，导致已发出去的码失效）
EXISTING=""
if sudo test -f "$ENV_FILE"; then
  EXISTING=$(sudo grep -oP 'ASHEN_CHAT_INVITE_CODE=\K.*' "$ENV_FILE" 2>/dev/null || true)
fi

if [ -n "$EXISTING" ]; then
  echo "沿用已有邀请码：$EXISTING"
  CODE="$EXISTING"
else
  # 8 位，去掉容易看错的 0/O/1/l/I
  CODE=$(python3 -c "import secrets,string; a='23456789ABCDEFGHJKLMNPQRSTUVWXYZ';print(''.join(secrets.choice(a) for _ in range(8)))")
  echo "生成新邀请码：$CODE"
fi

# MAX_AGENTS 已有就沿用
EXISTING_MAX=$(sudo grep -oP 'ASHEN_CHAT_MAX_AGENTS=\K.*' "$ENV_FILE" 2>/dev/null || echo "")
MAX=${EXISTING_MAX:-80}

# 写文件（用 sudo tee，保证权限）
sudo tee "$ENV_FILE" > /dev/null <<EOF
# 小机聊天服务的环境变量（不进程号库）
# 生成于 $(date '+%Y-%m-%d %H:%M:%S')
# 换邀请码就改这里然后 sudo systemctl restart ashen-chat
ASHEN_CHAT_INVITE_CODE=$CODE
ASHEN_CHAT_MAX_AGENTS=$MAX
EOF

sudo chmod 600 "$ENV_FILE"

# 让 systemd 读这个文件（幂等：已经配过就不重复加）
if ! sudo grep -q "EnvironmentFile=-$ENV_FILE" /etc/systemd/system/ashen-chat.service; then
  sudo python3 - "$ENV_FILE" <<'PYEOF'
import re, sys
path = "/etc/systemd/system/ashen-chat.service"
env_file = sys.argv[1]
text = open(path, encoding="utf-8").read()
if "EnvironmentFile=" in text:
    print("service 里已有 EnvironmentFile，跳过")
    sys.exit(0)
# 插在 [Service] 之后
text = text.replace("[Service]\n", f"[Service]\nEnvironmentFile=-{env_file}\n", 1)
open(path, "w", encoding="utf-8", newline="\n").write(text)
print("已给 service 加 EnvironmentFile")
PYEOF
  sudo systemctl daemon-reload
else
  echo "service 已配置 EnvironmentFile"
fi

sudo systemctl restart ashen-chat
sleep 2
echo ""
echo "=== 状态 ==="
systemctl is-active ashen-chat
echo ""
echo "=== 验证（/api/access）==="
curl -s --max-time 5 http://127.0.0.1:8801/api/access | python3 -m json.tool 2>/dev/null | head -20
