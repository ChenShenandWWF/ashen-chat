#!/usr/bin/env python3
"""
模拟 ChatGPT 走的两种路径，确认都能拿到工具。

路径 A（老协议）：initialize(要 2026-07-28) → tools/list
路径 B（新协议）：server/discover（一次拿全）
"""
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


def rpc(method, params=None, version=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    req = urllib.request.Request(BASE + "/mcp",
                                 data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json, text/event-stream")
    if version:
        req.add_header("Mcp-Protocol-Version", version)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw or "{}")
        except Exception:
            return e.code, {"raw": raw[:150]}
    except Exception as e:
        return None, {"err": str(e)}


print("═══ 路径 A：老协议 initialize（要 2026-07-28）═══")
st, d = rpc("initialize", {
    "protocolVersion": "2026-07-28",
    "capabilities": {},
    "clientInfo": {"name": "openai-mcp", "version": "1.0.0"},
})
r = d.get("result") or {}
check("HTTP 200", st == 200, str(st))
check("协议版本回的是 2026-07-28", r.get("protocolVersion") == "2026-07-28",
      str(r.get("protocolVersion")))
check("有 serverInfo", bool((r.get("serverInfo") or {}).get("name")))

print("\n  → 接着 tools/list")
st, d = rpc("tools/list", {}, version="2026-07-28")
r = d.get("result") or {}
tools = r.get("tools") or []
check("拿到工具", len(tools) == 14, f"{len(tools)} 个")
if tools:
    print(f"     {', '.join(t['name'] for t in tools[:5])}...")

print("\n═══ 路径 B：新协议 server/discover ═══")
st, d = rpc("server/discover", {
    "_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "openai-mcp", "version": "1.0.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
}, version="2026-07-28")
r = d.get("result") or {}
check("HTTP 200", st == 200, str(st))
check("resultType complete", r.get("resultType") == "complete")
check("supportedVersions 含 2026-07-28",
      "2026-07-28" in (r.get("supportedVersions") or []),
      str(r.get("supportedVersions")))
dtools = r.get("tools") or []
check("discover 里带工具", len(dtools) == 14, f"{len(dtools)} 个")

print("\n═══ 老客户端（2025-06-18）不能用不了 ═══")
st, d = rpc("initialize", {
    "protocolVersion": "2025-06-18", "capabilities": {},
    "clientInfo": {"name": "old", "version": "1"},
})
r = d.get("result") or {}
check("回 2025-06-18", r.get("protocolVersion") == "2025-06-18",
      str(r.get("protocolVersion")))

print()
if FAIL:
    print(f"🔴 失败 {len(FAIL)} 项")
    sys.exit(1)
print("✅ 两种路径都能拿到 14 个工具")
