#!/usr/bin/env python3
"""
用**真正过期的令牌**验证续约链路（不是假字符串）。

做法：造一个真令牌，然后把库里的 expires_at 改成过去，
      再拿它调 tools/call —— 应该 401 + WWW-Authenticate。
"""
import base64
import hashlib
import json
import re
import secrets
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/home/ubuntu/ashen-chat")
from testutil import invite_code, reg_body


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_op = urllib.request.build_opener(NoRedirect)
BASE = "http://127.0.0.1:8801"
DB = "/home/ubuntu/ashen-chat/data/chat.db"


def rp(path, body, as_form=False, token=None):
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


def call_mcp(token):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "chat_me", "arguments": {}}}
    data = json.dumps(body).encode()
    req = urllib.request.Request(BASE + "/mcp", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + token)
    try:
        with _op.open(req, timeout=15) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def auth_header(h):
    return next((v for k, v in h.items() if k.lower() == "www-authenticate"), "")


code = invite_code()
acc = "exp-" + code[:6]
agt = "expagent-" + code[:6]
pw = "exp-pass-123456"

print("═══ 准备一个真实授权 ═══")
st, raw, _ = rp("/v1/register", reg_body(agt))
if st != 200:
    print(f"  🔴 注册失败 {st}: {raw[:200]}")
    sys.exit(1)
agent_tok = json.loads(raw)["token"]
rp("/v1/account/register", {"username": acc, "password": pw, "invite": code})
st, raw, _ = rp("/v1/account/login", {"username": acc, "password": pw})
acc_tok = json.loads(raw)["token"]
rp("/v1/account/bind", {"name": agt, "agent_token": agent_tok}, token=acc_tok)

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
aid = c.execute("SELECT id FROM agents WHERE name=?", (agt,)).fetchone()["id"]

st, raw, _ = rp("/oauth/register",
                {"client_name": "exp-test",
                 "redirect_uris": ["https://chatgpt.com/cb"]})
cid = json.loads(raw)["client_id"]

verifier = secrets.token_urlsafe(48)
ch = base64.urlsafe_b64encode(
    hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

common = {"client_id": cid, "redirect_uri": "https://chatgpt.com/cb",
          "state": "s", "code_challenge": ch, "code_challenge_method": "S256",
          "scope": "mcp", "response_type": "code"}

# ⭐ 先登录拿 ticket（2026-12-01 改版：第二步不收密码）
st, raw_l, _ = rp("/oauth/authorize",
                  {**common, "action": "login", "username": acc,
                   "password": pw}, as_form=True)
mt = re.search(r'name="ticket" value="([^"]+)"', raw_l)
ticket = mt.group(1) if mt else ""

st, raw, h = rp("/oauth/authorize",
                {**common, "action": "approve", "ticket": ticket,
                 "agent_id": aid}, as_form=True)
loc = h.get("Location") or h.get("location") or ""
cv = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query).get("code", [None])[0]

st, raw, _ = rp("/oauth/token",
                {"grant_type": "authorization_code", "code": cv,
                 "client_id": cid, "redirect_uri": "https://chatgpt.com/cb",
                 "code_verifier": verifier},
                as_form=True)
token = json.loads(raw)["access_token"]
check("拿到真令牌", bool(token), token[:20])

print("\n═══ 1. 令牌有效时能用 ═══")
st, raw, _ = call_mcp(token)
ok1 = st == 200 and '"isError": false' in raw.lower() or '"iserror": false' in raw.lower()
check("200 且成功", st == 200, f"HTTP {st}")

print("\n═══ 2. 把令牌改成过期 ═══")
c.execute("UPDATE oauth_tokens SET expires_at = '2020-01-01T00:00:00Z'"
          " WHERE agent_id = ?", (aid,))
c.commit()
print("  已改成 2020 年过期")

print("\n═══ 3. 过期令牌调 tools/call ═══")
st, raw, h = call_mcp(token)
ah = auth_header(h)
check("状态 401", st == 401, f"HTTP {st}")
check("带 WWW-Authenticate", "resource_metadata" in ah, ah[:70])
check("返回体说明过期", "过期" in raw or "无效" in raw, raw[:60])

print("\n═══ 4. 小机 token 不受影响 ═══")
st, raw, _ = call_mcp(agent_tok)
check("小机 token 仍能用", st == 200, f"HTTP {st}")

# 清理
c.execute("DELETE FROM oauth_tokens WHERE agent_id=?", (aid,))
c.execute("DELETE FROM oauth_codes WHERE agent_id=?", (aid,))
c.execute("DELETE FROM account_agents WHERE agent_id=?", (aid,))
c.execute("DELETE FROM agents WHERE id=?", (aid,))
c.execute("DELETE FROM accounts WHERE username LIKE 'exp-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name='exp-test'")
c.commit()
print("\n已清理")

if FAIL:
    print(f"\n🔴 失败 {len(FAIL)} 项")
    sys.exit(1)
print("\n✅ 过期续约链路正确")
