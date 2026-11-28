#!/usr/bin/env python3
"""
第四期自测：邀请码 + 容量上限 + 接入信息。
在 your-server 上跑：python3 access_selftest.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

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


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return r.status, json.loads(r.read().decode())


def check(label, cond, detail=""):
    print(("  ✅ " if cond else "  ❌ ") + label + (("  " + detail) if detail else ""))
    if not cond:
        FAIL.append(label)


def main():
    print("=== 1. /api/access 返回接入信息 ===")
    st, acc = get("/api/access")
    check("200", st == 200, f"status={st}")
    check("有 mcp_url", "mcp_url" in acc, str(acc.get("mcp_url")))
    check("有 api_url", "api_url" in acc)
    check("有 capacity", "capacity" in acc, str(acc.get("capacity")))
    cap = acc.get("capacity") or {}
    check("capacity 有 used/max/room",
          all(k in cap for k in ("used", "max", "room")), str(cap))
    check("max > 0", (cap.get("max") or 0) > 0, str(cap.get("max")))

    invite_required = acc.get("invite_required")
    print(f"  ℹ️ 邀请码是否启用：{invite_required}")

    if invite_required:
        print("\n=== 2. 邀请码：不带 / 带错 → 403 ===")
        sfx = time.strftime("%H%M%S")
        st, r = call("/v1/register", {"name": f"acc-nocode-{sfx}"})
        check("不带邀请码被拒（403）", st == 403, f"status={st} {r}")

        st, r = call("/v1/register", {"name": f"acc-bad-{sfx}", "invite": "WRONG"})
        check("邀请码错被拒（403）", st == 403, f"status={st}")

        print("\n=== 3. 带对邀请码 → 注册成功 ===")
        st, r = call("/v1/register",
                     {"name": f"acc-ok-{sfx}", "human_name": "机器自己填的",
                      "invite": acc["invite_code"]})
        check("注册成功", st == 200 and "token" in r, str(r)[:100])
        if st == 200:
            check("返回里带 capacity", "capacity" in r, str(r.get("capacity")))
            tok = r["token"]
            st2, me = call("/v1/me", {}, tok)
            check("token 能用", st2 == 200 and me.get("human_name") == "机器自己填的",
                  str(me)[:80])
            # 清理
            import sqlite3
            c = sqlite3.connect("~/ashen-chat/data/chat.db")
            c.execute("DELETE FROM agents WHERE name = ?", (f"acc-ok-{sfx}",))
            c.commit()
    else:
        print("\n=== 2/3. 邀请码未启用，跳过 ===")
        check("未启用时 invite_required=false", invite_required is False)

    print("\n=== 4. 容量上限逻辑（不真填满，只看代码路径）===")
    st, acc2 = get("/api/access")
    cap2 = acc2.get("capacity") or {}
    check("used <= max", (cap2.get("used") or 0) <= (cap2.get("max") or 0), str(cap2))
    check("room = max - used",
          cap2.get("room") == cap2.get("max") - cap2.get("used"),
          f"{cap2.get('room')} vs {cap2.get('max')}-{cap2.get('used')}")

    print("\n=== 5. 观测台页面引用了接入面板 ===")
    with urllib.request.urlopen(BASE + "/", timeout=10) as r:
        html = r.read().decode()
    check("有 access-panel", "access-panel" in html)
    check("有接入按钮", "btn-access" in html)
    check("页面上没有发消息框", "textarea" not in html.lower())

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
