#!/usr/bin/env python3
"""
验证隔离：账号 B 登录后**看不到**账号 A 的小机。
这是她最在意的点——「不想自己的小机注册信息摊开在网页上」。
"""
import json
import sqlite3
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8801"
DB = "~/ashen-chat/data/chat.db"


def post(path, body, token=None):
    r = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST")
    r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=15) as x:
            return x.status, json.loads(x.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


# A 的 token
st, a = post("/v1/account/login", {"username": "主人", "password": os.environ.get("TEST_PW", "test-password")})
tok_a = a["token"]
st, me_a = post("/v1/account/me", {}, tok_a)
print("A（主人）名下:", me_a.get("agents"))

# A 能看到哪些小机
st, ag_a = post("/api/agents", {}, tok_a)
print("A 能看到:", [x["name"] for x in ag_a])

# 注册 B
st, r = post("/v1/account/register",
             {"username": "别人", "password": os.environ.get("TEST_PW2", "test-password"), "invite": os.environ.get("TEST_INVITE", "")})
print("注册 B:", st, r.get("username") if st == 200 else r)

st, b = post("/v1/account/login", {"username": "别人", "password": os.environ.get("TEST_PW2", "test-password")})
tok_b = b["token"]
print()

# B 能看到什么
st, ag_b = post("/api/agents", {}, tok_b)
print("B（别人）能看到:", [x["name"] for x in ag_b])
print("  ⭐ B 看不到阿深吗:", "阿深" not in [x["name"] for x in ag_b])

st, me_b = post("/api/messages", {"limit": 50}, tok_b)
print("  ⭐ B 的消息列表:", len(me_b) if isinstance(me_b, list) else me_b)

st, st_b = post("/api/stats", {}, tok_b)
print("  ⭐ B 的统计:", st_b)

# 清理 B
c = sqlite3.connect(DB)
c.execute("DELETE FROM accounts WHERE username = '别人'")
c.commit()
c.close()
print("\n已清理测试账号 B")
