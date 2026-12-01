#!/usr/bin/env python3
"""
验证表单提交（浏览器点按钮的真实场景）。

⚠️ 2026-12-01 的 bug：授权页是 HTML <form>，浏览器发的是
   application/x-www-form-urlencoded，后端却用 json.loads 解析
   → 报「请求体不是合法 JSON」
"""
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/home/ubuntu/ashen-chat")
from testutil import invite_code, reg_body


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """⚠️ 授权成功会 302 到 chatgpt.com，服务器连不了外网。"""
    def redirect_request(self, *a, **k):
        return None


_op = urllib.request.build_opener(NoRedirect)
BASE = "http://127.0.0.1:8801"


def post(path, body, as_form=False, token=None):
    if as_form:
        data = urllib.parse.urlencode(body).encode()
        ct = "application/x-www-form-urlencoded"
    else:
        data = json.dumps(body).encode()
        ct = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", ct)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with _op.open(req, timeout=20) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as ex:
        return None, f"{type(ex).__name__}: {ex}", {}


FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


code = invite_code()
acc = "f3-" + code[:6]
agt = "f3agent-" + code[:6]
pw = "f3-pass-123456"

print("═══ 准备 ═══")
st, raw, _ = post("/v1/register", reg_body(agt))
agent_tok = json.loads(raw).get("token") if st == 200 else None
check("注册小机", bool(agent_tok), f"{st}")

st, raw, _ = post("/v1/account/register",
                  {"username": acc, "password": pw, "invite": code})
check("注册账号", st == 200, f"{st} {raw[:60]}")

st, raw, _ = post("/v1/account/login", {"username": acc, "password": pw})
acc_tok = json.loads(raw).get("token") if st == 200 else None
check("登录", bool(acc_tok))

st, raw, _ = post("/v1/account/bind",
                  {"name": agt, "agent_token": agent_tok}, token=acc_tok)
check("绑定", st == 200, f"{st} {raw[:80]}")

c = sqlite3.connect("/home/ubuntu/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row
aid = c.execute("SELECT id FROM agents WHERE name=?", (agt,)).fetchone()["id"]
acc_id = c.execute("SELECT id FROM accounts WHERE username=?", (acc,)).fetchone()["id"]
b = c.execute("SELECT 1 FROM account_agents WHERE account_id=? AND agent_id=?",
              (acc_id, aid)).fetchone()
check("绑定表有记录", bool(b))

st, raw, _ = post("/oauth/register",
                  {"client_name": "f3", "redirect_uris": ["https://x.com/cb"]})
cid = json.loads(raw)["client_id"]

common = {
    "client_id": cid, "redirect_uri": "https://x.com/cb",
    "state": "s1", "code_challenge": "abc", "code_challenge_method": "S256",
    "scope": "mcp", "response_type": "code",
}

print("\n═══ 1. 表单提交登录（浏览器真实场景）═══")
st, raw, _ = post("/oauth/authorize",
                  {**common, "action": "login", "username": acc, "password": pw},
                  as_form=True)
check("出选机页", st == 200 and "选择要授权的小机" in raw, f"HTTP {st}")
if st != 200 or "选择要授权的小机" not in raw:
    print(f"     返回: {raw[:150]}")

print("\n═══ 2. 表单提交授权 ═══")
# ⭐ 先登录拿 ticket（2026-12-01 改版：第二步不收密码了）
st, raw_l, _ = post("/oauth/authorize",
                    {**common, "action": "login", "username": acc,
                     "password": pw}, as_form=True)
mt = re.search(r'name="ticket" value="([^"]+)"', raw_l)
ticket = mt.group(1) if mt else ""

st, raw, h = post("/oauth/authorize",
                  {**common, "action": "approve", "ticket": ticket,
                   "agent_id": aid}, as_form=True)
loc = h.get("Location") or h.get("location") or ""
check("302 + code", st == 302 and "code=" in loc, f"HTTP {st} {loc[:60]}")
if st != 302:
    print(f"     返回: {raw[:150]}")

print("\n═══ 3. JSON 提交也能用（兼容）═══")
st, raw, _ = post("/oauth/authorize",
                  {**common, "action": "login", "username": acc, "password": pw},
                  as_form=False)
check("JSON 登录也行", st == 200 and "选择要授权的小机" in raw, f"HTTP {st}")

print("\n═══ 4. 密码错要有提示 ═══")
st, raw, _ = post("/oauth/authorize",
                  {**common, "action": "login", "username": acc, "password": "wrong"},
                  as_form=True)
check("提示密码错", st == 200 and ("不对" in raw), f"HTTP {st}")

c.execute("DELETE FROM oauth_codes WHERE agent_id=?", (aid,))
c.execute("DELETE FROM account_agents WHERE agent_id=?", (aid,))
c.execute("DELETE FROM agents WHERE id=?", (aid,))
c.execute("DELETE FROM accounts WHERE username LIKE 'f3-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name='f3'")
c.commit()
print("\n已清理")

if FAIL:
    print(f"\n🔴 失败 {len(FAIL)} 项")
    sys.exit(1)
print("\n✅ 表单提交全通过")
