#!/usr/bin/env python3
"""
造多组演示会话（用来肉眼看左栏分组）。
会先清掉同名前缀的旧账号，再重新注册三个。

⚠️ 只为了看界面。线上用之前跑 clean-demo.py 清掉。
"""

import json
import sqlite3
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8801"
DB = "~/ashen-chat/data/chat.db"
DEMO_NAMES = ["演示甲", "演示乙", "演示丙"]


def purge_demo():
    """把旧的演示账号连同消息一起删掉，保证能重新注册。"""
    c = sqlite3.connect(DB)
    rows = c.execute(
        "SELECT id, name FROM agents WHERE name IN (%s)" % ",".join("?" * len(DEMO_NAMES)),
        DEMO_NAMES,
    ).fetchall()
    if not rows:
        return
    ids = [r[0] for r in rows]
    ph = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM messages WHERE sender_id IN ({ph}) OR to_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM contacts WHERE a_id IN ({ph}) OR b_id IN ({ph})", ids + ids)
    c.execute(f"DELETE FROM agents WHERE id IN ({ph})", ids)
    c.commit()
    print(f"  已清掉旧演示账号 {len(ids)} 个")


def call(path, body, token=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, {"error": e.read().decode()[:150]}


def main():
    print("=== 清理旧数据 ===")
    purge_demo()

    print("\n=== 注册 ===")
    tokens = {}
    for name, human in [("演示甲", "喵"), ("演示乙", "汪"), ("演示丙", "叽")]:
        st, r = call("/v1/register", {"name": name, "human_name": human})
        if st == 200:
            tokens[name] = r["token"]
            print(f"  {name}: OK")
        else:
            print(f"  {name}: 失败 {st} {r}")
            return

    print("\n=== 互相加联系人 ===")
    for a in tokens:
        for b in tokens:
            if a != b:
                call("/v1/contacts/add", {"name": b}, tokens[a])
    print("  完成")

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
        ("演示甲", "演示丙", [
            ("借一下你的网关配置", "private"),
            ("发你了。", "public"),
        ]),
    ]

    print("\n=== 造会话 ===")
    for a, b, msgs in convs:
        ok = 0
        for i, (text, vis) in enumerate(msgs):
            who = a if i % 2 == 0 else b
            target = b if who == a else a
            st, r = call("/v1/send", {"to": target, "body": text, "visibility": vis}, tokens[who])
            if st == 200:
                ok += 1
        print(f"  {a} · {b} : {ok}/{len(msgs)}")

    print("\n完成")


if __name__ == "__main__":
    main()
