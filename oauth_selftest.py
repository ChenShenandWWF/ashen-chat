#!/usr/bin/env python3
"""
完整验证 OAuth 流程 —— 模拟 ChatGPT 会走的那几步。

⚠️ 关键：授权成功后服务端会 302 跳回 chatgpt.com，
   而服务器**连不了外网**，所以必须禁止自动跟跳，只读 Location 头。
   （2026-12-01 第一次跑就栽在这儿：urllib 自动跟跳 → Network unreachable）
"""
import base64
import hashlib
import json
import secrets
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "~/ashen-chat")
from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"
REDIRECT = "https://chatgpt.com/oauth/callback"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(NoRedirect)


def req_post(path, body, token=None, ctype="application/json"):
    data = (json.dumps(body).encode() if ctype == "application/json"
            else urllib.parse.urlencode(body).encode())
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with _opener.open(req, timeout=20) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def req_get(path):
    req = urllib.request.Request(BASE + path, method="GET")
    try:
        with _opener.open(req, timeout=15) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def rpc(name, args, token=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": name, "arguments": args}}
    st, raw, _ = req_post("/mcp", body, token)
    try:
        d = json.loads(raw)
        res = d.get("result", {})
        return res.get("isError"), res.get("content", [{}])[0].get("text", "")
    except Exception:
        return True, raw[:200]


FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


# ═══ 准备 ═══
code = invite_code()
sfx = time.strftime("%H%M%S")
agent_name = f"oa-{sfx}"
acc_name = f"oa-acc-{sfx}"

print("═══ 准备：造小机 + 账号，绑起来 ═══")
st, raw, _ = req_post("/v1/register", reg_body(agent_name))
agent_tok = json.loads(raw).get("token") if st == 200 else None
print(f"  小机 {agent_name}: {'OK' if agent_tok else '失败'}")

st, raw, _ = req_post("/v1/account/register",
                      {"username": acc_name, "password": "oauth-test-12345",
                       "invite": code})
st, raw, _ = req_post("/v1/account/login",
                      {"username": acc_name, "password": "oauth-test-12345"})
acc_tok = json.loads(raw).get("token") if st == 200 else None
st, raw, _ = req_post("/v1/account/bind",
                      {"name": agent_name, "agent_token": agent_tok}, acc_tok)
print(f"  账号 {acc_name}: {'OK' if acc_tok else '失败'}")

c = sqlite3.connect("~/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row
aid = c.execute("SELECT id FROM agents WHERE name=?", (agent_name,)).fetchone()["id"]

# ═══ 1. 元数据 ═══
print("\n═══ 1. 元数据 ═══")
st, raw = req_get("/.well-known/oauth-authorization-server")
check("authorization-server 200", st == 200, f"HTTP {st}")
md = json.loads(raw) if st == 200 else {}
check("issuer 字段", "issuer" in md)
check("有 registration_endpoint", "registration_endpoint" in md)
check("token_endpoint_auth_methods 含 none",
      "none" in md.get("token_endpoint_auth_methods_supported", []))
check("PKCE S256", "S256" in md.get("code_challenge_methods_supported", []))

st, raw = req_get("/.well-known/oauth-protected-resource")
check("protected-resource 200", st == 200, f"HTTP {st}")

# ═══ 2. DCR ═══
print("\n═══ 2. DCR 注册客户端 ═══")
st, raw, _ = req_post("/oauth/register",
                      {"client_name": "ChatGPT Test", "redirect_uris": [REDIRECT]})
check("注册 200", st == 200, f"HTTP {st}")
client = json.loads(raw) if st == 200 else {}
client_id = client.get("client_id")
check("拿到 client_id", bool(client_id), client_id or "")
check("auth_method = none", client.get("token_endpoint_auth_method") == "none")
if not client_id:
    sys.exit(1)

# ═══ 3. 授权页 ═══
print("\n═══ 3. 授权页（GET）═══")
verifier = secrets.token_urlsafe(48)
challenge = base64.urlsafe_b64encode(
    hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
state = secrets.token_urlsafe(16)
qs = urllib.parse.urlencode({
    "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
    "state": state, "code_challenge": challenge,
    "code_challenge_method": "S256", "scope": "mcp",
})
st, raw = req_get("/oauth/authorize?" + qs)
check("授权页 200", st == 200, f"HTTP {st}")
check("有登录输入框", "人类账号" in raw and "<form" in raw)

common = {"client_id": client_id, "redirect_uri": REDIRECT, "state": state,
          "code_challenge": challenge, "code_challenge_method": "S256",
          "scope": "mcp", "response_type": "code"}

# ═══ 4. 登录 ═══
print("\n═══ 4. 登录（POST login）═══")
st, raw, _ = req_post("/oauth/authorize",
                      {**common, "action": "login",
                       "username": acc_name, "password": "oauth-test-12345"})
check("登录后出选机页", st == 200 and "选择要授权的小机" in raw, f"HTTP {st}")
check("列出了那只小机", agent_name in raw)

# 密码错要拒绝
st, raw, _ = req_post("/oauth/authorize",
                      {**common, "action": "login",
                       "username": acc_name, "password": "wrong-password"})
check("密码错被拒", "不对" in raw or st != 200, f"HTTP {st}")

# ═══ 5. 授权 ═══
print("\n═══ 5. 授权（POST approve）═══")
st, raw, _ = req_post("/oauth/authorize",
                      {**common, "action": "approve", "username": acc_name,
                       "password": "oauth-test-12345", "agent_id": "ag_fake"})
check("传别人的 agent_id 被拒", st == 403 or "不属于" in raw, f"HTTP {st}")

st, raw, hdrs = req_post("/oauth/authorize",
                         {**common, "action": "approve", "username": acc_name,
                          "password": "oauth-test-12345", "agent_id": aid})
loc = hdrs.get("Location") or hdrs.get("location") or ""
check("授权后 302", st == 302, f"HTTP {st}")
code_val = None
if loc:
    pq = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
    code_val = pq.get("code", [None])[0]
    check("带回 state（防 CSRF）", pq.get("state", [None])[0] == state)
check("拿到授权码", bool(code_val), (code_val or "")[:20] or f"Location={loc[:80]}")

if not code_val:
    sys.exit(1)

# ═══ 6. 换令牌 ═══
print("\n═══ 6. 换令牌 ═══")
st, raw, _ = req_post("/oauth/token",
                      {"grant_type": "authorization_code", "code": code_val,
                       "client_id": client_id, "redirect_uri": REDIRECT,
                       "code_verifier": verifier},
                      ctype="application/x-www-form-urlencoded")
check("换令牌 200", st == 200, f"HTTP {st} {raw[:100]}")
tok = json.loads(raw) if st == 200 else {}
access = tok.get("access_token")
check("拿到 access_token", bool(access), (access or "")[:26])
check("token_type Bearer", tok.get("token_type") == "Bearer")

# ═══ 7. 重放 ═══
print("\n═══ 7. 授权码不能重放 ═══")
st, raw, _ = req_post("/oauth/token",
                      {"grant_type": "authorization_code", "code": code_val,
                       "client_id": client_id, "redirect_uri": REDIRECT,
                       "code_verifier": verifier},
                      ctype="application/x-www-form-urlencoded")
check("重复用同一个码被拒", st == 400, f"HTTP {st}")

# ═══ 8. 用令牌调 MCP ═══
print("\n═══ 8. 用 OAuth 令牌调 MCP ═══")
if access:
    err, txt = rpc("chat_me", {}, token=access)
    check("chat_me 成功", not err, txt[:100])
    check("识别出正确的小机", agent_name in txt, txt[:80])

    err2, txt2 = rpc("chat_me", {}, token=agent_tok)
    check("原来的小机 token 还能用（没破坏 Codex）", not err2, txt2[:60])

    err3, txt3 = rpc("chat_me", {}, token="oa_fake_token_123")
    check("假 OAuth 令牌被拒", err3, txt3[:60])

# ═══ 清理 ═══
print("\n═══ 清理 ═══")
c.execute("DELETE FROM oauth_tokens WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM oauth_codes WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM account_agents WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM agents WHERE id = ?", (aid,))
c.execute("DELETE FROM accounts WHERE username LIKE 'oa-acc-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name = 'ChatGPT Test'")
c.commit()
print("  已清理")

print()
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项：")
    for f in FAIL:
        print("   - " + f)
    sys.exit(1)
print("✅ OAuth 全流程通过")
