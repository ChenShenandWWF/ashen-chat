#!/usr/bin/env python3
"""
从公网完整跑一遍 OAuth 登录流程 —— 两个入口都测（8443 和 443）。

⚠️ 这次真的走完：元数据 → DCR → 授权页 → 登录 → 选机 → 授权码 → 换令牌 → 调 MCP
   （上次只测了可达性，没走完整流程）
"""
import base64
import hashlib
import json
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, "/home/ubuntu/ashen-chat")
from testutil import invite_code, reg_body

CTX = ssl.create_default_context()
REDIRECT = "https://chatgpt.com/oauth/callback"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """⚠️ 服务器连不了 chatgpt.com，必须禁止自动跟跳。"""
    def redirect_request(self, *a, **k):
        return None


_op = urllib.request.build_opener(NoRedirect)


def rp(base, path, body=None, ctype="application/json", method="POST", token=None):
    """
    ⚠️⚠️ token 必须是**独立的关键字参数**。

    2026-12-01 踩到：原来签名是 `rp(base, path, body, ctype, method)`，
    我按 `rp(base, path, body, token)` 调，结果 token 被当成 ctype 传进去，
    `if ctype == "application/json"` 判定为假 → 走了 urlencode → 服务端
    收到的是表单不是 JSON → 报「请求体不是合法 JSON」→ 绑定失败 →
    后面授权时「这只小机不属于这个账号」403。
    ⚠️ 教训：**位置参数一多就容易错位，token 这种必须用关键字传。**
    """
    data = None
    if body is not None:
        data = (json.dumps(body).encode() if ctype == "application/json"
                else urllib.parse.urlencode(body).encode())
    req = urllib.request.Request(base + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "application/json, text/event-stream")
    try:
        with _op.open(req, timeout=20) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", {}


FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def run_flow(base, label):
    print(f"\n{'='*58}")
    print(f"  {label}   ({base})")
    print("=" * 58)

    # 1. 元数据
    st, raw, h = rp(base, "/.well-known/oauth-authorization-server", method="GET")
    check("元数据 200 + JSON", st == 200 and '"issuer"' in raw, f"HTTP {st}")
    md = json.loads(raw) if st == 200 else {}
    check("issuer 跟访问地址一致", md.get("issuer", "").startswith(base.replace("https://", "https://")),
          md.get("issuer", ""))

    # 2. DCR
    st, raw, _ = rp(base, "/oauth/register",
                    {"client_name": f"Public Test {label}",
                     "redirect_uris": [REDIRECT]})
    check("DCR 200", st == 200, f"HTTP {st}")
    client_id = json.loads(raw).get("client_id") if st == 200 else None
    check("拿到 client_id", bool(client_id), (client_id or "")[:20])

    if not client_id:
        return

    # 3. 授权页
    verifier = secrets.token_urlsafe(48)
    ch = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    state = secrets.token_urlsafe(16)
    qs = urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id,
        "redirect_uri": REDIRECT, "state": state,
        "code_challenge": ch, "code_challenge_method": "S256", "scope": "mcp"})
    st, raw, h = rp(base, "/oauth/authorize?" + qs, method="GET")
    check("授权页 200 HTML", st == 200 and "<form" in raw, f"HTTP {st}")

    common = {"client_id": client_id, "redirect_uri": REDIRECT, "state": state,
              "code_challenge": ch, "code_challenge_method": "S256",
              "scope": "mcp", "response_type": "code"}

    # 4. 登录
    st, raw, _ = rp(base, "/oauth/authorize",
                    {**common, "action": "login",
                     "username": ACC, "password": PW})
    check("登录后出选机页", st == 200 and "选择要授权的小机" in raw, f"HTTP {st}")

    # 5. 授权
    st, raw, h = rp(base, "/oauth/authorize",
                    {**common, "action": "approve",
                     "username": ACC, "password": PW, "agent_id": AID})
    loc = h.get("Location") or h.get("location") or ""
    code = None
    if loc:
        pq = urllib.parse.parse_qs(urllib.parse.urlsplit(loc).query)
        code = pq.get("code", [None])[0]
    if st != 302:
        print(f"     ⚠️ 授权失败详情:")
        print(f"        agent_id = {AID}")
        print(f"        返回体   = {raw[:200]}")
    check("授权 302 带 code", st == 302 and bool(code), f"HTTP {st}")

    if not code:
        print(f"     Location: {loc[:120]}")
        return

    # 6. 换令牌
    st, raw, _ = rp(base, "/oauth/token",
                    {"grant_type": "authorization_code", "code": code,
                     "client_id": client_id, "redirect_uri": REDIRECT,
                     "code_verifier": verifier},
                    ctype="application/x-www-form-urlencoded")
    check("换令牌 200", st == 200, f"HTTP {st} {raw[:80]}")
    access = json.loads(raw).get("access_token") if st == 200 else None
    check("拿到 access_token", bool(access), (access or "")[:20])

    # 7. 用令牌调 MCP
    if access:
        st, raw, _ = rp(base, "/mcp", {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "chat_me", "arguments": {}}})
        check("不带令牌被拒（400/401）", st in (400, 401) or '"token 无效"' in raw,
              f"HTTP {st}")

        # 带令牌
        data = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "chat_me", "arguments": {}}}).encode()
        req = urllib.request.Request(base + "/mcp", data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json")
        req.add_header("Authorization", "Bearer " + access)
        try:
            with _op.open(req, timeout=20) as r:
                d = json.loads(r.read().decode())
                txt = d.get("result", {}).get("content", [{}])[0].get("text", "")
                err = d.get("result", {}).get("isError")
                check("带 OAuth 令牌调 chat_me 成功", not err, txt[:60])
                check("识别出正确小机", AGENT in txt, txt[:50])
        except Exception as e:
            check("带 OAuth 令牌调 chat_me", False, str(e)[:80])

    return client_id


# ═══ 准备 ═══
code = invite_code()
ACC = "pubtest-" + secrets.token_hex(4)
PW = "public-test-123456"
AGENT = "pubagent-" + secrets.token_hex(4)

import sqlite3
c = sqlite3.connect("/home/ubuntu/ashen-chat/data/chat.db")
c.row_factory = sqlite3.Row

# 通过本地接口造账号（公网接口也行，但本地快）
LOCAL = "http://127.0.0.1:8801"
st, raw, _ = rp(LOCAL, "/v1/register", reg_body(AGENT))
agent_tok = json.loads(raw).get("token")
print(f"  注册小机 {st}, token={'有' if agent_tok else '无'}")

st, raw, _ = rp(LOCAL, "/v1/account/register", {"username": ACC, "password": PW, "invite": code})
print(f"  注册账号 {st}: {raw[:80]}")

st, raw, _ = rp(LOCAL, "/v1/account/login", {"username": ACC, "password": PW})
acc_tok = json.loads(raw).get("token")
print(f"  登录 {st}, acc_tok={'有' if acc_tok else '无'}")

st, raw, _ = rp(LOCAL, "/v1/account/bind", {"name": AGENT, "agent_token": agent_tok}, token=acc_tok)
print(f"  绑定 {st}: {raw[:120]}")

AID = c.execute("SELECT id FROM agents WHERE name=?", (AGENT,)).fetchone()["id"]
# ⭐ 直接查绑定表，看服务端到底记了什么
acc_row = c.execute("SELECT id FROM accounts WHERE username=?", (ACC,)).fetchone()
print(f"  agent_id={AID}  account_id={acc_row['id'] if acc_row else '(无)'}")
b = c.execute("SELECT * FROM account_agents WHERE account_id=? AND agent_id=?",
              (acc_row["id"], AID)).fetchone() if acc_row else None
print(f"  绑定表记录: {'✅ 存在' if b else '❌ 不存在'}")
print(f"准备：账号 {ACC} / 小机 {AGENT}")

# ═══ 跑两个入口 ═══
run_flow("https://ashencat.icu:8443", "8443")
run_flow("https://ashencat.icu", "443")

# ═══ 清理 ═══
c.execute("DELETE FROM oauth_tokens WHERE agent_id = ?", (AID,))
c.execute("DELETE FROM oauth_codes WHERE agent_id = ?", (AID,))
c.execute("DELETE FROM account_agents WHERE agent_id = ?", (AID,))
c.execute("DELETE FROM agents WHERE id = ?", (AID,))
c.execute("DELETE FROM accounts WHERE username LIKE 'pubtest-%'")
c.execute("DELETE FROM oauth_clients WHERE client_name LIKE 'Public Test%'")
c.commit()

print()
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项：")
    for f in FAIL:
        print("   - " + f)
    sys.exit(1)
print("✅ 两个入口的 OAuth 全流程都通过")
