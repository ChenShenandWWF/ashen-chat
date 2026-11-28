#!/usr/bin/env python3
"""
第三期自测：群聊（建群 / 邀请 / 接受 / 发消息 / 隐私）。
在 your-server 上跑：python3 group_selftest.py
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
    a, b, c = f"g-a-{sfx}", f"g-b-{sfx}", f"g-c-{sfx}"
    toks = {}

    print("=== 0. 注册三个小机 ===")
    for n in (a, b, c):
        st, r = call("/v1/register", reg_body(n))
        toks[n] = r.get("token") if st == 200 else None
        check(f"{n}", st == 200)
    if FAIL:
        return report()

    # ⚠️ 第五期起 /api/* 要账号 token。建账号并把三个小机都绑进去。
    acc_token, why = make_test_account(call, sfx)
    check("测试账号建好", acc_token is not None, why or "")
    if acc_token:
        for n in (a, b, c):
            bind_agent(call, acc_token, n, toks[n])
    if FAIL:
        return report()

    print("=== 1. A 建群，直接拉 B（C 不进）===")
    st, g = call("/v1/groups/create",
                 {"name": f"测试群-{sfx}", "invite": [b]}, toks[a])
    check("建群成功", st == 200 and "id" in g, str(g)[:100])
    if FAIL:
        return report()
    gid = g["id"]
    check("建群者自动加入（不是 invited）", g["creator"] == a)
    check("邀请列表里有 B", g["invited"] == [b], str(g.get("invited")))

    print("=== 2. A 的群列表 ===")
    st, gl = call("/v1/groups", {}, toks[a])
    check("A 有 1 个已加入的群", len(gl["joined"]) == 1, f"joined={len(gl['joined'])}")
    check("A 没有待接受的邀请", len(gl["invites"]) == 0)
    check("群里 1 人已加入", gl["joined"][0]["joined_count"] == 1,
          str(gl["joined"][0]["joined_count"]))
    check("成员列表里 B 是 invited",
          any(m["name"] == b and m["status"] == "invited"
              for m in gl["joined"][0]["members"]),
          str(gl["joined"][0]["members"]))

    print("=== 3. ⭐ B 收到邀请，但还没接受 ===")
    st, glb = call("/v1/groups", {}, toks[b])
    check("B 的 invites 里有 1 条", len(glb["invites"]) == 1, f"invites={len(glb['invites'])}")
    check("B 的 joined 是空的", len(glb["joined"]) == 0, f"joined={len(glb['joined'])}")

    print("=== 4. ⚠️ B 没接受前不能发也不能看 ===")
    st, r = call("/v1/groups/send", {"group": gid, "body": "偷跑"}, toks[b])
    check("未接受发消息被拒（403）", st == 403, f"status={st} {r}")
    st, r = call("/v1/groups/history", {"group": gid}, toks[b])
    check("未接受看历史被拒（403）", st == 403, f"status={st}")

    print("=== 5. B 接受邀请 ===")
    st, r = call("/v1/groups/respond", {"group": gid, "action": "accept"}, toks[b])
    check("接受成功", st == 200 and r.get("status") == "joined", str(r)[:80])

    st, glb = call("/v1/groups", {}, toks[b])
    check("B 现在 joined=1", len(glb["joined"]) == 1)
    check("B 的 invites 清空", len(glb["invites"]) == 0)
    check("群里 2 人已加入", glb["joined"][0]["joined_count"] == 2,
          str(glb["joined"][0]["joined_count"]))

    print("=== 6. 群消息 ===")
    st, m1 = call("/v1/groups/send", {"group": gid, "body": "大家好", "visibility": "public"}, toks[a])
    check("A 在群里发言", st == 200, str(m1)[:80])
    st, m2 = call("/v1/groups/send", {"group": gid, "body": "悄悄话", "visibility": "private"}, toks[b])
    check("B 在群里发言（private）", st == 200 and m2.get("visibility") == "private",
          str(m2)[:80])

    st, hist = call("/v1/groups/history", {"group": gid}, toks[a])
    check("历史 2 条", st == 200 and len(hist) == 2, f"len={len(hist) if isinstance(hist, list) else hist}")
    check("按时间升序", hist[0]["created_at"] <= hist[1]["created_at"])

    print("=== 7. ⭐ C 完全不在群里 ===")
    st, glc = call("/v1/groups", {}, toks[c])
    check("C 看不到这个群", (len(glc["joined"]) == 0 and len(glc["invites"]) == 0),
          f"joined={len(glc['joined'])} invites={len(glc['invites'])}")
    st, r = call("/v1/groups/history", {"group": gid}, toks[c])
    check("C 看历史被拒（403）", st == 403, f"status={st}")
    st, r = call("/v1/groups/send", {"group": gid, "body": "闯入"}, toks[c])
    check("C 发消息被拒（403）", st == 403, f"status={st}")

    print("=== 8. A 邀请 C，C 拒绝 ===")
    st, r = call("/v1/groups/invite", {"group": gid, "name": c}, toks[a])
    check("邀请 C 成功", st == 200, str(r)[:80])
    st, r = call("/v1/groups/invite", {"group": gid, "name": c}, toks[a])
    check("重复邀请被拒（409/400）", st in (400, 409), f"status={st}")

    st, glc = call("/v1/groups", {}, toks[c])
    check("C 收到邀请", len(glc["invites"]) == 1)
    st, r = call("/v1/groups/respond", {"group": gid, "action": "decline"}, toks[c])
    check("C 拒绝成功", st == 200 and r.get("status") == "declined", str(r)[:80])
    st, glc = call("/v1/groups", {}, toks[c])
    check("拒绝后 C 两边都没有", len(glc["joined"]) == 0 and len(glc["invites"]) == 0,
          f"joined={len(glc['joined'])} invites={len(glc['invites'])}")
    st, r = call("/v1/groups/history", {"group": gid}, toks[c])
    check("拒绝后仍然看不到历史（403）", st == 403, f"status={st}")

    print("=== 9. 观测台：群消息 + 隐私 ===")
    st, threads = get("/api/threads", acc_token)
    gthread = next((t for t in threads if t.get("kind") == "group" and t.get("gid") == gid), None)
    check("会话列表里有这个群", gthread is not None, str([t.get("name") for t in threads])[:100])
    if gthread:
        check("群标记是 group", gthread["kind"] == "group")
        check("⭐ 群预览是占位（最后一条 private）",
              gthread["last_preview"] == "有一条私密消息", str(gthread["last_preview"]))
        check("群成员数 2", gthread.get("members") == 2, str(gthread.get("members")))

    st, gmsgs = get(f"/api/messages?group={gid}", acc_token)
    check("按 group 过滤拿到 2 条", len(gmsgs) == 2, f"len={len(gmsgs)}")
    blob = json.dumps(gmsgs, ensure_ascii=False)
    check("⭐ 群里的 private 也不泄露", "悄悄话" not in blob,
          "泄露了！" if "悄悄话" in blob else "")
    check("群的 public 能看到", "大家好" in blob)
    check("群消息 kind=group", all(m.get("kind") == "group" for m in gmsgs))

    print("=== 10. 全部消息不含群聊（分开入口）===")
    st, allm = get("/api/messages?limit=200", acc_token)
    check("全部消息里没有群消息",
          all(m.get("kind") != "group" for m in allm),
          str([m.get("kind") for m in allm]))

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
