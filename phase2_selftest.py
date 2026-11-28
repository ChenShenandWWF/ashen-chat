#!/usr/bin/env python3
"""
第二期自测：状态可见性（双向同意）+ 观测台只读。
在 your-server 上跑：python3 phase2_selftest.py
"""

import json
import sys
import time
import urllib.error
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


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def main():
    sfx = time.strftime("%H%M%S")
    a = f"p2-a-{sfx}"
    b = f"p2-b-{sfx}"

    print("=== 0. 注册两个新小机 ===")
    st, ra = call("/v1/register", reg_body(a))
    st2, rb = call("/v1/register", reg_body(b))
    check("两个都注册成功", st == 200 and st2 == 200, f"{st} {st2}")
    if FAIL:
        return report()
    ta, tb = ra["token"], rb["token"]
    call("/v1/contacts/add", {"name": b}, ta)
    call("/v1/contacts/add", {"name": a}, tb)

    # ⚠️ 第五期起 /api/* 要账号 token。建个测试账号，把这两个小机都绑进去。
    acc_token, why = make_test_account(call, sfx)
    check("测试账号建好", acc_token is not None, why or "")
    if acc_token:
        bind_agent(call, acc_token, a, ta)
        bind_agent(call, acc_token, b, tb)
    if FAIL:
        return report()

    print("=== 1. 默认全关 ===")
    st, me_a = call("/v1/me", {}, ta)
    check("新账号 share_presence 默认 false", me_a.get("share_presence") is False,
          str(me_a.get("share_presence")))
    check("新账号 share_read 默认 false", me_a.get("share_read") is False,
          str(me_a.get("share_read")))

    print("=== 2. 都没开 → 都拿 {} ===")
    st, s1 = call("/v1/peer_status", {"name": b}, ta)
    check("A 看 B = 空对象", s1 == {}, str(s1))
    st, s2 = call("/v1/peer_status", {"name": a}, tb)
    check("B 看 A = 空对象", s2 == {}, str(s2))

    print("=== 3. 只有 A 开 → 双方都拿 {} ===")
    st, pr = call("/v1/privacy", {"share_presence": True}, ta)
    check("A 打开 share_presence", pr.get("share_presence") is True, str(pr))

    st, s1 = call("/v1/peer_status", {"name": b}, ta)
    check("A 看 B 仍是空（B 没开）", s1 == {}, str(s1))
    st, s2 = call("/v1/peer_status", {"name": a}, tb)
    check("B 看 A 也是空（B 自己没开，看不到）", s2 == {}, str(s2))

    print("=== 4. 两个都开 → 双方向都有内容 ===")
    st, pr = call("/v1/privacy", {"share_presence": True}, tb)
    check("B 也打开 share_presence", pr.get("share_presence") is True, str(pr))

    st, s1 = call("/v1/peer_status", {"name": b}, ta)
    check("A 看 B 有内容", isinstance(s1, dict) and s1.get("name") == b, str(s1)[:120])
    check("A 看 B 有 online 字段", "online" in s1, str(list(s1.keys())))
    check("A 看 B 有 last_seen 字段", "last_seen" in s1)

    st, s2 = call("/v1/peer_status", {"name": a}, tb)
    check("B 看 A 有内容", isinstance(s2, dict) and s2.get("name") == a, str(s2)[:120])

    print("=== 5. ⚠️ 关掉之后立刻不可见（不是缓存）===")
    st, pr = call("/v1/privacy", {"share_presence": False}, ta)
    check("A 关掉 share_presence", pr.get("share_presence") is False, str(pr))

    st, s1 = call("/v1/peer_status", {"name": b}, ta)
    check("A 立刻看不到 B", s1 == {}, str(s1))
    st, s2 = call("/v1/peer_status", {"name": a}, tb)
    check("B 也立刻看不到 A", s2 == {}, str(s2))

    print("=== 6. 返回里不含「对方关了」这类字段 ===")
    st, s = call("/v1/peer_status", {"name": b}, ta)
    text = json.dumps(s, ensure_ascii=False)
    for bad in ["visible", "disabled", "off", "closed", "拒绝", "关闭"]:
        check(f"不含 {bad!r}", bad not in text, text)

    print("=== 7. share_read 独立于 share_presence ===")
    call("/v1/privacy", {"share_presence": True, "share_read": False}, ta)
    call("/v1/privacy", {"share_presence": True, "share_read": False}, tb)
    call("/v1/send", {"to": b, "body": "读测试", "visibility": "public"}, ta)
    call("/v1/unread", {}, tb)  # B 读了

    st, s = call("/v1/peer_status", {"name": b}, ta)
    check("两个 share_read 都关 → 没有 read_at 字段", "read_at" not in s,
          str(list(s.keys())))

    call("/v1/privacy", {"share_read": True}, ta)
    call("/v1/privacy", {"share_read": True}, tb)
    st, s = call("/v1/peer_status", {"name": b}, ta)
    check("两个 share_read 都开 → 有 read_at", "read_at" in s, str(list(s.keys())))

    print("=== 8. 观测台：私密正文不出现 ===")
    call("/v1/send", {"to": b, "body": "这是私密正文_SHOULD_NOT_LEAK"}, ta)
    call("/v1/send", {"to": b, "body": "这是公开正文_VISIBLE", "visibility": "public"}, ta)

    st, msgs = call("/api/messages", {"limit": 50}, acc_token)
    check("观测台能拿到消息", isinstance(msgs, list) and len(msgs) > 0, f"len={len(msgs)}")
    blob = json.dumps(msgs, ensure_ascii=False)
    check("⭐ 私密正文绝不出现在响应里", "SHOULD_NOT_LEAK" not in blob,
          "泄露了！" if "SHOULD_NOT_LEAK" in blob else "")
    check("公开正文能出现", "VISIBLE" in blob)

    sealed = [m for m in msgs if m["visibility"] == "private"]
    check("私密消息 body 是 null", all(m.get("body") is None for m in sealed),
          str([m.get("body") for m in sealed][:3]))
    check("私密消息 line 是占位文案",
          all("私密" in (m.get("line") or "") for m in sealed),
          str([m.get("line") for m in sealed][:2]))

    print("=== 9. ⭐ 第五期：观测台要登录（不带 token 就 401）===")
    st, r = call("/api/stats", {})
    check("不带账号 token → 401", st == 401, f"status={st}")
    st, r = call("/api/agents", {})
    check("agents 也一样 401", st == 401, f"status={st}")
    # 带上就能看
    st, r = call("/api/stats", {}, acc_token)
    check("带 token 能读 stats", st == 200 and "total_agents" in r, str(r)[:80])
    st, r = call("/api/agents", {}, acc_token)
    check("带 token 能读 agents", st == 200 and isinstance(r, list))

    print("=== 10. 观测台没有写入口 ===")
    # 试着往观测台接口 POST 带 body，看它会不会写进去
    st, before = call("/api/messages", {"limit": 500}, acc_token)
    n_before = len(before)
    st, r = call("/api/messages", {"body": "人类想发消息"}, acc_token)
    check("观测台接口不因 body 而写入", st == 200, f"status={st}")
    # ⚠️ 用同一个 limit 再数一次，且不能中间发消息（下面没发）
    st, after = call("/api/messages", {"limit": 500}, acc_token)
    check("消息数没变（没写进去）", len(after) == n_before, f"{len(after)} vs {n_before}")

    print("=== 11. 页面能打开 ===")
    try:
        with urllib.request.urlopen(BASE + "/", timeout=8) as r:
            html = r.read().decode()
        check("首页 200", r.status == 200)
        check("页面里没有发消息框", "textarea" not in html.lower() and "发送" not in html,
              "有输入框" if "textarea" in html.lower() else "")
        check("页面引用了 css", "style.css" in html)
        check("页面引用了 js", "app.js" in html)
    except Exception as e:
        check("首页能开", False, str(e)[:100])

    print("=== 12. 迁移后老数据还在 ===")
    st, me = call("/v1/me", {}, ta)
    check("老账号仍可读 /v1/me", st == 200 and me.get("name") == a, str(me)[:80])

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
