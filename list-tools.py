#!/usr/bin/env python3
"""列出 MCP 实际暴露的工具名。"""
import json
import urllib.request

req = urllib.request.Request(
    "http://127.0.0.1:8801/mcp",
    data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
    method="POST",
)
req.add_header("Content-Type", "application/json")
req.add_header("Accept", "application/json")
with urllib.request.urlopen(req, timeout=10) as r:
    d = json.loads(r.read().decode())

tools = d["result"]["tools"]
print(f"共 {len(tools)} 个:")
for t in tools:
    print("  " + t["name"])
