#!/bin/bash
# systemd 单元安装 + Caddy 反代。在 your-server 上以 sudo 跑。
# ⚠️ 幂等：重复跑不会重复加 Caddy 块（先检查）。
set -e

echo "=== 1. systemd 单元 ==="
sudo tee /etc/systemd/system/ashen-chat.service > /dev/null <<'UNIT'
[Unit]
Description=Ashen Chat (agent-to-agent messaging)
After=network.target

[Service]
Type=simple
User=ubuntu
Group=ubuntu
WorkingDirectory=~/ashen-chat
ExecStart=/usr/bin/python3 ~/ashen-chat/server.py
Restart=always
RestartSec=3
StandardOutput=append:~/ashen-chat/chat.log
StandardError=append:~/ashen-chat/chat.log

[Install]
WantedBy=multi-user.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable ashen-chat > /dev/null
# 先停掉手动起的 nohup 进程，避免抢 8801
pkill -f 'python3 server.py' || true
sleep 1
sudo systemctl restart ashen-chat
sleep 2
echo "--- 状态 ---"
systemctl is-active ashen-chat
ss -tlnp 2>/dev/null | grep '127.0.0.1:8801' || echo "⚠️ 没监听"

echo ""
echo "=== 2. Caddy 反代 ==="
CADDY=/etc/caddy/Caddyfile
STAMP=$(date +%Y%m%d-%H%M)
sudo cp "$CADDY" "$CADDY.bak-chat-$STAMP"
echo "已备份：$CADDY.bak-chat-$STAMP"

if sudo grep -q 'handle_path /chat/\*' "$CADDY"; then
  echo "Caddy 里已经有 /chat/* 了，跳过"
else
  # 用 python 做插入：在 YOUR_HOST:8443 { ... } 块内、reverse_proxy 之前插 handle_path
  sudo python3 - "$CADDY" <<'PYEOF'
import re, sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()

block_re = re.compile(r'(ashencat\.icu:8443\s*\{)(.*?)(\n\})', re.S)
m = block_re.search(text)
if not m:
    print("!!! 找不到 YOUR_HOST:8443 块，中止")
    sys.exit(1)

head, inner, tail = m.group(1), m.group(2), m.group(3)
if 'handle_path /chat/*' in inner:
    print("已经存在，跳过")
    sys.exit(0)

insert = """
	handle_path /chat/* {
		reverse_proxy 127.0.0.1:8801
	}
"""
new_inner = inner + insert
text = text[:m.start()] + head + new_inner + tail + text[m.end():]

# ⚠️ 不能用带 BOM 的 UTF-8，否则 Caddy 报 unrecognized directive
with open(path, "w", encoding="utf-8", newline="\n") as f:
    f.write(text)
print("已插入 handle_path /chat/*")
PYEOF

  echo "--- 新块 ---"
  sudo sed -n '/^YOUR_HOST:8443/,/^}/p' "$CADDY"
fi

echo ""
echo "=== 3. Caddy 校验 + 重载 ==="
if sudo caddy validate --config "$CADDY" 2>&1 | tail -3; then
  sudo systemctl reload caddy
  sleep 2
  systemctl is-active caddy
else
  echo "!!! Caddy 配置校验失败，回滚"
  sudo cp "$CADDY.bak-chat-$STAMP" "$CADDY"
  sudo systemctl reload caddy
  exit 1
fi

echo ""
echo "=== 4. 端到端（走 Caddy）==="
curl -s --max-time 5 https://YOUR_HOST:8443/chat/health && echo ""
