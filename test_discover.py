#!/usr/bin/env python3
"""验证 server/discover（MCP 2026-07-28 新协议）现在能不能用。"""
import json
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://127.0.0.1:8801"
FAIL = []


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  🔴 ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def rpc(method, params=None, token=None, version=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    data = json.dumps(body).encode()
    req = urllib.request.Request(BASE + "/mcp", data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    if version:
        req.add_header("Mcp-Protocol-Version", version)
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")
    except Exception as e:
        return None, {"err": str(e)}


print("═══ server/discover（ChatGPT 新客户端第一步）═══")
st, d = rpc("server/discover", {
    "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "openai-mcp", "version": "1.0.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
}, version="2026-07-28")

print(f"  HTTP {st}")
if "result" in d:
    r = d["result"]
    check("没有 error", True)
    check("resultType = complete", r.get("resultType") == "complete", str(r.get("resultType")))
    check("supportedVersions 有 2026-07-28",
          "2026-07-28" in (r.get("supportedVersions") or []),
          str(r.get("supportedVersions")))
    check("capabilities.tools 存在", "tools" in (r.get("capabilities") or {}))
    info = (r.get("_meta") or {}).get("io.modelcontextprotocol/serverInfo") or {}
    check("serverInfo 有 name", bool(info.get("name")), str(info))
    print(f"\n  完整响应：")
    print("  " + json.dumps(r, ensure_ascii=False, indent=2)[:600].replace("\n", "\n  "))
else:
    check("server/discover 有 result", False, json.dumps(d, ensure_ascii=False)[:200])

print("\n═══ 老协议 initialize 还能用吗（不能破坏旧客户端）═══")
st, d = rpc("initialize", {
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "old-client", "version": "1.0"},
})
check("initialize 仍可用", "result" in d, f"HTTP {st}")
if "result" in d:
    check("返回 serverInfo", bool((d["result"].get("serverInfo") or {}).get("name")))

print("\n═══ tools/list 仍正常 ═══")
st, d = rpc("tools/list", {})
check("有工具列表", "result" in d, f"HTTP {st}")
if "result" in d:
    tools = d["result"].get("tools") or []
    check("14 个工具", len(tools) == 14, f"{len(tools)} 个")

print()
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项")
    sys.exit(1)
print("✅ 新老协议都能用")
