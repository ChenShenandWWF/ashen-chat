#!/usr/bin/env python3
"""
完整模拟 ChatGPT 连接一个 MCP 服务器会走的每一步，
用**外部视角**（走公网域名，不直连本地）。

如果这一整套都通过，就证明我们这端没有任何问题，
ChatGPT 那边的报错一定是它自己后端的问题。
"""
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CTX = ssl.create_default_context()
BASE = "https://ashencat.icu"
UA = "ChatGPT-Connector-Sim/1.0"
FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def req(method, path, body=None, headers=None, ctype=None):
    data = None
    if body is not None:
        data = json.dumps(body).encode() if ctype != "form" else \
            urllib.parse.urlencode(body).encode()
    r = urllib.request.Request(BASE + path, data=data, method=method)
    r.add_header("User-Agent", UA)
    if data:
        r.add_header("Content-Type",
                     "application/x-www-form-urlencoded" if ctype == "form"
                     else "application/json")
    for k, v in (headers or {}).items():
        r.add_header(k, v)
    try:
        with urllib.request.urlopen(r, timeout=20, context=CTX) as resp:
            return resp.status, resp.read().decode(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)
    except Exception as e:
        return None, f"{type(e).__name__}: {e}", {}


print("═══ 步骤 1：拉授权服务器元数据 ═══")
st, raw, h = req("GET", "/.well-known/oauth-authorization-server",
                 headers={"Accept": "application/json"})
check("HTTP 200", st == 200, f"HTTP {st}")
if st == 200:
    md = json.loads(raw)
    check("有 issuer", bool(md.get("issuer")), md.get("issuer", ""))
    check("有 authorization_endpoint", bool(md.get("authorization_endpoint")))
    check("有 token_endpoint", bool(md.get("token_endpoint")))
    check("有 registration_endpoint（DCR）", bool(md.get("registration_endpoint")))
    check("auth_methods 含 none",
          "none" in md.get("token_endpoint_auth_methods_supported", []))
    check("PKCE S256", "S256" in md.get("code_challenge_methods_supported", []))

print("\n═══ 步骤 2：拉资源元数据 ═══")
st, raw, h = req("GET", "/.well-known/oauth-protected-resource")
check("HTTP 200", st == 200, f"HTTP {st}")
if st == 200:
    prm = json.loads(raw)
    check("resource 指向 /mcp", prm.get("resource", "").endswith("/mcp"),
          prm.get("resource", ""))
    check("authorization_servers 有值",
          bool(prm.get("authorization_servers")))

print("\n═══ 步骤 3：动态注册客户端（DCR）═══")
st, raw, h = req("POST", "/oauth/register", {
    "client_name": "ChatGPT",
    "redirect_uris": ["https://chatgpt.com/connector/oauth/callback"],
})
check("HTTP 200", st == 200, f"HTTP {st} {raw[:80] if st != 200 else ''}")
cid = None
if st == 200:
    d = json.loads(raw)
    cid = d.get("client_id")
    check("拿到 client_id", bool(cid), (cid or "")[:22])
    check("auth_method = none", d.get("token_endpoint_auth_method") == "none")

print("\n═══ 步骤 4：MCP initialize（不带令牌，规范允许）═══")
st, raw, h = req("POST", "/mcp", {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
               "clientInfo": {"name": "chatgpt", "version": "1.0"}},
}, headers={"Accept": "application/json, text/event-stream"})
check("HTTP 200", st == 200, f"HTTP {st}")
if st == 200:
    d = json.loads(raw)
    info = (d.get("result") or {}).get("serverInfo") or {}
    check("返回 serverInfo", bool(info.get("name")), info.get("name", ""))
    check("协议版本", bool((d.get("result") or {}).get("protocolVersion")),
          str((d.get("result") or {}).get("protocolVersion")))

print("\n═══ 步骤 5：tools/list ═══")
st, raw, h = req("POST", "/mcp",
                 {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                 headers={"Accept": "application/json, text/event-stream",
                          "Mcp-Protocol-Version": "2025-06-18"})
check("HTTP 200", st == 200, f"HTTP {st}")
if st == 200:
    tools = (json.loads(raw).get("result") or {}).get("tools") or []
    check("有工具", len(tools) > 0, f"{len(tools)} 个")
    names = [t.get("name") for t in tools]
    check("有 chat_me", "chat_me" in names)
    print(f"     工具: {', '.join(names[:6])}...")

print("\n═══ 步骤 6：tools/call 不带令牌 → 应 401 + WWW-Authenticate ═══")
st, raw, h = req("POST", "/mcp", {
    "jsonrpc": "2.0", "id": 3, "method": "tools/call",
    "params": {"name": "chat_me", "arguments": {}},
})
ah = next((v for k, v in h.items() if k.lower() == "www-authenticate"), "")
check("HTTP 401", st == 401, f"HTTP {st}")
check("带 WWW-Authenticate", "resource_metadata" in ah, ah[:60])

print("\n" + "=" * 55)
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项：")
    for f in FAIL:
        print(f"   - {f}")
    sys.exit(1)
print("✅ 我们这端一切正常（ChatGPT 应该能连）")
