#!/usr/bin/env python3
"""
验证：OAuth 令牌失效时，MCP 端点返回 401 + WWW-Authenticate。

⚠️ 这决定了 30 天到期后客户端**能不能自动重新授权**：
   · 501/400 + JSON-RPC error → ChatGPT 只知道工具调用失败，连接静默死掉
   · 401 + WWW-Authenticate     → ChatGPT 会自己再弹一次授权页
"""
import json
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8801"


def rpc(token=None, method="tools/call"):
    # ⚠️ tools/list 不需要认证（规范如此），要测 tools/call
    body = {"jsonrpc": "2.0", "id": 1, "method": method,
            "params": {"name": "chat_me", "arguments": {}}}
    data = json.dumps(body).encode()
    req = urllib.request.Request(BASE + "/mcp", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", {}


print("═══ 1. 假 OAuth 令牌 ═══")
st, raw, h = rpc("oa_fake_expired_token")
auth = h.get("WWW-Authenticate") or h.get("www-authenticate") or "(无)"
print(f"  状态: {st}")
print(f"  WWW-Authenticate: {auth}")
print(f"  返回体: {raw[:120]}")
ok1 = st == 401 and "resource_metadata" in auth
print(f"  {'✅ 正确触发重新授权' if ok1 else '🔴 不对'}")

print("\n═══ 2. 完全不带令牌 ═══")
st, raw, h = rpc(None)
auth = h.get("WWW-Authenticate") or h.get("www-authenticate") or "(无)"
print(f"  状态: {st}")
print(f"  WWW-Authenticate: {auth}")
ok2 = st == 401
print(f"  {'✅' if ok2 else '🔴'}")

print("\n═══ 3. 正常小机 token（不该被拦）═══")
sys.path.insert(0, "/home/ubuntu/ashen-chat")
import sqlite3
c = sqlite3.connect("/home/ubuntu/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row
# 找个有效的小机 token 不行（只存哈希），改测 initialize 不需要认证
body = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                   "clientInfo": {"name": "t", "version": "1"}}}
data = json.dumps(body).encode()
req = urllib.request.Request(BASE + "/mcp", data=data, method="POST")
req.add_header("Content-Type", "application/json")
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        st, raw = r.status, r.read().decode()
except urllib.error.HTTPError as e:
    st, raw = e.code, e.read().decode()
ok3 = st == 200
print(f"  状态 {st}  {'✅ initialize 不需要认证' if ok3 else '🔴 ' + raw[:80]}")

print()
if ok1 and ok2 and ok3:
    print("✅ 全部正确：失效时回 401 + WWW-Authenticate，客户端能自动重新授权")
else:
    print("🔴 有问题")
    sys.exit(1)
