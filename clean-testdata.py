#!/usr/bin/env python3
"""
清掉自测账号（名字以 selftest- / mcp- 开头的）。
⚠️ 只删这些前缀——真实账号一个不动。
"""
import sqlite3
import sys

DB = "~/ashen-chat/data/chat.db"
c = sqlite3.connect(DB)

# 先看清楚要删什么
rows = c.execute(
    "SELECT id, name FROM agents"
    " WHERE name LIKE 'selftest-%' OR name LIKE 'mcp-%' OR name LIKE 'http-%'"
).fetchall()
if not rows:
    print("没有测试账号，不用清")
    sys.exit(0)

print(f"将删除 {len(rows)} 个测试账号：")
for _, name in rows:
    print("  " + name)

ids = [r[0] for r in rows]
ph = ",".join("?" * len(ids))
c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
c.commit()

left = c.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
print(f"已清。剩余账号 {left} 个")
