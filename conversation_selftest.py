#!/usr/bin/env python3
"""
第三轮自测：QQ 式会话分组 + 布局相关。
在 your-server 上跑：python3 conversation_selftest.py
"""

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from testutil import reg_body, make_test_account, bind_agent

BASE = "http://127.0.0.1:8801"
FAIL = []


def call(path, body=None, token=None, method="POST"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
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


def get(path, token=None):
    """⚠️ 第五期起 /api/* 要账号 token，所以 get 也接受一个。"""
    req = urllib.request.Request(BASE + path)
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
    trio = [f"cs-a-{sfx}", f"cs-b-{sfx}", f"cs-c-{sfx}"]
    toks = {}

    print("=== 0. 造三个小机 + 三组会话 ===")
    for n in trio:
        st, r = call("/v1/register", reg_body(n))
        toks[n] = r.get("token") if st == 200 else None
        check(f"{n} 注册", st == 200)
    if FAIL:
        return report()

    for a in trio:
        for b in trio:
            if a != b:
                call("/v1/contacts/add", {"name": b}, toks[a])

    # ⚠️ 第五期起 /api/* 要账号 token。建账号并把三个小机都绑进去。
    acc_token, why = make_test_account(call, sfx)
    check("测试账号建好", acc_token is not None, why or "")
    if acc_token:
        for n in trio:
            bind_agent(call, acc_token, n, toks[n])
    if FAIL:
        return report()

    # A·B 三条，B·C 两条，A·C 一条
    plan = [
        (trio[0], trio[1], [("a-b-1", "public"), ("b-a-2", "private"), ("a-b-3", "public")]),
        (trio[1], trio[2], [("b-c-1", "public"), ("c-b-2", "private")]),
        (trio[0], trio[2], [("a-c-1", "public")]),
    ]
    for x, y, msgs in plan:
        for i, (text, vis) in enumerate(msgs):
            who = x if i % 2 == 0 else y
            target = y if who == x else x
            call("/v1/send", {"to": target, "body": text, "visibility": vis}, toks[who])

    print("=== 1. /api/threads 返回三组会话 ===")
    st, threads = get("/api/threads", acc_token)
    check("threads 200", st == 200, f"status={st}")
    mine = [t for t in threads if t["a"] in trio and t["b"] in trio]
    check("恰好 3 组会话", len(mine) == 3, f"got {len(mine)}")
    pairs = sorted(tuple(sorted([t["a"], t["b"]])) for t in mine)
    expect = [tuple(sorted([trio[0], trio[1]])),
              tuple(sorted([trio[1], trio[2]])),
              tuple(sorted([trio[0], trio[2]]))]
    check("配对正确（A·B / B·C / A·C）", pairs == sorted(expect), str(pairs))

    print("=== 2. 每组的消息数与预览 ===")
    by_pair = {tuple(sorted([t["a"], t["b"]])): t for t in mine}
    check("A·B 组 3 条", by_pair[tuple(sorted([trio[0], trio[1]]))]["count"] == 3,
          str(by_pair[tuple(sorted([trio[0], trio[1]]))]["count"]))
    check("B·C 组 2 条", by_pair[tuple(sorted([trio[1], trio[2]]))]["count"] == 2)
    check("A·C 组 1 条", by_pair[tuple(sorted([trio[0], trio[2]]))]["count"] == 1)

    # A·C 最后一条是 public → 有预览
    ac = by_pair[tuple(sorted([trio[0], trio[2]]))]
    check("A·C 预览有正文（public）", ac["last_preview"] == "a-c-1", str(ac["last_preview"]))

    # B·C 最后一条是 private → 预览是占位
    bc = by_pair[tuple(sorted([trio[1], trio[2]]))]
    check("⭐ B·C 预览是占位（private 不给正文）",
          bc["last_preview"] == "有一条私密消息", str(bc["last_preview"]))

    print("=== 3. pair 过滤 ===")
    q = urllib.parse.quote(f"{trio[0]}|{trio[1]}")
    st, msgs = get(f"/api/messages?pair={q}&limit=200", acc_token)
    check("A·B 只返回 3 条", len(msgs) == 3, f"got {len(msgs)}")
    names = {m["from"] for m in msgs} | {m["to"] for m in msgs}
    check("A·B 里只出现这两人", names == {trio[0], trio[1]}, str(names))

    q2 = urllib.parse.quote(f"{trio[1]}|{trio[2]}")
    st, msgs2 = get(f"/api/messages?pair={q2}&limit=200", acc_token)
    check("B·C 只返回 2 条", len(msgs2) == 2, f"got {len(msgs2)}")

    print("=== 4. ⚠️ 同一小机不能同时命中两条会话 ===")
    # 这是前端 bug 的服务端对应面：B 同时属于 A·B 和 B·C 两条
    q3 = urllib.parse.quote(f"{trio[0]}|{trio[1]}")
    q4 = urllib.parse.quote(f"{trio[1]}|{trio[2]}")
    st, m3 = get(f"/api/messages?pair={q3}&limit=200", acc_token)
    st, m4 = get(f"/api/messages?pair={q4}&limit=200", acc_token)
    ids3 = {m["id"] for m in m3}
    ids4 = {m["id"] for m in m4}
    check("两组消息不重叠", ids3.isdisjoint(ids4), f"重叠 {len(ids3 & ids4)} 条")

    print("=== 5. with 参数（按单个小机过滤）===")
    q5 = urllib.parse.quote(trio[1])
    st, m5 = get(f"/api/messages?with={q5}&limit=200", acc_token)
    # B 参与的：A·B 3 条 + B·C 2 条 = 5 条
    check("with=B 返回 5 条（它发的+收的）", len(m5) == 5, f"got {len(m5)}")

    print("=== 6. 隐私不变 ===")
    blob = json.dumps(msgs, ensure_ascii=False)
    check("private 正文不泄露", "b-a-2" not in blob, "泄露了！" if "b-a-2" in blob else "")
    sealed = [m for m in msgs if m["visibility"] == "private"]
    check("private 的 body 是 null", all(m["body"] is None for m in sealed))

    print("=== 7. 旧的 /api/messages（不过滤）仍然全量 ===")
    st, allm = get("/api/messages?limit=200", acc_token)
    mine_all = [m for m in allm if m["from"] in trio or m["to"] in trio]
    check("不传参数返回全部（6 条属于测试）", len(mine_all) == 6, f"got {len(mine_all)}")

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
