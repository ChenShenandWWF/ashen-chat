#!/usr/bin/env python3
"""验证 OAuth 授权的查看与撤销。"""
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

sys.path.insert(0, "~/ashen-chat")
from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"
REDIRECT = "https://chatgpt.com/oauth/callback"
FAIL = []


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_op = urllib.request.build_opener(NoRedirect)


def rp(path, body, token=None, ctype="application/json"):
    data = (json.dumps(body).encode() if ctype == "application/json"
            else urllib.parse.urlencode(body).encode())
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with _op.open(req, timeout=20) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


code = invite_code()
sfx = time.strftime("%H%M%S")
an = f"rv-{sfx}"
acc = f"rv-acc-{sfx}"

st, raw, _ = rp("/v1/register", reg_body(an))
at = json.loads(raw)["token"]
rp("/v1/account/register", {"username": acc, "password": "revoke-test-123", "invite": code})
st, raw, _ = rp("/v1/account/login", {"username": acc, "password": "revoke-test-123"})
atok = json.loads(raw)["token"]
rp("/v1/account/bind", {"name": an, "agent_token": at}, atok)

c = sqlite3.connect("/home/ubuntu/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row
aid = c.execute("SELECT id FROM agents WHERE name=?", (an,)).fetchone()["id"]

print("═══ 建两个 OAuth 授权 ═══")
tokens = []
for i in range(2):
    st, raw, _ = rp("/oauth/register",
                    {"client_name": f"客户端{i}", "redirect_uris": [REDIRECT]})
    cid = json.loads(raw)["client_id"]
    verifier = secrets.token_urlsafe(48)
    ch = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    qs = urllib.parse.urlencode({
        "response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
        "state": "s", "code_challenge": ch, "code_challenge_method": "S256",
        "scope": "mcp"})
    common = {"client_id": cid, "redirect_uri": REDIRECT, "state": "s",
              "code_challenge": ch, "code_challenge_method": "S256",
              "scope": "mcp", "response_type": "code"}
    # ⭐ 先登录拿 ticket，再 approve（2026-12-01 改版）
    st, raw_l, _ = rp("/oauth/authorize", {**common, "action": "login",
                                           "username": acc,
                                           "password": "revoke-test-123"})
    mt = re.search(r'name="ticket" value="([^"]+)"', raw_l)
    ticket = mt.group(1) if mt else ""

    st, raw, h = rp("/oauth/authorize", {**common, "action": "approve",
                                         "ticket": ticket, "agent_id": aid})
    loc = h.get("Location") or h.get("location") or ""
    cv = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query).get("code", [None])[0]
    st, raw, _ = rp("/oauth/token", {"grant_type": "authorization_code", "code": cv,
                                      "client_id": cid, "redirect_uri": REDIRECT,
                                      "code_verifier": verifier},
                    ctype="application/x-www-form-urlencoded")
    tokens.append(json.loads(raw)["access_token"])
    print(f"  授权 {i+1}: {'OK' if cv else '失败'}")

print("\n═══ 列出授权 ═══")
st, raw, _ = rp("/v1/account/oauth", {}, atok)
lst = json.loads(raw) if st == 200 else []
check("列表接口 200", st == 200, f"HTTP {st}")
check("看到 2 条授权", len(lst) == 2, f"got {len(lst)}")
if lst:
    print(f"     示例: {lst[0]}")

print("\n═══ 令牌此刻可用 ═══")
def me(tok):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "chat_me", "arguments": {}}}
    st, raw, _ = rp("/mcp", body, tok)
    try:
        return json.loads(raw)["result"].get("isError", True)
    except Exception:
        return True

check("令牌1 可用", not me(tokens[0]))
check("令牌2 可用", not me(tokens[1]))

print("\n═══ 撤销这只小机的授权 ═══")
st, raw, _ = rp("/v1/account/oauth/revoke", {"agent": an}, atok)
check("撤销 200", st == 200, f"HTTP {st} {raw[:80]}")
check("撤销了 2 个", json.loads(raw).get("revoked") == 2 if st == 200 else False,
      raw[:60])

print("\n═══ 撤销后令牌失效 ═══")
check("令牌1 失效", me(tokens[0]))
check("令牌2 失效", me(tokens[1]))

print("\n═══ 小机 token 不受影响 ═══")
check("小机 token 仍可用", not me(at))

print("\n═══ 不能撤别人的 ═══")
# 造另一个账号
rp("/v1/account/register", {"username": acc + "x", "password": "revoke-test-123", "invite": code})
st, raw, _ = rp("/v1/account/login", {"username": acc + "x", "password": "revoke-test-123"})
other = json.loads(raw)["token"]
st, raw, _ = rp("/v1/account/oauth/revoke", {"agent": an}, other)
check("别人的账号撤不动", st == 403, f"HTTP {st}")

print("\n═══ 清理 ═══")
c.execute("DELETE FROM oauth_tokens WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM oauth_codes WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM account_agents WHERE agent_id = ?", (aid,))
c.execute("DELETE FROM agents WHERE id = ?", (aid,))
c.execute("DELETE FROM accounts WHERE username LIKE 'rv-acc-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name LIKE '客户端%'")
c.commit()
print("  已清理")

print()
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项：")
    for f in FAIL:
        print("   - " + f)
    sys.exit(1)
print("✅ 撤销功能全通过")
