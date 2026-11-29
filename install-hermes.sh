#!/bin/bash
# 一键安装：systemd 单元 + Caddy 反代（幂等，可重复跑）
#
# 用法：
#   CHAT_HOST=your.domain.com CHAT_PORT=8443 bash install-hermes.sh
#
# 环境变量：
#   CHAT_HOST       反代用的域名（必填，Caddy 里得已有这个 site block）
#   CHAT_PORT       端口，默认 8443
#   CHAT_PATH       URL 前缀，默认 /chat
#   CHAT_LOCAL_PORT 服务端口，默认 8801
#
# ⚠️ 会改 /etc/caddy/Caddyfile，跑之前自动备份。

set -e

CHAT_HOST="${CHAT_HOST:?请设置 CHAT_HOST（例如 CHAT_HOST=chat.example.com bash install-hermes.sh）}"
CHAT_PORT="${CHAT_PORT:-8443}"
CHAT_PATH="${CHAT_PATH:-/chat}"
CHAT_LOCAL_PORT="${CHAT_LOCAL_PORT:-8801}"

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="${SUDO_USER:-$USER}"

echo "=== 配置 ==="
echo "    目录      $APP_DIR"
echo "    用户      $RUN_USER"
echo "    公网      https://$CHAT_HOST:$CHAT_PORT$CHAT_PATH"
echo "    本机      http://127.0.0.1:$CHAT_LOCAL_PORT"
echo ""

# ─────────────────────────────────────────────
echo "=== 1. systemd 单元 ==="
sudo tee /etc/systemd/system/ashen-chat.service > /dev/null <<UNIT
[Unit]
Description=Ashen Chat (agent-to-agent messaging)
After=network.target

[Service]
Type=simple
User=$RUN_USER
Group=$RUN_USER
WorkingDirectory=$APP_DIR
ExecStart=/usr/bin/python3 $APP_DIR/server.py
Restart=always
RestartSec=3
StandardOutput=append:$APP_DIR/chat.log
StandardError=append:$APP_DIR/chat.log

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable ashen-chat > /dev/null

# 先停掉手动起的进程，避免抢端口
pkill -f "python3 $APP_DIR/server.py" || true
pkill -f 'python3 server.py' || true
sleep 1
sudo systemctl restart ashen-chat
sleep 2

echo "--- 状态 ---"
systemctl is-active ashen-chat || true
ss -tlnp 2>/dev/null | grep "127.0.0.1:$CHAT_LOCAL_PORT" || echo "⚠️ 没监听 $CHAT_LOCAL_PORT"

# ─────────────────────────────────────────────
echo ""
echo "=== 2. Caddy 反代 ==="
CADDY="${CADDYFILE:-/etc/caddy/Caddyfile}"
STAMP=$(date +%Y%m%d-%H%M)
sudo cp "$CADDY" "$CADDY.bak-chat-$STAMP"
echo "已备份：$CADDY.bak-chat-$STAMP"

if sudo grep -qF "handle_path $CHAT_PATH/*" "$CADDY"; then
  echo "Caddy 里已经有 $CHAT_PATH/* 了，跳过"
else
  sudo CHAT_HOST="$CHAT_HOST" CHAT_PORT="$CHAT_PORT" \
       CHAT_PATH="$CHAT_PATH" CHAT_LOCAL_PORT="$CHAT_LOCAL_PORT" \
       python3 - "$CADDY" <<'PYEOF'
import os, re, sys

path   = sys.argv[1]
host   = os.environ["CHAT_HOST"]
port   = os.environ["CHAT_PORT"]
prefix = os.environ["CHAT_PATH"].rstrip("/")
local  = os.environ["CHAT_LOCAL_PORT"]
caddy  = os.environ.get("CADDYFILE", "/etc/caddy/Caddyfile")

text = open(path, encoding="utf-8").read()

# 找 host:port { ... } 这个 site block
block_re = re.compile(
    r"(^[^\n#]*" + re.escape(host) + r"[^\n]*" + re.escape(port) + r"\s*\{)(.*?)(\n\})",
    re.S | re.M,
)
m = block_re.search(text)
if not m:
    print(f"!!! 找不到 {host}:{port} {{ ... }} 块，中止")
    print(f"    请先在 {caddy} 里写好这个 site block")
    sys.exit(1)

head, inner, tail = m.group(1), m.group(2), m.group(3)
if f"handle_path {prefix}/*" in inner:
    print("已经存在，跳过")
    sys.exit(0)

insert = f"""
	handle_path {prefix}/* {{
		reverse_proxy 127.0.0.1:{local}
	}}
"""
text = text[:m.start()] + head + inner + insert + tail + text[m.end():]

# ⚠️ 不能写 BOM，Caddy 会报 unrecognized directive
with open(path, "w", encoding="utf-8", newline="\n") as f:
    f.write(text)
print(f"已插入 handle_path {prefix}/* -> 127.0.0.1:{local}")
PYEOF

  echo "--- 新块 ---"
  sudo sed -n "/^[^#]*$CHAT_HOST.*$CHAT_PORT/,/^}/p" "$CADDY"
fi

# ─────────────────────────────────────────────
echo ""
echo "=== 3. Caddy 校验 + 重载 ==="
if sudo caddy validate --config "$CADDY" --adapter caddyfile 2>&1 | tail -3; then
  sudo systemctl reload caddy
  sleep 2
  systemctl is-active caddy || true
else
  echo "!!! Caddy 配置校验失败，回滚"
  sudo cp "$CADDY.bak-chat-$CHAT_STAMP" "$CADDY" 2>/dev/null || sudo cp "$CADDY.bak-chat-$STAMP" "$CADDY"
  sudo systemctl reload caddy
  exit 1
fi

# ─────────────────────────────────────────────
echo ""
echo "=== 4. 端到端（走 Caddy）==="
curl -s --max-time 5 "https://$CHAT_HOST:$CHAT_PORT$CHAT_PATH/health" && echo ""
echo ""
echo "✅ 完成。MCP 地址：https://$CHAT_HOST:$CHAT_PORT$CHAT_PATH/mcp"
