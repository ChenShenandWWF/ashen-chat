#!/usr/bin/env python3
"""
完整验证 OAuth 流程 —— 2026-12-01 重写。

⚠️ 重要变化：授权页第二步不再收用户名/密码，改用**一次性票据（ticket）**。
   原因：原实现把明文密码塞回 HTML hidden 字段，等于密码又走了一趟浏览器。

所以流程变成：
  ① 登录（username+password）→ 页面里返回 ticket
  ② 从页面里抠出 ticket → 用它提交 approve
"""
import base64
import hashlib
import json
import re
import secrets
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/home/ubuntu/ashen-chat")
from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"
REDIRECT = "https://chatgpt.com/oauth/callback"
FAIL = []


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_op = urllib.request.build_opener(NoRedirect)


def rp(path, body=None, token=None, ctype="application/json", method="POST"):
    data = None
    if body is not None:
        data = (json.dumps(body).encode() if ctype == "application/json"
                else urllib.parse.urlencode(body).encode())
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", ctype)
    req.add_header("Accept", "application/json, text/event-stream")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with _op.open(req, timeout=20) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", {}


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def rpc(name, args, token=None):
    st, raw, _ = rp("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": name, "arguments": args}}, token)
    try:
        d = json.loads(raw)
        r = d.get("result", {})
        return r.get("isError"), (r.get("content") or [{}])[0].get("text", "")
    except Exception:
        return True, raw[:200]


code = invite_code()
sfx = time.strftime("%H%M%S")
agent_name = f"oa-{sfx}"
acc_name = f"oa-acc-{sfx}"
PW = "oauth-test-12345"

print("═══ 准备 ═══")
st, raw, _ = rp("/v1/register", reg_body(agent_name))
agent_tok = json.loads(raw).get("token") if st == 200 else None
check("注册小机", bool(agent_tok), str(st))

st, raw, _ = rp("/v1/account/register",
                {"username": acc_name, "password": PW, "invite": code})
st, raw, _ = rp("/v1/account/login", {"username": acc_name, "password": PW})
acc_tok = json.loads(raw).get("token") if st == 200 else None
check("注册+登录账号", bool(acc_tok))

st, raw, _ = rp("/v1/account/bind",
                {"name": agent_name, "agent_token": agent_tok}, token=acc_tok)
check("绑定", st == 200, raw[:60])

