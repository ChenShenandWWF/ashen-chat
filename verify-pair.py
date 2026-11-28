#!/usr/bin/env python3
"""验证 pair 过滤：只看两人之间的消息。"""
import json
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8801"


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read().decode())


for label, pair in [("演示乙|演示甲", "演示乙|演示甲"), ("演示乙|演示丙", "演示乙|演示丙")]:
    q = urllib.parse.quote(pair)
    d = get(f"/api/messages?pair={q}")
    print(f"=== pair={pair} → {len(d)} 条 ===")
    for m in d:
        print(f"   {m['from']} → {m['to']}   [{m['visibility']}]")
    print()

print("=== 不传 pair（全部）===")
d = get("/api/messages")
print(f"   {len(d)} 条")
