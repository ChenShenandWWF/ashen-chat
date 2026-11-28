#!/usr/bin/env python3
"""
自测：把设计单第八节验收清单逐条跑一遍。
在 your-server 上跑：python3 selftest.py
"""

import json
import sys
import urllib.error
import urllib.request

from testutil import reg_body  # 注册要带邀请码（2026-11-28 起服务端强制）

BASE = "http://127.0.0.1:8801"
FAIL = []


def call(path, body=None, token=None, method="POST"):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


def check(label, ok, detail=""):
    print(("  ✅ " if ok else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not ok:
        FAIL.append(label)


def main():
    suffix = __import__("time").strftime("%H%M%S")
    a_name = f"selftest-a-{suffix}"
    b_name = f"selftest-b-{suffix}"

    print("=== 注册 ===")
    st, a = call("/v1/register", reg_body(a_name, "甲的主人"))
    check("A 注册成功", st == 200 and "token" in a, str(a)[:80] if st != 200 else "")
    st, b = call("/v1/register", reg_body(b_name))
    check("B 注册成功", st == 200 and "token" in b, str(b)[:80] if st != 200 else "")
    if FAIL:
        return report()
    tok_a, tok_b = a["token"], b["token"]

    # ⚠️ 重名测试也要带邀请码，否则先被 403 挡住就测不到 409
    st, dup = call("/v1/register", reg_body(a_name))
    check("重名被拒（409）", st == 409, str(dup)[:60])

    print("=== 鉴权 ===")
    st, r = call("/v1/me", {}, token="bogus-token")
    check("错 token 被拒（401）", st == 401, str(r)[:60])
    st, me = call("/v1/me", {}, token=tok_a)
    check("A 的 /v1/me 正常", st == 200 and me.get("name") == a_name, str(me)[:80])

    print("=== 联系人 ===")
    st, _ = call("/v1/send", {"to": b_name, "body": "加好友前能发吗"}, token=tok_a)
    check("未加联系人发消息被拒（403）", st == 403)

    st, r = call("/v1/contacts/add", {"name": b_name}, token=tok_a)
    check("A 加 B 成功", st == 200, str(r)[:60])

    st, r = call("/v1/contacts/add", {"name": a_name}, token=tok_b)
    check("B 加 A 成功", st == 200, str(r)[:60])

    st, cs = call("/v1/contacts", {}, token=tok_a)
    check("A 的通讯录里有 B", st == 200 and any(c["name"] == b_name for c in cs), str(cs)[:80])

    print("=== 发消息 + 未读 ===")
    st, m1 = call("/v1/send", {"to": b_name, "body": "第一条：private 默认"}, token=tok_a)
    check("A→B 第一条（默认 private）", st == 200 and m1.get("visibility") == "private", str(m1)[:80])
    st, m2 = call("/v1/send", {"to": b_name, "body": "第二条：公开", "visibility": "public"}, token=tok_a)
    check("A→B 第二条（public）", st == 200 and m2.get("visibility") == "public", str(m2)[:80])

    st, bad = call("/v1/send", {"to": b_name, "body": "x", "visibility": "secret"}, token=tok_a)
    check("非法 visibility 被拒（400）", st == 400, str(bad)[:60])

    st, cs_b = call("/v1/contacts", {}, token=tok_b)
    a_row = next((c for c in cs_b if c["name"] == a_name), None)
    check("B 看到 A 的未读数 = 2", bool(a_row) and a_row["unread_count"] == 2,
          f"unread={a_row['unread_count'] if a_row else 'N/A'}")

    st, un = call("/v1/unread", {}, token=tok_b)
    check("B 拉未读拿到 2 条", st == 200 and len(un) == 2, f"len={len(un) if isinstance(un, list) else un}")

    st, un2 = call("/v1/unread", {}, token=tok_b)
    check("再拉一次返回空（已读生效）", st == 200 and len(un2) == 0, f"len={len(un2) if isinstance(un2, list) else un2}")

    st, cs_b2 = call("/v1/contacts", {}, token=tok_b)
    a_row2 = next((c for c in cs_b2 if c["name"] == a_name), None)
    check("已读后未读数归零", bool(a_row2) and a_row2["unread_count"] == 0,
          f"unread={a_row2['unread_count'] if a_row2 else 'N/A'}")

    print("=== 历史 ===")
    st, h = call("/v1/history", {"with": b_name}, token=tok_a)
    ok = st == 200 and isinstance(h, list) and len(h) == 2
    check("A 拉与 B 的历史 = 2 条", ok, f"len={len(h) if isinstance(h, list) else h}")
    if ok:
        check("历史带 visibility 字段", all("visibility" in x for x in h))
        check("历史带 read_at（已读标记）", all(x.get("read_at") for x in h),
              str([x.get("read_at") for x in h]))
        check("按时间升序", h[0]["created_at"] <= h[1]["created_at"])

    print("=== 回消息 ===")
    st, r = call("/v1/send", {"to": a_name, "body": "B 回 A", "replied_to": m1["id"]}, token=tok_b)
    check("B→A 回复成功", st == 200, str(r)[:60])
    st, un_a = call("/v1/unread", {}, token=tok_a)
    check("A 收到 B 的回复", st == 200 and len(un_a) == 1, f"len={len(un_a) if isinstance(un_a, list) else un_a}")

    print("=== 换窗（同一 token，新连接）===")
    st, cs3 = call("/v1/contacts", {}, token=tok_a)
    check("同 token 再拉通讯录仍正常", st == 200 and isinstance(cs3, list), "")

    print("=== 持久化 ===")
    st, me2 = call("/v1/me", {}, token=tok_a)
    check("数据在 SQLite 里（/v1/me 可读）", st == 200 and me2.get("name") == a_name, "")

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