c = sqlite3.connect("/home/ubuntu/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row
aid = c.execute("SELECT id FROM agents WHERE name=?", (agent_name,)).fetchone()["id"]

print("\n═══ 1. 元数据 ═══")
st, raw, _ = rp("/.well-known/oauth-authorization-server", method="GET")
check("200 + JSON", st == 200 and '"issuer"' in raw, str(st))
md = json.loads(raw) if st == 200 else {}
check("registration_endpoint", "registration_endpoint" in md)
check("auth_methods 含 none",
      "none" in md.get("token_endpoint_auth_methods_supported", []))

print("\n═══ 2. DCR ═══")
st, raw, _ = rp("/oauth/register",
                {"client_name": "Test", "redirect_uris": [REDIRECT]})
check("注册客户端", st == 200, str(st))
client_id = json.loads(raw).get("client_id") if st == 200 else None
check("拿到 client_id", bool(client_id))

verifier = secrets.token_urlsafe(48)
challenge = base64.urlsafe_b64encode(
    hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
state = secrets.token_urlsafe(16)

common = {"client_id": client_id, "redirect_uri": REDIRECT, "state": state,
          "code_challenge": challenge, "code_challenge_method": "S256",
          "scope": "mcp", "response_type": "code"}

print("\n═══ 3. 授权页 ═══")
qs = urllib.parse.urlencode(common)
st, raw, _ = rp("/oauth/authorize?" + qs, method="GET")
check("授权页 200", st == 200 and "<form" in raw, str(st))
check("有登录框", "人类账号" in raw)

print("\n═══ 4. 登录 → 拿 ticket ═══")
st, raw, _ = rp("/oauth/authorize",
                {**common, "action": "login",
                 "username": acc_name, "password": PW})
check("出选机页", st == 200 and "选择要授权的小机" in raw, str(st))
check("列出了小机", agent_name in raw)

# ⭐ 关键：从页面里抠出 ticket
m = re.search(r'name="ticket" value="([^"]+)"', raw)
ticket = m.group(1) if m else None
check("页面里有 ticket", bool(ticket), (ticket or "")[:20])

# ⚠️ 关键安全断言：页面里**不能**再出现密码
check("页面里没有密码框 hidden",
      'name="password" value=' not in raw)
check("页面里没有密码值", PW not in raw)

print("\n═══ 5. 用 ticket 授权 ═══")
# 先试错误的 agent_id
st, raw2, _ = rp("/oauth/authorize",
                 {**common, "action": "approve",
                  "ticket": ticket, "agent_id": "ag_fake"})
check("传别人的 agent_id 被拒", st == 403 or "不属于" in raw2, str(st))

# ⚠️ ticket 用掉了吗？应该没（因为上面被拒了）
#   但 use_ticket 会消耗——所以这里要重新登录拿新 ticket
st, raw3, _ = rp("/oauth/authorize",
                 {**common, "action": "login",
                  "username": acc_name, "password": PW})
m2 = re.search(r'name="ticket" value="([^"]+)"', raw3)
ticket2 = m2.group(1) if m2 else None
check("重新登录拿到新 ticket", bool(ticket2) and ticket2 != ticket)

st, raw4, hdrs = rp("/oauth/authorize",
                    {**common, "action": "approve",
                     "ticket": ticket2, "agent_id": aid})
loc = hdrs.get("Location") or hdrs.get("location") or ""
code_val = None
if loc:
    pq = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
    code_val = pq.get("code", [None])[0]
    check("带回 state", pq.get("state", [None])[0] == state)
check("授权 302 + code", st == 302 and bool(code_val), f"HTTP {st}")

print("\n═══ 6. 换令牌 ═══")
if code_val:
    st, raw, _ = rp("/oauth/token",
                    {"grant_type": "authorization_code", "code": code_val,
                     "client_id": client_id, "redirect_uri": REDIRECT,
                     "code_verifier": verifier},
                    ctype="application/x-www-form-urlencoded")
    check("换令牌 200", st == 200, raw[:100])
    tok = json.loads(raw) if st == 200 else {}
    access = tok.get("access_token")
    check("拿到 access_token", bool(access), (access or "")[:22])

    print("\n═══ 7. 授权码不能重放 ═══")
    st, raw, _ = rp("/oauth/token",
                    {"grant_type": "authorization_code", "code": code_val,
                     "client_id": client_id, "redirect_uri": REDIRECT,
                     "code_verifier": verifier},
                    ctype="application/x-www-form-urlencoded")
    check("重放被拒", st == 400, str(st))

    print("\n═══ 8. 错误的 verifier 不该消耗授权码 ═══")
    # 重新走一遍拿新码
    st, raw5, _ = rp("/oauth/authorize",
                     {**common, "action": "login",
                      "username": acc_name, "password": PW})
    m3 = re.search(r'name="ticket" value="([^"]+)"', raw5)
    st, raw6, h6 = rp("/oauth/authorize",
                      {**common, "action": "approve",
                       "ticket": m3.group(1), "agent_id": aid})
    loc6 = h6.get("Location") or ""
    code6 = urllib.parse.parse_qs(
        urllib.parse.urlsplit(loc6).query).get("code", [None])[0]

    if code6:
        # 先用错的 verifier
        st, raw, _ = rp("/oauth/token",
                        {"grant_type": "authorization_code", "code": code6,
                         "client_id": client_id, "redirect_uri": REDIRECT,
                         "code_verifier": "wrong_verifier_xxx"},
                        ctype="application/x-www-form-urlencoded")
        check("错 verifier 被拒", st == 400, str(st))

        # ⭐ 再用正确的 —— 应该还能用！（这是本轮修复的重点）
        st, raw, _ = rp("/oauth/token",
                        {"grant_type": "authorization_code", "code": code6,
                         "client_id": client_id, "redirect_uri": REDIRECT,
                         "code_verifier": verifier},
                        ctype="application/x-www-form-urlencoded")
        check("⭐⭐ 错一次后码仍可用（修复点）", st == 200, raw[:80])

    print("\n═══ 9. 用令牌调 MCP ═══")
    if access:
        err, txt = rpc("chat_me", {}, access)
        check("chat_me 成功", not err, txt[:50])
        err2, _ = rpc("chat_me", {}, agent_tok)
        check("小机 token 仍可用", not err2)
        err3, _ = rpc("chat_me", {}, "oa_fake")
        check("假令牌被拒", err3)

# ═══ 清理 ═══
c.execute("DELETE FROM oauth_tokens WHERE agent_id=?", (aid,))
c.execute("DELETE FROM oauth_codes WHERE agent_id=?", (aid,))
c.execute("DELETE FROM oauth_tickets WHERE account_id IN"
          " (SELECT id FROM accounts WHERE username LIKE 'oa-acc-%')")
c.execute("DELETE FROM account_agents WHERE agent_id=?", (aid,))
c.execute("DELETE FROM agents WHERE id=?", (aid,))
c.execute("DELETE FROM accounts WHERE username LIKE 'oa-acc-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name='Test'")
c.commit()
print("\n已清理")

if FAIL:
    print(f"\n🔴 失败 {len(FAIL)} 项：")
    for f in FAIL:
        print("   - " + f)
    sys.exit(1)
print("\n✅ OAuth 全流程通过（含新票据机制）")
