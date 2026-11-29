#!/usr/bin/env python3
"""
泄漏自测 —— 2026-11-28 晚真出过一次，必须钉死。

场景（复现那次泄漏）：
    账号 A 名下：mine-a
    账号 B 名下：mine-b
    第三方：    other      （谁的小机都不是）

    mine-a 加好友 mine-b   （A 的号加 B 的号）
    mine-b 加好友 other
    mine-a 加好友 other

    然后制造三种消息：
      ① mine-a → mine-b      A 该看到 ✅
      ② mine-b → other       ⚠️ 这是 B 的号跟别人的私聊，A 不该看到
      ③ mine-b → other（再来）  同上

    旧实现（用 visible = 我+好友 过滤）：A 的 visible 含 mine-b 和 other，
    → ② 的双方都在 visible 里 → **A 能看到** ❌ 这就是那次泄漏。

    正确实现：只用 A 自己的小机（mine-a）过滤
    → ② 的双方都不是 mine-a → A 看不到 ✅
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
    a_name, b_name, other = f"lk-a-{sfx}", f"lk-b-{sfx}", f"lk-x-{sfx}"
    code = invite_code()

    print("=== 0. 造三个小机 ===")
    toks = {}
    for n in (a_name, b_name, other):
        st, r = call("/v1/register", reg_body(n))
        check(f"{n}", st == 200)
        toks[n] = r.get("token") if st == 200 else None
    if FAIL:
        return report()

    print("\n=== 1. 加好友：A↔B、B↔X、A↔X（制造三角形）===")
    call("/v1/contacts/add", {"name": b_name}, toks[a_name])   # A 加 B
    call("/v1/contacts/add", {"name": other}, toks[b_name])    # B 加 X
    call("/v1/contacts/add", {"name": other}, toks[a_name])    # A 加 X
    print("  完成")

    print("\n=== 2. 造消息 ===")
    # ① A→B（A 该看到）
    st, _ = call("/v1/send",
                 {"to": b_name, "body": "LEAKTEST_AB_可见", "visibility": "public"},
                 toks[a_name])
    check("A→B 发出", st == 200, f"status={st}")

    # ②③ B→X（A 不该看到）—— 这是那次泄漏的核心
    for i in range(2):
        st, _ = call("/v1/send",
                     {"to": other, "body": f"LEAKTEST_BX_别人私聊_{i}", "visibility": "public"},
                     toks[b_name])
        check(f"B→X 第{i+1}条发出", st == 200, f"status={st}")

    print("\n=== 3. 建账号 A，只绑 A 的小机 ===")
    acc_user = f"lk-acct-{sfx}"
    body = {"username": acc_user, "password": "leak-test-123"}
    if code:
        body["invite"] = code
    st, r = call("/v1/account/register", body)
    check("账号建好", st == 200, str(r)[:80])
    st, lr = call("/v1/account/login",
                  {"username": acc_user, "password": "leak-test-123"})
    acc_tok = lr.get("token") if st == 200 else None
    check("登录", acc_tok is not None)
    st, r = call("/v1/account/bind",
                 {"name": a_name, "agent_token": toks[a_name]}, acc_tok)
    check("绑定 A 的小机", st == 200, str(r)[:60])
    if FAIL:
        return report()

    print("\n=== 4. 名录：应该只有 A 自己 + A 的好友（B、X）===")
    st, agents = call("/api/agents", {}, acc_tok)
    names = [x["name"] for x in agents] if isinstance(agents, list) else []
    check("自己的小机在名录里", a_name in names, str(names))
    check("好友 B 在名录里（能加好友就能看见名字）", b_name in names, str(names))
    check("好友 X 在名录里", other in names, str(names))

    print("\n=== 5. ⭐⭐⭐ 消息：绝不能看到 B↔X 的私聊 ===")
    st, msgs = call("/api/messages?limit=200", {}, acc_tok)
    blob = json.dumps(msgs, ensure_ascii=False) if isinstance(msgs, list) else str(msgs)

    check("⚠️⚠️ 看不到 LEAKTEST_BX_别人私聊",
          "LEAKTEST_BX_别人私聊" not in blob,
          "🔴 泄漏了！B 和 X 的私聊被 A 看到了" if "LEAKTEST_BX" in blob else "")
    check("能看到自己的 A→B", "LEAKTEST_AB_可见" in blob,
          "自己发的都看不到，说明过滤过头了" if "LEAKTEST_AB_可见" not in blob else "")

    # 逐条检查：每条消息必须有一方是 A 的小机
    bad = []
    if isinstance(msgs, list):
        for m in msgs:
            if m.get("from") != a_name and m.get("to") != a_name:
                bad.append(f"{m.get('from')}→{m.get('to')}")
    check("⚠️ 每条消息都至少有一方是我的小机", not bad,
          f"混进了 {len(bad)} 条：{bad[:5]}")

    print("\n=== 6. ⭐⭐ 会话列表也不能有 B↔X ===")
    st, threads = call("/api/threads", {}, acc_tok)
    pairs = []
    if isinstance(threads, list):
        pairs = [f"{t.get('a')}·{t.get('b')}" for t in threads if t.get("kind") != "group"]
    check("⚠️ 会话列表里没有 B·X",
          not any(b_name in p and other in p for p in pairs),
          f"🔴 泄漏：{pairs}")
    check("有自己的 A·B", any(a_name in p and b_name in p for p in pairs), str(pairs))

    print("\n=== 7. ⭐⭐ 统计只算自己的 ===")
    st, stats = call("/api/stats", {}, acc_tok)
    if isinstance(stats, dict):
        # A 只发过 1 条、收 0 条 → total_messages 该是 1（不是 3）
        check("⚠️ 消息数不含别人的（应为 1）",
              stats.get("total_messages") == 1,
              f"got {stats.get('total_messages')}（如果是 3 说明算了 B↔X）")
        check("人数含好友（3 个）", stats.get("total_agents") == 3,
              f"got {stats.get('total_agents')}")

    print("\n=== 8. ⭐ by-name 过滤也不能绕过 ===")
    # 用 with= 直接点名 B，应该只看「我 和 B」之间的，不是 B 的全部
    st, m2 = call("/api/messages?limit=200", {"with": b_name}, acc_tok)
    blob2 = json.dumps(m2, ensure_ascii=False) if isinstance(m2, list) else ""
    check("⚠️ with=B 时也看不到 B↔X",
          "LEAKTEST_BX_别人私聊" not in blob2,
          "🔴 绕过点：with= 参数" if "LEAKTEST_BX" in blob2 else "")

    print("\n=== 9. 清理 ===")
    c = sqlite3.connect(DB)
    ids = [r[0] for r in c.execute(
        "SELECT id FROM agents WHERE name IN (?,?,?)", (a_name, b_name, other)
    ).fetchall()]
    if ids:
        ph = ",".join("?" * len(ids))
        c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
        c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
        c.execute(f"DELETE FROM account_agents WHERE agent_id IN ({ph})", ids)
        c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
    c.execute("DELETE FROM accounts WHERE username LIKE 'lk-acct-%'")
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
