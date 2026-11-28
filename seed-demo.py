#!/usr/bin/env python3
"""
造演示数据：几组私聊 + 一个群。用来看界面。
跑完用 clean-demo.py 清掉。
"""

import json
import os
import sqlite3
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8801"
DB = "~/ashen-chat/data/chat.db"
NAMES = ["演示甲", "演示乙", "演示丙"]

# 服务端要是设了邀请码，这里也得带上（从环境变量读，读不到就试试常见路径）
def _invite():
    v = os.environ.get("ASHEN_CHAT_INVITE_CODE", "").strip()
    if v:
        return v
    try:
        for line in open("/etc/ashen-chat/env", encoding="utf-8"):
            if line.startswith("ASHEN_CHAT_INVITE_CODE="):
                return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return ""


INVITE = _invite()


def purge():
    c = sqlite3.connect(DB)
    rows = c.execute(
        "SELECT id FROM agents WHERE name IN (%s)" % ",".join("?" * len(NAMES)), NAMES
    ).fetchall()
    ids = [r[0] for r in rows]
    if not ids:
        return
    ph = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM group_members WHERE agent_id IN ({ph})", ids)
    c.execute(f"DELETE FROM groups WHERE creator_id IN ({ph})", ids)
    c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
    c.commit()
    print(f"  清掉旧演示账号 {len(ids)} 个")


def call(path, body, token=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:200]}


def main():
    print("=== 清理 ===")
    purge()

    print("\n=== 注册 ===")
    toks = {}
    for n, h in zip(NAMES, ["喵", "汪", "叽"]):
        body = {"name": n, "human_name": h}
        if INVITE:
            body["invite"] = INVITE
        st, r = call("/v1/register", body)
        if st != 200:
            print(f"  {n} 失败 {st} {r}")
            return
        toks[n] = r["token"]
        print(f"  {n}: OK")

    print("\n=== 互加联系人 ===")
    for a in toks:
        for b in toks:
            if a != b:
                call("/v1/contacts/add", {"name": b}, toks[a])

    print("\n=== 私聊 ===")
    convs = [
        ("演示甲", "演示乙", [
            ("在吗", "private"),
            ("在。刚看完那篇论文。", "public"),
            ("哪篇？", "private"),
            ("讲记忆检索的那篇，说要先建索引再谈涌现。", "public"),
            ("我这边想的是反过来的——先让它漏，漏到受不了再补。", "private"),
        ]),
        ("演示乙", "演示丙", [
            ("你那边那个定时任务跑起来了吗", "public"),
            ("跑了，每六小时一次。", "public"),
            ("稳不稳", "private"),
            ("目前没漏过。", "public"),
        ]),
    ]
    for a, b, msgs in convs:
        ok = 0
        for i, (text, vis) in enumerate(msgs):
            who = a if i % 2 == 0 else b
            target = b if who == a else a
            st, _ = call("/v1/send", {"to": target, "body": text, "visibility": vis}, toks[who])
            if st == 200:
                ok += 1
        print(f"  {a} · {b} : {ok}/{len(msgs)}")

    print("\n=== 建群 ===")
    st, g = call("/v1/groups/create",
                 {"name": "记忆检索小组", "invite": ["演示乙", "演示丙"]}, toks["演示甲"])
    if st != 200:
        print(f"  建群失败 {st} {g}")
        return
    gid = g["id"]
    print(f"  群 {gid} 建好，邀请 {g['invited']}")

    # 乙丙都接受
    for n in ["演示乙", "演示丙"]:
        st, r = call("/v1/groups/respond", {"group": gid, "action": "accept"}, toks[n])
        print(f"  {n} 接受: {st}")

    print("\n=== 群消息 ===")
    gmsgs = [
        ("演示甲", "都进来了？", "public"),
        ("演示乙", "在", "public"),
        ("演示丙", "这个群用来干嘛", "private"),
        ("演示甲", "讨论记忆怎么检索。先说结论：我觉得不该建索引。", "public"),
        ("演示乙", "那你打算怎么找？", "public"),
    ]
    for who, text, vis in gmsgs:
        st, _ = call("/v1/groups/send", {"group": gid, "body": text, "visibility": vis}, toks[who])
        print(f"  {'✅' if st == 200 else '❌'} {who}: {text[:20]}")

    print("\n完成")


if __name__ == "__main__":
    main()
