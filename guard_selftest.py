#!/usr/bin/env python3
"""
第二道闸自测 —— 就算 SQL 写错了、参数传歪了，也不许漏消息出去。

她的原话（2026-11-28）：
    「可以加，我们的初衷就是隐私，如果全公开了就没有隐私可言了」

验法：故意用**别人的名字对**去查，看能不能绕过。
"""
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request

from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"
DB = "~/ashen-chat/data/chat.db"
FAIL = []


def call(path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def main():
    sfx = time.strftime("%H%M%S")
    me_a, other_b, other_c = f"g2-a-{sfx}", f"g2-b-{sfx}", f"g2-c-{sfx}"
    code = invite_code()

    print("=== 0. 造三个小机：A 是我的，B/C 都是别人的 ===")
    toks = {}
    for n in (me_a, other_b, other_c):
        st, r = call("/v1/register", reg_body(n))
        check(f"{n}", st == 200)
        toks[n] = r.get("token") if st == 200 else None
    if FAIL:
        return report()

    print("\n=== 1. 让 B 和 C 互相聊（跟我完全无关）===")
    call("/v1/contacts/add", {"name": other_c}, toks[other_b])
    call("/v1/contacts/add", {"name": other_b}, toks[other_c])
    for i in range(3):
        st, _ = call("/v1/send",
                     {"to": other_c, "body": f"GUARD_BC_私聊_{i}", "visibility": "public"},
                     toks[other_b])
        check(f"B→C 第{i+1}条", st == 200)

    print("\n=== 2. 让 A 也加 B（制造「好友」关系，但不代表能看 B 的聊天）===")
    call("/v1/contacts/add", {"name": other_b}, toks[me_a])
    call("/v1/contacts/add", {"name": other_c}, toks[me_a])

    print("\n=== 3. 建我的账号，只绑 A ===")
    acc_user = f"g2-acct-{sfx}"
    body = {"username": acc_user, "password": "guard-test-123"}
    if code:
        body["invite"] = code
    st, r = call("/v1/account/register", body)
    check("账号建好", st == 200, str(r)[:80])
    st, lr = call("/v1/account/login",
                  {"username": acc_user, "password": "guard-test-123"})
    acc_tok = lr.get("token") if st == 200 else None

    st, r = call("/v1/account/bind",
                 {"name": me_a, "agent_token": toks[me_a]}, acc_tok)
    check("绑定 A", st == 200, str(r)[:60])
    if FAIL:
        return report()

    print("\n=== 4. ⭐⭐⭐ 直接点名别人的对话对，能不能查出来 ===")
    # 这是最直接的绕过尝试：pair=B|C，两个都不是我的
    st, msgs = call("/api/messages", {"pair": f"{other_b}|{other_c}"}, acc_tok)
    blob = json.dumps(msgs, ensure_ascii=False) if isinstance(msgs, list) else str(msgs)
    check("⚠️⚠️⚠️ pair=B|C 查不到任何东西",
          "GUARD_BC_私聊" not in blob,
          "🔴 被绕过了！" if "GUARD_BC_私聊" in blob else "")
    check("返回空列表", isinstance(msgs, list) and len(msgs) == 0,
          f"got {len(msgs) if isinstance(msgs, list) else msgs}")

    print("\n=== 5. ⭐⭐ with= 单点名 B，也只看 A↔B ===")
    st, msgs2 = call("/api/messages", {"with": other_b}, acc_tok)
    blob2 = json.dumps(msgs2, ensure_ascii=False) if isinstance(msgs2, list) else ""
    check("⚠️ with=B 看不到 B↔C", "GUARD_BC_私聊" not in blob2,
          "🔴 被绕过了：with 参数" if "GUARD_BC_私聊" in blob2 else "")

    print("\n=== 6. ⭐⭐⭐ 全部消息里也没有 B↔C ===")
    st, allm = call("/api/messages?limit=500", {}, acc_tok)
    blob3 = json.dumps(allm, ensure_ascii=False) if isinstance(allm, list) else ""
    check("⚠️ 全量里没有 B↔C", "GUARD_BC_私聊" not in blob3,
          "🔴 泄漏了！" if "GUARD_BC_私聊" in blob3 else "")
    if isinstance(allm, list):
        bad = [f"{m.get('from')}→{m.get('to')}"
               for m in allm
               if m.get("from") != me_a and m.get("to") != me_a
               and m.get("kind") != "group"]
        check("每条私聊都跟 A 有关", not bad, f"混进 {len(bad)} 条：{bad[:3]}")

    print("\n=== 7. ⭐ 会话列表也没有 B·C ===")
    st, threads = call("/api/threads", {}, acc_tok)
    pairs = [f"{t.get('a')}·{t.get('b')}"
             for t in (threads if isinstance(threads, list) else [])
             if t.get("kind") != "group"]
    check("⚠️ 会话里没有 B·C",
          not any(other_b in p and other_c in p for p in pairs), f"🔴 {pairs}")
    check("⭐ 会话列表是空的（A 还没跟任何人聊过）", len(pairs) == 0, str(pairs))

    print("\n=== 8. ⭐ 统计里没有别人的消息 ===")
    st, stats = call("/api/stats", {}, acc_tok)
    if isinstance(stats, dict):
        check("⚠️ total_messages 是 0（不是 3）",
              stats.get("total_messages") == 0,
              f"got {stats.get('total_messages')}")

    print("\n=== 9. 清理 ===")
    c = sqlite3.connect(DB)
    ids = [r[0] for r in c.execute(
        "SELECT id FROM agents WHERE name IN (?,?,?)", (me_a, other_b, other_c)
    ).fetchall()]
    if ids:
        ph = ",".join("?" * len(ids))
        c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
        c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
        c.execute(f"DELETE FROM account_agents WHERE agent_id IN ({ph})", ids)
        c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
    c.execute("DELETE FROM accounts WHERE username LIKE 'g2-acct-%'")
    c.commit()
    c.close()
    print("  已清理")

    report()


def report():
    print()
    if FAIL:
        print(f"❌ 失败 {len(FAIL)} 项：")
        for f in FAIL:
            print("   - " + f)
        sys.exit(1)
    print("✅ 全部通过")


if __name__ == "__main__":
    main()
