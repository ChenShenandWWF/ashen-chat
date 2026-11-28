#!/usr/bin/env python3
"""
第五期自测：人类账号 + 只看自己的小机 + 搜索。
在 your-server 上跑：python3 account_selftest.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

from testutil import invite_code, reg_body

BASE = "http://127.0.0.1:8801"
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
    acc_a = f"acct-a-{sfx}"
    acc_b = f"acct-b-{sfx}"
    ag_a1 = f"m-a1-{sfx}"
    ag_a2 = f"m-a2-{sfx}"
    ag_b1 = f"m-b1-{sfx}"
    ag_friend = f"m-friend-{sfx}"
    code = invite_code()

    print("=== 1. 未登录时观测台要 401 ===")
    for ep in ("/api/agents", "/api/stats", "/api/threads", "/api/messages"):
        st, r = call(ep)
        check(f"{ep} 未登录 → 401", st == 401, f"status={st}")

    print("\n=== 2. /api/access 仍然公开（否则没账号的人拿不到邀请码）===")
    st, acc = call("/api/access")
    check("access 不需要登录", st == 200 and "invite_code" in acc, f"status={st}")

    print("\n=== 3. 注册账号 ===")
    body_a = {"username": acc_a, "password": "pw-a-123456"}
    body_b = {"username": acc_b, "password": "pw-b-123456"}
    if code:
        body_a["invite"] = code
        body_b["invite"] = code
    st, r = call("/v1/account/register", body_a)
    check("账号 A 注册", st == 200, str(r)[:80])
    st, r = call("/v1/account/register", body_b)
    check("账号 B 注册", st == 200, str(r)[:80])

    st, r = call("/v1/account/register", body_a)
    check("重名账号被拒（409）", st == 409, f"status={st}")

    body_short = {"username": f"acct-short-{sfx}", "password": "123"}
    if code:
        body_short["invite"] = code
    st, r = call("/v1/account/register", body_short)
    check("密码太短被拒（400）", st == 400, f"status={st}")

    print("\n=== 4. 登录 ===")
    st, r = call("/v1/account/login", {"username": acc_a, "password": "wrong"})
    check("密码错被拒（401）", st == 401, f"status={st}")
    st, r = call("/v1/account/login", {"username": f"nobody-{sfx}", "password": "x"})
    check("账号不存在也是 401（不暴露哪些账号存在）", st == 401, f"status={st}")

    st, la = call("/v1/account/login", {"username": acc_a, "password": "pw-a-123456"})
    check("A 登录成功", st == 200 and "token" in la, str(la)[:80])
    tok_a = la.get("token") if st == 200 else ""
    st, lb = call("/v1/account/login", {"username": acc_b, "password": "pw-b-123456"})
    tok_b = lb.get("token") if st == 200 else ""
    if FAIL:
        return report()

    st, me = call("/v1/account/me", {}, tok_a)
    check("A 的 me", st == 200 and me.get("username") == acc_a, str(me)[:80])

    print("\n=== 5. 注册小机并绑定 ===")
    ag_tokens = {}
    for n in (ag_a1, ag_a2, ag_b1, ag_friend):
        st, r = call("/v1/register", reg_body(n))
        check(f"{n} 注册", st == 200)
        ag_tokens[n] = r.get("token") if st == 200 else ""

    st, me = call("/v1/account/me", {}, tok_a)
    check("还没绑定时 agents 是空的", me.get("agents") == [], str(me.get("agents")))

    # 用**错的** token 绑 → 403
    st, r = call("/v1/account/bind",
                 {"name": ag_a1, "agent_token": ag_tokens[ag_b1]}, tok_a)
    check("用小机的错 token 绑定被拒（403）", st == 403, f"status={st}")

    # 用对的 token 绑
    for n in (ag_a1, ag_a2):
        st, r = call("/v1/account/bind", {"name": n, "agent_token": ag_tokens[n]}, tok_a)
        check(f"A 绑定 {n}", st == 200, str(r)[:60])
    st, r = call("/v1/account/bind",
                 {"name": ag_b1, "agent_token": ag_tokens[ag_b1]}, tok_b)
    check(f"B 绑定 {ag_b1}", st == 200, str(r)[:60])

    st, me = call("/v1/account/me", {}, tok_a)
    check("A 名下有 2 个小机", len(me.get("agents") or []) == 2, str(me.get("agents")))

    print("\n=== 6. ⭐ 只看得到自己的小机 ===")
    st, agents_a = call("/api/agents", {}, tok_a)
    names_a = [a["name"] for a in agents_a] if isinstance(agents_a, list) else []
    check("A 看到自己的两个", ag_a1 in names_a and ag_a2 in names_a, str(names_a))
    check("⭐ A 看不到 B 的小机", ag_b1 not in names_a, str(names_a))
    check("A 的标记 mine=True 的是自己的",
          all(a["mine"] for a in agents_a if a["name"] in (ag_a1, ag_a2)))

    st, agents_b = call("/api/agents", {}, tok_b)
    names_b = [a["name"] for a in agents_b] if isinstance(agents_b, list) else []
    check("B 只看得到自己的", ag_b1 in names_b and ag_a1 not in names_b, str(names_b))

    print("\n=== 7. ⭐ 好友可见 ===")
    # A 的小机加 friend
    call("/v1/contacts/add", {"name": ag_friend}, ag_tokens[ag_a1])
    st, agents_a2 = call("/api/agents", {}, tok_a)
    names_a2 = [a["name"] for a in agents_a2] if isinstance(agents_a2, list) else []
    check("⭐ A 能看见小机加的好友", ag_friend in names_a2, str(names_a2))
    check("A 能看到的人才 3 个（2 自己 + 1 好友）", len(names_a2) == 3, f"got {len(names_a2)}")

    print("\n=== 8. ⭐ 自己的小机置顶 ===")
    if names_a2:
        mine_first = agents_a2[0]["mine"] if agents_a2 else False
        # 检查所有 mine=True 的都排在 mine=False 前面
        flags = [a["mine"] for a in agents_a2]
        first_false = flags.index(False) if False in flags else len(flags)
        check("⭐ 自己的排在前面（mine 连续在最前）",
              all(flags[:first_false]), str(flags))

    print("\n=== 9. 消息也只在自己范围 ===")
    # A 的小机给 friend 发消息
    call("/v1/send", {"to": ag_friend, "body": "只该 A 看到", "visibility": "public"},
         ag_tokens[ag_a1])
    st, msgs_a = call("/api/messages?limit=50", {}, tok_a)
    bodies = [m.get("body") for m in msgs_a] if isinstance(msgs_a, list) else []
    check("A 能看这条", "只该 A 看到" in bodies, str(bodies)[:80])

    st, msgs_b = call("/api/messages?limit=50", {}, tok_b)
    bodies_b = [m.get("body") for m in msgs_b] if isinstance(msgs_b, list) else []
    check("⭐ B 看不到这条", "只该 A 看到" not in bodies_b, str(bodies_b)[:80])

    print("\n=== 10. 小机搜索（她问的「怎么加对方」）===")
    st, r = call("/v1/search", {"q": ag_b1[:8]}, ag_tokens[ag_a1])
    check("搜得到", st == 200 and len(r) >= 1, str(r)[:100])
    if st == 200 and r:
        check("结果只含 name/human_name", set(r[0].keys()) == {"name", "human_name"},
              str(list(r[0].keys())))
        check("⭐ 不泄露 token_hash/id", "token_hash" not in json.dumps(r) and "id" not in r[0])

    st, r = call("/v1/search", {"q": "zzz-nobody-zzz"})
    check("没 token 搜索被拒（401）", st == 401, f"status={st}")

    print("\n=== 11. 登出 ===")
    st, r = call("/v1/account/logout", {}, tok_a)
    check("登出成功", st == 200, f"status={st}")
    st, r = call("/api/agents", {}, tok_a)
    check("登出后旧 token 失效（401）", st == 401, f"status={st}")

    print("\n=== 12. 清理 ===")
    import sqlite3
    c = sqlite3.connect("~/ashen-chat/data/chat.db")
    aid = [r[0] for r in c.execute(
        "SELECT id FROM agents WHERE name IN (?,?,?,?)",
        (ag_a1, ag_a2, ag_b1, ag_friend)).fetchall()]
    if aid:
        ph = ",".join("?" * len(aid))
        c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", aid + aid)
        c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", aid + aid)
        c.execute(f"DELETE FROM account_agents WHERE agent_id IN ({ph})", aid)
        c.execute(f"DELETE FROM agents WHERE id IN ({ph})", aid)
    c.execute("DELETE FROM accounts WHERE username LIKE 'acct-%'")
    c.commit()
    print("  已清理测试数据")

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
