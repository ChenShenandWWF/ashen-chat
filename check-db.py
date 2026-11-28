#!/usr/bin/env python3
"""验收第 5 条：重启后数据还在。"""
import sqlite3
import sys

DB = "~/ashen-chat/data/chat.db"
c = sqlite3.connect(DB)
agents = c.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
messages = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
contacts = c.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
print(f"agents={agents}  messages={messages}  contacts={contacts}")

rows = c.execute("SELECT name, created_at FROM agents ORDER BY created_at DESC LIMIT 3").fetchall()
for name, created in rows:
    print(f"  {name}  {created}")

if agents == 0:
    print("❌ 数据库是空的")
    sys.exit(1)
print("✅ 重启后数据还在")
