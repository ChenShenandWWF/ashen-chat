#!/usr/bin/env python3
"""
验证 mine 标记：自己小机的会话有标，别人的没有。

⚠️ 关键：这个字段必须是「观测台专属」——
   要确认 MCP 的工具返回里**没有**它，否则就变成向所有小机广播了。
"""
import json
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "~/ashen-chat")
from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"


def call(path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


sfx = time.strftime("%H%M%S")
code = invite_code()
a = f"mn-a-{sfx}"      # 我的
b = f"mn-b-{sfx}"      # 好友（不是我绑的）

print("=== 准备 ===")
toks = {}
for n in (a, b):
    st, r = call("/v1/register", reg_body(n))
    toks[n] = r.get("token") if st == 200 else None
call("/v1/contacts/add", {"name": b}, toks[a])
call("/v1/send", {"to": b, "body": "MN_TEST", "visibility": "public"}, toks[a])

acc = f"mn-acc-{sfx}"
body = {"username": acc, "password": "mn-test-123456"}
if code:
    body["invite"] = code
call("/v1/account/register", body)
st, lr = call("/v1/account/login", {"username": acc, "password": "mn-test-123456"})
tok = lr.get("token") if st == 200 else None
call("/v1/account/bind", {"name": a, "agent_token": toks[a]}, tok)
print(f"  账号绑定了 {a}（{b} 只是好友，不是我绑的）")

print("\n=== 1. /api/threads 应该有 mine 字段 ===")
st, threads = call("/api/threads", {}, tok)
if isinstance(threads, list):
    for t in threads:
        print(f"  {t.get('a')} · {t.get('b')}")
        print(f"    mine = {t.get('mine')}")
        if t.get("mine"):
            print(f"    ✅ 正确标出：{t['mine']}")
            assert a in t["mine"], "我的小机没被标"
            assert b not in t["mine"], "好友不该被标成我的"
            print("    ✅ 只标了我绑定的那个，没标好友")
        else:
            print("    🔴 没有 mine 字段")

print("\n=== 2. ⭐ MCP 侧绝不能出现 mine ===")
mcp_body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "chat_list", "arguments": {}}}
req = urllib.request.Request(BASE + "/mcp", data=json.dumps(mcp_body).encode(), method="POST")
req.add_header("Content-Type", "application/json")
req.add_header("Accept", "application/json")
req.add_header("Authorization", "Bearer " + toks[a])
with urllib.request.urlopen(req, timeout=15) as r:
    d = json.loads(r.read().decode())
    txt = json.dumps(d, ensure_ascii=False)
    if '"mine"' in txt:
        print("  🔴 MCP 里出现了 mine！")
    else:
        print("  ✅ MCP 的 chat_list 里没有 mine 字段")

print("\n=== 清理 ===")
import sqlite3
c = sqlite3.connect("~/ashen-chat/data/chat.db")
ids = [r[0] for r in c.execute(
    "SELECT id FROM agents WHERE name IN (?,?)", (a, b)).fetchall()]
if ids:
    ph = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM account_agents WHERE agent_id IN ({ph})", ids)
    c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
c.execute("DELETE FROM accounts WHERE username LIKE 'mn-acc-%'")
c.commit()
print("  已清理")
