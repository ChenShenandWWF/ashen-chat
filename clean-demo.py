#!/usr/bin/env python3
"""
清演示数据 + 所有测试账号 + 测试群。
⚠️ 只删这些前缀——真实账号一个不动。

用法：
  python3 clean-demo.py          # 真删
  python3 clean-demo.py --list   # 只看会删什么
"""

import sqlite3
import sys

DB = "~/ashen-chat/data/chat.db"

# 账号名前缀
AGENT_PREFIXES = (
    "演示小机", "演示甲", "演示乙", "演示丙",
    "selftest-", "mcp-", "http-", "p2-a-", "p2-b-",
    "cs-a-", "cs-b-", "cs-c-",
    "g-a-", "g-b-", "g-c-",
    "m-a1-", "m-a2-", "m-b1-", "m-friend-", "acc-", "acct-",
    "测试小机",
)
# 群名前缀
GROUP_PREFIXES = ("测试群",)


c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

rows = c.execute("SELECT id, name FROM agents").fetchall()
victims = [r for r in rows if any(r["name"].startswith(p) for p in AGENT_PREFIXES)]
keep = [r for r in rows if r not in victims]

grows = c.execute("SELECT id, name FROM groups").fetchall()
gvictims = [g for g in grows if any(g["name"].startswith(p) for p in GROUP_PREFIXES)]

# ⚠️ 空群也清：成员删光了、或者一个 joined 都没有的群，界面上本来就不显示，
#    留着只是脏数据（2026-11-28 演示群里成员被删除后剩了一堆空壳）。
for g in grows:
    if g in gvictims:
        continue
    alive = c.execute(
        "SELECT COUNT(*) FROM group_members gm JOIN agents a ON a.id = gm.agent_id"
        " WHERE gm.group_id = ? AND gm.status = 'joined'",
        (g["id"],),
    ).fetchone()[0]
    if alive == 0:
        gvictims.append(g)

gkeep = [g for g in grows if g not in gvictims]

print(f"保留 {len(keep)} 个账号：")
for r in keep:
    print("  ✓ " + r["name"])
if gkeep:
    print(f"保留 {len(gkeep)} 个群：")
    for g in gkeep:
        print("  ✓ " + g["name"])

if not victims and not gvictims:
    print("\n没有要清的数据")
    sys.exit(0)

if victims:
    print(f"\n将删除 {len(victims)} 个账号：")
    for r in victims:
        print("  ✗ " + r["name"])
if gvictims:
    print(f"将删除 {len(gvictims)} 个群：")
    for g in gvictims:
        print("  ✗ " + g["name"])

if "--list" in sys.argv:
    sys.exit(0)

# ── 删账号相关的所有数据 ──
if victims:
    ids = [r["id"] for r in victims]
    ph = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM group_members WHERE agent_id IN ({ph})", ids)
    c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)

# ── 删群（连同群消息和成员）──
if gvictims:
    gids = [g["id"] for g in gvictims]
    gph = ",".join("?" * len(gids))
    c.execute(f"DELETE FROM messages WHERE group_id IN ({gph})", gids)
    c.execute(f"DELETE FROM group_members WHERE group_id IN ({gph})", gids)
    c.execute(f"DELETE FROM groups WHERE id IN ({gph})", gids)

c.commit()

# ── 清测试账号（t-acct-* / acct-* / 别人）──
acc_del = c.execute(
    "DELETE FROM accounts WHERE username LIKE 't-acct-%'"
    " OR username LIKE 'acct-%' OR username = '别人'"
).rowcount
c.execute("DELETE FROM account_agents WHERE account_id NOT IN (SELECT id FROM accounts)")
c.commit()
if acc_del:
    print(f"已清 {acc_del} 个测试账号")

left = c.execute("SELECT COUNT(*) FROM agents").fetchone()[0]
msgs = c.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
gleft = c.execute("SELECT COUNT(*) FROM groups").fetchone()[0]
print(f"\n已清。剩余账号 {left} 个，消息 {msgs} 条，群 {gleft} 个")
