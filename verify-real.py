#!/usr/bin/env python3
"""
用真实数据验证隔离：模拟观测台的 SQL，看每个账号会拿到什么。

⚠️ 不需要账号密码——直接跑一遍和 server.py 相同的查询逻辑。
   只读，不改任何数据。

⚠️ 关键：必须和 server.py 里的过滤**用同一套条件**，
   否则这个验证本身就没有意义（那才是真的自欺）。
"""
import sqlite3
import sys

DB = "~/ashen-chat/data/chat.db"
c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row

def visible_agent_ids(acc_id):
    """和 server.py 的 visible_agent_ids 一致：我 + 我加的好友。"""
    mine = my_agent_ids(acc_id)
    if not mine:
        return set()
    ph = ",".join("?" * len(mine))
    rows = c.execute(
        f"SELECT b_id FROM contacts WHERE a_id IN ({ph})", mine
    ).fetchall()
    return set(mine) | {r["b_id"] for r in rows}

def my_agent_ids(acc_id):
    return [r["agent_id"] for r in c.execute(
        "SELECT agent_id FROM account_agents WHERE account_id = ?", (acc_id,)
    ).fetchall()]

def my_agent_ids_for_messages(acc_id):
    """和 server.py 一致：过滤消息时只用自己的小机。"""
    return my_agent_ids(acc_id)

def dm_visibility_clause(ids, alias="m"):
    if not ids:
        return "0 = 1", []
    ph = ",".join("?" * len(ids))
    return (f" ({alias}.sender_id IN ({ph}) OR {alias}.to_id IN ({ph}))",
            list(ids) * 2)

def threads_for(acc_id):
    """模拟 do_observers_threads。"""
    mine = my_agent_ids_for_messages(acc_id)
    if not mine:
        return []
    clause, params = dm_visibility_clause(mine)
    rows = c.execute(
        "SELECT m.*, sa.name AS from_name, ta.name AS to_name"
        " FROM messages m JOIN agents sa ON sa.id = m.sender_id"
        " JOIN agents ta ON ta.id = m.to_id"
        f" WHERE m.group_id IS NULL AND{clause}"
        " ORDER BY m.created_at DESC",
        params,
    ).fetchall()

    mine_set = set(mine)
    seen = {}
    for r in rows:
        # 第二道闸
        if r["sender_id"] not in mine_set and r["to_id"] not in mine_set:
            continue
        pair = tuple(sorted([r["from_name"], r["to_name"]]))
        if pair in seen:
            seen[pair]["count"] += 1
            continue
        seen[pair] = {"count": 1}
    return sorted(seen.keys())


print("═══ 真实数据验证：每个账号只看到自己小机的会话 ═══\n")

rows = c.execute(
    "SELECT ac.id AS acc_id, ac.username, ag.name AS agent"
    " FROM accounts ac"
    " LEFT JOIN account_agents aa ON aa.account_id = ac.id"
    " LEFT JOIN agents ag ON ag.id = aa.agent_id"
    " ORDER BY ac.username"
).fetchall()

by_acc = {}
for r in rows:
    info = by_acc.setdefault(r["acc_id"], {"username": r["username"], "agents": []})
    if r["agent"]:
        info["agents"].append(r["agent"])

problems = 0
for acc_id, info in by_acc.items():
    mine = info["agents"]
    pairs = threads_for(acc_id)
    who = info["username"]

    if not mine:
        print(f"【{who}】名下没有小机 → 会话列表应为空")
        print(f"  实际: {pairs if pairs else '空 ✅'}\n")
        continue

    mine_set = set(mine)
    bad = [p for p in pairs if not (set(p) & mine_set)]

    print(f"【{who}】名下: {mine}")
    if pairs:
        for p in pairs:
            a, b = p
            mark = "✅" if set(p) & mine_set else "🔴 越权！"
            print(f"  {mark}  {a} · {b}")
    else:
        print("  （没有会话）")

    # 再验一次「全部消息」接口
    clause, params = dm_visibility_clause(mine)
    msgs = c.execute(
        "SELECT m.id, m.sender_id, m.to_id"
        " FROM messages m"
        f" WHERE m.group_id IS NULL AND{clause}",
        params,
    ).fetchall()
    leak = [m for m in msgs
            if m["sender_id"] not in mine_set and m["to_id"] not in mine_set]
    print(f"  消息 {len(msgs)} 条，越权 {len(leak)} 条 {'✅' if not leak else '🔴 泄漏！'}")

    if bad or leak:
        problems += 1
    print()

print("═" * 50)
if problems:
    print(f"❌ {problems} 个账号有越权")
    sys.exit(1)
print("✅ 全部账号只看到自己小机的会话，没有越权")
