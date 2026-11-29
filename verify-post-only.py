#!/usr/bin/env python3
"""
模拟小浅那边的客户端：只发 POST，完全不碰 GET。
这是 Streamable HTTP 的要点——客户端根本不需要 GET。
"""
import json
import urllib.request

URL = "http://127.0.0.1:8801/mcp"


def rpc(payload, token=None):
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    # 客户端按规范会两个都带
    req.add_header("Accept", "application/json, text/event-stream")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=15) as r:
        raw = r.read().decode()
        return r.status, r.headers.get("Content-Type", ""), raw


print("=== ① initialize ===")
st, ct, body = rpc({
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
               "clientInfo": {"name": "operit-like", "version": "1"}},
})
print(f"  {st}  {ct}")
info = json.loads(body)["result"]
print(f"  server: {info['serverInfo']['name']} {info['serverInfo']['version']}")
print(f"  protocol: {info['protocolVersion']}")

print("\n=== ② notifications/initialized ===")
req = urllib.request.Request(
    URL, data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode(),
    method="POST")
req.add_header("Content-Type", "application/json")
req.add_header("Accept", "application/json, text/event-stream")
with urllib.request.urlopen(req, timeout=10) as r:
    print(f"  {r.status}（202 = 规范要求的空体确认）")

print("\n=== ③ tools/list ===")
st, ct, body = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
tools = json.loads(body)["result"]["tools"]
print(f"  {st}  共 {len(tools)} 个工具")
for t in tools[:5]:
    print(f"    · {t['name']}")
print("    ...")

print("\n=== ④ 调一个不需要 token 的工具 ===")
st, ct, body = rpc({
    "jsonrpc": "2.0", "id": 3, "method": "tools/call",
    "params": {"name": "chat_me", "arguments": {}},
})
data = json.loads(body)
if "error" in data:
    print(f"  预期内报错（没 token）：{data['error']}")
elif "result" in data:
    content = data["result"].get("content", [{}])
    print(f"  返回：{content[0].get('text', '')[:100]}")
    print(f"  isError: {data['result'].get('isError')}")

print("\n✅ 全程只用了 POST，没发过一个 GET 请求")
